"""Tests hors réseau de rythmes.py."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rythmes as ry  # noqa: E402


def test_retrecissement():
    prior = np.array([1.0])                       # 1 action par 90 min au poste
    r = ry.Rythme(1, demi_vie=1e9)
    assert r.par90(prior, 450)[0] == 1.0          # sans historique : le rythme du poste
    r.ajouter(np.array([1.0]), 20)                # 1 action en 20 minutes (4,5 par 90)
    assert 1.0 < r.par90(prior, 450)[0] < 1.2     # rétréci, loin de 4,5
    for _ in range(50):
        r.ajouter(np.array([4.5]), 90)
    assert r.par90(prior, 450)[0] > 4.0           # avec beaucoup de matchs, le rythme du joueur l'emporte


def test_decroissance():
    r = ry.Rythme(1, demi_vie=1)
    r.ajouter(np.array([0.0]), 90)
    r.ajouter(np.array([9.0]), 90)                # le match récent pèse deux fois plus
    assert abs(r.par90(np.array([0.0]), 0)[0] - 6.0) < 1e-9
