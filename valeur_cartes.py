"""Valeur d'une carte, d'un pack et d'une gemme, compte par compte.

Une carte du set ne s'achète pas (pas de marché pour les communes) : elle vient des packs. Ce qu'elle vaut,
c'est ce qu'elle ajoute au gain espéré du compte d'ici la fin du set : on l'ajoute à la galerie réelle, on
recalcule les offres de chaque soir (passés rejoués et soirs à venir) et la stratégie, et on mesure l'écart.

De là :
  - les cartes manquantes qui rapporteraient le plus à ce compte ;
  - la valeur d'un pack : somme, emplacement par emplacement, de la valeur moyenne d'une carte du niveau tiré
    (tirage uniforme parmi les joueurs d'un niveau, comme valeur_gemme.py) ;
  - la valeur d'une gemme pour ce compte : point fixe, car un pack rapporte aussi... des gemmes (paliers 3 et 4).

Seuls les joueurs « non dominés » sont recalculés : un joueur pour qui le compte possède déjà au moins
DOMINANTS cartes aussi peu chères en étoiles et mieux projetées n'entre dans aucune équipe ; sa valeur est 0.

Usage (identifiants publics en argument ou dans SORARE_SLUGS, jamais dans un fichier) :
    python valeur_cartes.py                 # tous les comptes, écrit donnees/valeur_cartes.json
    python valeur_cartes.py --compte Martin
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

import numpy as np

import conseil
import historique
import strategie
from valeur_gemme import ACHATS, EDITIONS

RACINE = os.path.dirname(os.path.abspath(__file__))
SORTIE = os.path.join(RACINE, "donnees", "valeur_cartes.json")
CHEMIN_JOUEURS = os.path.join(RACINE, "donnees", "joueurs_set.json")
DOMINANTS = 4          # cartes possédées qui suffisent à rendre un joueur inutile au compte
MAX_CANDIDATS = 40     # au-delà, les moins prometteurs sont comptés à 0
DERNIERS_MATCHS = 10


# --------------------------------------------------------------------------
# Fonctions pures
# --------------------------------------------------------------------------

def projections_recentes(lignes: list[dict], n: int = DERNIERS_MATCHS) -> dict[str, float]:
    """Projection moyenne de chaque joueur sur ses n derniers matchs relevés."""
    par_joueur = defaultdict(list)
    for l in sorted(lignes, key=lambda l: l["date"]):
        par_joueur[l["joueur"]].append(l["projection"])
    return {j: float(np.mean(p[-n:])) for j, p in par_joueur.items() if p}


def non_domines(cartes: list[dict], tous: dict, proj: dict[str, float], dominants: int = DOMINANTS) -> list[str]:
    """Joueurs du set absents de la galerie qui pourraient entrer dans une équipe, du plus au moins prometteur.

    Un joueur est dominé si le compte possède au moins `dominants` joueurs aussi peu chers en étoiles et mieux
    projetés. Le classement se fait sur l'avance du joueur sur le dernier de ces dominants possibles.
    """
    possedes = {c["joueur"] for c in cartes}
    a_moi = [(float(tous[j]["etoiles"]), proj.get(j, 0.0)) for j in possedes if (tous.get(j) or {}).get("etoiles")]
    sortie = []
    for j, info in tous.items():
        if j in possedes or not info.get("etoiles") or proj.get(j, 0.0) <= 0:
            continue
        e, p = float(info["etoiles"]), proj[j]
        meilleurs = sorted((q for ee, q in a_moi if ee <= e), reverse=True)
        if sum(1 for q in meilleurs if q >= p) >= dominants:
            continue
        reference = meilleurs[dominants - 1] if len(meilleurs) >= dominants else 0.0
        sortie.append((p - reference, j))
    return [j for _, j in sorted(sortie, reverse=True)]


def valeur_etat(offres: dict, r: np.ndarray, palier: int, vies: int) -> float:
    """Gain espéré d'une galerie (ses offres) d'ici la fin du set, depuis l'état (palier, vies)."""
    return float(strategie.calculer(offres["connues"], offres["tirage"], offres["nb_soirs"], r)[0, palier - 1, vies])


def par_niveau(tous: dict) -> dict[float, list[str]]:
    niveaux: dict[float, list[str]] = defaultdict(list)
    for j, info in tous.items():
        if info.get("etoiles"):
            niveaux[float(info["etoiles"])].append(j)
    return niveaux


def valeur_pack(pack: list[dict], valeurs: dict[str, float], niveaux: dict[float, list[str]]) -> float:
    """Valeur moyenne d'un pack : pour chaque emplacement, valeur moyenne d'une carte du niveau tiré.

    `valeurs` : joueur -> gain s'il est ajouté (0 pour les joueurs possédés ou dominés). Les cartes d'un pack
    sont supposées s'ajouter sans se gêner ; la bonification d'édition (≤ 10 %) est négligée.
    """
    total = 0.0
    for probas in pack:
        utiles = {n: p for n, p in probas.items() if niveaux.get(n)}
        somme = sum(utiles.values())
        for n, p in utiles.items():
            total += p / somme * float(np.mean([valeurs.get(j, 0.0) for j in niveaux[n]]))
    return total


def gemme_point_fixe(valeur_avec, prix: float, depart: float = 0.2, iterations: int = 60) -> float:
    """g tel qu'un achat de `prix` gemmes, évalué avec la gemme à g, vaille g × prix. `valeur_avec(g)` donne l'achat."""
    g = depart
    for _ in range(iterations):
        nouveau = max(0.0, valeur_avec(g) / prix)
        if abs(nouveau - g) < 1e-5:
            return nouveau
        g = nouveau
    return g


# --------------------------------------------------------------------------
# Calcul (processus parallèles : un recalcul de galerie prend ~20 s)
# --------------------------------------------------------------------------

_CONTEXTE: dict = {}


def _initialiser(d: dict, h: dict, par_jour: float, reglages: dict | None = None) -> None:
    import modele
    modele.poser_reglages(reglages or {})          # mêmes réglages du modèle que le passage, dans chaque processus
    _CONTEXTE.update(d=d, h=h, par_jour=par_jour)


def _offres_avec(joueur: str | None) -> tuple[str | None, dict]:
    d, h = _CONTEXTE["d"], _CONTEXTE["h"]
    cartes = d["cartes"] + ([{"joueur": joueur, "edition": EDITIONS[0][0], "bonus": EDITIONS[0][1]}] if joueur else [])
    p = conseil.preparer({**d, "cartes": cartes}, h, _CONTEXTE["par_jour"])
    return joueur, {"connues": p["connues"], "tirage": p["tirage"], "nb_soirs": p["nb_soirs"]}


def evaluer_compte(d: dict, h: dict, tous: dict, par_jour: float, valeur_essence: float, palier: int, vies: int,
                   processus: int | None = None, max_candidats: int = MAX_CANDIDATS) -> dict:
    """Valeur des cartes manquantes, des achats de packs et de la gemme pour un compte."""
    proj = projections_recentes(h["lignes"])
    candidats = non_domines(d["cartes"], tous, proj)[:max_candidats]
    d = {**d, "joueurs": {**tous, **d["joueurs"]}}
    with ProcessPoolExecutor(max_workers=processus, initializer=_initialiser,
                             initargs=(d, h, par_jour, __import__("modele").reglages())) as ex:
        resultats = dict(ex.map(_offres_avec, [None] + candidats))
    base = resultats.pop(None)
    niveaux = par_niveau(tous)

    def valeurs(g: float) -> dict[str, float]:
        r = strategie.recompenses(g, valeur_essence)
        v0 = valeur_etat(base, r, palier, vies)
        return {j: max(0.0, valeur_etat(o, r, palier, vies) - v0) for j, o in resultats.items()}

    # Gemme : point fixe sur le meilleur achat en gemmes ; puis tout est évalué avec cette valeur
    achats_gemmes = {nom: a for nom, a in ACHATS.items() if a[3] == "gemmes"}
    g = max(gemme_point_fixe(lambda x, a=a: a[1] * valeur_pack(a[0], valeurs(x), niveaux), a[2]) for a in achats_gemmes.values())
    vals = valeurs(g)
    achats = {nom: {"valeur": n * valeur_pack(pack, vals, niveaux), "prix": prix, "monnaie": monnaie}
              for nom, (pack, n, prix, monnaie) in ACHATS.items()}
    essences = [a for a in achats.values() if a["monnaie"] == "essences"]
    cartes = sorted(({"joueur": j, "nom": tous[j].get("nom", j), "etoiles": tous[j]["etoiles"], "valeur": v,
                      "projection": round(proj.get(j, 0.0), 1)} for j, v in vals.items() if v > 0.005),
                    key=lambda c: -c["valeur"])
    return {
        "etat": {"palier": palier, "vies": vies},
        "valeur_gemme": g,
        "valeur_essence": max(a["valeur"] / a["prix"] for a in essences) if essences else 0.0,
        "achats": achats,
        "cartes": cartes[:15],
        "evalues": len(candidats),
    }


# --------------------------------------------------------------------------
# Lecture et écriture
# --------------------------------------------------------------------------

def joueurs_du_set(c, h: dict, matchs: list[dict]) -> dict:
    """Étoiles à jour de tous les joueurs vus dans le set (les étoiles sont recalculées pendant le set)."""
    from faisabilite import lire_joueurs
    slugs = sorted({l["joueur"] for l in h["lignes"]} | {s for m in matchs for s in m["projections"]})
    tous = lire_joueurs(c, slugs)
    with open(CHEMIN_JOUEURS, "w", encoding="utf-8") as f:
        json.dump(tous, f, ensure_ascii=False)
    return tous


def main() -> int:
    import passage
    from faisabilite import Client, iso, lire_etat, lire_galerie, lire_joueurs, lire_matchs
    from lineups import palier_en_cours

    ap = argparse.ArgumentParser(description="Valeur des cartes, des packs et de la gemme par compte")
    ap.add_argument("slugs", nargs="*")
    ap.add_argument("--compte", help="un seul compte (alias)")
    ap.add_argument("--processus", type=int, default=None)
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    slugs = args.slugs or [s.strip() for s in os.environ.get("SORARE_SLUGS", "").split(",") if s.strip()]
    if not slugs:
        print("Identifiants manquants : arguments ou variable SORARE_SLUGS.", file=sys.stderr)
        return 2
    cfg = passage.lire_config()
    alias = list(cfg["comptes"]) + ["Compte %d" % (i + 1) for i in range(len(cfg["comptes"]), len(slugs))]

    debut = time.time()
    c = Client()
    maintenant = datetime.now(timezone.utc)
    lu_le = iso(maintenant)
    h = historique.mettre_a_jour(c, maintenant=maintenant)
    import scores_longs
    longs = scores_longs.charger()
    scores_longs.appliquer(longs, h)
    import calibrage
    import journal
    calibrage.regler(journal.lire(), h)
    par_jour, _ = historique.risque_absence(h, cfg["absence_par_jour"])
    matchs = lire_matchs(c, passage.debut_du_soir(maintenant))
    jours = [j["date"] for j in c.appel(passage.Q_JOURS)["cardSet"]["currentSet"]["gameDays"]]
    tous = joueurs_du_set(c, h, matchs)
    import avance
    import modele
    modele.EQUIPES_PAR_SOIR = modele.equipes_par_soir(h["lignes"], matchs)
    avance.appliquer(avance.mesure(avance.charger()))
    scores_longs.appliquer(longs, joueurs=tous)
    print("Joueurs du set relus : %d." % len(tous))

    sortie = {}
    if os.path.exists(SORTIE):
        with open(SORTIE, encoding="utf-8") as f:
            sortie = json.load(f).get("comptes", {})
    for rang, slug in enumerate(slugs):
        if args.compte and alias[rang] != args.compte:
            continue
        etat = lire_etat(c, slug)
        cartes = lire_galerie(c, slug, etat["set"]["slug"])
        joueurs = lire_joueurs(c, sorted({x["joueur"] for x in cartes}))
        scores_longs.appliquer(longs, joueurs=joueurs)
        lu = palier_en_cours(etat["compte"]["setBoard"]["steps"]) or (1, 4)
        d = {"cartes": [{"joueur": x["joueur"], "edition": x["edition"], "bonus": x["bonus"]} for x in cartes],
             "joueurs": joueurs, "matchs": matchs, "lu_le": lu_le, "jours_de_match": jours}
        t = time.time()
        res = evaluer_compte(d, h, tous, par_jour, cfg["valeur_essence"], lu[0], max(1, lu[1]), args.processus)
        sortie[alias[rang]] = {**res, "calcule_le": lu_le}
        print("%s : %d joueurs recalculés en %.0f s · gemme %.3f € · meilleure carte : %s" % (
            alias[rang], res["evalues"], time.time() - t, res["valeur_gemme"],
            ("%s (+%.2f €)" % (res["cartes"][0]["nom"], res["cartes"][0]["valeur"])) if res["cartes"] else "aucune"))
    os.makedirs(os.path.dirname(SORTIE), exist_ok=True)
    with open(SORTIE, "w", encoding="utf-8") as f:
        json.dump({"calcule_le": lu_le, "comptes": sortie}, f, ensure_ascii=False, indent=1)
    print("Écrit : %s (%.0f s, %d requêtes)." % (os.path.relpath(SORTIE, RACINE), time.time() - debut, c.requetes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
