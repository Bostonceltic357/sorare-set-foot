"""Tests hors réseau de historique.py, sur un match inventé écrit au format brut."""

import argparse
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import historique as h  # noqa: E402


def ligne(stat, cat, valeur, poids):
    return {"stat": stat, "category": cat, "statValue": valeur, "points": poids, "totalScore": valeur * poids}


def joueur(slug, equipe, minutes, titulaire, niveau, lignes_aa, score, buts=0):
    lignes = [{"stat": "level_score", "category": "GENERAL", "statValue": 0, "points": 0, "totalScore": niveau}]
    lignes += [ligne("goals", "POSITIVE_DECISIVE_STAT", buts, 0)] + lignes_aa if minutes else []
    aa = sum(l["totalScore"] for l in lignes_aa) if minutes else 0
    stats = {"scoreStatus": "FINAL", "scoringVersion": 7, "projectedScore": 40.0, "footballPlayer": {"slug": slug},
             "footballPlayerGameStats": {"minsPlayed": minutes, "gameStarted": 1 if titulaire else None,
                                         "formationPlace": 9 if titulaire else None,
                                         "fieldStatus": "ON_FIELD" if minutes else "ON_BENCH",
                                         "anyTeam": {"slug": equipe}}}
    detail = {"score": score, "allAroundScore": aa, "positionTyped": "Forward", "footballPlayer": {"slug": slug},
              "detailedScore": lignes if minutes else []}
    return stats, detail


def brut_invente():
    joueurs = [
        # buteur avec AA négatif : le score reste au niveau 55 (un AA négatif ne retire rien à un décisif)
        joueur("buteur", "club-a", 90, True, 55, [ligne("fouls", "GENERAL", 4, -1.0)], 55.0, buts=1),
        # remplaçant entré en jeu : part à 35 comme un titulaire
        joueur("remplacant", "club-b", 20, False, 35, [ligne("accurate_pass", "PASSING", 10, 0.08)], 35.8),
        # resté sur le banc
        joueur("banc", "club-b", 0, False, 0, [], 0.0),
    ]
    return {"id": "uuid-1", "extrait_le": "2024-01-10T12:00:00Z", "ligue": "ligue-1-fr", "saison": 2023,
            "meta": {"date": "2024-01-07T20:00:00Z", "statusTyped": "played", "coverageStatus": "FULL",
                     "lowCoverage": False, "homeGoals": 1, "awayGoals": 0, "homeTeam": {"slug": "club-a"},
                     "awayTeam": {"slug": "club-b"}, "homeFormation": {"startingLineupAvailable": True},
                     "awayFormation": {"startingLineupAvailable": True}, "homeStats": {}, "awayStats": {}},
            "stats": [s for s, _ in joueurs], "detail": [d for _, d in joueurs]}


def test_score_attendu():
    assert h.score_attendu(55, -4) == 55          # décisif : AA négatif ignoré
    assert h.score_attendu(35, -40) == 0          # borné à 0
    assert h.score_attendu(80, 30) == 100         # borné à 100
    assert h.score_attendu(35, 0.8) == 35.8


def test_analyser():
    match, apps = h.analyser(brut_invente())
    assert match["dom"] == "club-a" and match["compo_ext"] == 1 and match["cote_v_dom"] is None
    a = {x["joueur"]: x for x in apps}
    assert a["buteur"]["cote"] == "dom" and a["buteur"]["recalcul_ok"] == 1 and a["buteur"]["niveau"] == 55
    assert a["buteur"]["valeurs"] == {"goals": 1, "fouls": 4}
    assert a["remplacant"]["titulaire"] == 0 and a["remplacant"]["recalcul_ok"] == 1
    assert a["banc"]["minutes"] == 0 and a["banc"]["recalcul_ok"] is None


def test_ordre_saisons():
    assert h.ordre_saisons({2023, 2024, 2025, 2026}, 2026) == [2026, 2025, 2024, 2023]


def test_construire(tmp_path):
    brut, sortie = tmp_path / "brut", tmp_path / "historique"
    h.ecrire_atomique(h.chemin_brut(str(brut), 2023, "ligue-1-fr", "uuid-1"), brut_invente())
    assert h.construire(argparse.Namespace(brut=str(brut), sortie=str(sortie))) == 0
    db = sqlite3.connect(sortie / "historique.sqlite")
    assert db.execute("SELECT count(*) FROM apparitions").fetchone()[0] == 3
    assert db.execute("SELECT s_fouls FROM apparitions WHERE joueur = 'buteur'").fetchone()[0] == 4
    assert db.execute("SELECT count(*) FROM bareme").fetchone()[0] == 3
    rapport = (sortie / "rapport_etape2.md").read_text(encoding="utf-8")
    assert "1 / 2" in rapport and "ligue-1-fr 2023-24 : club-b – club-a" in rapport
    assert "aucun, sur tout l'historique" in rapport


def test_categories_par_poste():
    brut = brut_invente()
    for d in brut["detail"]:
        for l in d["detailedScore"]:
            l.pop("category")
    # le buteur a aussi un clean sheet à 10 points, qui compte dans son AA (comme pour un défenseur)
    buteur = next(d for d in brut["detail"] if d["footballPlayer"]["slug"] == "buteur")
    buteur["detailedScore"].append(ligne("clean_sheet_60", None, 1, 10.0))
    buteur["allAroundScore"] += 10
    gardien = {"Forward": {"goals": "POSITIVE_DECISIVE_STAT", "clean_sheet_60": "POSITIVE_DECISIVE_STAT",
                           "fouls": "GENERAL"}}
    defenseur = {"Forward": {"goals": "POSITIVE_DECISIVE_STAT", "clean_sheet_60": "DEFENDING", "fouls": "GENERAL"}}
    assert {x["joueur"]: x for x in h.analyser(brut, gardien)[1]}["buteur"]["aa_ok"] == 0
    assert {x["joueur"]: x for x in h.analyser(brut, defenseur)[1]}["buteur"]["aa_ok"] == 1


def test_filtrer_coupes():
    g = lambda i, date, d, e: {"id": i, "date": date, "statusTyped": "played", "homeTeam": {"slug": d},
                                "awayTeam": {"slug": e}}
    liste = {"ligue-1-fr": [g("a", "2024-09-01T18:00:00Z", "psg", "lens")],
             "uefa-champions-league": [g("b", "2024-10-01T19:00:00Z", "psv", "psg"),     # club de L1 : gardé
                                       g("c", "2024-10-01T19:00:00Z", "psv", "celtic"),  # aucun : écarté
                                       g("d", "2025-10-01T19:00:00Z", "lens", "psv"),    # lens absent en 2025 : écarté
                                       {"id": "e", "date": "2024-07-10T19:00:00Z", "statusTyped": "played",
                                        "homeTeam": None, "awayTeam": {"slug": "psv"}}]}  # équipe manquante
    out = h.filtrer_coupes(liste)
    assert [x["id"] for x in out["uefa-champions-league"]] == ["b"]
    assert out["uefa-europa-league"] == []
