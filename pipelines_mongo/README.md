# Pipelines MongoDB : les indicateurs du jour et le Gold quotidien

Les pipelines d'agrégation calculent les indicateurs **directement dans MongoDB**. Ils sont écrits une seule fois dans `pipelines.py`, exécutés en Python, et exportés en JSON (`compass/`) pour être rejoués tels quels dans MongoDB Compass. GitHub Actions les lance chaque jour, juste après la collecte.

## Les indicateurs (`executer_pipelines.py`)

| Pipeline | Question | Collection lue | Résultat (`--sauver`) |
| --- | --- | --- | --- |
| `01_prix_departement_jour` | Où le carburant est-il le plus cher aujourd'hui ? | `releves_quotidiens` + `stations` | `ind_prix_departement_jour` (photo du jour, `$out`) |
| `02_surcout_autoroute` | Combien coûte un plein sur autoroute ? | `releves_quotidiens` + `stations` | `ind_surcout_autoroute` (historique, `$merge`) |
| `03_ruptures` | Quels carburants manquent vraiment, et depuis quand ? | `releves_quotidiens` | `ind_ruptures` (historique, `$merge`) |
| `04_evolution_7_jours` | Quels départements ont le plus augmenté en 7 jours ? | `prix_national_jour` + `prix_departement_jour` + `departements` | `ind_evolution_7_jours` (photo du jour, `$out`) |

## Le Gold du jour (`gold_quotidien.py`)

Le Gold de l'historique (PySpark, notebook 02) s'arrête au dernier jour du fichier annuel. Les pipelines `05_gold_departement`, `05_gold_national` et `05_gold_route` calculent les **mêmes agrégats, avec les mêmes noms de champs**, à partir de la collecte, et les ajoutent aux collections `prix_departement_jour`, `prix_national_jour` et `prix_route_jour` avec `$merge`. Chaque ligne porte `source: "collecte"` ; les lignes de l'historique ne sont jamais modifiées. Au premier lancement, les jours collectés depuis la fin de l'historique sont rattrapés.

## Règles communes

Ce sont les mêmes que dans PySpark (notebook 02), pour que les chiffres restent cohérents :

- un prix est valide entre 0,5 et 4 €/L ;
- un prix non mis à jour depuis plus de 30 jours est périmé et n'est pas compté ;
- une rupture déclarée « temporaire » depuis plus de 30 jours est un **abandon probable** (la station a arrêté ce carburant sans le déclarer), pas une pénurie. Le taux de rupture ne compte que les pénuries en cours : pénuries / (pénuries + prix publiés), comme la requête 4-b de `analyses.sql`.

## Médiane exacte

`$median` et `$percentile` de MongoDB ne proposent qu'un calcul **approché**. Pour obtenir exactement les quartiles de PySpark (`percentile`), les pipelines rassemblent les prix (`$push`), les trient (`$sortArray`) et lisent la valeur à la position p × (n − 1), avec la même interpolation. `controle_coherence.py` compare les deux calculs sur le dernier jour de l'historique, et mesure aussi l'écart entre médiane approchée et médiane exacte.

## Utilisation

```powershell
python pipelines_mongo/controle_coherence.py                    # contrôle MongoDB / PySpark (une fois)
python pipelines_mongo/gold_quotidien.py                        # Gold du jour (+ rattrapage)
python pipelines_mongo/executer_pipelines.py                    # les 4 indicateurs : affichage + CSV dans data/resultats/
python pipelines_mongo/executer_pipelines.py 03_ruptures        # un seul indicateur
python pipelines_mongo/executer_pipelines.py --sauver           # + écrit les collections ind_*
python pipelines_mongo/executer_pipelines.py --exporter-json    # écrit compass/*.json
```

**Dans Compass** : ouvrir la collection indiquée, onglet *Aggregations*, bouton *Text* (`</>`), coller le contenu du fichier JSON. Les pipelines `05_gold_*` se terminent par `$merge` : *Run* écrit dans le Gold.

## Les étapes MongoDB utilisées

| Étape | Équivalent SQL ou pandas | Utilisée pour |
| --- | --- | --- |
| `$setWindowFields` | fonction de fenêtre `OVER (…)` | trouver le dernier jour collecté ; classer les départements |
| `$objectToArray` + `$unwind` | `melt` en pandas | passer d'un document par station à une ligne par prix |
| `$lookup` | `JOIN` | rattacher la station (département, route ou autoroute) |
| `$push` + `$sortArray` + `$arrayElemAt` | `PERCENTILE_CONT` | médiane et quartiles exacts |
| `$switch` | `CASE WHEN` | pénurie, abandon probable ou rupture définitive |
| `$dateSubtract`, `$dateDiff`, `$dateToString` | `DATE_SUB`, `DATEDIFF`, `DATE_FORMAT` | règle des 30 jours, durée des ruptures, prix publié ce jour-là |
| `$out` | `CREATE TABLE … AS SELECT` | remplacer une collection par le résultat |
| `$merge` | `MERGE` / `INSERT … ON DUPLICATE KEY UPDATE` | ajouter les lignes du jour sans doublon (chargement incrémental) |
