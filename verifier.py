"""Vérification après coup des prévisions figées par assistant_jour.py (donnees/conseil/journal/).

Compare, joueur par joueur, trois estimations au vrai score Sorare des titulaires :
  - la projection de l'assistant (score moyen s'il est titulaire),
  - le L10 du joueur (moyenne de ses 10 derniers matchs joués),
  - ton estimation, si tu as rempli la colonne « ton_estimation » du fichier joueurs AVANT les matchs.
Puis, compo par compo, le vrai total (bonus d'édition et capitaine compris) face à la cible.

Usage, une fois les matchs joués :
    python historique.py extraire            (enregistre les scores des matchs terminés)
    python verifier.py [donnees/conseil/journal/<date>_joueurs.csv]   (par défaut : le plus récent)
Écrit donnees/conseil/verification_<date>.md.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sqlite3
import sys

import numpy as np

HISTO = os.path.join("donnees", "historique", "historique.sqlite")
CONSEIL = os.path.join("donnees", "conseil")


def reels(db, paires) -> dict:
    """(match, joueur) -> (titulaire, minutes, score) pour les matchs enregistrés."""
    out = {}
    for mid, j in paires:
        r = db.execute("SELECT titulaire, minutes, score FROM apparitions WHERE match_id = ? AND joueur = ?", (mid, j)).fetchone()
        joue = db.execute("SELECT 1 FROM apparitions WHERE match_id = ? LIMIT 1", (mid,)).fetchone()
        if joue:
            out[(mid, j)] = (r[0], r[1] or 0, r[2] or 0.0) if r else (0, 0, 0.0)
    return out


def nombre(x: str):
    try:
        return float(x.replace(",", "."))
    except (ValueError, AttributeError):
        return None


def lancer(chemin: str) -> int:
    pile = os.path.basename(chemin).replace("_joueurs.csv", "")
    with open(chemin, encoding="utf-8-sig") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    db = sqlite3.connect("file:%s?mode=ro" % HISTO.replace("\\", "/"), uri=True)
    vrai = reels(db, [(l["match"], l["joueur"]) for l in lignes])
    L = ["# Vérification des prévisions du %s" % pile.replace("_", " "), ""]
    faits = [l for l in lignes if (l["match"], l["joueur"]) in vrai]
    if not faits:
        print("Aucun match de ce journal n'est encore enregistré : lancer d'abord python historique.py extraire.")
        return 1
    tit = [l for l in faits if vrai[(l["match"], l["joueur"])][0] and vrai[(l["match"], l["joueur"])][1] > 0]
    L += ["%d joueurs de ta galerie avaient un match terminé ; %d ont été titulaires." % (len(faits), len(tit)), ""]

    # 1. Joueur par joueur, titulaires seulement
    sc = np.array([vrai[(l["match"], l["joueur"])][2] for l in tit])
    proj = np.array([float(l["projete_si_titulaire"]) for l in tit])
    l10 = np.array([nombre(l["l10"]) if nombre(l["l10"]) is not None else np.nan for l in tit])
    toi = np.array([nombre(l["ton_estimation"]) if nombre(l["ton_estimation"]) is not None else np.nan for l in tit])
    L += ["## Qui a vu le plus juste (titulaires)", "",
          "Écart moyen au vrai score : plus il est petit, meilleure est l'estimation.", "",
          "| Estimation | Joueurs | Écart moyen | Plus proche que l'assistant |", "|---|---|---|---|"]
    L.append("| Assistant | %d | %.1f | — |" % (len(sc), np.mean(np.abs(proj - sc))))
    for nom, x in (("L10", l10), ("Toi", toi)):
        ok = ~np.isnan(x)
        if ok.any():
            L.append("| %s | %d | %.1f (assistant sur les mêmes : %.1f) | %d sur %d |"
                     % (nom, ok.sum(), np.mean(np.abs(x[ok] - sc[ok])), np.mean(np.abs(proj[ok] - sc[ok])),
                        int(np.sum(np.abs(x[ok] - sc[ok]) < np.abs(proj[ok] - sc[ok]))), ok.sum()))
    p75 = np.array([float(l["p75"]) for l in tit])
    L += ["", "75+ : l'assistant en attendait %.1f, il y en a eu %d." % (p75.sum(), int((sc >= 75).sum())), ""]
    L += ["| Joueur | Poste | L10 | Toi | Assistant | Chance 75+ | Vrai score |", "|---|---|---|---|---|---|---|"]
    for k in np.argsort(-sc):
        l = tit[k]
        L.append("| %s | %s | %s | %s | %.0f | %d %% | **%.0f** |" % (
            l["joueur"], l["poste"], l["l10"], l["ton_estimation"] or "", proj[k], round(100 * p75[k]), sc[k]))
    absents = [l for l in faits if (l["match"], l["joueur"]) not in {(t["match"], t["joueur"]) for t in tit}
               and "compté titulaire" in l["titulaire"]]
    if absents:
        L += ["", "Comptés titulaires mais pas titulaires : %s." % ", ".join(l["joueur"] for l in absents)]

    # 2. Compos
    chemin_c = chemin.replace("_joueurs.csv", "_compos.json")
    if os.path.exists(chemin_c):
        with open(chemin_c, encoding="utf-8") as f:
            jc = json.load(f)
        score_de = {}
        for l in lignes:
            if (l["match"], l["joueur"]) in vrai:
                score_de.setdefault(l["joueur"], vrai[(l["match"], l["joueur"])][2])
        L += ["", "## Compos (cible %d)" % jc["cible"], "",
              "| Compo | Chance annoncée | Total moyen annoncé | Vrai total | Passée | Joueurs sans score |", "|---|---|---|---|---|---|"]
        for e in jc["compos"]:
            total, manquants = e.get("acquis", 0.0), []
            for j in e["joueurs"]:
                if j["joueur"] not in score_de:
                    manquants.append(j["joueur"])
                    continue
                s = score_de[j["joueur"]]
                total += s * (1 + j["bonus"]) + (0.5 * s if j["capitaine"] else 0.0)
            L.append("| %s | %s | %s | %.1f | %s | %s |" % (
                e["nom"], "%.1f %%" % (100 * e["chance"]) if "chance" in e else "", "%.0f" % e["moyenne"] if "moyenne" in e else "",
                total, "oui" if total >= jc["cible"] and not manquants else ("non" if not manquants else "en cours"),
                ", ".join(manquants)))
    L += ["", "Un week-end ne prouve rien à lui seul : il faut cumuler plusieurs journées pour départager.", ""]
    texte = "\n".join(L)
    sortie = os.path.join(CONSEIL, "verification_%s.md" % pile)
    with open(sortie, "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Vérifier les prévisions de l'assistant après les matchs")
    ap.add_argument("journal", nargs="?", help="fichier _joueurs.csv (par défaut : le plus récent)")
    a = ap.parse_args()
    chemin = a.journal or max(glob.glob(os.path.join(CONSEIL, "journal", "*_joueurs.csv")), default=None)
    if not chemin:
        print("Aucun journal : lancer d'abord assistant_jour.py.")
        return 1
    return lancer(chemin)


if __name__ == "__main__":
    sys.exit(main())
