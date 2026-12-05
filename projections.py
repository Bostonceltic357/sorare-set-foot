"""Projections d'avant-match : tirages joints du score Sorare de chaque joueur de l'effectif, match par match.

Pour chaque match visé, avec seulement ce qui était connu avant le coup d'envoi :
  1. Minutes : P(titulaire) du modèle des minutes (recalée à 11 par équipe) et P(entre en jeu | remplaçant) ;
     les minutes jouées sont tirées dans celles observées des titulaires, ou des entrants, au même poste.
  2. Score : simulation corrélée de simulation.py, avec un même scénario pour les deux équipes du match (les buts
     de l'une sont les buts encaissés par l'autre) et les minutes tirées pour chaque joueur et chaque tirage.
     Un joueur qui ne joue pas fait 0 ; un entrant part à 35 comme un titulaire.
Les modèles sont ajustés sur tous les matchs joués avant la période visée (début de la saison en cours compris :
le niveau des scores bouge d'une saison à l'autre). Les tirages de deux matchs différents sont
indépendants : additionner tirage par tirage les scores de joueurs de matchs différents est donc légitime, et
pour deux joueurs d'un même match cela garde leur corrélation.

Approximations : titularisations tirées joueur par joueur (le nombre de titulaires varie autour de 11) ; la part
non expliquée de l'AA et l'effet du scénario sont ramenés aux minutes jouées.
"""

from __future__ import annotations

import os
import sqlite3
from collections import defaultdict

import numpy as np

import minutes as mn
import simulation as sm
from historique import DU_SET

POSTES = sm.POSTES
ECART_AA = 1.4          # facteur sur l'écart de l'AA à son attendu, réglé du 15/09 au 29/10/2026 (avant le set) : gros scores calibrés


def _db(sortie: str):
    return sqlite3.connect("file:%s?mode=ro" % os.path.join(sortie, "historique.sqlite").replace("\\", "/"), uri=True)


def matchs_vises(sortie: str, debut: str, fin: str) -> dict:
    """Matchs du set entre deux dates (ISO, UTC) : id -> (date, compétition, domicile, extérieur)."""
    comps = tuple(DU_SET)
    q = ("SELECT id, date, ligue, dom, ext FROM matchs WHERE date >= ? AND date < ? AND ligue IN (%s) ORDER BY date"
         % ",".join("?" * len(comps)))
    return {r[0]: r[1:] for r in _db(sortie).execute(q, (debut, fin) + comps)}


def minutes_observees(sortie: str, depuis: str, avant: str) -> dict:
    """Poste -> (minutes des titulaires, minutes des entrants), entre deux dates."""
    q = ("SELECT a.poste, a.titulaire, a.minutes FROM apparitions a JOIN matchs m ON m.id = a.match_id "
         "WHERE a.minutes > 0 AND m.date >= ? AND m.date < ?")
    tit, ent = defaultdict(list), defaultdict(list)
    for poste, t, m in _db(sortie).execute(q, (depuis, avant)):
        (tit if t else ent)[poste].append(min(m, 90))
    return {p: (np.array(tit[p], float), np.array(ent[p], float)) for p in POSTES}


def probas_minutes(sortie: str, cibles: set, depuis: str, avant: str) -> dict:
    """(match, joueur) -> (P(titulaire) recalée à 11, P(entre | remplaçant)) pour les matchs visés."""
    lignes = mn.charger(os.path.join(sortie, "historique.sqlite"), tuple(DU_SET))
    exemples = mn.construire_exemples(lignes)
    sortie_p = {}
    vises = []
    for poste in POSTES:
        ex = [e for e in exemples if e["poste"] == poste]
        aj = [e for e in ex if depuis <= e["date"] < avant]
        Xa = np.array([e["x"] for e in aj])
        w_tit = mn.ajuster(Xa, np.array([e["titulaire"] for e in aj], float))
        rem = [i for i, e in enumerate(aj) if not e["titulaire"]]
        w_ent = mn.ajuster(Xa[rem], np.array([aj[i]["entre"] for i in rem], float))
        te = [e for e in ex if e["match"] in cibles]
        if te:
            Xt = np.array([e["x"] for e in te])
            for e, pt, pe in zip(te, mn.sigmoide(Xt @ w_tit), mn.sigmoide(Xt @ w_ent)):
                e["p_tit"], e["p_ent"] = float(pt), float(pe)
            vises += te
    p_onze = mn.recaler_a_onze(np.array([e["p_tit"] for e in vises]), [(e["match"], e["equipe"]) for e in vises])
    for e, pt in zip(vises, p_onze):
        sortie_p[(e["match"], e["joueur"])] = (float(pt), e["p_ent"])
    return sortie_p


class Parametres:
    """Paramètres de la simulation ajustés sur des saisons passées, et lignes d'avant-match des matchs visés."""

    def __init__(self, sortie: str, cibles: set, depuis: str, avant: str) -> None:
        aps, self.w_cs, self.w_gc, self.buts_ligue = sm.preparer(sortie, tuple(DU_SET), absents_de=cibles)
        self.vises = [x for x in aps if x["match"] in cibles]
        passe = [x for x in aps if x["match"] not in cibles and depuis <= x["date"] < avant]
        passe = sm.avec_cotes(passe, sortie)
        aj = [x for x in passe if x["titulaire"] and x["minutes"] >= 60]
        self.coef, self.scen, self.residus = sm.ajuster(aj)
        self.part_passe = sum(x["passes_reelles"] for x in passe) / max(sum(x["buts_reels"] for x in passe), 1)
        self.vises = sm.avec_cotes(self.vises, sortie)


def tirer_minutes(js: list[dict], probas: dict, obs: dict, n: int, rng) -> np.ndarray:
    """Minutes (n tirages × joueurs) : titulaire, entrant ou absent, puis minutes au poste."""
    M = np.zeros((n, len(js)))
    for k, j in enumerate(js):
        pt, pe = probas.get((j["match"], j["joueur"]), (0.0, 0.0))
        u = rng.random(n)
        titulaire = u < pt
        entre = ~titulaire & (rng.random(n) < pe)
        tit, ent = obs[j["poste"]]
        M[titulaire, k] = rng.choice(tit, int(titulaire.sum()))
        M[entre, k] = rng.choice(ent, int(entre.sum()))
    return M


def simuler_cote(js: list[dict], M: np.ndarray, pour: np.ndarray, contre: np.ndarray, lam_pour: float,
                 lam_contre: float, P: Parametres, rng) -> np.ndarray:
    """Scores (n × joueurs) d'une équipe, minutes M tirées, buts pour et contre donnés (même scénario)."""
    n, J = M.shape
    force = lam_pour / max(np.mean([j["attaque_equipe"] for j in js]), 0.2)
    part = M / 90
    e_buts = np.array([j["buts90"] for j in js]) * part * force
    e_pass = np.array([j["passes90"] for j in js]) * part * force
    autres = np.maximum(lam_pour - e_buts.sum(1), 0.03 * lam_pour)
    pb = np.column_stack([e_buts, autres])
    buts = rng.multinomial(pour, pb / pb.sum(1, keepdims=True))[:, :-1]
    avec_passe = rng.binomial(pour, P.part_passe)
    autres_p = np.maximum(lam_pour * P.part_passe - e_pass.sum(1), 0.03 * lam_pour)
    pp = np.column_stack([e_pass, autres_p])
    passes = rng.multinomial(avec_passe, pp / pp.sum(1, keepdims=True))[:, :-1]
    pos = rng.poisson(np.array([j["pos90"] for j in js]) * part)
    neg = rng.poisson(np.array([j["neg90"] for j in js]) * part)
    present = M >= 60
    cs = (contre == 0)[:, None] & present
    encaisses = np.where(M >= 85, contre[:, None], rng.binomial(contre[:, None], np.minimum(part, 1)))
    gardien = np.array([j["poste"] == "Goalkeeper" for j in js])
    net = buts + passes + pos - neg + (cs & gardien[None, :])
    aa = np.empty((n, J))
    for k, j in enumerate(js):
        p = j["poste"]
        a90 = j["attendu90"]
        base90 = float(np.array([a90, a90 * j["facteur_adv"], a90 * (j["cote"] == "dom"), a90 * j["p_v"]]) @ P.coef[p])
        variable = ECART_AA * (P.scen[p][0] * (pour - lam_pour) + P.scen[p][1] * (contre - lam_contre)
                               + rng.choice(P.residus[p], n))
        aa[:, k] = base90 * part[:, k] + variable * np.minimum(part[:, k], 1) + P.w_cs[p] * cs[:, k] + P.w_gc[p] * encaisses[:, k]
    s = sm.score_final(sm.niveau(net), aa)
    return np.where(M > 0, s, 0.0)


def projeter(sortie: str, debut: str, fin: str, n: int = 4000, graine: int = 0, depuis: str = "2023-07-01",
             avant: str | None = None) -> dict:
    """Pour chaque match entre debut et fin : date, équipes et, par joueur de l'effectif, poste, équipe,
    tirages du score (n,) et score réel (pour le backtest seulement). Ajustement sur les matchs joués entre
    `depuis` et `avant` (par défaut : le début de la période visée)."""
    avant = avant or debut
    vises = matchs_vises(sortie, debut, fin)
    cibles = set(vises)
    probas = probas_minutes(sortie, cibles, depuis, avant)
    obs = minutes_observees(sortie, depuis, avant)
    P = Parametres(sortie, cibles, depuis, avant)
    par_match = defaultdict(list)
    for x in P.vises:
        par_match[x["match"]].append(x)
    rng = np.random.default_rng(graine)
    sortie_m = {}
    for mid, js in par_match.items():
        date, ligue, dom, ext = vises[mid]
        cotes = {"dom": [j for j in js if j["cote"] == "dom"], "ext": [j for j in js if j["cote"] == "ext"]}
        if not cotes["dom"] or not cotes["ext"]:
            continue
        lh = cotes["dom"][0]["lambda_pour"]
        la = cotes["dom"][0]["lambda_contre"]
        bd, be = rng.poisson(lh, n), rng.poisson(la, n)
        joueurs = {}
        for cote, pour, contre, lp, lc in (("dom", bd, be, lh, la), ("ext", be, bd, la, lh)):
            groupe = cotes[cote]
            M = tirer_minutes(groupe, probas, obs, n, rng)
            S = simuler_cote(groupe, M, pour, contre, lp, lc, P, rng)
            for k, j in enumerate(groupe):
                joueurs[j["joueur"]] = {"poste": j["poste"], "equipe": j["equipe"], "tirages": S[:, k].astype(np.float32),
                                        "reel": float(j["score"] or 0.0),
                                        "p_tit": probas.get((mid, j["joueur"]), (0.0, 0.0))[0]}
        sortie_m[mid] = {"date": date, "ligue": ligue, "dom": dom, "ext": ext, "joueurs": joueurs}
    return sortie_m
