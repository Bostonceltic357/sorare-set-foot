"""Budget de soirs par palier : valeur de la suite du set pour chaque compte (une fois par semaine).

Chaque palier est un jeu dans le jeu : 4 vies, une cible, et le temps qu'on s'accorde. Pour chaque compte et
chaque palier, on trace la courbe « meilleure chance de passer avec 4 vies en T soirs » (T = 1 à 8), toutes
combinaisons d'équipes comprises, sur les vrais matchs et la vraie galerie des 8 prochains soirs
(planificateur, critère chance). On résout ensuite le set entier par programmation dynamique :

    W[k][n] = max sur T de  p_k(T) × (r_k + W[k+1][n - soirs si passé]) + (1 - p_k(T)) × W[1][n - soirs si échec]

W[k][n] : gain espéré d'ici la fin du set avec n soirs de match restants, au palier k avec 4 vies neuves.
Après le palier 6, retour au palier 1. Le passage (planificateur.planifier_budget) se sert de W pour choisir,
à chaque passage, le budget de soirs du palier en cours avec l'état réel du compte (vies, équipes en jeu).

Hypothèse : la semaine qui vient est représentative des suivantes (recalcul chaque lundi).
Fichier produit : donnees/budgets.json (alias, courbes, budgets, W), sans identifiant de compte.

Usage (le lundi, après scores_longs.py) :
    python budgets.py <slug1> <slug2> ...      (ou variable SORARE_SLUGS)
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from datetime import datetime, timezone

import numpy as np

import modele
import planificateur

RACINE = os.path.dirname(os.path.abspath(__file__))
CHEMIN = os.path.join(RACINE, "donnees", "budgets.json")
VARIANTES = 3
LARGEUR = 2


def courbes_compte(cartes, joueurs, matchs, lu_le, residus, absence_par_jour, cibles) -> dict:
    """{"k-T": {"p", "d_ok", "d_ko", "n"}} pour les paliers 1 à 6 et T = 1 à 8 (4 vies neuves, rien en jeu)."""
    sim, cache = planificateur.Simulation(residus), {}
    V = np.zeros((2, 6, 5))
    sortie = {}
    for k in range(1, 7):
        for T in range(1, planificateur.BUDGET_MAX + 1):
            pl = planificateur.planifier(cartes, joueurs, matchs, lu_le, k, cibles[k], 4, V, [0.0] * 6, residus,
                                         absence_par_jour, critere="chance", variantes=VARIANTES, cache=cache,
                                         sim=sim, largeur=LARGEUR, horizon=T)
            if len(pl["soirs"]) < T:
                break
            p, d_ok, d_ko = planificateur.issue(pl["_plan"], sim, cibles[k])
            sortie["%d-%d" % (k, T)] = {"p": round(p, 4), "d_ok": round(d_ok, 3), "d_ko": d_ko, "n": len(pl["equipes"])}
    return sortie


def resoudre(courbes: dict, r, N: int, politique: list[int] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Programmation dynamique sur les soirs restants : W (6, N+1) et budget choisi (6, N+1)."""
    W = np.zeros((6, N + 1))
    choix = np.zeros((6, N + 1), int)
    for n in range(1, N + 1):
        for k in range(6):
            suivant = k + 1 if k < 5 else 0
            meilleur, t_best = None, 0
            for T in range(1, planificateur.BUDGET_MAX + 1):
                if politique is not None and T != politique[k]:
                    continue
                c = courbes.get("%d-%d" % (k + 1, T))
                if not c or c["n"] == 0:
                    continue
                v = c["p"] * (r[k] + planificateur.valeur_suite(W, suivant, n - max(1.0, c["d_ok"]))) \
                    + (1 - c["p"]) * planificateur.valeur_suite(W, 0, n - max(1.0, c["d_ko"]))
                if meilleur is None or v > meilleur:
                    meilleur, t_best = v, T
            W[k][n] = meilleur if meilleur is not None else W[k][n - 1]
            choix[k][n] = t_best
    return W, choix


# Pack or (50 gemmes) : nombre moyen de cartes par niveau (cahier des charges, relevé du 10 novembre 2026).
# Les niveaux sous 4 étoiles ne changent presque rien aux paliers 4 à 6 : comptés nuls.
PACK_OR = {5.0: 0.23, 4.5: 0.14, 4.0: 0.83}
PACK_PRIX_GEMMES = 50
PACK_PALIERS = (4, 5, 6)          # paliers refaits avec la carte en plus
PACK_SOIRS = (4, 6, 8)        # budgets des paliers 4 à 6 : 6 à 8 soirs ; 2 soirs inutile
PACK_RECHERCHE = (2, 1)           # variantes, largeur : recherche légère, la même pour la galerie avec et sans la carte


def _courbes_hautes(cartes, joueurs, matchs, lu_le, residus, absence, cibles) -> dict:
    sim, cache = planificateur.Simulation(residus), {}
    V = np.zeros((2, 6, 5))
    sortie = {}
    for k in PACK_PALIERS:
        for T in PACK_SOIRS:
            pl = planificateur.planifier(cartes, joueurs, matchs, lu_le, k, cibles[k], 4, V, [0.0] * 6, residus, absence,
                                         critere="chance", variantes=PACK_RECHERCHE[0], cache=cache, sim=sim,
                                         largeur=PACK_RECHERCHE[1], horizon=T)
            if len(pl["soirs"]) < T:
                break
            p, d_ok, d_ko = planificateur.issue(pl["_plan"], sim, cibles[k])
            sortie["%d-%d" % (k, T)] = {"p": p, "d_ok": d_ok, "d_ko": d_ko, "n": len(pl["equipes"])}
    return sortie


def valeur_pack_or(c_complet, cartes, joueurs, candidats, matchs, lu_le, residus, absence, cibles, r, N, palier) -> dict:
    """Gain espéré d'un pack or pour ce compte, depuis son palier actuel, et détail par joueur.

    Courbes des paliers 1 à 3 : celles du compte ; paliers 4 à 6 : recherche légère, avec et sans la carte.
    Une carte d'un joueur déjà possédé compte zéro (petite sous-estimation).
    """
    def W_de(hautes):
        c = {k: v for k, v in c_complet.items() if int(k.split("-")[0]) not in PACK_PALIERS}
        c.update(hautes)
        return resoudre(c, r, N)[0]
    base = W_de(_courbes_hautes(cartes, joueurs, matchs, lu_le, residus, absence, cibles))
    possedes = {x["joueur"] for x in cartes}
    par_joueur = {}
    for slug, j in candidats.items():
        if slug in possedes:
            continue
        avec = cartes + [{"joueur": slug, "edition": "pack", "bonus": 1.0}]
        W = W_de(_courbes_hautes(avec, {**joueurs, slug: j}, matchs, lu_le, residus, absence, cibles))
        par_joueur[slug] = {"nom": j["nom"], "etoiles": j["etoiles"],
                            "gain": round(float(planificateur.valeur_suite(W, palier - 1, N) - planificateur.valeur_suite(base, palier - 1, N)), 3)}
    gain = 0.0
    for etoiles, nombre in PACK_OR.items():
        # tirage uniforme parmi les joueurs du niveau (déjà possédés compris, qui valent zéro)
        niveau = [s for s, j in candidats.items() if j["etoiles"] == etoiles]
        if niveau:
            gain += nombre * sum(par_joueur.get(s, {}).get("gain", 0.0) for s in niveau) / len(niveau)
    return {"gain": round(gain, 3), "joueurs": par_joueur}


def _compte(args):
    reglages, alias, cartes, joueurs, matchs, lu_le, residus, absence, cibles, r, N, candidats, palier, valeur_gemme = args
    modele.poser_reglages(reglages)
    debut = time.time()
    c = courbes_compte(cartes, joueurs, matchs, lu_le, residus, absence, cibles)
    W, choix = resoudre(c, r, N)
    pack = valeur_pack_or(c, cartes, joueurs, candidats, matchs, lu_le, residus, absence, cibles, r, N, palier)
    pack["prix"] = round(PACK_PRIX_GEMMES * valeur_gemme, 3)
    pack["conseil"] = pack["gain"] > pack["prix"] + 0.5      # au moins 0,50 € de mieux que garder les gemmes
    # passages espérés des paliers 5 et 6 avec ces budgets (depuis le palier 1)
    politique = [int(choix[k][N]) or 1 for k in range(6)]
    passages = {}
    for p in (5, 6):
        rr = [0.0] * 6
        rr[p - 1] = 1.0
        Wp, _ = resoudre(c, rr, N, politique)
        passages[str(p)] = round(float(Wp[0][N]), 3)
    return alias, {"courbes": c, "budgets": {str(k + 1): int(choix[k][N]) for k in range(6)},
                   "W": [[round(float(x), 4) for x in ligne] for ligne in W], "N": N,
                   "gain_palier1": round(float(W[0][N]), 3), "passages": passages, "pack_or": pack, "palier": palier,
                   "duree_s": round(time.time() - debut)}


def charger(chemin: str = CHEMIN) -> dict:
    if not os.path.exists(chemin):
        return {}
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def W_du_compte(b: dict, alias: str) -> np.ndarray | None:
    c = (b.get("comptes") or {}).get(alias)
    return np.asarray(c["W"], dtype=float) if c else None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    import avance
    import calibrage
    import faisabilite
    import historique
    import journal
    import passage
    import scores_longs
    import strategie
    from faisabilite import CIBLES, Client, iso, lire_etat, lire_galerie, lire_joueurs, lire_matchs

    slugs = sys.argv[1:] or [s.strip() for s in os.environ.get("SORARE_SLUGS", "").split(",") if s.strip()]
    if not slugs:
        print("Identifiants manquants : arguments ou variable SORARE_SLUGS.", file=sys.stderr)
        return 2
    cfg = passage.lire_config()
    faisabilite.HORIZON_JOURS = int(cfg["horizon_jours"])
    alias = list(cfg["comptes"]) + ["Compte %d" % (i + 1) for i in range(len(cfg["comptes"]), len(slugs))]
    c = Client()
    maintenant = datetime.now(timezone.utc)
    lu_le = iso(maintenant)
    h = historique.charger()
    longs = scores_longs.charger()
    scores_longs.appliquer(longs, h)
    calibrage.regler(journal.lire(), h)
    residus = modele.banque_residus(h["lignes"], h["scores15"])
    absence, _ = historique.risque_absence(h, cfg["absence_par_jour"])
    matchs = lire_matchs(c, passage.debut_du_soir(maintenant))
    jours = [j["date"] for j in c.appel(passage.Q_JOURS)["cardSet"]["currentSet"]["gameDays"]]
    N = sum(1 for j in jours if j >= modele.soir_de(lu_le))
    modele.EQUIPES_PAR_SOIR = modele.equipes_par_soir(h["lignes"], matchs)
    avance.appliquer(avance.mesure(avance.charger()))
    r = [float(x) for x in strategie.recompenses(cfg["valeur_gemme"], cfg["valeur_essence"])]
    from lineups import palier_en_cours
    with open(os.path.join(RACINE, "donnees", "joueurs_set.json"), encoding="utf-8") as f:
        du_set = json.load(f)
    hauts = sorted(s for s, j in du_set.items() if (j.get("etoiles") or 0) >= 4.0)
    candidats = lire_joueurs(c, hauts)
    scores_longs.appliquer(longs, joueurs=candidats)
    taches = []
    for rang, slug in enumerate(slugs):
        etat = lire_etat(c, slug)
        palier = (palier_en_cours(etat["compte"]["setBoard"]["steps"]) or (1, 4))[0]
        cartes = lire_galerie(c, slug, etat["set"]["slug"])
        joueurs = lire_joueurs(c, sorted({x["joueur"] for x in cartes}))
        scores_longs.appliquer(longs, joueurs=joueurs)
        cartes = [{"joueur": x["joueur"], "edition": x["edition"], "bonus": x["bonus"]} for x in cartes]
        taches.append((modele.reglages(), alias[rang], cartes, joueurs, matchs, lu_le, residus, absence, CIBLES, r, N,
                       candidats, palier, float(cfg["valeur_gemme"])))
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(max_workers=len(taches)) as ex:
        comptes = dict(ex.map(_compte, taches))
    for a, v in comptes.items():
        print("%s : budgets %s, gain espéré depuis le palier 1 : %.2f €, passages espérés P5 %.2f / P6 %.3f (%d s)" % (
            a, v["budgets"], v["gain_palier1"], v["passages"]["5"], v["passages"]["6"], v["duree_s"]))
        meilleurs = sorted(v["pack_or"]["joueurs"].values(), key=lambda x: -x["gain"])[:5]
        print("   pack or : %+.2f € espérés pour %.2f € de gemmes -> %s ; meilleurs : %s" % (
            v["pack_or"]["gain"], v["pack_or"]["prix"], "acheter" if v["pack_or"]["conseil"] else "garder les gemmes",
            ", ".join("%s %+.2f" % (x["nom"], x["gain"]) for x in meilleurs)))
    os.makedirs(os.path.dirname(CHEMIN), exist_ok=True)
    with open(CHEMIN, "w", encoding="utf-8") as f:
        json.dump({"calcule_le": lu_le, "soirs_restants": N, "comptes": comptes}, f, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
