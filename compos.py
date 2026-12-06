"""Compositions : officielles (API publique Sorare, environ une heure avant le match) et probables (RotoWire).

Ordre de confiance pour savoir si un joueur va jouer :
  1. Composition officielle publiée sur Sorare : titulaire (sûr), remplaçant, ou absent de la feuille (ne joue pas).
  2. Composition probable RotoWire (gratuite, mise à jour avec les nouvelles des clubs) et blessés : absent (OUT)
     ou incertain (QUES). RotoWire couvre Premier League, Liga, Bundesliga, Ligue 1 et Ligue des champions.
  3. À défaut, le modèle des minutes seul.
Chaque lecture RotoWire est gardée dans donnees/brut/compos/ (horodatée) : c'est le journal qui permettra de
mesurer, après coup, la fiabilité des compos probables et d'ajuster les probabilités ci-dessous.
Règle 7 : une page par compétition et par lecture, cache de 30 minutes, pause entre deux pages.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
import unicodedata
import urllib.request
from datetime import datetime, timezone

BRUT = os.path.join("donnees", "brut", "compos")
ROTOWIRE = "https://www.rotowire.com/soccer/lineups.php"
LIGUES_ROTOWIRE = {"premier-league-gb-eng": "EPL", "laliga-es": "LIGA", "bundesliga-de": "BUND",
                   "ligue-1-fr": "FRAN", "uefa-champions-league": "UCL"}
CACHE_S = 30 * 60
PAUSE_S = 3.0
AGENT = "Mozilla/5.0 (assistant set foot, usage personnel)"

# Probabilités de départ, avant mesure sur le journal (à recaler quand il aura quelques semaines)
P_TIT_PROBABLE = 0.85          # dans la compo probable
P_TIT_HORS_PROBABLE = 0.08     # hors de la compo probable, pas blessé
FACTEUR_INCERTAIN = 0.5        # blessé incertain (QUES)
RW_HEURES_ONZE = 48            # au-delà, le onze probable RotoWire est une ébauche : seules les blessures comptent


def normaliser(texte: str) -> list[str]:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return [x for x in re.split(r"[^a-z0-9]+", t) if x]


# --------------------------------------------------------------------------
# Compositions officielles (Sorare)
# --------------------------------------------------------------------------

Q_COMPO = """query($id: ID!) { football { game(id: $id) {
  homeFormation { startingLineupAvailable startingLineup { slug } bench { slug } }
  awayFormation { startingLineupAvailable startingLineup { slug } bench { slug } } } } }"""


def compo_officielle(c, gid: str) -> dict | None:
    """{"dom": {"titulaires": set, "remplacants": set}, "ext": {...}} si publiée, sinon None."""
    g = c.appel(Q_COMPO, {"id": gid.split(":")[-1]})["football"]["game"]
    sortie = {}
    for cote, cle in (("dom", "homeFormation"), ("ext", "awayFormation")):
        f = g.get(cle) or {}
        if not f.get("startingLineupAvailable"):
            return None
        sortie[cote] = {"titulaires": {p["slug"] for ligne in f["startingLineup"] for p in ligne},
                        "remplacants": {p["slug"] for p in f["bench"]}}
    return sortie


# --------------------------------------------------------------------------
# Compositions probables (RotoWire)
# --------------------------------------------------------------------------

def _texte(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", fragment)).strip()


def analyser_rotowire(page: str) -> list[dict]:
    """Blocs de match : équipes, statut (probable/officielle), 11 joueurs et blessés de chaque côté."""
    matchs = []
    for bloc in page.split('class="lineup__box')[1:]:
        noms = [_texte(x) for x in re.findall(r'class="lineup__mteam[^"]*">(.*?)<span', bloc, re.S)]
        if len(noms) != 2:
            continue
        m = {"nom_dom": noms[0], "nom_ext": noms[1]}
        for cote, cls in (("dom", "is-home"), ("ext", "is-visit")):
            liste = re.search(r'<ul class="lineup__list %s">(.*?)</ul>' % cls, bloc, re.S)
            if not liste:
                continue
            contenu = liste.group(1)
            statut = re.search(r'lineup__status ([a-z-]+)', contenu)
            parts = contenu.split('lineup__title is-middle')
            onze = [html.unescape(t) for t in re.findall(r'<a title="([^"]+)"', parts[0])]
            blesses = []
            if len(parts) > 1:
                for nom, etat in re.findall(r'<a title="([^"]+)"[^>]*>.*?</a>\s*<span class="lineup__inj">([A-Z]+)</span>',
                                            parts[1], re.S):
                    blesses.append((html.unescape(nom), etat))
            m[cote] = {"statut": statut.group(1) if statut else "", "onze": onze, "blesses": blesses}
        matchs.append(m)
    return matchs


def lire_rotowire(ligue: str, maintenant: float | None = None) -> list[dict]:
    """Compos probables d'une compétition, depuis le cache s'il a moins de 30 minutes."""
    code = LIGUES_ROTOWIRE.get(ligue)
    if not code:
        return []
    os.makedirs(BRUT, exist_ok=True)
    maintenant = maintenant or time.time()
    recents = sorted(f for f in os.listdir(BRUT) if f.startswith(code + "_") and f.endswith(".html"))
    if recents and maintenant - os.path.getmtime(os.path.join(BRUT, recents[-1])) < CACHE_S:
        with open(os.path.join(BRUT, recents[-1]), encoding="utf-8") as f:
            return analyser_rotowire(f.read())
    url = ROTOWIRE + ("" if code == "EPL" else "?league=" + code)
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = r.read().decode("utf-8", errors="replace")
    horo = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with open(os.path.join(BRUT, "%s_%s.html" % (code, horo)), "w", encoding="utf-8") as f:
        f.write(page)
    time.sleep(PAUSE_S)
    return analyser_rotowire(page)


# --------------------------------------------------------------------------
# Rapprochement avec Sorare (équipes et joueurs)
# --------------------------------------------------------------------------

MOTS_VIDES = {"fc", "sv", "sc", "ac", "cf", "afc", "rc", "as", "ud", "cd", "rcd", "ss", "vfb", "vfl", "tsg", "1",
              "fsv", "sco", "ogc", "losc", "de", "la", "le", "real", "club", "07", "04", "05", "1899", "1846"}


def _proximite(nom: str, slug: str) -> float:
    a = set(normaliser(nom)) - MOTS_VIDES or set(normaliser(nom))
    b = set(normaliser(slug))
    return len(a & b) / max(len(a), 1)


Q_NOMS = """query($s: [String!]) { players(slugs: $s) { slug displayName firstName lastName matchName } }"""


def noms_joueurs(c, slugs: list[str]) -> dict:
    """slug -> noms Sorare (affichage, prénom, nom, nom court), gardés en cache (ils ne changent pas)."""
    chemin = os.path.join(BRUT, "noms_joueurs.json")
    cache = {}
    if os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            cache = json.load(f)
    manquants = [x for x in dict.fromkeys(slugs) if x not in cache]
    for i in range(0, len(manquants), 50):
        for p in c.appel(Q_NOMS, {"s": manquants[i:i + 50]})["players"]:
            cache[p["slug"]] = [p["displayName"], p["firstName"], p["lastName"], p["matchName"]]
        for x in manquants[i:i + 50]:
            cache.setdefault(x, [])
    os.makedirs(BRUT, exist_ok=True)
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    os.replace(chemin + ".tmp", chemin)
    return cache


def rapprocher_match(m: dict, matchs_sorare: list[dict], alias: dict) -> dict | None:
    """Match Sorare (id, dom, ext) le plus proche des deux noms d'équipe RotoWire."""
    def score(nom, slug):
        return max(_proximite(nom, slug), 1.0 if alias.get(nom) == slug else 0.0)
    meilleur, note = None, 0.0
    for g in matchs_sorare:
        n = min(score(m["nom_dom"], g["dom"]), score(m["nom_ext"], g["ext"]))
        if n > note:
            meilleur, note = g, n
    return meilleur if note >= 0.5 else None


def rapprocher_joueur(nom: str, effectif: list[str], noms: dict | None = None) -> str | None:
    """Joueur de l'effectif Sorare (slug) le plus proche d'un nom RotoWire : même nom d'affichage, sinon le nom
    de famille doit être dans le slug ou les noms Sorare (surnoms compris : Pedri, Raphinha)."""
    jetons = normaliser(nom)
    if not jetons:
        return None
    noms = noms or {}
    exacts = [slug for slug in effectif if any(normaliser(n) == jetons for n in noms.get(slug, []) if n)]
    if len(exacts) == 1:
        return exacts[0]
    candidats = []
    for slug in effectif:
        s = set(normaliser(slug)).union(*(normaliser(n) for n in noms.get(slug, []) if n))
        if jetons[-1] not in s and not (len(jetons) == 1 and jetons[0] in s):
            continue
        candidats.append((len(set(jetons) & s) / len(set(jetons)), -len(s), slug))
    if not candidats:
        return None
    candidats.sort(reverse=True)
    if len(candidats) > 1 and candidats[0][:2] == candidats[1][:2]:
        return None                                   # ambigu : on ne devine pas
    return candidats[0][2] if candidats[0][0] >= 0.5 else None


def probas_rotowire(ligues: list[str], matchs_sorare: list[dict], effectifs: dict, alias: dict,
                    noms: dict | None = None) -> tuple[dict, list]:
    """(match, joueur) -> info RotoWire {"dans_onze", "blessure", "statut"} pour les joueurs rapprochés, et la
    liste des noms RotoWire non rapprochés (à surveiller)."""
    infos, perdus = {}, []
    for ligue in ligues:
        try:
            blocs = lire_rotowire(ligue)
        except Exception as e:                          # source secondaire : on continue sans elle
            perdus.append("%s : lecture impossible (%s)" % (ligue, e))
            continue
        candidats = [g for g in matchs_sorare if g["ligue"] == ligue]
        for b in blocs:
            g = rapprocher_match(b, candidats, alias)
            if g is None:
                perdus.append("%s : match %s – %s non trouvé" % (ligue, b["nom_dom"], b["nom_ext"]))
                continue
            for cote in ("dom", "ext"):
                if cote not in b:
                    continue
                equipe = g[cote]
                eff = effectifs.get(equipe, [])
                for nom in b[cote]["onze"]:
                    j = rapprocher_joueur(nom, eff, noms)
                    if j:
                        infos[(g["id"], j)] = {"dans_onze": True, "blessure": None, "statut": b[cote]["statut"]}
                    else:
                        perdus.append("%s : %s (%s)" % (equipe, nom, "onze"))
                for nom, etat in b[cote]["blesses"]:
                    j = rapprocher_joueur(nom, eff, noms)
                    if j:
                        infos[(g["id"], j)] = {"dans_onze": False, "blessure": etat, "statut": b[cote]["statut"]}
                    else:
                        perdus.append("%s : %s (%s)" % (equipe, nom, etat))
                for j in eff:
                    infos.setdefault((g["id"], j), {"dans_onze": False, "blessure": None, "statut": b[cote]["statut"]})
    return infos, perdus


def combiner(p_modele: tuple[float, float], officielle: str | None, rw: dict | None,
             loin: bool = False) -> tuple[float, float, str]:
    """(P(titulaire), P(entre | remplaçant), source) pour un joueur.

    officielle : "titulaire", "remplacant", "absent" (compo Sorare publiée) ou None.
    loin : match à plus de RW_HEURES_ONZE heures ; RotoWire y publie déjà un onze, mais c'est le dernier onze
    connu recopié, pas une prévision : on n'en garde que les blessures."""
    pt, pe = p_modele
    if officielle == "titulaire":
        return 1.0, 0.0, "officielle"
    if officielle == "remplacant":
        return 0.0, pe, "officielle"
    if officielle == "absent":
        return 0.0, 0.0, "officielle"
    if rw is None:
        return pt, pe, "modèle"
    if rw["blessure"] == "OUT":
        return 0.0, 0.0, "RotoWire (absent)"
    if loin:
        if rw["blessure"] == "QUES":
            return pt * FACTEUR_INCERTAIN, pe * FACTEUR_INCERTAIN, "modèle, RotoWire (incertain)"
        return pt, pe, "modèle"
    if rw["statut"] == "is-confirmed":
        return (1.0, 0.0, "RotoWire (officielle)") if rw["dans_onze"] else (0.0, pe, "RotoWire (officielle)")
    p = max(pt, P_TIT_PROBABLE) if rw["dans_onze"] else min(pt, P_TIT_HORS_PROBABLE)   # dans le onze : jamais sous le modèle
    if rw["blessure"] == "QUES":
        return p * FACTEUR_INCERTAIN, pe * FACTEUR_INCERTAIN, "RotoWire (incertain)"
    return p, pe, "RotoWire" + (" (probable)" if rw["dans_onze"] else " (hors du onze)")
