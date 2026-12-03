-- =====================================================================
--  CONSTELLATION - Script 2/4 : chargement des dimensions et du pont
--  Source : stg_carburant (copie brute du CSV, tout en texte)
--  Prérequis : script 01 exécuté (tables vides)
--
--  Rappel : avec LOAD DATA, une case vide du CSV vaut '' (et non NULL).
--  NULLIF(TRIM(x), '') ramène les deux cas à NULL.
-- =====================================================================
USE carburants;

-- =====================================================================
-- 1. dim_date : calendrier du 01/01/2004 au 31/12/2026 + membre inconnu
--    Attendu : 8 402 lignes
-- =====================================================================
SET SESSION cte_max_recursion_depth = 10000;  -- 8 401 jours > limite par défaut (1 000)
SET lc_time_names = 'fr_FR';                  -- noms de mois et de jours en français

-- Membre inconnu : accueille les faits dont la date est invalide
INSERT INTO dim_date (date_key, date_complete, annee, trimestre, mois, libelle_mois,
                      jour, jour_semaine, libelle_jour, est_week_end)
VALUES (0, NULL, NULL, NULL, NULL, 'Inconnu', NULL, NULL, 'Inconnu', NULL);

-- Calendrier généré par une CTE récursive : on part du 01/01/2004 et on
-- ajoute un jour tant qu'on n'a pas atteint le 31/12/2026
INSERT INTO dim_date (date_key, date_complete, annee, trimestre, mois, libelle_mois,
                      jour, jour_semaine, libelle_jour, est_week_end)
WITH RECURSIVE calendrier (d) AS (
    SELECT DATE('2004-01-01')
    UNION ALL
    SELECT d + INTERVAL 1 DAY FROM calendrier WHERE d < '2026-12-31'
)
SELECT
    CAST(DATE_FORMAT(d, '%Y%m%d') AS UNSIGNED),
    d,
    YEAR(d),
    QUARTER(d),
    MONTH(d),
    MONTHNAME(d),
    DAY(d),
    WEEKDAY(d) + 1,                 -- WEEKDAY : 0 = lundi
    DAYNAME(d),
    WEEKDAY(d) >= 5                 -- samedi (5) ou dimanche (6)
FROM calendrier;

-- =====================================================================
-- 2. dim_carburant : référentiel saisi à la main
--    Attendu : 6 lignes
-- =====================================================================
INSERT INTO dim_carburant (carburant_key, code_carburant, libelle_carburant, famille) VALUES
    (1, 'Gazole', 'Gazole (B7)',        'Diesel'),
    (2, 'SP95',   'Sans-plomb 95 (E5)', 'Essence'),
    (3, 'E85',    'Superéthanol E85',   'Superéthanol'),
    (4, 'GPLc',   'GPL carburant',      'GPL'),
    (5, 'E10',    'Sans-plomb 95-E10',  'Essence'),
    (6, 'SP98',   'Sans-plomb 98',      'Essence');

-- =====================================================================
-- 3. dim_station : 1 ligne par station, géographie incluse
--    Attendu : 9 820 lignes
--    - 4 stations sans département : code déduit du code postal,
--      noms du département et de la région repris d'une autre station
--      du même département (sous-requête "ref")
--    - coordonnées : la source les multiplie par 100 000
-- =====================================================================
INSERT INTO dim_station (id_station, adresse, code_postal, ville,
                         code_departement, nom_departement, code_region, nom_region,
                         type_route, libelle_type_route, latitude, longitude, automate_24_24)
SELECT
    CAST(TRIM(s.`id`) AS UNSIGNED),
    TRIM(s.`Adresse`),
    TRIM(s.`Code postal`),
    COALESCE(NULLIF(TRIM(s.`Ville`), ''), 'Non renseignée'),
    s.code_dep,
    ref.nom_departement,
    ref.code_region,
    ref.nom_region,
    TRIM(s.`pop`),
    CASE TRIM(s.`pop`) WHEN 'A' THEN 'Autoroute' ELSE 'Route' END,
    ROUND(CAST(s.`latitude`  AS DECIMAL(15,6)) / 100000, 6),
    ROUND(CAST(s.`longitude` AS DECIMAL(15,6)) / 100000, 6),
    CASE WHEN TRIM(s.`Automate 24-24 (oui/non)`) = 'Oui' THEN 'Oui' ELSE 'Non' END
FROM (
    -- chaque station + son code département (déduit du code postal s'il manque)
    SELECT stg.*,
           COALESCE(NULLIF(TRIM(stg.code_departement), ''), LEFT(TRIM(stg.`Code postal`), 2)) AS code_dep
    FROM stg_carburant stg
) s
JOIN (
    -- référentiel des 96 départements, construit à partir des stations renseignées
    SELECT TRIM(code_departement)  AS code_departement,
           MIN(TRIM(`Département`)) AS nom_departement,
           MIN(TRIM(code_region))   AS code_region,
           MIN(TRIM(`Région`))      AS nom_region
    FROM stg_carburant
    WHERE NULLIF(TRIM(code_departement), '') IS NOT NULL
    GROUP BY TRIM(code_departement)
) ref ON ref.code_departement = s.code_dep;

-- =====================================================================
-- 4. dim_service et pont_station_service : lecture du JSON "services"
--    Forme : {"service": ["Laverie", "Wifi", ...]}  ou  {"service": "Laverie"}
--    On ramène toujours la valeur à un tableau, puis JSON_TABLE en fait
--    une ligne par service.
--    Attendu : 27 services, 63 004 liens
--
--    4a. La liste JSON est d'abord stockée dans une table temporaire avec
--        une VRAIE colonne de type JSON : JSON_TABLE exige une colonne
--        ou une constante, pas une expression calculée (sinon erreur 1210
--        "Incorrect arguments to JSON_TABLE").
-- =====================================================================
DROP TEMPORARY TABLE IF EXISTS tmp_services_json;
CREATE TEMPORARY TABLE tmp_services_json (
    id_station INT UNSIGNED NOT NULL,
    liste      JSON         NOT NULL
);

INSERT INTO tmp_services_json (id_station, liste)
SELECT CAST(TRIM(`id`) AS UNSIGNED),
       CASE WHEN JSON_TYPE(JSON_EXTRACT(`services`, '$.service')) = 'ARRAY'
            THEN JSON_EXTRACT(`services`, '$.service')
            ELSE JSON_ARRAY(JSON_EXTRACT(`services`, '$.service'))
       END
FROM stg_carburant
WHERE NULLIF(TRIM(`services`), '') IS NOT NULL;

-- 4b. Une ligne par station x service
DROP TEMPORARY TABLE IF EXISTS tmp_services;
CREATE TEMPORARY TABLE tmp_services AS
SELECT DISTINCT
       t.id_station,
       TRIM(jt.libelle) COLLATE utf8mb4_0900_ai_ci AS libelle
FROM tmp_services_json t,
     JSON_TABLE(t.liste, '$[*]' COLUMNS (libelle VARCHAR(80) PATH '$')) jt;

INSERT INTO dim_service (libelle_service)
SELECT DISTINCT libelle FROM tmp_services ORDER BY libelle;

INSERT INTO pont_station_service (station_key, service_key)
SELECT ds.station_key, sv.service_key
FROM tmp_services t
JOIN dim_station ds ON ds.id_station = t.id_station
JOIN dim_service sv ON sv.libelle_service = t.libelle COLLATE utf8mb4_0900_ai_ci;

DROP TEMPORARY TABLE tmp_services;
DROP TEMPORARY TABLE tmp_services_json;

-- =====================================================================
-- Bilan
-- =====================================================================
SELECT 'dim_date' AS table_cible, COUNT(*) AS lignes, 8402 AS attendu FROM dim_date
UNION ALL SELECT 'dim_carburant',        COUNT(*), 6     FROM dim_carburant
UNION ALL SELECT 'dim_station',          COUNT(*), 9820  FROM dim_station
UNION ALL SELECT 'dim_service',          COUNT(*), 27    FROM dim_service
UNION ALL SELECT 'pont_station_service', COUNT(*), 63004 FROM pont_station_service;
