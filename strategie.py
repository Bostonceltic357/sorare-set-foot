"""Étape 5 — stratégie du compte : résoudre cette nuit, équipe sur plusieurs soirs, attendre ou brûler.

Le calcul remonte le temps depuis la fin de l'édition. Pour chaque soir de match restant et chaque
état (palier, vies), il retient l'action qui maximise le gain espéré d'ici la fin :
  - engager de 0 à 4 lineups résolues cette nuit ;
  - ou engager une équipe sur plusieurs soirs, plus forte mais résolue plus tard, avec un risque
    d'absence des joueurs dont le match est loin ;
  - ou les deux en parallèle (depuis le 12 novembre 2026) : la meilleure lineup de la nuit et, avec d'autres
    joueurs, une équipe sur plusieurs soirs. Si la nuit passe, le palier est passé demain ; sinon on attend
    l'équipe longue. Pendant qu'une équipe longue court, aucune autre action n'est prévue ici : c'est une valeur
    prudente des états, le planificateur (planificateur.py) décide des vraies équipes.

Fonctions pures, sans réseau. Les soirs sont comptés en soirs de match, pas en jours de calendrier.

Une offre décrit ce qu'un soir propose à un compte, en tableaux numpy :
  - nuit[palier - 1][rang - 1]   : q des 4 lineups résolues cette nuit, forme (6, 4) ;
  - mixte[k][palier - 1]         : q de la meilleure équipe sur FENETRES[k] soirs, forme (K, 6) ;
  - duree[k][palier - 1]         : soirs de match avant la décision suivante (1 = cette nuit), forme (K, 6) ;
  - mixte1, duree1               : même chose pour l'équipe sur plusieurs soirs faite sans les joueurs de la
                                   meilleure lineup de la nuit (pour jouer les deux en parallèle).
Une valeur V est indexée [soir][palier - 1][vies], la colonne vies = 0 n'est pas utilisée.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

import modele

PALIERS = 6
VIES = 4
FENETRES = (2, 3, 4)       # soirs couverts par une équipe sur plusieurs soirs
K = len(FENETRES)
RECOMPENSES = {           # par palier : euros, gemmes, essences (section 2)
    1: (0, 0, 2000),
    2: (0, 0, 5000),
    3: (0, 10, 0),
    4: (0, 30, 0),
    5: (100, 0, 0),
    6: (1000, 0, 0),
}


@dataclass
class Offres:
    """Offres de plusieurs soirs (ou de plusieurs tirages), empilées sur le premier axe."""
    nuit: np.ndarray     # (n, 6, 4)
    mixte: np.ndarray    # (n, K, 6)
    duree: np.ndarray    # (n, K, 6), entiers
    mixte1: np.ndarray | None = None   # (n, K, 6) : équipe longue sans les joueurs de la lineup 1 de la nuit
    duree1: np.ndarray | None = None

    def __post_init__(self):
        if self.mixte1 is None:
            self.mixte1 = np.zeros_like(self.mixte)
        if self.duree1 is None:
            self.duree1 = np.ones_like(self.duree)

    def __len__(self) -> int:
        return len(self.nuit)

    @staticmethod
    def empiler(liste: list["Offres"]) -> "Offres":
        return Offres(*(np.concatenate([getattr(o, a) for o in liste]) for a in ("nuit", "mixte", "duree", "mixte1", "duree1")))


def recompenses(valeur_gemme: float, valeur_essence: float = 0.0) -> np.ndarray:
    """Récompense de chaque palier convertie en euros."""
    return np.array([e + g * valeur_gemme + s * valeur_essence for e, g, s in RECOMPENSES.values()], float)


def offre(par_palier: dict[int, list[dict]], mixtes: dict[int, dict[int, list[dict]]] | None = None,
          mixtes1: dict[int, dict[int, list[dict]]] | None = None) -> Offres:
    """Offre d'un soir à partir des lineups de modele.meilleures_lineups.

    `par_palier` : palier -> lineups résolues cette nuit ; `mixtes` : fenêtre -> palier -> lineups ;
    `mixtes1` : idem, sans les joueurs de la meilleure lineup de la nuit.
    """
    nuit = np.zeros((1, PALIERS, VIES))
    for palier, lineups in par_palier.items():
        for rang, lineup in enumerate(lineups[:VIES]):
            nuit[0, palier - 1, rang] = lineup["q"]
    mixte = np.zeros((1, K, PALIERS))
    duree = np.ones((1, K, PALIERS), int)
    for k, fenetre in enumerate(FENETRES):
        for palier, lineups in (mixtes or {}).get(fenetre, {}).items():
            if lineups:
                mixte[0, k, palier - 1] = lineups[0]["q"]
                duree[0, k, palier - 1] = lineups[0]["rang_dernier_soir"] + 1
    mixte1 = np.zeros((1, K, PALIERS))
    duree1 = np.ones((1, K, PALIERS), int)
    for k, fenetre in enumerate(FENETRES):
        for palier, lineups in (mixtes1 or {}).get(fenetre, {}).items():
            if lineups:
                mixte1[0, k, palier - 1] = lineups[0]["q"]
                duree1[0, k, palier - 1] = lineups[0]["rang_dernier_soir"] + 1
    return Offres(nuit, mixte, duree, mixte1, duree1)


def sans_mixte(nuit: np.ndarray) -> Offres:
    """Offres sans équipe sur plusieurs soirs (pour les tests et les comparaisons)."""
    nuit = np.asarray(nuit, float).reshape(-1, PALIERS, VIES)
    return Offres(nuit, np.zeros((len(nuit), K, PALIERS)), np.ones((len(nuit), K, PALIERS), int))


def decoter(offres: Offres, par_jour: float = modele.PROBA_ABSENCE_PAR_JOUR) -> Offres:
    """Les soirs à venir sont moins sûrs que ce soir : chacun des 5 joueurs peut être déclaré absent d'ici là."""
    facteurs = (1.0 - par_jour) ** (5 * np.arange(len(offres)))
    return Offres(offres.nuit * facteurs[:, None, None], offres.mixte * facteurs[:, None, None], offres.duree,
                  offres.mixte1 * facteurs[:, None, None], offres.duree1)


# --------------------------------------------------------------------------
# Valeur des actions
# --------------------------------------------------------------------------

def _succes(v_t: np.ndarray, r: np.ndarray) -> np.ndarray:
    """Valeur après un palier franchi : récompense, puis palier suivant avec 4 vies (ou retour au palier 1)."""
    return r + np.append(v_t[1:, VIES], v_t[0, VIES])


def _echec(v_suivant: np.ndarray) -> np.ndarray:
    """Valeur après n lineups perdues : [palier, vies, n]. Zéro vie ramène au palier 1 avec 4 vies."""
    b = np.full((PALIERS, VIES + 1, VIES + 1), -np.inf)
    for v in range(1, VIES + 1):
        for n in range(0, v + 1):
            b[:, v, n] = v_suivant[:, v - n] if v - n >= 1 else v_suivant[0, VIES]
    return b


def valeurs_des_actions(q: np.ndarray, v_suivant: np.ndarray, r: np.ndarray) -> np.ndarray:
    """Valeur de chaque nombre de lineups résolues cette nuit : [..., palier, vies, n], offres de forme (..., 6, 4)."""
    rate = np.concatenate([np.ones(q.shape[:-1] + (1,)), np.cumprod(1.0 - q, axis=-1)], axis=-1)   # (..., 6, 5)
    succes = _succes(v_suivant, r)[:, None, None]                                                   # (6, 1, 1)
    echec = _echec(v_suivant)                                                                       # (6, 5, 5)
    rate = rate[..., :, None, :]                                                                    # (..., 6, 1, 5)
    fini = np.isfinite(echec)
    return np.where(fini, (1.0 - rate) * succes + rate * np.where(fini, echec, 0.0), -np.inf)


def valeurs_mixtes(mixte: np.ndarray, duree: np.ndarray, v: np.ndarray, t: int, r: np.ndarray) -> np.ndarray:
    """Valeur d'une équipe sur plusieurs soirs engagée au soir t : [..., palier, vies, k].

    `mixte`, `duree` : formes (..., K, 6). Une équipe qui se résoudrait après la fin de l'édition est impossible.
    """
    nb_soirs = len(v) - 1
    sortie = np.full(mixte.shape[:-2] + (PALIERS, VIES + 1, K), -np.inf)
    for k in range(K):
        q, d = mixte[..., k, :], duree[..., k, :]
        for dd in np.unique(d):
            if dd < 2 or t + dd > nb_soirs:      # durée 1 : c'est une lineup de la nuit, déjà comptée
                continue
            v_t = v[t + dd]
            succes = _succes(v_t, r)                                                      # (6,)
            echec = np.concatenate([v_t[0:1, VIES:VIES + 1].repeat(PALIERS, 0), v_t[:, 1:VIES]], axis=1)   # vies 1..4
            valeur = q[..., :, None] * succes[:, None] + (1 - q[..., :, None]) * echec    # (..., 6, 4)
            garde = ((d == dd) & (q > 0))[..., :, None]
            sortie[..., :, 1:, k] = np.where(garde, valeur, sortie[..., :, 1:, k])
    return sortie


def valeurs_paralleles(nuit: np.ndarray, mixte1: np.ndarray, duree1: np.ndarray, v: np.ndarray, t: int,
                       r: np.ndarray) -> np.ndarray:
    """Valeur de « lineup 1 cette nuit + équipe longue sans ses joueurs » engagées au soir t : [..., palier, vies, k].

    Il faut 2 vies. La nuit passe : palier suivant demain (l'équipe longue s'annule sans coût). Sinon on attend
    le résultat de l'équipe longue, avec 2 vies de moins.
    """
    nb_soirs = len(v) - 1
    sortie = np.full(mixte1.shape[:-2] + (PALIERS, VIES + 1, K), -np.inf)
    q1 = nuit[..., :, 0]                                                            # (..., 6)
    succes_demain = _succes(v[t + 1], r)                                            # (6,)
    for k in range(K):
        qm, d = mixte1[..., k, :], duree1[..., k, :]
        for dd in np.unique(d):
            if dd < 2 or t + dd > nb_soirs:
                continue
            v_t = v[t + dd]
            succes = _succes(v_t, r)
            for vies in range(2, VIES + 1):
                echec = v_t[:, vies - 2] if vies - 2 >= 1 else np.full(PALIERS, v_t[0, VIES])
                apres_nuit = qm * succes + (1 - qm) * echec                         # (..., 6)
                valeur = q1 * succes_demain + (1 - q1) * apres_nuit
                garde = (d == dd) & (qm > 0) & (q1 > 0)
                sortie[..., :, vies, k] = np.where(garde, valeur, sortie[..., :, vies, k])
    return sortie


def calculer(connues: Offres, tirage: Offres, nb_soirs: int, r: np.ndarray) -> np.ndarray:
    """Valeur V[t][palier - 1][vies] au début du soir t (t = 0 : ce soir ; t = nb_soirs : édition finie, 0).

    `connues` : les prochains soirs, déjà décotés ; `tirage` : ce que les soirs offrent d'habitude à ce compte.
    """
    v = np.zeros((nb_soirs + 1, PALIERS, VIES + 1))
    for t in range(nb_soirs - 1, -1, -1):
        if t < len(connues):
            nuit = valeurs_des_actions(connues.nuit[t], v[t + 1], r).max(axis=-1)
            mixte = valeurs_mixtes(connues.mixte[t], connues.duree[t], v, t, r).max(axis=-1)
            par = valeurs_paralleles(connues.nuit[t], connues.mixte1[t], connues.duree1[t], v, t, r).max(axis=-1)
            v[t] = np.maximum(np.maximum(nuit, mixte), par)
        else:
            nuit = valeurs_des_actions(tirage.nuit, v[t + 1], r).max(axis=-1)
            mixte = valeurs_mixtes(tirage.mixte, tirage.duree, v, t, r).max(axis=-1)
            par = valeurs_paralleles(tirage.nuit, tirage.mixte1, tirage.duree1, v, t, r).max(axis=-1)
            v[t] = np.maximum(np.maximum(nuit, mixte), par).mean(axis=0)
        v[t][:, 0] = 0.0
    return v


# --------------------------------------------------------------------------
# Décision du soir et simulation
# --------------------------------------------------------------------------

def decision(connues: Offres, v: np.ndarray, r: np.ndarray, palier: int, vies: int) -> dict:
    """Décision de ce soir (t = 0) pour un état : type d'action, nombre de lineups, seuil de réserve, libellé."""
    q = connues.nuit[0]
    valeurs = valeurs_des_actions(q, v[1], r)[palier - 1, vies, :vies + 1]
    n = int(np.argmax(valeurs >= valeurs.max() - 1e-9))          # à égalité, le moins de lineups
    mixtes = valeurs_mixtes(connues.mixte[0], connues.duree[0], v, 0, r)[palier - 1, vies]
    k = int(np.argmax(mixtes))

    echec = v[1, palier - 1, vies - 1] if vies > 1 else v[1, 0, VIES]
    succes = _succes(v[1], r)[palier - 1]
    valeur_vie = v[1, palier - 1, vies] - echec
    seuil = float(np.clip(valeur_vie / (succes - echec), 0.0, 1.0)) if succes > echec else 1.0
    commun = {"seuil": seuil, "q1": float(q[palier - 1, 0]), "valeur_vie": float(valeur_vie),
              "valeur_nuit": float(valeurs.max()), "valeur_mixte": float(mixtes[k]) if np.isfinite(mixtes[k]) else None}

    par = valeurs_paralleles(connues.nuit[0], connues.mixte1[0], connues.duree1[0], v, 0, r)[palier - 1, vies]
    kp = int(np.argmax(par))
    if np.isfinite(par[kp]) and par[kp] > max(valeurs.max(), mixtes[k] if np.isfinite(mixtes[k]) else -np.inf) + 1e-9:
        q1 = float(q[palier - 1, 0])
        qm = float(connues.mixte1[0, kp, palier - 1])
        return {**commun, "type": "parallele", "n": 2, "libelle": "Nuit et plusieurs soirs en parallèle",
                "fenetre": FENETRES[kp], "duree": int(connues.duree1[0, kp, palier - 1]),
                "passe": 1 - (1 - q1) * (1 - qm), "valeur": float(par[kp])}
    if np.isfinite(mixtes[k]) and mixtes[k] > valeurs.max() + 1e-9:
        return {**commun, "type": "mixte", "n": 1, "libelle": "Équipe sur plusieurs soirs",
                "fenetre": FENETRES[k], "duree": int(connues.duree[0, k, palier - 1]),
                "passe": float(connues.mixte[0, k, palier - 1]), "valeur": float(mixtes[k])}

    passe = float(1.0 - np.prod(1.0 - q[palier - 1, :n]))
    if n == 0:
        libelle = "Attendre"
    elif passe < 0.5 and (valeur_vie <= 1e-9 or (n >= 2 and q[palier - 1, n - 1] < seuil)):
        # perdre une vie ne coûte rien, ou la dernière lineup engagée est sous le seuil de réserve :
        # sa chance de passer ne justifie pas de la jouer, le but est de redescendre
        libelle = "Brûler les vies"
    else:
        libelle = "Jouer"
    return {**commun, "type": "nuit", "n": n, "libelle": libelle, "passe": passe, "valeur": float(valeurs.max())}


def simuler(connues: Offres, tirage: Offres, nb_soirs: int, r: np.ndarray, v: np.ndarray,
            palier: int, vies: int, editions: int = 10_000, graine: int = 0) -> dict:
    """Joue `editions` fins d'édition avec la stratégie calculée, pour contrôler V et décrire ce qu'elle produit."""
    rng = np.random.default_rng(graine)
    k = np.full(editions, palier - 1)
    w = np.full(editions, vies)
    libre = np.zeros(editions, int)              # soir de la prochaine décision
    franchis = np.zeros((editions, PALIERS), int)
    mixtes_jouees = 0
    for t in range(nb_soirs):
        actifs = np.flatnonzero(libre == t)
        if not len(actifs):
            continue
        m = len(actifs)
        if t < len(connues):
            nuit = np.broadcast_to(connues.nuit[t], (m, PALIERS, VIES))
            mq = np.broadcast_to(connues.mixte[t], (m, K, PALIERS))
            md = np.broadcast_to(connues.duree[t], (m, K, PALIERS))
            mq1 = np.broadcast_to(connues.mixte1[t], (m, K, PALIERS))
            md1 = np.broadcast_to(connues.duree1[t], (m, K, PALIERS))
        else:
            i = rng.integers(0, len(tirage), m)
            nuit, mq, md = tirage.nuit[i], tirage.mixte[i], tirage.duree[i]
            mq1, md1 = tirage.mixte1[i], tirage.duree1[i]
        ka, wa, lignes = k[actifs], w[actifs], np.arange(m)
        vn = valeurs_des_actions(nuit, v[t + 1], r)[lignes, ka, wa]          # (m, 5)
        vm = valeurs_mixtes(mq, md, v, t, r)[lignes, ka, wa]                 # (m, K)
        vp = valeurs_paralleles(nuit, mq1, md1, v, t, r)[lignes, ka, wa]     # (m, K)
        n = np.argmax(vn >= vn.max(axis=1, keepdims=True) - 1e-9, axis=1)
        km = np.argmax(vm, axis=1)
        kp = np.argmax(vp, axis=1)
        mixte = vm[lignes, km] > vn.max(axis=1) + 1e-9
        parallele = vp[lignes, kp] > np.maximum(vn.max(axis=1), vm[lignes, km]) + 1e-9
        mixte &= ~parallele
        mixtes_jouees += int(mixte.sum() + parallele.sum())

        rate_nuit = np.concatenate([np.ones((m, 1)), np.cumprod(1.0 - nuit[lignes, ka], axis=1)], axis=1)[lignes, n]
        q_mixte = mq[lignes, km, ka]
        # Parallèle : la nuit d'abord (palier passé demain), sinon l'équipe longue à son terme
        q1 = nuit[lignes, ka, 0]
        q_par = mq1[lignes, kp, ka]
        nuit_passe = rng.random(m) < q1
        long_passe = rng.random(m) < q_par
        tirage_simple = rng.random(m)
        gagne = np.where(parallele, nuit_passe | long_passe,
                         tirage_simple >= np.where(mixte, 1.0 - q_mixte, rate_nuit))
        perdues = np.where(parallele, 2, np.where(mixte, 1, n))
        franchis[actifs[gagne], ka[gagne]] += 1
        perdu = ~gagne & (wa - perdues < 1)
        w[actifs] = np.where(gagne | perdu, VIES, wa - perdues)
        k[actifs] = np.where(gagne, (ka + 1) % PALIERS, np.where(perdu, 0, ka))
        duree_par = np.where(nuit_passe, 1, md1[lignes, kp, ka])
        libre[actifs] = t + np.where(parallele, duree_par, np.where(mixte, md[lignes, km, ka], 1))
    euros = sum(franchis[:, p - 1] * RECOMPENSES[p][0] for p in RECOMPENSES)
    gemmes = sum(franchis[:, p - 1] * RECOMPENSES[p][1] for p in RECOMPENSES)
    essences = sum(franchis[:, p - 1] * RECOMPENSES[p][2] for p in RECOMPENSES)
    gain = franchis @ r
    return {
        "gain": float(gain.mean()), "erreur_type": float(gain.std() / np.sqrt(editions)),
        "euros": float(euros.mean()), "gemmes": float(gemmes.mean()), "essences": float(essences.mean()),
        "tours": float(franchis[:, 3].mean()),
        "palier5": float((franchis[:, 4] > 0).mean()), "palier6": float((franchis[:, 5] > 0).mean()),
        "franchis": franchis.mean(axis=0).tolist(),
        "equipes_mixtes": mixtes_jouees / editions,
    }


# --------------------------------------------------------------------------
# Offres d'un soir, à partir des données
# --------------------------------------------------------------------------

def offres_du_soir(cartes: list[dict], joueurs: dict, matchs: list[dict], soirs: list[str], i: int,
                   apres: str, residus, par_jour: float = modele.PROBA_ABSENCE_PAR_JOUR,
                   avec_lineups: bool = False):
    """Offre du soir soirs[i] : lineups de la nuit et équipes sur 2 à 4 soirs (selon les soirs connus)."""
    from faisabilite import CIBLES
    cands, _ = modele.candidats_du_soir(cartes, joueurs, matchs, soirs[i], apres=apres)
    etoiles = modele.etoiles_max(soirs[i])         # budget du soir d'engagement (offres_passees : 16, le cas courant)
    nuit = {p: modele.meilleures_lineups(cands, cible, residus, etoiles=etoiles) for p, cible in CIBLES.items()}
    mixtes, mixtes1 = {}, {}
    for fenetre in FENETRES:
        if i + fenetre > len(soirs):
            break
        fen, _ = modele.candidats_fenetre(cartes, joueurs, matchs, soirs[i:i + fenetre], apres=apres, par_jour=par_jour)
        mixtes[fenetre] = {p: modele.meilleures_lineups(fen, cible, residus, nombre=1, etoiles=etoiles) for p, cible in CIBLES.items()}
        mixtes1[fenetre] = {}
        for p, cible in CIBLES.items():
            pris = {c["joueur"] for c in nuit[p][0]["cartes"]} if nuit[p] else set()
            mixtes1[fenetre][p] = modele.meilleures_lineups([c for c in fen if c["joueur"] not in pris], cible, residus, nombre=1,
                                                            etoiles=etoiles)
    o = offre(nuit, mixtes, mixtes1)
    return (o, nuit, mixtes, cands) if avec_lineups else o


SOIRS_PASSES_MAX = 12   # soirs déjà joués rejoués : les plus récents seulement (coût qui grandirait chaque jour, galerie et formes changent)


def offres_passees(cartes: list[dict], joueurs: dict, historique_lignes: list[dict], scores15: dict,
                   par_jour: float = modele.PROBA_ABSENCE_PAR_JOUR, soirs_max: int = SOIRS_PASSES_MAX) -> Offres:
    """Ce que chaque soir déjà joué aurait offert à cette galerie, équipes sur plusieurs soirs comprises.

    La banque d'écarts exclut les soirs rejoués. Les blessures de l'époque sont inconnues et ignorées :
    la projection d'avant-match fait foi ; le risque d'absence des soirs suivants est appliqué.
    """
    from collections import defaultdict
    par_match, dates = defaultdict(dict), {}
    for l in historique_lignes:
        par_match[l["match"]][l["joueur"]] = l["projection"]
        dates[l["match"]] = l["date"]
    matchs = [{"id": m, "date": dates[m], "domicile": "", "exterieur": "", "projections": p}
              for m, p in par_match.items()]
    sans_blessure = {s: {**j, "blessures": []} for s, j in joueurs.items()}
    soirs = sorted({modele.soir_de(d) for d in dates.values()})
    liste = []
    for i, soir in enumerate(soirs):
        if i < len(soirs) - soirs_max:
            continue
        vus = set(soirs[i:i + max(FENETRES)])
        residus = modele.banque_residus([l for l in historique_lignes if modele.soir_de(l["date"]) not in vus], scores15)
        liste.append(offres_du_soir(cartes, sans_blessure, matchs, soirs, i, soir + "T11:00:00Z", residus, par_jour))
    return Offres.empiler(liste)
