"""Étape 2 — historique des 4 ligues du set (cahier des charges, section 7.2).

API publique anonyme uniquement, aucun identifiant de compte.

  extraire    liste les matchs joués depuis le 1er juillet 2023 ; pour chaque match pas encore enregistré,
              3 requêtes (méta, stats joueurs, détail), réponse brute écrite dans
              donnees/brut/matchs/<saison>/<ligue>/<id>.json.gz. Ce fichier est le cache et le point de
              reprise : relancer reprend où on s'était arrêté. --essai : 1 match par ligue et par saison.
  construire  relit le brut, sans réseau, recrée donnees/historique/historique.sqlite (tables matchs,
              apparitions, bareme) et écrit rapport_etape2.md.
  controle    compare un score vu à l'époque au score que Sorare renvoie aujourd'hui (barème v7).

Usage :
    python historique.py extraire [--essai] [--pause 0.6]
    python historique.py construire
    python historique.py controle <slug-joueur> <AAAA-MM-JJ> <score>
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import signal
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import faisabilite as fa
from faisabilite import Client, date_utc, saison_de, uuid

LIGUES = ["ligue-1-fr", "laliga-es", "bundesliga-de", "premier-league-gb-eng"]
# Coupes d'Europe comptées dans le set : on ne garde que les matchs où joue au moins un club des 4 ligues
# (la même saison), ce sont ceux que le set propose et ceux qui pèsent sur la rotation de nos clubs.
COUPES = ["uefa-champions-league", "uefa-europa-league", "uefa-europa-conference-league"]
# Sélections comptées dans le set (règles du plateau lues le 05/12/2026) : tous les matchs, les joueurs des
# 4 ligues y sont partout.
SELECTIONS = ["uefa-nations-league"]
DU_SET = LIGUES + COUPES + SELECTIONS
DEBUT_HISTORIQUE = fa.DEBUT_HISTORIQUE
BRUT = os.path.join("donnees", "brut")
SORTIE = os.path.join("donnees", "historique")
DELAI_MIN = timedelta(hours=48)          # un match plus récent n'a peut-être pas encore son score définitif
RELIRE_APRES = timedelta(hours=24)       # un score non définitif est relu au plus une fois par jour
VERIFIER_PENDANT = timedelta(days=14)    # au-delà, un match enregistré n'est plus relu
PAUSE_LONGUE = 600                       # secondes, après 3 matchs en erreur d'affilée
ERREURS_MAX = 6                          # matchs en erreur d'affilée avant arrêt
VERROU_PERIME = 3600                     # secondes sans activité avant de considérer un verrou abandonné
DEFINITIFS = {"FINAL", "DID_NOT_PLAY", "NO_GAME"}
DECISIVES = {"POSITIVE_DECISIVE_STAT", "NEGATIVE_DECISIVE_STAT"}
TOLERANCE = fa.TOLERANCE

# Trois requêtes par match (complexité anonyme ≤ 500, mesurée le 04/12/2026 : 28, 123, 463). Par rapport à
# l'étape 1 : équipe de chaque joueur (anyTeam), compo disponible des deux côtés. La catégorie de chaque stat
# ne tient pas dans le détail (563) : elle est lue à part, une fois, dans categories.json.
Q_MATCH = """query($id: ID!) { football { game(id: $id) { date statusTyped coverageStatus lowCoverage
  homeGoals awayGoals homeTeam { slug } awayTeam { slug }
  homeFormation { startingLineupAvailable } awayFormation { startingLineupAvailable }
  homeStats { ... on FootballTeamGameStats { winOddsBasisPoints drawOddsBasisPoints loseOddsBasisPoints
    cleanSheetOdds threeGoalsOdds } }
  awayStats { ... on FootballTeamGameStats { winOddsBasisPoints drawOddsBasisPoints loseOddsBasisPoints
    cleanSheetOdds threeGoalsOdds } } } } }"""

Q_JOUEURS_STATS = """query($id: ID!) { football { game(id: $id) { playerGameScores { ... on PlayerGameScore {
  scoreStatus scoringVersion projectedScore footballPlayer { slug }
  footballPlayerGameStats { minsPlayed gameStarted formationPlace fieldStatus anyTeam { slug } } } } } } }"""

Q_JOUEURS_DETAIL = """query($id: ID!) { football { game(id: $id) { playerGameScores { ... on PlayerGameScore {
  score allAroundScore positionTyped footballPlayer { slug }
  detailedScore { stat statValue points totalScore } } } } } }"""

# Liste des matchs passés avec les équipes (complexité 357), pour filtrer les matchs de coupe.
Q_MATCHS_PASSES = """query($c: String!, $apres: String) { football { competition(slug: $c) {
  pastGames(first: 50, after: $apres) { pageInfo { endCursor hasNextPage }
  nodes { id date statusTyped homeTeam { slug } awayTeam { slug } } } } } }"""

# Catégorie de chaque stat, lue sur le dernier match d'un joueur (complexité 25). Elle dépend du poste :
# clean_sheet_60 est décisif pour un gardien, AA (DEFENDING) pour un défenseur.
Q_CATEGORIES = """query($s: String!) { anyPlayer(slug: $s) { ... on Player { allPlayerGameScores(first: 1) {
  nodes { ... on PlayerGameScore { positionTyped detailedScore { stat category } } } } } } }"""


# --------------------------------------------------------------------------
# Fichiers
# --------------------------------------------------------------------------

def maintenant() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def lire_gz(chemin: str) -> dict:
    with gzip.open(chemin, "rt", encoding="utf-8") as f:
        return json.load(f)


def ecrire_atomique(chemin: str, obj, compresse: bool = True) -> None:
    """Écrit dans un fichier temporaire puis renomme : jamais de fichier à moitié écrit."""
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    tmp = chemin + ".tmp"
    if compresse:
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
    else:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def lire_json(chemin: str, defaut):
    if not os.path.exists(chemin):
        return defaut
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def chemin_brut(brut: str, saison: int, ligue: str, gid: str) -> str:
    return os.path.join(brut, "matchs", str(saison), ligue, gid + ".json.gz")


def ordre_saisons(saisons, courante: int) -> list[int]:
    """La saison en cours d'abord (c'est elle qui fait les projections), puis les saisons terminées de la plus
    récente à la plus ancienne. Un relevé partiel (20 min par passage sur GitHub) sert ainsi tout de suite."""
    return sorted(s for s in saisons if s >= courante) + sorted((s for s in saisons if s < courante), reverse=True)


def a_refaire(chemin: str, date_match: datetime, t: datetime) -> bool:
    if not os.path.exists(chemin):
        return True
    if t - date_match > VERIFIER_PENDANT:
        return False
    brut = lire_gz(chemin)
    if all(s.get("scoreStatus") in DEFINITIFS for s in brut["stats"] if s):
        return False
    return t - date_utc(brut["extrait_le"]) > RELIRE_APRES


class Verrou:
    """Empêche deux extractions en même temps (fichier créé en exclusif, rafraîchi à chaque match)."""

    def __init__(self, chemin: str) -> None:
        self.chemin = chemin

    def __enter__(self) -> "Verrou":
        os.makedirs(os.path.dirname(self.chemin), exist_ok=True)
        try:
            fd = os.open(self.chemin, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if time.time() - os.path.getmtime(self.chemin) < VERROU_PERIME:
                raise SystemExit("Une extraction tourne déjà (verrou %s, actif il y a moins d'une heure)."
                                 % self.chemin)
            os.remove(self.chemin)
            fd = os.open(self.chemin, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return self

    def rafraichir(self) -> None:
        os.utime(self.chemin)

    def __exit__(self, *_) -> None:
        if os.path.exists(self.chemin):
            os.remove(self.chemin)


# --------------------------------------------------------------------------
# Extraction (réseau)
# --------------------------------------------------------------------------

ARRET = False


def demander_arret(*_) -> None:
    global ARRET
    ARRET = True
    print("Arrêt demandé : fin du match en cours, puis arrêt.", flush=True)


def attendre(secondes: float) -> None:
    fin = time.time() + secondes
    while time.time() < fin and not ARRET:
        time.sleep(1)


def lister_matchs(c: Client, competition: str) -> list[dict]:
    """Matchs passés depuis DEBUT_HISTORIQUE, du plus récent au plus ancien. La pagination de Sorare peut renvoyer
    un match deux fois (et en sauter un autre, vu le 04/12/2026) : les doublons sont retirés ici, les trous des
    championnats sont repérés par le rapport (aller-retour complet attendu)."""
    matchs, vus, apres, limite = [], set(), None, date_utc(DEBUT_HISTORIQUE)
    while True:
        page = c.appel(Q_MATCHS_PASSES, {"c": competition, "apres": apres})["football"]["competition"]["pastGames"]
        for g in page["nodes"]:
            if date_utc(g["date"]) < limite:
                return matchs
            if g["id"] not in vus:
                vus.add(g["id"])
                matchs.append(g)
        if not page["pageInfo"]["hasNextPage"]:
            return matchs
        apres = page["pageInfo"]["endCursor"]


def matchs_de(chemin_db: str, competitions) -> set:
    """Identifiants des matchs de ces compétitions dans la base construite."""
    db = sqlite3.connect("file:%s?mode=ro" % chemin_db.replace("\\", "/"), uri=True)
    marques = ",".join("?" * len(competitions))
    return {r[0] for r in db.execute("SELECT id FROM matchs WHERE ligue IN (%s)" % marques, tuple(competitions))}


def filtrer_coupes(liste: dict) -> dict:
    """Ne garde, dans chaque coupe, que les matchs où joue un club des 4 ligues la même saison."""
    def equipes(g):   # une équipe peut manquer (tour préliminaire pas encore tiré) : on l'ignore
        return {(t or {}).get("slug") for t in (g.get("homeTeam"), g.get("awayTeam"))} - {None}

    clubs = defaultdict(set)
    for ligue in LIGUES:
        for g in liste.get(ligue, []):
            clubs[saison_de(g["date"])].update(equipes(g))
    for coupe in COUPES:
        liste[coupe] = [g for g in liste.get(coupe, []) if equipes(g) & clubs[saison_de(g["date"])]]
    return liste


def extraire_match(c: Client, gid: str) -> dict:
    jeu = lambda q: c.appel(q, {"id": gid})["football"]["game"]  # noqa: E731
    meta = jeu(Q_MATCH)
    stats = [s for s in jeu(Q_JOUEURS_STATS)["playerGameScores"] if s]
    detail = [d for d in jeu(Q_JOUEURS_DETAIL)["playerGameScores"] if d]
    return {"id": gid, "extrait_le": iso(maintenant()), "meta": meta, "stats": stats, "detail": detail}


def completer_categories(c: Client, brut: dict, chemin: str) -> dict:
    """Catégorie de chaque stat, par poste : lue sur un joueur du poste, seulement pour les stats pas encore
    connues de ce poste. Une stat toujours absente après lecture est notée UNKNOWN (signalée au rapport)."""
    cats = lire_json(chemin, {})
    candidats = defaultdict(list)
    for d in brut["detail"]:
        connues = cats.get(d["positionTyped"], {})
        if any(l["stat"] not in connues for l in d["detailedScore"]):
            candidats[d["positionTyped"]].append(d["footballPlayer"]["slug"])
    for poste, slugs in candidats.items():
        du_poste = cats.setdefault(poste, {})
        for slug in slugs[:3]:                       # au plus 3 essais par poste
            noeuds = c.appel(Q_CATEGORIES, {"s": slug})["anyPlayer"]["allPlayerGameScores"]["nodes"]
            if noeuds and noeuds[0]["positionTyped"] == poste:
                du_poste.update({l["stat"]: l["category"] for l in noeuds[0]["detailedScore"]})
                break
        for d in brut["detail"]:
            if d["positionTyped"] == poste:
                for l in d["detailedScore"]:
                    du_poste.setdefault(l["stat"], "UNKNOWN")
    if candidats:
        ecrire_atomique(chemin, cats, compresse=False)
    return cats


def extraire(args) -> int:
    fa.PAUSE = args.pause
    c = Client(None)                      # le cache, c'est le brut : pas de cache par requête
    t = maintenant()
    for sig in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, sig):
            signal.signal(getattr(signal, sig), demander_arret)
    chemin_erreurs = os.path.join(args.brut, "erreurs.json")
    chemin_etat = os.path.join(args.brut, "etat.json")
    chemin_cats = os.path.join(args.brut, "categories.json")

    with Verrou(os.path.join(args.brut, "extraction.verrou")) as verrou:
        st = c.appel(fa.Q_SET)["cardSet"]["currentSet"]
        du_set = sorted(x["slug"] for x in st["availableCompetitions"])
        if du_set != sorted(LIGUES):
            print("Attention : le set %s porte sur %s, pas sur les 4 ligues prévues." % (st["slug"], du_set))
        liste = filtrer_coupes({comp: lister_matchs(c, comp) for comp in DU_SET})
        ecrire_atomique(os.path.join(args.brut, "liste_matchs.json.gz"),
                        {"lu_le": iso(t), "set": st["slug"], "matchs": liste})

        a_faire = []
        for ligue, matchs in liste.items():
            joues = [g for g in matchs if g["statusTyped"] == "played" and t - date_utc(g["date"]) >= timedelta(hours=args.delai)]
            if args.essai:
                par_saison = defaultdict(list)
                for g in joues:
                    par_saison[saison_de(g["date"])].append(g)
                joues = [g for s in par_saison for g in fa.echantillonner(par_saison[s], 1)]
            for g in joues:
                s, gid = saison_de(g["date"]), uuid(g["id"])
                ch = chemin_brut(args.brut, s, ligue, gid)
                if args.essai or a_refaire(ch, date_utc(g["date"]), t):
                    a_faire.append((s, g["date"], ligue, gid, ch))
        rang = {s: i for i, s in enumerate(ordre_saisons({x[0] for x in a_faire}, saison_de(iso(t))))}
        a_faire.sort(key=lambda x: x[1], reverse=True)          # dans chaque saison, les matchs récents d'abord
        a_faire.sort(key=lambda x: rang[x[0]])
        print("%d matchs à extraire (%d requêtes), pause %.1f s." % (len(a_faire), 3 * len(a_faire), args.pause),
              flush=True)

        erreurs = lire_json(chemin_erreurs, {})
        faits, a_la_suite, debut = 0, 0, time.time()
        for i, (s, date, ligue, gid, ch) in enumerate(a_faire, 1):
            if ARRET:
                break
            try:
                brut = extraire_match(c, gid)
                cats = completer_categories(c, brut, chemin_cats)
            except Exception as err:  # une erreur sur un match ne bloque pas les autres
                erreurs[gid] = {"ligue": ligue, "saison": s, "date": date, "message": str(err)[:300],
                                "le": iso(maintenant())}
                ecrire_atomique(chemin_erreurs, erreurs, compresse=False)
                a_la_suite += 1
                print("  erreur %s %s : %s" % (date[:10], ligue, str(err)[:120]), flush=True)
                if a_la_suite >= ERREURS_MAX:
                    print("%d matchs en erreur d'affilée : arrêt. Relancer plus tard reprendra ici." % a_la_suite)
                    break
                if a_la_suite % 3 == 0:
                    print("3 erreurs d'affilée : pause de %d min." % (PAUSE_LONGUE // 60), flush=True)
                    attendre(PAUSE_LONGUE)
                continue
            a_la_suite = 0
            if erreurs.pop(gid, None) is not None:
                ecrire_atomique(chemin_erreurs, erreurs, compresse=False)
            brut.update(ligue=ligue, saison=s)
            ecrire_atomique(ch, brut)
            faits += 1
            verrou.rafraichir()
            ecoule = time.time() - debut
            restants = len(a_faire) - i
            fin = maintenant() + timedelta(seconds=ecoule / faits * restants)
            etat = {"lancement": iso(t), "mis_a_jour": iso(maintenant()), "essai": args.essai,
                    "faits": faits, "restants": restants, "erreurs": len(erreurs), "requetes": c.requetes,
                    "recus_429": c.tentatives_429, "complexite_max": max(c.complexites, default=None),
                    "fin_estimee": iso(fin), "dernier": "%s %s %s" % (date[:10], ligue, gid)}
            ecrire_atomique(chemin_etat, etat, compresse=False)
            if args.essai:
                a = analyser(brut, cats)[1]
                joue = [x for x in a if x["minutes"]]
                print("  %d-%02d %-22s %s : %d fiches, %d ont joué, détail %d, recalcul exact %d, sans équipe %d"
                      % (s, (s + 1) % 100, ligue, date[:10], len(a), len(joue),
                         sum(x["recalcul_ok"] is not None for x in joue), sum(bool(x["recalcul_ok"]) for x in joue),
                         sum(x["equipe"] is None for x in a)), flush=True)
            elif faits % 25 == 0 or restants == 0:
                print("%s  %d faits, %d restants, %d erreurs, 429 : %d, complexité max %s, fin vers %s UTC"
                      % (maintenant().strftime("%H:%M"), faits, restants, len(erreurs), c.tentatives_429,
                         etat["complexite_max"], fin.strftime("%d/%m %H:%M")), flush=True)

    print("Terminé : %d matchs enregistrés, %d en erreur, %d requêtes, complexité max %s / %d."
          % (faits, len(erreurs), c.requetes, max(c.complexites, default="—"), fa.COMPLEXITE_MAX), flush=True)
    return 0 if not erreurs else 1


# --------------------------------------------------------------------------
# Lecture d'un match brut (sans réseau)
# --------------------------------------------------------------------------

def score_attendu(niveau: float, aa: float) -> float:
    """Decisive + AA, borné à [0, 100] ; un AA négatif ne retire rien à un joueur décisif (niveau > 35)."""
    attendu = niveau + aa
    if niveau > 35:
        attendu = max(attendu, niveau)
    return min(max(attendu, 0.0), 100.0)


def analyser(brut: dict, categories: dict | None = None) -> tuple[dict, list[dict]]:
    """Une ligne `matchs` et les lignes `apparitions` (une par joueur sur la feuille)."""
    m = brut["meta"]
    dom, ext = m["homeTeam"]["slug"], m["awayTeam"]["slug"]
    hs, aws = m.get("homeStats") or {}, m.get("awayStats") or {}
    match = {
        "id": brut["id"], "ligue": brut["ligue"], "saison": brut["saison"], "date": m["date"],
        "statut": m["statusTyped"], "couverture": m["coverageStatus"], "faible_couverture": int(bool(m["lowCoverage"])),
        "dom": dom, "ext": ext, "buts_dom": m["homeGoals"], "buts_ext": m["awayGoals"],
        "compo_dom": int(bool((m.get("homeFormation") or {}).get("startingLineupAvailable"))),
        "compo_ext": int(bool((m.get("awayFormation") or {}).get("startingLineupAvailable"))),
        "cote_v_dom": hs.get("winOddsBasisPoints"), "cote_nul": hs.get("drawOddsBasisPoints"),
        "cote_v_ext": hs.get("loseOddsBasisPoints"),
        "cs_dom": hs.get("cleanSheetOdds"), "cs_ext": aws.get("cleanSheetOdds"),
        "trois_buts_dom": hs.get("threeGoalsOdds"), "trois_buts_ext": aws.get("threeGoalsOdds"),
        "extrait_le": brut["extrait_le"],
    }
    details = {d["footballPlayer"]["slug"]: d for d in brut["detail"]}
    apparitions = []
    for s in brut["stats"]:
        slug = s["footballPlayer"]["slug"]
        pgs = s.get("footballPlayerGameStats") or {}
        d = details.get(slug) or {}
        equipe = (pgs.get("anyTeam") or {}).get("slug")
        a = {
            "match_id": brut["id"], "joueur": slug, "equipe": equipe,
            "cote": "dom" if equipe == dom else "ext" if equipe == ext else None,
            "poste": d.get("positionTyped"), "titulaire": int(pgs.get("gameStarted") == 1),
            "minutes": pgs.get("minsPlayed") or 0, "formation_place": pgs.get("formationPlace"),
            "statut_terrain": pgs.get("fieldStatus"), "statut_score": s.get("scoreStatus"),
            "version": s.get("scoringVersion"), "score": d.get("score"), "aa": d.get("allAroundScore"),
            "niveau": None, "projection": s.get("projectedScore"), "recalcul_ok": None, "aa_ok": None,
            "valeurs": {}, "poids": [],
        }
        lignes = d.get("detailedScore") or []
        if lignes:
            aa = 0.0
            for l in lignes:
                if l["stat"] == "level_score":
                    a["niveau"] = l["totalScore"]
                    continue
                cat = (categories or {}).get(a["poste"], {}).get(l["stat"]) or l.get("category") or "?"
                a["valeurs"][l["stat"]] = l["statValue"]
                a["poids"].append((a["poste"], l["stat"], cat, l["points"]))
                if cat not in DECISIVES:
                    aa += l["totalScore"]
            if a["niveau"] is not None and a["score"] is not None:
                a["aa_ok"] = int(abs(aa - a["aa"]) <= TOLERANCE)
                a["recalcul_ok"] = int(abs(score_attendu(a["niveau"], a["aa"]) - a["score"]) <= TOLERANCE)
        apparitions.append(a)
    return match, apparitions


# --------------------------------------------------------------------------
# Construction de la base et du rapport (sans réseau)
# --------------------------------------------------------------------------

COLONNES_MATCH = ["id", "ligue", "saison", "date", "statut", "couverture", "faible_couverture", "dom", "ext",
                  "buts_dom", "buts_ext", "compo_dom", "compo_ext", "cote_v_dom", "cote_nul", "cote_v_ext",
                  "cs_dom", "cs_ext", "trois_buts_dom", "trois_buts_ext", "extrait_le"]
COLONNES_APPARITION = ["match_id", "joueur", "equipe", "cote", "poste", "titulaire", "minutes", "formation_place",
                       "statut_terrain", "statut_score", "version", "score", "aa", "niveau", "projection",
                       "recalcul_ok", "aa_ok"]


def colonne_stat(stat: str) -> str:
    return "s_" + re.sub(r"\W", "_", stat)


def fichiers_bruts(brut: str):
    for racine, _, noms in os.walk(os.path.join(brut, "matchs")):
        for nom in sorted(noms):
            if nom.endswith(".json.gz"):
                yield os.path.join(racine, nom)


def construire(args) -> int:
    matchs, apparitions = [], []
    categories = lire_json(os.path.join(args.brut, "categories.json"), {})
    for chemin in fichiers_bruts(args.brut):
        m, a = analyser(lire_gz(chemin), categories)
        matchs.append(m)
        apparitions.extend(a)
    if not matchs:
        print("Aucun match brut dans %s : lancer d'abord `extraire`." % args.brut)
        return 1
    stats = sorted({k for a in apparitions for k in a["valeurs"]})

    # Barème : (poste, stat, catégorie) → poids → saisons et nombre de lignes
    bareme = defaultdict(lambda: defaultdict(lambda: [set(), 0]))
    saison_du_match = {m["id"]: m["saison"] for m in matchs}
    for a in apparitions:
        for poste, stat, cat, poids in a["poids"]:
            case = bareme[(poste, stat, cat)][poids]
            case[0].add(saison_du_match[a["match_id"]])
            case[1] += 1

    os.makedirs(args.sortie, exist_ok=True)
    chemin_db = os.path.join(args.sortie, "historique.sqlite")
    tmp = chemin_db + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.execute("CREATE TABLE matchs (%s, PRIMARY KEY (id))" % ", ".join(COLONNES_MATCH))
    cols_a = COLONNES_APPARITION + [colonne_stat(s) for s in stats]
    db.execute("CREATE TABLE apparitions (%s, PRIMARY KEY (match_id, joueur))" % ", ".join(cols_a))
    db.execute("CREATE TABLE bareme (poste, stat, categorie, poids, saisons, lignes)")
    db.executemany("INSERT INTO matchs VALUES (%s)" % ",".join("?" * len(COLONNES_MATCH)),
                   [[m[k] for k in COLONNES_MATCH] for m in matchs])
    db.executemany("INSERT OR REPLACE INTO apparitions VALUES (%s)" % ",".join("?" * len(cols_a)),
                   [[a[k] for k in COLONNES_APPARITION] + [a["valeurs"].get(s) for s in stats]
                    for a in apparitions])
    db.executemany("INSERT INTO bareme VALUES (?,?,?,?,?,?)",
                   [(p, s, c, w, ",".join(map(str, sorted(v[0]))), v[1])
                    for (p, s, c), par_poids in sorted(bareme.items()) for w, v in sorted(par_poids.items())])
    db.execute("CREATE INDEX i_joueur ON apparitions (joueur)")
    db.execute("CREATE INDEX i_date ON matchs (date)")
    db.commit()
    db.close()
    os.replace(tmp, chemin_db)

    texte = rapport(matchs, apparitions, bareme, args.brut)
    with open(os.path.join(args.sortie, "rapport_etape2.md"), "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    return 0


def pct(a: int, b: int) -> str:
    return "—" if not b else "%.1f %%" % (100 * a / b)


def rapport(matchs: list[dict], apparitions: list[dict], bareme: dict, brut: str) -> str:
    L = ["# Étape 2 — historique des 4 ligues du set", "",
         "Construit le %s UTC à partir de %d matchs bruts (API anonyme)." % (maintenant().strftime("%Y-%m-%d %H:%M"),
                                                                           len(matchs)), ""]
    courante = saison_de(iso(maintenant()))
    saisons = sorted({m["saison"] for m in matchs})
    par = defaultdict(list)
    for m in matchs:
        par[(m["ligue"], m["saison"])].append(m)

    # 1. Matchs par ligue et saison, et matchs manquants (aller-retour complet attendu sur une saison finie)
    L += ["## 1. Matchs enregistrés", "", "| Ligue | " + " | ".join("%d-%02d" % (s, (s + 1) % 100) for s in saisons)
          + " |", "|---|" + "---|" * len(saisons)]
    manquants = []
    for ligue in DU_SET:
        cases = []
        for s in saisons:
            ms = par[(ligue, s)]
            equipes = sorted({m["dom"] for m in ms} | {m["ext"] for m in ms})
            if s < courante and equipes and ligue in LIGUES:
                attendu = len(equipes) * (len(equipes) - 1)
                vus = {(m["dom"], m["ext"]) for m in ms}
                manquants += ["%s %d-%02d : %s – %s" % (ligue, s, (s + 1) % 100, d, e)
                              for d in equipes for e in equipes if d != e and (d, e) not in vus]
                cases.append("%d / %d" % (len(ms), attendu))
            else:
                cases.append("%d (en cours)" % len(ms) if s >= courante else str(len(ms)))
        L.append("| %s | %s |" % (ligue, " | ".join(cases)))
    L.append("")
    L.append("- Matchs manquants (saisons finies) : %s" % ("; ".join(manquants) if manquants else "aucun"))
    liste = os.path.join(brut, "liste_matchs.json.gz")
    if os.path.exists(liste):
        autres = Counter((ligue, saison_de(g["date"]), g["statusTyped"]) for ligue, gs in lire_gz(liste)["matchs"].items()
                         for g in gs if g["statusTyped"] != "played")
        L.append("- Matchs listés par Sorare mais pas joués : %s" % (
            ", ".join("%s %d-%02d %s : %d" % (l, s, (s + 1) % 100, st, n) for (l, s, st), n in sorted(autres.items()))
            or "aucun"))
    L.append("- Matchs en faible couverture : %d" % sum(m["faible_couverture"] for m in matchs))
    erreurs = lire_json(os.path.join(brut, "erreurs.json"), {})
    L += ["- Matchs en erreur à l'extraction (à relancer) : %d" % len(erreurs), ""]

    # 2. Qualité, par saison
    L += ["## 2. Qualité des fiches joueur", "",
          "| Saison | Fiches | Ont joué | Avec détail | AA = somme | Score = D + AA | Sans équipe | Cotes 1X2 | "
          "Versions du barème | Statuts du score |", "|---|" + "---|" * 9]
    ecarts = []
    for s in saisons:
        ids = {m["id"] for m in matchs if m["saison"] == s}
        a_s = [a for a in apparitions if a["match_id"] in ids]
        joue = [a for a in a_s if a["minutes"]]
        det = [a for a in joue if a["recalcul_ok"] is not None]
        ecarts += [a for a in det if not a["recalcul_ok"]]
        L.append("| %d-%02d | %d | %d | %s | %s | %s | %s | %s | %s | %s |" % (
            s, (s + 1) % 100, len(a_s), len(joue), pct(len(det), len(joue)),
            pct(sum(a["aa_ok"] for a in det), len(det)), pct(sum(a["recalcul_ok"] for a in det), len(det)),
            pct(sum(a["equipe"] is None for a in a_s), len(a_s)),
            pct(sum(m["cote_v_dom"] is not None for m in matchs if m["saison"] == s), len(ids)),
            ", ".join("v%s : %d" % kv for kv in sorted(Counter(a["version"] for a in a_s).items())),
            ", ".join("%s : %d" % kv for kv in sorted(Counter(a["statut_score"] for a in a_s).items()))))
    L.append("")
    if ecarts:
        L.append("- Exemples où score ≠ Decisive + AA : %s" % "; ".join(
            "%s (%s) score %s, niveau %s, AA %s" % (a["joueur"], a["match_id"][:8], a["score"], a["niveau"], a["aa"])
            for a in ecarts[:5]))
        L.append("")

    # 3. Barème
    instables = ["%s/%s : %s" % (p, s, ", ".join("%s (%s)" % (w, ",".join(map(str, sorted(v[0]))))
                                                 for w, v in sorted(par_poids.items())))
                 for (p, s, _), par_poids in sorted(bareme.items()) if len(par_poids) > 1]
    inconnues = sorted({s for (_, s, c) in bareme if c in ("?", "UNKNOWN")})
    L += ["## 3. Barème", "",
          "- %d couples poste × stat, %d stats distinctes." % (len({(p, s) for p, s, _ in bareme}),
                                                              len({s for _, s, _ in bareme})),
          "- Couples avec plusieurs poids : %s" % ("; ".join(instables) if instables else
                                                  "aucun, sur tout l'historique (un seul barème renvoyé)."),
          "- Stats sans catégorie : %s" % (", ".join(inconnues) if inconnues else "aucune."), ""]
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------
# Contrôle d'un score vu à l'époque
# --------------------------------------------------------------------------

def controle(args) -> int:
    chemin_db = os.path.join(args.sortie, "historique.sqlite")
    if not os.path.exists(chemin_db):
        print("Base absente : lancer d'abord `extraire` puis `construire`.")
        return 1
    jour = datetime.strptime(args.date, "%Y-%m-%d")
    bornes = [(jour + timedelta(days=k)).strftime("%Y-%m-%d") for k in (-1, 1)]  # décalage de fuseau
    db = sqlite3.connect(chemin_db)
    lignes = db.execute(
        "SELECT m.date, m.dom, m.buts_dom, m.buts_ext, m.ext, a.poste, a.minutes, a.version, a.niveau, a.aa, a.score "
        "FROM apparitions a JOIN matchs m ON m.id = a.match_id "
        "WHERE a.joueur = ? AND substr(m.date, 1, 10) BETWEEN ? AND ?", (args.joueur, *bornes)).fetchall()
    if not lignes:
        print("Aucun match de %s autour du %s dans la base." % (args.joueur, args.date))
        return 1
    for date, dom, bd, be, ext, poste, mins, version, niveau, aa, score in lignes:
        print("%s %s %s-%s %s : %s, %s min, barème v%s, niveau %s + AA %s = %s (Sorare aujourd'hui)"
              % (date[:16], dom, bd, be, ext, poste, mins, version, niveau, aa, score))
        if score is not None:
            ecart = score - args.score
            print("  vu à l'époque : %s ; écart %+.2f → %s" % (args.score, ecart,
                  "identique : l'historique n'a pas été recalculé, ou le barème n'a pas changé pour ce joueur."
                  if abs(ecart) <= TOLERANCE else
                  "différent : Sorare renvoie l'historique recalculé au barème actuel."))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Étape 2 : historique des 4 ligues du set (API Sorare anonyme)")
    ap.add_argument("--brut", default=BRUT)
    ap.add_argument("--sortie", default=SORTIE)
    sous = ap.add_subparsers(dest="commande", required=True)
    e = sous.add_parser("extraire")
    e.add_argument("--essai", action="store_true", help="1 match par ligue et par saison")
    e.add_argument("--pause", type=float, default=fa.PAUSE, help="secondes entre deux requêtes")
    e.add_argument("--delai", type=float, default=DELAI_MIN.total_seconds() / 3600,
                   help="heures après le match avant de l'extraire (plus court : minutes et compos à jour, score "
                        "peut-être encore révisé ; il est relu ensuite tant qu'il n'est pas définitif)")
    sous.add_parser("construire")
    k = sous.add_parser("controle")
    k.add_argument("joueur")
    k.add_argument("date")
    k.add_argument("score", type=float)
    sys.stdout.reconfigure(encoding="utf-8")
    args = ap.parse_args()
    return {"extraire": extraire, "construire": construire, "controle": controle}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
