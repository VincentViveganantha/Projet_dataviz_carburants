-- =====================================================================
--  Étape 2 - Import / ETL : transformation EN SQL (approche ELT)
--
--  Prérequis : la table stg_carburants_brut contient les 9 820 lignes du
--  CSV brut (import Navicat, voir docs/guide_import_navicat.md).
--  À exécuter dans Navicat : clic droit sur la base carburants >
--  Execute SQL File...
--
--  ELT = Extract, Load, Transform : on CHARGE d'abord la donnée brute dans
--  MySQL, puis on la TRANSFORME avec SQL. Chaque règle de nettoyage est
--  écrite ici, commentée et rejouable.
--
--  Ordre imposé par les clés étrangères : géographie -> station ->
--  carburant -> prix -> ruptures -> services -> traçabilité.
-- =====================================================================
USE carburants;
SET SQL_SAFE_UPDATES = 0;     -- autorise les UPDATE sans clé dans le WHERE

-- Rejouabilité : on vide le modèle (enfants d'abord) avant de le recharger
DELETE FROM anomalie;
DELETE FROM station_service;
DELETE FROM service;
DELETE FROM rupture;
DELETE FROM prix;
DELETE FROM seuil_aberrant;
DELETE FROM carburant;
DELETE FROM station;
DELETE FROM departement;
DELETE FROM region;
DELETE FROM releve;

-- =====================================================================
-- 1. GÉOGRAPHIE : une ligne par région et par département
--    (la source répète ces libellés sur chaque station : on les isole -> 3NF)
-- =====================================================================
INSERT INTO region (code_region, nom_region)
SELECT TRIM(code_region), MIN(TRIM(`Région`))
FROM stg_carburants_brut
WHERE NULLIF(TRIM(code_region), '') IS NOT NULL
GROUP BY TRIM(code_region);

INSERT INTO departement (code_departement, nom_departement, code_region)
SELECT TRIM(code_departement), MIN(TRIM(`Département`)), MIN(TRIM(code_region))
FROM stg_carburants_brut
WHERE NULLIF(TRIM(code_departement), '') IS NOT NULL
GROUP BY TRIM(code_departement);

-- =====================================================================
-- 2. STATIONS
--    - latitude / longitude : la source les multiplie par 100 000
--    - 4 stations sans département : déduit des 2 premiers chiffres du code postal
--    - type_route : R (route) ou A (autoroute), colonne "pop" de la source
-- =====================================================================
INSERT INTO station (id_station, adresse, code_postal, ville, code_departement,
                     type_route, latitude, longitude, automate_24_24)
SELECT
    CAST(TRIM(`id`) AS UNSIGNED),
    TRIM(`Adresse`),
    TRIM(`Code postal`),
    NULLIF(TRIM(`Ville`), ''),
    COALESCE(NULLIF(TRIM(code_departement), ''), LEFT(TRIM(`Code postal`), 2)),
    TRIM(`pop`),
    ROUND(CAST(`latitude`  AS DECIMAL(15,6)) / 100000, 6),
    ROUND(CAST(`longitude` AS DECIMAL(15,6)) / 100000, 6),
    CASE WHEN TRIM(`Automate 24-24 (oui/non)`) = 'Oui' THEN 1 ELSE 0 END
FROM stg_carburants_brut;

-- =====================================================================
-- 3. CARBURANTS : référentiel (identifiants repris de la source)
-- =====================================================================
INSERT INTO carburant (id_carburant, code_carburant, libelle_carburant, famille) VALUES
    (1, 'Gazole', 'Gazole (B7)',        'Diesel'),
    (2, 'SP95',   'Sans-plomb 95 (E5)', 'Essence'),
    (3, 'E85',    'Superéthanol E85',   'Superéthanol'),
    (4, 'GPLc',   'GPL carburant',      'GPL'),
    (5, 'E10',    'Sans-plomb 95-E10',  'Essence'),
    (6, 'SP98',   'Sans-plomb 98',      'Essence');

-- =====================================================================
-- 4. PRIX : DÉPIVOTAGE des 6 colonnes "Prix X" en lignes (UNION ALL)
--    1 ligne source avec 4 prix  ->  4 lignes station x carburant
--    Typage : texte -> DECIMAL(5,3) ; "2026-10-30T17:00:13+00:00" -> DATETIME
-- =====================================================================
INSERT INTO prix (id_station, id_carburant, prix_litre, date_maj,
                  anciennete_jours, est_perime, est_aberrant)
SELECT
    u.id_station,
    u.id_carburant,
    CAST(u.prix_txt AS DECIMAL(5,3)),
    STR_TO_DATE(LEFT(u.maj_txt, 19), '%Y-%m-%dT%H:%i:%s'),
    0, 0, 0                               -- calculés juste après (étape 5)
FROM (
              SELECT CAST(TRIM(`id`) AS UNSIGNED) AS id_station, 1 AS id_carburant,
                     NULLIF(TRIM(`Prix Gazole`), '') AS prix_txt, `Prix Gazole mis à jour le` AS maj_txt
              FROM stg_carburants_brut
    UNION ALL SELECT CAST(TRIM(`id`) AS UNSIGNED), 2, NULLIF(TRIM(`Prix SP95`), ''), `Prix SP95 mis à jour le` FROM stg_carburants_brut
    UNION ALL SELECT CAST(TRIM(`id`) AS UNSIGNED), 3, NULLIF(TRIM(`Prix E85`),  ''), `Prix E85 mis à jour le`  FROM stg_carburants_brut
    UNION ALL SELECT CAST(TRIM(`id`) AS UNSIGNED), 4, NULLIF(TRIM(`Prix GPLc`), ''), `Prix GPLc mis à jour le` FROM stg_carburants_brut
    UNION ALL SELECT CAST(TRIM(`id`) AS UNSIGNED), 5, NULLIF(TRIM(`Prix E10`),  ''), `Prix E10 mis à jour le`  FROM stg_carburants_brut
    UNION ALL SELECT CAST(TRIM(`id`) AS UNSIGNED), 6, NULLIF(TRIM(`Prix SP98`), ''), `Prix SP98 mis à jour le` FROM stg_carburants_brut
) u
WHERE u.prix_txt IS NOT NULL;            -- pas de prix = carburant non vendu : pas de ligne

-- =====================================================================
-- 5. RÈGLES QUALITÉ SUR LES PRIX (définies lors de l'audit)
-- =====================================================================
-- 5a. Date du relevé = mise à jour la plus récente du fichier
SET @date_releve = (SELECT MAX(date_maj) FROM prix);

-- 5b. Ancienneté et prix périmés (> 30 jours sans mise à jour)
UPDATE prix
SET anciennete_jours = TIMESTAMPDIFF(DAY, date_maj, @date_releve),
    est_perime       = (TIMESTAMPDIFF(DAY, date_maj, @date_releve) > 30);

-- 5c. Prix aberrants : hors [Q1 - 3 x IQR ; Q3 + 3 x IQR], seuils calculés
--     PAR CARBURANT ET PAR SEGMENT (route / autoroute), car les prix
--     autoroute sont structurellement plus chers.
--     MySQL n'a pas de fonction PERCENTILE : les quartiles sont calculés
--     avec ROW_NUMBER() et COUNT() OVER (interpolation linéaire entre les
--     deux valeurs qui encadrent la position (n - 1) x 0,25).
INSERT INTO seuil_aberrant (id_carburant, type_route, nb_prix, q1, q3, borne_basse, borne_haute)
SELECT id_carburant, type_route, n, q1, q3,
       q1 - 3 * (q3 - q1),
       q3 + 3 * (q3 - q1)
FROM (
    SELECT id_carburant, type_route, MAX(n) AS n,
           MAX(CASE WHEN rn = FLOOR(pos1) THEN prix_litre END)
             + ( MAX(CASE WHEN rn = CEIL(pos1)  THEN prix_litre END)
               - MAX(CASE WHEN rn = FLOOR(pos1) THEN prix_litre END) ) * (MAX(pos1) - FLOOR(MAX(pos1))) AS q1,
           MAX(CASE WHEN rn = FLOOR(pos3) THEN prix_litre END)
             + ( MAX(CASE WHEN rn = CEIL(pos3)  THEN prix_litre END)
               - MAX(CASE WHEN rn = FLOOR(pos3) THEN prix_litre END) ) * (MAX(pos3) - FLOOR(MAX(pos3))) AS q3
    FROM (
        SELECT p.id_carburant, s.type_route, p.prix_litre,
               ROW_NUMBER() OVER w - 1                    AS rn,     -- rang à partir de 0
               COUNT(*)     OVER (PARTITION BY p.id_carburant, s.type_route)            AS n,
               (COUNT(*)    OVER (PARTITION BY p.id_carburant, s.type_route) - 1) * 0.25 AS pos1,
               (COUNT(*)    OVER (PARTITION BY p.id_carburant, s.type_route) - 1) * 0.75 AS pos3
        FROM prix p
        JOIN station s ON s.id_station = p.id_station
        WINDOW w AS (PARTITION BY p.id_carburant, s.type_route ORDER BY p.prix_litre)
    ) classes
    GROUP BY id_carburant, type_route
) quartiles;

UPDATE prix p
JOIN station s        ON s.id_station = p.id_station
JOIN seuil_aberrant b ON b.id_carburant = p.id_carburant AND b.type_route = s.type_route
SET p.est_aberrant = (p.prix_litre < b.borne_basse OR p.prix_litre > b.borne_haute);

-- =====================================================================
-- 6. RUPTURES : lecture du champ JSON "rupture" avec JSON_TABLE
--    - le champ vaut tantôt un objet {...}, tantôt une liste [{...},{...}] :
--      on le ramène toujours à une liste avant de le parcourir
--    - type vide -> 'non_renseigne' ; date antérieure à 2000 (ex. 0216) -> NULL
--    - doublons station x carburant : on garde la rupture la plus récente
-- =====================================================================
-- Liste JSON stockée d'abord dans une vraie colonne JSON : JSON_TABLE refuse
-- une expression calculée (erreur 1210 "Incorrect arguments to JSON_TABLE")
DROP TEMPORARY TABLE IF EXISTS tmp_ruptures_json;
CREATE TEMPORARY TABLE tmp_ruptures_json (id_station INT UNSIGNED NOT NULL, j JSON NOT NULL);
INSERT INTO tmp_ruptures_json (id_station, j)
SELECT CAST(TRIM(`id`) AS UNSIGNED),
       CASE WHEN JSON_TYPE(`rupture`) = 'OBJECT'
            THEN JSON_ARRAY(CAST(`rupture` AS JSON))
            ELSE CAST(`rupture` AS JSON) END
FROM stg_carburants_brut
WHERE NULLIF(TRIM(`rupture`), '') IS NOT NULL;

INSERT INTO rupture (id_station, id_carburant, type_rupture, date_debut, duree_jours)
SELECT id_station, id_carburant, type_rupture, date_debut,
       CASE WHEN date_debut IS NOT NULL
            THEN GREATEST(TIMESTAMPDIFF(DAY, date_debut, @date_releve), 0) END
FROM (
    SELECT r.*,
           ROW_NUMBER() OVER (PARTITION BY r.id_station, r.id_carburant
                              ORDER BY r.date_debut DESC) AS rang
    FROM (
        SELECT b.id_station                                     AS id_station,
               CAST(jt.id_carb AS UNSIGNED)                     AS id_carburant,
               COALESCE(NULLIF(jt.type_r, ''), 'non_renseigne') AS type_rupture,
               CASE WHEN jt.debut >= '2000-01-01'
                    THEN STR_TO_DATE(jt.debut, '%Y-%m-%d %H:%i:%s') END AS date_debut
        FROM tmp_ruptures_json b,
        JSON_TABLE(b.j, '$[*]' COLUMNS (
            id_carb VARCHAR(5)  PATH '$."@id"',
            type_r  VARCHAR(20) PATH '$."@type"',
            debut   VARCHAR(25) PATH '$."@debut"'
        )) jt
    ) r
) x
WHERE rang = 1;

-- =====================================================================
-- 7. SERVICES : relation plusieurs-à-plusieurs
--    Lecture du JSON "services" plutôt que de la colonne texte : la colonne
--    texte sépare par des virgules alors que "Vente de gaz domestique
--    (Butane, Propane)" en contient une.
--    Table temporaire : la liste station -> service sert deux fois.
-- =====================================================================
DROP TEMPORARY TABLE IF EXISTS tmp_services_json;
CREATE TEMPORARY TABLE tmp_services_json (id_station INT UNSIGNED NOT NULL, j JSON NOT NULL);
INSERT INTO tmp_services_json (id_station, j)
SELECT CAST(TRIM(`id`) AS UNSIGNED),
       CASE WHEN JSON_TYPE(JSON_EXTRACT(`services`, '$.service')) = 'ARRAY'
            THEN JSON_EXTRACT(`services`, '$.service')
            ELSE JSON_ARRAY(JSON_EXTRACT(`services`, '$.service')) END
FROM stg_carburants_brut
WHERE NULLIF(TRIM(`services`), '') IS NOT NULL;

DROP TEMPORARY TABLE IF EXISTS tmp_service_lien;
CREATE TEMPORARY TABLE tmp_service_lien AS
SELECT DISTINCT b.id_station,
                -- collation forcée : identique à celle de la table service (jointure plus bas)
                TRIM(jt.libelle) COLLATE utf8mb4_0900_ai_ci AS libelle
FROM tmp_services_json b,
JSON_TABLE(b.j, '$[*]' COLUMNS (libelle VARCHAR(80) PATH '$')) jt;

INSERT INTO service (id_service, libelle_service)
SELECT ROW_NUMBER() OVER (ORDER BY libelle), libelle
FROM (SELECT DISTINCT libelle FROM tmp_service_lien) d;

INSERT INTO station_service (id_station, id_service)
SELECT DISTINCT t.id_station, sv.id_service
FROM tmp_service_lien t
JOIN service sv ON sv.libelle_service = t.libelle;

DROP TEMPORARY TABLE tmp_service_lien;

-- =====================================================================
-- 8. TRAÇABILITÉ : métadonnées du relevé et journal des anomalies
-- =====================================================================
INSERT INTO releve (id_releve, fichier_source, date_releve, nb_stations, nb_prix, nb_ruptures)
SELECT 1, 'prix-carburants_20261030.csv', @date_releve,
       (SELECT COUNT(*) FROM station), (SELECT COUNT(*) FROM prix), (SELECT COUNT(*) FROM rupture);

INSERT INTO anomalie (id_station, id_carburant, type_anomalie, detail)
SELECT CAST(TRIM(`id`) AS UNSIGNED), NULL, 'GEO_DEDUITE',
       'Département déduit du code postal, ville inconnue'
FROM stg_carburants_brut
WHERE NULLIF(TRIM(code_departement), '') IS NULL;

INSERT INTO anomalie (id_station, id_carburant, type_anomalie, detail)
SELECT id_station, id_carburant, 'PRIX_ABERRANT', CONCAT(prix_litre, ' EUR/L')
FROM prix
WHERE est_aberrant = 1
ORDER BY id_carburant, id_station;

-- =====================================================================
-- Bilan du chargement
-- =====================================================================
SELECT 'station' AS table_cible, COUNT(*) AS nb_lignes FROM station
UNION ALL SELECT 'prix',            COUNT(*) FROM prix
UNION ALL SELECT 'rupture',         COUNT(*) FROM rupture
UNION ALL SELECT 'service',         COUNT(*) FROM service
UNION ALL SELECT 'station_service', COUNT(*) FROM station_service
UNION ALL SELECT 'anomalie',        COUNT(*) FROM anomalie;
