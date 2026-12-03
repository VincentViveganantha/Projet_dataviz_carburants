-- =====================================================================
--  Étape 2 (OPTIONNEL) - Alternative scriptée à l'Import Wizard de Navicat
--  Charge le CSV brut dans la table de staging en une seule instruction.
--
--  Avant de lancer :
--   1. Remplacer le chemin par celui du fichier sur ton PC
--      (barres obliques "/" même sous Windows).
--   2. Autoriser le chargement local (une fois, connecté en root) :
--        SET GLOBAL local_infile = 1;
--
--  Détails du format de la source :
--   - séparateur ';', texte entre guillemets doubles (champs JSON)
--   - fins de ligne Windows (\r\n)
--   - 1re ligne = en-tête -> ignorée
--   - les colonnes du CSV et de la table sont dans le même ordre
-- =====================================================================
USE carburants;

TRUNCATE TABLE stg_carburants_brut;

LOAD DATA LOCAL INFILE 'C:/projet_carburants/data/raw/prix-carburants_20261030.csv'
INTO TABLE stg_carburants_brut
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ';' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\r\n'
IGNORE 1 LINES;

SELECT COUNT(*) AS lignes_chargees, 9820 AS attendu FROM stg_carburants_brut;
