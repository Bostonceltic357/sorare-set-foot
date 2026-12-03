"""Étape 1 — faisabilité des données foot (cahier des charges, section 7.1).

Question : l'API GraphQL publique de Sorare, en anonyme, donne-t-elle le détail stat par stat des scores foot
sur l'historique (3 saisons) ? Et quels champs serviront au modèle ?

Ce que fait le script, sans aucun identifiant de compte :
  1. télécharge le schéma publié (l'introspection est refusée en anonyme) et vérifie que les champs attendus
     existent (PlayerGameScore, StatScore, PlayerGameStats, Game, FootballTeamGameStats) ;
  2. lit le set foot en cours (dates, compétitions, journées) ;
  3. liste tous les matchs passés des compétitions du set depuis le 1er juillet 2023 (compte par saison) ;
  4. sur un échantillon de matchs par compétition et par saison, lit le détail de chaque joueur et contrôle :
     détail présent, version du barème, total = poids × valeur, AA = somme des stats AA,
     score = Decisive + AA, minutes / titularisation / placement, compo, cotes Sorare du match ;
  5. écrit un rapport (rapport_etape1.md), le barème observé (bareme_observe.csv) et un résumé (resume.json).

Cache local de toutes les réponses (relancer ne refait aucune requête déjà faite).
Aucune dépendance hors bibliothèque standard.

Usage :
    python faisabilite.py [--sortie donnees/faisabilite] [--cache cache/api] [--echantillon 3]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone

URL = "https://api.sorare.com/graphql"
URL_SCHEMA = "https://api.sorare.com/graphql/schema"
AGENT = "sorare-set-foot/0.1 (usage personnel, lecture seule)"
PAUSE = 0.6               # au plus ~100 appels par minute
COMPLEXITE_MAX = 500      # limite anonyme constatée le 03/12/2026 (30 000 avec une clé API, exclue)
DEBUT_HISTORIQUE = "2023-07-01T00:00:00Z"
TAILLE_PAGE = 50
TOLERANCE = 0.15          # écart toléré entre un total recalculé et le total Sorare (arrondis)


# --------------------------------------------------------------------------
# Accès à l'API (classe Client reprise du Set NBA, avec cache disque)
# --------------------------------------------------------------------------

class Client:
    """Client GraphQL anonyme : pause entre requêtes, nouvelle tentative sur 429/5xx, cache disque."""

    def __init__(self, cache: str | None = None) -> None:
        self.cache = cache
        self.requetes = 0
        self.depuis_cache = 0
        self.tentatives_429 = 0
        self.complexites: list[int] = []
        if cache:
            os.makedirs(cache, exist_ok=True)

    def _chemin(self, corps: bytes) -> str | None:
        return os.path.join(self.cache, hashlib.sha1(corps).hexdigest() + ".json") if self.cache else None

    def appel(self, requete: str, variables: dict | None = None) -> dict:
        corps = json.dumps({"query": requete, "variables": variables or {}}, sort_keys=True).encode()
        chemin = self._chemin(corps)
        if chemin and os.path.exists(chemin):
            self.depuis_cache += 1
            with open(chemin, encoding="utf-8") as f:
                return json.load(f)
        attente = 5.0
        for _ in range(6):
            time.sleep(PAUSE)
            req = urllib.request.Request(URL, data=corps,
                                         headers={"Content-Type": "application/json", "User-Agent": AGENT})
            self.requetes += 1
            try:
                with urllib.request.urlopen(req, timeout=60) as rep:
                    brut = rep.read()
                    cx = rep.headers.get("x-gql-complexity")
                    if cx:
                        self.complexites.append(int(cx))
            except urllib.error.HTTPError as err:
                if err.code == 429 or err.code >= 500:
                    self.tentatives_429 += err.code == 429
                    time.sleep(float(err.headers.get("Retry-After") or attente))
                    attente *= 2
                    continue
                brut = err.read()
            donnees = json.loads(brut)
            if donnees.get("errors"):
                raise RuntimeError(donnees["errors"][0].get("message", "erreur GraphQL"))
            if chemin:
                with open(chemin, "w", encoding="utf-8") as f:
                    json.dump(donnees["data"], f)
            return donnees["data"]
        raise RuntimeError("API indisponible après plusieurs tentatives")


def date_utc(texte: str) -> datetime:
    return datetime.fromisoformat(texte.replace("Z", "+00:00"))


def saison_de(texte: str) -> int:
    """Année de début de la saison européenne (juillet → juin)."""
    d = date_utc(texte)
    return d.year if d.month >= 7 else d.year - 1


# --------------------------------------------------------------------------
# 1. Schéma
# --------------------------------------------------------------------------

ATTENDUS = {
    "PlayerGameScore": ["score", "scoreStatus", "scoringVersion", "allAroundScore", "allAroundStats",
                        "decisiveScore", "detailedScore", "positiveDecisiveStats", "negativeDecisiveStats",
                        "positionTyped", "projectedScore", "projection", "scoreTimeline",
                        "footballPlayerGameStats", "footballGame", "footballPlayer"],
    "StatScore": ["stat", "statValue", "points", "totalScore", "category"],
    "PlayerGameStats": ["minsPlayed", "gameStarted", "formationPlace", "fieldStatus", "onGameSheet",
                        "goals", "goalAssist", "yellowCard", "redCard", "cleanSheet", "goalsConceded",
                        "footballPlayingStatusOdds"],
    "Game": ["date", "statusTyped", "coverageStatus", "lowCoverage", "homeGoals", "awayGoals",
             "homeFormation", "awayFormation", "homeStats", "awayStats", "playerGameScores"],
    "FootballTeamGameStats": ["winOddsBasisPoints", "drawOddsBasisPoints", "loseOddsBasisPoints",
                              "cleanSheetOdds", "threeGoalsOdds", "possessionPercentageBasisPoints"],
    "Player": ["allPlayerGameScores", "gameStats", "gameplayTierStars", "activeInjuries", "activeClub"],
    "CardSet": ["availableCompetitions", "matchdays", "currentMatchday", "competitionGames"],
    "CareerStep": ["target", "rewardConfigs", "displayedTypedRules", "engineConfiguration",
                   "maxLineupsCount", "remainingLineupsCount"],
}


def lire_schema(cache: str | None) -> str:
    chemin = os.path.join(cache, "schema.graphql") if cache else None
    if chemin and os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            return f.read()
    req = urllib.request.Request(URL_SCHEMA, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=120) as rep:
        texte = rep.read().decode("utf-8")
    if chemin:
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(texte)
    return texte


def champs_du_type(schema: str, nom: str) -> set[str]:
    m = re.search(r"^(?:type|interface) %s\b[^{]*\{(.*?)^\}" % re.escape(nom), schema, re.S | re.M)
    if not m:
        return set()
    return set(re.findall(r"^  ([a-zA-Z_][a-zA-Z0-9_]*)\s*[(:]", m.group(1), re.M))


def introspection_refusee() -> bool:
    req = urllib.request.Request(URL, data=json.dumps({"query": "{__schema{queryType{name}}}"}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as rep:
            return bool(json.loads(rep.read()).get("errors"))
    except urllib.error.HTTPError:
        return True


# --------------------------------------------------------------------------
# 2-4. Requêtes
# --------------------------------------------------------------------------

Q_SET = """{ cardSet { currentSet(sport: FOOTBALL) { slug name startDate endDate lastGameDate currentMatchday
  customCardEditionNames availableCompetitions { slug name } matchdays { date } } } }"""

Q_MATCHS_PASSES = """query($c: String!, $apres: String) { football { competition(slug: $c) {
  pastGames(first: %d, after: $apres) { pageInfo { endCursor hasNextPage } nodes { id date statusTyped } } } } }
""" % TAILLE_PAGE

# Trois requêtes par match pour rester sous la complexité 500 en anonyme.
Q_MATCH = """query($id: ID!) { football { game(id: $id) { date statusTyped coverageStatus lowCoverage
  homeGoals awayGoals homeTeam { slug } awayTeam { slug }
  homeFormation { startingLineupAvailable startingLineup { slug } bench { slug } }
  awayFormation { startingLineupAvailable }
  homeStats { ... on FootballTeamGameStats { winOddsBasisPoints drawOddsBasisPoints loseOddsBasisPoints
    cleanSheetOdds threeGoalsOdds } }
  awayStats { ... on FootballTeamGameStats { winOddsBasisPoints drawOddsBasisPoints loseOddsBasisPoints
    cleanSheetOdds threeGoalsOdds } } } } }"""

Q_JOUEURS_STATS = """query($id: ID!) { football { game(id: $id) { playerGameScores { ... on PlayerGameScore {
  scoreStatus scoringVersion projectedScore footballPlayer { slug }
  footballPlayerGameStats { minsPlayed gameStarted formationPlace fieldStatus } } } } } }"""

Q_JOUEURS_DETAIL = """query($id: ID!) { football { game(id: $id) { playerGameScores { ... on PlayerGameScore {
  score allAroundScore positionTyped footballPlayer { slug }
  detailedScore { stat statValue points totalScore } } } } } }"""

# Catégorie de chaque stat (POSITIVE_DECISIVE_STAT, GENERAL, ...) : lue une fois, sur un joueur.
Q_CATEGORIES = """query($s: String!) { anyPlayer(slug: $s) { ... on Player {
  allPlayerGameScores(first: 1) { nodes { ... on PlayerGameScore { detailedScore { stat category } } } } } } }"""


def lister_matchs(c: Client, competition: str) -> list[dict]:
    """Matchs passés de la compétition depuis DEBUT_HISTORIQUE, du plus récent au plus ancien."""
    matchs, apres, limite = [], None, date_utc(DEBUT_HISTORIQUE)
    while True:
        page = c.appel(Q_MATCHS_PASSES, {"c": competition, "apres": apres})["football"]["competition"]["pastGames"]
        for g in page["nodes"]:
            if date_utc(g["date"]) < limite:
                return matchs
            matchs.append(g)
        if not page["pageInfo"]["hasNextPage"]:
            return matchs
        apres = page["pageInfo"]["endCursor"]


def echantillonner(matchs: list[dict], n: int) -> list[dict]:
    joues = sorted((g for g in matchs if g["statusTyped"] == "played"), key=lambda g: g["date"])
    if len(joues) <= n:
        return joues
    return [joues[round(i * (len(joues) - 1) / (n - 1))] for i in range(n)] if n > 1 else [joues[len(joues) // 2]]


# --------------------------------------------------------------------------
# Contrôles sur un match
# --------------------------------------------------------------------------

def proba_cotes(stats: dict | None) -> float | None:
    if not stats or stats.get("winOddsBasisPoints") is None:
        return None
    return (stats["winOddsBasisPoints"] + stats["drawOddsBasisPoints"] + stats["loseOddsBasisPoints"]) / 10000


def uuid(gid: str) -> str:
    """`pastGames` renvoie « Game:<uuid> », `football.game(id:)` attend l'uuid seul."""
    return gid.split(":", 1)[-1]


def controler_match(c: Client, gid: str, categories: dict, bareme: dict, saison: int) -> dict:
    gid = uuid(gid)
    meta = c.appel(Q_MATCH, {"id": gid})["football"]["game"]
    stats = c.appel(Q_JOUEURS_STATS, {"id": gid})["football"]["game"]["playerGameScores"]
    detail = c.appel(Q_JOUEURS_DETAIL, {"id": gid})["football"]["game"]["playerGameScores"]
    par_joueur = {s["footballPlayer"]["slug"]: s for s in stats}

    r = Counter()
    ecarts = []
    versions = Counter()
    for d in detail:
        s = par_joueur.get(d["footballPlayer"]["slug"], {})
        pgs = s.get("footballPlayerGameStats") or {}
        versions[s.get("scoringVersion")] += 1
        r["fiches"] += 1
        a_joue = (pgs.get("minsPlayed") or 0) > 0
        if not a_joue:
            continue
        r["ont_joue"] += 1
        r["titulaires"] += pgs.get("gameStarted") == 1   # 1 = titulaire, vide = entré en jeu
        r["placement"] += pgs.get("formationPlace") is not None
        r["proj_sorare"] += (s.get("projectedScore") or 0) > 0
        lignes = d["detailedScore"]
        if not lignes:
            continue
        r["avec_detail"] += 1
        niveau, aa, total_ok = 0.0, 0.0, True
        for l in lignes:
            cat = categories.get(l["stat"], "?")
            if l["stat"] == "level_score":
                niveau = l["totalScore"]
                continue
            if abs(l["points"] * l["statValue"] - l["totalScore"]) > TOLERANCE:
                total_ok = False
            if cat not in ("POSITIVE_DECISIVE_STAT", "NEGATIVE_DECISIVE_STAT"):
                aa += l["totalScore"]
                bareme[(d["positionTyped"], l["stat"], cat)][saison].add(l["points"])
        r["total_egal_poids_x_valeur"] += total_ok
        r["aa_egal_somme"] += abs(aa - d["allAroundScore"]) <= TOLERANCE
        # Score final : Decisive (niveau) + AA, borné entre 0 et 100 ; un AA négatif ne retire rien
        # à un joueur décisif (niveau > 35) — règle du cahier des charges, à confirmer ici.
        attendu = niveau + d["allAroundScore"]
        if niveau > 35:
            attendu = max(attendu, niveau)
        attendu = min(max(attendu, 0.0), 100.0)
        if abs(attendu - d["score"]) <= TOLERANCE:
            r["score_egal_decisive_plus_aa"] += 1
        elif len(ecarts) < 3:
            ecarts.append({"joueur": d["footballPlayer"]["slug"], "score": d["score"], "niveau": niveau,
                           "aa": d["allAroundScore"], "attendu": round(attendu, 2)})

    cotes_dom = proba_cotes(meta.get("homeStats"))
    return {
        "id": gid, "date": meta["date"], "saison": saison, "couverture": meta["coverageStatus"],
        "faible_couverture": meta["lowCoverage"],
        "match": "%s %s-%s %s" % (meta["homeTeam"]["slug"], meta["homeGoals"], meta["awayGoals"],
                                  meta["awayTeam"]["slug"]),
        "compo_dispo": bool(meta["homeFormation"]["startingLineupAvailable"]),
        "cotes_1x2": cotes_dom is not None, "somme_1x2": cotes_dom,
        "cote_clean_sheet": (meta.get("homeStats") or {}).get("cleanSheetOdds") is not None,
        "versions_bareme": dict(versions), "compteurs": dict(r), "ecarts_score": ecarts,
    }


# --------------------------------------------------------------------------
# Rapport
# --------------------------------------------------------------------------

def pct(a: int, b: int) -> str:
    return "—" if not b else "%d %%" % round(100 * a / b)


def main() -> int:
    ap = argparse.ArgumentParser(description="Étape 1 : faisabilité des données foot (API Sorare anonyme)")
    ap.add_argument("--sortie", default=os.path.join("donnees", "faisabilite"))
    ap.add_argument("--cache", default=os.path.join("cache", "api"))
    ap.add_argument("--echantillon", type=int, default=3, help="matchs contrôlés par compétition et par saison")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    os.makedirs(args.sortie, exist_ok=True)
    c = Client(args.cache)
    L: list[str] = []

    def dire(texte: str = "") -> None:
        print(texte)
        L.append(texte)

    dire("# Étape 1 — faisabilité des données foot")
    dire()
    dire("Lancé le %s UTC, API anonyme, sans identifiant de compte." % datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
    dire()

    # 1. Schéma
    dire("## 1. Schéma")
    dire()
    dire("- Introspection refusée en anonyme : %s" % ("oui (schéma lu sur %s)" % URL_SCHEMA if introspection_refusee() else "non"))
    schema = lire_schema(args.cache)
    manquants = {}
    for t, champs in ATTENDUS.items():
        presents = champs_du_type(schema, t)
        absents = [ch for ch in champs if ch not in presents]
        if absents:
            manquants[t] = absents
        dire("- `%s` : %d/%d champs attendus présents%s" % (t, len(champs) - len(absents), len(champs),
             (" ; absents : " + ", ".join(absents)) if absents else ""))
    dire()

    # 2. Set en cours
    st = c.appel(Q_SET)["cardSet"]["currentSet"]
    comps = [x["slug"] for x in st["availableCompetitions"]]
    dire("## 2. Set foot en cours")
    dire()
    dire("- %s (`%s`) : du %s au %s, dernier match %s" % (st["name"], st["slug"], st["startDate"][:10],
         st["endDate"][:10], (st["lastGameDate"] or "?")[:10]))
    dire("- Compétitions : %s" % ", ".join(comps))
    dire("- Journées (`matchdays`) : %d, journée en cours %s" % (len(st["matchdays"]), st["currentMatchday"]))
    dire("- Éditions de cartes : %s" % ", ".join(st["customCardEditionNames"]))
    dire()

    # Catégories des stats
    premier = None
    matchs_par_comp = {}
    for comp in comps:
        matchs_par_comp[comp] = lister_matchs(c, comp)
    for comp in comps:
        for g in matchs_par_comp[comp]:
            if g["statusTyped"] == "played":
                premier = g
                break
        if premier:
            break
    slug_test = c.appel(Q_JOUEURS_STATS, {"id": uuid(premier["id"])})["football"]["game"]["playerGameScores"]
    slug_test = next(s["footballPlayer"]["slug"] for s in slug_test
                     if ((s.get("footballPlayerGameStats") or {}).get("minsPlayed") or 0) > 0)
    noeuds = c.appel(Q_CATEGORIES, {"s": slug_test})["anyPlayer"]["allPlayerGameScores"]["nodes"]
    categories = {l["stat"]: l["category"] for l in noeuds[0]["detailedScore"]}

    # 3. Historique des matchs
    dire("## 3. Matchs passés depuis le 1er juillet 2023")
    dire()
    saisons = sorted({saison_de(g["date"]) for m in matchs_par_comp.values() for g in m})
    dire("| Compétition | " + " | ".join("%d-%02d" % (s, (s + 1) % 100) for s in saisons) + " |")
    dire("|---|" + "---|" * len(saisons))
    for comp in comps:
        n = Counter(saison_de(g["date"]) for g in matchs_par_comp[comp] if g["statusTyped"] == "played")
        dire("| %s | " % comp + " | ".join(str(n.get(s, 0)) for s in saisons) + " |")
    total = sum(1 for m in matchs_par_comp.values() for g in m if g["statusTyped"] == "played")
    dire()
    dire("Total : %d matchs joués. Extraction complète : 3 requêtes par match, soit ~%d requêtes "
         "(~%d min à %.1f s par requête)." % (total, 3 * total, round(3 * total * (PAUSE + 0.4) / 60), PAUSE + 0.4))
    dire()

    # 4. Contrôles sur l'échantillon
    bareme: dict = defaultdict(lambda: defaultdict(set))
    controles = []
    for comp in comps:
        par_saison = defaultdict(list)
        for g in matchs_par_comp[comp]:
            par_saison[saison_de(g["date"])].append(g)
        for s in saisons:
            for g in echantillonner(par_saison[s], args.echantillon):
                res = controler_match(c, g["id"], categories, bareme, s)
                res["competition"] = comp
                controles.append(res)
                print("  contrôlé : %s %s" % (res["date"][:10], res["match"]), file=sys.stderr)

    dire("## 4. Contrôle détaillé (%d matchs par compétition et par saison)" % args.echantillon)
    dire()
    dire("| Saison | Matchs | Joueurs ayant joué | Avec détail | total = poids × valeur | AA = somme | "
         "score = D + AA | Titulaires | Placement | Compo | Cotes 1X2 | Cote CS | Projection Sorare | Barème |")
    dire("|---|" + "---|" * 13)
    for s in saisons:
        cs = [x for x in controles if x["saison"] == s]
        k = Counter()
        v = Counter()
        for x in cs:
            k.update(x["compteurs"])
            v.update({str(a): b for a, b in x["versions_bareme"].items()})
        dire("| %d-%02d | %d | %d | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            s, (s + 1) % 100, len(cs), k["ont_joue"], pct(k["avec_detail"], k["ont_joue"]),
            pct(k["total_egal_poids_x_valeur"], k["avec_detail"]), pct(k["aa_egal_somme"], k["avec_detail"]),
            pct(k["score_egal_decisive_plus_aa"], k["avec_detail"]), pct(k["titulaires"], k["ont_joue"]),
            pct(k["placement"], k["ont_joue"]), pct(sum(x["compo_dispo"] for x in cs), len(cs)),
            pct(sum(x["cotes_1x2"] for x in cs), len(cs)), pct(sum(x["cote_clean_sheet"] for x in cs), len(cs)),
            pct(k["proj_sorare"], k["ont_joue"]), ", ".join("v%s : %d" % kv for kv in sorted(v.items()))))
    dire()
    sommes = [x["somme_1x2"] for x in controles if x["somme_1x2"]]
    if sommes:
        dire("- Cotes 1X2 Sorare : somme des 3 probabilités entre %.2f et %.2f (1,00 = sans marge)."
             % (min(sommes), max(sommes)))
    ecarts = [e for x in controles for e in x["ecarts_score"]]
    if ecarts:
        dire("- Exemples où score ≠ Decisive + AA (règle à préciser) : %s" % json.dumps(ecarts[:5], ensure_ascii=False))
    dire()

    # 5. Barème observé
    instables = []
    with open(os.path.join(args.sortie, "bareme_observe.csv"), "w", encoding="utf-8", newline="") as f:
        f.write("poste;stat;categorie;" + ";".join("poids_%d" % s for s in saisons) + "\n")
        for (poste, stat, cat), par_s in sorted(bareme.items()):
            vals = [";".join(str(p) for p in sorted(par_s[s])) if par_s.get(s) else "" for s in saisons]
            if len({v for v in vals if v}) > 1:
                instables.append("%s/%s" % (poste, stat))
            f.write("%s;%s;%s;%s\n" % (poste, stat, cat, ";".join(vals)))
    dire("## 5. Barème observé")
    dire()
    dire("- %d couples poste × stat AA lus (fichier bareme_observe.csv)." % len(bareme))
    dire("- Poids différents d'une saison à l'autre : %s" % (", ".join(instables) if instables else
         "aucun. Sorare renvoie l'historique avec un barème unique : à vérifier contre un score réel vu à l'époque."))
    dire()
    dire("## Coût")
    dire()
    dire("- Requêtes réseau : %d (+ %d lues dans le cache), 429 reçus : %d, complexité max : %s / %d."
         % (c.requetes, c.depuis_cache, c.tentatives_429, max(c.complexites) if c.complexites else "—", COMPLEXITE_MAX))

    with open(os.path.join(args.sortie, "rapport_etape1.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    with open(os.path.join(args.sortie, "resume.json"), "w", encoding="utf-8") as f:
        json.dump({"set": st, "manquants": manquants, "categories": categories, "controles": controles,
                   "instables": instables}, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
