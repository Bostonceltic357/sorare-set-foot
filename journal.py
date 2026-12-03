"""Journal des probabilités annoncées et des scores réels (étape 4).

Une ligne par soir, par compte (désigné par son alias), par palier et par lineup (rang 1 à 4).
Tant que le soir n'a pas commencé, chaque passage remplace la prévision par la plus récente.
Une fois les matchs joués, la ligne reçoit le score réel de la lineup.

Le journal ne contient aucun identifiant de compte.
"""

from __future__ import annotations

import csv
import os

RACINE = os.path.dirname(os.path.abspath(__file__))
CHEMIN = os.path.join(RACINE, "journal.csv")
CHEMIN_ETOILES = os.path.join(RACINE, "donnees", "etoiles.csv")

COLONNES = ["soir", "compte", "palier", "cible", "rang", "lu_le", "q", "q_normale",
            "total_projete", "ecart_type", "etoiles", "nb_matchs", "nb_jouables",
            "joueurs", "matchs", "bonus", "score_reel", "atteint", "resolu_le", "soirs"]


def lire(chemin: str = CHEMIN) -> list[dict]:
    if not os.path.exists(chemin):
        return []
    with open(chemin, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ecrire(lignes: list[dict], chemin: str = CHEMIN) -> None:
    lignes = sorted(lignes, key=lambda l: (l["soir"], l["compte"], int(l["palier"]), int(l.get("soirs") or 1), int(l["rang"])))
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLONNES, delimiter=";")
        w.writeheader()
        w.writerows(lignes)


def inscrire_soir(lignes: list[dict], compte: str, soir: str, lu_le: str, premier_match: str,
                  par_palier: dict[int, tuple[float, list[dict]]], nb_matchs: int, nb_jouables: int,
                  mixtes: dict[int, dict[int, tuple[float, list[dict]]]] | None = None) -> int:
    """Inscrit ou remplace les prévisions d'un soir pour un compte. Renvoie le nombre de lignes écrites.

    `par_palier` : palier -> (cible, lineups de modele.meilleures_lineups) ;
    `mixtes`     : fenêtre en soirs -> palier -> (cible, lineups) pour les équipes engagées ce soir
                   et résolues plus tard (colonne `soirs`).
    Rien n'est écrit si le soir a commencé (`lu_le` après le premier match) : la dernière
    prévision d'avant-match est celle qui compte. Les lignes déjà résolues ne sont jamais touchées.
    """
    if lu_le >= premier_match:
        return 0
    if any(l["soir"] == soir and l["compte"] == compte and l["score_reel"] != "" for l in lignes):
        return 0
    lignes[:] = [l for l in lignes if not (l["soir"] == soir and l["compte"] == compte)]
    ecrites = 0
    blocs = [(1, par_palier)] + sorted((mixtes or {}).items())
    a_ecrire = [(fenetre, palier, cible, rang, lineup)
                for fenetre, bloc in blocs for palier, (cible, lineups) in bloc.items()
                for rang, lineup in enumerate(lineups, 1)]
    for fenetre, palier, cible, rang, lineup in a_ecrire:
        lignes.append({
            "soir": soir, "compte": compte, "palier": str(palier), "cible": str(cible), "rang": str(rang),
            "lu_le": lu_le,
            "q": "%.6f" % lineup["q"], "q_normale": "%.6f" % lineup["q_normale"],
            "total_projete": "%.2f" % lineup["total"], "ecart_type": "%.2f" % lineup["ecart_type"],
            "etoiles": "%.1f" % lineup["etoiles"],
            "nb_matchs": str(nb_matchs), "nb_jouables": str(nb_jouables),
            "joueurs": "|".join(c["joueur"] for c in lineup["cartes"]),
            "matchs": "|".join(c["match"] for c in lineup["cartes"]),
            "bonus": "|".join("%.2f" % c["bonus"] for c in lineup["cartes"]),
            "score_reel": "", "atteint": "", "resolu_le": "", "soirs": str(fenetre),
        })
        ecrites += 1
    return ecrites


def resoudre(lignes: list[dict], historique_lignes: list[dict], maintenant: str) -> int:
    """Verse le score réel dans les lignes dont les 5 matchs sont joués. Renvoie le nombre de lignes résolues.

    Score de la lineup : somme des scores des joueurs, chacun multiplié par le bonus de sa carte.
    """
    scores = {(h["match"], h["joueur"]): h["score"] for h in historique_lignes}
    resolues = 0
    for l in lignes:
        if l["score_reel"] != "":
            continue
        cles = list(zip(l["matchs"].split("|"), l["joueurs"].split("|")))
        if not all(k in scores for k in cles):
            continue
        total = sum(scores[k] * float(b) for k, b in zip(cles, l["bonus"].split("|")))
        l["score_reel"] = "%.2f" % total
        l["atteint"] = "1" if total >= float(l["cible"]) else "0"
        l["resolu_le"] = maintenant
        resolues += 1
    return resolues


def noter_etoiles(joueurs: dict[str, dict], vu_le: str, chemin: str = CHEMIN_ETOILES) -> int:
    """Note les étoiles d'un joueur quand elles changent (ou à la première lecture). Renvoie le nombre de changements.

    Sert à constater quand Sorare recalcule les étoiles (point ouvert du cahier des charges).
    """
    dernieres: dict[str, str] = {}
    existe = os.path.exists(chemin)
    if existe:
        with open(chemin, encoding="utf-8", newline="") as f:
            for l in csv.DictReader(f, delimiter=";"):
                dernieres[l["joueur"]] = l["etoiles"]
    nouvelles = [(slug, "%.1f" % j["etoiles"]) for slug, j in sorted(joueurs.items())
                 if j.get("etoiles") is not None and dernieres.get(slug) != "%.1f" % j["etoiles"]]
    if nouvelles:
        os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
        with open(chemin, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            if not existe:
                w.writerow(["joueur", "vu_le", "etoiles"])
            w.writerows((slug, vu_le, e) for slug, e in nouvelles)
    return sum(1 for slug, _ in nouvelles if slug in dernieres)
