-- =====================================================================
--  creation_base.sql : base MySQL + table de staging
--  Étape ③ de l'architecture (Open Data > ETL > MySQL > ODBC > Tableau)
--
--  stg_carburant = table de STAGING (zone d'atterrissage) : copie conforme
--  du CSV, 47 colonnes, TOUTES en TEXT. On ne type rien à l'entrée pour
--  qu'aucune ligne ne soit refusée ; le typage (CAST, STR_TO_DATE...) est
--  fait ensuite, de façon contrôlée, dans sql/transformation/.
--  Les noms de colonnes = en-tête du CSV (association auto dans Navicat).
-- =====================================================================
DROP DATABASE IF EXISTS carburants;
CREATE DATABASE carburants CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE carburants;

CREATE TABLE stg_carburant (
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
