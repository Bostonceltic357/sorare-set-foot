"""Valeur d'une gemme et d'une essence pour un compte (point ouvert de la section 8).

Une gemme ne se convertit pas en euros : elle vaut ce que les cartes d'un pack ajoutent au gain
espéré du compte. On ouvre donc des packs fictifs, on les ajoute à la galerie réelle, on recalcule
la stratégie et on mesure l'écart. Comme les packs rapportent surtout... des gemmes (paliers 3 et 4
franchis plus souvent), la valeur cherchée est un point fixe : g = gain d'un pack évalué avec g, divisé par son prix.

Usage :
    python valeur_gemme.py --depuis tests/donnees/galerie.json [--tirages 16]
    python valeur_gemme.py <identifiant-public>

Hypothèses : tirage uniforme parmi les joueurs d'un même niveau ; éditions 85 % standard,
13 % shiny, 2 % holo pour toutes les cartes (relevé sur un seul cas) ; missions de collection ignorées.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

import conseil
import historique
import strategie
from faisabilite import Client, lire_joueurs
from lineups import collecter

RACINE = os.path.dirname(os.path.abspath(__file__))
CHEMIN_JOUEURS = os.path.join(RACINE, "donnees", "joueurs_set.json")

# Probabilités par carte, en %, par nombre d'étoiles (section 2 du cahier des charges)
OR = [{5: 1.5, 4.5: 1.5, 4: 7, 3.5: 7, 3: 14, 2.5: 24, 2: 45}] * 2 + [
    {5: 6, 4.5: 3, 4: 19, 3.5: 17, 3: 25, 2.5: 15, 2: 15},
    {5: 14, 4.5: 8, 4: 50, 3.5: 13, 3: 15}]
ARGENT = [{4: 0.5, 3.5: 1, 3: 7.5, 2.5: 18, 2: 45, 1.5: 10, 1: 18}] * 3 + [
    {5: 3.5, 4.5: 1.5, 4: 13, 3.5: 24, 3: 58}]
BRONZE = [{2.5: 4.5, 2: 25.5, 1.5: 10.5, 1: 59.5},
          {2.5: 6, 2: 34, 1.5: 9, 1: 51},
          {3.5: 1.2, 3: 6.8, 2.5: 13.8, 2: 78.2},
          {5: 0.1, 4.5: 0.4, 4: 1.5, 3.5: 2.76, 3: 15.64, 2.5: 11.94, 2: 67.66}]
EDITIONS = [("standard_base", 1.00, 0.85), ("shiny_base", 1.05, 0.13), ("holo_base", 1.10, 0.02)]

ACHATS = {                       # nom -> (pack, nombre de packs, prix, monnaie)
    "1 pack or": (OR, 1, 50, "gemmes"),
    "5 packs argent": (ARGENT, 5, 50, "gemmes"),
    "10 packs bronze": (BRONZE, 10, 10_000, "essences"),
}


def joueurs_du_set(h: dict, d: dict) -> dict:
    """Étoiles et derniers scores de tous les joueurs vus dans les matchs du set (lu une fois, puis gardé)."""
    slugs = {l["joueur"] for l in h["lignes"]} | {s for m in d["matchs"] for s in m["projections"]}
    connus = {}
    if os.path.exists(CHEMIN_JOUEURS):
        with open(CHEMIN_JOUEURS, encoding="utf-8") as f:
            connus = json.load(f)
    manquants = sorted(slugs - set(connus))
    if manquants:
        connus.update(lire_joueurs(Client(), manquants))
        with open(CHEMIN_JOUEURS, "w", encoding="utf-8") as f:
            json.dump(connus, f, ensure_ascii=False)
    return connus


def ouvrir(pack: list[dict], par_niveau: dict[float, list[str]], rng) -> list[dict]:
    cartes = []
    for probas in pack:
        niveaux = [n for n in probas if par_niveau.get(n)]
        p = np.array([probas[n] for n in niveaux], float)
        niveau = niveaux[rng.choice(len(niveaux), p=p / p.sum())]
        e = rng.choice(len(EDITIONS), p=[x[2] for x in EDITIONS])
        cartes.append({"joueur": str(rng.choice(par_niveau[niveau])), "edition": EDITIONS[e][0], "bonus": EDITIONS[e][1]})
    return cartes


def point_fixe(base: dict, variantes: list[dict], nb_soirs: int, prix_gemmes: float, valeur_essence: float = 0.0) -> float:
    """g tel que le gain moyen du pack, évalué avec une gemme à g, vaille g fois son prix."""
    def gain(g: float) -> float:
        r = strategie.recompenses(g, valeur_essence)
        v0 = strategie.calculer(base["connues"], base["tirage"], nb_soirs, r)[0, 0, 4]
        return float(np.mean([strategie.calculer(x["connues"], x["tirage"], nb_soirs, r)[0, 0, 4] for x in variantes]) - v0)
    g = 0.20
    for _ in range(60):
        nouveau = gain(g) / prix_gemmes
        if abs(nouveau - g) < 1e-5:
            break
        g = nouveau
    return g


def main() -> int:
    ap = argparse.ArgumentParser(description="Valeur d'une gemme et d'une essence pour un compte")
    ap.add_argument("slug", nargs="?", default=os.environ.get("SORARE_SLUG"))
    ap.add_argument("--depuis")
    ap.add_argument("--tirages", type=int, default=16, help="ouvertures simulées par type d'achat")
    ap.add_argument("--graine", type=int, default=0)
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.depuis:
        with open(args.depuis, encoding="utf-8") as f:
            d = json.load(f)
    elif args.slug:
        d = collecter(args.slug)
    else:
        ap.error("identifiant public manquant (ou --depuis)")
    h = historique.charger()

    tous = joueurs_du_set(h, d)
    par_niveau: dict[float, list[str]] = {}
    for slug, j in tous.items():
        if j.get("etoiles"):
            par_niveau.setdefault(float(j["etoiles"]), []).append(slug)
    print("Joueurs du set par niveau : " + ", ".join("%.1f★ %d" % (n, len(par_niveau[n])) for n in sorted(par_niveau, reverse=True)))
    possedes = {c["joueur"] for c in d["cartes"]}
    print("Possédés : " + ", ".join("%.1f★ %d/%d" % (n, len(possedes & set(par_niveau[n])), len(par_niveau[n]))
                                    for n in sorted(par_niveau, reverse=True)))

    rng = np.random.default_rng(args.graine)
    debut = time.time()
    base = conseil.preparer({**d, "joueurs": {**tous, **d["joueurs"]}}, h)
    restants, complet = base["nb_soirs"], len(d["jours_de_match"])
    variantes = {}
    for nom, (pack, nombre, _, _) in ACHATS.items():
        variantes[nom] = []
        for _ in range(args.tirages):
            ajout = [c for _ in range(nombre) for c in ouvrir(pack, par_niveau, rng)]
            variantes[nom].append(conseil.preparer({**d, "cartes": d["cartes"] + ajout, "joueurs": {**tous, **d["joueurs"]}}, h))
        print("   %s : %d ouvertures simulées (%.0f s)" % (nom, args.tirages, time.time() - debut))

    print()
    print("=== Valeur d'une gemme (point fixe), compte au palier 1 avec 4 vies ===")
    print("   achat             %d soirs restants     %d soirs (pack ouvert au premier jour d'un set)" % (restants, complet))
    g = {}
    for nom in ("1 pack or", "5 packs argent"):
        g[nom] = (point_fixe(base, variantes[nom], restants, 50), point_fixe(base, variantes[nom], complet, 50))
        print("   %-16s   %.3f € par gemme       %.3f € par gemme" % (nom, g[nom][0], g[nom][1]))
    meilleur = max(g, key=lambda n: g[n][0])
    vg, vg_complet = g[meilleur]
    print("   Meilleur emploi des gemmes aujourd'hui : %s." % meilleur)

    print()
    print("=== Détail avec la gemme à %.3f € ===" % vg)
    r = strategie.recompenses(vg)
    v0 = strategie.calculer(base["connues"], base["tirage"], restants, r)[0, 0, 4]
    print("   gain espéré du compte sans achat : %.2f €" % v0)
    for nom, (_, _, prix, monnaie) in ACHATS.items():
        gains = np.array([strategie.calculer(x["connues"], x["tirage"], restants, r)[0, 0, 4] - v0 for x in variantes[nom]])
        print("   %-16s  gain moyen %+6.2f € (de %+.2f à %+.2f selon le tirage)   soit %.5f € par %s" % (
            nom, gains.mean(), gains.min(), gains.max(), gains.mean() / prix, monnaie[:-1]))
    print()
    print("Réserves : %d ouvertures par achat, c'est peu ; le contenu d'un pack or varie beaucoup d'un tirage à l'autre." % args.tirages)
    print("La valeur « premier jour d'un set » suppose une galerie comparable à celle d'aujourd'hui, ce qui est faux")
    print("en début de set : c'est un ordre de grandeur du plancher, pas une mesure.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
