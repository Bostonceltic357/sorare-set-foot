"""Tests hors réseau de minutes.py."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import minutes as mn  # noqa: E402


def test_ajuster_retrouve_le_sens():
    rng = np.random.default_rng(0)
    x = rng.normal(size=2000)
    X = np.column_stack([np.ones_like(x), x])
    y = (rng.random(2000) < mn.sigmoide(0.5 + 2 * x)).astype(float)
    w = mn.ajuster(X, y, l2=0.0)
    assert abs(w[0] - 0.5) < 0.2 and abs(w[1] - 2) < 0.3


def test_recaler_a_onze():
    p = np.array([0.9] * 14 + [0.5] * 6)
    out = mn.recaler_a_onze(p, ["a"] * 20)
    assert abs(out.sum() - 11) < 1e-6 and np.all(np.diff(out[:14]) == 0) and out[0] > out[-1]


def test_aucune_fuite():
    # deux matchs d'une équipe : au 1er match, le joueur n'a aucun historique, même s'il est titulaire ce jour-là
    lignes = [("m1", "2024-08-10T15:00:00Z", 2024, "ligue-1-fr", "psg", "dom", "j", "Forward", 1, 90, "ON_FIELD"),
              ("m2", "2024-08-17T15:00:00Z", 2024, "ligue-1-fr", "psg", "ext", "j", "Forward", 0, 0, "ON_BENCH")]
    ex = {e["match"]: e for e in mn.construire_exemples(lignes)}
    assert ex["m1"]["x"][1] == 0.0 and ex["m1"]["titulaire"] == 1
    assert ex["m2"]["x"][1] == 1.0 and ex["m2"]["titulaire"] == 0 and ex["m2"]["x"][11] == 1.0


def test_indicateurs_de_coupe():
    # ligue samedi, coupe mardi, ligue vendredi : le 1er match précède une coupe, le 3e la suit
    lignes = [("m1", "2024-10-19T15:00:00Z", 2024, "ligue-1-fr", "psg", "dom", "j", "Forward", 1, 90, "ON_FIELD"),
              ("m2", "2024-10-22T19:00:00Z", 2024, "uefa-champions-league", "psg", "ext", "j", "Forward", 0, 90, "ON_FIELD"),
              ("m3", "2024-10-25T19:00:00Z", 2024, "ligue-1-fr", "psg", "dom", "j", "Forward", 0, 0, "ON_BENCH")]
    ex = {e["match"]: dict(zip(mn.NOMS, e["x"])) for e in mn.construire_exemples(lignes)}
    assert ex["m1"]["avant_coupe"] == 1.0 and ex["m1"]["minutes_coupe_recente"] == 0.0 and ex["m1"]["coupe"] == 0.0
    assert ex["m2"]["coupe"] == 1.0 and ex["m2"]["avant_coupe"] == 0.0
    assert ex["m3"]["minutes_coupe_recente"] == 1.0 and ex["m3"]["avant_coupe"] == 0.0
    # au 3e match (championnat), l'historique ne compte que le championnat : titulaire au dernier match de ligue
    assert ex["m3"]["titulaire_dernier"] == 1.0 and ex["m3"]["part_tit_3"] == 1.0
