-- =====================================================================
--  CONSTELLATION - Script 5 : vues exposées à Tableau (via ODBC)
--  Prérequis : scripts 01 à 03 exécutés, 04 tout OK
--
--  Pourquoi des vues ?
--   - la logique métier (prix analysable, tranches de durée...) est écrite
--     UNE fois dans la base, et non recodée dans chaque classeur Tableau ;
--   - Tableau reçoit des données "à plat", libellées, sans clés techniques ;
--   - les vues ne stockent rien : elles relisent les tables à chaque
--     interrogation (toujours à jour, aucune duplication).
-- =====================================================================
USE carburants;

-- ---------------------------------------------------------------------
-- 1. v_prix : 1 ligne par station x carburant (carte, KPI, classements)
--    = fait_prix + ses 3 dimensions, aplaties
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_prix AS
SELECT
    ds.id_station,
    ds.adresse,
    ds.code_postal,
    ds.ville,
    ds.code_departement,
    ds.nom_departement,
    ds.code_region,
    ds.nom_region,
    ds.libelle_type_route                     AS type_route,
    ds.latitude,
    ds.longitude,
    ds.automate_24_24,
    dc.code_carburant                         AS carburant,
    dc.libelle_carburant,
    dc.famille                                AS famille_carburant,
    f.prix_litre,
    f.date_heure_maj,
    dd.date_complete                          AS date_maj,
    dd.libelle_jour                           AS jour_maj,
    f.anciennete_jours,
    f.est_perime,
    f.est_aberrant,
    -- Règle de gestion du cadrage : seuls ces prix entrent dans les KPI
    CASE WHEN f.est_perime = 0 AND f.est_aberrant = 0 THEN 1 ELSE 0 END AS prix_analysable
FROM fait_prix f
JOIN dim_station   ds ON ds.station_key   = f.station_key
JOIN dim_carburant dc ON dc.carburant_key = f.carburant_key
JOIN dim_date      dd ON dd.date_key      = f.date_maj_key;

-- ---------------------------------------------------------------------
-- 2. v_rupture : 1 ligne par rupture (où, quel carburant, depuis quand)
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_rupture AS
SELECT
    ds.id_station,
    ds.ville,
    ds.code_departement,
    ds.nom_departement,
    ds.nom_region,
    ds.libelle_type_route                     AS type_route,
    ds.latitude,
    ds.longitude,
    dc.code_carburant                         AS carburant,
    dc.famille                                AS famille_carburant,
    f.type_rupture,
    dd.date_complete                          AS date_debut,
    dd.annee                                  AS annee_debut,
    f.duree_jours,
    CASE
        WHEN f.duree_jours IS NULL THEN '5. Date inconnue'
        WHEN f.duree_jours <= 7    THEN '1. 0 à 7 jours'
        WHEN f.duree_jours <= 30   THEN '2. 8 à 30 jours'
        WHEN f.duree_jours <= 365  THEN '3. 1 à 12 mois'
        ELSE                            '4. Plus d''un an'
    END                                       AS tranche_duree   -- préfixe numérique = tri naturel dans Tableau
FROM fait_rupture f
JOIN dim_station   ds ON ds.station_key   = f.station_key
JOIN dim_carburant dc ON dc.carburant_key = f.carburant_key
JOIN dim_date      dd ON dd.date_key      = f.date_debut_key;

-- ---------------------------------------------------------------------
-- 3. v_station_service : 1 ligne par station x service
--    Dans Tableau, à relier à v_prix sur id_station par une RELATION
--    (et non une jointure) : sinon chaque prix serait compté autant de
--    fois que la station a de services.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_station_service AS
SELECT ds.id_station, sv.libelle_service
FROM pont_station_service p
JOIN dim_station ds ON ds.station_key = p.station_key
JOIN dim_service sv ON sv.service_key = p.service_key;

-- ---------------------------------------------------------------------
-- 4. v_kpi_departement : KPI de référence par département et carburant
--    Sert de RECETTE : les champs calculés Tableau doivent retrouver
--    ces valeurs. (À ne pas ré-agréger dans Tableau : une moyenne de
--    moyennes départementales serait fausse.)
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_kpi_departement AS
WITH base AS (
    SELECT ds.code_departement, ds.nom_departement, ds.nom_region,
           f.carburant_key, f.prix_litre
    FROM fait_prix f
    JOIN dim_station ds ON ds.station_key = f.station_key
    WHERE f.est_perime = 0 AND f.est_aberrant = 0
),
agg AS (
    SELECT code_departement, nom_departement, nom_region, carburant_key,
           COUNT(*)        AS nb_prix,
           AVG(prix_litre) AS prix_moyen,
           MIN(prix_litre) AS prix_min,
           MAX(prix_litre) AS prix_max
    FROM base
    GROUP BY code_departement, nom_departement, nom_region, carburant_key
),
nat AS (
    SELECT carburant_key, AVG(prix_litre) AS prix_moyen_national
    FROM base
    GROUP BY carburant_key
)
SELECT
    a.code_departement,
    a.nom_departement,
    a.nom_region,
    dc.code_carburant                                               AS carburant,
    a.nb_prix,
    ROUND(a.prix_moyen, 3)                                          AS prix_moyen,
    a.prix_min,
    a.prix_max,
    a.prix_max - a.prix_min                                         AS ecart_max_min,
    ROUND(n.prix_moyen_national, 3)                                 AS prix_moyen_national,
    ROUND((a.prix_moyen - n.prix_moyen_national) * 100, 1)          AS ecart_national_cts,
    RANK() OVER (PARTITION BY a.carburant_key ORDER BY a.prix_moyen) AS rang_moins_cher
FROM agg a
JOIN nat           n  ON n.carburant_key  = a.carburant_key
JOIN dim_carburant dc ON dc.carburant_key = a.carburant_key;

-- ---------------------------------------------------------------------
-- Contrôles rapides
-- ---------------------------------------------------------------------
SELECT 'v_prix' AS vue, COUNT(*) AS lignes, 30999 AS attendu FROM v_prix
UNION ALL SELECT 'v_prix (analysables)', SUM(prix_analysable), 29043 FROM v_prix
UNION ALL SELECT 'v_rupture',            COUNT(*), 24818 FROM v_rupture
UNION ALL SELECT 'v_station_service',    COUNT(*), 63004 FROM v_station_service;

-- Les 3 départements où le Gazole est le moins cher (attendu : Haute-Corse,
-- Corse-du-Sud, Yvelines)
SELECT nom_departement, prix_moyen, ecart_national_cts, rang_moins_cher
FROM v_kpi_departement
WHERE carburant = 'Gazole'
ORDER BY rang_moins_cher
LIMIT 3;
