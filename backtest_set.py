"""Backtest du set : ce qu'aurait fait l'assistant avec une galerie, créneau de matchs après créneau.

Pour chaque créneau depuis le début du set (coups d'envoi assez proches pour qu'aucun résultat ne tombe entre eux) :
  - cartes disponibles : celles créées avant le premier coup d'envoi du créneau (une carte de pack est créée à
    l'ouverture du pack) ; chaque carte compte pour le prochain match de son joueur ;
  - projections d'avant-match (projections.py), jamais les minutes ni les compos réelles ;
  - offres : pour chaque palier, les 4 meilleures équipes du créneau et la meilleure sur 2 à 8 créneaux ;
  - décision (moteur.py) selon le palier et les vies, puis résolution avec les vrais scores.
Le même parcours est ensuite rejoué des milliers de fois avec des scores tirés dans les projections : c'est
le résultat « à chance égale », qui sépare la méthode de la chance du parcours réel.

Simplifications : une seule action à la fois (on attend la résolution des équipes engagées avant d'en engager
d'autres) ; parmi les équipes d'un même créneau, celles résolues avant la première réussite coûtent leur vie.

Usage :
    python backtest_set.py lancer [--galerie compte1] [--debut 2026-10-30] [--fin-set 2026-12-31]
             [--vous 4,3,3,2,0,0] [--rejeux 2000]
Écrit donnees/backtest/<galerie>/ : rapport.md, niveaux.svg, equipes.csv.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np

import moteur as mo
import projections as pj

HISTO = os.path.join("donnees", "historique")
GALERIE = os.path.join("donnees", "brut", "galerie")
SORTIE = os.path.join("donnees", "backtest")
TIRAGES = 4000
REGARD = 16           # créneaux connus d'avance (calendrier et projections) pour la décision
DUREE_MATCH = timedelta(minutes=115)     # du coup d'envoi au résultat connu


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# --------------------------------------------------------------------------
# Jours de match, cartes disponibles et offres
# --------------------------------------------------------------------------

def preparer_jours(proj: dict) -> tuple[list[str], dict, dict]:
    """Créneaux : une heure de coup d'envoi chacun. Renvoie les créneaux, leur heure et, pour chaque joueur, la
    liste ordonnée de ses matchs (date, match, indice du créneau)."""
    jours = sorted({m["date"] for m in proj.values()})
    indice_date = {d: i for i, d in enumerate(jours)}
    premier = {j: j for j in jours}
    calendrier = defaultdict(list)
    for mid, m in proj.items():
        for joueur in m["joueurs"]:
            calendrier[joueur].append((m["date"], mid, indice_date[m["date"]]))
    for v in calendrier.values():
        v.sort()
    return jours, premier, calendrier


def candidats(cartes: list[dict], proj: dict, calendrier: dict, jours: list[str], i: int, premier: dict,
              fenetre: int, p_min: float = 0.0) -> list[mo.Candidat]:
    """Cartes disponibles au créneau i dont le prochain match tombe dans les `fenetre` créneaux suivants."""
    avant = premier[jours[i]]
    debut_jour = jours[i]
    sortie = []
    for c in cartes:
        if not c.get("creee_le") or c["creee_le"] >= avant:
            continue
        prochain = next((x for x in calendrier.get(c["joueur"], []) if x[0] >= debut_jour), None)
        if prochain is None or prochain[2] >= i + fenetre:
            continue
        d = proj[prochain[1]]["joueurs"][c["joueur"]]
        if d["p_tit"] < p_min:
            continue
        t = d["tirages"]
        h = len(t) // 2
        sortie.append(mo.Candidat(c["carte"], c["joueur"], tuple(c["postes"]), c["bonus"], t[:h], t[h:],
                                  {"match": prochain[1], "date": prochain[0], "jour": prochain[2], "reel": d["reel"]}))
    return sortie


def apres_resultat(jours: list[str], i: int, fin: str) -> int:
    """Créneaux à attendre depuis i avant de connaître le résultat d'un match commencé à `fin` (au moins 1)."""
    pret = (_dt(fin) + DUREE_MATCH).strftime("%Y-%m-%dT%H:%M:%SZ")
    return max(bisect.bisect_left(jours, pret) - i, 1)


def resume(e: dict, i: int, jours: list[str]) -> dict:
    """Équipe construite -> ce dont le backtest a besoin (réel, fin, créneaux avant la décision suivante)."""
    cartes = e["cartes"]
    reel = sum(c.infos["reel"] * (1 + c.bonus) for c in cartes) + mo.CAPITAINE * cartes[e["capitaine"]].infos["reel"]
    return {"cartes": [(c.carte, c.joueur, c.bonus, c.infos["match"], c.infos["date"], c.infos["reel"]) for c in cartes],
            "capitaine": cartes[e["capitaine"]].joueur, "q": e["q"], "moyenne": e["moyenne"], "reel": float(reel),
            "fin": max(c.infos["date"] for c in cartes),
            "duree": apres_resultat(jours, i, max(c.infos["date"] for c in cartes)),
            "total_b": e["total_b"]}


def offres_du_jour(cartes, proj, calendrier, jours, i, premier, p_min: float = 0.0) -> tuple[mo.Offres, dict]:
    nuit = np.zeros((1, mo.PALIERS, mo.VIES))
    mixte = np.zeros((1, mo.K, mo.PALIERS))
    duree = np.ones((1, mo.K, mo.PALIERS), int)
    duree_nuit = np.array([apres_resultat(jours, i, jours[i])])
    rapide = np.zeros((1, mo.K, mo.PALIERS))
    equipes = {"nuit": {}, "mixte": defaultdict(dict), "rapide": defaultdict(dict)}
    c_nuit = candidats(cartes, proj, calendrier, jours, i, premier, 1, p_min)
    c_fen = {f: candidats(cartes, proj, calendrier, jours, i, premier, f, p_min) for f in mo.FENETRES
             if i + f <= len(jours)}
    for p, cible in mo.CIBLES.items():
        lst = [dict(resume(e, i, jours), palier=p) for e in mo.plusieurs(c_nuit, cible, mo.VIES)]
        equipes["nuit"][p] = lst
        for rang, e in enumerate(lst):
            nuit[0, p - 1, rang] = e["q"]
        for k, f in enumerate(mo.FENETRES):
            if f not in c_fen:
                continue
            e = mo.construire(c_fen[f], cible)
            if e is None:
                continue
            forts = {c.joueur for c in e["cartes"]}
            e = dict(resume(e, i, jours), palier=p)
            equipes["mixte"][k][p] = e
            mixte[0, k, p - 1] = e["q"]
            duree[0, k, p - 1] = e["duree"]
            # jeu en parallèle : équipe rapide du créneau, sans les joueurs de l'équipe forte
            r = mo.construire(c_nuit, cible, forts) if e["duree"] > duree_nuit[0] else None
            if r is not None:
                equipes["rapide"][k][p] = dict(resume(r, i, jours), palier=p)
                rapide[0, k, p - 1] = r["q"]
    return mo.Offres(nuit, mixte, duree, duree_nuit, rapide), equipes


# --------------------------------------------------------------------------
# Rejeu du parcours
# --------------------------------------------------------------------------

def tables_de_decision(offres: list[mo.Offres], jours: list[str], fin_set: str, r: np.ndarray) -> list[dict]:
    """Pour chaque créneau : décision de chaque état (palier, vies), calculée avec ce qui était connu alors."""
    cal = (_dt(jours[-1]) - _dt(jours[0])).days + 1
    densite = len(jours) / cal                              # créneaux par jour de calendrier
    apres = max((_dt(fin_set + "T00:00:00Z") - _dt(jours[-1])).days, 0)
    tables = []
    for t in range(len(jours)):
        connues = mo.Offres.empiler(offres[t:t + REGARD])
        passe = offres[max(0, t - 30):t]
        tirage = mo.Offres.empiler(passe) if len(passe) >= 5 else connues
        nb = (len(jours) - t) + int(round(apres * densite))
        v = mo.calculer(connues, tirage, nb, r)
        tables.append({(p, w): mo.decision(connues, v, r, p, w) for p in range(1, mo.PALIERS + 1)
                       for w in range(1, mo.VIES + 1)})
    return tables


def rejouer(tables, equipes, nb_jours: int, issue, politique=None) -> dict:
    """Un parcours. `issue(equipe, t)` dit si une équipe passe ; `politique(t, palier, vies)` remplace le moteur."""
    palier, vies, t = 1, mo.VIES, 0
    gagnes = np.zeros(mo.PALIERS, int)
    echecs = np.zeros(mo.PALIERS, int)
    journal = []
    while t < nb_jours:
        d = politique(t, palier, vies) if politique else tables[t][(palier, vies)]
        if d["type"] == "nuit":
            lst = sorted(equipes[t]["nuit"][palier][:d["n"]], key=lambda e: e["fin"])
            avance = max(d["duree"], 1)
        elif d["type"] == "parallele":
            lst = [equipes[t]["rapide"][d["k"]][palier], equipes[t]["mixte"][d["k"]][palier]]
            avance = max(d["duree"], 1)
        else:
            e = equipes[t]["mixte"][d["k"]].get(palier)
            lst = [e] if e else []
            avance = max(d["duree"], 1)
        for e in lst:
            ok = issue(e, t)
            journal.append((t, palier, vies, e, ok))
            if ok:
                gagnes[palier - 1] += 1
                palier, vies = palier % mo.PALIERS + 1, mo.VIES
                if d["type"] == "parallele" and e is lst[0]:
                    avance = max(d["duree_rapide"], 1)     # la rapide a passé : l'équipe forte est annulée
                break
            vies -= 1
            if vies == 0:
                echecs[palier - 1] += 1
                palier, vies = 1, mo.VIES
                break
        t += avance
    return {"gagnes": gagnes, "echecs": echecs, "journal": journal, "etat": (palier, vies)}


# --------------------------------------------------------------------------
# Sorties
# --------------------------------------------------------------------------

def svg_niveaux(series: list[tuple[str, list[float], str]], titre: str) -> str:
    """Barres groupées par niveau, une couleur par série."""
    L, H, g, b = 760, 360, 60, 40
    maxi = max(max(v) for _, v, _ in series) or 1
    largeur = (L - 2 * g) / mo.PALIERS
    barre = largeur * 0.8 / len(series)
    sc = lambda x: (H - b - 40) * x / (maxi * 1.15)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" font-family="sans-serif" font-size="12">' % (L, H + 30),
           '<rect width="100%" height="100%" fill="white"/>',
           '<text x="%d" y="22" font-size="15" font-weight="bold">%s</text>' % (g, titre)]
    for p in range(mo.PALIERS):
        x0 = g + p * largeur + largeur * 0.1
        for s, (nom, v, couleur) in enumerate(series):
            h = sc(v[p])
            x = x0 + s * barre
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x, H - b - h, barre - 2, h, couleur))
            out.append('<text x="%.1f" y="%.1f" text-anchor="middle">%s</text>'
                       % (x + barre / 2 - 1, H - b - h - 4, ("%d" % v[p]) if float(v[p]).is_integer() else "%.1f" % v[p]))
        out.append('<text x="%.1f" y="%d" text-anchor="middle">Niveau %d (%d)</text>'
                   % (g + p * largeur + largeur / 2, H - b + 18, p + 1, mo.CIBLES[p + 1]))
    for s, (nom, _, couleur) in enumerate(series):
        out.append('<rect x="%d" y="%d" width="12" height="12" fill="%s"/><text x="%d" y="%d">%s</text>'
                   % (g + s * 240, H + 2, couleur, g + s * 240 + 18, H + 12, nom))
    out.append("</svg>")
    return "\n".join(out)


def lancer(args) -> int:
    t0 = time.time()
    with open(os.path.join(GALERIE, args.galerie + ".json"), encoding="utf-8") as f:
        cartes = json.load(f)["cartes"]
    fin_donnees = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
    proj = pj.projeter(HISTO, args.debut, fin_donnees, n=TIRAGES, graine=args.graine)
    jours, premier, calendrier = preparer_jours(proj)
    print("Projections : %d matchs, %d créneaux (%.0f s)" % (len(proj), len(jours), time.time() - t0))

    offres, equipes = [], []
    for i in range(len(jours)):
        o, e = offres_du_jour(cartes, proj, calendrier, jours, i, premier)
        offres.append(o)
        equipes.append(e)
        print("  %s : chance de la meilleure équipe du créneau par palier %s (%.0f s)"
              % (jours[i], " ".join("%.2f" % q for q in o.nuit[0, :, 0]), time.time() - t0))
    r = mo.recompenses()
    tables = tables_de_decision(offres, jours, args.fin_set, r)

    reel = rejouer(tables, equipes, len(jours), lambda e, t: e["reel"] >= mo.CIBLES[e["palier"]])
    rng = np.random.default_rng(args.graine + 1)

    def rejeux(politique=None):
        G, E = np.zeros(mo.PALIERS), np.zeros(mo.PALIERS)
        for _ in range(args.rejeux):
            idx = {}
            def issue(e, t):
                j = idx.setdefault(t, int(rng.integers(len(e["total_b"]))))
                return float(e["total_b"][j]) >= mo.CIBLES[e["palier"]]
            res = rejouer(tables, equipes, len(jours), issue, politique)
            G += res["gagnes"]
            E += res["echecs"]
        return G / args.rejeux, E / args.rejeux

    G_moy, E_moy = rejeux()
    def une_par_jour(t, p, w):
        """Sans stratégie : toujours une équipe, celle qui a le plus de chances de passer, du créneau ou sur
        plusieurs créneaux."""
        o = offres[t]
        k = int(np.argmax(o.mixte[0, :, p - 1]))
        if o.mixte[0, k, p - 1] > o.nuit[0, p - 1, 0]:
            return {"type": "mixte", "n": 1, "k": k, "duree": int(o.duree[0, k, p - 1])}
        return {"type": "nuit", "n": 1, "duree": int(o.duree_nuit[0])}
    G_simple, E_simple = rejeux(une_par_jour)
    reel_simple = rejouer(tables, equipes, len(jours), lambda e, t: e["reel"] >= mo.CIBLES[e["palier"]],
                          une_par_jour)

    vous = [float(x) for x in args.vous.split(",")]
    dossier = os.path.join(SORTIE, args.galerie)
    os.makedirs(dossier, exist_ok=True)
    with open(os.path.join(dossier, "niveaux.svg"), "w", encoding="utf-8") as f:
        f.write(svg_niveaux([("Vous (écran Sorare)", vous, "#7e57c2"),
                             ("Assistant, vrais scores", reel["gagnes"].tolist(), "#26a69a"),
                             ("Assistant, moyenne à chance égale", G_moy.tolist(), "#b2dfdb")],
                            "Niveaux remportés depuis le %s" % args.debut))
    with open(os.path.join(dossier, "equipes.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["creneau", "palier", "vies", "cible", "chance_annoncee", "moyenne_annoncee", "total_reel", "passe",
                    "capitaine", "cartes"])
        for t, p, v, e, ok in reel["journal"]:
            w.writerow([jours[t], p, v, mo.CIBLES[p], "%.3f" % e["q"], "%.1f" % e["moyenne"], "%.1f" % e["reel"],
                        int(ok), e["capitaine"], " | ".join("%s (%+d %%) %.1f" % (c[1], round(100 * c[2]), c[5])
                                                             for c in e["cartes"])])

    # Calibrage de toutes les équipes proposées (tous créneaux, tous paliers), contre les vrais scores
    toutes = [(p, e["q"], e["reel"] >= mo.CIBLES[p]) for eq in equipes for p, lst in eq["nuit"].items() for e in lst]
    toutes += [(p, e["q"], e["reel"] >= mo.CIBLES[p]) for eq in equipes for nom in ("mixte", "rapide")
               for d in eq[nom].values() for p, e in d.items()]
    jouees = reel["journal"]
    q = np.array([e["q"] for *_, e, _ in jouees])
    ok = np.array([o for *_, o in jouees], float)
    L = ["# Backtest du set Divination — galerie %s" % args.galerie, "",
         "Du %s au %s : %d créneaux de matchs (4 championnats, coupes d'Europe et Ligue des "
         "nations). Cartes disponibles à leur date de création, projections d'avant-match seulement. "
         "Fin du set supposée le %s." % (jours[0], jours[-1], len(jours), args.fin_set), "",
         "## Niveaux remportés", "", "![niveaux](niveaux.svg)", "",
         "| | " + " | ".join("Niveau %d" % p for p in range(1, 7)) + " | Total |", "|---|" + "---|" * 7]
    lignes = [("Vous (écran Sorare)", vous), ("Assistant, vrais scores", reel["gagnes"]),
              ("Assistant, moyenne de %d rejeux à chance égale" % args.rejeux, G_moy),
              ("Une équipe par créneau sans stratégie, vrais scores", reel_simple["gagnes"]),
              ("Une équipe par créneau sans stratégie, moyenne des rejeux", G_simple)]
    for nom, v in lignes:
        L.append("| %s | %s | %s |" % (nom, " | ".join(fmt(x) for x in v), fmt(sum(v))))
    L += ["", "Retours au niveau 1 (4 vies perdues au même niveau) :", "",
          "| | " + " | ".join("Niveau %d" % p for p in range(1, 7)) + " |", "|---|" + "---|" * 6]
    for nom, v in (("Assistant, vrais scores", reel["echecs"]), ("Assistant, moyenne des rejeux", E_moy),
                   ("Une équipe par créneau, moyenne des rejeux", E_simple)):
        L.append("| %s | %s |" % (nom, " | ".join(fmt(x) for x in v)))
    euros = lambda v: float(v[4] * 100 + v[5] * 1000)
    L += ["", "Gains en euros (niveaux 5 et 6) : assistant vrais scores %.0f €, moyenne des rejeux %.1f € ; "
          "une équipe par créneau, moyenne des rejeux %.1f €." % (euros(reel["gagnes"]), euros(G_moy), euros(G_simple)),
          "", "État final de l'assistant : niveau %d, %d vies." % reel["etat"], "",
          "## Équipes jouées par l'assistant", "",
          "- %d équipes ; chance annoncée moyenne %.1f %%, réussite réelle %.1f %%." % (len(jouees), 100 * q.mean() if len(q) else 0,
                                                                                      100 * ok.mean() if len(ok) else 0),
          "- Détail équipe par équipe : equipes.csv.", ""]
    for a, b in ((0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)):
        m = (q >= a) & (q < b)
        if m.sum():
            L.append("  - chance annoncée %d–%d %% : %d équipes, %d passées" % (100 * a, min(100 * b, 100), m.sum(), ok[m].sum()))
    L += ["", "## Calibrage de toutes les équipes proposées", "",
          "Toutes les équipes construites (%d), quel que soit le choix du moteur. Elles partagent des joueurs : "
          "l'échantillon est moins riche que son nombre ne le laisse croire." % len(toutes), "",
          "| Chance annoncée | Équipes | Annoncée en moyenne | Réalisée |", "|---|---|---|---|"]
    qa = np.array([x[1] for x in toutes])
    ya = np.array([x[2] for x in toutes], float)
    for a, b in ((0, .02), (.02, .05), (.05, .1), (.1, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)):
        m = (qa >= a) & (qa < b)
        if m.sum():
            L.append("| %g–%g %% | %d | %.1f %% | %.1f %% |" % (100 * a, min(100, 100 * b), m.sum(), 100 * qa[m].mean(),
                                                              100 * ya[m].mean()))
    texte = "\n".join(L) + "\n"
    with open(os.path.join(dossier, "rapport.md"), "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    print("Terminé en %.0f s." % (time.time() - t0))
    return 0


def fmt(x) -> str:
    return "%d" % x if float(x).is_integer() else "%.1f" % x


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Backtest du set foot avec une galerie")
    sous = ap.add_subparsers(dest="commande", required=True)
    l = sous.add_parser("lancer")
    l.add_argument("--galerie", default="compte1")
    l.add_argument("--debut", default="2026-10-30")
    l.add_argument("--fin-set", default="2026-12-31")
    l.add_argument("--vous", default="4,3,3,2,0,0", help="niveaux remportés relevés sur l'écran Sorare")
    l.add_argument("--rejeux", type=int, default=2000)
    l.add_argument("--graine", type=int, default=0)
    args = ap.parse_args()
    return {"lancer": lancer}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
