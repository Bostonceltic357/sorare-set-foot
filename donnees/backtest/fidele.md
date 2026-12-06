# Backtest fidèle : calibrage, marge et parcours

Compos réelles au premier créneau, modèle réajusté chaque semaine, suite vue comme l'assistant la voit. Périodes : set_2526 (2026-03-01 → 2026-05-01), set_precedent (2026-08-28 → 2026-10-30), set_actuel (2026-10-30 → 2026-12-06). Galeries : les 3 comptes (cartes disponibles à leur date de création). Toutes les équipes construites comptent (82685), qu'elles aient été jouées ou non ; elles partagent des joueurs, l'échantillon est moins riche que son nombre.

## Sans marge

| Chance annoncée | Équipes | Annoncée | Réalisée |
|---|---|---|---|
| 0–2 % | 27461 | 0.4 % | 0.2 % |
| 2–5 % | 7280 | 3.3 % | 2.6 % |
| 5–10 % | 7091 | 7.3 % | 5.4 % |
| 10–20 % | 7427 | 14.3 % | 12.4 % |
| 20–40 % | 8283 | 29.1 % | 25.2 % |
| 40–60 % | 6554 | 50.4 % | 44.4 % |
| 60–80 % | 9154 | 70.5 % | 65.2 % |
| 80–100 % | 9435 | 88.2 % | 85.2 % |

## Marge ajustée sur les autres périodes, testée sur chacune

| Période testée | Marge ajustée sur les autres | Vraisemblance sans / avec | P5 annoncée sans / avec / réalisée | P6 annoncée sans / avec / réalisée |
|---|---|---|---|---|
| set_2526 | δ = +8 +0.01 × (cible − 360) | -0.2870 / -0.2839 | 1.14 / 0.74 / 0.57 % | 0.11 / 0.06 / 0.13 % |
| set_precedent | δ = +7 +0.01 × (cible − 360) | -0.3012 / -0.2966 | 1.96 / 1.41 / 0.99 % | 0.27 / 0.17 / 0.13 % |
| set_actuel | δ = +9 +0.00 × (cible − 360) | -0.2974 / -0.2994 | 1.86 / 1.27 / 1.07 % | 0.25 / 0.15 / 0.07 % |

Sur toutes les périodes : δ = +8 +0.01 × (cible − 360) (marges par palier : 1 : +7, 2 : +7, 3 : +8, 4 : +8, 5 : +9, 6 : +9).

### Par palier, chance moyenne annoncée

| Palier | Équipes | Réalisée | sans marge | avec marge |
|---|---|---|---|---|
| 1 (260) | 12778 | 78.78 % | 82.38 % | 78.65 % |
| 2 (300) | 13495 | 52.06 % | 57.24 % | 52.42 % |
| 3 (360) | 13932 | 18.20 % | 20.85 % | 17.35 % |
| 4 (400) | 14046 | 5.57 % | 7.22 % | 5.60 % |
| 5 (440) | 14161 | 0.85 % | 1.63 % | 1.11 % |
| 6 (480) | 14273 | 0.12 % | 0.21 % | 0.12 % |

### Calibrage avec la marge

| Chance annoncée | Équipes | Annoncée | Réalisée |
|---|---|---|---|
| 0–2 % | 30318 | 0.4 % | 0.4 % |
| 2–5 % | 7250 | 3.3 % | 3.3 % |
| 5–10 % | 6929 | 7.2 % | 7.4 % |
| 10–20 % | 6971 | 14.5 % | 15.0 % |
| 20–40 % | 7757 | 29.1 % | 30.0 % |
| 40–60 % | 6867 | 50.5 % | 50.3 % |
| 60–80 % | 9306 | 70.2 % | 69.9 % |
| 80–100 % | 7287 | 87.4 % | 87.1 % |

## Parcours rejoués (départ palier 1, 4 vies)

Vrais scores : un seul parcours, très dépendant de la chance. Rejeux : 500 parcours où chaque équipe passe avec sa chance recalée (marge sur toutes les périodes), la meilleure estimation de ce qu'on peut attendre. Fin du set : 07/01/2027 pour le set actuel, fin de la période pour les autres (parcours hypothétiques : cartes actuelles supposées disponibles).

| Période | Galerie | Moteur | Paliers gagnés 1→6, vrais scores | € vrais scores | € moyens des rejeux | Paliers 5 / 6 moyens des rejeux |
|---|---|---|---|---|---|---|
| set_2526 | compte1 | sans marge | 8 7 3 1 0 0 | 1 | 20.7 | 0.15 / 0.004 |
| set_2526 | compte1 | avec marge | 8 7 3 1 0 0 | 1 | 26.6 | 0.17 / 0.008 |
| set_2526 | compte2 | sans marge | 11 9 5 0 0 0 | 1 | 8.5 | 0.05 / 0.002 |
| set_2526 | compte2 | avec marge | 9 7 4 1 0 0 | 1 | 8.9 | 0.06 / 0.002 |
| set_2526 | compte3 | sans marge | 8 8 4 2 0 0 | 2 | 20.9 | 0.18 / 0.002 |
| set_2526 | compte3 | avec marge | 6 6 5 1 0 0 | 2 | 17.3 | 0.14 / 0.002 |
| set_actuel | compte1 | sans marge | 2 2 2 2 0 0 | 2 | 28.4 | 0.21 / 0.006 |
| set_actuel | compte1 | avec marge | 2 2 2 2 0 0 | 2 | 32.8 | 0.24 / 0.008 |
| set_actuel | compte2 | sans marge | 4 3 2 1 0 0 | 1 | 12.1 | 0.09 / 0.002 |
| set_actuel | compte2 | avec marge | 3 3 2 1 0 0 | 1 | 17.4 | 0.17 / 0.000 |
| set_actuel | compte3 | sans marge | 2 2 2 1 0 0 | 1 | 10.8 | 0.10 / 0.000 |
| set_actuel | compte3 | avec marge | 2 2 2 1 0 0 | 1 | 7.4 | 0.07 / 0.000 |
| set_precedent | compte1 | sans marge | 8 8 4 2 0 0 | 2 | 98.4 | 0.58 / 0.038 |
| set_precedent | compte1 | avec marge | 5 4 4 2 1 0 | 102 | 87.8 | 0.52 / 0.034 |
| set_precedent | compte2 | sans marge | 13 12 6 0 0 0 | 1 | 29.5 | 0.22 / 0.006 |
| set_precedent | compte2 | avec marge | 7 7 4 1 0 0 | 1 | 30.3 | 0.23 / 0.006 |
| set_precedent | compte3 | sans marge | 8 7 6 3 0 0 | 3 | 32.2 | 0.24 / 0.006 |
| set_precedent | compte3 | avec marge | 9 6 4 1 0 0 | 1 | 30.8 | 0.23 / 0.006 |
