"""Tests hors réseau de moteur.py."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import moteur as mo  # noqa: E402


def _cand(nom, poste, moyenne, bonus=0.0, ecart=0.0, n=2000, graine=0):
    rng = np.random.default_rng(graine)
    t = np.clip(moyenne + ecart * rng.standard_normal(2 * n), 0, 100)
    return mo.Candidat(nom, nom, (poste,), bonus, t[:n], t[n:])


def test_equipe_valide_et_capitaine():
    cands = [_cand("g1", "Goalkeeper", 50), _cand("g2", "Goalkeeper", 70),
             _cand("d1", "Defender", 60), _cand("d2", "Defender", 40),
             _cand("m1", "Midfielder", 55), _cand("f1", "Forward", 80), _cand("f2", "Forward", 30)]
    e = mo.construire(cands, 250)
    noms = [c.joueur for c in e["cartes"]]
    assert sorted(noms) == ["d1", "d2", "f1", "g2", "m1"]          # un seul gardien, le meilleur de chaque poste
    assert e["cartes"][e["capitaine"]].joueur == "f1"               # le capitaine est le plus fort
    # 70 + 60 + 55 + 80 + 40 + 0,5 × 80 = 345
    assert abs(e["moyenne"] - 345) < 1e-6 and e["q"] == 1.0


def test_bonus_et_capitaine_s_additionnent():
    cands = [_cand("g", "Goalkeeper", 50), _cand("d", "Defender", 50), _cand("d2", "Defender", 50),
             _cand("m", "Midfielder", 50), _cand("f", "Forward", 100, bonus=0.3)]
    e = mo.construire(cands, 100)
    assert abs(e["moyenne"] - (4 * 50 + 100 * (1 + 0.3 + 0.5))) < 1e-6


def test_cible_haute_prefere_le_plafond():
    # deux attaquants de même moyenne : à cible haute, le plus irrégulier donne plus de chances
    base = [_cand("g", "Goalkeeper", 60), _cand("d", "Defender", 60), _cand("d2", "Defender", 60),
            _cand("m", "Midfielder", 60)]
    regulier = _cand("regulier", "Forward", 50, ecart=2, graine=1)
    irregulier = _cand("irregulier", "Forward", 50, ecart=30, graine=2)
    e = mo.construire(base + [regulier, irregulier], 370)
    assert "irregulier" in [c.joueur for c in e["cartes"]]


def test_marge_relève_la_cible(monkeypatch):
    # total fixe de 345 : passe à 340, plus à 340 si la marge ajoute 10 points
    cands = [_cand("g", "Goalkeeper", 70), _cand("d1", "Defender", 60), _cand("d2", "Defender", 40),
             _cand("m1", "Midfielder", 55), _cand("f1", "Forward", 80)]
    monkeypatch.setattr(mo, "MARGE", (0.0, 0.0))
    assert mo.construire(cands, 340)["q"] == 1.0
    monkeypatch.setattr(mo, "MARGE", (10.0, 0.0))
    assert mo.construire(cands, 340)["q"] == 0.0
    monkeypatch.setattr(mo, "MARGE", (2.0, 0.1))
    assert abs(mo.marge(440) - 10.0) < 1e-9 and abs(mo.marge(260) + 8.0) < 1e-9


def test_departs_multiples_jamais_moins_bien_sur_a():
    # les départs aléatoires s'ajoutent aux deux départs habituels : la note sur les tirages a ne peut que monter
    cands = [_cand("g%d" % i, "Goalkeeper", 45 + 3 * i, ecart=15, graine=i) for i in range(4)] + \
            [_cand("%s%d" % (p[0], i), p, 45 + 2 * i, ecart=5 + 6 * i, graine=20 + 7 * k + i)
             for k, p in enumerate(("Defender", "Midfielder", "Forward")) for i in range(6)]
    note = lambda e: float((mo._total(e["cartes"], e["capitaine"]) >= 330).mean())
    a = mo.construire(cands, 330)
    b = mo.construire(cands, 330, departs=12, graine=1)
    assert note(b) >= note(a)
    assert len({c.joueur for c in b["cartes"]}) == 5


def test_plusieurs_sans_joueur_commun():
    cands = [_cand("g%d" % i, "Goalkeeper", 50 + i, graine=i) for i in range(3)] + \
            [_cand("%s%d" % (p[0], i), p, 50 + i, graine=10 + i) for p in ("Defender", "Midfielder", "Forward")
             for i in range(4)]
    lst = mo.plusieurs(cands, 260, 4)
    assert len(lst) == 3                                            # 3 gardiens : 3 équipes au plus
    joueurs = [c.joueur for e in lst for c in e["cartes"]]
    assert len(joueurs) == len(set(joueurs)) == 15


def test_decision_derniere_vie_et_palier_1():
    r = mo.recompenses()
    nuit = np.zeros((1, mo.PALIERS, mo.VIES))
    nuit[0, :, :] = 0.3
    o = mo.Offres(nuit, np.zeros((1, mo.K, mo.PALIERS)), np.ones((1, mo.K, mo.PALIERS), int))
    v = mo.calculer(o, o, 20, r)
    # au palier 1, perdre des vies ne coûte rien : on joue toutes les équipes
    assert mo.decision(o, v, r, 1, 4)["n"] == 4
    # au palier 6 (1000 €), avec une chance de 30 % chaque jour, on joue
    assert mo.decision(o, v, r, 6, 4)["n"] >= 1
