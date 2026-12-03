"""Un passage complet : relevé des matchs joués, lecture des comptes, calcul, journal, sortie pour la page.

Usage :
    SORARE_SLUGS="identifiant1,identifiant2,identifiant3" python passage.py
    python passage.py identifiant1 identifiant2

Les comptes portent les alias de config.yaml, dans l'ordre des identifiants.
Les identifiants ne sont écrits dans aucun fichier.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import yaml

import avance
import budgets
import veille
import calibrage
import conditionnels
import controles
import conseil
import engages
import equipes
import faisabilite
import fiche
import historique
import journal
import modele
import planificateur
import scores_longs
import strategie
from faisabilite import CIBLES, Client, iso, lire_etat, lire_galerie, lire_joueurs, lire_matchs
from lineups import engagees, palier_en_cours

RACINE = os.path.dirname(os.path.abspath(__file__))
SORTIE = os.path.join(RACINE, "site", "donnees.json")
EDITIONS_PAR_ETAT = 3000

Q_JOURS = '{ cardSet { currentSet(sport: NBA) { gameDays(timeZone: "America/New_York") { date } } } }'


def lire_config() -> dict:
    with open(os.path.join(RACINE, "config.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def debut_du_soir(maintenant: datetime) -> datetime:
    """Dernier 11:00 UTC passé : début du soir NBA en cours."""
    borne = maintenant.replace(hour=11, minute=0, second=0, microsecond=0)
    return borne if borne <= maintenant else borne - timedelta(days=1)


def nom_equipe(slug: str | None) -> str:
    return " ".join("LA" if m == "la" else m.capitalize() for m in (slug or "").split("-"))


def carte_pour_la_page(c: dict, joueurs: dict, matchs_par_id: dict) -> dict:
    m = matchs_par_id[c["match"]]
    a_domicile = joueurs[c["joueur"]].get("equipe") == m["domicile"]
    return {
        "nom": c["nom"], "etoiles": c["etoiles"], "points": round(c["mu"], 1),
        "edition": c["edition"].replace("_base", "").replace("_", " "),
        "bonus": round(100 * (c["bonus"] - 1)), "date": c["date"],
        "adversaire": ("vs " if a_domicile else "@ ") + nom_equipe(m["exterieur"] if a_domicile else m["domicile"]),
        "statut": c["statut"], "photo": c.get("photo"),
        # projection gonflée par l'absence possible d'un titulaire incertain : qui, et si elle a été décotée
        "depend_de": {"nom": c["depend_de"]["nom"], "statut": c["depend_de"]["statut"],
                      "projection_pleine": round(c["depend_de"]["projection_pleine"] * c["bonus"], 1),
                      "decote": c["depend_de"]["decote"]} if c.get("depend_de") else None,
        "joueur": c["joueur"], "edition_brute": c["edition"], "bonus_brut": c["bonus"],
    }


def lineup_pour_la_page(l: dict, joueurs: dict, matchs_par_id: dict) -> dict:
    soirs = [modele.soir_de(c["date"]) for c in l["cartes"] if c.get("date")]
    return {"q": l["q"], "total": round(l["total"], 1), "etoiles": l["etoiles"],
            "etoiles_max": modele.etoiles_max(min(soirs) if soirs else None),
            "cartes": [carte_pour_la_page(c, joueurs, matchs_par_id) for c in l["cartes"]]}


def plan_impose(alias, lu, lu_le, cartes, joueurs, matchs, residus, suivies, matchs_par_id):
    """Plan choisi par le joueur pour un soir (donnees/plan_impose.json) : ses équipes à la place du plan calculé.

    Valable seulement le soir et au palier indiqués. Les équipes en attente enregistrées sont à refaire (sans coût).
    Si un joueur imposé n'est plus jouable (forfait, pas de match), le plan calculé reprend la main.
    """
    chemin = os.path.join(RACINE, "donnees", "plan_impose.json")
    if not lu or not os.path.exists(chemin):
        return None
    with open(chemin, encoding="utf-8") as f:
        p = json.load(f).get(alias)
    if not p or p.get("soir") != modele.soir_de(lu_le) or int(p.get("palier", 0)) != lu[0]:
        return None
    soir, cible = p["soir"], CIBLES[lu[0]]
    photos = {(c["joueur"], c["edition"]): c.get("photo") for c in cartes}
    equipes = []
    for eq in p["equipes"]:
        avec_photo = [{**c, "photo": photos.get((c["joueur"], c["edition"]))} for c in eq]
        cands, _ = modele.candidats_du_soir(avec_photo, joueurs, matchs, soir, apres=lu_le)
        if len(cands) != len(eq):
            return None
        mus = [c["mu"] for c in cands]
        q = modele.proba_avec_absences(mus, [c["sigma"] for c in cands], [c.get("absence", 0.0) for c in cands], cible, residus)
        l = {"q": q, "total": sum(mus), "etoiles": sum(c["etoiles"] for c in cands), "cartes": cands}
        equipes.append({**lineup_pour_la_page(l, joueurs, matchs_par_id), "q": q, "debut": soir, "fin": soir, "ce_soir": True})
    rate = 1.0
    for e in equipes:
        rate *= 1 - e["q"]
    refaire = [e["id"] for e in suivies if e["etat"] == "en_attente"]
    return {"equipes": equipes, "chance": 1 - rate, "refaire": refaire, "annuler": [], "change": bool(refaire),
            "vies_gardees": 0, "nb_en_jeu": 0, "impose": p.get("note", "Plan choisi par toi."), "budget": None, "courbe": None,
            "rapide": None}


def sortie_compte(alias: str, tableau: list[dict], cartes: list[dict], joueurs: dict, matchs: list[dict],
                  jours_de_match: list[str], lu_le: str, h: dict, cfg: dict, entrees_engages: dict | None = None,
                  equipes_saisies: list[dict] | None = None) -> dict:
    """Tout ce que la page affiche pour un compte, pour les 24 états. Ni identifiant de compte, ni identifiant de carte.

    `entrees_engages` : joueurs signalés dans engages.yaml, écartés du Hot Streak seulement.
    """
    exclus, engages_reconnus, engages_inconnus = engages.exclus(entrees_engages, joueurs, modele.soir_de(lu_le))
    toutes_cartes = cartes
    # Équipes saisies dans la page : où elles en sont, et leurs cartes retirées du Hot Streak
    residus = modele.banque_residus(h["lignes"], h["scores15"])
    photos = {(c["joueur"], c["edition"]): c.get("photo") for c in toutes_cartes}
    saisies = [{**e, "cartes": [{**c, "photo": photos.get((c["joueur"], c["edition"]))} for c in e["cartes"]]}
               for e in (equipes_saisies or [])]
    lu = palier_en_cours(tableau)
    saisies = equipes.du_palier_en_cours(saisies, lu[0] if lu else None)
    suivies = equipes.suivre(saisies, h["lignes"], matchs, joueurs, lu_le, residus, cfg["absence_par_jour"])
    cartes_libres = [c for c in cartes if c["joueur"] not in exclus]
    cartes = equipes.retirer(cartes, equipes.cartes_engagees(suivies))
    cartes = [c for c in cartes if c["joueur"] not in exclus]          # Hot Streak : sans les joueurs engagés
    d = {"cartes": cartes, "joueurs": joueurs, "matchs": matchs, "lu_le": lu_le, "jours_de_match": jours_de_match}
    p = conseil.preparer(d, h, cfg["absence_par_jour"])
    r = strategie.recompenses(cfg["valeur_gemme"], cfg["valeur_essence"])
    v = strategie.calculer(p["connues"], p["tirage"], p["nb_soirs"], r)
    matchs_par_id = {m["id"]: m for m in matchs}
    ce_soir = p["soirs"][0]

    # Ce que chaque état (palier, vies) peut espérer d'ici la fin du set : valeur V et simulation de la stratégie.
    # Les décisions, elles, viennent toutes du planificateur (plus bas).
    etats = {}
    for palier in CIBLES:
        for vies in range(1, 5):
            sim = strategie.simuler(p["connues"], p["tirage"], p["nb_soirs"], r, v, palier, vies,
                                    EDITIONS_PAR_ETAT, graine=palier * 10 + vies)
            etats["%d-%d" % (palier, vies)] = {
                "gain": float(v[0, palier - 1, vies]),
                "euros": sim["euros"], "gemmes": sim["gemmes"], "essences": sim["essences"],
                "tours": sim["tours"], "palier5": sim["palier5"], "palier6": sim["palier6"],
            }

    cands, _ = modele.candidats_du_soir(cartes, joueurs, matchs, ce_soir, apres=lu_le)

    # Un seul moteur de décision : le plan des vies sur les prochains soirs (planificateur.py).
    # - pour l'état lu dans Sorare : avec les équipes en jeu (garder, annuler, refaire) et le plafond de chance ;
    # - pour chacun des 24 états (palier, vies) : le plan sans équipe en jeu, pour un état choisi à la main.
    sim_plan, cache_plan = planificateur.Simulation(residus), {}
    soirs_plan = planificateur._soirs(matchs, lu_le)

    def equipes_page(liste):
        return [{**lineup_pour_la_page(e.lineup, joueurs, matchs_par_id), "q": e.q,
                 "debut": soirs_plan[e.debut], "fin": soirs_plan[e.fin], "ce_soir": e.debut == 0} for e in liste]

    plans = {}
    # États réglables à la main : seulement les vies du palier lu dans Sorare (les autres paliers ne se corrigent pas
    # à la main en pratique ; ~1 min par passage économisée, audit du 13/11/2026)
    for palier in ([lu[0]] if lu else list(CIBLES)):
        for vies in range(4, 0, -1):
            pl = planificateur.planifier(cartes, joueurs, matchs, lu_le, palier, CIBLES[palier], vies, v, r, residus,
                                         cfg["absence_par_jour"], variantes=1, cache=cache_plan, sim=sim_plan, largeur=1)
            plans["%d-%d" % (palier, vies)] = {"chance": pl["chance"], "vies_gardees": vies - len(pl["equipes"]),
                                               "equipes": equipes_page(pl["equipes"])}

    plan = None
    en_jeu = [e for e in suivies if e["etat"] != "terminee"]
    if lu and (lu[1] >= 1 or en_jeu):
        cible = CIBLES[lu[0]]
        # Budget de soirs du palier (budgets.py, calcul du lundi) : courbe du palier en cours et budget le plus rentable.
        # Sans ce calcul (première semaine, fichier absent) : ancienne notation par la valeur du jeu V.
        W = budgets.W_du_compte(budgets.charger(), alias)
        soirs_restants = sum(1 for j in jours_de_match if j >= modele.soir_de(lu_le))
        meilleur = planificateur.planifier_avec_options(cartes_libres, joueurs, matchs, lu_le, lu[0], cible, lu[1], suivies,
                                                        v, r, residus, cfg["absence_par_jour"], cache=cache_plan, sim=sim_plan,
                                                        W=W, soirs_restants=soirs_restants)
        gardees = [e for e in en_jeu if e["id"] not in meilleur["annuler"] + meilleur["refaire"]]
        vies_plan = min(4, lu[1] + len(meilleur["refaire"]))
        plafond = planificateur.planifier(cartes_libres, joueurs, matchs, lu_le, lu[0], cible, vies_plan, v, r, residus,
                                          cfg["absence_par_jour"], critere="chance", en_jeu=gardees, variantes=1,
                                          cache=cache_plan, sim=sim_plan, largeur=1)
        plan = {
            "palier": lu[0], "vies": vies_plan, "soirs": soirs_plan,
            "chance": meilleur["chance"], "valeur": meilleur["valeur"], "attendre": meilleur["attendre"],
            "chance_en_jeu": meilleur["chance_en_jeu"], "nb_en_jeu": len(gardees),
            "plafond": plafond["chance"], "plafond_equipes": len(plafond["equipes"]) + len(gardees),
            "budget": meilleur.get("budget"), "courbe": meilleur.get("courbe"),
            "vies_gardees": vies_plan - len(meilleur["equipes"]),
            "equipes": equipes_page(meilleur["equipes"]),
            # équipes en jeu : ce qu'il faut en faire
            "annuler": meilleur["annuler"], "refaire": meilleur["refaire"], "change": meilleur["change"],
            "garder_tel_quel": meilleur["garder_tel_quel"],
            "en_jeu": [e["id"] for e in en_jeu],
            "noms": {e["id"]: ", ".join(c["nom"].split(" ")[-1] for c in e["cartes"]) for e in en_jeu},
            "rapide": {"chance": meilleur["rapide"]["chance"], "equipes": equipes_page(meilleur["rapide"]["equipes"]),
                       "vies_gardees": vies_plan - len(meilleur["rapide"]["equipes"])} if meilleur.get("rapide") else None,
        }


    # Plan imposé par le joueur pour un soir précis (donnees/plan_impose.json), à la place du plan calculé
    impose = plan_impose(alias, lu, lu_le, cartes_libres, joueurs, matchs, residus, suivies, matchs_par_id)
    if impose is not None:
        plan = {**(plan or {"palier": lu[0], "vies": lu[1], "soirs": soirs_plan, "rapide": None, "plafond": None,
                            "plafond_equipes": 0, "chance_en_jeu": 0.0, "en_jeu": [], "noms": {}, "garder_tel_quel": {"chance": 0.0}}),
                **impose}

    # Mode Squad : indépendant du Hot Streak, mêmes cartes possibles, meilleur total attendu de la journée
    squad = None
    jour = modele.journee_squad(matchs, lu_le)
    if jour:
        cands_squad, _ = modele.candidats_du_soir(toutes_cartes, joueurs, matchs, jour, apres=lu_le)
        # budget de la journée (17 étoiles la semaine de Thanksgiving 2026, Squad comprise : vérifié le 27/11)
        etoiles_squad = modele.etoiles_max(jour)
        l = modele.meilleure_moyenne(cands_squad, residus, budget=int(round(2 * etoiles_squad)))
        if l:
            squad = {"journee": jour, "total": l["total"], "ecart_type": l["ecart_type"], "etoiles": l["etoiles"],
                     "etoiles_max": etoiles_squad,
                     "cartes": [carte_pour_la_page(c, joueurs, matchs_par_id) for c in l["cartes"]]}

    # Défi « +7 » de la journée : le joueur le plus susceptible de faire L10 + 7 et au moins 20 points
    defi = []
    if jour:
        for x in modele.candidats_defi(cands_squad, joueurs, residus)[:4]:
            m = matchs_par_id[x["match"]]
            defi.append({"nom": x["nom"], "l10": x["l10"], "seuil": x["seuil"], "projection": round(x["projection"], 1),
                         "proba": x["proba"], "date": x["date"],
                         "adversaire": carte_pour_la_page(x, joueurs, matchs_par_id)["adversaire"], "photo": x.get("photo")})

    galerie = {}
    for c in toutes_cartes:
        cle = (c["joueur"], c["edition"])
        if cle not in galerie and joueurs.get(c["joueur"], {}).get("etoiles"):
            j = joueurs[c["joueur"]]
            galerie[cle] = {"joueur": c["joueur"], "nom": j["nom"], "edition": c["edition"], "bonus": c["bonus"],
                            "etoiles": j["etoiles"], "photo": c.get("photo"), "l10": j.get("l10"), "nombre": 0}
        if cle in galerie:
            galerie[cle]["nombre"] += 1
    sortie = {
        "plan": plan,
        "plans": plans,
        "galerie": sorted(galerie.values(), key=lambda g: (-g["etoiles"], g["nom"], -g["bonus"])),
        "equipes": suivies,
        "tableau": [{"palier": s["level"] + 1, "cible": s["target"], "etat": s["state"],
                     "restantes": s.get("remainingLineupsCount", 0), "en_jeu": s.get("pendingLineupsCount", 0),
                     "max": s.get("maxLineupsCount", 4)} for s in tableau],
        "engages": {"reconnus": engages_reconnus, "inconnus": engages_inconnus},
        "defi": defi,
        "squad": squad,
        "alias": alias,
        "etat_lu": {"palier": lu[0], "vies": lu[1], "engagees": engagees(tableau)} if lu else None,
        # Conseil d'achat d'un pack or (budgets.py, calcul du lundi) : seulement le oui / non
        "pack_or": {"conseil": bool(((budgets.charger().get("comptes") or {}).get(alias) or {}).get("pack_or", {}).get("conseil"))},
        "nb_cartes": len(cartes),
        "ce_soir": ce_soir,
        "etoiles_max": modele.etoiles_max(ce_soir),          # budget d'une équipe engagée ce soir (composition à la main)
        "nb_matchs": len({c["match"] for c in cands}), "nb_jouables": len(cands),
        "etats": etats,
        "soirs": [{"soir": s, "nb_matchs": len({m["id"] for m in matchs if modele.soir_de(m["date"]) == s and m["date"] > lu_le}),
                   "q": [float(x) for x in p["connues"].nuit[i, :, 0]]} for i, s in enumerate(p["soirs"])],
        "nb_soirs_observes": p["nb_soirs_observes"],
        "absence_par_jour": cfg["absence_par_jour"],
    }
    # Opportunités du soir : cartes à 1 ou 1,5 étoile gonflées par l'absence d'un titulaire (forfait ou incertain)
    dans_le_plan = {x["joueur"] for e in ((plan or {}).get("equipes") or []) if e.get("ce_soir") for x in e["cartes"]}
    sortie["opportunites"] = conditionnels.opportunites(cartes, joueurs, matchs, ce_soir, lu_le, dans_le_plan)
    # Garde-fous : le plan est vérifié avant publication ; une anomalie s'affiche « Plan à vérifier » sur la page
    sortie["controles"] = controles.verifier(sortie)
    return sortie, p


def _calculer_compte(args: tuple) -> tuple[dict, dict]:
    """Un compte, dans son propre processus : réglages du modèle recopiés, puis sortie_compte.

    Ne renvoie de `p` que ce qu'écrit le journal (soirs, lineups, mixtes)."""
    reglages, *reste = args
    modele.poser_reglages(reglages)
    sortie, p = sortie_compte(*reste)
    return sortie, {"soirs": p["soirs"], "lineups": p["lineups"], "mixtes": p["mixtes"]}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    slugs = sys.argv[1:] or [s.strip() for s in os.environ.get("SORARE_SLUGS", "").split(",") if s.strip()]
    if not slugs:
        print("Identifiants manquants : arguments ou variable SORARE_SLUGS.", file=sys.stderr)
        return 2
    cfg = lire_config()
    faisabilite.HORIZON_JOURS = int(cfg["horizon_jours"])      # l'horizon du fichier de configuration fait foi
    # Budgets d'étoiles exceptionnels (semaine de Thanksgiving 2026 : 17 étoiles)
    modele.ETOILES_SPECIALES = [(str(x["du"]), str(x["au"]), float(x["etoiles"])) for x in cfg.get("etoiles_speciales") or []]
    alias = list(cfg["comptes"]) + ["Compte %d" % (i + 1) for i in range(len(cfg["comptes"]), len(slugs))]

    debut = time.time()
    c = Client()
    maintenant = datetime.now(timezone.utc)
    lu_le = iso(maintenant)

    h = historique.mettre_a_jour(c, maintenant=maintenant)
    # Écart-type des joueurs : 15 derniers scores (sans présaison) mélangés aux 82 derniers matchs officiels
    longs = scores_longs.charger()
    scores_longs.appliquer(longs, h)
    print("Scores longs : %d joueurs (relevé hebdomadaire)." % len(modele.SCORES_LONGS))
    lignes = journal.lire()
    # Calibrage : passages annoncés contre passages réels du journal ; correction de la banque à partir de 10 soirs
    cal = calibrage.regler(lignes, h)
    print("Calibrage : %d soirs résolus, %.1f passages annoncés pour %d réels, décalage %s%s." % (
        cal["soirs"], cal["annonce"], cal["reel"], "—" if cal["decalage"] is None else "%+.3f" % cal["decalage"],
        " appliqué" if cal["applique"] else " (affiché seulement, %d soirs requis)" % cal["soirs_pour_corriger"]))
    residus = modele.banque_residus(h["lignes"], h["scores15"])
    print("Relevé historique : %d nouveaux matchs, %d écarts réels en banque." % (h["nouveaux_matchs"], len(residus)))
    cfg["absence_par_jour"], origine = historique.risque_absence(h, cfg["absence_par_jour"])
    print("Risque d'absence : %.1f %% par jour, %s." % (100 * cfg["absence_par_jour"], origine))

    # Communs à tous les comptes : matchs depuis le début du soir en cours, et calendrier du set
    matchs = lire_matchs(c, debut_du_soir(maintenant))
    jours_de_match = [j["date"] for j in c.appel(Q_JOURS)["cardSet"]["currentSet"]["gameDays"]]
    # Statut de tous les joueurs des matchs (titulaires compris) : remplaçants à projection conditionnelle,
    # opportunités du soir, et journal des titulaires incertains pour recaler leur chance d'absence
    modele.STATUTS = conditionnels.lire_statuts(c, matchs, lire_joueurs)
    cas = conditionnels.charger()
    notes_cas = conditionnels.noter(cas, matchs, lu_le)
    resolus_cas = conditionnels.resoudre(cas, h["lignes"])
    conditionnels.ecrire(cas)
    mes = conditionnels.mesure(cas)
    modele.ABSENCE_TITULAIRE_INCERTAIN = mes["retenue"]
    print("Titulaires incertains : %d remplaçants gonflés notés, %d cas résolus ; %d titulaires suivis, %d absents ; "
          "chance d'absence retenue %.0f %%%s." % (notes_cas, resolus_cas, mes["cas"], mes["absents"], 100 * mes["retenue"],
                                                   "" if mes["applique"] else " (hypothèse, %d cas requis)" % conditionnels.RECALAGE_MINIMUM))
    # Deuxième soir d'un back-to-back : absences surprises en plus
    modele.EQUIPES_PAR_SOIR = modele.equipes_par_soir(h["lignes"], matchs)
    # Projections lues à l'avance : relevé, résolution, et correction des équipes sur plusieurs soirs une fois mesurée
    av = avance.charger()
    resolues_av = avance.resoudre(av, h["lignes"], lu_le)
    notees_av = avance.noter(av, matchs, lu_le)
    avance.ecrire(av)
    derive = avance.mesure(av)
    avance.appliquer(derive)
    print("Projections à l'avance : %d lectures notées, %d paires résolues ; %s." % (notees_av, resolues_av, ", ".join(
        "%d j : %d paires, biais %+.1f, écart %.1f%s" % (j, v["paires"], v["biais"], v["ecart"], " (appliqué)" if v["applique"] else "")
        for j, v in derive.items()) or "rien de mesuré encore"))

    tous_engages = engages.lire()
    toutes_saisies = equipes.charger()
    comptes, fin_edition = [], None
    # Recalcul d'un seul compte (déclenché par la page après un enregistrement) : les autres sont repris tels quels
    seul = os.environ.get("COMPTE_SEUL", "").strip()
    precedent = {}
    if seul and seul in alias[:len(slugs)] and os.path.exists(SORTIE):
        with open(SORTIE, encoding="utf-8") as f:
            precedent = {x["alias"]: x for x in json.load(f).get("comptes", [])}
        print("Recalcul du seul compte %s ; les autres sont repris du dernier passage." % seul)
    else:
        seul = ""
    # 1. Lecture des comptes (réseau, l'un après l'autre) ; 2. calcul en parallèle, un processus par compte
    # (la machine des passages a plusieurs cœurs) ; 3. journal, dans l'ordre des comptes.
    a_calculer, infos = [], {}
    for rang, slug in enumerate(slugs):
        if seul and alias[rang] != seul and alias[rang] in precedent:
            continue
        etat = lire_etat(c, slug)
        fin_edition = etat["set"]["endDate"]
        cartes = lire_galerie(c, slug, etat["set"]["slug"])
        joueurs = lire_joueurs(c, sorted({x["joueur"] for x in cartes}))
        scores_longs.appliquer(longs, joueurs=joueurs)
        infos[rang] = (len(cartes), journal.noter_etoiles(joueurs, lu_le))
        a_calculer.append((rang, (modele.reglages(), alias[rang], etat["compte"]["setBoard"]["steps"],
                                  [{"joueur": x["joueur"], "edition": x["edition"], "bonus": x["bonus"], "photo": x.get("photo")} for x in cartes],
                                  joueurs, matchs, jours_de_match, lu_le, h, cfg, tous_engages.get(alias[rang]),
                                  toutes_saisies.get(alias[rang]))))
    if len(a_calculer) > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=len(a_calculer)) as ex:
            resultats = dict(zip([r for r, _ in a_calculer], ex.map(_calculer_compte, [a for _, a in a_calculer])))
    else:
        resultats = {r: _calculer_compte(a) for r, a in a_calculer}
    for rang, slug in enumerate(slugs):
        if rang not in resultats:
            comptes.append(precedent[alias[rang]])
            continue
        sortie, p = resultats[rang]
        nb_cartes, changements = infos[rang]
        comptes.append(sortie)
        for a in sortie.get("controles") or []:
            print("::warning::%s : plan à vérifier : %s" % (alias[rang], a))
        ecrites = 0
        for i, soir in enumerate(p["soirs"]):
            du_soir = [m for m in matchs if modele.soir_de(m["date"]) == soir]
            par_palier = {pal: (cible, p["lineups"][soir][pal]) for pal, cible in CIBLES.items()}
            mixtes = {f: {pal: (CIBLES[pal], l) for pal, l in mp.items()} for f, mp in p["mixtes"][soir].items()} if i == 0 else {}
            ecrites += journal.inscrire_soir(lignes, alias[rang], soir, lu_le, min(m["date"] for m in du_soir), par_palier,
                                             len({m["id"] for m in du_soir}), 0, mixtes)
        print("%s : %d cartes, %d lignes de journal écrites, %d changements d'étoiles." % (
            alias[rang], nb_cartes, ecrites, changements))

    resolues = journal.resoudre(lignes, h["lignes"], lu_le)
    journal.ecrire(lignes)
    print("Journal : %d lignes, dont %d résolues à ce passage et %d en attente de résultat." % (
        len(lignes), resolues, sum(1 for l in lignes if l["score_reel"] == "")))

    # Valeur des cartes manquantes et des packs (valeur_cartes.py, une fois par semaine) : jointe telle quelle,
    # sans les joueurs obtenus depuis
    chemin_valeurs = os.path.join(RACINE, "donnees", "valeur_cartes.json")
    if os.path.exists(chemin_valeurs):
        with open(chemin_valeurs, encoding="utf-8") as f:
            valeurs = json.load(f).get("comptes", {})
        for x in comptes:
            val = valeurs.get(x["alias"])
            if val:
                possedes = {g["joueur"] for g in x.get("galerie", [])}
                x["valeur_cartes"] = {**val, "cartes": [k for k in val["cartes"] if k["joueur"] not in possedes]}

    # Veille de dernière minute : 30 min avant le premier match de chaque équipe qui peut encore changer
    for x in comptes:
        x["veilles"] = veille.heures(x, lu_le)
    veille.ecrire(comptes, lu_le)
    print("Veilles : " + "; ".join("%s %s" % (x["alias"], ", ".join(v["a"][11:16] for v in x["veilles"]) or "aucune") for x in comptes) + " (UTC).")

    os.makedirs(os.path.dirname(SORTIE), exist_ok=True)
    with open(SORTIE, "w", encoding="utf-8") as f:
        json.dump({
            "calcule_le": lu_le, "fin_edition": fin_edition,
            "soirs_restants": sum(1 for j in jours_de_match if j >= modele.soir_de(lu_le)),
            "valeur_gemme": cfg["valeur_gemme"], "cibles": CIBLES,
            "absence_par_jour": cfg["absence_par_jour"], "absence_origine": origine,
            "calibrage": cal,
            "etoiles_speciales": [{"du": du, "au": au, "etoiles": n} for du, au, n in modele.ETOILES_SPECIALES],
            "avance": {str(j): v for j, v in derive.items()},
            "recompenses": {str(p): {"euros": e, "gemmes": g, "essences": s} for p, (e, g, s) in strategie.RECOMPENSES.items()},
            "comptes": comptes,
        }, f, ensure_ascii=False)
    print("Page : %s écrit pour %d compte(s)." % (os.path.relpath(SORTIE, RACINE), len(comptes)))
    with open(SORTIE, encoding="utf-8") as f:
        texte = fiche.ecrire(json.load(f))
    with open(os.path.join(RACINE, "CONSEIL.md"), "w", encoding="utf-8") as f:
        f.write(texte)
    print("Fiche : CONSEIL.md écrite.")
    print("Passage : %d requêtes, %.0f s, erreurs 429 : %d." % (c.requetes, time.time() - debut, c.tentatives_429))
    return 0


if __name__ == "__main__":
    sys.exit(main())
