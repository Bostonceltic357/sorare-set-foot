"""Tests hors réseau de simulation.py."""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import simulation as sm  # noqa: E402


def test_niveaux_et_score():
    assert list(sm.niveau(np.array([-3, -1, 0, 1, 2, 6]))) == [5, 15, 35, 60, 70, 100]
    # Bellingham contre l'AEK : niveau 60 + AA 31,7 = 91,7 ; Mbappé contre Metz : 70 + 22,5 = 92,5
    assert abs(sm.score_final(np.array([60.0]), np.array([31.7]))[0] - 91.7) < 1e-9
    assert sm.score_final(np.array([60.0]), np.array([-8.0]))[0] == 60      # AA négatif : rien de retiré au décisif
    assert sm.score_final(np.array([35.0]), np.array([-8.0]))[0] == 27
    assert sm.score_final(np.array([60.0]), np.array([40.2]))[0] == 100     # plafonné


def test_lambda_retrouve():
    t = sm.TableLambda()
    lh, la = 1.8, 0.9
    k = np.arange(12)
    ph = np.exp(-lh) * lh ** k / np.array([math.factorial(i) for i in k])
    pa = np.exp(-la) * la ** k / np.array([math.factorial(i) for i in k])
    j = np.outer(ph, pa)
    i1, i2 = np.meshgrid(k, k, indexing="ij")
    p = [(j * (i1 > i2)).sum(), (j * (i1 == i2)).sum(), (j * (i1 < i2)).sum(), (j * (i1 + i2 > 2)).sum()]
    rh, ra = t.resoudre(*p)
    assert abs(rh - lh) < 0.05 and abs(ra - la) < 0.05


def test_clean_sheet_gardien():
    # équipe qui n'encaisse jamais (λ contre ≈ 0) : le gardien resté 90 min est au niveau 60 au minimum
    gardien = {"minutes": 90, "poste": "Goalkeeper", "attaque_equipe": 1.5, "buts90": 0.0, "passes90": 0.0,
               "pos90": 0.0, "neg90": 0.0, "attendu": 0.0, "facteur_adv": 1.0, "cote": "dom", "p_v": 0.5}
    coef = {"Goalkeeper": np.zeros(4)}
    scen = {"Goalkeeper": np.zeros(2)}
    res = {"Goalkeeper": np.zeros(10)}
    s = sm.simuler_equipe([gardien], 1.5, 1e-9, coef, scen, res, {"Goalkeeper": 0.0}, {"Goalkeeper": -5.0},
                          0.7, 500, np.random.default_rng(0))
    assert s.min() >= 60
