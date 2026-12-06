"""Galerie Divination d'un compte, lue sur l'API publique anonyme (cartes visibles par tous).

Règle 2 du projet : l'identifiant public du compte ne s'écrit dans aucun fichier. Il est lu dans une variable
d'environnement (par défaut SORARE_COMPTE_1) ; le fichier produit ne porte qu'une étiquette (compte1, ...).

Pour chaque carte des 8 éditions Divination : joueur, poste(s), édition, bonus d'édition (REGLES.md) et date
d'arrivée dans la galerie (pour ne pas jouer, dans un backtest, une carte reçue plus tard). La date d'arrivée
(ownerSince) n'est pas publique ; la date de création de la carte (createdAt) l'est : une carte de pack est créée
à l'ouverture du pack, c'est donc sa date d'arrivée. Une carte achetée à un autre joueur arrive après sa création.

Usage :
    $env:SORARE_COMPTE_1 = "<identifiant public>"     (PowerShell, jamais dans un fichier)
    python galerie.py lire [--variable SORARE_COMPTE_1] [--etiquette compte1]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone

import faisabilite as fa
from faisabilite import Client

BRUT = os.path.join("donnees", "brut", "galerie")
# Lu le 05/12/2026 dans la configuration publique du plateau (setBoard.steps.engineConfiguration.specialEditionCards),
# identique pour les 6 étapes ; il corrige les valeurs notées à la main le 04/12 (holo 10 %, shiny variantes 15 et 25 %).
BONUS_EDITION = {
    "divination_standard_base": 0.00, "divination_shiny_base": 0.05,
    "divination_shiny_variant_1": 0.15, "divination_shiny_variant_2": 0.25,
    "divination_holo_base": 0.10, "divination_holo_variant_1": 0.20, "divination_holo_variant_2": 0.20,
    "divination_full_art_base": 0.30,
}
TAILLE_PAGE = 50

Q_CARTES = """query($u: String!, $e: String!, $apres: String) { user(slug: $u) {
  cards(customCardEditionName: $e, sport: FOOTBALL, first: %d, after: $apres) { pageInfo { endCursor hasNextPage }
  nodes { slug cardEditionName pictureUrl anyPositions rarityTyped ownerSince anyPlayer { slug } ... on Card { createdAt } } } } }""" % TAILLE_PAGE


def lire_editions(c: Client, compte: str) -> list[dict]:
    cartes, vues = [], set()
    for edition in BONUS_EDITION:
        apres = None
        while True:
            page = c.appel(Q_CARTES, {"u": compte, "e": edition, "apres": apres})["user"]["cards"]
            for n in page["nodes"]:
                if not n or n["slug"] in vues:
                    continue
                vues.add(n["slug"])
                cartes.append({"carte": n["slug"], "joueur": n["anyPlayer"]["slug"], "postes": n["anyPositions"],
                               "edition": edition, "bonus": BONUS_EDITION[edition], "rarete": n["rarityTyped"],
                               "depuis": n["ownerSince"], "creee_le": n.get("createdAt"),
                               "photo": n.get("pictureUrl")})
            if not page["pageInfo"]["hasNextPage"]:
                break
            apres = page["pageInfo"]["endCursor"]
    return cartes


def lire(args) -> int:
    compte = os.environ.get(args.variable)
    if not compte:
        print("Variable d'environnement %s absente : définir l'identifiant public du compte avant de lancer." % args.variable)
        return 1
    c = Client(None)
    cartes = lire_editions(c, compte)
    os.makedirs(args.brut, exist_ok=True)
    sortie = os.path.join(args.brut, args.etiquette + ".json")
    tmp = sortie + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"etiquette": args.etiquette, "lu_le": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "cartes": cartes}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, sortie)

    print("Galerie %s : %d cartes Divination (%d requêtes, complexité max %s)."
          % (args.etiquette, len(cartes), c.requetes, max(c.complexites, default="—")))
    for e, n in Counter(x["edition"] for x in cartes).most_common():
        print("  %-28s %3d  (bonus %d %%)" % (e, n, round(100 * BONUS_EDITION[e])))
    print("  postes : %s" % ", ".join("%s %d" % kv for kv in Counter(p for x in cartes for p in x["postes"]).most_common()))
    print("  joueurs distincts : %d" % len({x["joueur"] for x in cartes}))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Galerie Divination d'un compte (API publique anonyme)")
    ap.add_argument("--brut", default=BRUT)
    sous = ap.add_subparsers(dest="commande", required=True)
    l = sous.add_parser("lire")
    l.add_argument("--variable", default="SORARE_COMPTE_1", help="variable d'environnement de l'identifiant public")
    l.add_argument("--etiquette", default="compte1", help="nom du fichier produit (jamais l'identifiant)")
    sys.stdout.reconfigure(encoding="utf-8")
    args = ap.parse_args()
    return {"lire": lire}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
