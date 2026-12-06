"""Un passage complet pour les 3 comptes : matchs joués relevés, projections (une fois), conseil de chaque compte,
données de la page du téléphone et heures de veille.

Usage :
    SORARE_SLUGS="identifiant1,identifiant2,identifiant3" python passage.py [--compte William] [--sans-historique]

Les identifiants ne sont écrits dans aucun fichier (règle 2) ni affichés : chaque compte porte un alias
(config.yaml). L'état du plateau et les équipes posées de chaque compte viennent de la page (etats_page.json,
lu dans Cloudflare par le flux GitHub) ; sans lui, l'état par défaut de config.yaml.
L'outil ne pose aucune équipe (règle 4).

Écrit : donnees/conseil/<galerie>.md (fiche), site/donnees.json (page, en clair : chiffré avant publication),
donnees/veilles.json (heures de relance avant les matchs).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import yaml

import assistant_jour as aj
import galerie
from faisabilite import Client

RACINE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(RACINE, "site", "donnees.json")
VEILLES = os.path.join(RACINE, "donnees", "veilles.json")
ETATS = os.path.join(RACINE, "etats_page.json")
JOURNAL_PASSAGE = os.path.join("donnees", "brut", "journal")      # gardé en cache, pas dans le dépôt


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def lire_config() -> dict:
    with open(os.path.join(RACINE, "config.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def identifiants(comptes: list[dict], argv: list[str]) -> dict:
    """alias -> identifiant public, depuis SORARE_SLUGS (même ordre que config.yaml), sinon SORARE_COMPTE_<n>."""
    liste = [s.strip() for s in os.environ.get("SORARE_SLUGS", "").split(",")]
    out = {}
    for k, c in enumerate(comptes):
        s = liste[k] if k < len(liste) and liste[k] else os.environ.get("SORARE_COMPTE_%d" % (k + 1), "").strip()
        if s:
            out[c["alias"]] = s
    return out


def lire_etats() -> dict:
    """État saisi dans la page, par alias : {palier, vies, posees: [{id, joueurs: [{joueur, bonus, capitaine}], acquis}]}."""
    if not os.path.exists(ETATS):
        return {}
    with open(ETATS, encoding="utf-8") as f:
        return json.load(f) or {}


def historique_a_jour(minutes: float) -> None:
    """Matchs joués depuis le dernier passage, puis base reconstruite (40 s) s'il y en a de nouveaux.
    Le relevé est borné à `minutes` : chaque match est écrit dès qu'il est lu, le passage suivant reprend la suite
    (le tout premier relevé, depuis 2023, demande environ 9 h : plusieurs passages d'amorçage)."""
    t = time.time()
    try:
        r = subprocess.run([sys.executable, "historique.py", "extraire"], cwd=RACINE, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60 * minutes)
    except subprocess.TimeoutExpired as ex:
        sortie = ex.stdout.decode("utf-8", "replace") if isinstance(ex.stdout, bytes) else (ex.stdout or "")
        r = subprocess.CompletedProcess(ex.cmd, 0, sortie + "\nRelevé interrompu après %d min : la suite au prochain "
                                        "passage." % minutes, "")
    print("\n".join(r.stdout.strip().splitlines()[-2:]))
    base = os.path.join(RACINE, aj.HISTO, "historique.sqlite")
    nouveaux = not ("Terminé : 0 matchs" in r.stdout or "0 matchs à extraire" in r.stdout)
    if r.returncode == 0 and (nouveaux or not os.path.exists(base)):
        subprocess.run([sys.executable, "historique.py", "construire"], cwd=RACINE, check=True, capture_output=True)
        print("Base reconstruite.")
    elif r.returncode != 0:
        print("Relevé des matchs joués en échec (code %d) : la base précédente sert." % r.returncode)
    print("Historique : %.0f s" % (time.time() - t))


def lire_galerie(c: Client, etiquette: str, slug: str | None) -> tuple[list[dict], str]:
    """Galerie relue dans Sorare (API anonyme) ; si la lecture échoue, la dernière lecture gardée sert."""
    chemin = os.path.join(galerie.BRUT, etiquette + ".json")
    if slug:
        try:
            cartes = galerie.lire_editions(c, slug)
            lu = iso(datetime.now(timezone.utc))
            os.makedirs(galerie.BRUT, exist_ok=True)
            with open(chemin + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"etiquette": etiquette, "lu_le": lu, "cartes": cartes}, f, ensure_ascii=False, indent=1)
            os.replace(chemin + ".tmp", chemin)
            return cartes, lu
        except Exception as e:                          # jamais l'identifiant dans le message
            print("%s : lecture de la galerie impossible (%s), dernière lecture utilisée." % (etiquette, type(e).__name__))
    with open(chemin, encoding="utf-8") as f:
        d = json.load(f)
    return d["cartes"], d.get("lu_le")


def heures_de_veille(r: dict, maintenant: datetime, avant_min: int) -> list[str]:
    """Relance avant le premier match de chaque équipe conseillée qui n'a pas encore commencé : les compos officielles
    sont alors sorties, et le conseil peut changer."""
    debuts = set()
    for e in (r.get("decision", {}).get("equipes") or []) + r.get("compos", [])[:3]:
        debuts.add(e["debut"])
    sortie = []
    for d in sorted(debuts):
        t = datetime.fromisoformat(d.replace("Z", "+00:00")) - timedelta(minutes=avant_min)
        if t > maintenant:
            sortie.append(iso(t))
    return sortie[:6]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Passage complet des comptes du Set foot")
    ap.add_argument("--compte", default=os.environ.get("COMPTE_SEUL", ""), help="un seul alias ; vide : tous")
    ap.add_argument("--sans-historique", action="store_true", help="ne pas relever les matchs joués")
    ap.add_argument("--historique-minutes", type=float, default=float(os.environ.get("HISTORIQUE_MINUTES") or 20),
                    help="durée maximale du relevé des matchs joués (amorçage : 300)")
    a = ap.parse_args()
    t0 = time.time()
    os.chdir(RACINE)
    cfg = lire_config()
    comptes = cfg["comptes"]
    slugs = identifiants(comptes, sys.argv)
    etats = lire_etats()
    if not a.sans_historique:
        historique_a_jour(a.historique_minutes)
    ctx = aj.preparer(float(cfg.get("horizon_jours", 8)))
    maintenant = ctx["maintenant"]

    # Les comptes non recalculés gardent leur dernier conseil dans la page
    ancien = {}
    if os.path.exists(SITE):
        with open(SITE, encoding="utf-8") as f:
            ancien = {x["alias"]: x for x in json.load(f).get("comptes", [])}
    ancien_v = {}
    if os.path.exists(VEILLES):
        with open(VEILLES, encoding="utf-8") as f:
            ancien_v = json.load(f).get("veilles", {})

    c = Client(None)
    sortie, veilles = [], {}
    for compte in comptes:
        alias, etiquette = compte["alias"], compte["galerie"]
        if a.compte and alias != a.compte:
            if alias in ancien:
                sortie.append(ancien[alias])
                veilles[alias] = ancien_v.get(alias, [])
            continue
        e = etats.get(alias) or {}
        palier = int(e.get("palier") or cfg["etat_defaut"]["palier"])
        vies = int(e.get("vies") or cfg["etat_defaut"]["vies"])
        try:
            cartes, lu = lire_galerie(c, etiquette, slugs.get(alias))
            args = SimpleNamespace(palier=palier, vies=vies, posee=e.get("posees") or [], comparer=[], compos=5,
                                   titulaire_min=0.85, titulaire_min_loin=0.70, risque_titulaire=False,
                                   fin_set=cfg.get("fin_set", "2027-01-07"), galerie=etiquette,
                                   journal=JOURNAL_PASSAGE)
            texte, r = aj.conseiller(ctx, args, cartes)
            with open(os.path.join(aj.SORTIE, etiquette + ".md"), "w", encoding="utf-8") as f:
                f.write(texte)
            r.update({"alias": alias, "galerie_lue_le": lu, "cartes": len(cartes),
                      "etat_source": "page" if e else "défaut"})
            veilles[alias] = heures_de_veille(r, maintenant, int(cfg.get("veille_minutes_avant", 45)))
            print("%s : palier %d, %d vie(s) — %s" % (alias, palier, vies, r["decision"]["titre"]))
        except Exception as ex:
            traceback.print_exc()
            r = {"alias": alias, "palier": palier, "vies": vies, "erreur": "%s : %s" % (type(ex).__name__, ex)}
            for s in slugs.values():                         # jamais l'identifiant dans la page
                r["erreur"] = r["erreur"].replace(s, "…")
        sortie.append(r)

    page = {"sport": "foot", "calcule_le": iso(datetime.now(timezone.utc)), "comptes": sortie,
            "fin_set": cfg.get("fin_set"), "valeur_gemme": aj.mo.VALEUR_GEMME}
    os.makedirs(os.path.dirname(SITE), exist_ok=True)
    texte = json.dumps(page, ensure_ascii=False, indent=1)
    for s in slugs.values():
        assert s not in texte, "identifiant de compte dans les données de la page"
    with open(SITE, "w", encoding="utf-8") as f:
        f.write(texte)
    with open(VEILLES, "w", encoding="utf-8") as f:
        json.dump({"calcule_le": page["calcule_le"], "veilles": veilles}, f, ensure_ascii=False, indent=1)
    print("Passage terminé en %.0f s (%d compte(s))." % (time.time() - t0, len(sortie)))
    return 0 if all("erreur" not in x for x in sortie) else 1


if __name__ == "__main__":
    sys.exit(main())
