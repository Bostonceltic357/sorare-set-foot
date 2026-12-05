# Étape 4 — modèle des minutes : titularisation et entrée en jeu

Ajustement sur 2023-24 et 2024-25, test sur 2025-26 (jamais utilisée pour l'ajustement). 4 championnats et coupes d'Europe, effectif complet de chaque équipe avant chaque match (346853 lignes). Sections 1 à 3 : matchs de championnat seuls, comparables au modèle sans coupes ; section 5 : matchs de coupe.

## 1. P(titulaire) sur 2025-26

| Méthode | Log loss | Brier | AUC | Titulaires bien trouvés (top 11 par équipe) |
|---|---|---|---|---|
| Titulaire au dernier match (0,05 / 0,95) | 0.5382 | 0.1513 | 0.825 | 76.0 % |
| Part de titularisations sur 5 matchs | 0.4524 | 0.1345 | 0.876 | 72.8 % |
| Modèle | 0.3549 | 0.1126 | 0.913 | 76.8 % |
| Modèle recalé à 11 par équipe | 0.3538 | 0.1123 | 0.914 | 76.8 % |

Calibrage du modèle recalé (quand il annonce p, combien commencent vraiment) :

| Tranche annoncée | Joueurs | Annoncé en moyenne | Réalisé |
|---|---|---|---|
| 0–5 % | 25008 | 1.1 % | 1.2 % |
| 5–20 % | 17311 | 12.3 % | 9.1 % |
| 20–40 % | 11025 | 29.0 % | 30.7 % |
| 40–60 % | 8530 | 50.0 % | 52.3 % |
| 60–80 % | 10747 | 71.0 % | 71.7 % |
| 80–95 % | 14312 | 87.2 % | 87.7 % |
| 95–100 % | 191 | 95.6 % | 93.7 % |

## 2. P(entre en jeu | pas titulaire) sur 2025-26

- Log loss 0.3645, Brier 0.1194, AUC 0.860 (taux réel 21.5 %).

| Tranche annoncée | Joueurs | Annoncé en moyenne | Réalisé |
|---|---|---|---|
| 0–5 % | 23244 | 1.8 % | 1.8 % |
| 5–20 % | 8116 | 11.4 % | 10.3 % |
| 20–40 % | 11105 | 30.0 % | 27.8 % |
| 40–60 % | 10258 | 48.8 % | 49.7 % |
| 60–80 % | 4022 | 67.4 % | 65.9 % |
| 80–95 % | 216 | 83.2 % | 68.1 % |

## 3. Par poste (modèle recalé)

| Poste | Log loss | AUC |
|---|---|---|
| Goalkeeper | 0.1515 | 0.975 |
| Defender | 0.3887 | 0.900 |
| Midfielder | 0.3763 | 0.905 |
| Forward | 0.3797 | 0.895 |

## 4. Poids des indicateurs (P(titulaire), par poste)

| Indicateur | Goalkeeper | Defender | Midfielder | Forward |
|---|---|---|---|---|
| constante | -1.96 | -1.44 | -1.63 | -1.95 |
| titulaire_dernier | +2.15 | +0.86 | +0.68 | +0.70 |
| part_tit_3 | +1.52 | +0.51 | +0.62 | +0.76 |
| part_tit_5 | -2.64 | -4.24 | -4.07 | -4.19 |
| part_tit_10 | +2.12 | +1.83 | +1.71 | +1.63 |
| minutes_5 | +2.64 | +4.95 | +5.48 | +5.84 |
| feuille_dernier | -1.00 | -0.43 | -0.60 | -0.59 |
| absences_suite | -4.02 | -3.97 | -4.35 | -5.08 |
| nouveau | +0.29 | +0.26 | +0.32 | +0.33 |
| anciennete | -0.10 | +0.09 | +0.16 | +0.17 |
| domicile | -0.01 | -0.03 | -0.03 | +0.08 |
| repos | -0.04 | -0.01 | -0.03 | -0.01 |
| coupe | -0.02 | -0.00 | -0.01 | +0.09 |
| minutes_coupe_recente | +0.43 | -0.00 | +0.02 | -0.07 |
| avant_coupe | -0.07 | -0.06 | -0.01 | +0.01 |

## 5. Matchs de coupe d'Europe 2025-26

| Méthode | Log loss | AUC | Top 11 |
|---|---|---|---|
| Part de titularisations sur 5 matchs | 0.5885 | 0.815 | 64.6 % |
| Modèle recalé à 11 | 0.4452 | 0.856 | 66.7 % |

Limites : sans compos probables ni blessures annoncées ; ces apports seront mesurés un par un contre ce modèle de base.

