# Observatoire des prix des carburants en France

Projet de formation Data Analyst : de l'open data jusqu'aux tableaux de bord, en deux volets.

- **Volet 1 : un relevé, analysé en profondeur.** Le relevé instantané du 30/10/2026 (9 820 stations) est chargé dans MySQL, modélisé en **constellation** et restitué dans cinq tableaux de bord **Tableau Desktop**, dont un de **machine learning** (clustering k-means).
- **Volet 2 : une chaîne de données qui tourne chaque jour.** Collecte automatique (GitHub Actions) vers **MongoDB Atlas**, historique 2025-2026 traité avec **PySpark**, couche Gold mise à jour chaque jour, comparaison avec l'**Europe** (Bulletin pétrolier, Brent, euro/dollar), graphe **Neo4j** des stations voisines, entrepôt **MySQL** restitué dans **Power BI**, et **machine learning** (profils de départements, prix attendu des stations).

> **En bref : du baril à la pompe.** Le prix d'un litre de carburant dépend-il de facteurs nationaux (pétrole, taux de change, taxes) ou de facteurs locaux (concurrence, type de station) ? Le projet part du marché européen et zoome jusqu'à la station.
>
> - **La France est chère à cause de ses taxes** : 3e Gazole le moins cher d'Europe hors taxes, 20e sur 27 toutes taxes comprises (30/11/2026).
> - **En 2026, la hausse vient du raffinage et des marges** : 0,36 €/L en 2025, 0,61 €/L en 2026 ; une variation du Brent atteint la pompe en une semaine.
> - **Les baisses de taxes ne sont pas toujours transmises** : de 100 % à seulement 45 % retrouvés à la pompe selon le pays et la période (différence de différences).
> - **L'autoroute coûte 14 à 15 ct/L de plus** à profil égal (régression) ou face à la sortie la plus proche (Neo4j).
> - **Les territoires se distinguent par leur concurrence, pas par leur prix** : trois profils de départements (k-means), la Corse amortissant les variations du continent avec retard.
> - **Deux stations voisines ne s'alignent presque pas** : 4,8 ct/L d'écart médian, contre 5,0 ct/L à plus de 20 km (hors autoroute).

---

## 1. Présentation du projet

**Contexte (fictif, à visée pédagogique).** La direction *Achats & Mobilité* d'une entreprise disposant d'une flotte d'environ 400 véhicules veut comprendre les prix des carburants : où et quand faire le plein, combien coûte l'autoroute, quelles stations sont fiables, et comment la France se situe face à ses voisins.

**Questions métier traitées**

| # | Question | Où |
|---|---|---|
| 1 | Que contient le jeu de données et quelle est sa qualité ? | Tableau, tableau de bord 1 |
| 2 | Comment les prix se répartissent-ils entre départements, et où l'écart est-il le plus fort ? | Tableau 2 ; indicateur `01_prix_departement_jour` |
| 3 | Combien coûte l'autoroute, et quels leviers d'économie existent sur un plein ? | Tableau 3 ; indicateur `02_surcout_autoroute` |
| 4 | Quels carburants sont en rupture, et depuis combien de temps ? | Tableau 4 ; indicateur `03_ruptures` |
| 5 | Peut-on regrouper les départements selon leur profil de prix ? | Tableau 5 (clustering) |
| 6 | Quels départements ont le plus augmenté sur 7 jours ? | indicateur `04_evolution_7_jours` |
| 7 | Le prix français dépend-il des taxes ou du pétrole et du raffinage ? Où un transporteur paie-t-il le moins ? | notebook 04 ; procédures MySQL ; Power BI, pages 2 et 4 |
| 8 | Une station fixe-t-elle son prix en fonction de ses voisines ? | graphe Neo4j |
| 9 | Les baisses de taxes de 2026 ont-elles profité aux automobilistes ? | notebook 04 ; Power BI, page 3 |
| 10 | Les départements forment-ils des profils de marché ? | notebook 05, clustering |
| 11 | Quel prix une station devrait-elle afficher, compte tenu de son profil ? Où sont les bonnes adresses ? | notebook 05, régressions |

**Public visé :** responsables achats / flotte, qui décident d'une politique d'approvisionnement ; plus largement transporteurs, distributeurs et décideurs publics.

---

## 2. Architecture d'ensemble

```
 data.economie.gouv.fr ──(chaque jour, GitHub Actions)──► MongoDB Atlas ──► pipelines d'agrégation ──► indicateurs + carte
   flux instantané                                           │  ▲                                     (ind_*, cartes/)
                                                              │  │ Gold historique
 fichiers annuels 2025-2026 ──► Colab : PySpark (Silver/Gold) ─┘  │
                                                                  │
 Bulletin pétrolier UE, Brent, euro/dollar ──(chaque jour)────────┘
                                                              │
                                                              ├──► Neo4j (stations voisines)
                                                              ├──► MySQL carburants_dw ──► Power BI (5 pages)
                                                              └──► Colab : machine learning (k-means, DBSCAN, régressions)

 CSV du 30/10/2026 ──► MySQL carburants (staging + constellation) ──► ODBC ──► Tableau Desktop      (volet 1)
```

| Étape | Dossier | Outil | Rôle |
|---|---|---|---|
| 1. Collecte quotidienne | [`src/carburants/`](src/carburants/), [`scripts/collecte.py`](scripts/collecte.py) | Python, GitHub Actions | télécharge le flux instantané et l'écrit dans MongoDB |
| 1b. Historique | [`notebooks/01_historique_colab.ipynb`](notebooks/01_historique_colab.ipynb) | Colab | charge chaque changement de prix de 2025-2026 (fichiers annuels officiels) |
| 2. Traitement | [`notebooks/02_traitement_pyspark_colab.ipynb`](notebooks/02_traitement_pyspark_colab.ipynb) | PySpark | 10,4 millions de changements → un prix par station et par jour (Silver) → agrégats par jour (Gold) |
| 3. Gold quotidien et indicateurs | [`pipelines_mongo/`](pipelines_mongo/) | pipelines d'agrégation MongoDB | ajoute chaque jour la collecte au Gold, calcule les indicateurs |
| 4. Graphe | [`graphe_neo4j/`](graphe_neo4j/) | Neo4j, Cypher | concurrence entre stations voisines |
| 5. Europe | [`scripts/collecte_europe.py`](scripts/collecte_europe.py), [`notebooks/04_europe_colab.ipynb`](notebooks/04_europe_colab.ipynb) | Python, pandas | prix décomposés par pays (taxes, hors taxes), Brent, consommation |
| 6. Entrepôt | [`mysql_entrepot/`](mysql_entrepot/) | MySQL 8, procédures stockées | constellation de 6 faits et 5 dimensions, lue par Power BI |
| 7. Tableau de bord | [`visualisation/power_bi/`](visualisation/power_bi/) | Power BI (format PBIP) | 5 pages : France, Europe, baisses de taxes, transporteur, qualité |
| 8. Machine learning | [`notebooks/05_ml_colab.ipynb`](notebooks/05_ml_colab.ipynb) | scikit-learn, plotly | profils de départements, prix attendu de chaque station |
| Volet 1 | [`sql/`](sql/), [`visualisation/`](visualisation/) | MySQL, Navicat, Tableau | analyse du relevé du 30/10/2026 |

### Correspondance avec le workflow du projet

| Brique du workflow | Où dans le dépôt |
|---|---|
| Extraction vers MongoDB Atlas (Colab, GitHub Actions) | `scripts/collecte.py`, `scripts/collecte_europe.py`, `.github/workflows/`, notebook 01 |
| Traitement pandas et PySpark | notebook 02 (contrôle croisé pandas / PySpark) |
| Pipelines MongoDB | `pipelines_mongo/` |
| Neo4j | `graphe_neo4j/` |
| MySQL et procédures stockées | `mysql_entrepot/` |
| Visualisation plotly et Power BI | notebooks 04 et 05, `visualisation/power_bi/` |
| Machine learning : clustering et régression | notebook 05 |
| GitHub, captures, README | ce dépôt, `captures/` |

---

## 3. Sources de données

| Source | Producteur | Contenu | Utilisée par |
|---|---|---|---|
| [Prix des carburants – flux instantané v2](https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree) | DGCCRF / ministère de l'Économie, Licence Ouverte 2.0 | une ligne par station : adresse, coordonnées, services, prix et date de mise à jour par carburant, ruptures | collecte quotidienne ; CSV du volet 1 |
| Fichiers annuels (`donnees.roulez-eco.fr`) | même producteur | chaque changement de prix, horodaté | historique 2025-2026 |
| Bulletin pétrolier hebdomadaire | Commission européenne | prix TTC, hors taxes, TVA et accises par pays et par semaine, depuis 2005 ; consommation | volet Europe |
| Brent, euro/dollar | FRED, BCE (Yahoo Finance en secours) | cours quotidiens | volet Europe |
| [`referentiels/pays_europe.csv`](referentiels/pays_europe.csv) | constitué pour le projet | taxe carbone, raffineries, voisins de la France | volet Europe |

Six carburants sont suivis, avec la même clé partout (MongoDB, MySQL) : 1 Gazole, 2 SP95, 3 E85, 4 GPLc, 5 E10, 6 SP98.

Aucune donnée brute n'est versionnée (voir [`data/README.md`](data/README.md)).

---

## 4. Installation (volet 2)

| Logiciel | Rôle |
|---|---|
| Python 3.11 | collecte, pipelines, chargement MySQL |
| Compte MongoDB Atlas (offre gratuite, 512 Mo) | base de la collecte |
| MySQL Server 8.0.19 ou plus récent | entrepôt `carburants_dw` |
| Google Colab | notebooks PySpark et Europe |
| Neo4j Desktop | graphe (facultatif) |

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-mysql.txt     # inclut requirements-collecte.txt
copy .env.example .env                    # puis renseigner MONGO_URI et les accès MySQL
```

**Reproduire de bout en bout**

1. Collecte : automatique chaque jour (GitHub Actions), ou `python scripts/collecte.py` puis `python scripts/collecte_europe.py`.
2. Historique (une seule fois) : notebooks 01 et 02 dans Colab.
3. Entrepôt : `python mysql_entrepot/charger_mysql.py` (avec `--tout` la première fois).
4. Power BI : ouvrir `visualisation/power_bi/powerbi.pbip`, puis *Actualiser*.
5. Graphe : `python graphe_neo4j/preparer_graphe.py`, puis les fichiers Cypher dans Neo4j Desktop.
6. Analyses : notebooks 04 (Europe) et 05 (machine learning) dans Colab, avec le secret Colab `MONGO_URI`.

> Aucun mot de passe n'est stocké dans ce dépôt. En local, les secrets sont lus dans `.env` (ignoré par git) ; sur GitHub, `MONGO_URI` est un *secret* du dépôt (*Settings > Secrets and variables > Actions*).

---

## 5. La chaîne quotidienne (volet 2)

### 5.1 Collecte automatique

Le workflow [`.github/workflows/collecte_quotidienne.yml`](.github/workflows/collecte_quotidienne.yml) est planifié chaque matin (04:37 UTC ; GitHub le lance en pratique vers 14 h 40) ou à la main (*Run workflow*). Il enchaîne :

1. `scripts/collecte.py` : télécharge le flux complet (~28 Mo, ~9 800 stations) et écrit dans MongoDB
   - `stations` : le référentiel, un document par station ;
   - `releves_quotidiens` : un document par station et par jour (prix, ruptures) ;
   - `journal_collectes` : volumes, contrôles et taille de la base à chaque exécution ;
2. `pipelines_mongo/gold_quotidien.py` : ajoute le jour à la couche Gold ;
3. `pipelines_mongo/executer_pipelines.py --sauver` : calcule les indicateurs du jour ;
4. `scripts/carte_collecte.py` : construit la carte des stations, publiée avec les indicateurs comme *artifact* du workflow ;
5. `scripts/collecte_europe.py` : Bulletin pétrolier UE, Brent et euro/dollar.

Chaque écriture est un *upsert* ou un `$merge` : relancer une étape ne crée aucun doublon. L'exécution passe en rouge si aucun prix n'a pu être lu.

```powershell
python scripts/collecte.py --decouvrir   # regarder la donnée brute, sans rien écrire
python scripts/collecte.py --test        # transformer sans MongoDB, résultat dans data/
python scripts/collecte.py               # collecte réelle
```

**Heures de mise à jour.** L'API donne l'heure de Paris avec l'étiquette « +00:00 ». Vérifié le 04/12/2026 face au fichier annuel officiel : la collecte relit donc ces heures comme des heures de Paris avant de les convertir en UTC ([`instantane.py`](src/carburants/sources/instantane.py)). Les anciens relevés ont été corrigés par [`scripts/corriger_heures_api.py`](scripts/corriger_heures_api.py).

### 5.2 Historique et couches Silver / Gold

Les notebooks Colab chargent l'historique 2025-2026, puis PySpark le transforme : un prix par station, par carburant et par jour (Silver), puis des agrégats par département, au niveau national et par type de route (Gold : médiane, quartiles, moyenne, min, max, nombre de stations ayant changé leur prix). Le Gold est envoyé dans MongoDB (`prix_departement_jour`, `prix_national_jour`, `prix_route_jour`).

Après le dernier jour de l'historique, `gold_quotidien.py` calcule **les mêmes agrégats, avec les mêmes règles** à partir de la collecte (lignes marquées `source: "collecte"`). `pipelines_mongo/controle_coherence.py` vérifie que MongoDB et PySpark donnent les mêmes chiffres.

### 5.3 Indicateurs du jour

Quatre pipelines d'agrégation, rejouables aussi dans MongoDB Compass : prix par département, surcoût autoroute, ruptures (pénuries en cours / abandons probables), évolution sur 7 jours. Détails : [`pipelines_mongo/README.md`](pipelines_mongo/README.md).

**Règles communes à tout le projet** : un prix est valide entre 0,50 et 4 €/L ; un prix non mis à jour depuis plus de 30 jours est périmé ; une rupture « temporaire » de plus de 30 jours est un abandon probable ; les médianes et quartiles sont **exacts** (même interpolation que PySpark).

### 5.4 Europe

`scripts/collecte_europe.py` alimente `prix_europe_hebdo`, `consommation_europe`, `pays` et `marches_quotidiens`. Le notebook 04 décompose le prix (taxes, hors taxes, Brent, raffinage et marges), compare la France à ses voisins et calcule le plein d'un transporteur (TVA récupérée, remboursement d'accise).

Résultats (Gazole) :
- France au 30/11/2026 : 2,019 €/L TTC (20e sur 27), 1,075 €/L hors taxes (3e moins cher) ; l'Espagne est 28,8 ct/L moins chère. Pour un poids lourd, faire le plein en Espagne plutôt qu'en France économise 4 645 € par an.
- Raffinage, transport et marges : 0,36 €/L en 2025, 0,61 €/L en 2026 ; le brut passe de 51 % à 45 % du prix hors taxes.
- Le Brent atteint la pompe en une semaine ; la première semaine, une hausse est répercutée presque deux fois plus fort qu'une baisse, écart effacé après 4 semaines.
- Baisses de taxes de 2026 (18 pays sur 27, pas la France) : part retrouvée à la pompe d'environ 100 % en Allemagne au printemps, 74 % et 88 % en Espagne, 65 % en Italie, 45 % en Allemagne à l'automne (différence de différences, témoins : France, Belgique, Pays-Bas).
- Contrôle : le Bulletin UE et la médiane de nos stations françaises diffèrent de 0 à 3 ct/L par semaine.

### 5.5 Graphe Neo4j

Les stations sont reliées à leurs 5 voisines les plus proches (moins de 10 km) pour étudier la concurrence locale : voisine la moins chère, surcoût d'autoroute face à la voisine hors autoroute, stations isolées. Détails : [`graphe_neo4j/README.md`](graphe_neo4j/README.md).

Résultats (Gazole, 9 452 stations au prix à jour) :
- 30,6 % des stations ont une voisine au moins 5 ct/L moins chère à moins de 5 km.
- Une station d'autoroute coûte 15,4 ct/L de plus (médiane) que sa voisine hors autoroute la plus proche, à 3,3 km en moyenne.
- Les voisines ne s'alignent presque pas : écart médian de 4,8 ct/L entre voisines hors autoroute, contre 5,0 ct/L entre stations du même département à plus de 20 km.
- Une station sans concurrente à 5 km n'est que 1 ct/L plus chère que la médiane de son département.

### 5.6 Entrepôt MySQL pour Power BI

`mysql_entrepot/charger_mysql.py` charge la France (Gold) et l'Europe dans une constellation de **6 tables de faits** et **5 dimensions partagées** (date, carburant, département, type de route, pays), avec clés étrangères, contraintes `CHECK`, chargement incrémental et journal des chargements. Des procédures stockées répondent aux questions métier (`ps_comparer_france`, `ps_plein_transporteur`, `ps_departements_extremes`…) et des vues déjà jointes servent Power BI.

```powershell
python mysql_entrepot/charger_mysql.py --tout   # premier chargement
python mysql_entrepot/charger_mysql.py          # ensuite : incrémental
```

Détails : [`mysql_entrepot/README.md`](mysql_entrepot/README.md).

### 5.7 Tableau de bord Power BI

Le rapport [`visualisation/power_bi/`](visualisation/power_bi/) (format PBIP, versionnable) lit l'entrepôt MySQL. Les mesures DAX sont rangées par page.

| Page | Public | Contenu |
|---|---|---|
| 1. La France aujourd'hui | Tous | prix national du jour, variation sur 7 jours, surcoût autoroute, carte des départements, régions |
| 2. La France face à l'Europe | Décideur, particulier | prix décomposé par pays (hors taxes, accises, TVA), rangs, Brent |
| 3. Les baisses de taxes de 2026 | Décideur public | baisse des accises par pays et par mois, écart avec les pays témoins |
| 4. Le transporteur | Transporteur | prix particulier et prix transporteur par pays, coût annuel d'un camion |
| 5. Qualité des données | Jury | Bulletin UE face à nos stations, journal des chargements |

Le 08/12/2026, la page 1 affiche un Gazole à 1,999 €/L (−1,9 ct/L sur 7 jours) sur 9 452 stations, et un dégradé du bleu à l'Ouest vers l'orange à l'Est. Avant une démonstration : `charger_mysql.py`, puis *Actualiser*. Détails : [`visualisation/power_bi/README.md`](visualisation/power_bi/README.md).

### 5.8 Machine learning

Le notebook [`05_ml_colab.ipynb`](notebooks/05_ml_colab.ipynb) (Colab, scikit-learn) lit MongoDB et écrit ses résultats en CSV et en graphiques HTML sur Drive.

**Profils de départements (clustering).** 8 variables par département sur la dernière année (écart au prix national, volatilité, dispersion, réactivité des stations, taille du marché, part d'autoroute, part d'automates, densité), standardisées, puis k-means ; k choisi par le coude et la silhouette ; DBSCAN pour les atypiques.

| Profil | Départements | Écart moyen au national | Stations qui changent leur prix chaque jour |
|---|---|---|---|
| Petite couronne : chère et sous pression concurrentielle | 5 | +4,0 ct/L | 67 % |
| Grands marchés de passage | 52 | −0,1 ct/L | 42 % |
| France rurale aux prix figés | 39 | +0,5 ct/L | 30 % |

Le niveau de prix ne sépare pas les profils : c'est la dynamique de concurrence. Atypiques : Paris et la petite couronne, le Territoire de Belfort (petit échantillon). La Corse, aux prix encadrés, s'écarte du national de −25,9 à +20,1 ct/L selon que les prix du continent montent ou baissent.

**Prix attendu des stations (régression).** Cible : l'écart du prix d'une station à la médiane de son département (9 507 stations). Variables : autoroute, automate 24 h/24, services, nombre de carburants, concurrence à 5 km. Validation croisée à 5 plis.

| Modèle | R² | Erreur absolue moyenne |
|---|---|---|
| Forêt aléatoire | 0,290 | 4,91 ct/L |
| Arbre de décision | 0,258 | 5,06 ct/L |
| Régression linéaire | 0,256 | 5,14 ct/L |
| Référence : la médiane du département | 0 | 5,61 ct/L |

À profil égal, l'autoroute ajoute 14,4 ct/L ; les marqueurs des stations de grande surface (distributeur de billets, nombre de carburants, automate) font baisser le prix de 1,6 à 2 ct/L, sans en être la cause ; la concurrence locale pèse peu. Le reste de l'écart tient surtout à l'enseigne, absente des données. Le prix attendu de chaque station est prédit hors échantillon (`cross_val_predict`) pour repérer les stations chères pour leur profil et les bonnes adresses.

---

## 6. Volet 1 : le relevé du 30/10/2026 dans Tableau

### 6.1 Les données

Fichier CSV du flux instantané, séparateur `;`, 47 colonnes, **9 820 stations** (voir [`data/README.md`](data/README.md)).

| Indicateur | Valeur |
|---|---|
| Stations | 9 820 |
| Prix publiés (station × carburant) | 30 999 |
| Prix **analysables** | 29 043 (93,7 %) |
| Prix non analysables | 1 956 (1 872 périmés + 138 aberrants − 54 cumulant les deux) |
| Ruptures | 24 818 dont 4 694 temporaires |
| Stations sans aucun prix | 565 |

### 6.2 Architecture

![Architecture du volet 1](docs/images/architecture.png)

| Étape | Outil | Rôle |
|---|---|---|
| Import / ELT | Navicat Premium Lite 18 | chargement du CSV brut, puis transformation en SQL |
| Stockage | MySQL 8 | base `carburants` |
| Connexion | MySQL Connector/ODBC (DSN 64 bits) | pont entre MySQL et Tableau |
| Visualisation | Tableau Desktop (édition gratuite) | 5 tableaux de bord |
| Restitution | oral de 10 à 15 min | voir [`presentation/`](presentation/) |

**Choix ELT :** le fichier est d'abord chargé tel quel dans une table de **staging** (`stg_carburant`, 47 colonnes **toutes en TEXT** pour qu'aucune ligne ne soit rejetée), puis transformé en SQL. Chaque règle est écrite, commentée et rejouable sans réimporter le fichier.

### 6.3 Modèle de données : constellation

![Modèle](docs/images/modele_constellation.png)

- **2 tables de faits** : `fait_prix` et `fait_rupture` (grain : une station × un carburant), qui partagent les dimensions.
- **4 dimensions** : `dim_station` (géographie incluse), `dim_carburant`, `dim_date` (générée par CTE récursive, avec un membre « date inconnue » de clé 0), `dim_service`.
- **1 table pont** : `pont_station_service`.

**Qualité : marquer, ne jamais supprimer.** `est_perime = 1` si le prix a plus de 30 jours ; `est_aberrant = 1` s'il sort de la plage Q1 − 3×IQR / Q3 + 3×IQR, calculée par carburant et par type de voie. Un **prix analysable** vérifie `est_perime = 0 AND est_aberrant = 0`.

### 6.4 Reproduire

1. Exécuter [`sql/creation_base.sql`](sql/creation_base.sql), puis importer le CSV ([`sql/import.sql`](sql/import.sql) ou l'*Import Wizard* de Navicat). **Contrôle : 9 820 lignes.**
2. Exécuter dans l'ordre les scripts de [`sql/transformation/`](sql/transformation/) :

| Script | Rôle |
|---|---|
| `01_creation_tables.sql` | crée dimensions, pont et faits (clés étrangères) |
| `02_chargement_dimensions.sql` | alimente les dimensions (`dim_date` par CTE récursive, services par `JSON_TABLE`) |
| `03_chargement_faits.sql` | dépivote les 6 colonnes de prix, type les valeurs, pose `est_perime` et `est_aberrant` |
| `04_controles.sql` | 18 contrôles de cohérence (comptages, doublons, clés orphelines…) |

3. Créer un DSN **système 64 bits** `carburants_dsn` (serveur `localhost`, port `3306`, base `carburants`), puis dans Tableau : *Autres bases de données (ODBC)*. Utiliser des **relations** (pas des jointures) entre les faits et les dimensions, et créer un **extrait** `.hyper` pour disposer de `MEDIAN` et `PERCENTILE`.
4. [`sql/analyses.sql`](sql/analyses.sql) retrouve chaque chiffre affiché dans Tableau par une requête indépendante.

Champs calculés et clustering : [`visualisation/README.md`](visualisation/README.md).

### 6.5 Les cinq tableaux de bord

| Tableau de bord | Ce qu'on y lit |
|---|---|
| 1 · Vue d'ensemble | 93,7 % des prix sont analysables. Le Gazole est le plus couvert (8 964 prix), le SP95 l'un des moins (2 708). Les prix périmés se concentrent sur des carburants peu vendus et en Corse. |
| 2 · Géographie et dispersion (Gazole) | Dans un même département, l'écart entre stations peut dépasser 13 € sur un plein de 50 L (Paris : IQR 26,4 c€/L). 94 départements ont au moins 30 prix Gazole. |
| 3 · Leviers d'économie | Sur le Gazole, l'autoroute coûte en médiane **+7,9 c€/L (+3,3 %)**. Le choix de la station pèse bien plus (≈ 13 € par plein entre quartiles à Paris) que l'automate 24/24 (≈ 0,17 €). Paramètre « Taille du plein ». |
| 4 · Ruptures | 4 694 ruptures temporaires ; environ 22 % durent depuis plus d'un an, ce qui interroge sur leur caractère « temporaire ». |
| 5 · Clustering (k-means) | Départements regroupés sur la médiane, l'IQR, la part de périmés et le nombre de stations (variables normalisées, k = 3, 4 et 6 comparés) : chers et dispersés / moyens / bon marché et homogènes. |

Captures : [`captures/`](captures/).

### 6.6 Résultats clés du relevé

- Prix médian du Gazole : **2,399 €/L** (route 2,399 ; autoroute 2,478).
- Surcoût autoroute : Gazole +3,3 %, SP98 +4,5 %, E10 +6,4 %, GPLc +10,7 %, E85 +18,2 %.
- **Le palier à 2,250 €/L.** Une part importante des stations affiche exactement 2,250 € pour le Gazole. Les sources publiques indiquent un plafond de prix de TotalEnergies (2,25 €/L gazole depuis le 22 juillet 2026, sur son réseau métropolitain). **Plausible mais non démontrable avec ces données**, qui ne contiennent pas l'enseigne. Environ 10 % des stations affichent 2,399 €, ce qui place la médiane à ce niveau.

---

## 7. Limites et pistes

- **Pas d'enseigne** dans les données : elle explique sans doute une grande part de l'écart entre stations (R² de 0,29), et l'hypothèse du plafond à 2,250 €/L ne peut pas être vérifiée.
- L'historique station par station commence en **2025** ; l'Europe remonte à 2005, mais par pays et par semaine seulement.
- La collecte quotidienne par station a commencé le **03/12/2026** : le prix moyen d'une station dans le notebook 05 porte pour l'instant sur quelques jours.
- La variable « autoroute » du fichier officiel inclut des voies rapides urbaines.
- MongoDB Atlas gratuit est plafonné à **512 Mo** : la taille de la base est suivie à chaque collecte (`journal_collectes`). GitHub lance la collecte planifiée l'après-midi, pas le matin.
- Les remboursements d'accise des transporteurs ne sont renseignés que pour la France et les pays comparés ; la Pologne et l'Irlande sont exclues des analyses de taxes (données incohérentes).
- Seuils de méthode (30 jours pour un prix périmé ou un abandon, 3×IQR pour l'aberrance) : choix discutables à la marge.
- **Pistes :** relation « qui mène, qui suit » entre stations voisines et marchés locaux dans le graphe ; une page Power BI pour le machine learning ; prévision des prix à 7 jours ; une variable montagne ou tourisme dans la régression.

---

## Structure du dépôt

```
.
├── .github/workflows/     # collecte quotidienne (GitHub Actions)
├── src/carburants/        # package Python : configuration, MongoDB, HTTP, sources (flux, Bulletin UE, marchés), carte
├── scripts/               # points d'entrée : collecte, collecte_europe, carte, corrections ponctuelles
│   └── python/            # audit préliminaire du CSV (volet 1, facultatif)
├── notebooks/             # Colab : historique, PySpark (Silver/Gold), Europe, machine learning
├── pipelines_mongo/       # pipelines d'agrégation, Gold quotidien, contrôle MongoDB / PySpark, exports Compass
├── graphe_neo4j/          # préparation des CSV et requêtes Cypher
├── mysql_entrepot/        # entrepôt carburants_dw : schéma, procédures, vues, chargeur
├── referentiels/          # pays européens (taxe carbone, raffinage)
├── sql/                   # volet 1 : base carburants, transformation, analyses
├── visualisation/         # Power BI (power_bi/, format PBIP) ; volet 1 : classeur Tableau
├── captures/              # captures des tableaux de bord
├── presentation/          # support et script de l'oral
├── docs/                  # schémas, audit préliminaire
├── data/                  # README seul : aucune donnée versionnée
└── archive/               # premier modèle (3NF) et vues non retenues
```

## Auteur
Vincent Viveganantha — formation Data Analyst (AJC).
