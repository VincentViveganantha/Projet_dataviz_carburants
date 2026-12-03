# Observatoire des prix des carburants en France

Projet de formation Data Analyst : de l'open data jusqu'au tableau de bord, avec une base MySQL modélisée en **constellation** (schéma en étoile à plusieurs faits) et cinq tableaux de bord **Tableau Desktop**, dont un de **machine learning** (clustering k-means).

> Données : relevé instantané du **30/10/2026** (un seul relevé, pas d'historique).

---

## 1. Présentation du projet

**Contexte (fictif, à visée pédagogique).** La direction *Achats & Mobilité* d'une entreprise disposant d'une flotte d'environ 400 véhicules veut comprendre les prix des carburants en France : où et quand faire le plein, combien coûte l'autoroute, quelles stations sont fiables.

**Questions métier traitées**

| # | Question | Tableau de bord |
|---|---|---|
| 1 | Que contient le jeu de données et quelle est sa qualité ? | 1 · Vue d'ensemble |
| 2 | Comment les prix se répartissent-ils entre départements, et où l'écart est-il le plus fort ? | 2 · Géographie et dispersion des prix |
| 3 | Combien coûte l'autoroute, et quels leviers d'économie existent sur un plein ? | 3 · Leviers d'économie |
| 4 | Quels carburants sont en rupture, et depuis combien de temps ? | 4 · Ruptures |
| 5 | Peut-on regrouper les départements selon leur profil de prix ? | 5 · Clustering (machine learning) |

**Public visé :** responsables achats / flotte, qui décident d'une politique d'approvisionnement.

---

## 2. Source et description des données

- **Jeu de données :** « Prix des carburants en France – flux instantané v2 (améliorée) »
- **Producteur :** DGCCRF / ministère de l'Économie, publié sur [data.gouv.fr](https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree)
- **Licence :** Licence Ouverte 2.0
- **Fichier utilisé :** CSV, séparateur `;`, 47 colonnes, **9 820 stations**, relevé du 30/10/2026 (le fichier n'est pas versionné ici : voir [`data/README.md`](data/README.md)).
- **Contenu :** une ligne par station ; adresse, coordonnées, services, horaires, un prix et une date de mise à jour par carburant (Gazole, SP95, E85, GPLc, E10, SP98), les ruptures (temporaires ou définitives), la présence d'un automate 24/24, le département et la région.

**Chiffres clés après transformation**

| Indicateur | Valeur |
|---|---|
| Stations | 9 820 |
| Prix publiés (station × carburant) | 30 999 |
| Prix **analysables** | 29 043 (93,7 %) |
| Prix non analysables | 1 956 (1 872 périmés + 138 aberrants − 54 cumulant les deux) |
| Ruptures | 24 818 dont 4 694 temporaires |
| Stations sans aucun prix | 565 |

---

## 3. Architecture technique

![Architecture](docs/images/architecture.png)

| Étape | Outil | Rôle |
|---|---|---|
| ① Source | data.gouv.fr | CSV open data |
| ② Import / ELT | Navicat Premium Lite 18 | chargement du CSV brut, puis transformation en SQL |
| ③ Stockage | MySQL 8 | base `carburants` |
| ④ Connexion | MySQL Connector/ODBC (DSN 64 bits) | pont entre MySQL et Tableau |
| ⑤ Visualisation | Tableau Desktop (édition gratuite) | 5 tableaux de bord |
| ⑥ Restitution | oral de 10 à 15 min | voir [`presentation/`](presentation/) |

**Choix ELT (Extract, Load, Transform) :** on charge d'abord le fichier tel quel dans MySQL (table de **staging** `stg_carburant`, 47 colonnes **toutes en TEXT** pour qu'aucune ligne ne soit rejetée), puis on transforme en SQL. Chaque règle est écrite, commentée et rejouable sans réimporter le fichier.

### Modèle de données : constellation

![Modèle](docs/images/modele_constellation.png)

- **2 tables de faits** : `fait_prix` (grain : une station × un carburant) et `fait_rupture` (même grain). Elles partagent les dimensions : c'est ce qui fait une *constellation*.
- **4 dimensions** : `dim_station` (géographie incluse), `dim_carburant`, `dim_date` (générée par CTE récursive, avec un membre « date inconnue » de clé 0), `dim_service`.
- **1 table pont** : `pont_station_service` (une station propose plusieurs services).
- **Clés de substitution** pour les stations et les services ; clé officielle pour les carburants (1 Gazole, 2 SP95, 3 E85, 4 GPLc, 5 E10, 6 SP98).

### Qualité des données : marquer, ne jamais supprimer

Deux indicateurs sont posés sur chaque prix, aucune ligne n'est effacée :

- `est_perime = 1` : prix mis à jour il y a plus de 30 jours ;
- `est_aberrant = 1` : prix hors de la plage Q1 − 3×IQR / Q3 + 3×IQR, calculée **par carburant et par type de voie** (route / autoroute) avec des fonctions de fenêtrage.

Un **prix analysable** vérifie `est_perime = 0 AND est_aberrant = 0`. Tous les tableaux de bord s'appuient dessus.

---

## 4. Prérequis et installation

| Logiciel | Version utilisée |
|---|---|
| MySQL Server | 8.x (nécessaire : `JSON_TABLE`, fonctions de fenêtrage, CTE récursives) |
| Navicat Premium Lite | 18 |
| MySQL Connector/ODBC | pilote Unicode, **64 bits** |
| Tableau Desktop | édition gratuite (Free Edition) |

1. Installer MySQL et vérifier que le service écoute sur `localhost:3306`.
2. Installer Navicat et créer une connexion MySQL.
3. Installer le pilote ODBC 64 bits, puis créer le DSN (voir §6).

> Aucun mot de passe n'est stocké dans ce dépôt. Les identifiants se saisissent dans Navicat et dans la fenêtre de connexion de Tableau.

---

## 5. Collecte, préparation et import

1. **Collecte :** télécharger le CSV (voir [`data/README.md`](data/README.md)).
2. **Création de la base et du staging :** exécuter [`sql/creation_base.sql`](sql/creation_base.sql).
3. **Import du CSV brut :** soit l'*Import Wizard* de Navicat (séparateur `;`, qualificateur `"`, « Continue on error » décoché), soit [`sql/import.sql`](sql/import.sql) (`LOAD DATA`). **Contrôle : 9 820 lignes.**
4. **Transformation** (dans l'ordre), via *Exécuter un fichier SQL* :

| Script | Rôle |
|---|---|
| [`sql/transformation/01_creation_tables.sql`](sql/transformation/01_creation_tables.sql) | crée dimensions, pont et faits (clés étrangères) |
| [`sql/transformation/02_chargement_dimensions.sql`](sql/transformation/02_chargement_dimensions.sql) | alimente les dimensions (dont `dim_date` par CTE récursive, services par `JSON_TABLE`) |
| [`sql/transformation/03_chargement_faits.sql`](sql/transformation/03_chargement_faits.sql) | dépivote les 6 colonnes de prix en lignes, type les valeurs (`NULLIF`, `TRIM`, `CAST`, `STR_TO_DATE`), pose `est_perime` et `est_aberrant` |
| [`sql/transformation/04_controles.sql`](sql/transformation/04_controles.sql) | 18 contrôles de cohérence (comptages, doublons, clés orphelines…) |

Principales transformations : typage des textes, coordonnées divisées par 100 000, dates antérieures à 2000 remplacées par « inconnue », dédoublonnage des ruptures (290 doublons écartés), dépivotage des prix.

5. **Vérification des tableaux de bord :** [`sql/analyses.sql`](sql/analyses.sql) retrouve chaque chiffre affiché dans Tableau par une requête indépendante.

---

## 6. Connexion Tableau – MySQL

1. Créer un DSN **système 64 bits** (Administrateur de sources de données ODBC 64 bits) nommé `carburants_dsn`, serveur `localhost`, port `3306`, base `carburants`.
2. Dans Tableau : *Se connecter > Plus > **Autres bases de données (ODBC)** > DSN `carburants_dsn`*, puis saisir l'identifiant et le mot de passe MySQL.
3. Modèle Tableau : **relations** (et non jointures) entre `fait_prix`, `fait_rupture` et les dimensions, ce qui évite de dupliquer les lignes quand on croise deux faits.
4. Créer un **extrait** (`.hyper`) : indispensable pour utiliser `MEDIAN` et `PERCENTILE`, que la connexion ODBC ne gère pas en direct.

Détails et champs calculés : [`visualisation/README.md`](visualisation/README.md).

---

## 7. Les cinq tableaux de bord

Captures dans [`captures/`](captures/).

### Tableau de bord 1 · Vue d'ensemble
- **Objectif :** donner le périmètre et la fiabilité des données.
- **Indicateurs :** stations, prix publiés / analysables / non analysables, couverture par carburant, prix médian par carburant, fraîcheur des prix.
- **Filtres :** région.
- **Lecture :** 93,7 % des prix sont analysables. Le Gazole est le carburant le plus couvert (8 964 prix), le SP95 l'un des moins (2 708). Une partie des prix périmés se concentre sur certains carburants peu vendus et en Corse.

### Tableau de bord 2 · Géographie et dispersion des prix (Gazole)
- **Objectif :** repérer les écarts de prix entre départements.
- **Indicateurs :** médiane, écart interquartile (IQR), écart sur un plein de 50 L, part de prix périmés ; carte et boîtes à moustaches.
- **Filtres :** seuil minimal de 30 prix Gazole par département (94 départements retenus).
- **Lecture :** à l'intérieur d'un même département, l'écart entre stations peut dépasser 13 € sur un plein de 50 L (Paris : IQR 26,4 c€/L). Un palier très fréquent à **2,250 €/L** apparaît (voir §8).

### Tableau de bord 3 · Leviers d'économie (plein de 50 L, paramétrable)
- **Objectif :** comparer ce qui fait baisser la facture.
- **Indicateurs :** surcoût autoroute par carburant, leviers chiffrés en € par plein, comparaison automate 24/24 / station avec personnel.
- **Lecture :** sur le Gazole, l'autoroute coûte en médiane **+7,9 c€/L (+3,3 %)** par rapport à la route. Le choix de la station pèse bien plus (≈ 13 € par plein entre quartiles à Paris) que l'automate (≈ 0,17 €, soit moins de 20 centimes : effet négligeable).

Les montants des cinq leviers (de 13,20 € à environ 0,17 € par plein de 50 L) sont recalculés par le paramètre « Taille du plein ».

### Tableau de bord 4 · Ruptures
- **Objectif :** identifier les carburants et les stations en difficulté d'approvisionnement.
- **Indicateurs :** nombre de ruptures temporaires (4 694), taux de rupture par carburant, durée (tranches d'ancienneté).
- **Lecture :** environ 22 % des ruptures temporaires durent plus d'un an, ce qui interroge sur leur caractère « temporaire ».

### Tableau de bord 5 · Clustering des départements (machine learning)
- **Objectif :** regrouper les départements de profil de prix similaire, sans connaître les groupes à l'avance (apprentissage **non supervisé**).
- **Méthode :** k-means natif de Tableau (*Analytics > Cluster*), variables **normalisées** (médiane, IQR, part de périmés, nombre de stations), 94 départements retenus. Le choix du nombre de groupes `k` s'appuie sur la part de variance expliquée (k = 3, 4, 6 comparés). Les groupes sont **enregistrés** pour figer le résultat.
- **Lecture :** les départements se répartissent en profils (chers et dispersés / moyens / bon marché et homogènes), visibles sur la carte et sur le nuage de points.

---

## 8. Résultats et limites

**Résultats clés**
- 93,7 % des prix sont exploitables ; les 6,3 % restants sont marqués, jamais supprimés.
- Prix médian du Gazole : **2,399 €/L** (route 2,399 ; autoroute 2,478).
- Surcoût autoroute : Gazole +3,3 %, SP98 +4,5 %, E10 +6,4 %, GPLc +10,7 %, E85 +18,2 %.
- Le choix de la station compte plus que l'autoroute ou l'automate.

**Le palier à 2,250 €/L.** Une part importante des stations affiche exactement 2,250 € pour le Gazole. Les sources publiques indiquent un **plafond de prix** mis en place par TotalEnergies (1,99 €/L essence, 2,25 €/L gazole depuis le 22 juillet 2026, sur son réseau métropolitain). **Cette explication est plausible mais non démontrable avec ce jeu de données**, qui ne contient pas l'enseigne. Environ 10 % des stations affichent aussi 2,399 € (« prix en 9 »), au-dessus du plafond car seule une partie du réseau est plafonnée : c'est ce qui place la médiane à 2,399.

**Limites**
- **Un seul relevé** (30/10/2026) : pas d'évolution, pas de prévision. Le clustering est une photographie à une date.
- Pas d'**enseigne** dans les données : impossible de comparer les marques.
- **Prix périmés** concentrés sur certains carburants et territoires (Corse) : exclus des analyses, mais ils existent.
- Seuil d'aberrance (3×IQR) : choix de méthode, discutable à la marge.

**Pistes d'évolution**
- Alimenter la base en continu via l'API (flux mis à jour toutes les 10 minutes) pour obtenir un **historique**, puis charger de façon **incrémentale** (dimensions à historisation, SCD de type 2).
- Croiser avec l'enseigne pour tester l'hypothèse du plafond.
- Avec un historique : prévision des prix (séries temporelles).

---

## 9. Reproduire le projet

1. Cloner le dépôt : `git clone <url-du-depot>`
2. Télécharger le CSV du 30/10/2026 (ou plus récent, voir [`data/README.md`](data/README.md)) et le placer dans `data/`.
3. Exécuter `sql/creation_base.sql`, puis importer le CSV (`sql/import.sql` ou Import Wizard).
4. Exécuter `sql/transformation/01` à `04` dans l'ordre ; contrôler que tout est « OK ».
5. Créer le DSN ODBC `carburants_dsn`.
6. Ouvrir le classeur Tableau (voir [`visualisation/`](visualisation/)), l'actualiser, ou le reconstruire d'après le guide.

> Avec un CSV plus récent, les chiffres changent : les valeurs de ce README correspondent au relevé du 30/10/2026.

---

## Structure du dépôt

```
.
├── README.md
├── .gitignore
├── data/                 # README seul : le CSV n'est pas versionné
├── scripts/python/       # audit préliminaire (annexe, facultatif)
├── sql/
│   ├── creation_base.sql
│   ├── import.sql
│   ├── analyses.sql
│   └── transformation/   # 01 à 04
├── visualisation/        # classeur Tableau + champs calculés
├── captures/             # captures des 5 tableaux de bord
├── presentation/         # support et script de l'oral
├── docs/                 # schémas, audit préliminaire
└── archive/              # premier modèle (3NF) et vues non retenues
```

## Auteur
_Votre nom_ — formation Data Analyst (AJC).
