-- =====================================================================
--  CONSTELLATION - Script 4/4 : recette
--  Toutes les lignes doivent afficher "OK".
--  Valeurs attendues établies lors de l'audit du relevé du 30/10/2026.
-- =====================================================================
USE carburants;

SELECT controle, obtenu, attendu, IF(obtenu = attendu, 'OK', 'KO') AS statut
FROM (
    -- 1. Volumétrie : rien de perdu ni de dupliqué entre le staging et le modèle
              SELECT 'Staging : lignes'                    AS controle, (SELECT COUNT(*) FROM stg_carburant) AS obtenu, 9820 AS attendu
    UNION ALL SELECT 'dim_date : lignes (dont inconnu)',   (SELECT COUNT(*) FROM dim_date),             8402
    UNION ALL SELECT 'dim_carburant : lignes',             (SELECT COUNT(*) FROM dim_carburant),        6
    UNION ALL SELECT 'dim_station : lignes',               (SELECT COUNT(*) FROM dim_station),          9820
    UNION ALL SELECT 'dim_service : lignes',               (SELECT COUNT(*) FROM dim_service),          27
    UNION ALL SELECT 'pont_station_service : lignes',      (SELECT COUNT(*) FROM pont_station_service), 63004
    UNION ALL SELECT 'fait_prix : lignes',                 (SELECT COUNT(*) FROM fait_prix),            30999
    UNION ALL SELECT 'fait_rupture : lignes',              (SELECT COUNT(*) FROM fait_rupture),         24818

    -- 2. Règles de gestion
    UNION ALL SELECT 'Stations autoroute',                 (SELECT COUNT(*) FROM dim_station WHERE type_route = 'A'), 438
    UNION ALL SELECT 'Stations sans région',               (SELECT COUNT(*) FROM dim_station WHERE nom_region = ''), 0
    UNION ALL SELECT 'Villes non renseignées',             (SELECT COUNT(*) FROM dim_station WHERE ville = 'Non renseignée'), 4
    UNION ALL SELECT 'Stations sans aucun prix',           (SELECT COUNT(*) FROM dim_station ds
                                                            WHERE NOT EXISTS (SELECT 1 FROM fait_prix f WHERE f.station_key = ds.station_key)), 565
    UNION ALL SELECT 'Stations dans le pont',              (SELECT COUNT(DISTINCT station_key) FROM pont_station_service), 9148
    UNION ALL SELECT 'Prix périmés (> 30 j)',              (SELECT SUM(est_perime)   FROM fait_prix),   1872
    UNION ALL SELECT 'Prix aberrants',                     (SELECT SUM(est_aberrant) FROM fait_prix),   138
    UNION ALL SELECT 'Ruptures temporaires',               (SELECT COUNT(*) FROM fait_rupture WHERE type_rupture = 'temporaire'), 4694
    UNION ALL SELECT 'Ruptures à date inconnue',           (SELECT COUNT(*) FROM fait_rupture WHERE date_debut_key = 0), 11

    -- 3. Typage : somme de contrôle (détecte une virgule décimale mal lue)
    UNION ALL SELECT 'Somme prix Gazole (x 1000)',         (SELECT ROUND(SUM(prix_litre) * 1000) FROM fait_prix WHERE carburant_key = 1), 21421972
) t;

-- 4. Premier résultat métier : prix médian par carburant et type de route
--    (prix analysables uniquement). Gazole attendu : Route 2,399 / Autoroute 2,478
WITH classes AS (
    SELECT c.code_carburant, ds.libelle_type_route, f.prix_litre,
           ROW_NUMBER() OVER w AS rn,
           COUNT(*)     OVER (PARTITION BY f.carburant_key, ds.type_route) AS n
    FROM fait_prix f
    JOIN dim_station   ds ON ds.station_key  = f.station_key
    JOIN dim_carburant c  ON c.carburant_key = f.carburant_key
    WHERE f.est_perime = 0 AND f.est_aberrant = 0
    WINDOW w AS (PARTITION BY f.carburant_key, ds.type_route ORDER BY f.prix_litre)
)
SELECT code_carburant, libelle_type_route, MAX(n) AS nb_prix, ROUND(AVG(prix_litre), 3) AS prix_median
FROM classes
WHERE rn IN (FLOOR((n + 1) / 2), CEIL((n + 1) / 2))
GROUP BY code_carburant, libelle_type_route
ORDER BY code_carburant, libelle_type_route;
