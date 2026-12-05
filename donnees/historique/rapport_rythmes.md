# Étape 4 — score All-Around attendu (rythme du joueur et contexte du match)

Titulaires restés au moins 60 minutes, 4 championnats. Demi-vie et rétrécissement choisis sur 2024-25, contexte ajusté sur 2023-25, test sur 2025-26 (27988 apparitions avec cotes).

- Réglage retenu : demi-vie de 30 apparitions, rétrécissement équivalent à 450 minutes au rythme du poste.
- Grille (erreur absolue moyenne sur 2024-25) : demi-vie 8 / k 180 : 9.28, demi-vie 8 / k 450 : 9.27, demi-vie 8 / k 900 : 9.32, demi-vie 15 / k 180 : 9.26, demi-vie 15 / k 450 : 9.24, demi-vie 15 / k 900 : 9.28, demi-vie 30 / k 180 : 9.26, demi-vie 30 / k 450 : 9.24, demi-vie 30 / k 900 : 9.25.

## 1. AA du match, à minutes connues (2025-26)

| Méthode | Erreur absolue moyenne | Écart quadratique | R² |
|---|---|---|---|
| Moyenne des 5 derniers matchs (joueurs avec historique) | 10.03 | 13.38 | -0.098 |
| Rythme du joueur, même échantillon | 9.06 | 11.82 | 0.143 |
| Rythme + contexte, même échantillon | 8.82 | 11.50 | 0.188 |
| Rythme + contexte, tous les titulaires | 8.82 | 11.51 | 0.188 |

## 2. Par poste (rythme + contexte)

| Poste | Erreur absolue | R² | Coefficients (attendu, × adversaire, × domicile, × P(victoire)) |
|---|---|---|---|
| Goalkeeper | 8.17 | -0.005 | +0.72, +0.21, -0.15, +0.18 |
| Defender | 11.43 | 0.142 | +0.16, +0.36, +0.11, +1.00 |
| Midfielder | 7.88 | 0.211 | +0.29, +0.38, +0.09, +0.66 |
| Forward | 5.96 | 0.252 | +0.43, +0.31, +0.08, +0.52 |

## 3. Calibrage par tranche d'AA annoncé (rythme + contexte)

| AA annoncé | Apparitions | Annoncé en moyenne | Réalisé en moyenne |
|---|---|---|---|
| –10 | 16530 | 6.4 | 6.4 |
| 10–15 | 7064 | 12.2 | 12.6 |
| 15–20 | 2816 | 17.0 | 17.5 |
| 20–25 | 1033 | 22.1 | 22.0 |
| 25–30 | 364 | 27.1 | 25.7 |
| 30– | 181 | 33.6 | 30.1 |

Limites : l'AA d'un match reste très bruité (un R² modeste est normal) ; la distribution autour de l'attendu et le Decisive Score (buts, passes, clean sheet) viendront ensuite, dans la simulation.

