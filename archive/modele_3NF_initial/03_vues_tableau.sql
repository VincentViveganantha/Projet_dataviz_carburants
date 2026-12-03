-- =====================================================================
--  Étape 3 (suite) - Vues analytiques exposées à Tableau via ODBC
--
--  Pourquoi des vues ? Tableau lira des sources "à plat", déjà jointes et
--  libellées : le modèle normalisé reste propre côté base, et la logique
--  métier (libellés, indicateur "prix analysable", écarts) est écrite UNE
--  fois en SQL au lieu d'être recodée dans chaque classeur Tableau.
-- =====================================================================
USE carburants;

-- ---------------------------------------------------------------------
-- 1. Prix détaillés : 1 ligne par station x carburant (carte, KPI, classements)
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_prix_station AS
SELECT
    p.id_station,
    s.adresse,
    s.code_postal,
    s.ville,
    d.code_departement,
    d.nom_departement,
    r.code_region,
    r.nom_region,
    CASE s.type_route WHEN 'A' THEN 'Autoroute' ELSE 'Route' END          AS type_route,
    s.latitude,
    s.longitude,
    CASE s.automate_24_24 WHEN 1 THEN 'Oui' ELSE 'Non' END                AS automate_24_24,
    c.code_carburant,
    c.libelle_carburant,
    c.famille,
    p.prix_litre,
    p.date_maj,
    p.anciennete_jours,
    p.est_perime,
    p.est_aberrant,
    -- Règle métier définie au cadrage : seuls ces prix entrent dans les KPI
    CASE WHEN p.est_perime = 0 AND p.est_aberrant = 0 THEN 1 ELSE 0 END  AS prix_analysable,
    rl.date_releve
FROM prix p
JOIN station     s  ON s.id_station        = p.id_station
JOIN departement d  ON d.code_departement  = s.code_departement
JOIN region      r  ON r.code_region       = d.code_region
JOIN carburant   c  ON c.id_carburant      = p.id_carburant
CROSS JOIN releve rl;

-- ---------------------------------------------------------------------
-- 2. Ruptures détaillées (Q4 : où, quel carburant, depuis quand)
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_rupture_station AS
SELECT
    ru.id_station,
    s.ville,
    d.code_departement,
    d.nom_departement,
    r.nom_region,
    CASE s.type_route WHEN 'A' THEN 'Autoroute' ELSE 'Route' END AS type_route,
    s.latitude,
    s.longitude,
    c.code_carburant,
    ru.type_rupture,
    ru.date_debut,
    ru.duree_jours,
    CASE
        WHEN ru.duree_jours IS NULL THEN 'Date inconnue'
        WHEN ru.duree_jours <= 7    THEN '0-7 jours'
        WHEN ru.duree_jours <= 30   THEN '8-30 jours'
        WHEN ru.duree_jours <= 365  THEN '1-12 mois'
        ELSE 'Plus d''un an'
    END AS tranche_duree
FROM rupture ru
JOIN station     s ON s.id_station       = ru.id_station
JOIN departement d ON d.code_departement = s.code_departement
JOIN region      r ON r.code_region      = d.code_region
JOIN carburant   c ON c.id_carburant     = ru.id_carburant;

-- ---------------------------------------------------------------------
-- 3. Services par station (Q5 : à relier à v_prix_station sur id_station
--    dans Tableau, via une "relation" et non une jointure, pour ne pas
--    dupliquer les prix)
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_station_service AS
SELECT ss.id_station, sv.libelle_service
FROM station_service ss
JOIN service sv ON sv.id_service = ss.id_service;

-- ---------------------------------------------------------------------
-- 4. KPI par département et carburant (Q1 : prix le plus bas, écart national)
--    Fonctions de fenêtrage : AVG() OVER pour la moyenne nationale,
--    RANK() OVER pour classer les départements du moins cher au plus cher.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_kpi_departement AS
WITH base AS (
    SELECT s.code_departement, p.id_carburant, p.prix_litre
    FROM prix p
    JOIN station s ON s.id_station = p.id_station
    WHERE p.est_perime = 0 AND p.est_aberrant = 0
),
agg AS (
    SELECT code_departement, id_carburant,
           COUNT(*)        AS nb_stations,
           AVG(prix_litre) AS prix_moyen,
           MIN(prix_litre) AS prix_min,
           MAX(prix_litre) AS prix_max
    FROM base
    GROUP BY code_departement, id_carburant
),
nat AS (
    SELECT id_carburant, AVG(prix_litre) AS prix_moyen_national
    FROM base
    GROUP BY id_carburant
)
SELECT
    d.code_departement,
    d.nom_departement,
    r.nom_region,
    c.code_carburant,
    a.nb_stations,
    ROUND(a.prix_moyen, 3)                                        AS prix_moyen,
    a.prix_min,
    a.prix_max,
    a.prix_max - a.prix_min                                       AS ecart_max_min,
    ROUND(n.prix_moyen_national, 3)                               AS prix_moyen_national,
    ROUND((a.prix_moyen - n.prix_moyen_national) * 100, 1)        AS ecart_national_cts,
    RANK() OVER (PARTITION BY a.id_carburant ORDER BY a.prix_moyen) AS rang_moins_cher
FROM agg a
JOIN nat         n ON n.id_carburant     = a.id_carburant
JOIN departement d ON d.code_departement = a.code_departement
JOIN region      r ON r.code_region      = d.code_region
JOIN carburant   c ON c.id_carburant     = a.id_carburant;
