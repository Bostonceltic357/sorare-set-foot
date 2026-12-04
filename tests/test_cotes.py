"""Tests hors réseau de cotes.py."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cotes as c  # noqa: E402


def test_probas_sans_marge():
    src, p = c.probas({"PSCH": "2.0", "PSCD": "4.0", "PSCA": "4.0"}, c.SOURCES_1X2["cloture"])
    assert src == "PS" and abs(sum(p) - 1) < 1e-9 and abs(p[0] - 0.5) < 1e-9
    # Pinnacle manquant : on passe à la moyenne du marché
    src, p = c.probas({"PSCH": "", "AvgCH": "1.5", "AvgCD": "4.0", "AvgCA": "6.0"}, c.SOURCES_1X2["cloture"])
    assert src == "Avg" and p[0] > p[2]
    assert c.probas({}, c.SOURCES_1X2["avant"]) == (None, None)


def test_dates():
    assert c.date_ligne({"Date": "16/08/2024"}).day == 16
    assert c.date_ligne({"Date": "16/08/24"}).year == 2024


def ligne(date, dom, ext, bd, be):
    return {"Date": date, "HomeTeam": dom, "AwayTeam": ext, "FTHG": str(bd), "FTAG": str(be)}


def test_rapprocher_apprend_les_noms():
    matchs = [("m1", "2024-08-16T19:00:00Z", "man-utd", "fulham", 1, 0),
              ("m2", "2024-08-17T14:00:00Z", "arsenal", "wolves", 2, 0),
              ("m3", "2024-08-17T14:00:00Z", "everton", "brighton", 0, 3),
              # même jour et même score que m4 : le score seul ne suffit pas, les noms appris tranchent
              ("m4", "2024-08-24T14:00:00Z", "fulham", "arsenal", 1, 1),
              ("m5", "2024-08-24T14:00:00Z", "wolves", "man-utd", 1, 1),
              ("m6", "2024-08-31T14:00:00Z", "brighton", "everton", 2, 2)]
    lignes = [ligne("16/08/2024", "Man United", "Fulham", 1, 0), ligne("17/08/2024", "Arsenal", "Wolves", 2, 0),
              ligne("17/08/2024", "Everton", "Brighton", 0, 3), ligne("24/08/2024", "Fulham", "Arsenal", 1, 1),
              ligne("24/08/2024", "Wolves", "Man United", 1, 1),
              # décalé d'un jour (fuseau) : retrouvé quand même
              ligne("01/09/2024", "Brighton", "Everton", 2, 2),
              ligne("07/09/2024", "Arsenal", "Inconnu", 0, 0)]
    associes, noms, orphelins = c.rapprocher_ligue(lignes, matchs)
    assert noms["Man United"] == "man-utd" and noms["Wolves"] == "wolves"
    assert associes == {0: "m1", 1: "m2", 2: "m3", 3: "m4", 4: "m5", 5: "m6"}
    assert [o["AwayTeam"] for o in orphelins] == ["Inconnu"]
