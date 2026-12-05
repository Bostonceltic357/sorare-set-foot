"""Étape 4, deuxième brique — score All-Around attendu d'un joueur (cahier des charges, sections 3.3 et 3.4).

1. Rythme : pour chaque stat AA, valeur par 90 minutes du joueur, pondérée vers ses matchs récents (demi-vie en
   apparitions) et rétrécie vers la moyenne de son poste (k minutes fictives au rythme du poste), pour qu'un but
   en 20 minutes ne donne pas un rythme absurde. AA attendu = Σ poids du barème × rythme × minutes / 90.
2. Contexte du match : correction linéaire ajustée sur les saisons d'ajustement, à partir de ce que l'adversaire
   concède au poste (rythme d'équipe, même méthode), du domicile et de P(victoire) de l'équipe (cotes).

Tout est calculé avant le match (aucune fuite). Ajustement de la demi-vie et de k sur 2024-25 (validation),
correction de contexte ajustée sur 2023-25, test unique sur 2025-26. Les minutes jouées réelles servent ici
d'hypothèse (« s'il joue m minutes ») : l'incertitude sur les minutes vient de minutes.py.

Usage :
    python rythmes.py evaluer       écrit donnees/historique/rapport_rythmes.md
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
from collections import defaultdict

import numpy as np

SORTIE = os.path.join("donnees", "historique")
POSTES = ["Goalkeeper", "Defender", "Midfielder", "Forward"]
DECISIVES = {"POSITIVE_DECISIVE_STAT", "NEGATIVE_DECISIVE_STAT"}
GRILLE_DEMI_VIE = (8, 15, 30)
GRILLE_K = (180, 450, 900)
MIN_MINUTES_EVAL = 60        # on évalue sur les titulaires restés au moins 60 min


def charger(chemin_db: str, competitions: tuple[str, ...]):
    db = sqlite3.connect("file:%s?mode=ro" % chemin_db.replace("\\", "/"), uri=True)
    bareme = defaultdict(dict)
    for poste, stat, cat, poids in db.execute("SELECT poste, stat, categorie, poids FROM bareme"):
        if cat not in DECISIVES and poids:
            bareme[poste][stat] = poids
    stats = sorted({s for d in bareme.values() for s in d})
    cols = ", ".join("a.s_%s" % s for s in stats)
    marques = ",".join("?" * len(competitions))
    lignes = db.execute(
        "SELECT a.match_id, m.date, m.saison, m.dom, m.ext, a.equipe, a.cote, a.joueur, a.poste, a.titulaire, "
        "a.minutes, a.aa, a.score, %s FROM apparitions a JOIN matchs m ON m.id = a.match_id "
        "WHERE a.minutes > 0 AND a.equipe IS NOT NULL AND m.ligue IN (%s) ORDER BY m.date, a.match_id"
        % (cols, marques), competitions).fetchall()
    W = {p: np.array([bareme[p].get(s, 0.0) for s in stats]) for p in POSTES}
    return stats, W, lignes


def charger_cotes(sortie: str) -> dict:
    """P(victoire) de chaque équipe par match : clôture football-data, sinon cotes Sorare (via la base)."""
    p = {}
    chemin = os.path.join(sortie, "cotes_matchs.csv")
    if os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter=";"):
                if r["p_dom_cloture"]:
                    p[(r["match_id"], "dom")] = float(r["p_dom_cloture"])
                    p[(r["match_id"], "ext")] = float(r["p_ext_cloture"])
    db = sqlite3.connect("file:%s?mode=ro" % os.path.join(sortie, "historique.sqlite").replace("\\", "/"), uri=True)
    for mid, v, e in db.execute("SELECT id, cote_v_dom, cote_v_ext FROM matchs WHERE cote_v_dom IS NOT NULL"):
        p.setdefault((mid, "dom"), v / 10000)
        p.setdefault((mid, "ext"), e / 10000)
    return p


class Rythme:
    """Somme décroissante des valeurs et des minutes, rétrécie vers un rythme de référence."""

    def __init__(self, n: int, demi_vie: float) -> None:
        self.d = 0.5 ** (1 / demi_vie)
        self.v = np.zeros(n)
        self.m = 0.0

    def par90(self, prior: np.ndarray, k: float) -> np.ndarray:
        return (self.v + prior * k / 90) / ((self.m + k) / 90)

    def ajouter(self, valeurs: np.ndarray, minutes: float) -> None:
        self.v = self.v * self.d + valeurs
        self.m = self.m * self.d + minutes


def simuler(stats, W, lignes, demi_vie: float, k: float, prior: dict):
    """Parcourt les apparitions dans l'ordre ; renvoie, par apparition, l'AA attendu par le rythme du joueur et
    le facteur adversaire (AA concédé au poste / moyenne du poste), tous deux calculés avant le match."""
    n = len(stats)
    joueurs = {}
    concede = {}                        # (équipe, poste) -> rythme concédé aux joueurs adverses de ce poste
    sorties = []
    par_match = defaultdict(list)
    for l in lignes:
        par_match[l[0]].append(l)
    for mid in dict.fromkeys(l[0] for l in lignes):
        apps = par_match[mid]
        calcul = []
        for l in apps:
            _, date, saison, dom, ext, equipe, cote, joueur, poste, tit, mins, aa, score = l[:13]
            if poste not in W:
                continue
            v = np.nan_to_num(np.array(l[13:], dtype=float))
            r = joueurs.setdefault(joueur, Rythme(n, demi_vie))
            attendu90 = float(W[poste] @ r.par90(prior[poste], k))
            adv = ext if cote == "dom" else dom
            c = concede.setdefault((adv, poste), Rythme(n, demi_vie))
            facteur = float(W[poste] @ c.par90(prior[poste], k)) / max(float(W[poste] @ prior[poste]), 1e-6)
            sorties.append({"match": mid, "saison": saison, "joueur": joueur, "poste": poste, "cote": cote,
                            "titulaire": tit, "minutes": mins, "aa": aa, "score": score,
                            "attendu": attendu90 * mins / 90, "facteur_adv": facteur})
            calcul.append((joueur, poste, adv, v, mins))
        for joueur, poste, adv, v, mins in calcul:          # mise à jour après le match seulement
            joueurs[joueur].ajouter(v, mins)
            concede[(adv, poste)].ajouter(v, mins)
    return sorties


def priors(stats, lignes, saisons) -> dict:
    tot = {p: np.zeros(len(stats)) for p in POSTES}
    mins = {p: 0.0 for p in POSTES}
    for l in lignes:
        if l[2] in saisons and l[8] in tot:
            tot[l[8]] += np.nan_to_num(np.array(l[13:], dtype=float))
            mins[l[8]] += l[10]
    return {p: tot[p] / (mins[p] / 90) for p in POSTES}


def mesures(y, p):
    e = p - y
    return float(np.mean(np.abs(e))), float(np.sqrt(np.mean(e ** 2))), float(1 - np.sum(e ** 2) / np.sum((y - y.mean()) ** 2))


def evaluer(args) -> int:
    from historique import COUPES, LIGUES, matchs_de
    # Les rythmes avancent avec tous les matchs (coupes comprises) ; l'évaluation reste sur le championnat,
    # comparable au modèle sans coupes et seule partie avec des cotes sur toutes les saisons.
    db = os.path.join(args.sortie, "historique.sqlite")
    stats, W, lignes = charger(db, tuple(LIGUES + COUPES))
    en_ligue = matchs_de(db, LIGUES)
    prior = priors(stats, [l for l in lignes if l[0] in en_ligue], (2023, 2024))
    garder = lambda s, saison: [x for x in s if x["saison"] == saison and x["titulaire"] and x["minutes"] >= MIN_MINUTES_EVAL
                                and x["match"] in en_ligue]

    # 1. Demi-vie et k choisis sur 2024-25
    grille = []
    for hv in GRILLE_DEMI_VIE:
        for k in GRILLE_K:
            s = garder(simuler(stats, W, lignes, hv, k, prior), 2024)
            mae = mesures(np.array([x["aa"] for x in s]), np.array([x["attendu"] for x in s]))[0]
            grille.append((mae, hv, k))
    mae, hv, k = min(grille)
    sim = simuler(stats, W, lignes, hv, k, prior)

    # Référence naïve : moyenne de l'AA sur les 5 dernières apparitions du joueur (ramenée aux minutes)
    histo = defaultdict(list)
    for x in sim:
        h = histo[x["joueur"]][-5:]
        x["naif"] = (sum(a for a, m in h) / sum(m for a, m in h) * x["minutes"]) if h and sum(m for a, m in h) else np.nan
        histo[x["joueur"]].append((x["aa"], x["minutes"]))

    # 2. Contexte : AA ≈ attendu × (a + b·facteur adversaire + c·domicile + d·P(victoire))
    cotes = charger_cotes(args.sortie)
    for x in sim:
        x["p_v"] = cotes.get((x["match"], x["cote"]), np.nan)
    def matrice(s):
        A = np.array([x["attendu"] for x in s])
        return np.column_stack([A, A * np.array([x["facteur_adv"] for x in s]), A * np.array([x["cote"] == "dom" for x in s]),
                                A * np.array([x["p_v"] for x in s])])
    aj = [x for s_ in (2023, 2024) for x in garder(sim, s_) if not np.isnan(x["p_v"])]
    te = [x for x in garder(sim, 2025) if not np.isnan(x["p_v"])]
    coef = {}
    for poste in POSTES:
        a = [x for x in aj if x["poste"] == poste]
        coef[poste], *_ = np.linalg.lstsq(matrice(a), np.array([x["aa"] for x in a]), rcond=None)
    for x in te:
        x["contexte"] = float(matrice([x])[0] @ coef[x["poste"]])

    L = ["# Étape 4 — score All-Around attendu (rythme du joueur et contexte du match)", "",
         "Titulaires restés au moins %d minutes, 4 championnats. Demi-vie et rétrécissement choisis sur 2024-25, "
         "contexte ajusté sur 2023-25, test sur 2025-26 (%d apparitions avec cotes)." % (MIN_MINUTES_EVAL, len(te)), "",
         "- Réglage retenu : demi-vie de %d apparitions, rétrécissement équivalent à %d minutes au rythme du poste." % (hv, k),
         "- Grille (erreur absolue moyenne sur 2024-25) : %s." % ", ".join("demi-vie %d / k %d : %.2f" % (h_, k_, m_)
                                                                          for m_, h_, k_ in sorted(grille, key=lambda g: (g[1], g[2]))), "",
         "## 1. AA du match, à minutes connues (2025-26)", "",
         "| Méthode | Erreur absolue moyenne | Écart quadratique | R² |", "|---|---|---|---|"]
    y = np.array([x["aa"] for x in te])
    naif = np.array([x["naif"] for x in te])
    ok = ~np.isnan(naif)
    for nom, p, m in (("Moyenne des 5 derniers matchs (joueurs avec historique)", naif, ok),
                      ("Rythme du joueur, même échantillon", np.array([x["attendu"] for x in te]), ok),
                      ("Rythme + contexte, même échantillon", np.array([x["contexte"] for x in te]), ok),
                      ("Rythme + contexte, tous les titulaires", np.array([x["contexte"] for x in te]), np.ones_like(ok))):
        L.append("| %s | %.2f | %.2f | %.3f |" % ((nom,) + mesures(y[m], p[m])))
    L += ["", "## 2. Par poste (rythme + contexte)", "", "| Poste | Erreur absolue | R² | Coefficients (attendu, × adversaire, × domicile, × P(victoire)) |",
          "|---|---|---|---|"]
    for poste in POSTES:
        m = np.array([x["poste"] == poste for x in te])
        mae_p, _, r2 = mesures(y[m], np.array([x["contexte"] for x in te])[m])
        L.append("| %s | %.2f | %.3f | %s |" % (poste, mae_p, r2, ", ".join("%+.2f" % c for c in coef[poste])))
    L += ["", "## 3. Calibrage par tranche d'AA annoncé (rythme + contexte)", "",
          "| AA annoncé | Apparitions | Annoncé en moyenne | Réalisé en moyenne |", "|---|---|---|---|"]
    p = np.array([x["contexte"] for x in te])
    for a, b in ((-99, 10), (10, 15), (15, 20), (20, 25), (25, 30), (30, 99)):
        m = (p >= a) & (p < b)
        if m.sum():
            L.append("| %s | %d | %.1f | %.1f |" % ("%s–%s" % (a if a > -99 else "", b if b < 99 else ""), m.sum(), p[m].mean(), y[m].mean()))
    L += ["", "Limites : l'AA d'un match reste très bruité (un R² modeste est normal) ; la distribution autour de "
          "l'attendu et le Decisive Score (buts, passes, clean sheet) viendront ensuite, dans la simulation.", ""]
    texte = "\n".join(L) + "\n"
    with open(os.path.join(args.sortie, "rapport_rythmes.md"), "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Étape 4 : score All-Around attendu")
    ap.add_argument("--sortie", default=SORTIE)
    sous = ap.add_subparsers(dest="commande", required=True)
    sous.add_parser("evaluer")
    sys.stdout.reconfigure(encoding="utf-8")
    args = ap.parse_args()
    return {"evaluer": evaluer}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
