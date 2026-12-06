"""Moteur de choix du Set foot : construire les équipes d'un palier et décider jouer, attendre ou viser plus loin.

1. Construction d'une équipe (5 cartes : gardien, défenseur, milieu, attaquant, un joueur de champ au choix ;
   capitaine +50 % et bonus d'édition, qui s'additionnent). L'objectif est la chance de dépasser l'objectif du
   palier, P(total ≥ cible), pas le score moyen : à 480, il faut des joueurs capables d'un très gros match, quitte à
   être moins réguliers. Recherche locale poste par poste sur des tirages joints (projections.py), puis chance
   mesurée sur d'autres tirages, pour ne pas surestimer une équipe choisie sur le bruit de ses propres tirages.
2. Décision : programmation dynamique reprise du moteur du Set NBA (strategie.py), où un « soir » devient un
   créneau, c'est-à-dire une heure de coup d'envoi (un samedi en compte cinq ou six). Pour chaque créneau et chaque
   état (palier, vies), elle compare : jouer de 0 à 4 équipes du créneau, ou une équipe sur 2 à 12 créneaux (plus
   forte, résolue plus tard), ou les deux en parallèle : l'équipe forte sur plusieurs créneaux assure le palier et
   une équipe rapide du créneau, faite d'autres joueurs, tente de le passer plus tôt ; si elle passe, l'équipe forte
   est annulée sans coût et ses joueurs repartent au palier suivant (il faut 2 vies). Une équipe n'est connue qu'à
   la fin de son dernier match : la décision suivante attend le premier créneau qui commence après. Perdre les 4 vies d'un palier ramène au
   palier 1 ; un palier franchi donne sa récompense et le palier suivant (après le 6e, retour au 1er).
   Les jours au-delà de ceux déjà connus sont tirés parmi les jours passés.

Fonctions pures, sans réseau.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

PALIERS = 6
VIES = 4
CIBLES = {1: 260, 2: 300, 3: 360, 4: 400, 5: 440, 6: 480}
FENETRES = (2, 4, 6, 9, 12)   # créneaux couverts par une équipe sur plusieurs créneaux
K = len(FENETRES)
CAPITAINE = 0.5
POSTES_CHAMP = ("Defender", "Midfielder", "Forward")
EMPLACEMENTS = ("Goalkeeper", "Defender", "Midfielder", "Forward", "Libre")
VALEUR_GEMME = 0.02           # euros, mesurée par le Set NBA (valeur_gemme.py, ouvertures de packs simulées : 0,02-0,03 €)
RECOMPENSES = {1: (0, 0, 2000), 2: (0, 0, 5000), 3: (0, 10, 0), 4: (0, 30, 0), 5: (100, 0, 0), 6: (1000, 0, 0)}
CANDIDATS_PAR_POSTE = 40      # au-delà, un joueur n'a aucune chance d'entrer dans la meilleure équipe
# Recalage des chances (backtest_fidele.py) : les projections surestiment les très gros totaux ; une équipe passe
# en réalité à peu près aussi souvent que son total projeté dépasse cible + a + b × (cible − 360).
MARGE = (8.0, 0.01)          # mesurée sur 82 685 équipes, 3 périodes (donnees/backtest/fidele.md)


def marge(cible: float) -> float:
    return MARGE[0] + MARGE[1] * (cible - 360)


def recompenses(valeur_gemme: float = VALEUR_GEMME, valeur_essence: float = 0.0) -> np.ndarray:
    return np.array([e + g * valeur_gemme + s * valeur_essence for e, g, s in RECOMPENSES.values()], float)


# --------------------------------------------------------------------------
# 1. Construction d'une équipe
# --------------------------------------------------------------------------

@dataclass
class Candidat:
    carte: str
    joueur: str
    postes: tuple            # postes de la carte
    bonus: float             # bonus d'édition
    a: np.ndarray            # tirages servant au choix
    b: np.ndarray            # autres tirages, pour mesurer la chance
    infos: dict = field(default_factory=dict)


def peut_jouer(c: Candidat, emplacement: str) -> bool:
    if emplacement == "Libre":
        return any(p in POSTES_CHAMP for p in c.postes)
    return emplacement in c.postes


def regrouper(cands: list[Candidat]) -> list[Candidat]:
    """Un joueur, une carte : la carte au plus gros bonus (mêmes tirages, bonus plus fort)."""
    meilleur = {}
    for c in cands:
        if c.joueur not in meilleur or c.bonus > meilleur[c.joueur].bonus:
            meilleur[c.joueur] = c
    return list(meilleur.values())


def _note(total: np.ndarray, cible: float) -> np.ndarray:
    """Chance de passer, départagée par le total moyen quand elle est nulle partout."""
    return (total >= cible).mean(-1) + 1e-7 * total.mean(-1)


def _total(equipe: list[Candidat], capitaine: int, attr: str = "a") -> np.ndarray:
    t = sum(getattr(c, attr) * (1 + c.bonus) for c in equipe)
    return t + CAPITAINE * getattr(equipe[capitaine], attr)


def construire(cands: list[Candidat], cible: float, exclus: set | None = None, balayages: int = 6,
               departs: int = 0, graine: int = 0) -> dict | None:
    """Meilleure équipe pour la cible, sans les joueurs exclus. None s'il manque un poste.
    departs : départs aléatoires en plus des départs « moyenne » et « plafond » (chaque emplacement tiré parmi les
    10 meilleurs en moyenne), pour sortir d'un optimum local de la recherche poste par poste."""
    exclus = exclus or set()
    cible = cible + marge(cible)
    pool = [c for c in regrouper(cands) if c.joueur not in exclus]
    par_emp = []
    for e in EMPLACEMENTS:
        el = [c for c in pool if peut_jouer(c, e)]
        if not el:
            return None
        # on garde les meilleurs en moyenne et les meilleurs en plafond (90e centile)
        moy = sorted(el, key=lambda c: -float((c.a * (1 + c.bonus)).mean()))[:CANDIDATS_PAR_POSTE]
        haut = sorted(el, key=lambda c: -float(np.percentile(c.a * (1 + c.bonus), 90)))[:CANDIDATS_PAR_POSTE]
        par_emp.append(list({id(c): c for c in moy + haut}.values()))

    rng = np.random.default_rng(graine)
    meilleure = None
    for depart in ["moyenne", "plafond"] + ["hasard"] * departs:
        equipe = []
        for el in par_emp:
            libres = [c for c in el if c.joueur not in {x.joueur for x in equipe}]
            if not libres:
                break
            if depart == "hasard":
                tri = sorted(libres, key=lambda c: -float((c.a * (1 + c.bonus)).mean()))[:10]
                equipe.append(tri[int(rng.integers(len(tri)))])
                continue
            cle = (lambda c: (c.a * (1 + c.bonus)).mean()) if depart == "moyenne" else \
                  (lambda c: np.percentile(c.a * (1 + c.bonus), 90))
            equipe.append(max(libres, key=cle))
        if len(equipe) < 5:
            continue
        capitaine = int(np.argmax([c.a.mean() for c in equipe]))
        note = float(_note(_total(equipe, capitaine), cible))
        for _ in range(balayages):
            ameliore = False
            for k, el in enumerate(par_emp):
                autres = [c for i, c in enumerate(equipe) if i != k]
                pris = {c.joueur for c in autres}
                choix = [c for c in el if c.joueur not in pris]
                if not choix:
                    continue
                base = sum(c.a * (1 + c.bonus) for c in autres)                       # (n,)
                A = np.stack([c.a for c in choix])                                     # (C, n)
                Bn = np.array([c.bonus for c in choix])[:, None]
                tot = base[None, :] + A * (1 + Bn)                                     # (C, n)
                S_autres = np.stack([c.a for c in autres])                             # (4, n)
                notes_cap_autres = _note(tot[:, None, :] + CAPITAINE * S_autres[None], cible)   # (C, 4)
                notes_cap_lui = _note(tot + CAPITAINE * A, cible)                      # (C,)
                notes = np.column_stack([notes_cap_autres, notes_cap_lui])             # (C, 5)
                i, j = np.unravel_index(int(np.argmax(notes)), notes.shape)
                if notes[i, j] > note + 1e-12:
                    equipe = autres[:k] + [choix[i]] + autres[k:]
                    # position du capitaine dans l'équipe reconstruite
                    capitaine = k if j == 4 else (j if j < k else j + 1)
                    note = float(notes[i, j])
                    ameliore = True
            if not ameliore:
                break
        if meilleure is None or note > meilleure[2]:
            meilleure = (equipe, capitaine, note)
    if meilleure is None:
        return None
    equipe, capitaine, _ = meilleure
    total_b = _total(equipe, capitaine, "b")
    return {"cartes": equipe, "capitaine": capitaine, "q": float((total_b >= cible).mean()),
            "moyenne": float(total_b.mean()), "total_b": total_b.astype(np.float32)}


def plusieurs(cands: list[Candidat], cible: float, nombre: int) -> list[dict]:
    """Jusqu'à `nombre` équipes sans joueur en commun (deux équipes au même joueur se ratent ensemble)."""
    sortie, exclus = [], set()
    for _ in range(nombre):
        e = construire(cands, cible, exclus)
        if e is None:
            break
        sortie.append(e)
        exclus |= {c.joueur for c in e["cartes"]}
    return sortie


# --------------------------------------------------------------------------
# 2. Décision (programmation dynamique, reprise de strategie.py)
# --------------------------------------------------------------------------

@dataclass
class Offres:
    """Ce que des créneaux offrent, empilés sur le premier axe : nuit (n, 6, 4) chances des équipes du créneau par
    palier et rang ; mixte (n, K, 6) chance de la meilleure équipe sur FENETRES[k] créneaux ; duree (n, K, 6) et
    duree_nuit (n,) : créneaux avant la décision suivante ; rapide (n, K, 6) : chance de la meilleure équipe du
    créneau faite sans les joueurs de l'équipe forte sur FENETRES[k] créneaux (jeu en parallèle)."""
    nuit: np.ndarray
    mixte: np.ndarray
    duree: np.ndarray
    duree_nuit: np.ndarray | None = None
    rapide: np.ndarray | None = None

    def __post_init__(self):
        if self.duree_nuit is None:
            self.duree_nuit = np.ones(len(self.nuit), int)
        if self.rapide is None:
            self.rapide = np.zeros_like(self.mixte)

    def __len__(self) -> int:
        return len(self.nuit)

    @staticmethod
    def empiler(liste: list["Offres"]) -> "Offres":
        return Offres(*(np.concatenate([getattr(o, a) for o in liste]) for a in ("nuit", "mixte", "duree", "duree_nuit", "rapide")))


def _succes(v_t: np.ndarray, r: np.ndarray) -> np.ndarray:
    return r + np.append(v_t[1:, VIES], v_t[0, VIES])


def _echec(v_suivant: np.ndarray) -> np.ndarray:
    b = np.full((PALIERS, VIES + 1, VIES + 1), -np.inf)
    for v in range(1, VIES + 1):
        for n in range(0, v + 1):
            b[:, v, n] = v_suivant[:, v - n] if v - n >= 1 else v_suivant[0, VIES]
    return b


def valeurs_des_actions(q: np.ndarray, v_suivant: np.ndarray, r: np.ndarray) -> np.ndarray:
    """[..., palier, vies, n] : valeur de jouer n équipes du jour."""
    rate = np.concatenate([np.ones(q.shape[:-1] + (1,)), np.cumprod(1.0 - q, axis=-1)], axis=-1)
    succes = _succes(v_suivant, r)[:, None, None]
    echec = _echec(v_suivant)
    rate = rate[..., :, None, :]
    fini = np.isfinite(echec)
    return np.where(fini, (1.0 - rate) * succes + rate * np.where(fini, echec, 0.0), -np.inf)


def valeurs_mixtes(mixte: np.ndarray, duree: np.ndarray, v: np.ndarray, t: int, r: np.ndarray) -> np.ndarray:
    """[..., palier, vies, k] : valeur d'une équipe sur plusieurs jours engagée au jour t."""
    nb = len(v) - 1
    sortie = np.full(mixte.shape[:-2] + (PALIERS, VIES + 1, K), -np.inf)
    for k in range(K):
        q, d = mixte[..., k, :], duree[..., k, :]
        for dd in np.unique(d):
            if dd < 1 or t + dd > nb:
                continue
            v_t = v[t + dd]
            succes = _succes(v_t, r)
            echec = np.concatenate([v_t[0:1, VIES:VIES + 1].repeat(PALIERS, 0), v_t[:, 1:VIES]], axis=1)
            valeur = q[..., :, None] * succes[:, None] + (1 - q[..., :, None]) * echec
            garde = ((d == dd) & (q > 0))[..., :, None]
            sortie[..., :, 1:, k] = np.where(garde, valeur, sortie[..., :, 1:, k])
    return sortie


def valeurs_paralleles(o: Offres, i: np.ndarray, v: np.ndarray, t: int, r: np.ndarray) -> np.ndarray:
    """[len(i), palier, vies, k] : équipe forte sur FENETRES[k] créneaux et équipe rapide du créneau, engagées au
    créneau t. La rapide passe : palier suivant dès son résultat. Sinon on attend la forte, une vie en moins
    (sans effet si la forte passe : un palier franchi rend les 4 vies)."""
    nb = len(v) - 1
    sortie = np.full((len(i), PALIERS, VIES + 1, K), -np.inf)
    for a, s in enumerate(i):
        dn = int(o.duree_nuit[s])
        if t + dn > nb:
            continue
        succes_rapide = _succes(v[t + dn], r)
        for k in range(K):
            for p in range(PALIERS):
                q1, qm, dd = o.rapide[s, k, p], o.mixte[s, k, p], int(o.duree[s, k, p])
                if q1 <= 0 or qm <= 0 or dd <= dn or t + dd > nb:
                    continue
                v_t = v[t + dd]
                succes = _succes(v_t, r)[p]
                for vies in range(2, VIES + 1):
                    echec = v_t[p, vies - 2] if vies - 2 >= 1 else v_t[0, VIES]
                    sortie[a, p, vies, k] = q1 * succes_rapide[p] + (1 - q1) * (qm * succes + (1 - qm) * echec)
    return sortie


def calculer(connues: Offres, tirage: Offres, nb_jours: int, r: np.ndarray) -> np.ndarray:
    """V[t][palier - 1][vies] au début du jour t (t = 0 : aujourd'hui ; t = nb_jours : fin du set, 0)."""
    v = np.zeros((nb_jours + 1, PALIERS, VIES + 1))
    for t in range(nb_jours - 1, -1, -1):
        o = connues if t < len(connues) else tirage
        i = np.array([t]) if t < len(connues) else np.arange(len(tirage))
        attendre = np.broadcast_to(v[t + 1], (len(i),) + v[t + 1].shape)
        nuit = np.full((len(i), PALIERS, VIES + 1), -np.inf)
        for dn in np.unique(o.duree_nuit[i]):
            sel = o.duree_nuit[i] == dn
            if t + dn <= nb_jours:
                vals = valeurs_des_actions(o.nuit[i][sel], v[t + dn], r)
                vals[..., 0] = attendre[sel]                     # 0 équipe : on attend le créneau suivant
                nuit[sel] = vals.max(axis=-1)
            else:
                nuit[sel] = attendre[sel]
        mixte = valeurs_mixtes(o.mixte[i], o.duree[i], v, t, r).max(axis=-1)
        par = valeurs_paralleles(o, i, v, t, r).max(axis=-1)
        v[t] = np.maximum(np.maximum(nuit, mixte), par).mean(axis=0)
        v[t][:, 0] = 0.0
    return v


def decision(connues: Offres, v: np.ndarray, r: np.ndarray, palier: int, vies: int) -> dict:
    """Décision du jour 0 pour un état : {"type": "nuit"|"mixte", "n", "k", "passe", "valeur"}."""
    dn = int(connues.duree_nuit[0])
    if dn < len(v):
        valeurs = valeurs_des_actions(connues.nuit[0], v[dn], r)[palier - 1, vies, :vies + 1]
    else:
        valeurs = np.full(vies + 1, -np.inf)
    valeurs[0] = v[1, palier - 1, vies]                           # attendre le créneau suivant
    n = int(np.argmax(valeurs >= valeurs.max() - 1e-9))          # à égalité, le moins d'équipes
    mixtes = valeurs_mixtes(connues.mixte[0], connues.duree[0], v, 0, r)[palier - 1, vies]
    k = int(np.argmax(mixtes))
    par = valeurs_paralleles(connues, np.array([0]), v, 0, r)[0, palier - 1, vies]
    kp = int(np.argmax(par))
    meilleur_simple = max(valeurs.max(), mixtes[k] if np.isfinite(mixtes[k]) else -np.inf)
    if np.isfinite(par[kp]) and par[kp] > meilleur_simple + 1e-9:
        q1, qm = float(connues.rapide[0, kp, palier - 1]), float(connues.mixte[0, kp, palier - 1])
        return {"type": "parallele", "n": 2, "k": kp, "passe": 1 - (1 - q1) * (1 - qm),
                "duree": int(connues.duree[0, kp, palier - 1]), "duree_rapide": dn, "valeur": float(par[kp])}
    if np.isfinite(mixtes[k]) and mixtes[k] > valeurs.max() + 1e-9:
        return {"type": "mixte", "n": 1, "k": k, "passe": float(connues.mixte[0, k, palier - 1]),
                "duree": int(connues.duree[0, k, palier - 1]), "valeur": float(mixtes[k])}
    passe = float(1.0 - np.prod(1.0 - connues.nuit[0, palier - 1, :n]))
    return {"type": "nuit", "n": n, "k": None, "passe": passe, "duree": dn if n else 1, "valeur": float(valeurs.max())}
