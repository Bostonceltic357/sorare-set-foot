"""Planificateur des vies : le meilleur plan d'équipes sur les prochains soirs, pour un compte.

Au lieu de décider « ce soir seulement », on construit un plan complet sur l'horizon (4 soirs) :
des équipes résolues dans la nuit, des équipes sur plusieurs soirs, en parallèle ou étalées, et des vies gardées.

Règles prises en compte :
- une carte engagée compte sur le prochain match de son joueur après l'engagement, et reste bloquée jusqu'à
  la fin de son équipe : deux équipes qui se chevauchent dans le temps n'ont jamais la même carte, et une carte
  bloquée trois soirs rate les matchs suivants de son joueur ;
- dès qu'une équipe passe le palier, les autres sont annulées sans coût ;
- une équipe ratée coûte une vie ; plus de vie : retour au palier 1.

Chaque plan est noté avec la valeur du jeu calculée par strategie.calculer (V) : gain espéré d'ici la fin du set.
Cette note équilibre d'elle-même la chance de passer, la vitesse (V baisse avec le temps) et la valeur du palier
suivant. Les vies que le plan n'utilise pas reprennent dès le soir qui suit son dernier départ : une équipe sur
trois soirs ne gèle pas le compte, on peut jouer à côté. Le plafond est la meilleure chance de passer le palier sur l'horizon, sans regarder le temps.

Recherche : on ajoute une équipe à la fois, celle qui améliore le plus la note (n'importe quel soir de départ,
n'importe quelle durée), tant qu'il reste des vies et que la note monte. Seules les équipes de ce soir sont
à jouer ; le reste du plan est recalculé à chaque passage.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

import modele

HORIZON = 8            # soirs du calendrier vus par le plan (Sorare projette chaque match jusqu'à 8 jours à l'avance)
DUREE_MAX = 4          # soirs couverts au plus par une équipe
LARGEUR = 4            # plans complets gardés à chaque étape de la recherche (recherche en faisceau)
Q_MINIMUM = 0.002      # une équipe sous 0,2 % n'est jamais proposée
TIRAGES = 20_000       # simulation commune : un même joueur a le même score dans toutes les équipes où il figure


class Simulation:
    """Scores simulés par joueur et par match, partagés entre les équipes (leurs résultats sont alors liés)."""

    def __init__(self, residus, tirages: int = TIRAGES, graine: int = 7):
        self.residus = np.asarray(residus if residus is not None and len(residus) else np.random.default_rng(1).standard_normal(5000))
        self.rng = np.random.default_rng(graine)
        self.n = tirages
        self.memo: dict = {}

    def base(self, c: dict):
        """Écart réduit et présence tirés une fois pour ce joueur et ce match."""
        cle = (c["joueur"], c.get("match"))
        if cle not in self.memo:
            z = self.rng.choice(self.residus, self.n)
            present = self.rng.random(self.n) >= c.get("absence", 0.0)
            self.memo[cle] = (z, present)
        return self.memo[cle]

    def fixe(self, cle, q: float) -> np.ndarray:
        """Réussite d'une équipe déjà en jeu, tirée une fois avec sa chance actuelle."""
        if cle not in self.memo:
            self.memo[cle] = self.rng.random(self.n) < q
        return self.memo[cle]

    def total(self, lineup: dict) -> np.ndarray:
        t = np.zeros(self.n)
        for c in lineup["cartes"]:
            z, present = self.base(c)
            sigma_base = c["sigma"] / c["bonus"]
            t += present * np.maximum(0.0, c["projection"] + sigma_base * z) * c["bonus"]
        return t


@dataclass
class Equipe:
    debut: int                 # soir de départ (0 : ce soir)
    fin: int                   # soir de résolution (dernier match)
    q: float
    lineup: dict               # sortie de modele.meilleures_lineups
    indices: list[int] = field(default_factory=list)   # cartes de la galerie utilisées
    en_jeu: str | None = None  # identifiant d'une équipe déjà engagée (ni vie à payer, ni cartes à choisir)


def _soirs(matchs: list[dict], lu_le: str, horizon: int | None = None) -> list[str]:
    return sorted({modele.soir_de(m["date"]) for m in matchs if m["date"] > lu_le})[:horizon or HORIZON]


def _libre(occupations: dict[int, list[tuple[int, int]]], i: int, debut: int, fin: int) -> bool:
    return all(f < debut or d > fin for d, f in occupations.get(i, []))


def construire(cartes: list[dict], occupations: dict[int, list[tuple[int, int]]], debut: int, duree: int,
               joueurs: dict, matchs: list[dict], soirs: list[str], lu_le: str, cible: float, residus,
               absence_par_jour: float, nombre: int = 1) -> list[Equipe]:
    """Meilleure équipe engagée au soir `debut`, résolue en `duree` soirs au plus, avec les cartes libres sur cette période."""
    if debut + duree > len(soirs):
        return []
    fin_max = debut + duree - 1
    libres = [{**c, "_i": i} for i, c in enumerate(cartes) if _libre(occupations, i, debut, fin_max)]
    apres = lu_le if debut == 0 else soirs[debut] + "T11:00:00Z"
    # Étoiles du soir où l'équipe sera engagée : celles d'aujourd'hui avant le prochain recalcul, prévues après
    joueurs = modele.joueurs_au_soir(joueurs, soirs[debut], modele.soir_de(lu_le))
    cands, _ = modele.candidats_fenetre(libres, joueurs, matchs, soirs[debut:debut + duree], apres=apres,
                                        par_jour=absence_par_jour, soir_du_jour=soirs[0])
    # candidats_du_soir ne garde qu'une carte par joueur : on retrouve l'indice de la carte choisie
    par_cle: dict[tuple[str, str], list[int]] = {}
    for c in libres:
        par_cle.setdefault((c["joueur"], c["edition"]), []).append(c["_i"])
    # budget d'étoiles du soir d'engagement (17 la semaine de Thanksgiving 2026)
    trouvees = modele.meilleures_lineups(cands, cible, residus, nombre=nombre, etoiles=modele.etoiles_max(soirs[debut]))
    # Une équipe dont aucun joueur ne joue le soir de départ s'engage le soir de son premier match : même équipe,
    # projections et blessures plus fraîches, et la veille de dernière minute à la bonne heure. On la laisse
    # au soir de départ suivant, où elle se retrouve.
    trouvees = [l for l in trouvees if min(c.get("rang_soir", 0) for c in l["cartes"]) == 0]
    return [Equipe(debut=debut, fin=debut + l["rang_dernier_soir"], q=l["q"], lineup=l,
                   indices=[par_cle[(c["joueur"], c["edition"])][0] for c in l["cartes"]])
            for l in trouvees if l["q"] >= Q_MINIMUM]


def _reussites(plan: list[Equipe], sim: Simulation, cible: float) -> list[np.ndarray]:
    return [sim.fixe(("en_jeu", e.en_jeu), e.q) if e.en_jeu else sim.total(e.lineup) >= cible for e in plan]


def valeur(plan: list[Equipe], V, r, palier: int, vies: int, sim: Simulation | None = None, cible: float = 0.0,
           horizon: int | None = None) -> float:
    """Gain espéré du plan d'ici la fin du set, selon la valeur du jeu V[soir][palier - 1][vies].

    Avec `sim`, les équipes qui partagent des joueurs sont simulées ensemble ; sinon elles sont supposées indépendantes.
    `horizon` : nombre de soirs dont le plan a essayé toutes les équipes. Une vie gardée ne sert alors qu'après eux :
    les équipes possibles avant ont déjà été comparées une à une, avec les cartes vraiment libres.
    """
    t_max = len(V) - 1
    k = palier - 1
    suivant = k + 1 if k < 5 else 0
    nouvelles = [e for e in plan if not e.en_jeu]
    reste = vies - len(nouvelles)
    if reste >= 1:
        # Vies restantes : elles se jouent dès le soir qui suit le dernier départ prévu, en parallèle
        # des équipes encore en cours (les cartes bloquées par ces équipes sont ignorées, petit optimisme).
        # Plan vide : attendre ce soir, la décision reprend demain (V[0] inclut déjà le meilleur coup de ce soir).
        if horizon is not None:
            echec = V[min(max([horizon] + [e.fin + 1 for e in plan]), t_max)][k][reste]
        else:
            echec = V[min(max([e.debut for e in nouvelles], default=0) + 1, t_max)][k][reste]
    else:
        # Plus de vie : retour au palier 1 quand la dernière équipe est résolue
        echec = V[min(max([e.fin for e in plan], default=0) + 1, t_max)][0][4]
    if not plan:
        return float(echec)
    ordre = sorted(plan, key=lambda e: (e.fin, e.debut))
    if sim is None:
        v, aucune = 0.0, 1.0
        for e in ordre:
            v += aucune * e.q * (r[k] + V[min(e.fin + 1, t_max)][suivant][4])
            aucune *= 1 - e.q
        return v + aucune * echec
    reussites = _reussites(ordre, sim, cible)
    deja = np.zeros(sim.n, bool)
    v = 0.0
    for e, ok in zip(ordre, reussites):
        premiere = ok & ~deja
        v += premiere.mean() * (r[k] + V[min(e.fin + 1, t_max)][suivant][4])
        deja |= ok
    return float(v + (1 - deja.mean()) * echec)


def chance(plan: list[Equipe], sim: Simulation | None = None, cible: float = 0.0) -> float:
    if not plan:
        return 0.0
    if sim is None:
        rate = 1.0
        for e in plan:
            rate *= 1 - e.q
        return 1 - rate
    deja = np.zeros(sim.n, bool)
    for ok in _reussites(plan, sim, cible):
        deja |= ok
    return float(deja.mean())


VARIANTES = 6   # équipes essayées par soir de départ et durée : la meilleure seule n'est pas toujours celle qui complète le mieux


def _en_jeu(cartes: list[dict], en_jeu: list[dict] | None, soirs: list[str]):
    """Équipes déjà engagées : objets figés pour la note, et leurs cartes bloquées jusqu'à leur résultat."""
    figees, occupations = [], {}
    libres = {}
    for i, c in enumerate(cartes):
        libres.setdefault((c["joueur"], c["edition"]), []).append(i)
    for e in en_jeu or []:
        soir_fin = modele.soir_de(e["fin"]) if e.get("fin") else soirs[0] if soirs else ""
        fin = sum(1 for s in soirs if s < soir_fin)
        fin = min(fin, max(len(soirs) - 1, 0))
        figees.append(Equipe(debut=0, fin=fin, q=float(e["q"]), lineup={}, en_jeu=str(e["id"])))
        for c in e["cartes"]:
            pile = libres.get((c["joueur"], c["edition"]))
            if pile:
                occupations.setdefault(pile.pop(0), []).append((0, fin))
    return figees, occupations


def planifier(cartes: list[dict], joueurs: dict, matchs: list[dict], lu_le: str, palier: int, cible: float,
              vies: int, V, r, residus, absence_par_jour: float, critere: str = "valeur",
              en_jeu: list[dict] | None = None, variantes: int = VARIANTES, duree_max: int | None = None,
              cache: dict | None = None, sim: "Simulation | None" = None, largeur: int = LARGEUR,
              horizon: int | None = None) -> dict:
    """Meilleur plan (« valeur » ou « chance ») par recherche en faisceau sur les équipes possibles, tant qu'il reste des vies.

    `vies` : vies libres. `en_jeu` : équipes déjà engagées (q, fin, cartes), comptées dans la note sans coûter de vie ;
    leurs cartes restent bloquées jusqu'à leur résultat. `duree_max` : soirs au plus par équipe (1 : résultat cette nuit).
    `cache` et `sim` peuvent être partagés entre plusieurs plans du même compte (mêmes cartes, mêmes matchs).
    """
    soirs = _soirs(matchs, lu_le, horizon)
    figees, occupations = _en_jeu(cartes, en_jeu, soirs)
    plan: list[Equipe] = list(figees)

    sim = sim or Simulation(residus)
    cache = {} if cache is None else cache

    def note(p):
        return valeur(p, V, r, palier, vies, sim, cible, horizon=len(soirs)) if critere == "valeur" else chance(p, sim, cible)

    # Recherche en faisceau : à chaque étape, chacun des `largeur` meilleurs plans partiels reçoit chaque équipe possible
    # (n'importe quel soir de départ, n'importe quelle durée, cartes libres à ce moment-là) ; on garde les `largeur`
    # meilleurs plans obtenus. Le meilleur plan vu, à n'importe quelle étape, est retenu : garder des vies en fait partie.
    def candidates(occupations):
        for debut in range(len(soirs)):
            for duree in range(1, min(len(soirs) - debut, duree_max or DUREE_MAX) + 1):
                cle = (cible, variantes, debut, duree, tuple(sorted((i, tuple(o)) for i, o in occupations.items())))
                if cle not in cache:
                    cache[cle] = construire(cartes, occupations, debut, duree, joueurs, matchs, soirs, lu_le, cible,
                                            residus, absence_par_jour, nombre=variantes)
                yield from cache[cle]

    def signature(p):
        return frozenset((e.debut, e.fin, tuple(sorted(e.indices))) for e in p if not e.en_jeu)

    courant = note(plan)
    etats = [(plan, occupations, courant)]
    meilleur_plan, meilleure_note = plan, courant
    par_vies = [plan]          # meilleur plan trouvé avec 0, 1, 2… équipes nouvelles (vies utilisées)
    for _ in range(vies):
        enfants, vus = [], set()
        for p, occ, n0 in etats:
            for e in candidates(occ):
                n = note(p + [e])
                if n > n0 + 1e-9:
                    enfants.append((n, p, occ, e))
        if not enfants:
            break
        enfants.sort(key=lambda x: -x[0])
        etats = []
        for n, p, occ, e in enfants:
            fils = p + [e]
            sig = signature(fils)
            if sig in vus:
                continue
            vus.add(sig)
            occ2 = {i: list(o) for i, o in occ.items()}
            for i in e.indices:
                occ2.setdefault(i, []).append((e.debut, e.fin))
            etats.append((fils, occ2, n))
            if len(etats) >= largeur:
                break
        par_vies.append(etats[0][0])
        if etats[0][2] > meilleure_note + 1e-9:
            meilleur_plan, meilleure_note = etats[0][0], etats[0][2]
    plan, courant = meilleur_plan, meilleure_note
    nouvelles = sorted((e for e in plan if not e.en_jeu), key=lambda e: (e.debut, e.fin))
    return {"soirs": soirs, "equipes": nouvelles, "valeur": courant, "_plan": plan, "_par_vies": par_vies,
            "chance": chance(plan, sim, cible), "chance_en_jeu": chance(figees, sim, cible),
            "attendre": valeur(figees, V, r, palier, vies, sim, cible, horizon=len(soirs))}


# --------------------------------------------------------------------------
# Équipes en jeu : garder, annuler ou refaire (un seul moteur, celui du plan)
# --------------------------------------------------------------------------

GAIN_RELATIF_MINIMUM = 0.002    # changer des équipes en jeu doit rapporter au moins 0,2 % de la note


def planifier_avec_options(cartes: list[dict], joueurs: dict, matchs: list[dict], lu_le: str, palier: int,
                           cible: float, vies_libres: int, suivies: list[dict], V, r, residus,
                           absence_par_jour: float, cache: dict | None = None, sim: Simulation | None = None,
                           W=None, soirs_restants: int | None = None) -> dict:
    """Meilleur plan en comptant ce qu'on peut faire des équipes déjà engagées.

    - Une équipe en cours (un match joué) se garde ou s'annule : annulée, sa vie reste perdue, ses cartes se libèrent.
    - Les équipes en attente (aucun match joué) se modifient sans coût : leurs vies redeviennent libres.
    Toutes les combinaisons sont notées par le plan (recherche simple), la meilleure est refaite en recherche fine.
    Avec `W` (valeur de la suite du set, budgets.py) : chaque combinaison est notée par son budget le plus rentable.
    """
    from itertools import combinations
    cache = {} if cache is None else cache
    sim = sim or Simulation(residus)
    en_cours = [e for e in suivies if e["etat"] == "en_cours"]
    en_attente = [e for e in suivies if e["etat"] == "en_attente"]

    def plan(annulees, refaire, variantes, duree_max=None):
        gardees = [e for e in en_cours if e not in annulees] + ([] if refaire else en_attente)
        # 4 vies au plus par palier : des équipes enregistrées en trop dans la page ne créent pas de vies
        vies = min(4, vies_libres + (len(en_attente) if refaire else 0))
        if W is not None:
            if duree_max == 1:              # option rapide : tout résolu cette nuit, le plus de chance possible
                return planifier(cartes, joueurs, matchs, lu_le, palier, cible, vies, V, r, residus, absence_par_jour,
                                 critere="chance", en_jeu=gardees, variantes=variantes, duree_max=1, cache=cache,
                                 sim=sim, largeur=1, horizon=1)
            return planifier_budget(cartes, joueurs, matchs, lu_le, palier, cible, vies, W, r, residus,
                                    absence_par_jour, soirs_restants, en_jeu=gardees,
                                    variantes=3 if variantes > 1 else 1, largeur=2 if variantes > 1 else 1,
                                    cache=cache, sim=sim, V=V, affiner=variantes > 1)
        return planifier(cartes, joueurs, matchs, lu_le, palier, cible, vies, V, r, residus, absence_par_jour,
                         en_jeu=gardees, variantes=variantes, duree_max=duree_max, cache=cache, sim=sim,
                         largeur=LARGEUR if variantes > 1 else 1)

    options = []
    for n in range(len(en_cours) + 1):
        for annulees in combinations(en_cours, n):
            for refaire in ([False, True] if en_attente else [False]):
                p = plan(list(annulees), refaire, 1)
                options.append({"annulees": list(annulees), "refaire": refaire, "valeur": p["valeur"], "chance": p["chance"]})
    garder = options[0]                                   # rien annulé, attentes gardées
    meilleure = max(options, key=lambda o: o["valeur"])
    if meilleure is not garder and meilleure["valeur"] - garder["valeur"] < GAIN_RELATIF_MINIMUM * abs(garder["valeur"]):
        meilleure = garder
    final = plan(meilleure["annulees"], meilleure["refaire"], VARIANTES)
    sortie = {**final, "annuler": [e["id"] for e in meilleure["annulees"]],
              "refaire": [e["id"] for e in en_attente] if meilleure["refaire"] else [],
              "garder_tel_quel": {"chance": garder["chance"], "valeur": garder["valeur"]},
              "change": meilleure is not garder}
    # Variante rapide : même choix, mais seulement des équipes résolues cette nuit
    if any(e.debut == 0 and e.fin > 0 for e in final["equipes"]):
        rapide = plan(meilleure["annulees"], meilleure["refaire"], 1, duree_max=1)
        if any(e.debut == 0 for e in rapide["equipes"]):
            sortie["rapide"] = rapide
    return sortie


# --------------------------------------------------------------------------
# Budget de soirs par palier : chaque palier est un jeu dans le jeu (décidé par le joueur le 13 novembre 2026)
# --------------------------------------------------------------------------
#
# Pour l'état du compte, on trace la courbe du palier en cours : meilleure chance de le passer en T soirs
# (T = 1 à 8), toutes combinaisons d'équipes et de vies, équipes en jeu comprises. Chaque point est noté avec la
# valeur de la suite du set W (budgets.py, calculée chaque lundi sur les courbes de tous les paliers) :
#   note(T) = p(T) × (récompense + W[palier suivant][soirs restants après le passage])
#           + (1 - p(T)) × W[palier 1][soirs restants après l'échec]
# Le budget retenu est celui de la meilleure note ; le plan est le plan de chance maximale de ce budget.

BUDGET_MAX = HORIZON
CHANCE_PAR_VIE = 0.25
GAIN_PAR_EQUIPE = 0.25     # euros espérés au moins pour proposer une équipe de plus (choix du joueur, 14/11/2026)
AFFINAGE = (6, 4)          # variantes et largeur de la recherche affinée sur le budget retenu


def issue(plan: list[Equipe], sim: Simulation, cible: float) -> tuple[float, float, float]:
    """(chance de passer, soirs consommés en moyenne si le palier passe, soirs consommés si tout échoue)."""
    if not plan:
        return 0.0, 0.0, 0.0
    ordre = sorted(plan, key=lambda e: (e.fin, e.debut))
    deja = np.zeros(sim.n, bool)
    quand = np.zeros(sim.n)
    for e, ok in zip(ordre, _reussites(ordre, sim, cible)):
        nouv = ok & ~deja
        quand[nouv] = e.fin + 1
        deja |= ok
    p = float(deja.mean())
    return p, float(quand[deja].mean()) if p > 0 else 0.0, float(max(e.fin for e in plan) + 1)


def valeur_suite(W: np.ndarray, palier_indice: int, soirs_restants: float) -> float:
    """W[palier][soirs restants], interpolé (soirs fractionnaires), nul une fois le set fini."""
    x = max(0.0, min(float(soirs_restants), W.shape[1] - 1))
    bas = int(np.floor(x))
    haut = min(bas + 1, W.shape[1] - 1)
    f = x - bas
    return float((1 - f) * W[palier_indice][bas] + f * W[palier_indice][haut])


def note_budget(p: float, d_ok: float, d_ko: float, vies_restantes: int, W, r, palier: int, soirs_restants: int) -> float:
    k = palier - 1
    suivant = k + 1 if k < 5 else 0
    succes = r[k] + valeur_suite(W, suivant, soirs_restants - max(1.0, d_ok))
    if vies_restantes <= 0:
        echec = valeur_suite(W, 0, soirs_restants - d_ko)
    else:
        # Vies gardées : on reste au palier avec moins de vies. Valeur entre le palier 1 (aucune vie) et le palier
        # avec 4 vies neuves, au prorata de la chance que donnent ces vies (rendement décroissant : chaque vie
        # comptée ~25 %, ordre de grandeur d'une bonne équipe aux paliers 3 et 4).
        bas = valeur_suite(W, 0, soirs_restants - d_ko)
        haut = valeur_suite(W, k, soirs_restants - d_ko)
        part = (1 - (1 - CHANCE_PAR_VIE) ** vies_restantes) / (1 - (1 - CHANCE_PAR_VIE) ** 4)
        echec = bas + (haut - bas) * min(1.0, part)
    return p * succes + (1 - p) * echec


def planifier_budget(cartes: list[dict], joueurs: dict, matchs: list[dict], lu_le: str, palier: int, cible: float,
                     vies: int, W, r, residus, absence_par_jour: float, soirs_restants: int,
                     en_jeu: list[dict] | None = None, variantes: int = 3, largeur: int = 2,
                     cache: dict | None = None, sim: Simulation | None = None, V=None, affiner: bool = False) -> dict:
    """Courbe du palier en cours (T = 1 à 8 soirs) et plan du budget le plus rentable."""
    sim = sim or Simulation(residus)
    cache = {} if cache is None else cache
    Vn = V if V is not None else np.zeros((2, 6, 5))
    courbe, meilleur = [], None

    def evaluer(T, pl):
        """Meilleure note de ce budget, en utilisant 1, 2… ou toutes les vies (les autres sont gardées).

        Une équipe de plus n'est gardée que si elle rapporte au moins GAIN_PAR_EQUIPE en espérance : sinon, c'est
        une équipe de plus à composer pour presque rien (palier 1 : 4 équipes pour passer de 96 à 99,5 %).
        """
        notes = []
        for u, plan_u in enumerate(pl["_par_vies"]):
            p, d_ok, d_ko = issue(plan_u, sim, cible)
            notes.append((note_budget(p, d_ok, max(1.0, d_ko), vies - u, W, r, palier, soirs_restants), T, pl, plan_u, p))
        u = max(range(len(notes)), key=lambda i: notes[i][0])
        # Palier 1 : les vies ne coûtent rien (4 échecs ramènent au palier 1), toutes les équipes utiles sont gardées
        # (décision de William, 17/11/2026 : Martin, 90 % avec une équipe, 97,5 % avec deux).
        while palier > 1 and u > 1 and notes[u][0] - notes[u - 1][0] < GAIN_PAR_EQUIPE:
            u -= 1
        return notes[u]

    for T in range(1, BUDGET_MAX + 1):
        pl = planifier(cartes, joueurs, matchs, lu_le, palier, cible, vies, Vn, r, residus, absence_par_jour,
                       critere="chance", en_jeu=en_jeu, variantes=variantes, cache=cache, sim=sim, largeur=largeur,
                       horizon=T)
        if len(pl["soirs"]) < T:                  # plus de soirs connus : la courbe s'arrête là
            break
        b = evaluer(T, pl)
        courbe.append({"soirs": T, "chance": issue(pl["_plan"], sim, cible)[0], "equipes": len(pl["equipes"]), "note": b[0]})
        if meilleur is None or b[0] > meilleur[0] + 1e-9:
            meilleur = b
    # Recherche plus large sur le budget retenu (audit du 13/11/2026 : Martin, palier 4, 6 soirs,
    # 66,6 % -> 68,1 % ; deux fois plus large encore n'apporte plus que 0,2 point)
    if affiner:
        T = meilleur[1]
        pl = planifier(cartes, joueurs, matchs, lu_le, palier, cible, vies, Vn, r, residus, absence_par_jour,
                       critere="chance", en_jeu=en_jeu, variantes=AFFINAGE[0], cache=cache, sim=sim,
                       largeur=AFFINAGE[1], horizon=T)
        b = evaluer(T, pl)
        if b[0] > meilleur[0] + 1e-9:
            meilleur = b
    n, T, pl, plan_u, p = meilleur
    nouvelles = sorted((e for e in plan_u if not e.en_jeu), key=lambda e: (e.debut, e.fin))
    pl = {**pl, "equipes": nouvelles, "_plan": plan_u, "chance": p}
    return {**pl, "valeur": n, "budget": T, "courbe": courbe}
