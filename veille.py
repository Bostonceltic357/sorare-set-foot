"""Veille de dernière minute : une vérification des absences 30 min avant le premier match de chaque équipe.

Une équipe Hot Streak se fige au premier match d'un de ses joueurs : c'est la dernière heure pour la modifier.
Les absences définitives tombent souvent 30 à 60 min avant le match. À chaque passage, on note pour chaque compte
l'heure de veille de chaque équipe qui peut encore changer :
  - les équipes saisies en attente (aucun match commencé) ;
  - les équipes proposées pour la nuit (pas encore engagées).
Le robot Cloudflare (worker/veille.js) lit ces heures et relance le calcul du compte au bon moment.
Le fichier ne contient que des alias de compte et des heures.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

RACINE = os.path.dirname(os.path.abspath(__file__))
CHEMIN = os.path.join(RACINE, "donnees", "veilles.json")
AVANT_MINUTES = 30            # vérification 30 min avant le premier match de l'équipe
REGROUPEMENT_MINUTES = 10     # deux équipes qui commencent à moins de 10 min d'écart : une seule veille


def _lire(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _ecrire(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def premier_match(cartes: list[dict]) -> str | None:
    dates = [c["date"] for c in cartes if c.get("date")]
    return min(dates) if dates else None


def heures(compte: dict, lu_le: str) -> list[dict]:
    """Veilles à venir d'un compte : [{"a": heure de veille, "match": premier match, "equipe": noms}], triées."""
    vues = []
    for e in compte.get("equipes") or []:
        if e.get("etat") == "en_attente":
            vues.append((premier_match(e["cartes"]), e["cartes"]))
    for e in (compte.get("plan") or {}).get("equipes") or []:
        if e.get("ce_soir"):
            vues.append((premier_match(e["cartes"]), e["cartes"]))
    maintenant = _lire(lu_le)
    sortie = []
    for match, cartes in sorted((v for v in vues if v[0]), key=lambda v: v[0]):
        a = _lire(match) - timedelta(minutes=AVANT_MINUTES)
        if a <= maintenant:
            continue
        noms = ", ".join(c.get("nom", c.get("joueur", "")).split(" ")[-1] for c in cartes)
        if sortie and a - _lire(sortie[-1]["a"]) < timedelta(minutes=REGROUPEMENT_MINUTES):
            sortie[-1]["equipes"].append(noms)
            continue
        sortie.append({"a": _ecrire(a), "match": match, "equipes": [noms]})
    return sortie


def ecrire(comptes: list[dict], lu_le: str, chemin: str = CHEMIN) -> dict:
    """Écrit les heures de veille de tous les comptes (lues par le robot) et les renvoie."""
    v = {"calcule_le": lu_le, "veilles": {c["alias"]: [x["a"] for x in heures(c, lu_le)] for c in comptes}}
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False)
    return v
