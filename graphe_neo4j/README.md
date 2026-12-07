# Graphe Neo4j : la concurrence entre stations voisines

Le graphe sert à étudier la **part locale** du prix : une station fixe-t-elle son prix en fonction de ses concurrentes proches ? Les voisines directes pourraient se trouver en SQL ; le graphe apporte le parcours de relations sur plusieurs étapes (qui mène, qui suit, marchés locaux).

## Le modèle

```
(:Region)<-[:DANS]-(:Departement)<-[:DANS]-(:Station)-[:VEND {prix, maj, perime, ecart_mediane_dep}]->(:Carburant)
                                               |
                                    [:VOISINE_DE {distance_km}]
                                               v
                                           (:Station)
```

- **VOISINE_DE** : pour chaque station, ses 5 stations les plus proches à moins de 10 km. Le plafond évite qu'une station parisienne ait des dizaines de voisines et une station de campagne aucune.
- **VEND** : le prix du dernier jour collecté ; un prix de plus de 30 jours est marqué `perime` et exclu des calculs.
- **nb_stations_5km** (propriété de Station) : le nombre de concurrentes à moins de 5 km, pour mesurer l'isolement.

## Utilisation (Neo4j Desktop)

1. Préparer les CSV depuis MongoDB :
   ```powershell
   python graphe_neo4j/preparer_graphe.py
   ```
   Ils sont écrits dans `data/neo4j/` (non versionné). Avec `--import-dir "<dossier import de l'instance>"`, ils y sont copiés directement.
2. Dans Neo4j (Query), lancer une à une les instructions de `01_chargement.cypher` : contraintes, puis `LOAD CSV` et `MERGE`.
3. Lancer les requêtes de `02_questions.cypher`.

## Les questions

| Requête | Question | Pour qui |
| --- | --- | --- |
| 1 | Pour chaque station, la voisine la moins chère et l'économie sur un plein | Transporteurs, flottes |
| 1 bis | Part des stations qui ont une voisine au moins 5 centimes moins chère à moins de 5 km | Transporteurs, consommateurs |
| 2 | Surcoût d'une station d'autoroute face à sa voisine hors autoroute la plus proche | Transporteurs |
| 3 | Écart de prix entre voisines, contre deux stations du même département éloignées de plus de 20 km | Distributeurs, Autorité de la concurrence |
| 4 | Les stations sans concurrente proche sont-elles plus chères que leur département ? | Contexte |

À venir : « qui mène, qui suit », calculé dans Colab à partir de l'historique des changements de prix, puis chargé comme relation `MENE`, et les marchés locaux (détection de communautés avec Graph Data Science).
