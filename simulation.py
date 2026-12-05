"""Étape 4, troisième brique — simulation Monte Carlo corrélée d'un match (cahier des charges, sections 3.5 et 3.6).

Pour chaque match, un même scénario est tiré pour toute l'équipe, ce qui garde la corrélation entre coéquipiers :
  1. Buts de chaque équipe : Poisson de paramètres λ ajustés aux cotes (1X2 et +2,5 buts), sans marge.
  2. Chaque but est attribué à un joueur selon son rythme de buts (rétréci vers son poste), corrigé par la
     force offensive attendue de l'équipe ce jour-là ; une part des buts va à une passe décisive.
  3. Autres actions décisives (penalty obtenu ou arrêté, sauvetage sur la ligne, dernier défenseur, erreur,
     but contre son camp, penalty concédé, rouge) : Poisson au rythme du joueur.
  4. Clean sheet (joueur resté 60 min, aucun but encaissé) : +1 niveau au gardien, +10 d'AA au défenseur ;
     buts encaissés pendant sa présence : pénalité d'AA du barème.
  5. Reste de l'AA : rythme du joueur et contexte (comme rythmes.py, sans les stats de scénario), plus un écart
     qui dépend du scénario réel (buts marqués et encaissés au-delà de l'attendu), plus un résidu tiré dans
     les résidus observés du poste.
  6. Niveau Decisive (relevé sur 140 000 fiches) : actions nettes −2 → 5, −1 → 15, 0 → 35, 1 → 60, 2 → 70,
     3 → 80, 4 → 90, 5 et plus → 100. Score = niveau + AA, borné à [0, 100] ; un AA négatif ne retire rien
     à un joueur décisif.

Évaluation : titulaires restés 60 min, minutes réelles prises comme hypothèse (le modèle des minutes est à part).
Ajustement sur 2023-25, test unique sur 2025-26. Référence : la part de matchs à 60+ du joueur (rétrécie).

Usage :
    python simulation.py evaluer [--tirages 4000]      écrit donnees/historique/rapport_simulation.md
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import sqlite3
import sys
from collections import defaultdict

import numpy as np

from rythmes import Rythme

SORTIE = os.path.join("donnees", "historique")
POSTES = ["Goalkeeper", "Defender", "Midfielder", "Forward"]
DECISIVES = {"POSITIVE_DECISIVE_STAT", "NEGATIVE_DECISIVE_STAT"}
SCENARIO = {"clean_sheet_60", "goals_conceded"}        # AA qui dépend du score du match, simulé à part
AUTRES_POS = ["assist_penalty_won", "clearance_off_line", "last_man_tackle", "penalty_save"]
AUTRES_NEG = ["error_lead_to_goal", "own_goals", "penalty_conceded", "red_card"]
NIVEAUX = {-2: 5.0, -1: 15.0, 0: 35.0, 1: 60.0, 2: 70.0, 3: 80.0, 4: 90.0, 5: 100.0}
DEMI_VIE, K = 30, 450                                  # réglage retenu par rythmes.py sur 2024-25
K_DECISIF = 900                                        # buts et passes : plus rares, rétrécissement plus fort
SAISONS_AJUSTEMENT = (2023, 2024)
SAISON_TEST = 2025
SEUILS = (60, 75)


_TABLE_NIVEAUX = np.array([NIVEAUX[k] for k in range(-2, 6)])


def niveau(net: np.ndarray) -> np.ndarray:
    return _TABLE_NIVEAUX[np.clip(np.asarray(net, dtype=int), -2, 5) + 2]


def score_final(niv: np.ndarray, aa: np.ndarray) -> np.ndarray:
    s = niv + aa
    s = np.where(niv > 35, np.maximum(s, niv), s)
    return np.clip(s, 0, 100)


# --------------------------------------------------------------------------
# Buts attendus à partir des cotes
# --------------------------------------------------------------------------

class TableLambda:
    """Grille de (λ domicile, λ extérieur) → (P1, PN, P2, P+2,5) en Poisson indépendants ; on retient le couple
    le plus proche des probabilités du marché."""

    def __init__(self, pas: float = 0.04, maxi: float = 4.5) -> None:
        g = np.arange(0.1, maxi, pas)
        lh, la = np.meshgrid(g, g, indexing="ij")
        self.lh, self.la = lh.ravel(), la.ravel()
        k = np.arange(0, 12)
        fact = np.array([math.factorial(i) for i in k], dtype=float)
        ph = np.exp(-self.lh[:, None]) * self.lh[:, None] ** k / fact
        pa = np.exp(-self.la[:, None]) * self.la[:, None] ** k / fact
        joint = ph[:, :, None] * pa[:, None, :]
        i, j = np.meshgrid(k, k, indexing="ij")
        self.p = np.column_stack([(joint * (i > j)).sum((1, 2)), (joint * (i == j)).sum((1, 2)),
                                  (joint * (i < j)).sum((1, 2)), (joint * (i + j > 2)).sum((1, 2))])

    def resoudre(self, p1, pn, p2, pplus=None) -> tuple[float, float]:
        cible = np.array([p1, pn, p2, pplus if pplus is not None else 0.0])
        poids = np.array([1, 1, 1, 1 if pplus is not None else 0])
        i = int(np.argmin(((self.p - cible) ** 2 * poids).sum(1)))
        return float(self.lh[i]), float(self.la[i])


def charger_cotes(sortie: str) -> dict:
    """match → (P1, PN, P2, P+2,5 ou None) : clôture football-data, sinon cotes Sorare (1X2 seul)."""
    c = {}
    chemin = os.path.join(sortie, "cotes_matchs.csv")
    if os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter=";"):
                if r["p_dom_cloture"]:
                    c[r["match_id"]] = (float(r["p_dom_cloture"]), float(r["p_nul_cloture"]), float(r["p_ext_cloture"]),
                                        float(r["p_plus25_cloture"]) if r["p_plus25_cloture"] else None)
    db = sqlite3.connect("file:%s?mode=ro" % os.path.join(sortie, "historique.sqlite").replace("\\", "/"), uri=True)
    for mid, v, n, e in db.execute("SELECT id, cote_v_dom, cote_nul, cote_v_ext FROM matchs WHERE cote_v_dom IS NOT NULL"):
        c.setdefault(mid, (v / 1e4, n / 1e4, e / 1e4, None))
    return c


# --------------------------------------------------------------------------
# Passage chronologique : tout ce qui est connu avant chaque match
# --------------------------------------------------------------------------

def preparer(sortie: str, competitions: tuple[str, ...], absents_de: set | None = None):
    """Passage chronologique. Par défaut, une ligne par joueur entré en jeu. `absents_de` : matchs pour lesquels
    tout l'effectif est rendu, minutes 0 comprises (projection d'avant-match, où l'on ignore qui jouera) ; les
    rythmes n'avancent qu'avec les minutes jouées."""
    db = sqlite3.connect("file:%s?mode=ro" % os.path.join(sortie, "historique.sqlite").replace("\\", "/"), uri=True)
    bareme = defaultdict(dict)
    for poste, stat, cat, poids in db.execute("SELECT poste, stat, categorie, poids FROM bareme"):
        if cat not in DECISIVES and poids:
            bareme[poste][stat] = poids
    stats_aa = sorted({s for d in bareme.values() for s in d})
    stats_dec = ["goals", "goal_assist"] + AUTRES_POS + AUTRES_NEG
    stats = stats_aa + [s for s in stats_dec if s not in stats_aa]
    idx = {s: i for i, s in enumerate(stats)}
    W_reste = {p: np.array([0.0 if s in SCENARIO else bareme[p].get(s, 0.0) for s in stats]) for p in POSTES}
    w_gc = {p: bareme[p].get("goals_conceded", 0.0) for p in POSTES}
    w_cs = {p: bareme[p].get("clean_sheet_60", 0.0) for p in POSTES}
    marques = ",".join("?" * len(competitions))
    lignes = db.execute(
        "SELECT a.match_id, m.date, m.saison, m.dom, m.ext, m.buts_dom, m.buts_ext, a.equipe, a.cote, a.joueur, "
        "a.poste, a.titulaire, a.minutes, a.aa, a.score, a.niveau, %s FROM apparitions a JOIN matchs m ON m.id = a.match_id "
        "WHERE %s a.equipe IS NOT NULL AND m.ligue IN (%s) ORDER BY m.date, a.match_id"
        % (", ".join("a.s_" + s for s in stats), "" if absents_de else "a.minutes > 0 AND", marques), competitions).fetchall()
    absents_de = absents_de or set()
    lignes = [l for l in lignes if (l[12] or 0) > 0 or l[0] in absents_de]
    jouees = [l for l in lignes if (l[12] or 0) > 0]

    prior = {p: np.zeros(len(stats)) for p in POSTES}
    mins = {p: 0.0 for p in POSTES}
    for l in jouees:
        if l[2] in SAISONS_AJUSTEMENT and l[10] in prior:
            prior[l[10]] += np.nan_to_num(np.array(l[16:], dtype=float))
            mins[l[10]] += l[12]
    prior = {p: prior[p] / (mins[p] / 90) for p in POSTES}
    buts_ligue = np.mean([l[5] + l[6] for l in jouees if l[2] in SAISONS_AJUSTEMENT]) / 2

    joueurs, concede, attaque = {}, {}, {}
    par_match = defaultdict(list)
    for l in lignes:
        par_match[l[0]].append(l)
    apparitions = []
    for mid in dict.fromkeys(l[0] for l in lignes):
        apps = par_match[mid]
        maj = []
        for l in apps:
            mid_, date, saison, dom, ext, bd, be, equipe, cote, joueur, poste, tit, mn, aa, score, niv = l[:16]
            mn = mn or 0
            if poste not in W_reste:
                continue
            v = np.nan_to_num(np.array(l[16:], dtype=float))
            r = joueurs.setdefault(joueur, Rythme(len(stats), DEMI_VIE))
            adv = ext if cote == "dom" else dom
            c = concede.setdefault((adv, poste), Rythme(len(stats), DEMI_VIE))
            t = attaque.setdefault(equipe, Rythme(1, DEMI_VIE))
            r90 = r.par90(prior[poste], K)
            r90_dec = r.par90(prior[poste], K_DECISIF)
            att = float(W_reste[poste] @ r90) * mn / 90
            fadv = float(W_reste[poste] @ c.par90(prior[poste], K)) / max(float(W_reste[poste] @ prior[poste]), 1e-6)
            gc_reel = v[idx["goals_conceded"]]
            apparitions.append({
                "match": mid, "saison": saison, "equipe": equipe, "cote": cote, "joueur": joueur, "poste": poste,
                "titulaire": tit, "minutes": mn, "score": score, "niveau_reel": niv,
                "aa_reste_reel": (aa or 0.0) - w_cs[poste] * v[idx["clean_sheet_60"]] - w_gc[poste] * gc_reel,
                "attendu": att, "attendu90": float(W_reste[poste] @ r90), "facteur_adv": fadv, "date": date,
                "buts90": r90_dec[idx["goals"]], "passes90": r90_dec[idx["goal_assist"]],
                "pos90": sum(r90_dec[idx[s]] for s in AUTRES_POS), "neg90": sum(r90_dec[idx[s]] for s in AUTRES_NEG),
                "attaque_equipe": t.par90(np.array([buts_ligue]), 90 * 5)[0],
                "pour": bd if cote == "dom" else be, "contre": be if cote == "dom" else bd,
                "buts_reels": v[idx["goals"]], "passes_reelles": v[idx["goal_assist"]]})
            if mn > 0:
                maj.append((joueur, poste, adv, equipe, v, mn))
        for joueur, poste, adv, equipe, v, mn in maj:
            joueurs[joueur].ajouter(v, mn)
            concede[(adv, poste)].ajouter(v, mn)
        for equipe in {m[3] for m in maj}:
            l0 = next(l for l in apps if l[7] == equipe)
            attaque[equipe].ajouter(np.array([float(l0[5] if l0[8] == "dom" else l0[6])]), 90.0)
    return apparitions, w_cs, w_gc, buts_ligue


def avec_cotes(aps: list[dict], sortie: str) -> list[dict]:
    """Ajoute λ pour, λ contre et P(victoire) d'après les cotes ; écarte les apparitions sans cotes."""
    cotes = charger_cotes(sortie)
    table = TableLambda()
    lam = {mid: table.resoudre(*cotes[mid]) for mid in {x["match"] for x in aps} if mid in cotes}
    for x in aps:
        if x["match"] in lam:
            lh, la = lam[x["match"]]
            x["lambda_pour"], x["lambda_contre"] = (lh, la) if x["cote"] == "dom" else (la, lh)
            c = cotes[x["match"]]
            x["p_v"] = c[0] if x["cote"] == "dom" else c[2]
    return [x for x in aps if "p_v" in x]


# --------------------------------------------------------------------------
# Ajustements sur 2023-25
# --------------------------------------------------------------------------

def ajuster(aps: list[dict]):
    """Correction de contexte de l'AA restant, effet du scénario réel, résidus, part des buts avec passe."""
    coef, scen, residus = {}, {}, {}
    for poste in POSTES:
        a = [x for x in aps if x["poste"] == poste]
        A = np.array([x["attendu"] for x in a])
        X = np.column_stack([A, A * np.array([x["facteur_adv"] for x in a]), A * np.array([x["cote"] == "dom" for x in a]),
                             A * np.array([x["p_v"] for x in a])])
        y = np.array([x["aa_reste_reel"] for x in a])
        coef[poste], *_ = np.linalg.lstsq(X, y, rcond=None)
        r = y - X @ coef[poste]
        S = np.column_stack([np.array([x["pour"] - x["lambda_pour"] for x in a]),
                             np.array([x["contre"] - x["lambda_contre"] for x in a])])
        scen[poste], *_ = np.linalg.lstsq(S, r, rcond=None)
        residus[poste] = r - S @ scen[poste]
    return coef, scen, residus


# --------------------------------------------------------------------------
# Simulation d'une équipe dans un match
# --------------------------------------------------------------------------

def simuler_equipe(joueurs: list[dict], lam_pour: float, lam_contre: float, coef, scen, residus, w_cs, w_gc,
                   part_passe: float, n: int, rng) -> np.ndarray:
    """Renvoie un tableau (n tirages × joueurs) de scores, avec un même scénario pour toute l'équipe."""
    pour = rng.poisson(lam_pour, n)
    contre = rng.poisson(lam_contre, n)
    m = np.array([j["minutes"] for j in joueurs], float)
    force = lam_pour / max(np.mean([j["attaque_equipe"] for j in joueurs]), 0.2)
    e_buts = np.array([j["buts90"] for j in joueurs]) * m / 90 * force
    e_pass = np.array([j["passes90"] for j in joueurs]) * m / 90 * force
    autres = max(lam_pour - e_buts.sum(), 0.03 * lam_pour)            # remplaçants absents, csc adverses
    pb = np.append(e_buts, autres)
    pb /= pb.sum()
    buts = rng.multinomial(pour, pb)[:, :-1]
    avec_passe = rng.binomial(pour, part_passe)
    pp = np.append(e_pass, max(lam_pour * part_passe - e_pass.sum(), 0.03 * lam_pour))
    pp /= pp.sum()
    passes = rng.multinomial(avec_passe, pp)[:, :-1]
    pos = rng.poisson(np.array([j["pos90"] for j in joueurs]) * m / 90, (n, len(joueurs)))
    neg = rng.poisson(np.array([j["neg90"] for j in joueurs]) * m / 90, (n, len(joueurs)))
    present = m >= 60
    cs = (contre == 0)[:, None] & present[None, :]
    encaisses = np.where(m[None, :] >= 85, contre[:, None], rng.binomial(contre[:, None], np.minimum(m / 90, 1)[None, :]))
    postes = [j["poste"] for j in joueurs]
    gardien = np.array([p == "Goalkeeper" for p in postes])
    net = buts + passes + pos - neg + (cs & gardien[None, :])
    aa = np.empty((n, len(joueurs)))
    for k, j in enumerate(joueurs):
        p = j["poste"]
        x = np.array([j["attendu"], j["attendu"] * j["facteur_adv"], j["attendu"] * (j["cote"] == "dom"),
                      j["attendu"] * j["p_v"]])
        base = float(x @ coef[p])
        aa[:, k] = (base + scen[p][0] * (pour - lam_pour) + scen[p][1] * (contre - lam_contre)
                    + rng.choice(residus[p], n) + w_cs[p] * cs[:, k] + w_gc[p] * encaisses[:, k])
    return score_final(niveau(net), aa)


# --------------------------------------------------------------------------
# Évaluation
# --------------------------------------------------------------------------

def evaluer(args) -> int:
    from historique import COUPES, LIGUES, matchs_de
    rng = np.random.default_rng(1)
    # Rythmes nourris par tous les matchs, coupes comprises ; ajustement et test sur le championnat (comparables)
    aps, w_cs, w_gc, buts_ligue = preparer(args.sortie, tuple(LIGUES + COUPES))
    en_ligue = matchs_de(os.path.join(args.sortie, "historique.sqlite"), LIGUES)
    aps = [x for x in aps if x["match"] in en_ligue]
    aps = avec_cotes(aps, args.sortie)
    evaluable = lambda x: x["titulaire"] and x["minutes"] >= 60
    aj = [x for x in aps if x["saison"] in SAISONS_AJUSTEMENT and evaluable(x)]
    coef, scen, residus = ajuster(aj)
    tous_aj = [x for x in aps if x["saison"] in SAISONS_AJUSTEMENT]
    part_passe = sum(x["passes_reelles"] for x in tous_aj) / max(sum(x["buts_reels"] for x in tous_aj), 1)

    # Référence : part des matchs à 60+ et 75+ du joueur (titulaire 60 min), rétrécie vers son poste (k = 5 matchs)
    base = {(p, s): np.mean([x["score"] >= s for x in aj if x["poste"] == p]) for p in POSTES for s in SEUILS}
    histo = defaultdict(list)
    for x in aps:
        if evaluable(x):
            h = histo[x["joueur"]]
            for s in SEUILS:
                x["naif_%d" % s] = (sum(v >= s for v in h) + 5 * base[(x["poste"], s)]) / (len(h) + 5)
            x["naif_moy"] = np.mean(h[-10:]) if h else np.nan
            h.append(x["score"])

    # Simulation de 2025-26, équipe par équipe
    te_eq = defaultdict(list)
    for x in aps:
        if x["saison"] == SAISON_TEST:
            te_eq[(x["match"], x["equipe"])].append(x)
    corr_paires_sim, corr_paires_reel = [], []
    for (mid, eq), joueurs in te_eq.items():
        s = simuler_equipe(joueurs, joueurs[0]["lambda_pour"], joueurs[0]["lambda_contre"], coef, scen, residus,
                           w_cs, w_gc, part_passe, args.tirages, rng)
        for k, j in enumerate(joueurs):
            j["sim_moy"] = float(s[:, k].mean())
            for seuil in SEUILS:
                j["sim_%d" % seuil] = float((s[:, k] >= seuil).mean())
        tit = [k for k, j in enumerate(joueurs) if evaluable(j)]
        if len(tit) >= 2:
            a, b = tit[0], tit[1]
            corr_paires_sim.append((s[:200, a], s[:200, b]))
            corr_paires_reel.append((joueurs[a]["score"], joueurs[b]["score"]))

    te = [x for x in aps if x["saison"] == SAISON_TEST and evaluable(x)]
    y = np.array([x["score"] for x in te])
    L = ["# Étape 4 — simulation de match corrélée", "",
         "Titulaires restés au moins 60 min, 4 championnats, minutes réelles prises comme hypothèse. Ajustement sur "
         "2023-25, test sur 2025-26 (%d apparitions, %d tirages par match)." % (len(te), args.tirages), "",
         "## 1. Score moyen", "", "| Méthode | Erreur absolue moyenne |", "|---|---|"]
    nm = np.array([x["naif_moy"] for x in te])
    ok = ~np.isnan(nm)
    L.append("| Moyenne des 10 derniers matchs (joueurs avec historique) | %.2f |" % np.mean(np.abs(nm[ok] - y[ok])))
    L.append("| Simulation, même échantillon | %.2f |" % np.mean(np.abs(np.array([x["sim_moy"] for x in te])[ok] - y[ok])))
    L.append("| Simulation, tous | %.2f |" % np.mean(np.abs(np.array([x["sim_moy"] for x in te]) - y)))
    for seuil in SEUILS:
        yy = (y >= seuil).astype(float)
        ps = np.clip(np.array([x["sim_%d" % seuil] for x in te]), 1e-3, 1 - 1e-3)
        pn = np.clip(np.array([x["naif_%d" % seuil] for x in te]), 1e-3, 1 - 1e-3)
        ll = lambda p: float(-np.mean(yy * np.log(p) + (1 - yy) * np.log(1 - p)))
        L += ["", "## 2. P(score ≥ %d) — taux réel %.1f %%" % (seuil, 100 * yy.mean()), "",
              "| Méthode | Brier | Log loss |", "|---|---|---|",
              "| Part de matchs à %d+ du joueur (rétrécie) | %.4f | %.4f |" % (seuil, np.mean((pn - yy) ** 2), ll(pn)),
              "| Simulation | %.4f | %.4f |" % (np.mean((ps - yy) ** 2), ll(ps)), "",
              "| Tranche annoncée | Apparitions | Annoncé | Réalisé |", "|---|---|---|---|"]
        for a, b in ((0, .1), (.1, .2), (.2, .3), (.3, .4), (.4, .5), (.5, .6), (.6, .8), (.8, 1.01)):
            m = (ps >= a) & (ps < b)
            if m.sum() >= 20:
                L.append("| %d–%d %% | %d | %.1f %% | %.1f %% |" % (100 * a, min(100, 100 * b), m.sum(), 100 * ps[m].mean(),
                                                                   100 * yy[m].mean()))
    sim_a = np.concatenate([a for a, _ in corr_paires_sim])
    sim_b = np.concatenate([b for _, b in corr_paires_sim])
    re_a = np.array([a for a, _ in corr_paires_reel])
    re_b = np.array([b for _, b in corr_paires_reel])
    L += ["", "## 3. Corrélation entre deux coéquipiers titulaires", "",
          "- Réelle (2025-26) : %.2f ; simulée : %.2f." % (np.corrcoef(re_a, re_b)[0, 1], np.corrcoef(sim_a, sim_b)[0, 1]),
          "", "## 4. Paramètres", "",
          "- Part des buts avec passe décisive : %.2f ; buts par équipe et par match en ligue : %.2f." % (part_passe, buts_ligue),
          "- Effet du scénario sur l'AA (par but marqué / encaissé au-delà de l'attendu) : %s." % "; ".join(
              "%s %+.2f / %+.2f" % (p, scen[p][0], scen[p][1]) for p in POSTES), ""]
    texte = "\n".join(L) + "\n"
    with open(os.path.join(args.sortie, "rapport_simulation.md"), "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Étape 4 : simulation de match corrélée")
    ap.add_argument("--sortie", default=SORTIE)
    sous = ap.add_subparsers(dest="commande", required=True)
    e = sous.add_parser("evaluer")
    e.add_argument("--tirages", type=int, default=4000)
    sys.stdout.reconfigure(encoding="utf-8")
    args = ap.parse_args()
    return {"evaluer": evaluer}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
