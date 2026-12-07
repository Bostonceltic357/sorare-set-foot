"""Un passage complet pour les 3 comptes : matchs joués relevés, projections (une fois), conseil de chaque compte,
données de la page du téléphone et heures de veille.

Usage :
    SORARE_SLUGS="identifiant1,identifiant2,identifiant3" python passage.py [--compte William] [--sans-historique]

Les identifiants ne sont écrits dans aucun fichier (règle 2) ni affichés : chaque compte porte un alias
(config.yaml). L'état du plateau (palier, vies, équipes engagées) est lu dans Sorare par l'API publique ; les
équipes saisies dans la page viennent de equipes_page.json, lu dans Cloudflare par le flux GitHub.
L'outil ne pose aucune équipe (règle 4).

Écrit : donnees/brut/journal (prévisions à vérifier), site/donnees.json (page, en clair : chiffré avant publication),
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
import page_foot as pf
from faisabilite import Client

RACINE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(RACINE, "site", "donnees.json")
VEILLES = os.path.join(RACINE, "donnees", "veilles.json")
SAISIES = os.path.join(RACINE, "equipes_page.json")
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


def lire_saisies() -> dict:
    """Équipes saisies dans la page, par alias : [{id, le, saisie, palier, cible, cartes: [{joueur, edition, bonus,
    nom, capitaine}]}] (même format que les équipes NBA, avec le capitaine)."""
    if not os.path.exists(SAISIES):
        return {}
    with open(SAISIES, encoding="utf-8") as f:
        d = json.load(f) or {}
    return {k: v for k, v in d.items() if isinstance(v, list)}


def lire_tableau(c: Client, alias: str, slug: str | None) -> list[dict]:
    """Plateau du compte lu dans Sorare (API publique) ; si la lecture échoue, la dernière lecture gardée sert."""
    chemin = os.path.join(galerie.BRUT, "plateau_%s.json" % alias)
    if slug:
        try:
            t = pf.lire_plateau(c, slug)
            os.makedirs(galerie.BRUT, exist_ok=True)
            with open(chemin, "w", encoding="utf-8") as f:
                json.dump(t, f)
            return t
        except Exception as e:                          # jamais l'identifiant dans le message
            print("%s : lecture du plateau impossible (%s), dernière lecture utilisée." % (alias, type(e).__name__))
    if os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    return []


def couverture_saison(maintenant: datetime) -> tuple[int, int]:
    """(matchs relevés, matchs joués) de la saison en cours, d'après la dernière liste lue par historique.py.
    Joués depuis plus de 2 jours : les plus récents attendent leur tour sans rendre la base douteuse."""
    import gzip
    import historique as hi
    chemin = os.path.join(RACINE, "donnees", "brut", "liste_matchs.json.gz")
    if not os.path.exists(chemin):
        return 0, 0
    with gzip.open(chemin, "rt", encoding="utf-8") as f:
        liste = json.load(f)["matchs"]
    courante = hi.saison_de(iso(maintenant))
    faits = total = 0
    for ligue, matchs in liste.items():
        for g in matchs:
            if g["statusTyped"] != "played" or hi.saison_de(g["date"]) != courante:
                continue
            if maintenant - hi.date_utc(g["date"]) < timedelta(days=2):
                continue
            total += 1
            faits += os.path.exists(os.path.join(RACINE, hi.chemin_brut(os.path.join("donnees", "brut"), courante,
                                                                       ligue, hi.uuid(g["id"]))))
    return faits, total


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
    saisies = lire_saisies()
    if not a.sans_historique:
        # Saison en cours pas encore entièrement relevée (premier relevé sur GitHub) : on lui donne le temps
        faits, total = couverture_saison(datetime.now(timezone.utc))
        minutes = a.historique_minutes
        if not total or faits < 0.95 * total:
            minutes = max(minutes, 150)
            print("Saison en cours relevée à %d/%d : relevé prolongé à %d min." % (faits, total, minutes))
        historique_a_jour(minutes)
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

    # Garde-fou : sans la saison en cours, les projections reposent sur les saisons passées (titulaires d'avant)
    faits, total = couverture_saison(maintenant)
    alerte = None
    if total and faits < 0.95 * total:
        alerte = ("Historique incomplet sur le serveur : %d des %d matchs de la saison en cours relevés. Les joueurs "
                  "sont jugés sur leurs saisons passées : ne suis pas ces équipes, le relevé se complète à chaque "
                  "passage." % (faits, total))
        print(alerte)

    c = Client(None)
    sortie, veilles = [], {}
    for compte in comptes:
        alias, etiquette = compte["alias"], compte["galerie"]
        # un compte non demandé garde son dernier calcul s'il est là (en local) ; sur GitHub la page précédente
        # n'est pas gardée : tous les comptes sont alors recalculés, pour qu'aucun ne disparaisse de la page
        if a.compte and alias != a.compte and "plan" in ancien.get(alias, {}):
            sortie.append(ancien[alias])
            veilles[alias] = ancien_v.get(alias, [])
            continue
        try:
            cartes, lu = lire_galerie(c, etiquette, slugs.get(alias))
            tableau = lire_tableau(c, alias, slugs.get(alias))
            args = SimpleNamespace(titulaire_min=0.70, titulaire_min_loin=0.70, fin_set=cfg.get("fin_set", "2027-01-07"))
            r = pf.compte(alias, ctx, cartes, tableau, saisies.get(alias) or [], args)
            proposees = r.pop("_journal")
            if r["etat_lu"]:
                aj.ecrire_journal(maintenant, ctx["proj"], cartes, ctx["sources"], proposees, [],
                                  aj.mo.CIBLES[r["etat_lu"]["palier"]], JOURNAL_PASSAGE, etiquette)
            r["galerie_lue_le"] = lu
            if alerte:
                r["controles"] = [alerte]
            veilles[alias] = pf.heures_de_veille(r, ctx["jours"], maintenant, int(cfg.get("veille_minutes_avant", 45)))
            p = r["plan"]
            print("%s : %s — %s" % (alias, "palier %d, %d vie(s) libre(s), %d équipe(s) engagée(s)"
                                    % (r["etat_lu"]["palier"], r["etat_lu"]["vies"], r["etat_lu"]["engagees"])
                                    if r["etat_lu"] else "plateau illisible",
                                    "aucune vie libre" if not p else "%d équipe(s) à poser, chance %.1f %%"
                                    % (len(p["equipes"]), 100 * p["chance"])))
        except Exception as ex:
            traceback.print_exc()
            r = {"alias": alias, "erreur": "%s : %s" % (type(ex).__name__, ex), "calcule_le": iso(maintenant)}
            for s in slugs.values():                         # jamais l'identifiant dans la page
                r["erreur"] = r["erreur"].replace(s, "…")
        sortie.append(r)

    page = {"sport": "foot", "calcule_le": iso(datetime.now(timezone.utc)), "comptes": sortie,
            "fin_edition": cfg.get("fin_set", "2027-01-07") + "T23:59:59Z", "valeur_gemme": aj.mo.VALEUR_GEMME,
            "cibles": {str(k): v for k, v in aj.mo.CIBLES.items()}, "absence_par_jour": 0.0}
    os.makedirs(os.path.dirname(SITE), exist_ok=True)
    texte = json.dumps(page, ensure_ascii=False, separators=(",", ":"))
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
