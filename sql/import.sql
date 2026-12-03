-- =====================================================================
--  import.sql : chargement du CSV brut dans stg_carburant
--  (alternative scriptée à l'Import Wizard de Navicat)
--
--  Avant de lancer :
--   1. Télécharger le CSV (voir data/README.md) et adapter le chemin
--      ci-dessous (barres obliques "/" même sous Windows).
--   2. Autoriser le chargement local, une fois, avec un compte admin :
--        SET GLOBAL local_infile = 1;
--      (et activer "allowLoadLocalInfile" / OPT_LOCAL_INFILE côté client)
--
--  Format de la source : séparateur ';', texte entre guillemets doubles
--  (champs JSON), fins de ligne Windows (\r\n), 1re ligne = en-tête.
--  Résultat attendu : 9 820 lignes.
-- =====================================================================
USE carburants;

TRUNCATE TABLE stg_carburant;

LOAD DATA LOCAL INFILE 'C:/chemin/vers/prix-carburants_20261030.csv'
INTO TABLE stg_carburant
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ';' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\r\n'
IGNORE 1 LINES;

SELECT COUNT(*) AS lignes_chargees, 9820 AS attendu FROM stg_carburant;
