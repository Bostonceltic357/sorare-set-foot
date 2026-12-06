"""Passage automatique : identifiants hors des fichiers, équipes posées venues de la page, heures de veille."""

from datetime import datetime, timezone

import assistant_jour as aj
import passage


def test_identifiants_ordre_et_repli(monkeypatch):
    comptes = [{"alias": "A"}, {"alias": "B"}, {"alias": "C"}]
    monkeypatch.setenv("SORARE_SLUGS", "x, ,z")
    monkeypatch.setenv("SORARE_COMPTE_2", "y")
    assert passage.identifiants(comptes, []) == {"A": "x", "B": "y", "C": "z"}


def test_posee_depuis_la_page():
    p = aj.posee_de({"id": "a1", "acquis": 12.5, "joueurs": [{"joueur": "kim", "bonus": 0.1, "capitaine": True},
                                                            {"joueur": "bischof", "bonus": 0.0, "capitaine": False}]}, [], {})
    assert p["id"] == "a1" and p["acquis"] == 12.5
    assert p["texte"] == "kim*, bischof"
    assert p["joueurs"][0]["bonus_possibles"] == [0.1]


def test_heures_de_veille():
    r = {"decision": {"equipes": [{"debut": "2026-12-08T20:00:00Z"}]},
         "compos": [{"debut": "2026-12-08T20:00:00Z"}, {"debut": "2026-12-06T10:00:00Z"}, {"debut": "2026-12-12T15:00:00Z"}]}
    maintenant = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    # avant le premier match de chaque équipe à venir ; un match déjà commencé est ignoré
    assert passage.heures_de_veille(r, maintenant, 45) == ["2026-12-08T19:15:00Z", "2026-12-12T14:15:00Z"]
