# Pipelines MongoDB (étape 2b) : les indicateurs du jour

Quatre pipelines d'agrégation calculent les indicateurs **directement dans MongoDB**. Ils sont écrits une seule fois dans `pipelines.py`, exécutés en Python par `executer_pipelines.py`, et exportés en JSON (`compass/`) pour être rejoués tels quels dans MongoDB Compass.

| Pipeline | Question | Collection lue | Résultat (`--sauver`) |
| --- | --- | --- | --- |
| `01_prix_departement_jour` | Où le carburant est-il le plus cher aujourd'hui ? | `releves_quotidiens` + `stations` | `ind_prix_departement_jour` |
| `02_surcout_autoroute` | Combien coûte un plein sur autoroute ? | `releves_quotidiens` + `stations` | `ind_surcout_autoroute` |
| `03_ruptures` | Quels carburants manquent, et depuis quand ? | `releves_quotidiens` | `ind_ruptures` |
| `04_evolution_7_jours` | Quels départements ont le plus augmenté en 7 jours ? | `prix_national_jour` + `prix_departement_jour` + `departements` | `ind_evolution_7_jours` |

**Règles communes**, les mêmes que dans PySpark (notebook 02) : un prix est valide entre 0,5 et 4 €/L, et un prix non mis à jour depuis plus de 30 jours est périmé.

## Utilisation

```powershell
python pipelines_mongo/executer_pipelines.py --exporter-json      # écrit compass/*.json
python pipelines_mongo/executer_pipelines.py                      # les 4 pipelines : affichage + CSV dans data/resultats/
python pipelines_mongo/executer_pipelines.py 02_surcout_autoroute   # un seul pipeline
python pipelines_mongo/executer_pipelines.py --sauver             # + écrit les collections ind_* ($out)
```

**Dans Compass** : ouvrir la collection indiquée, onglet *Aggregations*, bouton *Text* (`</>`), coller le contenu du fichier JSON.

## Les étapes MongoDB utilisées

| Étape | Équivalent SQL ou pandas | Utilisée pour |
| --- | --- | --- |
| `$setWindowFields` | fonction de fenêtre `OVER (…)` | trouver le dernier jour collecté ; classer les départements |
| `$objectToArray` + `$unwind` | `melt` en pandas | passer d'un document par station à une ligne par prix |
| `$lookup` | `JOIN` | rattacher la station (département, route ou autoroute) |
| `$median`, `$percentile` | `PERCENTILE_CONT` | médiane et quartiles (MongoDB 7.0 ou plus récent) |
| `$dateSubtract`, `$dateDiff` | `DATE_SUB`, `DATEDIFF` | règle des 30 jours, durée des ruptures, comparaison à J-7 |
| `$out` | `CREATE TABLE … AS SELECT` | enregistrer le résultat |

`$median` et `$percentile` sont calculés en mode *approximate* (le seul que propose MongoDB) : ils peuvent différer légèrement des quartiles exacts de PySpark. L'écart sera mesuré au contrôle de cohérence.
