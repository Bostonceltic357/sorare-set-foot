# Backtest du set Divination — galerie compte1

Du 2026-10-30T18:00:00Z au 2026-12-02T20:30:00Z : 123 créneaux de matchs (4 championnats, coupes d'Europe et Ligue des nations). Cartes disponibles à leur date de création, projections d'avant-match seulement. Fin du set supposée le 2026-12-31.

## Niveaux remportés

![niveaux](niveaux.svg)

| | Niveau 1 | Niveau 2 | Niveau 3 | Niveau 4 | Niveau 5 | Niveau 6 | Total |
|---|---|---|---|---|---|---|---|
| Vous (écran Sorare) | 4 | 3 | 3 | 2 | 0 | 0 | 12 |
| Assistant, vrais scores | 4 | 4 | 2 | 1 | 0 | 0 | 11 |
| Assistant, moyenne de 2000 rejeux à chance égale | 3.2 | 2.7 | 1.6 | 0.7 | 0.2 | 0.0 | 8.5 |
| Une équipe par créneau sans stratégie, vrais scores | 2 | 1 | 1 | 0 | 0 | 0 | 4 |
| Une équipe par créneau sans stratégie, moyenne des rejeux | 1.7 | 1.6 | 1.1 | 0.4 | 0.1 | 0.0 | 5.0 |

Retours au niveau 1 (4 vies perdues au même niveau) :

| | Niveau 1 | Niveau 2 | Niveau 3 | Niveau 4 | Niveau 5 | Niveau 6 |
|---|---|---|---|---|---|---|
| Assistant, vrais scores | 0 | 0 | 2 | 1 | 0 | 0 |
| Assistant, moyenne des rejeux | 0.5 | 0.5 | 1.0 | 0.6 | 0.3 | 0.0 |
| Une équipe par créneau, moyenne des rejeux | 0.0 | 0.0 | 0.2 | 0.4 | 0.1 | 0.0 |

Gains en euros (niveaux 5 et 6) : assistant vrais scores 0 €, moyenne des rejeux 21.5 € ; une équipe par créneau, moyenne des rejeux 9.9 €.

État final de l'assistant : niveau 5, 3 vies.

## Équipes jouées par l'assistant

- 31 équipes ; chance annoncée moyenne 28.1 %, réussite réelle 35.5 %.
- Détail équipe par équipe : equipes.csv.

  - chance annoncée 0–20 % : 13 équipes, 0 passées
  - chance annoncée 20–40 % : 9 équipes, 5 passées
  - chance annoncée 40–60 % : 7 équipes, 5 passées
  - chance annoncée 60–80 % : 1 équipes, 0 passées
  - chance annoncée 80–100 % : 1 équipes, 1 passées

## Calibrage de toutes les équipes proposées

Toutes les équipes construites (8213), quel que soit le choix du moteur. Elles partagent des joueurs : l'échantillon est moins riche que son nombre ne le laisse croire.

| Chance annoncée | Équipes | Annoncée en moyenne | Réalisée |
|---|---|---|---|
| 0–2 % | 3592 | 0.3 % | 0.3 % |
| 2–5 % | 635 | 3.4 % | 4.6 % |
| 5–10 % | 689 | 7.1 % | 4.2 % |
| 10–20 % | 660 | 14.4 % | 14.1 % |
| 20–40 % | 916 | 28.9 % | 33.6 % |
| 40–60 % | 667 | 50.3 % | 49.8 % |
| 60–80 % | 664 | 70.3 % | 72.6 % |
| 80–100 % | 390 | 86.5 % | 84.4 % |
