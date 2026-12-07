364832 apparitions notées
Évalués : 9744 titulaires à 60+ min depuis le 2026-09-15

## Critères 1 et 2 : puissance et forme (score d'un titulaire qui joue 60 min)

| Prédicteur | Erreur absolue | Corrélation | Score réel moyen du top 20 % de la journée |
|---|---|---|---|
| Puissance : moyenne de tous ses matchs depuis 2023 | 14.72 | 0.240 | 57.8 |
| Forme : 10 derniers | 15.14 | 0.210 | 57.4 |
| Forme : 5 derniers | 15.66 | 0.186 | 56.9 |
| Mélange, demi-vie 3 matchs | 14.85 | 0.212 | 57.4 |
| Mélange, demi-vie 5 matchs | 14.79 | 0.226 | 57.7 |
| Mélange, demi-vie 10 matchs | 14.74 | 0.238 | 58.1 |
| Mélange, demi-vie 20 matchs | 14.72 | 0.243 | 58.2 |
| Mélange, demi-vie 40 matchs | 14.71 | 0.243 | 57.9 |
| Mélange, demi-vie 80 matchs | 14.71 | 0.242 | 57.9 |
| Projection officielle Sorare | 14.62 | 0.252 | 58.7 |

(Score réel moyen de tous les évalués : 51.8)

## Poids de la puissance et de la forme ensemble (régression)

score ≈ 13.1 + 0.76 × puissance + 0.09 × (forme 10 − puissance) + 0.02 × (forme 5 − forme 10)
Erreur absolue sur la 2de moitié : 14.72 (puissance seule : 14.73)

## Critère 3 : domicile ou extérieur

- Goalkeeper : domicile +0.4, extérieur +0.3 par rapport au niveau du joueur (écart 0.1)
- Defender : domicile +2.6, extérieur -1.3 par rapport au niveau du joueur (écart 3.9)
- Midfielder : domicile +1.7, extérieur -1.4 par rapport au niveau du joueur (écart 3.1)
- Forward : domicile +1.8, extérieur -1.1 par rapport au niveau du joueur (écart 2.9)
- Écart domicile − extérieur propre à un joueur : corrélation entre 2024-25 et 2025-26 = 0.06 sur 652 joueurs (proche de 0 : l'écart d'un joueur est du hasard, seul l'effet moyen compte)
- Écart par équipe cette saison (domicile − extérieur, par rapport au niveau des joueurs), les plus marqués :
  brighton-hove-albion-brighton-east-sussex +14.5 (52 / 69)
  rennes-rennes +12.0 (50 / 71)
  olympique-lyonnais-lyon +11.5 (61 / 68)
  koln-koln +10.3 (41 / 42)
  leeds-united-leeds-west-yorkshire +10.2 (43 / 52)
  …
  olympique-marseille-marseille -2.0 (60 / 65)
  real-sociedad-donostia-san-sebastian -2.1 (67 / 70)
  lens-avion -3.0 (51 / 53)
  newcastle-united-newcastle-upon-tyne -5.4 (49 / 40)
  liverpool-liverpool -7.1 (60 / 69)
  Real Madrid : +3.4

## Critère 4 : le matchup

Écart au niveau du joueur selon la chance de victoire de son équipe (cotes) :

| Poste | < 25 % | 25–45 % | 45–65 % | > 65 % |
|---|---|---|---|---|
| Goalkeeper | -4.0 (248) | -0.3 (374) | +3.6 (257) | +4.6 (119) |
| Defender | -5.5 (879) | -0.8 (1423) | +4.9 (937) | +8.4 (446) |
| Midfielder | -4.5 (682) | -0.5 (1099) | +2.4 (735) | +5.9 (383) |
| Forward | -3.4 (455) | -0.0 (801) | +2.3 (629) | +3.2 (277) |

Attaquants et milieux vedettes (niveau ≥ 60) face à un adversaire fort (victoire < 40 %), selon ce que
l'adversaire encaisse (moyenne de ses 10 derniers matchs) :

- encaisse peu (< 1 but) : +5.7 sur 14 matchs
- 1 à 1,6 but : -6.5 sur 62 matchs
- encaisse beaucoup (> 1,6) : -9.4 sur 30 matchs
- tous matchs, vedettes ≥ 55, adversaire encaisse peu (< 1 but) : -1.2 sur 183
- tous matchs, vedettes ≥ 55, adversaire 1 à 1,6 but : -1.6 sur 608
- tous matchs, vedettes ≥ 55, adversaire encaisse beaucoup (> 1,6) : -1.1 sur 558

fini

## Notre modèle face à la projection Sorare (7154 titulaires à 60+ min de tes galeries, depuis le 15/09)

- Notre modèle (score s'il est titulaire) : erreur absolue 14.24, corrélation 0.299, biais -0.2
- Projection officielle Sorare : erreur absolue 14.51, corrélation 0.221, biais -3.1
- Puissance seule (demi-vie 20) : erreur absolue 14.68, corrélation 0.212, biais -0.4
- Forme 5 derniers : erreur absolue 15.70, corrélation 0.150, biais -0.1
- Top 20 % de la journée, score réel moyen : notre modèle 59.1, Sorare 57.1, puissance 56.7
