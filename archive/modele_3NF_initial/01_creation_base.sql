-- =====================================================================
--  Étape 3 - MySQL : création de la base "carburants"
--  À exécuter dans Navicat : clic droit sur la connexion > Execute SQL File...
--  Cible : MySQL 8.0+ (localhost:3306), jeu de caractères utf8mb4.
--
--  Deux zones dans la même base :
--   - STAGING (stg_...) : copie conforme du CSV brut, tout en texte,
--     alimentée par l'Import Wizard de Navicat ;
--   - MODÈLE (tables normalisées 3NF) : alimenté par le script
--     02_transformation.sql, qui nettoie et type les données en SQL.
--  Les tables sont recréées à chaque exécution : le script est rejouable.
-- =====================================================================

DROP DATABASE IF EXISTS carburants;
CREATE DATABASE carburants CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE carburants;

-- ---------------------------------------------------------------------
-- STAGING : 1 colonne par colonne du CSV, mêmes noms, même ordre.
-- Tout est en TEXT : on ne type rien à l'entrée, pour qu'AUCUNE ligne ne
-- soit refusée à l'import. Le typage se fait ensuite, de façon contrôlée,
-- dans 02_transformation.sql.
-- Les noms identiques à l'en-tête du CSV permettent à Navicat d'associer
-- les colonnes automatiquement.
-- ---------------------------------------------------------------------
CREATE TABLE stg_carburants_brut (
    `id` TEXT, `latitude` TEXT, `longitude` TEXT, `Code postal` TEXT, `pop` TEXT,
    `Adresse` TEXT, `Ville` TEXT, `horaires` TEXT, `services` TEXT, `prix` TEXT,
    `rupture` TEXT, `geom` TEXT,
    `Prix Gazole mis à jour le` TEXT, `Prix Gazole` TEXT,
    `Prix SP95 mis à jour le` TEXT,   `Prix SP95` TEXT,
    `Prix E85 mis à jour le` TEXT,    `Prix E85` TEXT,
    `Prix GPLc mis à jour le` TEXT,   `Prix GPLc` TEXT,
    `Prix E10 mis à jour le` TEXT,    `Prix E10` TEXT,
    `Prix SP98 mis à jour le` TEXT,   `Prix SP98` TEXT,
    `Début rupture e10 (si temporaire)` TEXT,    `Type rupture e10` TEXT,
    `Début rupture sp98 (si temporaire)` TEXT,   `Type rupture sp98` TEXT,
    `Début rupture sp95 (si temporaire)` TEXT,   `Type rupture sp95` TEXT,
    `Début rupture e85 (si temporaire)` TEXT,    `Type rupture e85` TEXT,
    `Début rupture GPLc (si temporaire)` TEXT,   `Type rupture GPLc` TEXT,
    `Début rupture gazole (si temporaire)` TEXT, `Type rupture gazole` TEXT,
    `Carburants disponibles` TEXT, `Carburants indisponibles` TEXT,
    `Carburants en rupture temporaire` TEXT, `Carburants en rupture definitive` TEXT,
    `Automate 24-24 (oui/non)` TEXT, `Services proposés` TEXT,
    `Département` TEXT, `code_departement` TEXT, `Région` TEXT, `code_region` TEXT,
    `horaires détaillés` TEXT
);

-- ---------------------------------------------------------------------
-- Référentiels géographiques : région 1 --- n département 1 --- n station
-- (séparés de la station pour éviter de répéter le nom de la région
--  sur 9 820 lignes : 3e forme normale)
-- ---------------------------------------------------------------------
CREATE TABLE region (
    code_region      CHAR(2)      NOT NULL,
    nom_region       VARCHAR(60)  NOT NULL,
    CONSTRAINT pk_region PRIMARY KEY (code_region)
);

CREATE TABLE departement (
    code_departement VARCHAR(3)   NOT NULL,          -- '01'..'95', '2A', '2B'
    nom_departement  VARCHAR(60)  NOT NULL,
    code_region      CHAR(2)      NOT NULL,
    CONSTRAINT pk_departement PRIMARY KEY (code_departement),
    CONSTRAINT fk_dep_region  FOREIGN KEY (code_region) REFERENCES region (code_region)
);

-- ---------------------------------------------------------------------
-- Station-service (1 ligne par point de vente)
-- ---------------------------------------------------------------------
CREATE TABLE station (
    id_station       INT UNSIGNED  NOT NULL,          -- identifiant officiel de la source
    adresse          VARCHAR(150)  NOT NULL,
    code_postal      CHAR(5)       NOT NULL,          -- texte : conserve le zéro de tête (05100)
    ville            VARCHAR(80)   NULL,              -- 4 stations sans ville dans la source
    code_departement VARCHAR(3)    NOT NULL,
    type_route       CHAR(1)       NOT NULL,          -- R = route, A = autoroute
    latitude         DECIMAL(9,6)  NULL,
    longitude        DECIMAL(9,6)  NULL,
    automate_24_24   TINYINT(1)    NOT NULL DEFAULT 0,
    CONSTRAINT pk_station       PRIMARY KEY (id_station),
    CONSTRAINT fk_station_dep   FOREIGN KEY (code_departement) REFERENCES departement (code_departement),
    CONSTRAINT ck_station_route CHECK (type_route IN ('R', 'A')),
    CONSTRAINT ck_station_lat   CHECK (latitude  BETWEEN 41 AND 51.5),
    CONSTRAINT ck_station_lon   CHECK (longitude BETWEEN -5.5 AND 10)
);
CREATE INDEX ix_station_dep ON station (code_departement);

CREATE TABLE carburant (
    id_carburant      TINYINT UNSIGNED NOT NULL,      -- identifiants de la source (1 = Gazole...)
    code_carburant    VARCHAR(10)  NOT NULL,
    libelle_carburant VARCHAR(40)  NOT NULL,
    famille           VARCHAR(20)  NOT NULL,          -- Diesel, Essence, Superéthanol, GPL
    CONSTRAINT pk_carburant PRIMARY KEY (id_carburant),
    CONSTRAINT uq_carburant_code UNIQUE (code_carburant)
);

-- ---------------------------------------------------------------------
-- Prix : 1 ligne par station x carburant (grain du relevé)
-- Les anomalies sont MARQUÉES (est_perime, est_aberrant), jamais supprimées :
-- la base reste fidèle à la source, le filtrage se fait dans les analyses.
-- ---------------------------------------------------------------------
CREATE TABLE prix (
    id_station       INT UNSIGNED     NOT NULL,
    id_carburant     TINYINT UNSIGNED NOT NULL,
    prix_litre       DECIMAL(5,3)     NOT NULL,       -- en euros, 3 décimales comme la source
    date_maj         DATETIME         NOT NULL,       -- dernière mise à jour déclarée par la station
    anciennete_jours SMALLINT UNSIGNED NOT NULL,      -- date du relevé - date_maj
    est_perime       TINYINT(1)       NOT NULL,       -- 1 si prix non mis à jour depuis > 30 jours
    est_aberrant     TINYINT(1)       NOT NULL,       -- 1 si hors [Q1 - 3 IQR ; Q3 + 3 IQR] (par carburant et segment)
    CONSTRAINT pk_prix           PRIMARY KEY (id_station, id_carburant),
    CONSTRAINT fk_prix_station   FOREIGN KEY (id_station)   REFERENCES station (id_station),
    CONSTRAINT fk_prix_carburant FOREIGN KEY (id_carburant) REFERENCES carburant (id_carburant),
    CONSTRAINT ck_prix_positif   CHECK (prix_litre > 0)
);
CREATE INDEX ix_prix_carburant ON prix (id_carburant);

-- ---------------------------------------------------------------------
-- Ruptures : 1 ligne par station x carburant en rupture
-- ---------------------------------------------------------------------
CREATE TABLE rupture (
    id_station       INT UNSIGNED     NOT NULL,
    id_carburant     TINYINT UNSIGNED NOT NULL,
    type_rupture     VARCHAR(15)      NOT NULL,
    date_debut       DATETIME         NULL,           -- NULL si date source invalide (ex. année 0216)
    duree_jours      INT UNSIGNED     NULL,
    CONSTRAINT pk_rupture           PRIMARY KEY (id_station, id_carburant),
    CONSTRAINT fk_rupture_station   FOREIGN KEY (id_station)   REFERENCES station (id_station),
    CONSTRAINT fk_rupture_carburant FOREIGN KEY (id_carburant) REFERENCES carburant (id_carburant),
    CONSTRAINT ck_rupture_type      CHECK (type_rupture IN ('temporaire', 'definitive', 'non_renseigne'))
);

-- ---------------------------------------------------------------------
-- Services : relation plusieurs-à-plusieurs station <-> service
-- (une station propose n services, un service est proposé par n stations)
-- ---------------------------------------------------------------------
CREATE TABLE service (
    id_service       SMALLINT UNSIGNED NOT NULL,
    libelle_service  VARCHAR(80)       NOT NULL,
    CONSTRAINT pk_service PRIMARY KEY (id_service),
    CONSTRAINT uq_service_libelle UNIQUE (libelle_service)
);

CREATE TABLE station_service (
    id_station       INT UNSIGNED      NOT NULL,
    id_service       SMALLINT UNSIGNED NOT NULL,
    CONSTRAINT pk_station_service PRIMARY KEY (id_station, id_service),
    CONSTRAINT fk_ss_station FOREIGN KEY (id_station) REFERENCES station (id_station),
    CONSTRAINT fk_ss_service FOREIGN KEY (id_service) REFERENCES service (id_service)
);

-- ---------------------------------------------------------------------
-- Traçabilité : métadonnées du relevé chargé et anomalies détectées par l'ETL
-- ---------------------------------------------------------------------
CREATE TABLE releve (
    id_releve        TINYINT UNSIGNED NOT NULL,
    fichier_source   VARCHAR(100)     NOT NULL,
    date_releve      DATETIME         NOT NULL,
    nb_stations      INT UNSIGNED     NOT NULL,
    nb_prix          INT UNSIGNED     NOT NULL,
    nb_ruptures      INT UNSIGNED     NOT NULL,
    date_chargement  TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_releve PRIMARY KEY (id_releve)
);

-- Seuils de détection des prix aberrants, calculés par 02_transformation.sql
-- (conservés en table pour pouvoir justifier chaque prix marqué aberrant)
CREATE TABLE seuil_aberrant (
    id_carburant     TINYINT UNSIGNED NOT NULL,
    type_route       CHAR(1)          NOT NULL,
    nb_prix          INT UNSIGNED     NOT NULL,
    q1               DECIMAL(8,5)     NOT NULL,
    q3               DECIMAL(8,5)     NOT NULL,
    borne_basse      DECIMAL(8,5)     NOT NULL,       -- Q1 - 3 x (Q3 - Q1)
    borne_haute      DECIMAL(8,5)     NOT NULL,       -- Q3 + 3 x (Q3 - Q1)
    CONSTRAINT pk_seuil_aberrant PRIMARY KEY (id_carburant, type_route)
);

CREATE TABLE anomalie (
    id_anomalie      INT UNSIGNED     NOT NULL AUTO_INCREMENT,
    id_station       INT UNSIGNED     NOT NULL,
    id_carburant     TINYINT UNSIGNED NULL,
    type_anomalie    VARCHAR(20)      NOT NULL,       -- GEO_DEDUITE, PRIX_ABERRANT
    detail           VARCHAR(200)     NULL,
    CONSTRAINT pk_anomalie PRIMARY KEY (id_anomalie),
    CONSTRAINT fk_anomalie_station FOREIGN KEY (id_station) REFERENCES station (id_station)
);
