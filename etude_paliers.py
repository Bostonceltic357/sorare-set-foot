"""Étude des paliers 5 et 6 (440 et 480) sur des sets passés : ce qui fait une compo gagnante, et ce que les
projections d'avant-match n'avaient pas vu.

  collecter : pour une période, projections d'avant-match (modèle ajusté sur les matchs d'avant la période) de
              tous les titulaires, avec le contexte du match et le vrai score ; tirages des joueurs de la galerie.
  analyser  : 1. par bloc de matchs (vendredi–lundi, mardi–jeudi), toutes les compos de la galerie qui ont
                 réellement dépassé 440 et 480, la chance que le modèle leur donnait, et la meilleure compo du modèle ;
              2. joueur par joueur, l'écart entre vrai score et projection selon le contexte (poste, cote, lieu,
                 adversaire, buts attendus, forme, fréquence passée de 80+) ; un motif n'est retenu que s'il
                 se répète, dans le même sens, sur toutes les périodes.
La galerie actuelle sert de réserve de cartes pour toutes les périodes (bonus d'édition actuels).

Usage :
    python etude_paliers.py collecter --debut 2026-08-28 --fin 2026-10-30 --nom set_precedent
    python etude_paliers.py analyser set_2526 set_precedent set_actuel
Écrit donnees/etude/paliers_5_6.md.
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import datetime

import numpy as np

import moteur as mo

BRUT = os.path.join("donnees", "brut", "etude")
SORTIE = os.path.join("donnees", "etude")
HISTO = os.path.join("donnees", "historique")
GALERIE = os.path.join("donnees", "brut", "galerie", "compte1.json")
CIBLES = (440, 480)
P_MIN = 0.85                 # seuil de titularisation du conseil du jour (modèle seul : pas de RotoWire dans le passé)


# --------------------------------------------------------------------------
# Collecte
# --------------------------------------------------------------------------

def collecter(args) -> int:
    import projections as pj
    t0 = time.time()
    db = sqlite3.connect("file:%s?mode=ro" % os.path.join(HISTO, "historique.sqlite").replace("\\", "/"), uri=True)
    P = pj.projeter(HISTO, args.debut, args.fin, n=args.tirages)
    with open(GALERIE, encoding="utf-8") as f:
        cartes = json.load(f)["cartes"]
    galerie = {}
    for c in cartes:
        g = galerie.setdefault(c["joueur"], {"bonus": c["bonus"], "postes": c["postes"]})
        g["bonus"] = max(g["bonus"], c["bonus"])
    passes = defaultdict(list)
    for j, d, sc, mn in db.execute("SELECT a.joueur, m.date, a.score, a.minutes FROM apparitions a JOIN matchs m "
                                   "ON m.id = a.match_id WHERE a.minutes > 0 AND a.score IS NOT NULL ORDER BY m.date"):
        passes[j].append((d, sc, mn))
    titulaires, tirages = [], {}
    rng = np.random.default_rng(1)
    for mid, m in P.items():
        for j, d in m["joueurs"].items():
            r = db.execute("SELECT titulaire, minutes, score FROM apparitions WHERE match_id = ? AND joueur = ?",
                           (mid, j)).fetchone()
            reel_tit = bool(r and r[0] and (r[1] or 0) > 0)
            if j in galerie:
                # compté titulaire (comme le conseil du jour) : les tirages où il ne démarre pas sont remplacés par
                # des tirages où il démarre ; la corrélation avec le match est gardée pour les autres tirages
                t = d["tirages"].copy()
                tit = d["titulaire"]
                if tit.any() and (~tit).any():
                    t[~tit] = rng.choice(t[tit], int((~tit).sum()))
                tirages[(mid, j)] = {"date": m["date"], "t": t,
                                     "reel": float(r[2] or 0) if r else 0.0, "titulaire": reel_tit,
                                     "p_tit": float(d["p_tit"])}
            if not reel_tit:
                continue
            avant = [x for x in passes[j] if x[0] < m["date"]]
            l10 = [x[1] for x in avant[-10:]]
            h15 = [x[1] for x in avant if x[2] >= 60][-15:]
            st = d["tirages"][d["titulaire"]] if d["titulaire"].any() else d["tirages"]
            titulaires.append({
                "match": mid, "date": m["date"], "joueur": j, "poste": d["poste"], "cote": d["cote"], "p_v": d["p_v"],
                "adversaire": d["adversaire"], "buts_pour": d["buts_pour"], "buts_contre": d["buts_contre"],
                "l10": float(np.mean(l10)) if len(l10) >= 3 else np.nan,
                "l5": float(np.mean([x[1] for x in avant[-5:]])) if len(avant) >= 3 else np.nan,
                "h80": float(np.mean(np.array(h15) >= 80)) if len(h15) >= 5 else np.nan,
                "proj": float(st.mean()), "p75": float((st >= 75).mean()), "p90": float((st >= 90).mean()),
                "reel": float(r[2] or 0), "minutes": int(r[1] or 0), "galerie": j in galerie})
    os.makedirs(BRUT, exist_ok=True)
    with open(os.path.join(BRUT, args.nom + ".pkl"), "wb") as f:
        pickle.dump({"debut": args.debut, "fin": args.fin, "titulaires": titulaires, "tirages": tirages,
                     "galerie": galerie}, f)
    print("%s : %d titulaires, %d tirages de la galerie (%.0f s)" % (args.nom, len(titulaires), len(tirages), time.time() - t0))
    return 0


# --------------------------------------------------------------------------
# 1. Compos gagnantes par bloc
# --------------------------------------------------------------------------

def bloc(date: str) -> str:
    d = datetime.fromisoformat(date.replace("Z", "+00:00"))
    an, sem, jour = d.isocalendar()
    if jour >= 5:                        # vendredi, samedi, dimanche
        return "%d-S%02d week-end" % (an, sem)
    if jour == 1:                        # lundi : fin du week-end précédent
        prec = d.fromordinal(d.toordinal() - 1).isocalendar()
        return "%d-S%02d week-end" % (prec[0], prec[1])
    return "%d-S%02d semaine" % (an, sem)


EMPL = ("Goalkeeper", "Defender", "Midfielder", "Forward")


def compos_reelles(joueurs: list[dict], cible: float, haut: int = 14) -> list[tuple]:
    """Toutes les compos (gardien, défenseur, milieu, attaquant, libre de champ) au-dessus de la cible avec les vrais
    scores, parmi les `haut` meilleurs de chaque poste ; capitaine = meilleur vrai score. -> [(total, joueurs)]."""
    par = {p: sorted([x for x in joueurs if p in x["postes"]], key=lambda x: -x["reel"] * (1 + x["bonus"]))[:haut]
           for p in EMPL}
    champ = sorted([x for x in joueurs if any(p in x["postes"] for p in EMPL[1:])],
                   key=lambda x: -x["reel"] * (1 + x["bonus"]))[:2 * haut]
    vues, out = set(), []
    for g in par["Goalkeeper"]:
        for d in par["Defender"]:
            for m in par["Midfielder"]:
                for a in par["Forward"]:
                    base = (g, d, m, a)
                    noms = {x["joueur"] for x in base}
                    if len(noms) < 4:
                        continue
                    for l in champ:
                        if l["joueur"] in noms:
                            continue
                        e = base + (l,)
                        cle = frozenset(x["joueur"] for x in e)
                        if cle in vues:
                            continue
                        s = [x["reel"] for x in e]
                        total = sum(x["reel"] * (1 + x["bonus"]) for x in e) + 0.5 * max(s)
                        if total >= cible:
                            vues.add(cle)
                            out.append((total, e))
    return sorted(out, key=lambda x: -x[0])


def chance_modele(e: tuple, cible: float) -> float:
    """Chance que le modèle donnait à une compo avant les matchs (meilleur capitaine selon le modèle)."""
    base = sum(x["t"] * (1 + x["bonus"]) for x in e)
    return max(float(np.mean(base + 0.5 * x["t"] >= cible)) for x in e)


def analyser_blocs(etudes: dict) -> tuple[list[str], list[dict]]:
    L = ["## 1. Les compos qui ont vraiment passé 440 et 480", "",
         "Pour chaque bloc de matchs (vendredi–lundi ou mardi–jeudi), toutes les compos de ta galerie qui ont "
         "dépassé la cible avec les vrais scores, et la chance que le modèle leur donnait avant les matchs. "
         "Joueurs titulaires seulement, premier match du bloc.", "",
         "| Période | Blocs | Blocs où 440 était atteignable | Compos ≥ 440 (moyenne par bloc gagnable) | Blocs où 480 était atteignable "
         "| Chance modèle des compos ≥ 440 (médiane) | Meilleure compo du modèle : chance annoncée / passée réellement |",
         "|---|---|---|---|---|---|---|"]
    gagnants = []
    for nom, E in etudes.items():
        par_bloc = defaultdict(dict)
        for (mid, j), x in E["tirages"].items():
            b = bloc(x["date"])
            if j not in par_bloc[b] or x["date"] < par_bloc[b][j]["date"]:
                par_bloc[b][j] = dict(x, joueur=j, match=mid, **E["galerie"][j])
        n440 = n480 = 0
        nb_compos, chances, annonce, passe = [], [], [], 0
        for b, js in sorted(par_bloc.items()):
            dispo = [x for x in js.values() if x["titulaire"]]
            c440 = compos_reelles(dispo, 440)
            c480 = [c for c in c440 if c[0] >= 480]
            if c440:
                n440 += 1
                nb_compos.append(len(c440))
                for total, e in c440[:200]:
                    q = chance_modele(e, 440)
                    chances.append(q)
                    gagnants.append({"periode": nom, "bloc": b, "total": total, "joueurs": e, "q": q})
            n480 += bool(c480)
            # meilleure compo du modèle, sur tous les joueurs du bloc (titulaires ou non : il ne le savait pas)
            cands = []
            for x in js.values():
                if x["p_tit"] < P_MIN:            # comme le conseil du jour : titulaire probable seulement
                    continue
                t = x["t"]
                h = len(t) // 2
                cands.append(mo.Candidat(x["joueur"], x["joueur"], tuple(x["postes"]), x["bonus"], t[:h], t[h:],
                                         {"reel": x["reel"] if x["titulaire"] else 0.0}))
            e = mo.construire(mo.regrouper(cands), 440)
            if e:
                annonce.append(e["q"])
                cs = e["cartes"]
                reel = sum(c.infos["reel"] * (1 + c.bonus) for c in cs) + 0.5 * cs[e["capitaine"]].infos["reel"]
                passe += reel >= 440
        L.append("| %s | %d | %d | %.0f | %d | %.1f %% | %.1f %% / %d sur %d |" % (
            nom, len(par_bloc), n440, np.mean(nb_compos) if nb_compos else 0, n480,
            100 * np.median(chances) if chances else 0, 100 * np.mean(annonce) if annonce else 0, passe, len(annonce)))
    return L + [""], gagnants


def portrait_gagnants(gagnants: list[dict], T: dict) -> list[str]:
    """Ce qui distingue les joueurs des compos gagnantes : poste, capitaine, regroupements, surprise."""
    if not gagnants:
        return []
    idx = {(x["match"], x["joueur"]): x for E in T.values() for x in E}
    L = ["### Portrait des compos gagnantes (440+)", ""]
    meme_match, ecarts, cap_poste, contrib = [], [], defaultdict(int), defaultdict(list)
    for g in gagnants:
        e = g["joueurs"]
        mids = [x["match"] for x in e]
        meme_match.append(max(mids.count(m) for m in mids))
        cap = max(e, key=lambda x: x["reel"])
        cap_poste[[p for p in EMPL if p in cap["postes"]][0]] += 1
        for x in e:
            f = idx.get((x["match"], x["joueur"]))
            if f:
                ecarts.append(f["reel"] - f["proj"])
                contrib[f["poste"]].append(f["reel"] - f["proj"])
    n = len(gagnants)
    L += ["- %d compos gagnantes étudiées. Plus grand groupe de joueurs d'un même match : %s." % (
        n, ", ".join("%d joueur(s) : %d %%" % (k, round(100 * meme_match.count(k) / n)) for k in sorted(set(meme_match)))),
          "- Capitaine (meilleur vrai score) : %s." % ", ".join("%s %d %%" % (p, round(100 * v / n)) for p, v in sorted(cap_poste.items(), key=lambda x: -x[1])),
          "- Un joueur de compo gagnante fait en moyenne %+.0f points de plus que sa projection. Par poste : %s." % (
              np.mean(ecarts), ", ".join("%s %+.0f" % (p, np.mean(v)) for p, v in contrib.items())),
          "- Chance que le modèle donnait à ces compos : médiane %.1f %%, %d %% d'entre elles au-dessus de 5 %%." % (
              100 * np.median([g["q"] for g in gagnants]), round(100 * np.mean([g["q"] > 0.05 for g in gagnants]))), ""]
    return L


# --------------------------------------------------------------------------
# 2. Ce que le modèle n'a pas vu
# --------------------------------------------------------------------------

def tranches(v: np.ndarray, bornes: list) -> list:
    return [(lo, hi, (v >= lo) & (v < hi)) for lo, hi in zip(bornes[:-1], bornes[1:])]


CRITERES = [
    ("Poste", lambda x: {"Goalkeeper": 0, "Defender": 1, "Midfielder": 2, "Forward": 3}[x["poste"]], [0, 1, 2, 3, 4],
     ["gardien", "défenseur", "milieu", "attaquant"]),
    ("Lieu", lambda x: 1.0 if x["cote"] == "dom" else 0.0, [0, 0.5, 1.5], ["extérieur", "domicile"]),
    ("P(victoire)", lambda x: x["p_v"], [0, 0.3, 0.5, 0.65, 1.01], None),
    ("Buts attendus de l'équipe", lambda x: x["buts_pour"], [0, 1.0, 1.4, 1.8, 9], None),
    ("Adversaire (AA concédé au poste)", lambda x: x["adversaire"], [0, 0.9, 1.0, 1.1, 9], None),
    ("L10 moins projection", lambda x: x["l10"] - x["proj"], [-99, -5, 0, 5, 10, 99], None),
    ("Forme : L5 moins L10", lambda x: x["l5"] - x["l10"], [-99, -8, 0, 8, 99], None),
    ("80+ dans les 15 derniers matchs", lambda x: x["h80"], [0, 0.07, 0.2, 0.35, 1.01], None),
    ("Projection du modèle", lambda x: x["proj"], [0, 45, 52, 60, 68, 101], None),
]


def analyser_joueurs(T: dict) -> list[str]:
    L = ["## 2. Ce que les projections n'avaient pas vu", "",
         "Titulaires de toutes les équipes. Pour chaque critère connu avant le match : écart moyen entre vrai score et "
         "projection, et fréquence réelle de 75+ face à celle annoncée. **Motif confirmé** = même sens, au moins 3 points "
         "d'écart moyen ou 4 points de fréquence de 75+, sur toutes les périodes.", ""]
    confirmes = []
    for nom_c, f, bornes, etiquettes in CRITERES:
        L += ["### %s" % nom_c, "", "| Tranche | " + " | ".join("%s : n, écart moyen, 75+ réel/annoncé" % p for p in T) + " |",
              "|---|" + "---|" * len(T)]
        lignes = defaultdict(list)
        signes = defaultdict(list)
        for p, X in T.items():
            v = np.array([f(x) for x in X], float)
            r = np.array([x["reel"] for x in X]); pr = np.array([x["proj"] for x in X]); p75 = np.array([x["p75"] for x in X])
            for k, (lo, hi, s) in enumerate(tranches(v, bornes)):
                s = s & ~np.isnan(v)
                if s.sum() < 30:
                    lignes[k].append("—")
                    signes[k].append(None)
                    continue
                ec, d75 = float(np.mean(r[s] - pr[s])), float(np.mean(r[s] >= 75) - np.mean(p75[s]))
                lignes[k].append("%d, %+.1f, %d/%d %%" % (s.sum(), ec, round(100 * np.mean(r[s] >= 75)), round(100 * np.mean(p75[s]))))
                signes[k].append((ec, d75))
        for k in sorted(lignes):
            lo, hi = bornes[k], bornes[k + 1]
            nom_t = etiquettes[k] if etiquettes else "%g à %g" % (lo, hi)
            L.append("| %s | %s |" % (nom_t, " | ".join(lignes[k])))
            s = signes[k]
            if all(x is not None for x in s):
                for i, seuil, quoi in ((0, 3.0, "écart moyen"), (1, 0.04, "fréquence de 75+")):
                    vals = [x[i] for x in s]
                    if all(v_ >= seuil for v_ in vals) or all(v_ <= -seuil for v_ in vals):
                        confirmes.append("%s, %s : %s %s sur toutes les périodes (%s)" % (
                            nom_c, nom_t, quoi, "sous-estimé(e)" if vals[0] > 0 else "surestimé(e)",
                            ", ".join(("%+.1f" % v_) if i == 0 else ("%+d pts" % round(100 * v_)) for v_ in vals)))
        L.append("")
    tete = ["### Motifs confirmés", ""] + (["- " + c for c in confirmes] or ["- Aucun."]) + [""]
    return tete + L


def analyser(args) -> int:
    etudes = {}
    for nom in args.noms:
        with open(os.path.join(BRUT, nom + ".pkl"), "rb") as f:
            etudes[nom] = pickle.load(f)
    T = {nom: E["titulaires"] for nom, E in etudes.items()}
    L = ["# Paliers 5 et 6 : ce qui fait passer, ce que le modèle ne voit pas", "",
         "Périodes : %s. Galerie actuelle comme réserve de cartes pour toutes les périodes ; projections d'avant-match "
         "du modèle actuel, ajusté chaque fois sur les seuls matchs d'avant la période." % "; ".join(
             "%s (%s → %s)" % (n, E["debut"], E["fin"]) for n, E in etudes.items()), ""]
    blocs, gagnants = analyser_blocs(etudes)
    L += blocs + portrait_gagnants(gagnants, T) + analyser_joueurs(T)
    os.makedirs(SORTIE, exist_ok=True)
    with open(os.path.join(SORTIE, "paliers_5_6.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("\n".join(L))
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Étude des paliers 5 et 6")
    sous = ap.add_subparsers(dest="cmd", required=True)
    c = sous.add_parser("collecter")
    c.add_argument("--debut", required=True)
    c.add_argument("--fin", required=True)
    c.add_argument("--nom", required=True)
    c.add_argument("--tirages", type=int, default=2000)
    a = sous.add_parser("analyser")
    a.add_argument("noms", nargs="+")
    args = ap.parse_args()
    return collecter(args) if args.cmd == "collecter" else analyser(args)


if __name__ == "__main__":
    sys.exit(main())
