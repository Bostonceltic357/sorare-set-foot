"""Données d'un compte pour l'onglet Foot de l'appli NBA, au même format que l'onglet NBA : la page réutilise ses
écrans (le plan, « À faire maintenant », « Mes équipes », composer une équipe avec ses cartes).

- État du plateau (palier, vies libres, équipes engagées) : lu dans Sorare par l'API publique anonyme (setBoard),
  comme au NBA ; plus rien à saisir à la main.
- Équipes saisies dans la page (« Je l'ai faite », « Ajouter une équipe avec mes cartes ») : suivies (scores joués,
  chance de passer) et leurs cartes retirées des propositions.
- Le plan : décision du moteur (moteur.py) pour le prochain créneau, pour l'état lu et pour chaque état réglable
  à la main (« plans »).

Ni identifiant de compte, ni identifiant de carte dans la sortie. L'outil ne pose aucune équipe (règle 4).
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone

import numpy as np

import assistant_jour as aj
import backtest_set as bt
import compos
import moteur as mo
from faisabilite import saison_de

Q_PLATEAU = """query($slug: String!) { user(slug: $slug) { setBoard(mode: CAREER, sport: FOOTBALL) { steps {
  level target state ... on CareerStep { remainingLineupsCount maxLineupsCount pendingLineupsCount lockedLineupsCount } } } } }"""

EDITION_COURTE = {
    "divination_standard_base": "standard", "divination_shiny_base": "shiny",
    "divination_shiny_variant_1": "shiny V1", "divination_shiny_variant_2": "shiny V2",
    "divination_holo_base": "holo", "divination_holo_variant_1": "holo V1", "divination_holo_variant_2": "holo V2",
    "divination_full_art_base": "full art",
}
POSTE_COURT = {"Goalkeeper": "G", "Defender": "D", "Midfielder": "M", "Forward": "A"}
DENSITE = 3.3                      # créneaux par jour au-delà des jours connus, mesuré sur le backtest


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def jour_paris(date_iso: str) -> str:
    """Jour du match à Paris (UTC+1 : le set se joue en hiver, jusqu'au 07/01/2027)."""
    return (datetime.fromisoformat(date_iso.replace("Z", "+00:00")) + timedelta(hours=1)).strftime("%Y-%m-%d")


# ---------- Plateau lu dans Sorare ----------

def lire_plateau(c, slug: str) -> list[dict]:
    return c.appel(Q_PLATEAU, {"slug": slug})["user"]["setBoard"]["steps"]


def palier_en_cours(tableau: list[dict]) -> tuple[int, int] | None:
    """Palier et vies libres. Un palier « FAILED » (4 échecs) : retour au palier 1 avec 4 vies."""
    if any(s["state"] == "FAILED" for s in tableau):
        return 1, 4
    for s in tableau:
        if s["state"] not in ("CLAIMED", "LOCKED"):
            return s["level"] + 1, s.get("remainingLineupsCount", 0)
    return None


def engagees(tableau: list[dict]) -> int:
    if any(s["state"] == "FAILED" for s in tableau):
        return 0
    for s in tableau:
        if s["state"] not in ("CLAIMED", "LOCKED"):
            return s.get("pendingLineupsCount", 0)
    return 0


def tableau_page(tableau: list[dict]) -> list[dict]:
    return [{"palier": s["level"] + 1, "cible": s["target"], "etat": s["state"],
             "restantes": s.get("remainingLineupsCount", 0), "en_jeu": s.get("pendingLineupsCount", 0),
             "max": s.get("maxLineupsCount", 4)} for s in tableau]


# ---------- Matchs joués (base historique) ----------

class Joues:
    """Matchs joués par l'équipe de chaque joueur depuis `depuis`, avec son score (0 s'il n'a pas joué) et ses
    10 derniers scores. Une carte compte sur le prochain match de son équipe, qu'il joue ou non."""

    def __init__(self, joueurs: set[str], depuis: str):
        db = sqlite3.connect("file:%s?mode=ro" % os.path.join(aj.HISTO, "historique.sqlite").replace("\\", "/"), uri=True)
        self.equipe, self.l10, self.matchs = {}, {}, {}
        derniers: dict[str, list[float]] = {}
        for joueur, equipe, score, minutes in db.execute(
                "SELECT a.joueur, a.equipe, a.score, a.minutes FROM apparitions a JOIN matchs m ON m.id = a.match_id "
                "WHERE m.date > ? ORDER BY m.date DESC", ("%d-07-01" % saison_de(depuis),)):
            if joueur not in joueurs:
                continue
            self.equipe.setdefault(joueur, equipe)
            if minutes and score is not None and len(derniers.setdefault(joueur, [])) < 10:
                derniers[joueur].append(float(score))
        self.l10 = {j: float(np.mean(v)) for j, v in derniers.items() if v}
        equipes = set(self.equipe.values())
        par_equipe: dict[str, list[tuple[str, str]]] = {}
        for mid, date, dom, ext in db.execute("SELECT id, date, dom, ext FROM matchs WHERE date > ? ORDER BY date",
                                              (depuis,)):
            for e in (dom, ext):
                if e in equipes:
                    par_equipe.setdefault(e, []).append((date, mid))
        scores = {}
        ids = sorted({mid for v in par_equipe.values() for _, mid in v})
        for k in range(0, len(ids), 500):
            lot = ids[k:k + 500]
            for mid, joueur, score in db.execute("SELECT match_id, joueur, score FROM apparitions WHERE match_id IN (%s)"
                                                 % ",".join("?" * len(lot)), lot):
                if joueur in joueurs:
                    scores[(mid, joueur)] = float(score or 0.0)
        db.close()
        for j, e in self.equipe.items():
            self.matchs[j] = [(date, scores.get((mid, j), 0.0)) for date, mid in par_equipe.get(e, [])]

    def premier_apres(self, joueur: str, apres: str) -> tuple[str, float] | None:
        return next((x for x in self.matchs.get(joueur, []) if x[0] > apres), None)


# ---------- Équipes saisies dans la page : où elles en sont ----------

def suivre(saisies: list[dict], ctx: dict, joues: Joues, photos: dict, noms: dict) -> list[dict]:
    """Même sortie que equipes.suivre du NBA. Une équipe terminée depuis plus d'un jour n'est plus montrée."""
    proj, calendrier, maintenant = ctx["proj"], ctx["calendrier"], iso(ctx["maintenant"])
    hier = iso(ctx["maintenant"] - timedelta(days=1))
    sortie = []
    for e in saisies:
        cible = float(e.get("cible") or mo.CIBLES.get(e.get("palier") or 1, 0))
        total, tirages, restants, cartes, dernier, commence = 0.0, None, 0, [], "", False
        for c in e["cartes"]:
            mult = float(c.get("bonus") or 1.0) + (mo.CAPITAINE if c.get("capitaine") else 0.0)
            apres = max(e["le"], c.get("apres") or "")
            ligne = {**c, "nom": c.get("nom") or nom_de(c["joueur"], noms), "photo": photos.get((c["joueur"], c["edition"])),
                     "statut": None}
            joue = joues.premier_apres(c["joueur"], apres)
            prevu = next((x for x in calendrier.get(c["joueur"], []) if x[0] > apres), None)
            if joue:
                total += joue[1] * mult
                dernier, commence = max(dernier, joue[0]), True
                ligne.update({"joue": True, "points": round(joue[1] * mult, 1), "date": joue[0]})
            elif prevu:
                date, mid, _ = prevu
                d = proj[mid]["joueurs"][c["joueur"]]
                t = d["tirages"].astype(float) * mult
                tirages = t if tirages is None else tirages + t
                restants += 1
                dernier = max(dernier, date)
                ligne.update({"joue": False, "points": round(float(np.mean(t)), 1), "date": date,
                              "statut": "ZERO" if d["p_tit"] < 0.5 else None})
            else:
                # match commencé, score pas encore relevé : compté sur sa moyenne récente
                m = joues.l10.get(c["joueur"], 0.0) * mult
                total += m
                commence = True
                ligne.update({"joue": False, "en_match": True, "points": round(m, 1), "date": None})
            cartes.append(ligne)
        termine = all(x["joue"] for x in cartes)
        if termine and dernier and dernier < hier:
            continue
        if termine:
            q = 1.0 if total >= cible else 0.0
        elif tirages is None:
            q = 1.0 if total >= cible else 0.0
        else:
            q = float(np.mean(total + tirages >= cible + mo.marge(cible) * restants / 5))
        etat = "terminee" if termine else ("en_cours" if commence or any(
            x.get("date") and x["date"] <= maintenant for x in cartes) else "en_attente")
        sortie.append({"id": e["id"], "le": e["le"], "palier": e.get("palier"), "cible": cible,
                       "total": round(total, 1), "reste": round(max(0.0, cible - total), 1), "q": q, "etat": etat,
                       "reussie": termine and total >= cible, "fin": dernier or None, "cartes": cartes})
    return sortie


def nom_de(joueur: str, noms: dict) -> str:
    return next((n for n in noms.get(joueur, []) if n), joueur.replace("-", " ").title())


# ---------- Propositions ----------

def equipe_page(e: dict, ctx: dict, par_carte: dict, noms: dict) -> dict:
    """Une équipe du moteur au format de la page NBA (cartes avec photo, total, chance, jour du dernier match)."""
    proj = ctx["proj"]
    cartes = []
    for slug, joueur, bonus, mid, date, _ in e["cartes"]:
        m, d = proj[mid], proj[mid]["joueurs"][joueur]
        g = par_carte.get(slug, {})
        cap = joueur == e["capitaine"]
        adverse = m["ext"] if d["cote"] == "dom" else m["dom"]
        cartes.append({"joueur": joueur, "nom": nom_de(joueur, noms), "photo": g.get("photo"),
                       "edition": EDITION_COURTE.get(g.get("edition"), ""), "edition_brute": g.get("edition"),
                       "bonus": round(100 * bonus), "bonus_brut": round(1 + bonus, 2), "capitaine": cap,
                       "poste": POSTE_COURT.get(d["poste"], ""),
                       "points": round(float(np.mean(d["tirages"])) * (1 + bonus + (mo.CAPITAINE if cap else 0)), 1),
                       "date": date, "adversaire": ("vs " if d["cote"] == "dom" else "@ ") + adverse.split("-")[0].title(),
                       "titulaire": ctx["sources"].get((mid, joueur), "%d %% (modèle)" % round(100 * d["p_tit"])),
                       "statut": None, "depend_de": None})
    debut = min(c[4] for c in e["cartes"])
    return {"q": float(e["q"]), "total": round(float(e["moyenne"]), 1), "cartes": cartes,
            "debut": jour_paris(debut), "fin": jour_paris(e["fin"]), "premier_match": debut, "dernier_match": e["fin"]}


def equipes_de_la_decision(d: dict, t: dict, palier: int) -> list[dict]:
    if d["type"] == "nuit":
        return list(t["nuit"].get(palier, []))[:d["n"]]
    if d["type"] == "mixte":
        return [t["mixte"][d["k"]][palier]]
    return [t["rapide"][d["k"]][palier], t["mixte"][d["k"]][palier]]


def calculer(ctx: dict, cartes: list[dict], args) -> dict:
    """Offres de chaque créneau, valeur du jeu et décision du prochain créneau pour chaque (palier, vies)."""
    proj, jours, premier, calendrier, maintenant = (ctx["proj"], ctx["jours"], ctx["premier"], ctx["calendrier"],
                                                    ctx["maintenant"])
    offres, equipes = [], []
    limite_rw = iso(maintenant + timedelta(hours=compos.RW_HEURES_ONZE))
    for i in range(len(jours)):
        seuil = args.titulaire_min if jours[i] <= limite_rw else min(args.titulaire_min, args.titulaire_min_loin)
        vue = aj.au_premier_creneau(proj, jours[i], seuil)
        o, e = bt.offres_du_jour(cartes, vue, calendrier, jours, i, premier, seuil)
        offres.append(o)
        equipes.append(e)
    if not offres:
        return {"jours": jours, "equipes": [], "decisions": {}}
    r = mo.recompenses()
    restants = max((datetime.fromisoformat(args.fin_set + "T23:59:59+00:00") - maintenant).days, 1)
    connues = mo.Offres.empiler(offres)
    v = mo.calculer(connues, connues, max(len(jours), int(restants * DENSITE)), r)
    decisions = {}
    for palier in mo.CIBLES:
        for vies in range(1, 5):
            d = mo.decision(connues, v, r, palier, vies)
            d["equipes"] = [] if d["type"] == "nuit" and d["n"] == 0 else equipes_de_la_decision(d, equipes[0], palier)
            d["attendre"] = float(v[1, palier - 1, vies]) if len(v) > 1 else 0.0
            decisions[(palier, vies)] = d
    return {"jours": jours, "equipes": equipes, "decisions": decisions, "connues": connues, "v": v, "r": r}


def decision_au(calc: dict, t: int, palier: int, vies: int) -> dict:
    """Décision du moteur au créneau t (offres et valeurs vues depuis t) ; t = 0 : celle de calculer()."""
    if t == 0:
        return calc["decisions"][(palier, vies)]
    c = calc["connues"]
    vue = mo.Offres(c.nuit[t:], c.mixte[t:], c.duree[t:], c.duree_nuit[t:], c.rapide[t:])
    d = mo.decision(vue, calc["v"][t:], calc["r"], palier, vies)
    d["equipes"] = [] if d["type"] == "nuit" and d["n"] == 0 else equipes_de_la_decision(d, calc["equipes"][t], palier)
    return d


def prochaine(calc: dict, t: int, palier: int, vies: int) -> tuple[int, dict] | None:
    """Premier créneau à partir de t où le moteur joue au moins une équipe : (créneau, décision)."""
    while t < len(calc["jours"]):
        d = decision_au(calc, t, palier, vies)
        if d["equipes"]:
            return t, d
        t += 1
    return None


def deroule(calc: dict, palier: int, vies: int, etapes_max: int = 3) -> list[dict]:
    """La suite du plan, telle que le moteur la jouerait sur les créneaux connus : si les équipes du prochain coup
    ratent (vies en moins, créneaux suivants) et si elles passent (palier suivant, 4 vies neuves)."""
    sortie = []
    premier = prochaine(calc, 0, palier, vies)
    if premier is None:
        return sortie
    t0, d0 = premier
    if t0 > 0:                                   # le plan dit « attendre » : voici le premier créneau joué
        sortie.append({"si": "attente", "palier": palier, "vies": vies, "t": t0, "d": d0})
    fin0 = t0 + max(int(d0.get("duree") or 1), 1)
    if palier < mo.PALIERS:
        suivant = prochaine(calc, fin0, palier + 1, mo.VIES)
        if suivant:
            sortie.append({"si": "passe", "palier": palier + 1, "vies": mo.VIES, "t": suivant[0], "d": suivant[1]})
    t, reste = fin0, vies - len(d0["equipes"])
    while reste >= 1 and t < len(calc["jours"]) and sum(e["si"] == "rate" for e in sortie) < etapes_max:
        x = prochaine(calc, t, palier, reste)
        if x is None:
            break
        t, d = x
        sortie.append({"si": "rate", "palier": palier, "vies": reste, "t": t, "d": d})
        reste -= len(d["equipes"])
        t += max(int(d.get("duree") or 1), 1)
    return sortie


# ---------- Le compte pour la page ----------

def compte(alias: str, ctx: dict, cartes_galerie: list[dict], tableau: list[dict], saisies: list[dict], args) -> dict:
    noms = ctx["noms"]
    maintenant = iso(ctx["maintenant"])
    lu = palier_en_cours(tableau) if tableau else None
    photos = {(c["joueur"], c["edition"]): c.get("photo") for c in cartes_galerie}
    par_carte = {c["carte"]: c for c in cartes_galerie}
    # équipes d'un autre palier : elles n'existent plus dans Sorare
    saisies = [s for s in saisies if not lu or not s.get("palier") or s["palier"] == lu[0]]
    joueurs = {c["joueur"] for c in cartes_galerie}
    depuis = min([s["le"] for s in saisies] + [iso(ctx["maintenant"] - timedelta(days=6))])
    joues = Joues(joueurs, depuis)
    suivies = suivre(saisies, ctx, joues, photos, noms)
    en_jeu = [s for s in suivies if s["etat"] != "terminee"]
    engages = {x["joueur"] for s in en_jeu for x in s["cartes"]}
    libres = [c for c in cartes_galerie if c["joueur"] not in engages]
    calc = calculer(ctx, libres, args)

    def plan_de(palier: int, vies: int, avec_en_jeu: list[dict]) -> dict:
        d = calc["decisions"].get((palier, vies)) if vies >= 1 else None
        lst = [equipe_page(e, ctx, par_carte, noms) for e in (d["equipes"] if d else [])]
        for x in lst:
            x["ce_soir"] = True
        chance_en_jeu = 1.0 - float(np.prod([1.0 - s["q"] for s in avec_en_jeu])) if avec_en_jeu else 0.0
        passe = float(d["passe"]) if d and lst else 0.0
        return {"palier": palier, "vies": vies, "chance": 1.0 - (1.0 - chance_en_jeu) * (1.0 - passe),
                "chance_en_jeu": chance_en_jeu, "nb_en_jeu": len(avec_en_jeu),
                "valeur": round(float(d["valeur"]), 2) if d else None, "attendre": round(d["attendre"], 2) if d else None,
                "vies_gardees": vies - len(lst), "equipes": lst, "annuler": [], "refaire": [], "change": False,
                "garder_tel_quel": {"chance": chance_en_jeu}, "en_jeu": [s["id"] for s in avec_en_jeu],
                "noms": {s["id"]: ", ".join(x["nom"].split(" ")[-1] for x in s["cartes"]) for s in avec_en_jeu},
                "rapide": None, "suite": suite_de(palier, vies)}

    def suite_de(palier: int, vies: int) -> list[dict]:
        if vies < 1:
            return []
        sortie = []
        for x in deroule(calc, palier, vies):
            lst = [equipe_page(e, ctx, par_carte, noms) for e in x["d"]["equipes"]]
            sortie.append({"si": x["si"], "palier": x["palier"], "vies": x["vies"], "creneau": calc["jours"][x["t"]],
                           "chance": float(x["d"]["passe"]), "vies_gardees": x["vies"] - len(lst), "equipes": lst})
        return sortie

    plan = plan_de(lu[0], min(lu[1], 4), en_jeu) if lu and (lu[1] >= 1 or en_jeu) else None
    plans = {"%d-%d" % (p, v): plan_de(p, v, []) for p in mo.CIBLES for v in range(1, 5)}

    # Galerie pour composer une équipe à la main : une ligne par (joueur, édition)
    galerie = {}
    for c in cartes_galerie:
        cle = (c["joueur"], c["edition"])
        if cle not in galerie:
            galerie[cle] = {"joueur": c["joueur"], "nom": nom_de(c["joueur"], noms), "edition": c["edition"],
                            "bonus": round(1 + c["bonus"], 2), "photo": c.get("photo"),
                            "poste": POSTE_COURT.get((c.get("postes") or [""])[0], ""),
                            "l10": round(joues.l10.get(c["joueur"], 0.0), 1), "etoiles": 0, "nombre": 0}
        galerie[cle]["nombre"] += 1

    # De quoi suivre tout de suite une équipe ajoutée à la main : matchs joués récents et 2 prochains matchs
    suivi = {}
    for j in joueurs:
        v = [[date, round(float(np.mean(ctx["proj"][mid]["joueurs"][j]["tirages"])), 1),
              round(float(np.std(ctx["proj"][mid]["joueurs"][j]["tirages"])), 1)]
             for date, mid, _ in ctx["calendrier"].get(j, [])[:2]]
        jj = [[d, round(s, 1)] for d, s in joues.matchs.get(j, []) if d > iso(ctx["maintenant"] - timedelta(days=6))]
        if v or jj:
            suivi[j] = {"j": jj, "v": v}

    return {
        "alias": alias, "calcule_le": maintenant,
        "plan": plan, "plans": plans,
        "galerie": sorted(galerie.values(), key=lambda g: (-g["l10"], g["nom"], -g["bonus"])),
        "suivi": suivi, "equipes": suivies,
        "tableau": tableau_page(tableau) if tableau else [],
        "etat_lu": {"palier": lu[0], "vies": lu[1], "engagees": engagees(tableau)} if lu else None,
        "nb_cartes": len(libres), "ce_soir": jour_paris(calc["jours"][0]) if calc["jours"] else None,
        "prochain_creneau": calc["jours"][0] if calc["jours"] else None,
        "absence_par_jour": 0.0,
        "_journal": (calc["decisions"].get((lu[0], max(1, min(lu[1], 4)))) or {}).get("equipes", []) if lu else [],
    }


def heures_de_veille(c: dict, jours: list[str], maintenant: datetime, avant_min: int) -> list[str]:
    """Relances avant le premier match des équipes proposées et des équipes saisies pas encore figées (compos
    officielles sorties), et avant les prochains créneaux (une équipe peut alors valoir sa vie)."""
    debuts = set(jours[:3])
    for e in (c.get("plan") or {}).get("equipes") or []:
        debuts.add(e["premier_match"])
    for s in c.get("equipes") or []:
        if s["etat"] == "en_attente":
            dates = [x["date"] for x in s["cartes"] if x.get("date")]
            if dates:
                debuts.add(min(dates))
    sortie = []
    for d in sorted(debuts):
        t = datetime.fromisoformat(d.replace("Z", "+00:00")) - timedelta(minutes=avant_min)
        if t > maintenant:
            sortie.append(iso(t))
    return sortie[:6]
