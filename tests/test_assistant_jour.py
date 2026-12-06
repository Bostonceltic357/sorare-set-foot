"""Tests hors réseau de assistant_jour.py."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import assistant_jour as aj  # noqa: E402


def test_au_premier_creneau():
    risque, tit = np.array([0.0, 60.0], np.float32), np.array([50.0, 60.0], np.float32)
    joueur = lambda p: {"p_tit": p, "tirages": risque, "tirages_tit": tit}
    proj = {"a": {"date": "J1", "joueurs": {"x": joueur(0.9), "y": joueur(0.5)}},
            "b": {"date": "J2", "joueurs": {"z": joueur(0.9)}}}
    vue = aj.au_premier_creneau(proj, "J1", 0.85)
    assert vue["a"]["joueurs"]["x"]["tirages"] is tit          # retenu, premier créneau : compté titulaire
    assert vue["a"]["joueurs"]["y"]["tirages"] is risque       # pas retenu : inchangé
    assert vue["b"]["joueurs"]["z"]["tirages"] is risque       # match suivant : garde son risque
    assert proj["a"]["joueurs"]["x"]["tirages"] is risque      # projections d'origine intactes
