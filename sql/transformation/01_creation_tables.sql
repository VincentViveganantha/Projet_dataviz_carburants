-- =====================================================================
--  CONSTELLATION - Script 1/4 : création des tables
--  Base : carburants (doit déjà contenir stg_carburant, 9 820 lignes)
--  Navicat : clic droit sur carburants > Execute SQL File...
--            (décocher "Continue on error" et "SET AUTOCOMMIT=0")
--
--  Ordre de création : dimensions d'abord, puis pont et faits, car ces
--  derniers contiennent des clés étrangères vers les dimensions.
--  Le script est rejouable : il supprime d'abord les tables existantes
--  (faits avant dimensions, sinon les clés étrangères bloquent).
-- =====================================================================
USE carburants;

DROP TABLE IF EXISTS fait_rupture;
DROP TABLE IF EXISTS fait_prix;
DROP TABLE IF EXISTS pont_station_service;
DROP TABLE IF EXISTS dim_service;
DROP TABLE IF EXISTS dim_station;
DROP TABLE IF EXISTS dim_carburant;
DROP TABLE IF EXISTS dim_date;

-- ---------------------------------------------------------------------
-- DIMENSION DATE : 1 ligne par jour + 1 "membre inconnu" (date_key = 0)
-- Clé au format AAAAMMJJ (ex. 20261030) : lisible et triable
-- ---------------------------------------------------------------------
CREATE TABLE dim_date (
    date_key       INT          NOT NULL,
    date_complete  DATE         NULL,          -- NULL uniquement pour le membre inconnu
    annee          SMALLINT     NULL,
    trimestre      TINYINT      NULL,
    mois           TINYINT      NULL,
    libelle_mois   VARCHAR(12)  NOT NULL,
    jour           TINYINT      NULL,
    jour_semaine   TINYINT      NULL,          -- 1 = lundi ... 7 = dimanche
    libelle_jour   VARCHAR(12)  NOT NULL,
    est_week_end   TINYINT(1)   NULL,
    CONSTRAINT pk_dim_date PRIMARY KEY (date_key)
);

-- ---------------------------------------------------------------------
-- DIMENSION CARBURANT : référentiel de 6 lignes
-- Clé = identifiant officiel de la source (stable)
-- ---------------------------------------------------------------------
CREATE TABLE dim_carburant (
    carburant_key     TINYINT UNSIGNED NOT NULL,
    code_carburant    VARCHAR(10)      NOT NULL,
    libelle_carburant VARCHAR(40)      NOT NULL,
    famille           VARCHAR(20)      NOT NULL,
    CONSTRAINT pk_dim_carburant PRIMARY KEY (carburant_key),
    CONSTRAINT uq_dim_carburant_code UNIQUE (code_carburant)
);

-- ---------------------------------------------------------------------
-- DIMENSION STATION : 1 ligne par station, géographie incluse (étoile)
-- station_key = clé de substitution générée par MySQL
-- id_station  = clé naturelle (champ "id" de la source)
-- ---------------------------------------------------------------------
CREATE TABLE dim_station (
    station_key        INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    id_station         INT UNSIGNED  NOT NULL,
    adresse            VARCHAR(150)  NOT NULL,
    code_postal        CHAR(5)       NOT NULL,     -- texte : garde le 0 de 05100
    ville              VARCHAR(80)   NOT NULL,
    code_departement   VARCHAR(3)    NOT NULL,     -- '01'..'95', '2A', '2B'
    nom_departement    VARCHAR(60)   NOT NULL,
    code_region        CHAR(2)       NOT NULL,
    nom_region         VARCHAR(60)   NOT NULL,
    type_route         CHAR(1)       NOT NULL,     -- R ou A
    libelle_type_route VARCHAR(10)   NOT NULL,     -- Route ou Autoroute
    latitude           DECIMAL(9,6)  NULL,
    longitude          DECIMAL(9,6)  NULL,
    automate_24_24     VARCHAR(3)    NOT NULL,     -- Oui ou Non
    CONSTRAINT pk_dim_station PRIMARY KEY (station_key),
    CONSTRAINT uq_dim_station_id UNIQUE (id_station),
    CONSTRAINT ck_dim_station_route CHECK (type_route IN ('R', 'A'))
);
CREATE INDEX ix_dim_station_dep ON dim_station (code_departement);

-- ---------------------------------------------------------------------
-- DIMENSION SERVICE : liste des 27 services
-- ---------------------------------------------------------------------
CREATE TABLE dim_service (
    service_key      SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    libelle_service  VARCHAR(80)       NOT NULL,
    CONSTRAINT pk_dim_service PRIMARY KEY (service_key),
    CONSTRAINT uq_dim_service_libelle UNIQUE (libelle_service)
);

-- ---------------------------------------------------------------------
-- TABLE PONT : relation plusieurs-à-plusieurs station <-> service
-- ---------------------------------------------------------------------
CREATE TABLE pont_station_service (
    station_key  INT UNSIGNED      NOT NULL,
    service_key  SMALLINT UNSIGNED NOT NULL,
    CONSTRAINT pk_pont_station_service PRIMARY KEY (station_key, service_key),
    CONSTRAINT fk_pont_station FOREIGN KEY (station_key) REFERENCES dim_station (station_key),
    CONSTRAINT fk_pont_service FOREIGN KEY (service_key) REFERENCES dim_service (service_key)
);

-- ---------------------------------------------------------------------
-- FAIT PRIX - grain : 1 carburant dans 1 station, au relevé du 30/10/2026
-- Mesures : prix_litre, anciennete_jours
-- ---------------------------------------------------------------------
CREATE TABLE fait_prix (
    station_key       INT UNSIGNED      NOT NULL,
    carburant_key     TINYINT UNSIGNED  NOT NULL,
    date_maj_key      INT               NOT NULL,   -- rôle "date de mise à jour"
    prix_litre        DECIMAL(5,3)      NOT NULL,
    date_heure_maj    DATETIME          NOT NULL,
    anciennete_jours  SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    est_perime        TINYINT(1)        NOT NULL DEFAULT 0,
    est_aberrant      TINYINT(1)        NOT NULL DEFAULT 0,
    CONSTRAINT pk_fait_prix PRIMARY KEY (station_key, carburant_key),
    CONSTRAINT fk_prix_station   FOREIGN KEY (station_key)   REFERENCES dim_station (station_key),
    CONSTRAINT fk_prix_carburant FOREIGN KEY (carburant_key) REFERENCES dim_carburant (carburant_key),
    CONSTRAINT fk_prix_date      FOREIGN KEY (date_maj_key)  REFERENCES dim_date (date_key),
    CONSTRAINT ck_prix_positif   CHECK (prix_litre > 0)
);

-- ---------------------------------------------------------------------
-- FAIT RUPTURE - grain : 1 rupture d'un carburant dans 1 station
-- Mesure : duree_jours ; type_rupture = dimension dégénérée
-- ---------------------------------------------------------------------
CREATE TABLE fait_rupture (
    station_key       INT UNSIGNED     NOT NULL,
    carburant_key     TINYINT UNSIGNED NOT NULL,
    date_debut_key    INT              NOT NULL DEFAULT 0,  -- rôle "date de début" ; 0 = inconnue
    type_rupture      VARCHAR(15)      NOT NULL,
    date_heure_debut  DATETIME         NULL,
    duree_jours       INT UNSIGNED     NULL,
    CONSTRAINT pk_fait_rupture PRIMARY KEY (station_key, carburant_key),
    CONSTRAINT fk_rupture_station   FOREIGN KEY (station_key)    REFERENCES dim_station (station_key),
    CONSTRAINT fk_rupture_carburant FOREIGN KEY (carburant_key)  REFERENCES dim_carburant (carburant_key),
    CONSTRAINT fk_rupture_date      FOREIGN KEY (date_debut_key) REFERENCES dim_date (date_key),
    CONSTRAINT ck_rupture_type CHECK (type_rupture IN ('temporaire', 'definitive', 'non_renseigne'))
);
