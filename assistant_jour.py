"""Conseil du jour : quelles équipes poser maintenant, avec la galerie et l'état du plateau.

  1. Matchs à venir du set (API publique Sorare) sur les prochains jours, avec leurs cotes.
  2. Projections d'avant-match (projections.py) : effectif de chaque équipe d'après ses derniers matchs, modèle des
     minutes corrigé par les compositions (compos.py) : officielle Sorare si publiée, sinon probable RotoWire.
  3. Équipes par créneau (heure de coup d'envoi) et décision du moteur (moteur.py) pour le palier et les vies
     donnés : jouer maintenant, attendre, équipe sur plusieurs créneaux ou jeu en parallèle.
Sécurité : un joueur n'entre dans une équipe que s'il est titulaire officiel ou s'il a au moins --titulaire-min
de chances d'être titulaire (0,70 par défaut, mesuré : 82 % de ces joueurs commencent). Relancer environ une heure avant chaque créneau : les compos
officielles remplacent alors les probables.

L'outil ne pose aucune équipe (règle 4) : il propose, tu poses toi-même sur Sorare.

Usage :
    $env:SORARE_COMPTE_1 = "<identifiant public>"   (pour relire la galerie ; sinon la dernière lecture sert)
    python assistant_jour.py --palier 5 --vies 4 [--jours 8] [--titulaire-min 0.85] [--fin-set 2027-01-07]
        [--posee "Logan Costa, Jude Bellingham*, Raphinha, Fabian Rieder +63.2"]   (une par équipe déjà posée)
Écrit donnees/conseil/<galerie>.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np

import backtest_set as bt
import compos
import galerie
import minutes as mn
import moteur as mo
import projections as pj
from faisabilite import Client, saison_de
from historique import COUPES, DU_SET, LIGUES

HISTO = os.path.join("donnees", "historique")
AVENIR = os.path.join("donnees", "brut", "avenir")
SORTIE = os.path.join("donnees", "conseil")
NOMS_EDITION = {0.0: "standard", 0.05: "shiny", 0.10: "holo", 0.15: "shiny V1", 0.20: "holo V1/V2", 0.25: "shiny V2",
                0.30: "full art"}

Q_A_VENIR = """query($c: String!, $apres: String) { football { competition(slug: $c) {
  futureGames(first: 30, after: $apres) { pageInfo { endCursor hasNextPage }
  nodes { id date statusTyped homeTeam { slug } awayTeam { slug }
    homeStats { ... on FootballTeamGameStats { winOddsBasisPoints drawOddsBasisPoints loseOddsBasisPoints } } } } } } }"""


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def matchs_a_venir(c: Client, debut: str, fin: str, equipes_du_set: set) -> list[dict]:
    sortie = []
    for comp in DU_SET:
        apres = None
        while True:
            page = c.appel(Q_A_VENIR, {"c": comp, "apres": apres})["football"]["competition"]["futureGames"]
            for g in page["nodes"]:
                if not g or g["statusTyped"] != "scheduled" or not (debut <= g["date"] < fin):
                    continue
                dom, ext = (g.get("homeTeam") or {}).get("slug"), (g.get("awayTeam") or {}).get("slug")
                if not dom or not ext:
                    continue
                if comp in COUPES and not ({dom, ext} & equipes_du_set):
                    continue
                s = g.get("homeStats") or {}
                if not s.get("winOddsBasisPoints"):
                    continue                       # sans cotes, pas de projection
                sortie.append({"id": g["id"].split(":")[-1], "date": g["date"], "ligue": comp, "dom": dom, "ext": ext,
                               "cotes": (s["winOddsBasisPoints"], s["drawOddsBasisPoints"], s["loseOddsBasisPoints"])})
            if not page["pageInfo"]["hasNextPage"] or (page["nodes"] and page["nodes"][-1]["date"] >= fin):
                break
            apres = page["pageInfo"]["endCursor"]
    return sorted(sortie, key=lambda g: g["date"])


def base_avec_avenir(matchs: list[dict]) -> tuple[str, dict]:
    """Copie de la base avec les matchs à venir et l'effectif probable de chaque équipe (joueurs vus dans ses
    3 derniers matchs, à leur dernier poste). Renvoie le dossier et les effectifs."""
    os.makedirs(AVENIR, exist_ok=True)
    chemin = os.path.join(AVENIR, "historique.sqlite")
    shutil.copyfile(os.path.join(HISTO, "historique.sqlite"), chemin)
    shutil.copyfile(os.path.join(HISTO, "cotes_matchs.csv"), os.path.join(AVENIR, "cotes_matchs.csv"))
    db = sqlite3.connect(chemin)
    cols_m = [r[1] for r in db.execute("PRAGMA table_info(matchs)")]
    cols_a = [r[1] for r in db.execute("PRAGMA table_info(apparitions)")]
    effectifs = {}
    for equipe in {g[c] for g in matchs for c in ("dom", "ext")}:
        derniers = [r[0] for r in db.execute(
            "SELECT DISTINCT m.id FROM matchs m JOIN apparitions a ON a.match_id = m.id WHERE a.equipe = ? "
            "ORDER BY m.date DESC LIMIT 3", (equipe,))]
        vus = {}
        for mid in derniers[::-1]:                       # du plus ancien au plus récent : le dernier poste gagne
            for joueur, poste in db.execute("SELECT joueur, poste FROM apparitions WHERE match_id = ? AND equipe = ?",
                                            (mid, equipe)):
                vus[joueur] = poste
        effectifs[equipe] = vus
    for g in matchs:
        m = dict.fromkeys(cols_m)
        m.update({"id": g["id"], "ligue": g["ligue"], "saison": saison_de(g["date"]), "date": g["date"], "statut": "scheduled",
                  "dom": g["dom"], "ext": g["ext"], "cote_v_dom": g["cotes"][0], "cote_nul": g["cotes"][1],
                  "cote_v_ext": g["cotes"][2]})
        db.execute("INSERT OR REPLACE INTO matchs VALUES (%s)" % ",".join("?" * len(cols_m)), [m[k] for k in cols_m])
        for cote in ("dom", "ext"):
            for joueur, poste in effectifs.get(g[cote], {}).items():
                a = dict.fromkeys(cols_a)
                a.update({"match_id": g["id"], "joueur": joueur, "equipe": g[cote], "cote": cote, "poste": poste,
                          "titulaire": 0, "minutes": 0, "statut_terrain": mn.A_VENIR})
                db.execute("INSERT OR REPLACE INTO apparitions VALUES (%s)" % ",".join("?" * len(cols_a)),
                           [a[k] for k in cols_a])
    db.commit()
    db.close()
    return AVENIR, {e: sorted(v) for e, v in effectifs.items()}


def alias_equipes() -> dict:
    alias = {}
    with open(os.path.join(HISTO, "equipes_football_data.csv"), encoding="utf-8") as f:
        next(f)
        for ligne in f:
            _, nom, slug = ligne.rstrip("\n").split(";")
            alias[nom] = slug
    return alias


def lire_galerie(args) -> list[dict]:
    chemin = os.path.join(galerie.BRUT, args.galerie + ".json")
    compte = os.environ.get(args.variable)
    if compte:
        cartes = galerie.lire_editions(Client(None), compte)
        with open(chemin + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"etiquette": args.galerie, "lu_le": iso(datetime.now(timezone.utc)), "cartes": cartes}, f,
                      ensure_ascii=False, indent=1)
        os.replace(chemin + ".tmp", chemin)
        return cartes
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)["cartes"]


def l10(joueur: str, avant: str = "9999") -> str:
    """Moyenne des 10 derniers matchs joués (comme le L10 de Sorare), pour comparer à la projection."""
    db = sqlite3.connect("file:%s?mode=ro" % os.path.join(HISTO, "historique.sqlite").replace("\\", "/"), uri=True)
    h = [r[0] for r in db.execute("SELECT a.score FROM apparitions a JOIN matchs m ON m.id = a.match_id WHERE a.joueur = ? "
                                  "AND a.minutes > 0 AND a.score IS NOT NULL AND m.date < ? ORDER BY m.date DESC LIMIT 10", (joueur, avant))]
    db.close()
    return "L10 %.0f" % np.mean(h) if h else "L10 ?"


ENTETE = ["| Joueur | Carte | Match | Lieu | P(victoire) | Adversaire | L10 | Projeté si titulaire | Titulaire | 75+ |",
          "|---|---|---|---|---|---|---|---|---|---|"]


def ligne_joueur(joueur: str, bonus: float, capitaine: bool, mid: str, proj: dict, sources: dict, heure) -> str:
    """Une ligne de tableau : ce que l'assistant regarde pour ce joueur (forme, lieu, cote, adversaire)."""
    m, d = proj[mid], proj[mid]["joueurs"][joueur]
    adv = d["adversaire"]
    facilite = "facile" if adv >= 1.08 else "difficile" if adv <= 0.92 else "moyen"
    s = d["tirages_tit"]
    return "| %s%s | %s | %s %s–%s | %s | %s | %s (%.2f) | %s | %.0f | %s | %d %% |" % (
        joueur, " **(C)**" if capitaine else "", NOMS_EDITION.get(round(bonus, 2), "+%d %%" % round(100 * bonus)),
        heure(m["date"]), m["dom"].split("-")[0], m["ext"].split("-")[0],
        "domicile" if d["cote"] == "dom" else "extérieur",
        "%d %%" % round(100 * d["p_v"]) if d["p_v"] == d["p_v"] else "?", facilite, adv, l10(joueur)[4:],
        d["si_titulaire"], sources.get((mid, joueur), "%d %% (modèle)" % round(100 * d["p_tit"])),
        round(100 * float((s >= 75).mean())))


def decrire(e: dict, proj: dict, sources: dict, heure) -> list[str]:
    return ENTETE + [ligne_joueur(joueur, bonus, joueur == e["capitaine"], mid, proj, sources, heure)
                     for _, joueur, bonus, mid, _, _ in e["cartes"]]


def lire_posee(texte: str, cartes: list[dict], noms: dict) -> dict:
    """« Logan Costa, Jude Bellingham*, Raphinha, Fabian Rieder +63.2 » : joueurs restant à jouer (* = capitaine)
    et points déjà acquis. Chaque nom est cherché dans les cartes de la galerie (slug ou noms Sorare)."""
    acquis = 0.0
    if "+" in texte:
        texte, a = texte.rsplit("+", 1)
        acquis = float(a.strip().replace(",", "."))
    joueurs = []
    for nom in [x.strip() for x in texte.split(",") if x.strip()]:
        capitaine = nom.endswith("*")
        toks = set(compos.normaliser(nom.rstrip("*")))
        trouves = set()
        for slug in {c["joueur"] for c in cartes}:
            variantes = [slug.split("-")] + [compos.normaliser(x) for x in noms.get(slug, []) if x]
            if any(toks <= set(v) for v in variantes):
                trouves.add(slug)
        if len(trouves) != 1:
            raise SystemExit("--posee : « %s » donne %s dans la galerie ; préciser le nom (prénom compris)."
                             % (nom, sorted(trouves) or "aucun joueur"))
        slug = trouves.pop()
        bonus = sorted({c["bonus"] for c in cartes if c["joueur"] == slug})
        joueurs.append({"joueur": slug, "capitaine": capitaine, "bonus": bonus[-1], "bonus_possibles": bonus})
    return {"texte": texte.strip(), "joueurs": joueurs, "acquis": acquis}


def evaluer_posee(p: dict, proj: dict, calendrier: dict, cible: float, sources: dict, heure) -> tuple[float, list[str]]:
    """Chance qu'une équipe posée atteigne la cible : points acquis + tirages joints des joueurs restants."""
    total, L, lignes = None, [], []
    for j in p["joueurs"]:
        prochain = (calendrier.get(j["joueur"]) or [None])[0]
        if prochain is None:
            L.append("  - %s : aucun match à venir trouvé, compté 0" % j["joueur"])
            continue
        date, mid, _ = prochain
        d, m = proj[mid]["joueurs"][j["joueur"]], proj[mid]
        s = d["tirages"].astype(float)
        part = s * (1 + j["bonus"]) + (mo.CAPITAINE * s if j["capitaine"] else 0.0)
        total = part if total is None else total + part
        lignes.append(ligne_joueur(j["joueur"], j["bonus"], j["capitaine"], mid, proj, sources, heure))
    total = p["acquis"] + (total if total is not None else 0.0)
    # recalage (moteur.marge) au prorata des joueurs qui restent à jouer : il porte sur les tirages, pas sur l'acquis
    q = float(np.mean(total >= cible + mo.marge(cible) * len(lignes) / 5))
    return q, ["Chance %s %% — acquis %.1f, total moyen %.0f, il manque en moyenne %.0f points (cible %d)"
               % (("%.1f" % (100 * q)) if q < 0.1 else round(100 * q), p["acquis"], float(np.mean(total)),
                  max(cible - float(np.mean(total)), 0), cible), ""] + L + ENTETE + lignes


JOURNAL = os.path.join(SORTIE, "journal")


def ecrire_journal(maintenant, proj: dict, cartes: list[dict], sources: dict, compos_: list[dict], autres: list[dict],
                   cible: float, dossier: str = JOURNAL, galerie: str = "compte1") -> str:
    """Prévisions figées avant les matchs, à vérifier après coup (verifier.py) : chaque joueur de la galerie qui a
    un match, et chaque compo proposée ou comparée. La colonne vide « ton_estimation » est à remplir avant les matchs."""
    os.makedirs(dossier, exist_ok=True)
    pile = maintenant.astimezone().strftime("%Y-%m-%d_%Hh%M") + ("" if galerie == "compte1" else "_" + galerie)
    bonus = {}
    for c in cartes:
        bonus[c["joueur"]] = max(bonus.get(c["joueur"], 0.0), c["bonus"])
    lignes = []
    for mid, m in proj.items():
        for j, d in m["joueurs"].items():
            if j not in bonus:
                continue
            st = d["tirages"][d["titulaire"]] if d["titulaire"].any() else d["tirages"]
            lignes.append([mid, m["date"], j, d["poste"], "%.2f" % bonus[j], l10(j, m["date"])[4:], sources.get((mid, j), ""),
                           "%.1f" % d["si_titulaire"], "%.2f" % float((st >= 75).mean()),
                           "%.2f" % float((st >= 90).mean()), ""])
    lignes.sort(key=lambda x: (x[1], x[2]))
    chemin = os.path.join(dossier, pile + "_joueurs.csv")
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["match", "date", "joueur", "poste", "bonus", "l10", "titulaire", "projete_si_titulaire", "p75",
                    "p90", "ton_estimation"])
        w.writerows(lignes)
    equipes_ = [{"nom": "Compo %d de l'assistant" % (k + 1), "chance": e["q"], "moyenne": e["moyenne"], "acquis": 0.0,
                 "joueurs": [{"joueur": c[1], "bonus": c[2], "capitaine": c[1] == e["capitaine"]} for c in e["cartes"]]}
                for k, e in enumerate(compos_)]
    for p in autres:
        equipes_.append({"nom": p["texte"], "acquis": p["acquis"],
                         "joueurs": [{"joueur": j["joueur"], "bonus": j["bonus"], "capitaine": j["capitaine"]}
                                     for j in p["joueurs"]]})
    with open(os.path.join(dossier, pile + "_compos.json"), "w", encoding="utf-8") as f:
        json.dump({"le": iso(maintenant), "cible": cible, "compos": equipes_}, f, ensure_ascii=False, indent=1)
    return chemin


def au_premier_creneau(proj: dict, jour: str, p_min: float) -> dict:
    """Vue des projections pour une compo posée juste avant le créneau `jour` : une compo se fige au premier match
    d'un de ses joueurs. Les joueurs de ce créneau sont connus (compo officielle sortie) : un joueur retenu y est
    compté titulaire. Ceux des créneaux suivants gardent leur risque de ne pas jouer, faute de pouvoir les changer."""
    vue = {}
    for mid, m in proj.items():
        if m["date"] != jour:
            vue[mid] = m
            continue
        vue[mid] = dict(m, joueurs={j: (dict(d, tirages=d["tirages_tit"]) if d["p_tit"] >= p_min else d)
                                    for j, d in m["joueurs"].items()})
    return vue


def preparer(horizon_jours: float) -> dict:
    """Ce qui ne dépend d'aucun compte : matchs à venir, compositions, projections. Calculé une fois par passage."""
    t0 = time.time()
    maintenant = datetime.now(timezone.utc)
    debut, fin = iso(maintenant + timedelta(minutes=5)), iso(maintenant + timedelta(days=horizon_jours))
    c = Client(None)
    db = sqlite3.connect("file:%s?mode=ro" % os.path.join(HISTO, "historique.sqlite").replace("\\", "/"), uri=True)
    # Clubs des 4 ligues cette saison : seuls leurs matchs de coupe (Ligue des champions…) sont gardés
    saison = maintenant.year if maintenant.month >= 7 else maintenant.year - 1
    du_set = {r[0] for r in db.execute("SELECT DISTINCT dom FROM matchs WHERE saison = ? AND ligue IN (%s)"
                                       % ",".join("?" * len(LIGUES)), [saison] + list(LIGUES))}
    if not du_set:
        raise RuntimeError("aucun match de la saison %d en base : historique incomplet, conseils impossibles" % saison)
    dernier = db.execute("SELECT max(date) FROM matchs").fetchone()[0]
    db.close()
    matchs = matchs_a_venir(c, debut, fin, du_set)
    print("%d matchs à venir d'ici le %s (dernier match en base : %s)." % (len(matchs), fin[:10], dernier))
    dossier, effectifs = base_avec_avenir(matchs)

    # Compositions : officielles pour les matchs des 3 prochaines heures, probables RotoWire pour le reste
    officielles = {}
    for g in matchs:
        if g["date"] < iso(maintenant + timedelta(hours=3)):
            o = compos.compo_officielle(c, g["id"])
            if o:
                officielles[g["id"]] = (g, o)
    noms = compos.noms_joueurs(c, [j for eff in effectifs.values() for j in eff])
    rw, perdus = compos.probas_rotowire(sorted({g["ligue"] for g in matchs}), matchs, effectifs, alias_equipes(), noms)
    sources = {}
    loin_de = {g["id"]: g["date"] > iso(maintenant + timedelta(hours=compos.RW_HEURES_ONZE)) for g in matchs}

    def corriger(probas):
        out = {}
        for (mid, joueur), p in probas.items():
            off = None
            if mid in officielles:
                g, o = officielles[mid]
                cote = "dom" if joueur in effectifs.get(g["dom"], []) else "ext"
                off = ("titulaire" if joueur in o[cote]["titulaires"] else
                       "remplacant" if joueur in o[cote]["remplacants"] else "absent")
            pt, pe, src = compos.combiner(p, off, rw.get((mid, joueur)), loin_de.get(mid, False))
            src = "%d %% (%s)" % (round(100 * pt), src)
            out[(mid, joueur)] = (pt, pe)
            sources[(mid, joueur)] = src
        return out

    proj = pj.projeter(dossier, debut, fin, n=bt.TIRAGES, corriger=corriger)
    jours, premier, calendrier = bt.preparer_jours(proj)
    print("Projections : %d matchs, %d créneaux (%.0f s)" % (len(proj), len(jours), time.time() - t0))
    return {"t0": t0, "maintenant": maintenant, "proj": proj, "sources": sources, "perdus": perdus,
            "officielles": officielles, "noms": noms, "jours": jours, "premier": premier, "calendrier": calendrier}


def posee_de(x, cartes: list[dict], noms: dict) -> dict:
    """Équipe posée : texte « Nom, Nom*, ... +acquis » (ligne de commande) ou déjà structurée (page du téléphone)."""
    if isinstance(x, str):
        return lire_posee(x, cartes, noms)
    joueurs = [dict(j, bonus_possibles=[j["bonus"]]) for j in x["joueurs"]]
    return {"texte": x.get("texte") or ", ".join(j["joueur"] + ("*" if j["capitaine"] else "") for j in joueurs),
            "joueurs": joueurs, "acquis": float(x.get("acquis", 0.0)), "id": x.get("id")}


def lancer(args) -> int:
    ctx = preparer(args.jours)
    texte, _ = conseiller(ctx, args, lire_galerie(args))
    os.makedirs(SORTIE, exist_ok=True)
    with open(os.path.join(SORTIE, args.galerie + ".md"), "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    print("(%.0f s)" % (time.time() - ctx["t0"]))
    return 0


def conseiller(ctx: dict, args, cartes: list[dict]) -> tuple[str, dict]:
    """Conseil d'un compte : texte (fiche) et données pour la page du téléphone."""
    maintenant, proj, sources, perdus = ctx["maintenant"], ctx["proj"], ctx["sources"], ctx["perdus"]
    officielles, noms, jours, premier, calendrier = (ctx["officielles"], ctx["noms"], ctx["jours"], ctx["premier"],
                                                     ctx["calendrier"])
    cartes_galerie = list(cartes)
    posees = [posee_de(t, cartes, noms) for t in args.posee]
    comparees = [posee_de(t, cartes, noms) for t in args.comparer]
    engages = {j["joueur"] for p in posees for j in p["joueurs"]}
    cartes = [c for c in cartes if c["joueur"] not in engages]      # cartes déjà posées : indisponibles
    vies_libres = args.vies - len(posees)
    print("%s : galerie %d cartes, %d équipe(s) posée(s)" % (args.galerie, len(cartes), len(posees)))
    offres, equipes = [], []
    limite_rw = iso(maintenant + timedelta(hours=compos.RW_HEURES_ONZE))
    for i in range(len(jours)):
        # créneau lointain : seul le modèle connaît les titulaires ; le jour venu, les compos seront connues,
        # donc un titulaire habituel (--titulaire-min-loin) y compte comme pour un créneau proche
        seuil = args.titulaire_min if jours[i] <= limite_rw else min(args.titulaire_min, args.titulaire_min_loin)
        vue = proj if args.risque_titulaire else au_premier_creneau(proj, jours[i], seuil)
        o, e = bt.offres_du_jour(cartes, vue, calendrier, jours, i, premier, seuil)
        offres.append(o)
        equipes.append(e)
    r = mo.recompenses()
    # au-delà des jours connus, on suppose des créneaux comparables à ceux d'aujourd'hui
    densite = 3.3                                    # créneaux par jour, mesuré sur le backtest
    restants = max((datetime.fromisoformat(args.fin_set + "T23:59:59+00:00") - maintenant).days, 1)
    nb = max(len(jours), int(restants * densite))
    connues = mo.Offres.empiler(offres)
    v = mo.calculer(connues, connues, nb, r)
    d = mo.decision(connues, v, r, args.palier, max(vies_libres, 0))

    heure = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone().strftime("%d/%m %Hh%M")
    cible = mo.CIBLES[args.palier]
    L = ["# Conseil du %s — palier %d (%d pts), %d vie(s)" % (maintenant.astimezone().strftime("%d/%m %Hh%M"),
                                                               args.palier, cible, args.vies), "",
         "Créneau suivant : %s. Joueurs retenus : titulaires officiels ou au moins %d %% de chances d'être titulaire. "
         "Une compo se fige au premier match d'un de ses joueurs : pose-la juste avant, compos officielles sorties ; "
         "les joueurs de ce premier créneau sont alors comptés titulaires, ceux des matchs suivants gardent leur risque."
         % (heure(jours[0]) if jours else "aucun", round(100 * args.titulaire_min)), ""]
    # Les meilleures compos du palier, tous créneaux et toutes durées confondus (une compo se pose à l'avance)
    vues, classement = set(), []
    for i, t in enumerate(equipes):
        lst = list(t["nuit"].get(args.palier, [])) + [x.get(args.palier) for x in t["mixte"].values()] +               [x.get(args.palier) for x in t["rapide"].values()]
        for e in lst:
            if e and frozenset(c_[1] for c_ in e["cartes"]) not in vues:
                vues.add(frozenset(c_[1] for c_ in e["cartes"]))
                classement.append(e)
    classement.sort(key=lambda e: -e["q"])

    # Décision, en euros espérés jusqu'à la fin du set
    vl = max(vies_libres, 0)
    attendre = float(v[1, args.palier - 1, vl]) if vl else float(v[0, args.palier - 1, 0])
    dn = int(connues.duree_nuit[0])
    jouer = -np.inf
    if vl:
        if dn < len(v):
            jouer = float(mo.valeurs_des_actions(connues.nuit[0], v[dn], r)[args.palier - 1, vl, 1])
        mix = mo.valeurs_mixtes(connues.mixte[0], connues.duree[0], v, 0, r)[args.palier - 1, vl]
        jouer = max(jouer, float(np.max(mix)))
    pct = lambda q: ("%.1f %%" % (100 * q)) if q < 0.1 else "%d %%" % round(100 * q)
    vers_page = lambda e: compo_page(e, proj, sources, noms)
    R = {"palier": args.palier, "vies": args.vies, "vies_libres": vl, "cible": cible,
         "valeur_attendre": round(attendre, 2), "valeur_jouer": round(jouer, 2) if jouer > -np.inf else None}
    if not vl:
        R["decision"] = {"type": "aucune_vie", "titre": "Aucune vie libre",
                         "texte": "Toutes tes vies sont engagées dans des équipes posées."}
        L += ["## Décision : aucune vie libre", "", "Toutes tes vies sont engagées dans des équipes posées."]
    elif d["type"] == "nuit" and d["n"] == 0:
        pourquoi = ("Les deux se valent : la meilleure compo reste disponible plus tard, autant la poser juste avant "
                    "son premier match, une fois les compos officielles sorties." if attendre - jouer < 0.5 else
                    "Une vie perdue au palier %d coûte plus que ce que la chance de passer rapporte maintenant : des "
                    "chances comparables ou meilleures reviennent aux créneaux suivants." % args.palier)
        L += ["## Décision : ne rien poser maintenant", "",
              "Valeur espérée d'ici la fin du set : %.1f € en attendant, %.1f € en posant la meilleure compo de ce "
              "créneau. %s Relance avant le prochain créneau." % (attendre, jouer, pourquoi), ""]
        R["decision"] = {"type": "attendre", "titre": "Ne rien poser maintenant", "texte": pourquoi}
    else:
        t = equipes[0]
        if d["type"] == "nuit":
            lst = t["nuit"][args.palier][:d["n"]]
            titre = "poser %d équipe(s) sur le créneau de %s" % (d["n"], heure(jours[0]))
        elif d["type"] == "mixte":
            lst = [t["mixte"][d["k"]][args.palier]]
            titre = "poser une équipe sur plusieurs créneaux (jusqu'à %s)" % heure(lst[0]["fin"])
        else:
            lst = [t["rapide"][d["k"]][args.palier], t["mixte"][d["k"]][args.palier]]
            titre = "jeu en parallèle : une équipe rapide et une équipe forte qui assure le palier"
        L += ["## Décision : %s" % titre, "", "Chance de passer le palier : %s. Valeur espérée %.1f € (contre %.1f € en "
              "attendant)." % (pct(d["passe"]), d["valeur"], attendre), ""]
        R["decision"] = {"type": "poser", "titre": titre[0].upper() + titre[1:], "chance": float(d["passe"]),
                         "valeur": round(float(d["valeur"]), 2), "equipes": [vers_page(e) for e in lst],
                         "texte": "Chance de passer le palier : %s. Valeur espérée %.1f € contre %.1f € en attendant."
                                  % (pct(d["passe"]), d["valeur"], attendre)}
        for k, e in enumerate(lst):
            L += ["### Équipe à poser %d — chance %s, total moyen %.0f (cible %d), fin %s"
                  % (k + 1, pct(e["q"]), e["moyenne"], cible, heure(e["fin"])), ""] + decrire(e, proj, sources, heure) + [""]

    L += ["## Tes meilleures compos pour le palier %d (%d pts)" % (args.palier, cible), "",
          "Classées par chance de dépasser %d. Chaque joueur est projeté avec sa forme (rythme AA et décisifs "
          "récents), le lieu, la cote du match et ce que l'adversaire concède à son poste ; les buts du match sont "
          "simulés ensemble pour les deux équipes, d'où clean sheets et décisifs liés. Adversaire : AA que l'adversaire "
          "laisse au poste, rapporté à la moyenne (pour un gardien, « difficile » veut dire peu d'arrêts à faire, "
          "même si le clean sheet devient plus probable)." % cible, ""]
    for k, e in enumerate(classement[:args.compos]):
        L += ["### Compo %d — chance %s, total moyen %.0f, de %s à %s"
              % (k + 1, pct(e["q"]), e["moyenne"], heure(min(c_[4] for c_ in e["cartes"])), heure(e["fin"])), ""]
        L += decrire(e, proj, sources, heure) + [""]
    R["compos"] = [vers_page(e) for e in classement[:args.compos]]
    R["posees"] = []
    for titre_, liste_ in (("Tes équipes posées", posees), ("Compos à comparer", comparees)):
        if liste_:
            L += ["## %s (même calcul)" % titre_, ""]
            for k, p in enumerate(liste_):
                q, lignes = evaluer_posee(p, proj, calendrier, cible, sources, heure)
                L += ["### %s" % p["texte"], ""] + lignes + [""]
                if liste_ is posees:
                    R["posees"].append({"id": p.get("id"), "texte": p["texte"], "chance": q, "acquis": p["acquis"]})
    if posees:
        L += ["Joueurs des équipes posées retirés de la galerie. Vies libres : %d (%d moins %d équipe(s) posée(s))."
              % (vl, args.vies, len(posees)), ""]
    L += ["## Autres options du créneau", "", "| Option | Chance | Total moyen | Fin |", "|---|---|---|---|"]
    t = equipes[0] if equipes else {"nuit": {}, "mixte": {}}
    for rang, e in enumerate(t["nuit"].get(args.palier, [])):
        L.append("| Équipe %d du créneau | %d %% | %.0f | %s |" % (rang + 1, round(100 * e["q"]), e["moyenne"], heure(e["fin"])))
    for k, f in enumerate(mo.FENETRES):
        e = t["mixte"].get(k, {}).get(args.palier)
        if e:
            L.append("| Sur %d créneaux | %d %% | %.0f | %s |" % (f, round(100 * e["q"]), e["moyenne"], heure(e["fin"])))
    L += ["", "## Meilleure chance par créneau à venir (palier %d)" % args.palier, "", "| Créneau | Seul | Sur plusieurs créneaux |",
          "|---|---|---|"]
    R["creneaux"] = []
    for i, o in enumerate(offres[:24]):
        L.append("| %s | %d %% | %d %% |" % (heure(jours[i]), round(100 * o.nuit[0, args.palier - 1, 0]),
                                           round(100 * o.mixte[0, :, args.palier - 1].max())))
        R["creneaux"].append({"date": jours[i], "seul": float(o.nuit[0, args.palier - 1, 0]),
                              "plusieurs": float(o.mixte[0, :, args.palier - 1].max())})
    if perdus:
        L += ["", "Noms RotoWire non rapprochés (%d), à vérifier si l'un d'eux est dans une équipe proposée : %s."
              % (len(perdus), "; ".join(perdus[:40]))]
    L += ["", "Compos officielles lues : %d match(s). Rappel : l'outil ne pose aucune équipe." % len(officielles), ""]
    journal = ecrire_journal(maintenant, proj, cartes_galerie, sources, classement[:args.compos], posees + comparees, cible,
                             getattr(args, "journal", JOURNAL), args.galerie)
    L += ["Prévisions figées pour vérification : %s (verifier.py après les matchs)." % journal, ""]
    R["officielles"] = len(officielles)
    return "\n".join(L), R


def compo_page(e: dict, proj: dict, sources: dict, noms: dict) -> dict:
    """Une compo pour la page : chance, total moyen et, joueur par joueur, ce que l'assistant regarde."""
    joueurs = []
    for _, joueur, bonus, mid, _, _ in e["cartes"]:
        m, d = proj[mid], proj[mid]["joueurs"][joueur]
        adv = d["adversaire"]
        joueurs.append({
            "joueur": joueur, "nom": next((n for n in noms.get(joueur, []) if n), joueur),
            "edition": NOMS_EDITION.get(round(bonus, 2), "+%d %%" % round(100 * bonus)), "bonus": bonus,
            "capitaine": joueur == e["capitaine"], "poste": d["poste"], "match": mid, "date": m["date"],
            "dom": m["dom"], "ext": m["ext"], "lieu": "domicile" if d["cote"] == "dom" else "extérieur",
            "p_victoire": float(d["p_v"]) if d["p_v"] == d["p_v"] else None,
            "adversaire": "facile" if adv >= 1.08 else "difficile" if adv <= 0.92 else "moyen",
            "l10": l10(joueur)[4:], "projete": round(float(d["si_titulaire"]), 1),
            "titulaire": sources.get((mid, joueur), "%d %% (modèle)" % round(100 * d["p_tit"])),
            "p75": round(float((d["tirages_tit"] >= 75).mean()), 3)})
    return {"chance": float(e["q"]), "moyenne": round(float(e["moyenne"]), 1), "fin": e["fin"],
            "debut": min(c_[4] for c_ in e["cartes"]), "joueurs": joueurs}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Conseil du jour pour le Set foot")
    ap.add_argument("--palier", type=int, required=True)
    ap.add_argument("--vies", type=int, required=True)
    ap.add_argument("--jours", type=float, default=8.0,
                    help="matchs à venir pris en compte (8 jours, comme la NBA : la décision jouer ou attendre voit la suite)")
    ap.add_argument("--titulaire-min-loin", type=float, default=0.70,
                    help="même seuil pour un créneau à plus de 48 h, estimé par le modèle seul (compos encore inconnues)")
    ap.add_argument("--titulaire-min", type=float, default=0.70,
                    help="seuil pour retenir un joueur ; au-dessus, il est compté titulaire")
    ap.add_argument("--risque-titulaire", action="store_true",
                    help="garder le risque de non-titularisation même pour le premier créneau d'une compo")
    ap.add_argument("--fin-set", default="2027-01-07")
    ap.add_argument("--galerie", default="compte1")
    ap.add_argument("--variable", default="SORARE_COMPTE_1")
    ap.add_argument("--comparer", action="append", default=[],
                    help="compo à évaluer sans la compter comme posée (même syntaxe que --posee)")
    ap.add_argument("--compos", type=int, default=5, help="nombre de meilleures compos affichées")
    ap.add_argument("--posee", action="append", default=[],
                    help="équipe déjà posée : « Nom, Nom*, ... +acquis » (* = capitaine, acquis = points déjà marqués)")
    return lancer(ap.parse_args())


if __name__ == "__main__":
    sys.exit(main())
