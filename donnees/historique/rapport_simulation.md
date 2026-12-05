# Étape 4 — simulation de match corrélée

Titulaires restés au moins 60 min, 4 championnats, minutes réelles prises comme hypothèse. Ajustement sur 2023-25, test sur 2025-26 (27988 apparitions, 4000 tirages par match).

## 1. Score moyen

| Méthode | Erreur absolue moyenne |
|---|---|
| Moyenne des 10 derniers matchs (joueurs avec historique) | 14.82 |
| Simulation, même échantillon | 13.77 |
| Simulation, tous | 13.76 |

## 2. P(score ≥ 60) — taux réel 29.9 %

| Méthode | Brier | Log loss |
|---|---|---|
| Part de matchs à 60+ du joueur (rétrécie) | 0.2060 | 0.6023 |
| Simulation | 0.1957 | 0.5774 |

| Tranche annoncée | Apparitions | Annoncé | Réalisé |
|---|---|---|---|
| 0–10 % | 167 | 8.8 % | 12.0 % |
| 10–20 % | 5549 | 16.3 % | 16.2 % |
| 20–30 % | 10298 | 25.0 % | 25.0 % |
| 30–40 % | 7511 | 34.4 % | 34.8 % |
| 40–50 % | 3099 | 44.0 % | 46.2 % |
| 50–60 % | 917 | 54.0 % | 57.5 % |
| 60–80 % | 417 | 66.3 % | 67.6 % |
| 80–100 % | 30 | 84.7 % | 90.0 % |

## 2. P(score ≥ 75) — taux réel 10.4 %

| Méthode | Brier | Log loss |
|---|---|---|
| Part de matchs à 75+ du joueur (rétrécie) | 0.0918 | 0.3295 |
| Simulation | 0.0880 | 0.3103 |

| Tranche annoncée | Apparitions | Annoncé | Réalisé |
|---|---|---|---|
| 0–10 % | 17972 | 5.7 % | 6.5 % |
| 10–20 % | 8201 | 13.6 % | 14.4 % |
| 20–30 % | 1281 | 23.8 % | 26.5 % |
| 30–40 % | 358 | 33.9 % | 38.3 % |
| 40–50 % | 117 | 43.7 % | 48.7 % |
| 50–60 % | 48 | 53.3 % | 56.2 % |

## 3. Corrélation entre deux coéquipiers titulaires

- Réelle (2025-26) : 0.14 ; simulée : 0.17.

## 4. Paramètres

- Part des buts avec passe décisive : 0.71 ; buts par équipe et par match en ligue : 1.49.
- Effet du scénario sur l'AA (par but marqué / encaissé au-delà de l'attendu) : Goalkeeper -0.12 / +0.09; Defender -0.00 / +0.04; Midfielder +0.26 / -0.22; Forward +0.89 / +0.01.

