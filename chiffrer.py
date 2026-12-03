"""Prépare le dossier publié sur Cloudflare : la page, et les données chiffrées par un mot de passe.

Les données en clair (site/donnees.json) ne sont jamais publiées. Elles sont chiffrées en AES-GCM avec
une clé tirée du mot de passe (PBKDF2-SHA-256, 600 000 itérations, sel aléatoire), dans un format que
la page déchiffre avec la cryptographie du navigateur (WebCrypto).

Usage :
    PAGE_MOT_DE_PASSE=... python chiffrer.py [site] [publie]
Le script refuse de tourner sans mot de passe : jamais de publication en clair.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import shutil
import sys

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

RACINE = os.path.dirname(os.path.abspath(__file__))
ITERATIONS = 600_000
FICHIERS_PAGE = ["index.html", "comment.html", "sw.js", "manifest.webmanifest", "icone-192.png", "icone-512.png"]
SORTIE_CHIFFREE = "donnees.chiffrees.json"


def b64(octets: bytes) -> str:
    return base64.b64encode(octets).decode("ascii")


def chiffrer(clair: bytes, mot_de_passe: str, iterations: int = ITERATIONS) -> dict:
    sel = secrets.token_bytes(16)
    iv = secrets.token_bytes(12)
    cle = hashlib.pbkdf2_hmac("sha256", mot_de_passe.encode("utf-8"), sel, iterations, dklen=32)
    return {"version": 1, "algorithme": "AES-GCM", "derivation": "PBKDF2-SHA-256", "iterations": iterations,
            "sel": b64(sel), "iv": b64(iv), "donnees": b64(AESGCM(cle).encrypt(iv, clair, None))}


def dechiffrer(paquet: dict, mot_de_passe: str) -> bytes:
    """Inverse de chiffrer : sert aux tests, la page fait la même chose dans le navigateur."""
    cle = hashlib.pbkdf2_hmac("sha256", mot_de_passe.encode("utf-8"), base64.b64decode(paquet["sel"]),
                              paquet["iterations"], dklen=32)
    return AESGCM(cle).decrypt(base64.b64decode(paquet["iv"]), base64.b64decode(paquet["donnees"]), None)


def preparer(source: str, destination: str, mot_de_passe: str) -> None:
    if not mot_de_passe:
        raise SystemExit("PAGE_MOT_DE_PASSE manquant : publication refusée (jamais de données en clair).")
    if os.path.exists(destination):
        shutil.rmtree(destination)
    os.makedirs(destination)
    for nom in FICHIERS_PAGE:
        shutil.copy2(os.path.join(source, nom), os.path.join(destination, nom))
    with open(os.path.join(source, "donnees.json"), "rb") as f:
        paquet = chiffrer(f.read(), mot_de_passe)
    with open(os.path.join(destination, SORTIE_CHIFFREE), "w", encoding="utf-8") as f:
        json.dump(paquet, f)
    # Sans 404.html, Cloudflare Pages renvoie index.html pour tout fichier absent : on l'empêche
    with open(os.path.join(destination, "404.html"), "w", encoding="utf-8") as f:
        f.write("<!doctype html><meta charset=utf-8><title>Introuvable</title><p>Introuvable.</p>")
    # Garde-fou : aucun fichier de données en clair dans ce qui part en ligne
    publies = set(os.listdir(destination))
    assert "donnees.json" not in publies, "données en clair dans le dossier publié"
    print("Dossier publié prêt : %s (%s)" % (os.path.relpath(destination, RACINE), ", ".join(sorted(publies))))


def main() -> int:
    source = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, "site")
    destination = sys.argv[2] if len(sys.argv) > 2 else os.path.join(RACINE, "publie")
    preparer(source, destination, os.environ.get("PAGE_MOT_DE_PASSE", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
