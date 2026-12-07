# Étape 6 : l'entrepôt de données MySQL

**Objectif.** Réunir la France (prix par département, par type de route et au niveau national, chaque jour) et l'Europe (prix décomposés par pays et par semaine, Brent, consommation) dans **une base relationnelle** que Power BI lit directement, avec des **procédures stockées** qui répondent aux questions métier.

**Pourquoi MySQL après MongoDB.** MongoDB stocke bien la collecte, dont la forme peut évoluer. Pour l'analyse, un modèle relationnel apporte des tables reliées par des clés, l'intégrité garantie par la base (clés étrangères, contraintes de contrôle) et le SQL que tous les outils de BI savent lire.

## Le modèle : une constellation

Six tables de faits partagent cinq dimensions. Chaque fait ne garde que des clés et des mesures ; les libellés sont dans les dimensions.

| Table de faits | dim_date | dim_carburant | dim_departement | dim_type_route | dim_pays |
| --- | :-: | :-: | :-: | :-: | :-: |
| `fait_prix_departement_jour` | ✓ | ✓ | ✓ | | |
| `fait_prix_national_jour` | ✓ | ✓ | | | |
| `fait_prix_route_jour` | ✓ | ✓ | | ✓ | |
| `fait_prix_pays_semaine` | ✓ | ✓ | | | ✓ |
| `fait_marche_jour` | ✓ | | | | |
| `fait_consommation_pays_annee` | (année) | ✓ | | | ✓ |

Les dimensions **date** et **carburant** sont communes à la France et à l'Europe : c'est ce qui permet de les comparer dans une même requête ou un même tableau de bord.

| Table | Grain (une ligne =) | Source MongoDB | Volume |
| --- | --- | --- | --- |
| `dim_date` | un jour, de 2005 à la fin de l'année suivante (prolongé à chaque chargement) | générée | ≈ 8 400 |
| `dim_carburant` | un carburant | `config.CARBURANTS` | 6 |
| `dim_departement` | un département | `departements` | 101 |
| `dim_type_route` | autoroute ou route | fixe | 2 |
| `dim_pays` | un pays de l'UE (taxe carbone, raffinage, remboursement transporteur) | `pays` | 27 |
| `fait_prix_departement_jour` | département × carburant × jour | `prix_departement_jour` | ≈ 400 000 |
| `fait_prix_national_jour` | carburant × jour | `prix_national_jour` | ≈ 4 000 |
| `fait_prix_route_jour` | type de route × carburant × jour | `prix_route_jour` | ≈ 8 000 |
| `fait_prix_pays_semaine` | pays × carburant × semaine | `prix_europe_hebdo` | 77 772 |
| `fait_marche_jour` | jour ouvré | `marches_quotidiens` | 5 659 |
| `fait_consommation_pays_annee` | pays × carburant × année | `consommation_europe` | 1 951 |

**Le lien entre le quotidien et l'hebdomadaire** : `dim_date.lundi_semaine`. Le Bulletin européen est daté du lundi ; n'importe quel jour retrouve sa semaine par cette colonne (fonction `fn_semaine_du`).

**L'intégrité vérifiée par la base** : clés primaires (pas de doublon), clés étrangères (pas de fait sans dimension) et contraintes `CHECK` (un prix médian entre 0,50 et 4 €/L).

## Le chargement

```powershell
pip install -r requirements-mysql.txt
python mysql_entrepot/charger_mysql.py --tout     # premier chargement : schéma, procédures, tout l'historique
python mysql_entrepot/charger_mysql.py            # ensuite : incrémental, les 21 derniers jours
```

- **Idempotent** : `INSERT … ON DUPLICATE KEY UPDATE`, relancer ne crée aucun doublon.
- **Incrémental** : sans `--tout`, chaque table de faits ne recharge que les 21 jours précédant sa dernière date.
- **Tracé** : chaque chargement ajoute une ligne par table dans `journal_chargement`.
- **Contrôlé** : à la fin, comptage MongoDB face à MySQL pour chaque table de faits, avec les mêmes filtres qu'au chargement (carburants suivis, médiane connue).
- Un code de département présent dans les faits mais absent du référentiel est ajouté à `dim_departement` (nom = code) et signalé.

## Fonctions, procédures et vues (`02_procedures.sql`)

| Objet | Question métier | Exemple |
| --- | --- | --- |
| `ps_comparer_france` | Où se situe la France face à ses voisins, et pourquoi ? | `CALL ps_comparer_france(NULL, 'gazole');` |
| `ps_plein_transporteur` | Où un transporteur paie-t-il réellement le moins cher ? | `CALL ps_plein_transporteur(NULL, 500);` |
| `ps_departements_extremes` | Quels départements sont les plus et les moins chers ? | `CALL ps_departements_extremes(NULL, 'gazole', 5);` |
| `ps_evolution` | Comment le prix, les taxes et le Brent ont-ils évolué ? | `CALL ps_evolution('ES', 'gazole', '2026-02-01', '2026-08-31');` |
| `ps_controle_bulletin_vs_collecte` | Nos stations concordent-elles avec le Bulletin européen ? | `CALL ps_controle_bulletin_vs_collecte('gazole');` |
| `fn_remboursement_pro` | Remboursement d'accise du Gazole professionnel (règle italienne comprise) | `SELECT fn_remboursement_pro('IT', 0.6729);` |
| `v_prix_departement_jour`, `v_prix_pays_semaine`, `v_decomposition_derniere_semaine`, `v_europe_52_semaines` | Vues déjà jointes pour Power BI | |

`03_controles_et_demo.sql` regroupe les contrôles de qualité, l'appel de chaque procédure et quelques requêtes d'analyse (fonctions de fenêtre, auto-jointure, agrégats).

## Limites

- Le Gold France commence en 2025 (fichiers annuels traités par PySpark) ; l'Europe remonte à 2005.
- Les remboursements transporteurs ne sont renseignés que pour la France et les pays comparés (voisins, Pays-Bas, Portugal).
- `INSERT … AS n ON DUPLICATE KEY UPDATE` demande MySQL 8.0.19 ou plus récent.
