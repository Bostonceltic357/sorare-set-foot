"""Passage automatique : identifiants hors des fichiers, équipes posées venues de la page (heures de veille : test_page_foot.py)."""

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

