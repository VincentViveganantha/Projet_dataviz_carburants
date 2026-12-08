-- =====================================================================================
-- Entrepôt de données « carburants_dw » : modèle en constellation
--   5 dimensions partagées : date, carburant, département, type de route, pays
--   6 tables de faits      : France par département / nation / type de route et par jour,
--                            Europe par pays et par semaine, marchés par jour,
--                            consommation par pays et par an
-- Relançable : CREATE ... IF NOT EXISTS, aucune donnée n'est effacée.
-- =====================================================================================

CREATE DATABASE IF NOT EXISTS carburants_dw CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE carburants_dw;

-- ------------------------------------------------------------------ dimensions

CREATE TABLE IF NOT EXISTS dim_date (
    date_id        INT          NOT NULL PRIMARY KEY,      -- AAAAMMJJ, ex. 20261207
    jour           DATE         NOT NULL UNIQUE,
    annee          SMALLINT     NOT NULL,
    trimestre      TINYINT      NOT NULL,
    mois           TINYINT      NOT NULL,
    nom_mois       VARCHAR(10)  NOT NULL,
    annee_iso      SMALLINT     NOT NULL,                  -- année de la semaine ISO
    semaine_iso    TINYINT      NOT NULL,
    lundi_semaine  DATE         NOT NULL,                  -- lien avec les données hebdomadaires
    jour_semaine   TINYINT      NOT NULL,                  -- 1 = lundi … 7 = dimanche
    nom_jour       VARCHAR(10)  NOT NULL,
    est_weekend    BOOLEAN      NOT NULL,
    INDEX ix_date_lundi (lundi_semaine),
    INDEX ix_date_annee_mois (annee, mois)
) ENGINE = InnoDB COMMENT = 'Calendrier de 2005 à la fin de l''année suivante, un jour par ligne';

CREATE TABLE IF NOT EXISTS dim_carburant (
    carburant_id   TINYINT      NOT NULL PRIMARY KEY,      -- mêmes clés que config.CARBURANTS
    code           VARCHAR(10)  NOT NULL UNIQUE,
    libelle        VARCHAR(30)  NOT NULL
) ENGINE = InnoDB;

CREATE TABLE IF NOT EXISTS dim_departement (
    code_departement VARCHAR(3)   NOT NULL PRIMARY KEY,    -- 01 … 95, 2A, 2B, 971 …
    departement      VARCHAR(60)  NOT NULL,
    code_region      VARCHAR(3)   NULL,
    region           VARCHAR(60)  NULL,
    latitude         DECIMAL(8, 5) NULL COMMENT 'station la plus proche du point médian des stations',
    longitude        DECIMAL(8, 5) NULL,
    nb_stations_geo  SMALLINT      NULL COMMENT 'stations ayant servi au calcul du point central'
) ENGINE = InnoDB;

CREATE TABLE IF NOT EXISTS dim_type_route (
    type_route     CHAR(1)      NOT NULL PRIMARY KEY,      -- A = autoroute, R = route
    libelle        VARCHAR(20)  NOT NULL
) ENGINE = InnoDB;

CREATE TABLE IF NOT EXISTS dim_pays (
    code_pays                    CHAR(2)       NOT NULL PRIMARY KEY,
    nom                          VARCHAR(40)   NOT NULL,
    voisin_france                BOOLEAN       NOT NULL DEFAULT FALSE,
    taxe_carbone_eur_t_2026      DECIMAL(8, 2) NULL      COMMENT 'NULL = pas de taxe carbone explicite',
    taxe_carbone_depuis          SMALLINT      NULL,
    raffineries_2025             TINYINT       NULL,
    capacite_raffinage_mt_2025   DECIMAL(6, 1) NULL      COMMENT 'millions de tonnes de brut par an',
    remboursement_pro_eur_l      DECIMAL(7, 5) NULL      COMMENT 'Gazole professionnel, € par litre ; NULL = règle ou inconnu',
    regle_remboursement          VARCHAR(120)  NULL
) ENGINE = InnoDB;

-- ------------------------------------------------------------------ faits France (Gold)

CREATE TABLE IF NOT EXISTS fait_prix_departement_jour (
    date_id                  INT           NOT NULL,
    code_departement         VARCHAR(3)    NOT NULL,
    carburant_id             TINYINT       NOT NULL,
    nb_stations              SMALLINT      NOT NULL,
    prix_median              DECIMAL(6, 4) NOT NULL,
    q1                       DECIMAL(6, 4) NULL,
    q3                       DECIMAL(6, 4) NULL,
    iqr                      DECIMAL(6, 4) NULL,
    prix_moyen               DECIMAL(6, 4) NULL,
    prix_min                 DECIMAL(6, 4) NULL,
    prix_max                 DECIMAL(6, 4) NULL,
    nb_stations_ayant_change SMALLINT      NULL,
    source                   VARCHAR(12)   NOT NULL DEFAULT 'historique',
    PRIMARY KEY (date_id, code_departement, carburant_id),
    INDEX ix_dep_jour_dep (code_departement, carburant_id),
    CONSTRAINT fk_dep_jour_date  FOREIGN KEY (date_id)          REFERENCES dim_date (date_id),
    CONSTRAINT fk_dep_jour_dep   FOREIGN KEY (code_departement) REFERENCES dim_departement (code_departement),
    CONSTRAINT fk_dep_jour_carb  FOREIGN KEY (carburant_id)     REFERENCES dim_carburant (carburant_id),
    CONSTRAINT ck_dep_jour_prix  CHECK (prix_median BETWEEN 0.5 AND 4)
) ENGINE = InnoDB COMMENT = 'Gold France : prix par département, carburant et jour';

CREATE TABLE IF NOT EXISTS fait_prix_national_jour (
    date_id                  INT           NOT NULL,
    carburant_id             TINYINT       NOT NULL,
    nb_stations              SMALLINT      NOT NULL,
    prix_median              DECIMAL(6, 4) NOT NULL,
    q1                       DECIMAL(6, 4) NULL,
    q3                       DECIMAL(6, 4) NULL,
    iqr                      DECIMAL(6, 4) NULL,
    prix_moyen               DECIMAL(6, 4) NULL,
    prix_min                 DECIMAL(6, 4) NULL,
    prix_max                 DECIMAL(6, 4) NULL,
    nb_stations_ayant_change SMALLINT      NULL,
    source                   VARCHAR(12)   NOT NULL DEFAULT 'historique',
    PRIMARY KEY (date_id, carburant_id),
    CONSTRAINT fk_nat_jour_date FOREIGN KEY (date_id)      REFERENCES dim_date (date_id),
    CONSTRAINT fk_nat_jour_carb FOREIGN KEY (carburant_id) REFERENCES dim_carburant (carburant_id),
    CONSTRAINT ck_nat_jour_prix CHECK (prix_median BETWEEN 0.5 AND 4)
) ENGINE = InnoDB COMMENT = 'Gold France : prix national par carburant et jour';

CREATE TABLE IF NOT EXISTS fait_prix_route_jour (
    date_id                  INT           NOT NULL,
    type_route               CHAR(1)       NOT NULL,
    carburant_id             TINYINT       NOT NULL,
    nb_stations              SMALLINT      NOT NULL,
    prix_median              DECIMAL(6, 4) NOT NULL,
    q1                       DECIMAL(6, 4) NULL,
    q3                       DECIMAL(6, 4) NULL,
    iqr                      DECIMAL(6, 4) NULL,
    prix_moyen               DECIMAL(6, 4) NULL,
    prix_min                 DECIMAL(6, 4) NULL,
    prix_max                 DECIMAL(6, 4) NULL,
    nb_stations_ayant_change SMALLINT      NULL,
    source                   VARCHAR(12)   NOT NULL DEFAULT 'historique',
    PRIMARY KEY (date_id, type_route, carburant_id),
    CONSTRAINT fk_route_jour_date  FOREIGN KEY (date_id)      REFERENCES dim_date (date_id),
    CONSTRAINT fk_route_jour_route FOREIGN KEY (type_route)   REFERENCES dim_type_route (type_route),
    CONSTRAINT fk_route_jour_carb  FOREIGN KEY (carburant_id) REFERENCES dim_carburant (carburant_id),
    CONSTRAINT ck_route_jour_prix  CHECK (prix_median BETWEEN 0.5 AND 4)
) ENGINE = InnoDB COMMENT = 'Gold France : prix par type de route (autoroute ou route), carburant et jour';

-- ------------------------------------------------------------------ faits Europe et marchés

CREATE TABLE IF NOT EXISTS fait_prix_pays_semaine (
    date_id            INT           NOT NULL COMMENT 'le lundi de la semaine du Bulletin',
    code_pays          CHAR(2)       NOT NULL,
    carburant_id       TINYINT       NOT NULL,
    prix_ttc           DECIMAL(7, 5) NOT NULL,
    prix_ht            DECIMAL(7, 5) NULL,
    taux_tva           DECIMAL(4, 1) NULL,
    tva                DECIMAL(7, 5) NULL,
    accises_et_autres  DECIMAL(7, 5) NULL,
    part_taxes_pct     DECIMAL(5, 2) NULL,
    PRIMARY KEY (date_id, code_pays, carburant_id),
    INDEX ix_pays_semaine_pays (code_pays, carburant_id),
    CONSTRAINT fk_pays_sem_date FOREIGN KEY (date_id)      REFERENCES dim_date (date_id),
    CONSTRAINT fk_pays_sem_pays FOREIGN KEY (code_pays)    REFERENCES dim_pays (code_pays),
    CONSTRAINT fk_pays_sem_carb FOREIGN KEY (carburant_id) REFERENCES dim_carburant (carburant_id),
    CONSTRAINT ck_pays_sem_prix CHECK (prix_ttc BETWEEN 0.2 AND 4)
) ENGINE = InnoDB COMMENT = 'Bulletin pétrolier UE : prix décomposé par pays, carburant et semaine';

CREATE TABLE IF NOT EXISTS fait_marche_jour (
    date_id          INT           NOT NULL PRIMARY KEY,
    brent_usd_baril  DECIMAL(7, 2) NULL,
    eur_usd          DECIMAL(7, 4) NULL,
    brent_eur_litre  DECIMAL(7, 5) NULL,
    source_brent     VARCHAR(60)   NULL,
    CONSTRAINT fk_marche_date FOREIGN KEY (date_id) REFERENCES dim_date (date_id)
) ENGINE = InnoDB COMMENT = 'Brent et euro/dollar par jour ouvré';

CREATE TABLE IF NOT EXISTS fait_consommation_pays_annee (
    annee            SMALLINT      NOT NULL,
    code_pays        CHAR(2)       NOT NULL,
    carburant_id     TINYINT       NOT NULL,
    consommation_kt  DECIMAL(10, 1) NOT NULL COMMENT 'milliers de tonnes',
    PRIMARY KEY (annee, code_pays, carburant_id),
    CONSTRAINT fk_conso_pays FOREIGN KEY (code_pays)    REFERENCES dim_pays (code_pays),
    CONSTRAINT fk_conso_carb FOREIGN KEY (carburant_id) REFERENCES dim_carburant (carburant_id)
) ENGINE = InnoDB;

-- ------------------------------------------------------------------ traçabilité

CREATE TABLE IF NOT EXISTS journal_chargement (
    id              INT          NOT NULL AUTO_INCREMENT PRIMARY KEY,
    charge_le       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    table_cible     VARCHAR(40)  NOT NULL,
    mode            VARCHAR(12)  NOT NULL,          -- complet ou incrémental
    depuis          DATE         NULL,
    lignes_lues     INT          NOT NULL,          -- documents lus dans MongoDB
    lignes_table    INT          NOT NULL,          -- lignes de la table après chargement
    duree_s         DECIMAL(7, 1) NOT NULL
) ENGINE = InnoDB COMMENT = 'Une ligne par table et par chargement depuis MongoDB';
