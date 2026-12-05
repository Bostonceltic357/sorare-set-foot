# Backtest du set Divination — galerie compte1

Du 2026-10-30T18:00:00Z au 2026-12-02T20:30:00Z : 123 créneaux de matchs (4 championnats, coupes d'Europe et Ligue des nations). Cartes disponibles à leur date de création, projections d'avant-match seulement. Fin du set supposée le 2026-12-31.

## Niveaux remportés

![niveaux](niveaux.svg)

| | Niveau 1 | Niveau 2 | Niveau 3 | Niveau 4 | Niveau 5 | Niveau 6 | Total |
|---|---|---|---|---|---|---|---|
| Vous (écran Sorare) | 4 | 3 | 3 | 2 | 0 | 0 | 12 |
| Assistant, vrais scores | 3 | 3 | 2 | 2 | 0 | 0 | 10 |
| Assistant, moyenne de 2000 rejeux à chance égale | 3.5 | 2.9 | 1.8 | 0.7 | 0.1 | 0.0 | 8.9 |
| Une équipe par créneau sans stratégie, vrais scores | 2 | 2 | 1 | 0 | 0 | 0 | 5 |
| Une équipe par créneau sans stratégie, moyenne des rejeux | 1.8 | 1.7 | 1.0 | 0.3 | 0.0 | 0 | 4.8 |

Retours au niveau 1 (4 vies perdues au même niveau) :

| | Niveau 1 | Niveau 2 | Niveau 3 | Niveau 4 | Niveau 5 | Niveau 6 |
|---|---|---|---|---|---|---|
| Assistant, vrais scores | 1 | 0 | 1 | 0 | 1 | 0 |
| Assistant, moyenne des rejeux | 0.7 | 0.7 | 0.9 | 0.8 | 0.2 | 0.0 |
| Une équipe par créneau, moyenne des rejeux | 0.0 | 0.0 | 0.3 | 0.4 | 0.2 | 0.0 |

Gains en euros (niveaux 5 et 6) : assistant vrais scores 0 €, moyenne des rejeux 9.4 € ; une équipe par créneau, moyenne des rejeux 3.8 €.

État final de l'assistant : niveau 5, 4 vies.

## Équipes jouées par l'assistant

- 26 équipes ; chance annoncée moyenne 25.8 %, réussite réelle 38.5 %.
- Détail équipe par équipe : equipes.csv.

  - chance annoncée 0–20 % : 12 équipes, 3 passées
  - chance annoncée 20–40 % : 8 équipes, 3 passées
  - chance annoncée 40–60 % : 6 équipes, 4 passées

## Calibrage de toutes les équipes proposées

Toutes les équipes construites (8225), quel que soit le choix du moteur. Elles partagent des joueurs : l'échantillon est moins riche que son nombre ne le laisse croire.

| Chance annoncée | Équipes | Annoncée en moyenne | Réalisée |
|---|---|---|---|
| 0–2 % | 3696 | 0.3 % | 0.4 % |
| 2–5 % | 728 | 3.3 % | 5.8 % |
| 5–10 % | 658 | 7.1 % | 11.4 % |
| 10–20 % | 650 | 14.6 % | 15.2 % |
| 20–40 % | 886 | 28.6 % | 35.0 % |
| 40–60 % | 668 | 50.4 % | 54.0 % |
| 60–80 % | 646 | 70.1 % | 74.0 % |
| 80–100 % | 293 | 86.1 % | 90.4 % |
