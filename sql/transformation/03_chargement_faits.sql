-- =====================================================================
--  CONSTELLATION - Script 3/4 : chargement des faits
--  Prérequis : script 02 exécuté (dimensions remplies)
--  Les faits se chargent EN DERNIER : ils pointent vers les dimensions.
-- =====================================================================
USE carburants;
SET SQL_SAFE_UPDATES = 0;   -- autorise les UPDATE sans clé dans le WHERE

-- =====================================================================
-- 1. fait_prix : DÉPIVOTAGE des 6 colonnes "Prix X" en lignes
--    1 station avec 4 prix -> 4 lignes (station x carburant)
--    Attendu : 30 999 lignes
-- =====================================================================
INSERT INTO fait_prix (station_key, carburant_key, date_maj_key, prix_litre, date_heure_maj)
SELECT
    ds.station_key,
    u.carburant_key,
    CAST(DATE_FORMAT(u.dt, '%Y%m%d') AS UNSIGNED),
    CAST(u.prix_txt AS DECIMAL(5,3)),
    u.dt
FROM (
    SELECT p.id_txt, p.carburant_key, p.prix_txt,
           -- "2026-10-30T17:00:13+00:00" -> 2026-10-30 17:00:13
           STR_TO_DATE(LEFT(p.maj_txt, 19), '%Y-%m-%dT%H:%i:%s') AS dt
    FROM (
                  SELECT `id` AS id_txt, 1 AS carburant_key, NULLIF(TRIM(`Prix Gazole`), '') AS prix_txt, `Prix Gazole mis à jour le` AS maj_txt FROM stg_carburant
        UNION ALL SELECT `id`, 2, NULLIF(TRIM(`Prix SP95`), ''), `Prix SP95 mis à jour le` FROM stg_carburant
        UNION ALL SELECT `id`, 3, NULLIF(TRIM(`Prix E85`),  ''), `Prix E85 mis à jour le`  FROM stg_carburant
        UNION ALL SELECT `id`, 4, NULLIF(TRIM(`Prix GPLc`), ''), `Prix GPLc mis à jour le` FROM stg_carburant
        UNION ALL SELECT `id`, 5, NULLIF(TRIM(`Prix E10`),  ''), `Prix E10 mis à jour le`  FROM stg_carburant
        UNION ALL SELECT `id`, 6, NULLIF(TRIM(`Prix SP98`), ''), `Prix SP98 mis à jour le` FROM stg_carburant
    ) p
    WHERE p.prix_txt IS NOT NULL          -- case vide = carburant non vendu : pas de ligne
) u
JOIN dim_station ds ON ds.id_station = CAST(TRIM(u.id_txt) AS UNSIGNED);

-- 1a. Date du relevé = mise à jour la plus récente du fichier
SET @date_releve = (SELECT MAX(date_heure_maj) FROM fait_prix);

-- 1b. Ancienneté et prix périmés (> 30 jours sans mise à jour)
--     Attendu : 1 872 prix périmés
UPDATE fait_prix
SET anciennete_jours = TIMESTAMPDIFF(DAY, date_heure_maj, @date_releve),
    est_perime       = (TIMESTAMPDIFF(DAY, date_heure_maj, @date_releve) > 30);

-- 1c. Prix aberrants : hors [Q1 - 3 x IQR ; Q3 + 3 x IQR], seuils calculés
--     PAR CARBURANT ET PAR TYPE DE ROUTE (l'autoroute est structurellement
--     plus chère). MySQL n'a pas de fonction percentile : les quartiles sont
--     obtenus avec ROW_NUMBER() / COUNT() OVER et une interpolation linéaire
--     à la position (n - 1) x 0,25 (Q1) et (n - 1) x 0,75 (Q3).
--     Les seuils vont dans une table temporaire (MySQL interdit de lire
--     fait_prix dans une sous-requête d'un UPDATE de fait_prix).
--     Attendu : 138 prix aberrants
DROP TEMPORARY TABLE IF EXISTS tmp_seuils;
CREATE TEMPORARY TABLE tmp_seuils AS
SELECT carburant_key, type_route,
       q1 - 3 * (q3 - q1) AS borne_basse,
       q3 + 3 * (q3 - q1) AS borne_haute
FROM (
    SELECT carburant_key, type_route,
           MAX(CASE WHEN rn = FLOOR(pos1) THEN prix_litre END)
             + ( MAX(CASE WHEN rn = CEIL(pos1)  THEN prix_litre END)
               - MAX(CASE WHEN rn = FLOOR(pos1) THEN prix_litre END) ) * (MAX(pos1) - FLOOR(MAX(pos1))) AS q1,
           MAX(CASE WHEN rn = FLOOR(pos3) THEN prix_litre END)
             + ( MAX(CASE WHEN rn = CEIL(pos3)  THEN prix_litre END)
               - MAX(CASE WHEN rn = FLOOR(pos3) THEN prix_litre END) ) * (MAX(pos3) - FLOOR(MAX(pos3))) AS q3
    FROM (
        SELECT f.carburant_key, ds.type_route, f.prix_litre,
               ROW_NUMBER() OVER (PARTITION BY f.carburant_key, ds.type_route ORDER BY f.prix_litre) - 1 AS rn,
               (COUNT(*) OVER (PARTITION BY f.carburant_key, ds.type_route) - 1) * 0.25 AS pos1,
               (COUNT(*) OVER (PARTITION BY f.carburant_key, ds.type_route) - 1) * 0.75 AS pos3
        FROM fait_prix f
        JOIN dim_station ds ON ds.station_key = f.station_key
    ) classes
    GROUP BY carburant_key, type_route
) quartiles;

UPDATE fait_prix f
JOIN dim_station ds ON ds.station_key = f.station_key
JOIN tmp_seuils  t  ON t.carburant_key = f.carburant_key AND t.type_route = ds.type_route
SET f.est_aberrant = (f.prix_litre < t.borne_basse OR f.prix_litre > t.borne_haute);

DROP TEMPORARY TABLE tmp_seuils;

-- =====================================================================
-- 2. fait_rupture : lecture du JSON "rupture" avec JSON_TABLE
--    - le champ vaut un objet {...} ou une liste [{...}, {...}] :
--      on le ramène toujours à une liste
--    - date antérieure à 2000 (ex. "0216-03-02") -> inconnue (date_key 0)
--    - type vide -> 'non_renseigne'
--    - 290 doublons station x carburant : on garde la rupture la plus récente
--    Attendu : 24 818 lignes, dont 11 à date inconnue
--
--    2a. Liste JSON stockée d'abord dans une table temporaire avec une
--        vraie colonne JSON (JSON_TABLE refuse une expression calculée :
--        erreur 1210 "Incorrect arguments to JSON_TABLE")
-- =====================================================================
DROP TEMPORARY TABLE IF EXISTS tmp_ruptures_json;
CREATE TEMPORARY TABLE tmp_ruptures_json (
    id_station INT UNSIGNED NOT NULL,
    liste      JSON         NOT NULL
);

INSERT INTO tmp_ruptures_json (id_station, liste)
SELECT CAST(TRIM(`id`) AS UNSIGNED),
       CASE WHEN JSON_TYPE(`rupture`) = 'OBJECT'
            THEN JSON_ARRAY(CAST(`rupture` AS JSON))
            ELSE CAST(`rupture` AS JSON)
       END
FROM stg_carburant
WHERE NULLIF(TRIM(`rupture`), '') IS NOT NULL;

-- 2b. Une ligne par rupture, dédoublonnée, rattachée aux dimensions
INSERT INTO fait_rupture (station_key, carburant_key, date_debut_key, type_rupture,
                          date_heure_debut, duree_jours)
SELECT
    ds.station_key,
    r.carburant_key,
    COALESCE(CAST(DATE_FORMAT(r.debut, '%Y%m%d') AS UNSIGNED), 0),
    r.type_rupture,
    r.debut,
    CASE WHEN r.debut IS NOT NULL
         THEN GREATEST(TIMESTAMPDIFF(DAY, r.debut, @date_releve), 0) END
FROM (
    SELECT x.*,
           ROW_NUMBER() OVER (PARTITION BY x.id_station, x.carburant_key
                              ORDER BY x.debut DESC) AS rang     -- les NULL passent en dernier
    FROM (
        SELECT b.id_station,
               CAST(jt.id_carb AS UNSIGNED)                     AS carburant_key,
               COALESCE(NULLIF(jt.type_r, ''), 'non_renseigne') AS type_rupture,
               CASE WHEN jt.debut >= '2000-01-01'
                    THEN STR_TO_DATE(jt.debut, '%Y-%m-%d %H:%i:%s') END AS debut
        FROM tmp_ruptures_json b,
        JSON_TABLE(b.liste, '$[*]' COLUMNS (
            id_carb VARCHAR(5)  PATH '$."@id"',
            type_r  VARCHAR(20) PATH '$."@type"',
            debut   VARCHAR(25) PATH '$."@debut"'
        )) jt
    ) x
) r
JOIN dim_station ds ON ds.id_station = r.id_station
WHERE r.rang = 1;

DROP TEMPORARY TABLE tmp_ruptures_json;

-- =====================================================================
-- Bilan
-- =====================================================================
SELECT 'fait_prix' AS table_cible, COUNT(*) AS lignes, 30999 AS attendu FROM fait_prix
UNION ALL SELECT 'prix périmés',    SUM(est_perime),   1872  FROM fait_prix
UNION ALL SELECT 'prix aberrants',  SUM(est_aberrant), 138   FROM fait_prix
UNION ALL SELECT 'fait_rupture',    COUNT(*),          24818 FROM fait_rupture
UNION ALL SELECT 'ruptures date inconnue', SUM(date_debut_key = 0), 11 FROM fait_rupture;
