# Origine des fichiers repris de l'assistant Set NBA

Source : dépôt `sorare-set-nba`, commit `2eedabd94a1e38a83a033b9c37871c9da2ca50a8` (copie exacte, sans modification).
Les adaptations se feront une par une, après accord.

| Fichier | Statut | Pourquoi |
|---|---|---|
| `chiffrer.py`, `journal.py`, `requirements.txt`, `.gitattributes` | repris tel quel | sans lien avec le sport ; le journal ne contient aucun identifiant |
| `strategie.py`, `planificateur.py`, `budgets.py` | à adapter | l'unité de temps passe du soir NBA à la gameweek ou à la journée |
| `valeur_cartes.py`, `valeur_gemme.py` | à adapter | ils dépendent de `conseil`, `lineups` et `historique` NBA, et des éditions NBA |
| `calibrage.py`, `controles.py` | à adapter | cibles et garde-fous propres au NBA |
| `veille.py` | à adapter | la veille passe à environ 1 h avant le coup d'envoi (compos officielles) |
| `passage.py` | squelette à adapter | il importe 20 modules NBA |
| `.github/workflows/*.yml` | à adapter | horaires et nom du projet Cloudflare NBA |
| `site/` (sauf `donnees.json`), `worker/*.js`, `publier.sh`, `functions/api/equipes.js` | à adapter | textes NBA, adresse du dépôt NBA dans `worker/logique.js` |
| `modele.py`, `historique.py`, `scores_longs.py`, `faisabilite.py` | écarté, à réécrire | projection Monte Carlo corrélée ; on garde la classe `Client` |
| `avance`, `conditionnels`, `conseil`, `engages`, `equipes`, `fiche`, `lineups`, `comparaison_etape2`, `config.yaml`, `tests/` | écarté | propres aux modes NBA (Hot Streak, Squad) ; les tests seront repris avec chaque module |
| `donnees/`, `site/donnees.json`, `journal.csv`, `p6_q.json`, `attente*`, `tests/donnees/`, `.claude/launch.json`, `*.md` NBA | écarté | données, ou une empreinte de jeton (`launch.json`) |

## Jonction avec le modèle

La stratégie n'a besoin que de q = P(lineup de 5 ≥ cible du palier). Au NBA, q vient de `modele.proba_lineup`,
qui suppose les joueurs indépendants ; au foot, q viendra de la simulation Monte Carlo corrélée.

Mais la jonction est plus large que q : les modules repris appellent une vingtaine de noms de `modele`
(`meilleures_lineups`, `soir_de`, `etoiles_max`, `banque_residus`…). Le modèle foot devra fournir ces mêmes noms,
ou bien il faudra rebrancher ces modules.
