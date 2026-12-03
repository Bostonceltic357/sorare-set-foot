"""Rapport de calibrage (étape 4) : les probabilités annoncées se réalisent-elles à la bonne fréquence ?

1. Journal : les lineups annoncées à 20 % passent-elles environ 20 % du temps ?
   Ne dit quelque chose qu'après deux semaines de passages.
2. Contrôle rétrospectif, disponible tout de suite : on rejoue les soirs déjà joués du set
   avec la galerie d'un compte, et on compare l'annonce du modèle au score réel.

Usage :
    python calibrage.py                         # journal seul
    python calibrage.py --galerie tests/donnees/galerie.json   # ajoute le contrôle rétrospectif
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict

import numpy as np

import historique
import journal
import modele
from faisabilite import CIBLES

TRANCHES = [(0.0, 0.01), (0.01, 0.05), (0.05, 0.15), (0.15, 0.30), (0.30, 0.60), (0.60, 1.0001)]
LIGNES_MINIMUM = 30


SOIRS_POUR_CORRIGER = 10     # en dessous, le calibrage est seulement affiché
DECALAGE_MAX = 0.3           # correction plafonnée, en écarts-types de la banque


def bilan(lignes: list[dict]) -> dict:
    """Résumé du journal pour la page : soirs résolus, passages annoncés et réels, par tranche."""
    resolues = [l for l in lignes if l["score_reel"] != ""]
    q = np.array([float(l["q"]) for l in resolues])
    a = np.array([l["atteint"] == "1" for l in resolues])
    tranches = []
    for bas, haut in TRANCHES:
        m = (q >= bas) & (q < haut) if len(q) else np.zeros(0, bool)
        if m.any():
            tranches.append({"de": bas, "a": min(haut, 1.0), "lineups": int(m.sum()), "annonce": float(q[m].sum()), "reel": int(a[m].sum())})
    return {"soirs": len({l["soir"] for l in resolues}), "lignes": len(resolues),
            "annonce": float(q.sum()), "reel": int(a.sum()), "tranches": tranches}


def decalage(lignes: list[dict], historique_lignes: list[dict], scores15: dict, residus: np.ndarray,
             pas: int = 25) -> float | None:
    """Décalage d des écarts de la banque (en écarts-types) pour que le journal annonce autant de passages qu'il y en a eu.

    Chaque lineup résolue est recalculée avec les projections d'avant-match du relevé et la banque décalée de d.
    Renvoie None si une lineup ne peut pas être recalculée (joueur ou match absent du relevé).
    """
    resolues = [l for l in lignes if l["score_reel"] != ""]
    if not resolues:
        return None
    proj = {(h["match"], h["joueur"]): h["projection"] for h in historique_lignes}
    cas = []
    for l in resolues:
        cles = list(zip(l["matchs"].split("|"), l["joueurs"].split("|")))
        bonus = [float(b) for b in l["bonus"].split("|")]
        if not all(k in proj for k in cles):
            continue
        mus = [proj[k] * b for k, b in zip(cles, bonus)]
        sigmas = [modele.dispersion_brute(scores15.get(k[1], ()), proj[k], k[1]) * b for k, b in zip(cles, bonus)]
        cas.append((mus, sigmas, float(l["cible"]), l["atteint"] == "1"))
    if not cas:
        return None
    reel = sum(x[3] for x in cas)

    def annonce(d):
        return sum(modele.proba_empirique(m, s, c, residus + d) for m, s, c, _ in cas)

    bas, haut = -DECALAGE_MAX, DECALAGE_MAX
    if annonce(haut) <= reel:
        return haut
    if annonce(bas) >= reel:
        return bas
    for _ in range(pas):
        milieu = (bas + haut) / 2
        if annonce(milieu) < reel:
            bas = milieu
        else:
            haut = milieu
    return (bas + haut) / 2


def regler(lignes: list[dict], h: dict) -> dict:
    """Mesure le calibrage et, à partir de SOIRS_POUR_CORRIGER soirs résolus, décale la banque d'écarts (modele.DECALAGE)."""
    modele.DECALAGE = 0.0
    b = bilan(lignes)
    d = decalage(lignes, h["lignes"], h["scores15"], modele.banque_residus(h["lignes"], h["scores15"])) if b["lignes"] else None
    applique = d is not None and b["soirs"] >= SOIRS_POUR_CORRIGER
    if applique:
        modele.DECALAGE = d
    return {**b, "decalage": d, "applique": applique, "soirs_pour_corriger": SOIRS_POUR_CORRIGER}


def table(titre: str, annonces: list[float], atteints: list[bool]) -> None:
    """Par tranche de probabilité annoncée : combien de lineups, combien attendues, combien passées."""
    print("   %s" % titre)
    print("   annoncé          lineups   moyenne annoncée   passages attendus   passages réels   fréquence réelle")
    q, a = np.asarray(annonces, float), np.asarray(atteints, bool)
    for bas, haut in TRANCHES:
        m = (q >= bas) & (q < haut)
        if not m.any():
            continue
        print("   %3.0f %% à %3.0f %%     %5d        %6.2f %%            %6.1f             %4d            %6.2f %%" % (
            100 * bas, 100 * min(haut, 1), m.sum(), 100 * q[m].mean(), q[m].sum(), a[m].sum(), 100 * a[m].mean()))
    print("   ensemble          %5d        %6.2f %%            %6.1f             %4d            %6.2f %%" % (
        len(q), 100 * q.mean(), q.sum(), a.sum(), 100 * a.mean()))


def partie_journal() -> None:
    lignes = journal.lire()
    resolues = [l for l in lignes if l["score_reel"] != ""]
    soirs = {l["soir"] for l in resolues}
    print("== 1. Journal : %d lignes, %d résolues sur %d soirs" % (len(lignes), len(resolues), len(soirs)))
    if len(resolues) < LIGNES_MINIMUM:
        print("   Pas encore assez de résultats pour juger (%d lignes résolues, il en faut au moins %d)." % (
            len(resolues), LIGNES_MINIMUM))
        return
    atteints = [l["atteint"] == "1" for l in resolues]
    table("Distribution réelle des écarts (q retenu)", [float(l["q"]) for l in resolues], atteints)
    table("Formule normale, pour comparaison", [float(l["q_normale"]) for l in resolues], atteints)
    ecarts = [float(l["score_reel"]) - float(l["total_projete"]) for l in resolues]
    print("   Score réel moins total projeté : %+.1f points en moyenne." % np.mean(ecarts))
    if len(soirs) < 14:
        print("   Attention : %d soirs seulement. Le contrôle prévu au cahier des charges demande deux semaines." % len(soirs))


def partie_retrospective(chemin_galerie: str) -> None:
    """Rejoue chaque soir joué avec la galerie fournie. La banque d'écarts exclut le soir rejoué."""
    with open(chemin_galerie, encoding="utf-8") as f:
        g = json.load(f)
    h = historique.charger()
    par_match = defaultdict(dict)
    dates = {}
    for l in h["lignes"]:
        par_match[l["match"]][l["joueur"]] = l
        dates[l["match"]] = l["date"]
    matchs = [{"id": m, "date": dates[m], "domicile": "", "exterieur": "",
               "projections": {j: l["projection"] for j, l in joueurs.items()}} for m, joueurs in par_match.items()]
    # Statuts de blessure de l'époque inconnus : on les ignore, la projection d'avant-match fait foi
    joueurs = {s: {**j, "blessures": []} for s, j in g["joueurs"].items()}

    q_reel, q_normale, atteints, ecarts, premiers = [], [], [], [], defaultdict(list)
    soirs = sorted({modele.soir_de(m["date"]) for m in matchs})
    for soir in soirs:
        residus = modele.banque_residus([l for l in h["lignes"] if modele.soir_de(l["date"]) != soir], h["scores15"])
        cands, _ = modele.candidats_du_soir(g["cartes"], joueurs, matchs, soir)
        for palier, cible in CIBLES.items():
            for rang, lineup in enumerate(modele.meilleures_lineups(cands, cible, residus, etoiles=modele.etoiles_max(soir)), 1):
                score = sum(par_match[c["match"]][c["joueur"]]["score"] * c["bonus"] for c in lineup["cartes"])
                q_reel.append(lineup["q"])
                q_normale.append(lineup["q_normale"])
                atteints.append(score >= cible)
                ecarts.append(score - lineup["total"])
                if rang == 1:
                    premiers[palier].append((soir, lineup["q"], score, lineup["total"]))
    print("== 2. Contrôle rétrospectif : %d soirs rejoués, %d lineups (galerie lue le %s)" % (
        len(soirs), len(q_reel), g["lu_le"][:10]))
    table("Distribution réelle des écarts (q retenu)", q_reel, atteints)
    table("Formule normale, pour comparaison", q_normale, atteints)
    print("   Score réel moins total projeté des lineups choisies : %+.1f points en moyenne." % np.mean(ecarts))
    print("   Meilleure lineup de chaque soir, palier 4 (cible %d) :" % CIBLES[4])
    for soir, q, score, total in premiers[4]:
        print("      %s   annoncé %5.1f %%   projeté %5.1f   réel %5.1f   %s" % (
            soir, 100 * q, total, score, "PASSÉ" if score >= CIBLES[4] else ""))
    print("   Réserves : galerie, étoiles et dispersion d'aujourd'hui appliquées au passé ; blessures de l'époque")
    print("   ignorées ; les lineups d'un même soir et les 6 paliers partagent des joueurs, donc %d lineups ne" % len(q_reel))
    print("   valent pas %d essais indépendants." % len(q_reel))


def main() -> int:
    ap = argparse.ArgumentParser(description="Rapport de calibrage")
    ap.add_argument("--galerie", help="fichier de données enregistrées (lineups.py --enregistrer) pour le contrôle rétrospectif")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    partie_journal()
    if args.galerie:
        partie_retrospective(args.galerie)
    return 0


if __name__ == "__main__":
    sys.exit(main())
