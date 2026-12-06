"""Données de l'onglet Foot : plateau lu dans Sorare et heures de relance."""

from datetime import datetime, timezone

import page_foot as pf


def etape(niveau, etat, restantes=4, en_jeu=0):
    return {"level": niveau, "target": 260 + 40 * niveau, "state": etat, "remainingLineupsCount": restantes,
            "maxLineupsCount": 4, "pendingLineupsCount": en_jeu, "lockedLineupsCount": 0}


def test_palier_et_vies_lus_dans_le_plateau():
    t = [etape(0, "CLAIMED", 2), etape(1, "LINEUP_SET", 2, 1), etape(2, "LOCKED")]
    assert pf.palier_en_cours(t) == (2, 2)
    assert pf.engagees(t) == 1


def test_palier_echoue_repart_du_premier():
    t = [etape(0, "CLAIMED"), etape(1, "FAILED", 0), etape(2, "LOCKED")]
    assert pf.palier_en_cours(t) == (1, 4)
    assert pf.engagees(t) == 0


def test_aucune_vie_libre():
    t = [etape(0, "CLAIMED"), etape(4, "LINEUP_SET", 0, 1)]
    assert pf.palier_en_cours(t) == (5, 0)


def test_jour_a_paris():
    assert pf.jour_paris("2026-12-08T23:30:00Z") == "2026-12-09"
    assert pf.jour_paris("2026-12-08T20:00:00Z") == "2026-12-08"


def test_veilles_avant_les_equipes_et_les_creneaux():
    maintenant = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)
    c = {"plan": {"equipes": [{"premier_match": "2026-12-09T17:45:00Z"}]},
         "equipes": [{"etat": "en_attente", "cartes": [{"date": "2026-12-10T20:00:00Z"}, {"date": None}]},
                     {"etat": "en_cours", "cartes": [{"date": "2026-12-08T20:00:00Z"}]}]}
    v = pf.heures_de_veille(c, ["2026-12-08T08:00:00Z", "2026-12-08T17:45:00Z"], maintenant, 45)
    assert v == ["2026-12-08T17:00:00Z", "2026-12-09T17:00:00Z", "2026-12-10T19:15:00Z"]
