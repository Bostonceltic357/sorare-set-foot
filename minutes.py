"""Étape 4, première brique — qui commence, qui entre en jeu (cahier des charges, section 3.2).

Pour chaque joueur de l'effectif d'une équipe avant un match, deux probabilités :
  P(titulaire), et P(entre en jeu | pas titulaire).
Elles ne s'appuient que sur ce qui était connu avant le match (aucune fuite) : titularisations et minutes des
derniers matchs de l'équipe, présence sur les dernières feuilles de match (blessure, suspension), ancienneté
dans l'effectif, repos depuis le dernier match, domicile. Une régression logistique par poste (numpy seul),
puis un recalage par match pour que les P(titulaire) d'une équipe somment à 11.

Protocole (cahier, section 4) : ajustement sur 2023-24 et 2024-25, test sur 2025-26 jamais touché pendant
l'ajustement. Comparaison avec deux références naïves : « titulaire au dernier match » et la part de
titularisations sur les 5 derniers matchs.

Usage :
    python minutes.py evaluer       écrit donnees/historique/rapport_minutes.md
"""

from __future__ import annotations

import argparse
import math
import os
import sqlite3
import sys
from collections import defaultdict, deque
from datetime import datetime

import numpy as np

SORTIE = os.path.join("donnees", "historique")
POSTES = ["Goalkeeper", "Defender", "Midfielder", "Forward"]
SAISONS_AJUSTEMENT = (2023, 2024)
SAISON_TEST = 2025
L2 = 1.0
NOMS = ["constante", "titulaire_dernier", "part_tit_3", "part_tit_5", "part_tit_10", "minutes_5",
        "feuille_dernier", "absences_suite", "nouveau", "anciennete", "domicile", "repos",
        "coupe", "minutes_coupe_recente", "avant_coupe"]
A_VENIR = "A_VENIR"     # statut des lignes d'un match pas encore joué (conseil du jour)
COUPE = "uefa-"          # préfixe des slugs des coupes d'Europe


# --------------------------------------------------------------------------
# Construction des exemples (une ligne par joueur de l'effectif et par match)
# --------------------------------------------------------------------------

def charger(chemin_db: str, competitions: tuple[str, ...]) -> list[tuple]:
    db = sqlite3.connect("file:%s?mode=ro" % chemin_db.replace("\\", "/"), uri=True)
    marques = ",".join("?" * len(competitions))
    return db.execute(
        "SELECT m.id, m.date, m.saison, m.ligue, a.equipe, a.cote, a.joueur, a.poste, a.titulaire, a.minutes, "
        "a.statut_terrain FROM apparitions a JOIN matchs m ON m.id = a.match_id "
        "WHERE a.equipe IS NOT NULL AND m.ligue IN (%s) ORDER BY m.date" % marques, competitions).fetchall()


def construire_exemples(lignes: list[tuple]) -> list[dict]:
    """Parcourt les matchs de chaque équipe dans l'ordre et calcule, pour chaque joueur, ses indicateurs
    d'avant-match à partir de son historique dans cette équipe. Pour un match de championnat, l'historique ne
    compte que les matchs de championnat (la rotation en coupe brouille le signal) ; les minutes jouées en coupe dans
    les 4,5 jours d'avant entrent à part. Pour un match de coupe, l'historique compte tous les matchs."""
    par_equipe = defaultdict(lambda: defaultdict(list))
    infos = {}
    for mid, date, saison, ligue, equipe, cote, joueur, poste, tit, mins, statut in lignes:
        par_equipe[equipe][mid].append((joueur, poste, tit, mins or 0, statut))
        infos[(equipe, mid)] = (date, saison, ligue, cote)
    exemples = []
    for equipe, matchs in par_equipe.items():
        ordre = sorted(matchs, key=lambda mid: infos[(equipe, mid)][0])
        # joueur -> (titulaire, minutes, sur la feuille) ; "tout" : tous les matchs, "ligue" : championnat seul
        histos = {"tout": defaultdict(lambda: deque(maxlen=10)), "ligue": defaultdict(lambda: deque(maxlen=10))}
        absences = {"tout": defaultdict(int), "ligue": defaultdict(int)}
        anciennete = defaultdict(int)
        coupe_prec = {}                                  # joueur -> minutes au dernier match, s'il était de coupe
        date_prec, ligue_prec = None, None
        dates = [datetime.fromisoformat(infos[(equipe, m)][0].replace("Z", "+00:00")) for m in ordre]
        for i, mid in enumerate(ordre):
            date, saison, ligue, cote = infos[(equipe, mid)]
            d = dates[i]
            repos = min((d - date_prec).total_seconds() / 86400, 14) if date_prec else 7.0
            # Le calendrier est connu d'avance : le match suivant peut servir (rotation avant une coupe d'Europe)
            suivant = ordre[i + 1] if i + 1 < len(ordre) else None
            avant_coupe = float(suivant is not None and infos[(equipe, suivant)][2].startswith(COUPE)
                                and (dates[i + 1] - d).total_seconds() / 86400 <= 4.5)
            apres_coupe = ligue_prec is not None and ligue_prec.startswith(COUPE) and repos <= 4.5
            est_coupe = ligue.startswith(COUPE)
            cle = "tout" if est_coupe else "ligue"
            histo, absents = histos[cle], absences[cle]
            for joueur, poste, tit, mins, statut in matchs[mid]:
                h = list(histo[joueur])[::-1]                # du plus récent au plus ancien
                def part(n):
                    x = h[:n]
                    return sum(t for t, _, _ in x) / len(x) if x else 0.0
                x = [1.0,
                     float(h[0][0]) if h else 0.0,
                     part(3), part(5), part(10),
                     (sum(m for _, m, _ in h[:5]) / (90 * len(h[:5]))) if h else 0.0,
                     float(h[0][2]) if h else 0.0,
                     min(absents[joueur], 5) / 5,
                     1.0 if anciennete[joueur] < 3 else 0.0,
                     math.log1p(anciennete[joueur]) / math.log1p(100),
                     1.0 if cote == "dom" else 0.0,
                     repos / 7,
                     float(est_coupe), coupe_prec.get(joueur, 0.0) / 90 if apres_coupe else 0.0, avant_coupe]
                exemples.append({"match": mid, "equipe": equipe, "joueur": joueur, "poste": poste,
                                 "saison": saison, "ligue": ligue, "date": date, "x": x, "titulaire": int(tit),
                                 "entre": int(not tit and mins > 0), "minutes": mins,
                                 "tit_dernier": x[1], "part5": x[3]})
            coupe_prec = {}
            if any(statut == A_VENIR for *_, statut in matchs[mid]):
                continue                                 # match pas encore joué : rien à apprendre
            for joueur, poste, tit, mins, statut in matchs[mid]:
                sur_feuille = statut != "NOT_ON_GAME_SHEET"
                for k in (("tout",) if est_coupe else ("tout", "ligue")):
                    histos[k][joueur].append((int(tit), mins, int(sur_feuille)))
                    absences[k][joueur] = 0 if sur_feuille else absences[k][joueur] + 1
                anciennete[joueur] += 1
                if est_coupe:
                    coupe_prec[joueur] = mins
            date_prec, ligue_prec = d, ligue
    return exemples


# --------------------------------------------------------------------------
# Régression logistique (Newton, pénalité L2 hors constante)
# --------------------------------------------------------------------------

def sigmoide(z):
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def ajuster(X: np.ndarray, y: np.ndarray, l2: float = L2, iterations: int = 50) -> np.ndarray:
    w = np.zeros(X.shape[1])
    pen = np.full(X.shape[1], l2)
    pen[0] = 0.0
    for _ in range(iterations):
        p = sigmoide(X @ w)
        g = X.T @ (p - y) + pen * w
        H = (X * (p * (1 - p))[:, None]).T @ X + np.diag(pen + 1e-9)
        pas = np.linalg.solve(H, g)
        w -= pas
        if np.max(np.abs(pas)) < 1e-7:
            break
    return w


def recaler_a_onze(p: np.ndarray, groupes: list, cible: float = 11.0) -> np.ndarray:
    """Décale les logits de chaque équipe-match pour que la somme des P(titulaire) vaille 11."""
    out = p.copy()
    idx = defaultdict(list)
    for i, g in enumerate(groupes):
        idx[g].append(i)
    for ii in idx.values():
        ii = np.array(ii)
        z = np.log(np.clip(p[ii], 1e-9, 1 - 1e-9) / np.clip(1 - p[ii], 1e-9, 1))
        bas, haut = -15.0, 15.0
        for _ in range(60):
            c = (bas + haut) / 2
            if sigmoide(z + c).sum() > cible:
                haut = c
            else:
                bas = c
        out[ii] = sigmoide(z + (bas + haut) / 2)
    return out


# --------------------------------------------------------------------------
# Mesures
# --------------------------------------------------------------------------

def log_loss(y, p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def brier(y, p):
    return float(np.mean((p - y) ** 2))


def auc(y, p):
    ordre = np.argsort(p)
    rangs = np.empty(len(p))
    rangs[ordre] = np.arange(1, len(p) + 1)
    n1 = y.sum()
    n0 = len(y) - n1
    return float((rangs[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else float("nan")


def calibrage(y, p, bornes=(0, .05, .2, .4, .6, .8, .95, 1.0001)):
    lignes = []
    for a, b in zip(bornes, bornes[1:]):
        m = (p >= a) & (p < b)
        if m.sum():
            lignes.append((a, min(b, 1), int(m.sum()), float(p[m].mean()), float(y[m].mean())))
    return lignes


# --------------------------------------------------------------------------
# Évaluation
# --------------------------------------------------------------------------

def evaluer(args) -> int:
    from historique import COUPES, LIGUES
    exemples = construire_exemples(charger(os.path.join(args.sortie, "historique.sqlite"), tuple(LIGUES + COUPES)))
    # Un joueur sans aucun historique dans l'équipe et hors de la feuille ne renseigne rien : gardé quand même,
    # c'est la situation réelle d'avant-match (effectif complet).
    L = ["# Étape 4 — modèle des minutes : titularisation et entrée en jeu", "",
         "Ajustement sur %s, test sur %d-%02d (jamais utilisée pour l'ajustement). 4 championnats et "
         "coupes d'Europe, effectif complet de chaque équipe avant chaque match (%d lignes). Sections 1 à 3 : matchs de "
         "championnat seuls, comparables au modèle sans coupes ; section 5 : matchs de coupe." % (" et ".join("%d-%02d" % (s, (s + 1) % 100)
                                                                           for s in SAISONS_AJUSTEMENT),
                                                          SAISON_TEST, (SAISON_TEST + 1) % 100, len(exemples)), ""]
    tests_tit, tests_ent = [], []
    poids = {}
    for poste in POSTES:
        ex = [e for e in exemples if e["poste"] == poste]
        aj = [e for e in ex if e["saison"] in SAISONS_AJUSTEMENT]
        te = [e for e in ex if e["saison"] == SAISON_TEST]
        Xa, Xt = np.array([e["x"] for e in aj]), np.array([e["x"] for e in te])
        w_tit = ajuster(Xa, np.array([e["titulaire"] for e in aj], float))
        rem_a = [i for i, e in enumerate(aj) if not e["titulaire"]]
        w_ent = ajuster(Xa[rem_a], np.array([aj[i]["entre"] for i in rem_a], float))
        poids[poste] = (w_tit, w_ent)
        p_tit = sigmoide(Xt @ w_tit)
        p_ent = sigmoide(Xt @ w_ent)
        for e, pt, pe in zip(te, p_tit, p_ent):
            e["p_tit"], e["p_ent"] = float(pt), float(pe)
        tests_tit += te
    tests_coupe = [e for e in tests_tit if e["ligue"].startswith(COUPE)]
    tests_tit = [e for e in tests_tit if not e["ligue"].startswith(COUPE)]

    y = np.array([e["titulaire"] for e in tests_tit], float)
    p_brut = np.array([e["p_tit"] for e in tests_tit])
    p_onze = recaler_a_onze(p_brut, [(e["match"], e["equipe"]) for e in tests_tit])
    ref_dernier = np.array([e["tit_dernier"] for e in tests_tit])
    ref_part5 = np.array([e["part5"] for e in tests_tit])
    ref_dernier_l = np.clip(ref_dernier, 0.05, 0.95)        # une référence 0/1 a besoin d'une marge pour le log loss
    L += ["## 1. P(titulaire) sur 2025-26", "",
          "| Méthode | Log loss | Brier | AUC | Titulaires bien trouvés (top 11 par équipe) |", "|---|---|---|---|---|"]

    def top11(p, tests=None):
        tests = tests_tit if tests is None else tests
        idx = defaultdict(list)
        for i, e in enumerate(tests):
            idx[(e["match"], e["equipe"])].append(i)
        bons = total = 0
        for ii in idx.values():
            choisis = sorted(ii, key=lambda i: -p[i])[:11]
            bons += sum(tests[i]["titulaire"] for i in choisis)
            total += sum(tests[i]["titulaire"] for i in ii)
        return bons / total if total else float("nan")

    for nom, p in (("Titulaire au dernier match (0,05 / 0,95)", ref_dernier_l), ("Part de titularisations sur 5 matchs",
                   np.clip(ref_part5, 0.02, 0.98)), ("Modèle", p_brut), ("Modèle recalé à 11 par équipe", p_onze)):
        L.append("| %s | %.4f | %.4f | %.3f | %.1f %% |" % (nom, log_loss(y, p), brier(y, p), auc(y, p), 100 * top11(p)))
    L += ["", "Calibrage du modèle recalé (quand il annonce p, combien commencent vraiment) :", "",
          "| Tranche annoncée | Joueurs | Annoncé en moyenne | Réalisé |", "|---|---|---|---|"]
    for a, b, n, pa, pr in calibrage(y, p_onze):
        L.append("| %.0f–%.0f %% | %d | %.1f %% | %.1f %% |" % (100 * a, 100 * b, n, 100 * pa, 100 * pr))

    rem = [e for e in tests_tit if not e["titulaire"]]
    y2 = np.array([e["entre"] for e in rem], float)
    p2 = np.array([e["p_ent"] for e in rem])
    L += ["", "## 2. P(entre en jeu | pas titulaire) sur 2025-26", "",
          "- Log loss %.4f, Brier %.4f, AUC %.3f (taux réel %.1f %%)." % (log_loss(y2, p2), brier(y2, p2), auc(y2, p2),
                                                                         100 * y2.mean()), "",
          "| Tranche annoncée | Joueurs | Annoncé en moyenne | Réalisé |", "|---|---|---|---|"]
    for a, b, n, pa, pr in calibrage(y2, p2):
        L.append("| %.0f–%.0f %% | %d | %.1f %% | %.1f %% |" % (100 * a, 100 * b, n, 100 * pa, 100 * pr))

    L += ["", "## 3. Par poste (modèle recalé)", "", "| Poste | Log loss | AUC |", "|---|---|---|"]
    for poste in POSTES:
        m = np.array([e["poste"] == poste for e in tests_tit])
        L.append("| %s | %.4f | %.3f |" % (poste, log_loss(y[m], p_onze[m]), auc(y[m], p_onze[m])))
    L += ["", "## 4. Poids des indicateurs (P(titulaire), par poste)", "",
          "| Indicateur | " + " | ".join(POSTES) + " |", "|---|" + "---|" * len(POSTES)]
    for k, nom in enumerate(NOMS):
        L.append("| %s | %s |" % (nom, " | ".join("%+.2f" % poids[p][0][k] for p in POSTES)))
    if tests_coupe:
        yc = np.array([e["titulaire"] for e in tests_coupe], float)
        pc = recaler_a_onze(np.array([e["p_tit"] for e in tests_coupe]), [(e["match"], e["equipe"]) for e in tests_coupe])
        rc = np.clip(np.array([e["part5"] for e in tests_coupe]), 0.02, 0.98)
        L += ["", "## 5. Matchs de coupe d'Europe 2025-26", "", "| Méthode | Log loss | AUC | Top 11 |", "|---|---|---|---|"]
        for nom, p in (("Part de titularisations sur 5 matchs", rc), ("Modèle recalé à 11", pc)):
            L.append("| %s | %.4f | %.3f | %.1f %% |" % (nom, log_loss(yc, p), auc(yc, p), 100 * top11(p, tests_coupe)))
    L += ["", "Limites : sans compos probables ni blessures annoncées ; ces apports seront mesurés un par un contre "
          "ce modèle de base.", ""]
    texte = "\n".join(L) + "\n"
    with open(os.path.join(args.sortie, "rapport_minutes.md"), "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Étape 4 : modèle des minutes (titularisation, entrée en jeu)")
    ap.add_argument("--sortie", default=SORTIE)
    sous = ap.add_subparsers(dest="commande", required=True)
    sous.add_parser("evaluer")
    sys.stdout.reconfigure(encoding="utf-8")
    args = ap.parse_args()
    return {"evaluer": evaluer}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
