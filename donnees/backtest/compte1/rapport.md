# Backtest du set Divination — galerie compte1

Du 2026-10-30T18:00:00Z au 2026-12-02T20:30:00Z : 123 créneaux de matchs (4 championnats, coupes d'Europe et Ligue des nations). Cartes disponibles à leur date de création, projections d'avant-match seulement. Fin du set supposée le 2026-12-31.

## Niveaux remportés

![niveaux](niveaux.svg)

| | Niveau 1 | Niveau 2 | Niveau 3 | Niveau 4 | Niveau 5 | Niveau 6 | Total |
|---|---|---|---|---|---|---|---|
| Vous (écran Sorare) | 4 | 3 | 3 | 2 | 0 | 0 | 12 |
| Assistant, vrais scores | 4 | 4 | 1 | 1 | 0 | 0 | 10 |
| Assistant, moyenne de 2000 rejeux à chance égale | 3.2 | 2.7 | 1.6 | 0.7 | 0.2 | 0.0 | 8.5 |
| Une équipe par créneau sans stratégie, vrais scores | 2 | 1 | 1 | 0 | 0 | 0 | 4 |
| Une équipe par créneau sans stratégie, moyenne des rejeux | 1.7 | 1.6 | 1.1 | 0.4 | 0.1 | 0.0 | 4.9 |

Retours au niveau 1 (4 vies perdues au même niveau) :

| | Niveau 1 | Niveau 2 | Niveau 3 | Niveau 4 | Niveau 5 | Niveau 6 |
|---|---|---|---|---|---|---|
| Assistant, vrais scores | 1 | 0 | 2 | 0 | 1 | 0 |
| Assistant, moyenne des rejeux | 0.6 | 0.4 | 0.9 | 0.6 | 0.3 | 0.0 |
| Une équipe par créneau, moyenne des rejeux | 0 | 0.0 | 0.2 | 0.4 | 0.2 | 0.0 |

Gains en euros (niveaux 5 et 6) : assistant vrais scores 0 €, moyenne des rejeux 27.1 € ; une équipe par créneau, moyenne des rejeux 7.1 €.

État final de l'assistant : niveau 3, 3 vies.

## Équipes jouées par l'assistant

- 33 équipes ; chance annoncée moyenne 26.2 %, réussite réelle 30.3 %.
- Détail équipe par équipe : equipes.csv.

  - chance annoncée 0–20 % : 18 équipes, 2 passées
  - chance annoncée 20–40 % : 3 équipes, 3 passées
  - chance annoncée 40–60 % : 11 équipes, 5 passées
  - chance annoncée 60–80 % : 1 équipes, 0 passées

## Calibrage de toutes les équipes proposées

Toutes les équipes construites (8195), quel que soit le choix du moteur. Elles partagent des joueurs : l'échantillon est moins riche que son nombre ne le laisse croire.

| Chance annoncée | Équipes | Annoncée en moyenne | Réalisée |
|---|---|---|---|
| 0–2 % | 3541 | 0.3 % | 0.3 % |
| 2–5 % | 684 | 3.3 % | 5.6 % |
| 5–10 % | 702 | 7.3 % | 7.5 % |
| 10–20 % | 639 | 14.6 % | 15.3 % |
| 20–40 % | 898 | 28.8 % | 32.3 % |
| 40–60 % | 663 | 50.2 % | 48.7 % |
| 60–80 % | 676 | 70.2 % | 72.2 % |
| 80–100 % | 392 | 86.5 % | 87.0 % |
