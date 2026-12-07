# Observatoire des prix des carburants en France

Projet de formation Data Analyst : de l'open data jusqu'aux tableaux de bord, en deux volets.

- **Volet 1 : un relevé, analysé en profondeur.** Le relevé instantané du 30/10/2026 (9 820 stations) est chargé dans MySQL, modélisé en **constellation** et restitué dans cinq tableaux de bord **Tableau Desktop**, dont un de **machine learning** (clustering k-means).
- **Volet 2 : une chaîne de données qui tourne chaque jour.** Collecte automatique (GitHub Actions) vers **MongoDB Atlas**, historique 2025-2026 traité avec **PySpark**, couche Gold mise à jour chaque jour, comparaison avec l'**Europe** (Bulletin pétrolier, Brent, euro/dollar), graphe **Neo4j** des stations voisines et entrepôt **MySQL** pour **Power BI**.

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
| 7 | Le prix français dépend-il des taxes ou du pétrole et du raffinage ? Où un transporteur paie-t-il le moins ? | notebook 04 ; procédures MySQL |
| 8 | Une station fixe-t-elle son prix en fonction de ses voisines ? | graphe Neo4j |

**Public visé :** responsables achats / flotte, qui décident d'une politique d'approvisionnement.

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
                                                              └──► MySQL carburants_dw ──► Power BI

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
| Volet 1 | [`sql/`](sql/), [`visualisation/`](visualisation/) | MySQL, Navicat, Tableau | analyse du relevé du 30/10/2026 |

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

> Aucun mot de passe n'est stocké dans ce dépôt. En local, les secrets sont lus dans `.env` (ignoré par git) ; sur GitHub, `MONGO_URI` est un *secret* du dépôt (*Settings > Secrets and variables > Actions*).

---

## 5. La chaîne quotidienne (volet 2)

### 5.1 Collecte automatique

Le workflow [`.github/workflows/collecte_quotidienne.yml`](.github/workflows/collecte_quotidienne.yml) se lance chaque matin (04:37 UTC) ou à la main (*Run workflow*). Il enchaîne :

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

### 5.5 Graphe Neo4j

Les stations sont reliées à leurs 5 voisines les plus proches (moins de 10 km) pour étudier la concurrence locale : voisine la moins chère, surcoût d'autoroute face à la voisine hors autoroute, stations isolées. Détails : [`graphe_neo4j/README.md`](graphe_neo4j/README.md).

### 5.6 Entrepôt MySQL pour Power BI

`mysql_entrepot/charger_mysql.py` charge la France (Gold) et l'Europe dans une constellation de **6 tables de faits** et **5 dimensions partagées** (date, carburant, département, type de route, pays), avec clés étrangères, contraintes `CHECK`, chargement incrémental et journal des chargements. Des procédures stockées répondent aux questions métier (`ps_comparer_france`, `ps_plein_transporteur`, `ps_departements_extremes`…) et des vues déjà jointes servent Power BI.

```powershell
python mysql_entrepot/charger_mysql.py --tout   # premier chargement
python mysql_entrepot/charger_mysql.py          # ensuite : incrémental
```

Détails : [`mysql_entrepot/README.md`](mysql_entrepot/README.md).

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

- **Pas d'enseigne** dans les données : impossible de comparer les marques ou de vérifier l'hypothèse du plafond.
- L'historique station par station commence en **2025** ; l'Europe remonte à 2005, mais par pays et par semaine seulement.
- MongoDB Atlas gratuit est plafonné à **512 Mo** : la taille de la base est suivie à chaque collecte (`journal_collectes`).
- Les remboursements d'accise des transporteurs ne sont renseignés que pour la France et les pays comparés.
- Seuils de méthode (30 jours pour un prix périmé ou un abandon, 3×IQR pour l'aberrance) : choix discutables à la marge.
- **Pistes :** prévision des prix (séries temporelles) maintenant que l'historique existe ; relation « qui mène, qui suit » et marchés locaux dans le graphe ; tableaux de bord Power BI sur les vues de l'entrepôt.

---

## Structure du dépôt

```
.
├── .github/workflows/     # collecte quotidienne (GitHub Actions)
├── src/carburants/        # package Python : configuration, MongoDB, HTTP, sources (flux, Bulletin UE, marchés), carte
├── scripts/               # points d'entrée : collecte, collecte_europe, carte, corrections ponctuelles
│   └── python/            # audit préliminaire du CSV (volet 1, facultatif)
├── notebooks/             # Colab : historique, PySpark (Silver/Gold), Europe
├── pipelines_mongo/       # pipelines d'agrégation, Gold quotidien, contrôle MongoDB / PySpark, exports Compass
├── graphe_neo4j/          # préparation des CSV et requêtes Cypher
├── mysql_entrepot/        # entrepôt carburants_dw : schéma, procédures, vues, chargeur
├── referentiels/          # pays européens (taxe carbone, raffinage)
├── sql/                   # volet 1 : base carburants, transformation, analyses
├── visualisation/         # volet 1 : classeur Tableau et champs calculés
├── captures/              # captures des tableaux de bord
├── presentation/          # support et script de l'oral
├── docs/                  # schémas, audit préliminaire
├── data/                  # README seul : aucune donnée versionnée
└── archive/               # premier modèle (3NF) et vues non retenues
```

## Auteur
_Votre nom_ — formation Data Analyst (AJC).
