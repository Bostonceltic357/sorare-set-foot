"""Tests hors réseau de compos.py."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import compos as cp  # noqa: E402

PAGE = """<div class="lineup__box"> <div class="lineup__matchup">
 <div class="lineup__mteam is-home"> Chelsea <span class="lineup__wl"></span> </div>
 <div class="lineup__mteam is-visit"> Liverpool <span class="lineup__wl"></span> </div> </div>
 <ul class="lineup__list is-home"> <li class="lineup__status is-expected">Predicted Lineup </li>
 <li class="lineup__player"><div class="lineup__pos ">GK</div> <a title="Robert S&aacute;nchez" href="/x">R. Sanchez</a></li>
 <li class="lineup__player"><div class="lineup__pos ">FW</div> <a title="Cole Palmer" href="/x">Cole Palmer</a></li>
 <li class="lineup__title is-middle">Injuries</li>
 <li class="lineup__player"><div class="lineup__pos ">D</div> <a title="Levi Colwill" href="/x">L. Colwill</a> <span class="lineup__inj">OUT</span></li>
 </ul>
 <ul class="lineup__list is-visit"> <li class="lineup__status is-confirmed">Confirmed Lineup </li>
 <li class="lineup__player"><div class="lineup__pos ">FW</div> <a title="Mohamed Salah" href="/x">M. Salah</a></li>
 </ul> </div>"""


def test_analyser_rotowire():
    m = cp.analyser_rotowire(PAGE)[0]
    assert (m["nom_dom"], m["nom_ext"]) == ("Chelsea", "Liverpool")
    assert m["dom"]["onze"] == ["Robert Sánchez", "Cole Palmer"] and m["dom"]["blesses"] == [("Levi Colwill", "OUT")]
    assert m["dom"]["statut"] == "is-expected" and m["ext"]["statut"] == "is-confirmed"


def test_rapprocher_joueur_et_surnom():
    eff = ["robert-lynch-sanchez", "cole-palmer", "pedro-gonzalez-lopez", "pedro-porro-sauceda"]
    assert cp.rapprocher_joueur("Robert Sanchez", eff) == "robert-lynch-sanchez"
    assert cp.rapprocher_joueur("Cole Palmer", eff) == "cole-palmer"
    noms = {"pedro-gonzalez-lopez": ["Pedri", "Pedro", "González López", "Pedri"]}
    assert cp.rapprocher_joueur("Pedri", eff, noms) == "pedro-gonzalez-lopez"
    assert cp.rapprocher_joueur("Pedro", eff) is None                 # ambigu : on ne devine pas


def test_rapprocher_match():
    g = [{"id": "1", "dom": "fc-augsburg-augsburg", "ext": "koln-koln"}, {"id": "2", "dom": "chelsea-london", "ext": "liverpool-liverpool"}]
    assert cp.rapprocher_match({"nom_dom": "Chelsea", "nom_ext": "Liverpool"}, g, {})["id"] == "2"
    assert cp.rapprocher_match({"nom_dom": "FC Augsburg", "nom_ext": "1. FC Köln"}, g, {})["id"] == "1"


def test_combiner():
    modele = (0.6, 0.4)
    assert cp.combiner(modele, "titulaire", None)[:2] == (1.0, 0.0)
    assert cp.combiner(modele, "absent", {"dans_onze": True, "blessure": None, "statut": "is-expected"})[:2] == (0.0, 0.0)
    assert cp.combiner(modele, None, {"dans_onze": False, "blessure": "OUT", "statut": "is-expected"})[:2] == (0.0, 0.0)
    assert cp.combiner(modele, None, {"dans_onze": True, "blessure": None, "statut": "is-expected"})[0] == cp.P_TIT_PROBABLE
    assert cp.combiner(modele, None, None)[:2] == modele
    assert cp.combiner((0.95, 0.4), None, {"dans_onze": True, "blessure": None, "statut": "is-expected"})[0] == 0.95
    hors = {"dans_onze": False, "blessure": None, "statut": "is-expected"}
    assert cp.combiner(modele, None, hors, loin=True)[:2] == modele          # onze lointain : ébauche ignorée
    assert cp.combiner(modele, None, dict(hors, blessure="OUT"), loin=True)[:2] == (0.0, 0.0)
