# Audit de l'assistant Set foot — 06/12/2026

But de l'outil : gagner le plus d'euros possible sur un set (paliers 5 et 6, 100 € et 1 000 €), sur 3 comptes.
Cet audit dit ce que l'assistant vaut vraiment, ce qui est faux ou pas prouvé, et où se trouve l'argent.
Mesures faites le 06/12 sur les 3 galeries (lues dans l'API anonyme de Sorare) et les matchs des 8 jours à venir.

## En bref

1. **L'argent est dans les éditions, pas dans les pronostics.** Avec les bonus d'édition, le compte de Martin vaut
   environ 135 € par set d'après le modèle ; avec les mêmes cartes sans bonus, 15 €. Le constat vaut aussi pour Marie
   (67 € contre 26 €) et William (48 € contre 29 €).
2. **À 440 points, chaque point compte double.** Mesuré sur 104 compos de tes 3 galeries : +5 points de total
   multiplient la chance par 1,2, et +10 points par 1,47. C'est vrai dans les deux sens : un biais de 1 à 2 points
   par joueur suffit à gonfler les chances annoncées de 25 à 50 %. Les mesures montrent que c'est probablement le
   cas.
3. **Le backtest ne teste pas l'assistant que tu utilises.** Il joue sans les compos officielles, choisit des
   remplaçants, et n'a jamais rejoué les seuils réglés aujourd'hui (85 %, 70 %, 48 h, 8 jours). Le dernier test
   complet de la stratégie date donc d'avant ces changements.
4. **Les pronostics ne feront pas gagner beaucoup plus.** L'étude des paliers 5 et 6 n'a trouvé aucun motif
   répétable. Les leviers sont ailleurs : galerie, calibrage, discipline sur les vies, fonctionnement fiable.
5. **Ordre de grandeur honnête** : environ 250 € par set pour les 3 comptes selon le modèle, plutôt **150 à 200 €**
   une fois corrigée la surestimation probable des chances. Pour la fin de ce set (jusqu'au 07/01) : environ 110 €
   selon le modèle, plutôt 70 à 90 €. L'écart entre les sets est très large : la plupart
   des sets rapportent 0 ou 100 € par compte, et le palier 6 décide de tout quand il passe.

## 1. Ce que vaut l'assistant aujourd'hui

Meilleure chance d'une compo, tous créneaux des 8 prochains jours. Espérance en euros, calculée par la même
programmation dynamique que les conseils : on joue au mieux, les créneaux au-delà des 8 jours ressemblent à ceux de
cette semaine, et le plateau repart au palier 1 après chaque palier 6 réussi. Set complet : 69 jours (30/10 → 07/01),
en partant du palier 1 avec 4 vies. Reste du set : du 06/12 au 07/01, depuis l'état actuel de chaque compte.

| Compte | Cartes | Cartes +15 % ou plus | Chance au palier 5 | Chance au palier 6 | Set complet | Même galerie sans bonus | Reste du set (état actuel) |
|---|---|---|---|---|---|---|---|
| William | 1 425 | 22 (dont Kang-in Lee +30 %) | 6,3 % | 0,9 % | 48 € | 29 € | 26 € (palier 5, 1 vie) |
| Martin | 1 299 | 15 (dont 9 à +20 % : Igor Thiago, Leno, Lammens…) | 13,6 % | 4,1 % | 135 € | 15 € | 54 € (palier 2) |
| Marie | 1 238 | 6 (dont Undav +30 %, Vicente +20 %) | 7,2 % | 1,7 % | 67 € | 26 € | 30 € (palier 2) |

À lire avec prudence :
- **Une seule semaine de matchs sert de modèle à tout le set.** Si Igor Thiago ou Undav ne jouent pas les semaines
  suivantes, l'espérance de leur compte chute. Elle peut varier du simple au double d'une semaine à l'autre.
- **Ces euros supposent que les chances annoncées sont justes.** La section 2.1 montre qu'elles sont plutôt trop
  hautes dans la zone qui compte.
- **Quand tu es au palier 5 ou 6, une vie vaut cher.** Pour William (palier 5), ce qu'il reste du set vaut 26 €
  avec 1 vie et 35 € avec 4 vies : une vie au palier 5 vaut environ 3 €. Pour Martin, c'est 60 € à 90 €, soit
  10 € la vie, et 80 € à 144 € au palier 6, soit 20 € la vie.
- **Les paliers 1 à 4 ne valent presque rien en eux-mêmes** : au palier 2, une vie de plus ou de moins ne change
  presque rien. Ils ne servent qu'à atteindre le palier 5 vite, pour avoir le plus d'essais possible avant le 07/01.

## 2. Autocritique : ce qui est faux, fragile ou pas prouvé

Classé par effet sur l'argent gagné.

### 2.1 Les chances sont probablement surestimées là où se prennent les décisions (effet fort)

Les signes concordent :
- **Calibrage du backtest** (8 213 compos) : quand le modèle annonce 5 à 10 %, la compo passe dans 4,2 % des cas
  au lieu de 7,1 %. C'est justement la zone du palier 5.
- **Les joueurs les mieux projetés font moins que prévu, sur les trois périodes étudiées.** Ceux projetés à 52–68
  points font en moyenne 1 à 2 points de moins que leur projection. Ceux qui ont 20–35 % de 80+ dans leurs 15
  derniers matchs font 75+ dans 18–19 % des cas au lieu de 21–22 %. Ce sont précisément les joueurs des compos à 440.
- **Les 5 joueurs d'une compo cumulent ce biais** : 5 à 10 points de trop sur le total. Avec l'effet mesuré
  (×1,2 pour 5 points, ×1,47 pour 10), la chance est gonflée d'environ ×1,25 à ×1,5. C'est l'ordre de grandeur
  du calibrage observé (7,1 % annoncés pour 4,2 % réalisés).
- J'ai écrit le 06/12 que « les chances annoncées sont justes », sur 1 compo passée pour 1,6 attendue. Sur 38
  essais, c'est compatible avec à peu près n'importe quoi entre 0,1 % et 14 %. **Cette phrase était trop
  affirmative.**

Ce que ça coûte : le moteur croit le palier 5 un peu plus facile qu'il ne l'est. Il pose donc un peu trop tôt,
et brûle des vies qui valent 3 à 4 € chacune au palier 5.

### 2.2 Le backtest ne rejoue pas l'assistant réel (effet fort sur la confiance)

- **Le backtest n'applique aucun seuil de titularisation.** Sur 31 équipes jouées par l'assistant, 10 avaient un
  joueur à 0 point, et 5 fois c'était le capitaine. L'assistant réel ne retient que des titulaires probables : le
  backtest décrit donc un autre outil.
- **Il ne sait pas qu'on pose après les compos officielles**, ni que seul le premier créneau d'une compo est figé
  avec les titulaires connus.
- **Les réglages du 06/12 n'ont jamais été rejoués** : 85 %, 70 % au-delà de 48 h, onzes RotoWire ignorés au-delà
  de 48 h, horizon de 8 jours. Le même jour, la chance de la compo de mardi est passée de 5 % à 2 %, puis à 6 %,
  au fil de mes corrections. C'est le signe d'un conseil qui dépend trop de réglages choisis à la main.
- **Les 11 niveaux gagnés par l'assistant dans le backtest** (contre 12 pour toi) ne prouvent rien sur l'outil
  actuel.

### 2.3 Peu de vérifications, et pas de données mises de côté (effet moyen)

- **Le cahier des charges demandait une saison gardée de côté**, jamais touchée pendant les réglages. Ça n'a pas
  été tenu. Les recalages par poste, le plafond et l'écart AA ont été choisis en regardant les mêmes périodes que
  celles qui servent à les juger.
- **Comparaison avec le L10 : un seul week-end.** Écart moyen de 15,2 points pour l'assistant contre 15,8 pour le
  L10. L'avantage est mince, et un seul week-end ne prouve rien.
- **Aucune vérification n'est automatique.** Le journal des prévisions existe, mais personne ne le relit.
  Sur GitHub, il est gardé dans un cache qui disparaît après 7 jours sans passage.

### 2.4 Hypothèses économiques jamais vérifiées (effet moyen sur les décisions jouer ou attendre)

- **Fin du set** : supposée au 31/12 jusqu'au 06/12, corrigée au 07/01 depuis ta réponse. La valeur d'attendre
  était sous-estimée d'une semaine.
- **3,3 créneaux par jour au-delà des 8 jours connus**, mesuré sur le passé. Les trêves internationales et les fêtes
  changent tout.
- **Paliers 1 à 4 comptés à presque 0 €** (gemme à 0,02 €, essence à 0 €). Or les gemmes ouvrent des packs, et un
  pack peut donner une carte à +20 ou +30 % : pour le foot, une gemme vaut sans doute bien plus que 0,02 €.
  Voir le levier 1.
- **Plateau rejouable** : il repart au palier 1 après le palier 6, sans limite. Le moteur le prend déjà en compte.

### 2.5 L'optimiseur rate parfois la meilleure compo (effet faible à moyen)

J'ai comparé la recherche actuelle à une recherche relancée de 40 points de départ différents, sur les 6
créneaux les plus prometteurs par compte :
- **Sur la meilleure compo de la semaine, aucun écart.**
- **Sur les autres créneaux, jusqu'à +1,4 point de chance** (de 4,5 % à 5,9 %, de 2,0 % à 2,9 %).

Cet écart est un maximum : choisir la meilleure de 41 recherches favorise un peu le hasard.

### 2.6 Données des compos (effet moyen, surtout en semaine)

- **RotoWire ne couvre ni l'Europa League, ni la Conference League, ni la Ligue des nations.** Pour ces matchs,
  seul le modèle décide qui est titulaire, jusqu'aux compos officielles.
- **Le rapprochement des noms RotoWire est approximatif.** Les noms non trouvés sont listés dans la fiche, mais
  personne ne les lit.
- **Les compos officielles ne sont lues que dans les 3 heures avant le match.** C'est voulu, mais la veille doit
  donc partir au bon moment. Elle n'a encore jamais tourné en vrai.

### 2.7 Fonctionnement (effet fort si ça casse, aujourd'hui inconnu)

- **La chaîne complète n'a jamais tourné en vrai** : passage sur GitHub, publication chiffrée, onglet Foot, relance
  depuis la page, veille. Le premier passage est en cours.
- **Si le cache GitHub est perdu** (7 jours sans passage), il faut 9 h de relevé pour reconstruire l'historique.
- **Le dépôt est public** : les journaux de prévisions et les noms des joueurs de tes galeries sont visibles par
  tous. Ce n'est pas un problème de sécurité (Sorare les montre déjà), mais c'est un choix à garder en tête.
- **Le dépôt contient du code NBA recopié et jamais utilisé** (planificateur, contrôles, budgets…). C'est du bruit
  qui rend le projet plus dur à relire.

### 2.8 Ma façon de travailler

- **J'ai changé le 06/12 des réglages qui décident des conseils** (seuils, horizon, RotoWire) **sans les rejouer
  sur le passé.** Chaque changement était raisonnable, mais aucun n'est mesuré.
- **Sur tes remarques à propos des projections, j'ai d'abord trop concédé**, avant de vérifier sur les données.
  La bonne réponse était de mesurer d'abord. L'étude des paliers a d'ailleurs trouvé une vraie erreur (recalage
  réglé sur les seuls titulaires de 80 minutes), qu'une vérification plus tôt aurait évitée.
- **Les chiffres affichés restent durs à lire.** Une « projection » de 60 ne dit pas qu'un joueur peut faire 90.
  La chance de 75+ et la chance de passer sont les seuls chiffres qui comptent pour décider.

## 3. Leviers pour gagner plus

Classés par gain espéré, puis par effort.

| # | Levier | Gain espéré | Effort |
|---|---|---|---|
| 1 | Valeur des cartes et des packs : quelles cartes et quelles éditions augmentent le plus l'espérance de chaque compte | Fort : les éditions font de 35 à 85 % de la valeur des comptes | Moyen, l'outil NBA existe (valeur_cartes.py) |
| 2 | Recaler les chances annoncées sur le backtest et le journal | Fort : moins de vies brûlées au palier 5 | Faible |
| 3 | Backtest fidèle à l'assistant réel, puis régler les seuils sur les données | Fort sur la fiabilité de tous les conseils | Moyen |
| 4 | Donner la priorité au compte de Martin | Fort et immédiat : il vaut 2 à 3 fois les autres | Nul |
| 5 | Préférer les équipes jouées sur un seul créneau, posées après les compos officielles | À mesurer : risque d'absence nul, mais moins de choix | Faible une fois le levier 3 fait |
| 6 | Optimiseur à plusieurs départs | Jusqu'à +1 point de chance sur certains créneaux | Faible |
| 7 | Vérification automatique du journal et recalage chaque semaine | Moyen, et ça empêche les dérives | Moyen |
| 8 | Repérer les remplaçants qui deviennent titulaires (blessure d'un titulaire) | Faible à moyen | Moyen |

Détails :

1. **Valeur des packs et des gemmes.** On ne choisit pas ses cartes, mais on choisit combien de packs ouvrir, et
   avec quoi : gemmes, or ou argent. L'outil simulerait des ouvertures de packs sur chaque compte, comme
   valeur_gemme.py le fait pour la NBA. Il dirait :
   - ce qu'un pack ajoute en moyenne à l'espérance de chaque compte ;
   - donc ce que vaut une gemme pour le foot ;
   - et à partir de quel prix un pack payé en argent est rentable.

   Ça change aussi la valeur des paliers 3 et 4 (10 et 30 gemmes), et donc la stratégie de montée. Il faudra la
   composition des packs : raretés, éditions et leurs chances d'apparition.
2. **Recalage des chances.** Corriger la courbe « annoncé → réalisé » mesurée sur les 8 213 compos du backtest,
   puis sur le journal réel au fil des semaines. Cela change directement le choix entre jouer et attendre au
   palier 5.
3. **Backtest fidèle.** Rejouer le set :
   - avec les vrais titulaires du premier créneau, connus une heure avant le match ;
   - avec les seuils réels, et en comparant plusieurs réglages ;
   - en recomptant les niveaux et les euros.

   C'est la seule façon de savoir si 85 % / 70 % / 48 h / 8 jours sont de bons choix, plutôt que de le croire.
4. **Le compte de Martin.** Sa galerie a le plus de cartes fortes sur des joueurs qui marquent.
   - S'il faut choisir où passer ton temps (vérifier une compo, être là à l'heure de la veille), c'est là.
   - Dans la page, son onglet mérite plus d'attention que les deux autres.
5. **Équipes d'un seul créneau.** Posée après les compos officielles, une équipe entière sur un créneau n'a aucun
   risque d'absence. Une équipe sur plusieurs créneaux garde ce risque pour ses joueurs suivants. Le moteur pèse
   déjà les deux options, mais avec des chances non recalées : à remesurer après les leviers 2 et 3.
6. **Optimiseur.** Plusieurs points de départ, mesure de la chance sur un troisième jeu de tirages pour ne pas
   favoriser le hasard.
7. **Vérification automatique.** Chaque lundi :
   - relire les prévisions du week-end et les comparer aux vrais scores ;
   - afficher l'écart dans la page ;
   - recaler les chances.

   C'est ce qui fait progresser l'assistant NBA.
8. **Opportunités.** Quand un titulaire est forfait, son remplaçant voit sa chance de jouer monter d'un coup. C'est
   rare, mais gratuit à repérer.

**Ce qui ne marchera pas** : chercher des motifs dans les compos gagnantes passées (l'étude n'en a trouvé aucun
sur trois périodes), ou suivre le L10, qui surestime déjà les joueurs en forme.

## 4. Plan proposé

1. **Cette semaine, sans code** : vérifier que le premier passage réel, l'onglet Foot, la relance depuis la page et
   la veille de mardi marchent. Régler l'état de Martin et de Marie dans la page.
2. **Leviers 2, 3 et 6 ensemble** : backtest fidèle, recalage des chances, optimiseur. Ils se mesurent l'un
   l'autre. Ensuite seulement, retoucher les seuils, sur les données.
3. **Levier 7** : vérification automatique hebdomadaire.
4. **Levier 1** : valeur des cartes et des packs, une fois tes réponses aux questions ci-dessous connues.
5. **Ménage** : retirer le code NBA inutilisé du dépôt foot.

## 5. Réponses reçues le 06/12

1. **Cartes** : packs gratuits, et packs achetés avec gemmes, or ou argent. Aucune carte précise ne s'achète.
2. **Fin du set** : 07/01/2027. Corrigé dans config.yaml et partout ailleurs.
3. **Après le palier 6**, le plateau repart au palier 1 et se rejoue sans limite. Le moteur le faisait déjà.
4. **Martin et Marie** : palier 2. Leur état est à régler dans l'onglet Foot de la page.

Reste à trouver : la composition des packs foot (raretés, éditions, chances d'apparition) et leur prix en gemmes,
en or et en euros.
