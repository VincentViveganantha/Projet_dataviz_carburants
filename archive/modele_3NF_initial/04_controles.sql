-- =====================================================================
--  Contrôles après chargement (recette)
--  Chaque requête renvoie : le contrôle, la valeur obtenue, la valeur
--  attendue et le statut. Toutes les lignes doivent être "OK".
--  Valeurs attendues = volumes établis lors de l'audit du relevé du
--  30/10/2026 (rapprochement source -> staging -> modèle).
-- =====================================================================
USE carburants;

-- 1. Volumétrie : rien n'a été perdu ni dupliqué entre le CSV et les tables
SELECT controle, obtenu, attendu, IF(obtenu = attendu, 'OK', 'KO') AS statut
FROM (
              SELECT 'Lignes staging (CSV brut)' AS controle, (SELECT COUNT(*) FROM stg_carburants_brut) AS obtenu, 9820 AS attendu
    UNION ALL SELECT 'Lignes region',                   (SELECT COUNT(*) FROM region),               13
    UNION ALL SELECT 'Lignes departement',              (SELECT COUNT(*) FROM departement),          96
    UNION ALL SELECT 'Lignes station',                  (SELECT COUNT(*) FROM station),              9820
    UNION ALL SELECT 'Lignes carburant',                (SELECT COUNT(*) FROM carburant),            6
    UNION ALL SELECT 'Lignes prix',                     (SELECT COUNT(*) FROM prix),                 30999
    UNION ALL SELECT 'Lignes rupture',                  (SELECT COUNT(*) FROM rupture),              24818
    UNION ALL SELECT 'Lignes service',                  (SELECT COUNT(*) FROM service),              27
    UNION ALL SELECT 'Lignes station_service',          (SELECT COUNT(*) FROM station_service),      63004
    UNION ALL SELECT 'Lignes anomalie',                 (SELECT COUNT(*) FROM anomalie),             142
    -- 2. Cohérence avec l'audit de la phase 1
    UNION ALL SELECT 'Prix périmés (> 30 j)',           (SELECT SUM(est_perime)   FROM prix),        1872
    UNION ALL SELECT 'Seuils aberrants (6 carb. x 2 segments)', (SELECT COUNT(*) FROM seuil_aberrant), 12
    UNION ALL SELECT 'Prix aberrants',                  (SELECT SUM(est_aberrant) FROM prix),        138
    UNION ALL SELECT 'Stations autoroute',              (SELECT COUNT(*) FROM station WHERE type_route = 'A'), 438
    UNION ALL SELECT 'Stations sans aucun prix',        (SELECT COUNT(*) FROM station s
                                                         WHERE NOT EXISTS (SELECT 1 FROM prix p WHERE p.id_station = s.id_station)), 565
    -- 3. Typage : contrôle de sommes (détecte une virgule décimale mal lue)
    UNION ALL SELECT 'Somme des prix Gazole (x1000)',   (SELECT ROUND(SUM(prix_litre) * 1000) FROM prix WHERE id_carburant = 1), 21421972
    -- 4. Intégrité : aucune station sans département rattaché à une région
    UNION ALL SELECT 'Stations sans région',            (SELECT COUNT(*) FROM station s
                                                         LEFT JOIN departement d ON d.code_departement = s.code_departement
                                                         WHERE d.code_region IS NULL), 0
    UNION ALL SELECT 'Lignes vue v_prix_station',       (SELECT COUNT(*) FROM v_prix_station),       30999
) t;

-- 5. Aperçu métier : prix médian national par carburant (référence pour Tableau)
--    MySQL n'a pas de fonction MEDIAN : on la calcule avec ROW_NUMBER() et COUNT() OVER.
WITH classes AS (
    SELECT c.code_carburant, p.prix_litre,
           ROW_NUMBER() OVER (PARTITION BY p.id_carburant ORDER BY p.prix_litre) AS rn,
           COUNT(*)     OVER (PARTITION BY p.id_carburant)                       AS n
    FROM prix p
    JOIN carburant c ON c.id_carburant = p.id_carburant
    WHERE p.est_perime = 0 AND p.est_aberrant = 0
)
SELECT code_carburant, MAX(n) AS nb_prix_analysables, ROUND(AVG(prix_litre), 3) AS prix_median
FROM classes
WHERE rn IN (FLOOR((n + 1) / 2), CEIL((n + 1) / 2))
GROUP BY code_carburant
ORDER BY prix_median DESC;
