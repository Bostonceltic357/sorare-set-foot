"""Garde-fous : le passage vérifie son propre plan avant de le publier (13 novembre 2026).

Chaque contrôle correspond à une erreur déjà commise ou à une règle du jeu. Une anomalie ne bloque pas le passage :
la page affiche « Plan à vérifier » avec le motif, au lieu d'un conseil présenté comme sûr, et le journal du
passage la signale. Les contrôles portent sur la sortie du compte telle que la page la reçoit.
"""

from __future__ import annotations

import modele

EQUIPE_FAIBLE = 0.10           # une équipe sous 10 %…
FAIBLE_RELATIVE = 0.4          # …et sous 40 % de la meilleure du plan est suspecte (paliers 5-6 : tout est faible)


def _nom(c: dict) -> str:
    return c.get("nom", c.get("joueur", "?")).split(" ")[-1]


def verifier(sortie: dict) -> list[str]:
    """Anomalies du plan d'un compte (liste vide : tout va bien)."""
    p = sortie.get("plan") or {}
    equipes = p.get("equipes") or []
    anomalies = []

    # 1. Équipe faible à côté d'une bien meilleure : la vie vaudrait sans doute plus gardée (cas Marie, 13/11)
    if equipes:
        meilleure = max(e["q"] for e in equipes)
        for e in equipes:
            if e["q"] < EQUIPE_FAIBLE and e["q"] < FAIBLE_RELATIVE * meilleure:
                anomalies.append("équipe faible proposée (%s, %.0f %% contre %.0f %% pour la meilleure)" % (
                    ", ".join(_nom(c) for c in e["cartes"]), 100 * e["q"], 100 * meilleure))

    for e in equipes:
        noms = ", ".join(_nom(c) for c in e["cartes"])
        soirs = sorted(modele.soir_de(c["date"]) for c in e["cartes"] if c.get("date"))
        # 2. Équipe proposée un soir où aucun de ses joueurs ne joue (elle s'engage le soir de son premier match)
        if soirs and soirs[0] != e["debut"]:
            anomalies.append("équipe %s proposée le %s alors que son premier match est le %s" % (noms, e["debut"], soirs[0]))
        # 3. Plus d'étoiles que le budget du soir d'engagement (16, ou 17 la semaine de Thanksgiving 2026)
        etoiles = sum(c.get("etoiles") or 0 for c in e["cartes"])
        budget = modele.etoiles_max(e.get("debut"))
        if etoiles > budget + 1e-9:
            anomalies.append("équipe %s à %.1f étoiles (%g au plus)" % (noms, etoiles, budget))
        # 4. Joueur déclaré forfait
        for c in e["cartes"]:
            if c.get("statut") == "OUT":
                anomalies.append("%s est déclaré forfait mais proposé" % _nom(c))
        # 5. Cinq cartes, cinq joueurs différents
        if len({c["joueur"] for c in e["cartes"]}) != len(e["cartes"]) or len(e["cartes"]) != 5:
            anomalies.append("équipe %s : il faut 5 joueurs différents" % noms)

    # 6. Une carte dans deux équipes en même temps sans doublon dans la galerie (équipes en jeu comprises)
    nombre = {}
    for g in sortie.get("galerie") or []:
        nombre[(g["joueur"], g["edition"])] = nombre.get((g["joueur"], g["edition"]), 0) + g.get("nombre", 1)
    soir_actuel = (p.get("soirs") or [None])[0]
    periodes = []                       # (début, fin, joueur, édition)
    remplacees = set(p.get("refaire") or []) | set(p.get("annuler") or [])     # refaites ou annulées : leurs cartes se libèrent
    for s in sortie.get("equipes") or []:
        if s.get("etat") != "terminee" and s.get("id") not in remplacees:
            fin = modele.soir_de(s["fin"]) if s.get("fin") else soir_actuel
            for c in s["cartes"]:          # une carte reste bloquée jusqu'au résultat de son équipe, même jouée
                periodes.append((soir_actuel or "", fin or "", c["joueur"], c.get("edition")))
    for e in equipes:
        for c in e["cartes"]:
            periodes.append((e["debut"], e["fin"], c["joueur"], c.get("edition_brute", c.get("edition"))))
    for i, (d1, f1, j, ed) in enumerate(periodes):
        en_meme_temps = 1 + sum(1 for d2, f2, j2, ed2 in periodes[i + 1:] if j2 == j and ed2 == ed and d2 <= f1 and d1 <= f2)
        if en_meme_temps > max(1, nombre.get((j, ed), 1)):
            anomalies.append("carte %s (%s) utilisée %d fois en même temps pour %d exemplaire(s)" % (
                j.split("-")[0].capitalize(), ed, en_meme_temps, nombre.get((j, ed), 1)))
            break

    # 8. Plus d'équipes enregistrées dans la page que d'équipes engagées dans Sorare (doublons d'enregistrement)
    lu8 = sortie.get("etat_lu") or {}
    en_jeu_page = [s for s in sortie.get("equipes") or [] if s.get("etat") != "terminee"
                   and (not s.get("palier") or s.get("palier") == lu8.get("palier"))]
    if lu8.get("engagees") is not None and len(en_jeu_page) > lu8["engagees"]:
        anomalies.append("%d équipes enregistrées dans la page pour %d engagées dans Sorare : retire celles en trop" % (
            len(en_jeu_page), lu8["engagees"]))

    # 7. Équipe d'un palier déjà franchi encore comptée en jeu (cas Martin, 13/11)
    lu = sortie.get("etat_lu") or {}
    for s in sortie.get("equipes") or []:
        if s.get("palier") and lu.get("palier") and int(s["palier"]) < int(lu["palier"]) and s.get("etat") != "terminee":
            anomalies.append("équipe d'un palier déjà franchi (palier %s) encore suivie" % s["palier"])
            break
    return anomalies
