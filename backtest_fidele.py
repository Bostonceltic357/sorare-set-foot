"""Backtest fidèle : ce que l'assistant aurait vu au moment de poser, créneau après créneau.

Différences avec backtest_set.py (audit, critique 2.3) :
  - modèle réajusté chaque semaine (projections faites avec les seuls matchs joués avant le début de la semaine),
    au lieu d'un seul ajustement au début de la période ;
  - premier créneau d'une compo : compos réelles (comme les compos officielles lues 3 h avant le coup d'envoi), les
    remplaçants et absents sont écartés ; créneaux suivants : modèle seul, joueurs à P(titulaire) ≥ 0,70 gardés avec
    leur risque de ne pas jouer (seuil de l'assistant au-delà de 48 h ; pas de RotoWire pour le passé) ;
  - décision : le créneau du jour avec ses compos réelles, les 15 suivants vus comme l'assistant les voit (compos
    supposées connues au premier créneau, sans les connaître), les jours au-delà tirés parmi les créneaux passés.

Chaque équipe construite garde sa chance de passer pour une marge δ de -10 à +30 points (P(total ≥ cible + δ)) :
la marge du recalage se choisit ensuite sans rien reconstruire.

Usage :
    python backtest_fidele.py construire [--periodes set_actuel,...] [--galeries compte1,...]
    python backtest_fidele.py analyser
    python backtest_fidele.py optimiseur [--departs 24]
Périodes passées (avant le set actuel) : cartes actuelles des comptes supposées disponibles (elles n'existaient
pas encore) ; elles servent au calibrage, leurs parcours sont hypothétiques.
Écrit donnees/brut/etude/fidele/ (projections et équipes, local) et donnees/backtest/fidele.md.
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta

import numpy as np

import backtest_set as bt
import moteur as mo
import projections as pj

DOSSIER = os.path.join("donnees", "brut", "etude", "fidele")
RAPPORT = os.path.join("donnees", "backtest", "fidele.md")
PERIODES = {"set_2526": ("2026-03-01", "2026-05-01"), "set_precedent": ("2026-08-28", "2026-10-30"),
            "set_actuel": ("2026-10-30", "2026-12-06")}
GALERIES = ("compte1", "compte2", "compte3")
BLOC_JOURS = 7
SEUIL = 0.70
DELTAS = np.arange(-10, 31)          # marges étudiées, en points


def _j(s: str, d: int) -> str:
    return (datetime.fromisoformat(s) + timedelta(days=d)).strftime("%Y-%m-%d")


def joueurs_des_galeries() -> set:
    out = set()
    for g in GALERIES:
        with open(os.path.join(bt.GALERIE, g + ".json"), encoding="utf-8") as f:
            out |= {c["joueur"] for c in json.load(f)["cartes"]}
    return out


def _alleger(proj: dict, garder: set, champs=("tirages", "tirages_tit", "reel", "p_tit")) -> dict:
    return {mid: dict({k: m[k] for k in ("date", "ligue", "dom", "ext")},
                      joueurs={j: {k: d[k] for k in champs} for j, d in m["joueurs"].items() if j in garder})
            for mid, m in proj.items()}


def titularisations(mids: set) -> dict:
    db = sqlite3.connect("file:%s?mode=ro" % os.path.join(bt.HISTO, "historique.sqlite").replace("\\", "/"), uri=True)
    q = "SELECT match_id, joueur, titulaire FROM apparitions WHERE match_id IN (%s)" % ",".join("?" * len(mids))
    return {(m, j): bool(t) for m, j, t in db.execute(q, tuple(mids))}


def projeter_bloc(debut: str, fin: str, garder: set) -> dict:
    """Projections d'une semaine avec le modèle ajusté avant son début : modèle seul et compos réelles."""
    chemin = os.path.join(DOSSIER, "proj_%s_%s.pkl" % (debut, fin))
    if os.path.exists(chemin):
        with open(chemin, "rb") as f:
            return pickle.load(f)
    modele = pj.projeter(bt.HISTO, debut, fin, n=bt.TIRAGES, graine=1)
    tit = titularisations(set(modele))
    officielle = pj.projeter(bt.HISTO, debut, fin, n=bt.TIRAGES, graine=2,
                             corriger=lambda probas: {k: ((1.0, 0.0) if tit.get(k) else (0.0, v[1]))
                                                      for k, v in probas.items()})
    out = {"modele": _alleger(modele, garder), "officielle": _alleger(officielle, garder, ("tirages", "reel", "p_tit"))}
    os.makedirs(DOSSIER, exist_ok=True)
    with open(chemin, "wb") as f:
        pickle.dump(out, f)
    return out


def projeter_periode(debut: str, fin: str) -> tuple[dict, dict]:
    garder = joueurs_des_galeries()
    modele, officielle = {}, {}
    b = debut
    while b < fin:
        f = min(_j(b, BLOC_JOURS), fin)
        t0 = time.time()
        x = projeter_bloc(b, f, garder)
        modele.update(x["modele"])
        officielle.update(x["officielle"])
        print("  projections %s → %s : %d matchs (%.0f s)" % (b, f, len(x["modele"]), time.time() - t0), flush=True)
        b = f
    return modele, officielle


def vue_reelle(modele: dict, officielle: dict, jour: str) -> dict:
    """Le créneau du jour avec ses compos réelles (titulaires P=1, autres P=0), le reste au modèle."""
    return {mid: (officielle[mid] if m["date"] == jour and mid in officielle else m) for mid, m in modele.items()}


def vue_prevue(modele: dict, jour: str) -> dict:
    """Comme l'assistant voit un créneau à venir : compo supposée connue au premier créneau (au_premier_creneau)."""
    out = {}
    for mid, m in modele.items():
        if m["date"] != jour:
            out[mid] = m
            continue
        out[mid] = dict(m, joueurs={j: (dict(d, tirages=d["tirages_tit"]) if d["p_tit"] >= SEUIL else d)
                                    for j, d in m["joueurs"].items()})
    return out


def _marges(e: dict) -> dict:
    """Remplace les tirages d'une équipe par sa chance de passer pour chaque marge δ."""
    tb = np.asarray(e.pop("total_b"), float)
    e["qd"] = ((tb[None, :] >= mo.CIBLES[e["palier"]] + DELTAS[:, None]).mean(1)).astype(np.float32)
    return e


def _toutes(equipes: dict):
    for lst in equipes["nuit"].values():
        yield from lst
    for nom in ("mixte", "rapide"):
        for d in equipes[nom].values():
            yield from d.values()


def construire_galerie(tache: tuple) -> str:
    sys.stdout.reconfigure(encoding="utf-8")
    nom, galerie = tache
    debut, fin = PERIODES[nom]
    t0 = time.time()
    modele, officielle = projeter_periode(debut, fin)
    jours, premier, cal = bt.preparer_jours(modele)
    with open(os.path.join(bt.GALERIE, galerie + ".json"), encoding="utf-8") as f:
        cartes = json.load(f)["cartes"]
    if nom != "set_actuel":
        # cartes des comptes pas encore créées à ces dates : on les suppose disponibles, pour le calibrage seulement
        cartes = [dict(c, creee_le="2000-01-01T00:00:00Z") for c in cartes]
    reelles, prevues = [], []
    for i in range(len(jours)):
        _, eq = bt.offres_du_jour(cartes, vue_reelle(modele, officielle, jours[i]), cal, jours, i, premier, SEUIL)
        _, ep = bt.offres_du_jour(cartes, vue_prevue(modele, jours[i]), cal, jours, i, premier, SEUIL)
        for e in list(_toutes(eq)) + list(_toutes(ep)):
            _marges(e)
        reelles.append(eq)
        prevues.append(ep)
    chemin = os.path.join(DOSSIER, "equipes_%s_%s.pkl" % (nom, galerie))
    with open(chemin, "wb") as f:
        pickle.dump({"jours": jours, "reelles": reelles, "prevues": prevues}, f)
    return "%s %s : %d créneaux en %.0f s" % (nom, galerie, len(jours), time.time() - t0)


def construire(args) -> int:
    periodes = args.periodes.split(",")
    # projections d'abord, une seule fois par période (partagées par les galeries)
    for nom in periodes:
        print("Projections %s" % nom, flush=True)
        projeter_periode(*PERIODES[nom])
    taches = [(p, g) for p in periodes for g in args.galeries.split(",")]
    with ProcessPoolExecutor(max_workers=min(len(taches), 9)) as ex:
        for msg in ex.map(construire_galerie, taches):
            print(msg, flush=True)
    return 0


# --------------------------------------------------------------------------
# Analyse : calibrage, marge δ, parcours
# --------------------------------------------------------------------------

def indice(marge, palier: int) -> int:
    """Indice dans DELTAS de la marge d'un palier ; marge = (a, b) : δ = a + b × (cible − 360), arrondi."""
    a, b = marge
    return int(np.clip(round(a + b * (mo.CIBLES[palier] - 360)), DELTAS[0], DELTAS[-1]) - DELTAS[0])


def offres_de(equipes: dict, i: int, jours: list, marge) -> mo.Offres:
    """Offres d'un créneau pour une marge (mêmes équipes, chance recalculée)."""
    nuit = np.zeros((1, mo.PALIERS, mo.VIES))
    mixte = np.zeros((1, mo.K, mo.PALIERS))
    duree = np.ones((1, mo.K, mo.PALIERS), int)
    rapide = np.zeros((1, mo.K, mo.PALIERS))
    for p, lst in equipes["nuit"].items():
        for rang, e in enumerate(lst):
            nuit[0, p - 1, rang] = e["qd"][indice(marge, p)]
    for k, dp in equipes["mixte"].items():
        for p, e in dp.items():
            mixte[0, k, p - 1] = e["qd"][indice(marge, p)]
            duree[0, k, p - 1] = e["duree"]
    for k, dp in equipes["rapide"].items():
        for p, e in dp.items():
            rapide[0, k, p - 1] = e["qd"][indice(marge, p)]
    return mo.Offres(nuit, mixte, duree, np.array([bt.apres_resultat(jours, i, jours[i])]), rapide)


def tables(reelles, prevues, jours, marge, r: np.ndarray, fin_set: str) -> list[dict]:
    """Décision à chaque créneau avec ce que l'assistant savait : le créneau du jour réel, la suite prévue."""
    o_r = [offres_de(e, i, jours, marge) for i, e in enumerate(reelles)]
    o_p = [offres_de(e, i, jours, marge) for i, e in enumerate(prevues)]
    densite = len(jours) / ((bt._dt(jours[-1]) - bt._dt(jours[0])).days + 1)
    apres = max((bt._dt(fin_set + "T00:00:00Z") - bt._dt(jours[-1])).days, 0)
    out = []
    for t in range(len(jours)):
        connues = mo.Offres.empiler([o_r[t]] + o_p[t + 1:t + bt.REGARD])
        passe = o_r[max(0, t - 30):t]
        tirage = mo.Offres.empiler(passe) if len(passe) >= 5 else connues
        v = mo.calculer(connues, tirage, (len(jours) - t) + int(round(apres * densite)), r)
        out.append({(p, w): mo.decision(connues, v, r, p, w) for p in range(1, mo.PALIERS + 1)
                    for w in range(1, mo.VIES + 1)})
    return out


def charger() -> dict:
    out = {}
    for nom in PERIODES:
        for g in GALERIES:
            chemin = os.path.join(DOSSIER, "equipes_%s_%s.pkl" % (nom, g))
            if os.path.exists(chemin):
                with open(chemin, "rb") as f:
                    out[(nom, g)] = pickle.load(f)
    return out


def calibrage(donnees: dict, periodes) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Toutes les équipes construites (compos réelles) : chances par marge (N, len(DELTAS)), réussite, palier."""
    Q, Y, P = [], [], []
    for (nom, _), x in donnees.items():
        if nom not in periodes:
            continue
        for eq in x["reelles"]:
            for e in _toutes(eq):
                Q.append(e["qd"])
                Y.append(e["reel"] >= mo.CIBLES[e["palier"]])
                P.append(e["palier"])
    return np.array(Q), np.array(Y, float), np.array(P)


def vraisemblance(q: np.ndarray, y: np.ndarray) -> float:
    q = np.clip(q, 1e-4, 1 - 1e-4)
    return float((y * np.log(q) + (1 - y) * np.log(1 - q)).mean())


def chances(Q, P, marge) -> np.ndarray:
    cibles = np.array([0] + [mo.CIBLES[p] for p in range(1, 7)])[P]
    d = np.clip(np.round(marge[0] + marge[1] * (cibles - 360)), DELTAS[0], DELTAS[-1]).astype(int) - DELTAS[0]
    return Q[np.arange(len(Q)), d]


def ajuster(Q, Y, P) -> tuple:
    """Marge (a, b) de vraisemblance maximale."""
    grille = [(a, b) for a in range(-10, 21) for b in np.arange(0, 0.205, 0.01)]
    return max(grille, key=lambda m: vraisemblance(chances(Q, P, m), Y))


def table_calibrage(q: np.ndarray, y: np.ndarray) -> list[str]:
    L = ["| Chance annoncée | Équipes | Annoncée | Réalisée |", "|---|---|---|---|"]
    for a, b in ((0, .02), (.02, .05), (.05, .1), (.1, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)):
        m = (q >= a) & (q < b)
        if m.sum():
            L.append("| %g–%g %% | %d | %.1f %% | %.1f %% |" % (100 * a, min(100, 100 * b), m.sum(), 100 * q[m].mean(),
                                                              100 * y[m].mean()))
    return L


def table_paliers(Q, Y, P, marges: dict) -> list[str]:
    L = ["| Palier | Équipes | Réalisée | " + " | ".join(marges) + " |", "|---|---|---|" + "---|" * len(marges)]
    for p in range(1, 7):
        m = P == p
        if m.sum():
            L.append("| %d (%d) | %d | %.2f %% | %s |" % (p, mo.CIBLES[p], m.sum(), 100 * Y[m].mean(), " | ".join(
                "%.2f %%" % (100 * chances(Q[m], P[m], mg).mean()) for mg in marges.values())))
    return L


def nom_marge(m) -> str:
    return "δ = %+d %+.2f × (cible − 360)" % (m[0], m[1])


def parcours(tache: tuple) -> str:
    """Un parcours rejoué (vrais scores et rejeux) pour une période, une galerie et la marge du moteur."""
    sys.stdout.reconfigure(encoding="utf-8")
    nom, g, libelle, m, m_vrai, fin_set, rejeux = tache
    with open(os.path.join(DOSSIER, "equipes_%s_%s.pkl" % (nom, g)), "rb") as f:
        x = pickle.load(f)
    jours, reelles, prevues = x["jours"], x["reelles"], x["prevues"]
    r = mo.recompenses()
    rng = np.random.default_rng(0)
    tb = tables(reelles, prevues, jours, m, r, fin_set)
    reel = bt.rejouer(tb, reelles, len(jours), lambda e, t: e["reel"] >= mo.CIBLES[e["palier"]])
    G = np.zeros(mo.PALIERS)
    for _ in range(rejeux):
        G += bt.rejouer(tb, reelles, len(jours), lambda e, t: rng.random() < e["qd"][indice(m_vrai, e["palier"])])["gagnes"]
    G /= rejeux
    euros = lambda v: float(v[4] * 100 + v[5] * 1000 + (v[2] * 10 + v[3] * 30) * mo.VALEUR_GEMME)
    return "| %s | %s | %s | %s | %.0f | %.1f | %.2f / %.3f |" % (
        nom, g, libelle, " ".join(str(int(v)) for v in reel["gagnes"]), euros(reel["gagnes"]), euros(G), G[4], G[5])


def analyser(args) -> int:
    donnees = charger()
    noms = [n for n in PERIODES if any(k[0] == n for k in donnees)]
    zero = (0, 0.0)
    Q, Y, P = calibrage(donnees, noms)
    L = ["# Backtest fidèle : calibrage, marge et parcours", "",
         "Compos réelles au premier créneau, modèle réajusté chaque semaine, suite vue comme l'assistant la voit. "
         "Périodes : %s. Galeries : les 3 comptes (cartes disponibles à leur date de création). Toutes les équipes "
         "construites comptent (%d), qu'elles aient été jouées ou non ; elles partagent des joueurs, l'échantillon "
         "est moins riche que son nombre." % (", ".join("%s (%s → %s)" % (n, *PERIODES[n]) for n in noms), len(Y)),
         "", "## Sans marge", ""] + table_calibrage(chances(Q, P, zero), Y)
    # marge ajustée hors de la période testée
    L += ["", "## Marge ajustée sur les autres périodes, testée sur chacune", "",
          "| Période testée | Marge ajustée sur les autres | Vraisemblance sans / avec | P5 annoncée sans / avec / réalisée "
          "| P6 annoncée sans / avec / réalisée |", "|---|---|---|---|---|"]
    for n in noms:
        autres = [x for x in noms if x != n]
        if not autres:
            continue
        m = ajuster(*calibrage(donnees, autres))
        Qt, Yt, Pt = calibrage(donnees, [n])
        cel = []
        for p in (5, 6):
            k = Pt == p
            cel.append("%.2f / %.2f / %.2f %%" % (100 * chances(Qt[k], Pt[k], zero).mean(),
                                                  100 * chances(Qt[k], Pt[k], m).mean(), 100 * Yt[k].mean()))
        L.append("| %s | %s | %.4f / %.4f | %s | %s |" % (n, nom_marge(m), vraisemblance(chances(Qt, Pt, zero), Yt),
                                                         vraisemblance(chances(Qt, Pt, m), Yt), *cel))
    m_tout = ajuster(Q, Y, P)
    L += ["", "Sur toutes les périodes : %s (marges par palier : %s)." % (
        nom_marge(m_tout), ", ".join("%d : %+d" % (p, DELTAS[indice(m_tout, p)]) for p in range(1, 7))), "",
          "### Par palier, chance moyenne annoncée", ""] + table_paliers(Q, Y, P, {"sans marge": zero, "avec marge": m_tout})
    L += ["", "### Calibrage avec la marge", ""] + table_calibrage(chances(Q, P, m_tout), Y)

    # parcours, moteur sans marge et avec la marge, depuis le palier 1
    L += ["", "## Parcours rejoués (départ palier 1, 4 vies)", "",
          "Vrais scores : un seul parcours, très dépendant de la chance. Rejeux : %d parcours où chaque équipe passe "
          "avec sa chance recalée (marge sur toutes les périodes), la meilleure estimation de ce qu'on peut attendre. "
          "Fin du set : 07/01/2027 pour le set actuel, fin de la période pour les autres (parcours hypothétiques : "
          "cartes actuelles supposées disponibles)." % args.rejeux, "",
          "| Période | Galerie | Moteur | Paliers gagnés 1→6, vrais scores | € vrais scores | € moyens des rejeux | "
          "Paliers 5 / 6 moyens des rejeux |", "|---|---|---|---|---|---|---|"]
    taches = [(nom, g, libelle, m, m_tout, args.fin_set if nom == "set_actuel" else PERIODES[nom][1], args.rejeux)
              for nom, g in sorted(donnees) for libelle, m in (("sans marge", zero), ("avec marge", m_tout))]
    del donnees
    with ProcessPoolExecutor(max_workers=min(len(taches), 12)) as ex:
        for ligne in ex.map(parcours, taches):
            L.append(ligne)
            print(ligne, flush=True)
    texte = "\n".join(L) + "\n"
    os.makedirs(os.path.dirname(RAPPORT), exist_ok=True)
    with open(RAPPORT, "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    return 0


# --------------------------------------------------------------------------
# Optimiseur : recherche actuelle contre départs multiples, chance mesurée sur les tirages b (non vus au choix)
# --------------------------------------------------------------------------

def optimiseur(args) -> int:
    rng = np.random.default_rng(3)
    L = ["", "## Optimiseur : départs multiples", "",
         "Même joueurs candidats, choix sur les tirages a, chance mesurée sur les tirages b (non vus au choix) : "
         "l'écart est donc honnête.", "",
         "| Période | Palier | Équipes comparées | Chance actuelle | Chance %d départs | Gain moyen | Gains > 0,5 pt |"
         % args.departs, "|---|---|---|---|---|---|---|"]
    for nom in args.periodes.split(","):
        modele, officielle = projeter_periode(*PERIODES[nom])
        jours, premier, cal = bt.preparer_jours(modele)
        res = {p: [] for p in (3, 4, 5, 6)}
        for g in GALERIES:
            with open(os.path.join(bt.GALERIE, g + ".json"), encoding="utf-8") as f:
                cartes = json.load(f)["cartes"]
            for i in sorted(rng.choice(len(jours) - 12, size=min(args.creneaux, len(jours) - 12), replace=False)):
                vue = vue_reelle(modele, officielle, jours[i])
                for fen in (1, 4, 9):
                    cands = bt.candidats(cartes, vue, cal, jours, int(i), premier, fen, SEUIL)
                    for p in res:
                        a = mo.construire(cands, mo.CIBLES[p])
                        b = mo.construire(cands, mo.CIBLES[p], departs=args.departs, graine=int(i))
                        if a and b:
                            res[p].append((a["q"], b["q"]))
        for p, v in res.items():
            if not v:
                continue
            v = np.array(v)
            g_ = v[:, 1] - v[:, 0]
            L.append("| %s | %d | %d | %.2f %% | %.2f %% | %+.2f pt | %d |" % (
                nom, p, len(v), 100 * v[:, 0].mean(), 100 * v[:, 1].mean(), 100 * g_.mean(), (g_ > .005).sum()))
            print(L[-1], flush=True)
    with open(RAPPORT.replace(".md", "_optimiseur.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Backtest fidèle du set foot")
    sous = ap.add_subparsers(dest="commande", required=True)
    c = sous.add_parser("construire")
    c.add_argument("--periodes", default=",".join(PERIODES))
    c.add_argument("--galeries", default=",".join(GALERIES))
    a = sous.add_parser("analyser")
    a.add_argument("--fin-set", default="2027-01-07")
    a.add_argument("--rejeux", type=int, default=500)
    o = sous.add_parser("optimiseur")
    o.add_argument("--periodes", default="set_actuel")
    o.add_argument("--departs", type=int, default=24)
    o.add_argument("--creneaux", type=int, default=12)
    args = ap.parse_args()
    return {"construire": construire, "analyser": analyser, "optimiseur": optimiseur}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
