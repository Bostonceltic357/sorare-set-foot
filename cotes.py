"""Étape 3 — cotes historiques des matchs (cahier des charges, section 7.3).

Source gratuite : football-data.co.uk (un fichier CSV par ligue et par saison, 1X2 et plus/moins de 2,5 buts,
cotes d'avant-match et de clôture). Sorare ne donne ses propres cotes qu'à partir de 2025-26 : ce fichier couvre
2023-24 à 2025-26 et permet de vérifier les cotes Sorare sur la saison commune.

  telecharger  télécharge les CSV absents du cache donnees/brut/cotes/ (une saison finie ne change plus ;
               la saison en cours est relue si le fichier a plus d'un jour). Pause entre fichiers.
  rapprocher   sans réseau : associe chaque ligne CSV à un match Sorare (même jour à ±1 j, même score, puis
               noms d'équipes appris), écrit donnees/historique/cotes_matchs.csv, la table des noms
               donnees/historique/equipes_football_data.csv et le rapport rapport_etape3.md.

Probabilités sans marge : chaque cote est inversée puis les trois (ou deux) valeurs sont ramenées à 1.
Deux moments sont gardés : avant-match (cotes relevées la veille ou l'avant-veille) et clôture (au coup d'envoi).

Usage :
    python cotes.py telecharger
    python cotes.py rapprocher
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import sqlite3
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

URL = "https://football-data.co.uk/mmz4281/%s/%s.csv"
AGENT = "sorare-set-foot/0.1 (usage personnel, lecture seule)"
PAUSE = 3.0
DIVISIONS = {"premier-league-gb-eng": "E0", "laliga-es": "SP1", "bundesliga-de": "D1", "ligue-1-fr": "F1"}
SAISONS = [2023, 2024, 2025]
CACHE = os.path.join("donnees", "brut", "cotes")
SORTIE = os.path.join("donnees", "historique")

# Colonnes lues, par ordre de préférence : Pinnacle, puis moyenne du marché, puis Bet365.
SOURCES_1X2 = {
    "avant": [("PS", "PSH", "PSD", "PSA"), ("Avg", "AvgH", "AvgD", "AvgA"), ("B365", "B365H", "B365D", "B365A")],
    "cloture": [("PS", "PSCH", "PSCD", "PSCA"), ("Avg", "AvgCH", "AvgCD", "AvgCA"),
                ("B365", "B365CH", "B365CD", "B365CA")],
}
SOURCES_BUTS = {
    "avant": [("P", "P>2.5", "P<2.5"), ("Avg", "Avg>2.5", "Avg<2.5"), ("B365", "B365>2.5", "B365<2.5")],
    "cloture": [("P", "PC>2.5", "PC<2.5"), ("Avg", "AvgC>2.5", "AvgC<2.5"), ("B365", "B365C>2.5", "B365C<2.5")],
}


def code_saison(s: int) -> str:
    return "%02d%02d" % (s % 100, (s + 1) % 100)


def chemin_csv(cache: str, ligue: str, saison: int) -> str:
    return os.path.join(cache, "%s_%s.csv" % (DIVISIONS[ligue], code_saison(saison)))


# --------------------------------------------------------------------------
# Téléchargement
# --------------------------------------------------------------------------

def saison_courante() -> int:
    d = datetime.now(timezone.utc)
    return d.year if d.month >= 7 else d.year - 1


def telecharger(args) -> int:
    os.makedirs(args.cache, exist_ok=True)
    faits = 0
    for saison in SAISONS:
        for ligue, div in DIVISIONS.items():
            ch = chemin_csv(args.cache, ligue, saison)
            frais = os.path.exists(ch) and (saison < saison_courante() or time.time() - os.path.getmtime(ch) < 86400)
            if frais:
                continue
            if faits:
                time.sleep(PAUSE)
            req = urllib.request.Request(URL % (code_saison(saison), div), headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req, timeout=60) as rep:
                if "csv" not in (rep.headers.get("Content-Type") or "") and "text/plain" not in (rep.headers.get("Content-Type") or ""):
                    raise RuntimeError("réponse inattendue pour %s %s : %s" % (ligue, saison, rep.headers.get("Content-Type")))
                brut = rep.read()
            tmp = ch + ".tmp"
            with open(tmp, "wb") as f:
                f.write(brut)
            os.replace(tmp, ch)
            faits += 1
            print("téléchargé : %s (%d octets)" % (ch, len(brut)), flush=True)
    print("%d fichier(s) téléchargé(s), les autres étaient en cache." % faits)
    return 0


# --------------------------------------------------------------------------
# Lecture et conversion
# --------------------------------------------------------------------------

def lire_csv(chemin: str) -> list[dict]:
    with open(chemin, "rb") as f:
        brut = f.read()
    for enc in ("utf-8-sig", "latin-1"):
        try:
            texte = brut.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return [l for l in csv.DictReader(io.StringIO(texte)) if l.get("HomeTeam")]


def nombre(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x > 1.0 else None


def probas(ligne: dict, sources: list[tuple]) -> tuple[str | None, list[float] | None]:
    """Première source complète de la liste : probabilités sans marge (normalisation proportionnelle)."""
    for nom, *cols in sources:
        cotes = [nombre(ligne.get(c)) for c in cols]
        if all(cotes):
            inv = [1 / c for c in cotes]
            return nom, [x / sum(inv) for x in inv]
    return None, None


def date_ligne(ligne: dict) -> datetime:
    texte = ligne["Date"].strip()
    fmt = "%d/%m/%Y" if len(texte.split("/")[-1]) == 4 else "%d/%m/%y"
    return datetime.strptime(texte, fmt)


# --------------------------------------------------------------------------
# Rapprochement avec les matchs Sorare
# --------------------------------------------------------------------------

def rapprocher_ligue(lignes: list[dict], matchs: list[tuple]) -> tuple[dict, dict, list[dict]]:
    """Associe les lignes CSV aux matchs Sorare d'une ligue et d'une saison.

    matchs : (id, date ISO, dom, ext, buts_dom, buts_ext). Passe 1 : même jour (±1) et même score, candidat
    unique → couple sûr, qui apprend les noms (nom CSV → slug Sorare, par vote). Passe 2 : toutes les lignes
    via les noms appris (même jour ±1). Renvoie {indice de ligne: id}, la table des noms et les lignes non
    rapprochées."""
    par_jour = defaultdict(list)
    for m in matchs:
        par_jour[m[1][:10]].append(m)

    def candidats(l):
        d = date_ligne(l)
        return [m for k in (-1, 0, 1) for m in par_jour[(d + timedelta(days=k)).strftime("%Y-%m-%d")]]

    votes = defaultdict(Counter)
    for l in lignes:
        bd, be = int(l["FTHG"]), int(l["FTAG"])
        c = [m for m in candidats(l) if (m[4], m[5]) == (bd, be)]
        if len(c) == 1:
            votes[l["HomeTeam"]][c[0][2]] += 1
            votes[l["AwayTeam"]][c[0][3]] += 1
    noms = {n: v.most_common(1)[0][0] for n, v in votes.items()}

    associes, pris, orphelins = {}, set(), []
    for i, l in enumerate(lignes):
        dom, ext = noms.get(l["HomeTeam"]), noms.get(l["AwayTeam"])
        c = [m for m in candidats(l) if (m[2], m[3]) == (dom, ext) and m[0] not in pris]
        if len(c) == 1:
            associes[i] = c[0][0]
            pris.add(c[0][0])
        else:
            orphelins.append(l)
    return associes, noms, orphelins


COLONNES = ["match_id", "ligue", "saison", "date", "dom", "ext", "buts_dom", "buts_ext", "score_csv_ok",
            "src_avant", "p_dom_avant", "p_nul_avant", "p_ext_avant",
            "src_cloture", "p_dom_cloture", "p_nul_cloture", "p_ext_cloture",
            "src_buts_avant", "p_plus25_avant", "src_buts_cloture", "p_plus25_cloture"]


def rapprocher(args) -> int:
    db = sqlite3.connect(os.path.join(args.sortie, "historique.sqlite"))
    lignes_sortie, table_noms, L = [], [], []
    bilan = []
    ecarts_sorare = []
    for saison in SAISONS:
        for ligue in DIVISIONS:
            ch = chemin_csv(args.cache, ligue, saison)
            if not os.path.exists(ch):
                bilan.append((ligue, saison, None, None, None, None))
                continue
            lignes = lire_csv(ch)
            matchs = db.execute("SELECT id, date, dom, ext, buts_dom, buts_ext, cote_v_dom, cote_nul, cote_v_ext "
                                "FROM matchs WHERE ligue = ? AND saison = ?", (ligue, saison)).fetchall()
            par_id = {m[0]: m for m in matchs}
            associes, noms, orphelins = rapprocher_ligue(lignes, [m[:6] for m in matchs])
            for n, slug in sorted(noms.items()):
                table_noms.append((ligue, n, slug))
            for i, mid in associes.items():
                l, m = lignes[i], par_id[mid]
                r = {"match_id": mid, "ligue": ligue, "saison": saison, "date": m[1], "dom": m[2], "ext": m[3],
                     "buts_dom": m[4], "buts_ext": m[5],
                     "score_csv_ok": int((int(l["FTHG"]), int(l["FTAG"])) == (m[4], m[5]))}
                for moment in ("avant", "cloture"):
                    src, p = probas(l, SOURCES_1X2[moment])
                    r["src_" + moment] = src
                    for k, v in zip(("p_dom_", "p_nul_", "p_ext_"), p or [None] * 3):
                        r[k + moment] = None if v is None else round(v, 4)
                    src, p = probas(l, SOURCES_BUTS[moment])
                    r["src_buts_" + moment] = src
                    r["p_plus25_" + moment] = None if p is None else round(p[0], 4)
                if m[6] is not None and r["p_dom_cloture"] is not None:
                    ecarts_sorare.append((m[6] / 10000 - r["p_dom_cloture"], m[6] / 10000 - (r["p_dom_avant"] or 0)))
                lignes_sortie.append(r)
            sans_ligne = len(matchs) - len(associes)
            bilan.append((ligue, saison, len(lignes), len(matchs), len(associes), (sans_ligne, orphelins)))

    with open(os.path.join(args.sortie, "cotes_matchs.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLONNES, delimiter=";")
        w.writeheader()
        w.writerows(sorted(lignes_sortie, key=lambda r: (r["ligue"], r["date"])))
    with open(os.path.join(args.sortie, "equipes_football_data.csv"), "w", encoding="utf-8", newline="") as f:
        f.write("ligue;nom_football_data;slug_sorare\n")
        for t in sorted(set(table_noms)):
            f.write("%s;%s;%s\n" % t)

    # Rapport
    L += ["# Étape 3 — cotes historiques (football-data.co.uk)", "",
          "Construit le %s UTC, sans réseau, à partir des CSV en cache." % datetime.now(timezone.utc).strftime(
              "%Y-%m-%d %H:%M"), "",
          "## 1. Rapprochement avec les matchs Sorare", "",
          "| Ligue | Saison | Lignes CSV | Matchs Sorare | Rapprochés | Sorare sans cote |", "|---|---|---|---|---|---|"]
    orphelins_tous = []
    for ligue, saison, n_csv, n_s, n_a, reste in bilan:
        if n_csv is None:
            L.append("| %s | %d-%02d | fichier absent | | | |" % (ligue, saison, (saison + 1) % 100))
            continue
        L.append("| %s | %d-%02d | %d | %d | %d | %d |" % (ligue, saison, (saison + 1) % 100, n_csv, n_s, n_a, reste[0]))
        orphelins_tous += ["%s %s %s–%s %s-%s" % (ligue, l["Date"], l["HomeTeam"], l["AwayTeam"], l["FTHG"], l["FTAG"])
                           for l in reste[1]]
    L += ["", "- Lignes CSV sans match Sorare : %s" % ("; ".join(orphelins_tous) if orphelins_tous else "aucune"),
          "- Rapprochés dont le score CSV diffère du score Sorare : %d" % sum(1 - r["score_csv_ok"] for r in lignes_sortie),
          ""]
    L += ["## 2. Couverture des cotes", "", "| Moment | Pinnacle | Moyenne marché | Bet365 | Aucune |", "|---|---|---|---|---|"]
    for moment, cle in (("1X2 avant-match", "src_avant"), ("1X2 clôture", "src_cloture"),
                        ("+2,5 buts avant-match", "src_buts_avant"), ("+2,5 buts clôture", "src_buts_cloture")):
        c = Counter(r[cle] for r in lignes_sortie)
        n = len(lignes_sortie) or 1
        L.append("| %s | %.1f %% | %.1f %% | %.1f %% | %.1f %% |" % (
            moment, 100 * c["PS" if "1X2" in moment else "P"] / n, 100 * c["Avg"] / n, 100 * c["B365"] / n,
            100 * c[None] / n))
    L.append("")
    if ecarts_sorare:
        e_c = sorted(abs(a) for a, _ in ecarts_sorare)
        e_a = sorted(abs(b) for _, b in ecarts_sorare)
        L += ["## 3. Cotes Sorare comparées à football-data (matchs où les deux existent)", "",
              "- %d matchs. Écart absolu sur P(victoire à domicile) : médiane %.3f / 90e centile %.3f contre la "
              "clôture, médiane %.3f / 90e centile %.3f contre l'avant-match."
              % (len(ecarts_sorare), e_c[len(e_c) // 2], e_c[9 * len(e_c) // 10], e_a[len(e_a) // 2],
                 e_a[9 * len(e_a) // 10]), ""]
    texte = "\n".join(L) + "\n"
    with open(os.path.join(args.sortie, "rapport_etape3.md"), "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Étape 3 : cotes historiques (football-data.co.uk)")
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--sortie", default=SORTIE)
    sous = ap.add_subparsers(dest="commande", required=True)
    sous.add_parser("telecharger")
    sous.add_parser("rapprocher")
    sys.stdout.reconfigure(encoding="utf-8")
    args = ap.parse_args()
    return {"telecharger": telecharger, "rapprocher": rapprocher}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
