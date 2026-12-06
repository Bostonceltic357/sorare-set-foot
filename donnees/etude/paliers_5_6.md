# Paliers 5 et 6 : ce qui fait passer, ce que le modèle ne voit pas

Périodes : set_2526 (2026-03-01 → 2026-05-01); set_precedent (2026-08-28 → 2026-10-30); set_actuel (2026-10-30 → 2026-12-06). Galerie actuelle comme réserve de cartes pour toutes les périodes ; projections d'avant-match du modèle actuel, ajusté chaque fois sur les seuls matchs d'avant la période.

## En bref (lecture du 06/12/2026)

- **440 est presque toujours atteignable après coup** avec ta galerie : sur 42 blocs de matchs, 40 avaient des compos au-dessus de 440, et 35 au-dessus de 480. Mais chacune de ces compos avait une très faible chance avant les matchs : 0,4 % en médiane, et seulement 3 % d'entre elles dépassaient 5 %. Les compos gagnantes viennent de matchs exceptionnels (+35 points par joueur sur sa projection), impossibles à repérer à l'avance.
- **Aucun motif ne se répète** sur les trois périodes une fois le modèle corrigé : poste, lieu, cote, adversaire, buts attendus, forme et fréquence des 80+ sont pris en compte au bon niveau. Le capitaine défenseur des compos gagnantes (63 %) est un effet après coup, pas une règle.
- **La meilleure compo du modèle** annonçait 3 à 8 % de chances par bloc : 1 seule est passée sur 38, pour 1,6 attendue. Les chances annoncées sont donc justes.
- **Tendances faibles, pas encore assez nettes pour corriger** : un joueur dont le L10 dépasse sa projection de 5 à 10 points fait en moyenne 2 points de moins que sa projection, c'est-à-dire que le L10 surestime encore plus ; les joueurs à 20–35 % de 80+ passés ont 3 à 4 points de moins de 75+ que prévu ; les défenseurs sont surestimés d'environ 1 point.
- **Erreur corrigée grâce à l'étude** : le recalage par poste du 05/12 avait été réglé sur les seuls titulaires ayant joué 80 minutes, ce qui gonflait les scores d'environ 2,5 points (un joueur remplacé tôt a souvent fait un mauvais match). Il est maintenant réglé sur tous les titulaires.

## 1. Les compos qui ont vraiment passé 440 et 480

Pour chaque bloc de matchs (vendredi–lundi ou mardi–jeudi), toutes les compos de ta galerie qui ont dépassé la cible avec les vrais scores, et la chance que le modèle leur donnait avant les matchs. Joueurs titulaires seulement, premier match du bloc.

| Période | Blocs | Blocs où 440 était atteignable | Compos ≥ 440 (moyenne par bloc gagnable) | Blocs où 480 était atteignable | Chance modèle des compos ≥ 440 (médiane) | Meilleure compo du modèle : chance annoncée / passée réellement |
|---|---|---|---|---|---|---|
| set_2526 | 15 | 15 | 165058 | 14 | 0.2 % | 2.6 % / 0 sur 15 |
| set_precedent | 17 | 16 | 313986 | 14 | 0.7 % | 4.2 % / 1 sur 16 |
| set_actuel | 10 | 9 | 274498 | 7 | 0.5 % | 7.8 % / 0 sur 7 |

### Portrait des compos gagnantes (440+)

- 7395 compos gagnantes étudiées. Plus grand groupe de joueurs d'un même match : 1 joueur(s) : 52 %, 2 joueur(s) : 43 %, 3 joueur(s) : 5 %, 4 joueur(s) : 0 %.
- Capitaine (meilleur vrai score) : Defender 63 %, Forward 20 %, Midfielder 17 %, Goalkeeper 0 %.
- Un joueur de compo gagnante fait en moyenne +35 points de plus que sa projection. Par poste : Goalkeeper +30, Defender +39, Midfielder +35, Forward +35.
- Chance que le modèle donnait à ces compos : médiane 0.4 %, 3 % d'entre elles au-dessus de 5 %.

### Motifs confirmés

- Aucun.

## 2. Ce que les projections n'avaient pas vu

Titulaires de toutes les équipes. Pour chaque critère connu avant le match : écart moyen entre vrai score et projection, et fréquence réelle de 75+ face à celle annoncée. **Motif confirmé** = même sens, au moins 3 points d'écart moyen ou 4 points de fréquence de 75+, sur toutes les périodes.

### Poste

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| gardien | 674, +0.3, 11/9 % | 906, -0.0, 12/10 % | 526, -0.1, 12/10 % |
| défenseur | 2779, -1.1, 10/12 % | 3670, -0.7, 11/13 % | 2138, -1.6, 11/13 % |
| milieu | 2177, +0.3, 9/10 % | 3036, +0.2, 11/10 % | 1779, +0.7, 11/11 % |
| attaquant | 1784, -0.5, 11/11 % | 2354, +0.5, 12/11 % | 1343, +0.2, 12/11 % |

### Lieu

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| extérieur | 3707, -0.9, 8/9 % | 4983, -0.3, 10/10 % | 2893, -0.8, 10/11 % |
| domicile | 3707, +0.0, 11/12 % | 4983, +0.2, 13/12 % | 2893, +0.0, 12/13 % |

### P(victoire)

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| 0 à 0.3 | 2673, -1.1, 5/7 % | 3674, -1.2, 6/7 % | 2167, -1.1, 6/7 % |
| 0.3 à 0.5 | 3069, -0.5, 9/11 % | 3652, +0.3, 11/10 % | 2035, -0.1, 12/11 % |
| 0.5 à 0.65 | 1155, +0.3, 15/15 % | 1529, +0.9, 17/15 % | 913, +0.9, 16/16 % |
| 0.65 à 1.01 | 517, +1.3, 24/21 % | 1111, +1.0, 24/23 % | 671, -0.4, 19/23 % |

### Buts attendus de l'équipe

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| 0 à 1 | 1397, -1.3, 4/6 % | 3201, -0.9, 5/6 % | 1694, -0.6, 6/6 % |
| 1 à 1.4 | 2794, -0.7, 8/8 % | 3531, -0.3, 10/10 % | 1991, -0.6, 10/10 % |
| 1.4 à 1.8 | 1848, -0.3, 10/12 % | 1496, +1.2, 17/14 % | 1023, +0.8, 16/14 % |
| 1.8 à 9 | 1375, +0.8, 19/18 % | 1738, +0.7, 21/21 % | 1078, -0.5, 18/21 % |

### Adversaire (AA concédé au poste)

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| 0 à 0.9 | 2419, -1.4, 8/10 % | 2614, +0.1, 11/10 % | 1312, -1.1, 9/9 % |
| 0.9 à 1 | 1966, -0.4, 10/11 % | 2235, -0.1, 11/11 % | 1250, +0.4, 12/11 % |
| 1 à 1.1 | 1648, -0.1, 9/11 % | 2362, -0.3, 11/12 % | 1478, +0.2, 11/12 % |
| 1.1 à 9 | 1381, +0.8, 13/12 % | 2755, -0.1, 13/13 % | 1746, -0.9, 13/14 % |

### L10 moins projection

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| -99 à -5 | 1978, -0.2, 11/12 % | 2885, +0.8, 14/13 % | 1640, -0.2, 12/14 % |
| -5 à 0 | 2548, -0.1, 10/10 % | 2871, +0.2, 11/11 % | 1820, +0.1, 11/11 % |
| 0 à 5 | 1978, -0.6, 9/10 % | 2229, -0.7, 11/11 % | 1512, -0.5, 12/11 % |
| 5 à 10 | 641, -1.7, 9/11 % | 769, -2.6, 10/12 % | 455, -2.4, 10/12 % |
| 10 à 99 | 87, -6.1, 2/11 % | 174, -1.3, 16/11 % | 102, -1.4, 14/13 % |

### Forme : L5 moins L10

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| -99 à -8 | 467, -0.8, 13/14 % | 476, -0.7, 16/14 % | 397, -2.2, 11/14 % |
| -8 à 0 | 2921, -0.6, 10/11 % | 3231, -0.9, 11/12 % | 2099, -0.2, 12/12 % |
| 0 à 8 | 3375, -0.4, 9/10 % | 4612, +0.4, 12/11 % | 2634, -0.5, 11/11 % |
| 8 à 99 | 469, -0.6, 11/13 % | 609, +1.0, 17/15 % | 399, +1.3, 18/15 % |

### 80+ dans les 15 derniers matchs

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| 0 à 0.07 | 4832, +0.1, 8/8 % | 4943, +0.6, 10/9 % | 3148, +0.3, 10/9 % |
| 0.07 à 0.2 | 1193, -1.7, 12/13 % | 1587, -1.1, 14/14 % | 965, -1.6, 12/14 % |
| 0.2 à 0.35 | 790, -2.2, 18/21 % | 1053, -2.8, 18/22 % | 778, -2.0, 19/22 % |
| 0.35 à 1.01 | 86, -1.4, 36/38 % | 108, -1.1, 45/43 % | 79, -1.2, 38/42 % |

### Projection du modèle

| Tranche | set_2526 : n, écart moyen, 75+ réel/annoncé | set_precedent : n, écart moyen, 75+ réel/annoncé | set_actuel : n, écart moyen, 75+ réel/annoncé |
|---|---|---|---|
| 0 à 45 | 1526, +0.7, 4/4 % | 2111, +0.6, 4/4 % | 1192, +1.1, 5/4 % |
| 45 à 52 | 3545, -0.5, 8/8 % | 4395, +0.3, 9/8 % | 2400, +0.0, 9/8 % |
| 52 à 60 | 1901, -1.1, 14/16 % | 2676, -0.9, 16/16 % | 1681, -1.4, 14/16 % |
| 60 à 68 | 374, -1.2, 28/28 % | 633, -1.8, 24/27 % | 418, -2.1, 23/27 % |
| 68 à 101 | 68, -1.2, 41/41 % | 151, -0.0, 48/45 % | 95, -1.6, 43/45 % |
