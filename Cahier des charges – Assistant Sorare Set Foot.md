# Cahier des charges – Assistant Sorare Set Foot

## 1. Contexte et objectif

Tu as déjà construit l'assistant Set NBA (projections RotoWire corrigées, moteur de décision tenant compte des paliers, des vies et des fenêtres à venir, 3 comptes suivis). Objectif : un équivalent pour le mode Set football, **100 % gratuit**, sans projection externe type RotoWire. L'assistant doit (1) projeter la distribution du score Sorare de chaque joueur, (2) choisir les lineups, (3) organiser la stratégie sur toute la durée d'un set (environ 2 mois) : jouer maintenant ou temporiser.

Réutiliser au maximum l'architecture, le moteur de stratégie et l'interface du Set NBA. La nouveauté est la couche de projection.

## 2. Sources de données (gratuites uniquement)

- **API GraphQL Sorare** : galeries des 3 comptes, calendrier, scores historiques et **détail stat par stat** de chaque Player Score (à vérifier dans le schéma en premier : c'est la base de tout).
- **Cotes de match** : BSD (sports.bzzoiro.com, gratuit annoncé), The Odds API en secours (500 requêtes/mois). 1X2, over/under, clean sheet si dispo.
- **Cotes buteur** : PropLine (free tier 1 000 requêtes/jour, à tester sur ce qui est réellement inclus).
- **Cotes historiques pour le backtest** : football-data.co.uk (1X2 et over/under de clôture).
- **Compos probables** : point faible. Prévoir un module de scraping isolé et remplaçable (sites de compos, éventuellement endpoints non officiels FotMob/Sofascore), avec un statut de fiabilité.
- Ne pas utiliser FBref pour les stats avancées (retirées en janvier 2026).

Règle : mise en cache locale systématique, respect des quotas, aucune source payante.

## 3. Modèle de projection

1. **Barème** : reconstruire le Player Score actuel (Decisive Score + All-Around) à partir des stats détaillées. Recalculer tout l'historique avec le barème actuel, pour neutraliser les changements de barème.
2. **Minutes attendues** : priorité numéro un. Probabilité de titularisation et distribution des minutes, à partir des compos probables, de l'historique de rotation et du calendrier (fatigue, coupes).
3. **Stats All-Around** : pour chaque stat, rythme du joueur par 90 minutes (moyenne pondérée récente, avec rétrécissement vers la moyenne du poste) × minutes attendues × **multiplicateur de contexte du match**.
4. **Contexte du match** : volumes de l'équipe (passes, passes dans le camp adverse, tirs) et volumes concédés par l'adversaire, calculés en agrégeant les stats Sorare. Croiser avec les cotes (rapport de force, buts attendus) pour obtenir un multiplicateur par équipe et par stat.
5. **Decisive Score** : probabilités issues des cotes (buteur, clean sheet, buts encaissés), plus les taux historiques pour passes décisives, cartons, penalties, erreurs.
6. **Simulation Monte Carlo** de chaque match, en gardant la **corrélation** entre joueurs d'une même équipe (même scénario de match). Sortie : distribution complète du score, P(score ≥ seuil), espérance, plafond.

## 4. Backtest et calibrage

- Période : les 3 dernières saisons.
- **Aucune fuite d'information** : n'utiliser que ce qui était connu avant le match (cotes d'avant le match, compos probables reconstituées ou modélisées, jamais les minutes réellement jouées).
- Ajustement sur 2 saisons, la 3e est **gardée de côté** pour le test final, sans y toucher pendant l'ajustement.
- Mesures : erreur de projection par poste, **calibrage** (quand le modèle annonce 30 %, ça doit passer environ 3 fois sur 10), et taux de réussite des paliers simulés.
- Rejouer la stratégie : avec les galeries et les règles du set, quelles lineups aurait-il jouées, combien de paliers franchis, en combien de temps, quels gains.
- Le modèle se réévalue après chaque gameweek réelle et journalise ses écarts.

## 5. Moteur de stratégie Set

Reprendre le moteur du Set NBA et l'adapter aux règles foot : 5 joueurs, bonus d'édition (non inclus dans les projections), seuil du palier visé (ex. 440 pts pour le palier à 100 €), vies, lineups simultanées, réutilisation des cartes, gameweeks (midweek mardi 16h–vendredi 16h, week-end vendredi 16h–mardi 16h).

- Valeur d'une vie perdue, valeur d'un palier franchi, coût d'opportunité d'utiliser une carte maintenant.
- Vision des prochaines gameweeks : calculer la probabilité de passer le palier pour chaque fenêtre et recommander **jouer ou temporiser**.
- Exploiter la corrélation : empiler des joueurs d'une même équipe quand il faut viser un gros score.

## 6. Interface et livrables

- Même interface que le Set NBA (consultable sur téléphone), 3 comptes.
- Par gameweek : lineups recommandées avec P(palier), alternatives, raisons, alerte si compo incertaine.
- Vue planning du set : fenêtres favorables et défavorables sur les semaines à venir.
- Rapport de backtest lisible : calibrage, réussite par palier, comparaison avec une stratégie naïve (moyenne des 5 derniers matchs).

## 7. Ordre de développement

1. Vérifier l'API Sorare : stats détaillées disponibles sur l'historique.
2. Extraction et stockage de l'historique (3 saisons) et recalcul au barème actuel.
3. Récupération des cotes historiques et actuelles.
4. Modèle de projection et simulation.
5. Backtest et calibrage. **Ne pas passer à la suite tant que le calibrage n'est pas bon.**
6. Branchement du moteur de stratégie Set.
7. Interface et automatisation des mises à jour.

## 8. Annexe : bases open source et méthodes à étudier

Objectif unique de l'outil : **maximiser l'argent gagné sur la durée d'un set (environ 2 mois)**. Avant de coder, étudie les projets ci-dessous, reprends ce qui sert et note dans le repo ce que tu as retenu ou écarté, et pourquoi.

### 8.1 Projets propres à Sorare (à lire en premier)

- [sorare-lineup-builder](https://github.com/niccariglia/sorare-lineup-builder) : score attendu = P(joue) × score s'il joue × facteur match. Le facteur match = domicile/extérieur × ce que l'adversaire concède à ce rôle et à ce couloir (latéral droit, gauche ou axe, lu via formationPlace), sur les 5 derniers matchs, atténué entre 0,85 et 1,2 quand l'échantillon est faible. Optimiseur exact branch & bound avec bound type sac à dos à choix multiples, top 3 lineups distinctes en quelques millisecondes. **Reprendre l'idée du score concédé par poste et par couloir, et l'optimiseur.**
- [sorare-scout](https://github.com/Delflacito/sorare-scout) : indicateur central = score Sorare concédé par chaque équipe à chaque poste précis, d'après le placement réel en compo. Point clé : tous les signaux sont enregistrés chaque jour (daily\_snapshot) pour vérification après coup. **Reprendre ce journal quotidien des prédictions : c'est ce qui permet un backtest honnête en continu.**
- [nba-optimizer](https://github.com/Grooverbeck/nba-optimizer) : optimiseur Sorare NBA à paliers, à comparer avec notre moteur Set NBA.
- SorareScore (méthode publiée sur leur blog) : moyenne d'un poste d'une équipe par scénario de match (victoire + clean sheet, 3 buts marqués ou plus...), pondérée par les probabilités du match ; coefficient de match-up volontairement modéré ; la composante joueur reste la plus importante. Permet de projeter un joueur sans historique via ses coéquipiers du même poste.
- Article MLS Sorare Scout (programmation linéaire pour les lineups les moins chères) : utile pour la partie marché.

### 8.2 Projections joueur (monde Fantasy Premier League, à adapter au barème Sorare)

- [OpenFPL](https://github.com/daniegr/OpenFPL) (article arXiv 2508.09992, licence MIT) : ensembles XGBoost + Random Forest **par poste**, données publiques uniquement, au niveau des services payants selon ses auteurs. **Base d'architecture principale.**
- [xFPL](https://github.com/ofraley24/xFPL) : chaque source de points modélisée à part (minutes, buts, passes décisives, clean sheets, cartons, penalties, contributions défensives). Transposer : une sous-projection par stat du barème Sorare.
- [fpl-ai](https://github.com/saheedniyi02/fpl-ai) : deux modèles, un classifieur titulaire/pas titulaire puis une régression des points s'il joue. **À reprendre tel quel pour les minutes.**
- [viku03/fpl-model](https://github.com/viku03/fpl-model) : forme sur 1, 3 et 6 matchs, xG pour/contre sur 8 matchs, cotes bookmakers, et planificateur multi-journées. Modèle direct pour l'organisateur de set.
- [fpl\_projections\_v2](https://github.com/danielfindley/fpl_projections_v2) : remplace FBref par l'historique FotMob, XGBoost + réglage Optuna.
- [fpl-lab](https://github.com/C0N2N2/fpl-lab) : rétrécissement des stats par 90 minutes en début de saison (sinon un but en 20 minutes donne un rythme absurde).
- [fpl\_model de BenjaminWeisz1](https://github.com/BenjaminWeisz1/fpl_model) : notes attaque/défense par équipe chaque semaine, puis notes joueur, minutes, penalties, clean sheets.

### 8.3 Modèle de match (base du contexte et du Decisive Score)

- Dixon-Coles avec décroissance temporelle : buts de chaque équipe en Poisson selon forces d'attaque et de défense, correction des petits scores (0-0, 1-1) et poids plus forts aux matchs récents. Implémentation Python : [dashee87](https://dashee87.github.io/football/python/predicting-football-results-with-statistical-modelling-dixon-coles-and-time-weighting/).
- [pitch-prob](https://github.com/azmil666/pitch-prob) : Dixon-Coles régularisé et pondéré dans le temps, et **probabilité de buteur** dérivée des buts attendus de l'équipe avec des priors bayésiens par poste. Permet de reconstruire les probabilités buteur sans cotes payantes.
- [theopenmodel](https://github.com/Hicruben/theopenmodel) : Elo + Dixon-Coles + Monte Carlo, avec historique public vérifiable.
- Règle : les cotes du marché, quand elles existent, servent de référence ; le modèle Dixon-Coles sert de secours et de contrôle. Mesurer lequel des deux calibre le mieux sur le backtest.

### 8.4 Barème Sorare : points à respecter dans la simulation

- Score final = Decisive Score + All-Around Score ; un AA négatif ne fait jamais perdre de points à un joueur décisif.
- Decisive Score par niveaux : départ à 35 pour un titulaire, chaque action décisive positive fait monter d'un niveau, chaque négative fait descendre. **Un remplaçant qui entre en jeu part aussi à 35 points : titulaire ou remplaçant, aucune différence (confirmé par William).**
- AA : plus de 40 stats Opta pondérées selon le poste. Les poids exacts doivent être reconstruits à partir des détails de l'API Sorare, pas recopiés d'un blog.

### 8.5 Organisateur de set : la couche qui fait gagner de l'argent

- C'est un **processus de décision markovien à horizon fini** (programmation dynamique, équation de Bellman), résolu à rebours depuis la fin du set.
- État : palier actuel, vies restantes, cartes disponibles et état de chacune, lineups engagées, journée en cours.
- Action : quelles lineups engager cette gameweek, ou temporiser.
- Transition : probabilité de franchir le palier, calculée par la simulation Monte Carlo corrélée.
- Récompense : valeur en euros de chaque palier (essences, gemmes et packs convertis en euros au prix du marché, puis 100 € et 1 000 €), coût d'une vie perdue et du retour en bas.
- Concept clé : valeur de continuation. On joue maintenant seulement si l'espérance de jouer dépasse celle d'attendre une meilleure fenêtre (logique d'arrêt optimal).
- Référence utile : article arXiv 2002.10172 (dépenser une ressource limitée dans un jeu aléatoire, programmation dynamique + simulation), et le cours QuantEcon de Sargent et Stachurski sur la programmation dynamique.
- Reprendre et généraliser le moteur du Set NBA, qui fait déjà ce raisonnement.

### 8.6 Données gratuites supplémentaires repérées

- football-data.co.uk : cotes historiques (1X2, over/under) pour le backtest.
- FotMob : historique de stats joueurs (endpoints non officiels, fragiles).
- Les modèles Sorare ci-dessus montrent qu'on peut tout faire à partir de l'API Sorare seule pour le contexte par poste.

### 8.7 Pièges à éviter

- Fuite d'information dans le backtest (compos ou minutes réelles).
- Surapprentissage : une saison de test jamais touchée.
- Bonus d'édition et changements de barème mal appliqués.
- Coefficients de match-up trop forts : rester modéré, comme SorareScore et sorare-lineup-builder.
- Joueurs d'une même équipe simulés comme indépendants : faux, il faut un scénario de match commun.
