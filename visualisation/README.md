# Visualisation Tableau

## Classeur
Déposer ici le classeur : `carburants.twbx` (classeur empaqueté, avec l'extrait de données) ou, à défaut, `carburants.twb` (sans données, à connecter à MySQL via le DSN `carburants_dsn`). Si l'édition gratuite ne permet pas d'enregistrer en local, publier sur Tableau Public et mettre le lien dans le README.

## Connexion
ODBC > DSN `carburants_dsn` > base `carburants`. Relations : `fait_prix` et `fait_rupture` reliés aux dimensions via `station_key`, `carburant_key` et les clés de date. Extrait obligatoire pour `MEDIAN` et `PERCENTILE`.

## Champs calculés principaux
| Champ | Rôle |
|---|---|
| Prix analysable | `est_perime = 0` et `est_aberrant = 0` |
| Médiane route / autoroute | médiane du prix par type de voie |
| Surcoût autoroute (c€ / %) | médiane autoroute − médiane route |
| IQR | `PERCENTILE(prix, 0.75) − PERCENTILE(prix, 0.25)` |
| Département retenu | `{ FIXED [Nom Departement] : COUNT(IF [Code Carburant]="Gazole" AND [Prix analysable] THEN [Prix Litre] END) } >= 30` |
| Écart à la médiane du carburant | prix − médiane du carburant (c€) |
| Taux de rupture | ruptures temporaires / (ruptures temporaires + prix) par carburant |
| Tranche d'ancienneté / de durée | regroupe les durées en tranches |
| Paramètre « Taille du plein (L) » | 50 L par défaut ; pilote les leviers d'économie |

## Clustering
*Analytics > Cluster* sur 94 départements (Département retenu = Vrai), variables normalisées, groupes enregistrés (copie statique du résultat).
