# Étape 1 — faisabilité des données foot

Lancé le 2026-12-03 18:37 UTC, API anonyme, sans identifiant de compte.

## 1. Schéma

- Introspection refusée en anonyme : oui (schéma lu sur https://api.sorare.com/graphql/schema)
- `PlayerGameScore` : 16/16 champs attendus présents
- `StatScore` : 5/5 champs attendus présents
- `PlayerGameStats` : 12/12 champs attendus présents
- `Game` : 11/11 champs attendus présents
- `FootballTeamGameStats` : 6/6 champs attendus présents
- `Player` : 5/5 champs attendus présents
- `CardSet` : 4/4 champs attendus présents
- `CareerStep` : 6/6 champs attendus présents

## 2. Set foot en cours

- Divination (`divination`) : du 2026-10-30 au 2027-01-07, dernier match 2027-01-06
- Compétitions : ligue-1-fr, laliga-es, bundesliga-de, premier-league-gb-eng
- Journées (`matchdays`) : 55, journée en cours 2026-12-03
- Éditions de cartes : divination_standard_base, divination_shiny_base, divination_shiny_variant_1, divination_shiny_variant_2, divination_holo_base, divination_holo_variant_1, divination_holo_variant_2, divination_full_art_base

## 3. Matchs passés depuis le 1er juillet 2023

| Compétition | 2023-24 | 2024-25 | 2025-26 | 2026-27 |
|---|---|---|---|---|
| ligue-1-fr | 305 | 305 | 305 | 108 |
| laliga-es | 380 | 380 | 380 | 141 |
| bundesliga-de | 306 | 306 | 306 | 99 |
| premier-league-gb-eng | 379 | 380 | 380 | 129 |

Total : 4589 matchs joués. Extraction complète : 3 requêtes par match, soit ~13767 requêtes (~229 min à 1.0 s par requête).

## 4. Contrôle détaillé (3 matchs par compétition et par saison)

| Saison | Matchs | Joueurs ayant joué | Avec détail | total = poids × valeur | AA = somme | score = D + AA | Titulaires | Placement | Compo | Cotes 1X2 | Cote CS | Projection Sorare | Barème |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 12 | 373 | 100 % | 100 % | 100 % | 100 % | 71 % | 100 % | 100 % | 0 % | 0 % | 0 % | v7 : 769 |
| 2024-25 | 12 | 368 | 100 % | 100 % | 100 % | 100 % | 72 % | 100 % | 100 % | 0 % | 0 % | 0 % | v7 : 754 |
| 2025-26 | 12 | 383 | 100 % | 100 % | 100 % | 100 % | 69 % | 100 % | 100 % | 67 % | 67 % | 99 % | v7 : 779 |
| 2026-27 | 12 | 375 | 100 % | 100 % | 100 % | 100 % | 70 % | 100 % | 100 % | 100 % | 100 % | 100 % | v7 : 728 |

- Cotes 1X2 Sorare : somme des 3 probabilités entre 1.00 et 1.00 (1,00 = sans marge).

## 5. Barème observé

- 139 couples poste × stat AA lus (fichier bareme_observe.csv).
- Poids différents d'une saison à l'autre : aucun. Sorare renvoie l'historique avec un barème unique : à vérifier contre un score réel vu à l'époque.

## Coût

- Requêtes réseau : 0 (+ 241 lues dans le cache), 429 reçus : 0, complexité max : — / 500.
