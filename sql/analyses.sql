-- =====================================================================
--  analyses.sql : requêtes d'exploration et de vérification
--  Chaque chiffre des 5 tableaux de bord Tableau est retrouvé ici par une
--  requête SQL indépendante (valeurs attendues en commentaire).
--  Ce fichier remplace l'ancien 06_verification_tableau.sql.
-- =====================================================================
-- =====================================================================
--  VÉRIFICATION DES TABLEAUX DE BORD TABLEAU PAR REQUÊTES SQL
--  Base : carburants (modèle en constellation)
--
--  Principe : chaque chiffre affiché dans Tableau doit pouvoir être
--  retrouvé par une requête SQL indépendante. Les blocs ci-dessous sont
--  classés par tableau de bord, avec les valeurs attendues en commentaire.
--
--  Mode d'emploi dans Navicat : sélectionner UN bloc (de "WITH"/"SELECT"
--  jusqu'au ";"), puis Exécuter > "Exécuter la sélection".
--
--  Conventions
--   - prix analysable : est_perime = 0 AND est_aberrant = 0
--   - carburant_key   : 1 Gazole, 2 SP95, 3 E85, 4 GPLc, 5 E10, 6 SP98
--   - type_route      : 'R' = route, 'A' = autoroute
--   - médiane         : moyenne des deux valeurs centrales (n pair)
--   - quartiles       : interpolation linéaire à la position (n-1) x p,
--                       comme la fonction PERCENTILE de Tableau
-- =====================================================================
USE carburants;


-- =====================================================================
--  TABLEAU DE BORD 1 : VUE D'ENSEMBLE
-- =====================================================================

-- 1-a. Chiffres clés (tuiles)
--   attendu : stations 9820 | prix_publies 30999 | analysables 29043
--             non_analysables 1956 | perimes 1872 | aberrants 138
--             les_deux 54 | pct_analysables 93.69
SELECT (SELECT COUNT(*) FROM dim_station)                         AS stations,
       COUNT(*)                                                    AS prix_publies,
       SUM(est_perime = 0 AND est_aberrant = 0)                    AS analysables,
       SUM(NOT (est_perime = 0 AND est_aberrant = 0))              AS non_analysables,
       SUM(est_perime)                                             AS perimes,
       SUM(est_aberrant)                                           AS aberrants,
       SUM(est_perime = 1 AND est_aberrant = 1)                    AS les_deux,
       ROUND(100 * AVG(est_perime = 0 AND est_aberrant = 0), 2)    AS pct_analysables
FROM fait_prix;

-- 1-b. Couverture par carburant (nombre de prix publiés = stations qui le vendent)
--   attendu : Gazole 8964 | E10 7137 | SP98 6923 | E85 3762 | SP95 2708 | GPLc 1505
--   (la somme doit faire 30999)
SELECT dc.code_carburant, COUNT(*) AS nb_prix
FROM fait_prix f
JOIN dim_carburant dc ON dc.carburant_key = f.carburant_key
GROUP BY dc.code_carburant
ORDER BY nb_prix DESC;

-- 1-c. Prix médian par carburant (route + autoroute, prix analysables)
--   attendu (arrondi à 2 décimales, comme dans Tableau) :
--   Gazole 2,40 | SP98 2,23 | SP95 2,19 | E10 2,10 | GPLc 1,06 | E85 0,88
WITH r AS (
    SELECT f.carburant_key, f.prix_litre,
           ROW_NUMBER() OVER (PARTITION BY f.carburant_key ORDER BY f.prix_litre) AS rn,
           COUNT(*)     OVER (PARTITION BY f.carburant_key)                       AS n
    FROM fait_prix f
    WHERE f.est_perime = 0 AND f.est_aberrant = 0
)
SELECT dc.code_carburant,
       MAX(r.n)                  AS nb_prix_analysables,
       ROUND(AVG(r.prix_litre), 4) AS mediane
FROM r
JOIN dim_carburant dc ON dc.carburant_key = r.carburant_key
WHERE r.rn IN (FLOOR((r.n + 1) / 2), CEIL((r.n + 1) / 2))
GROUP BY dc.code_carburant
ORDER BY mediane DESC;

-- 1-d. Fraîcheur des prix, tous carburants
--   attendu : la tranche "3. Plus de 30 jours (périmé)" = 1872
SELECT CASE WHEN anciennete_jours <= 7  THEN '1. 0 à 7 jours'
            WHEN anciennete_jours <= 30 THEN '2. 8 à 30 jours'
            ELSE                             '3. Plus de 30 jours (périmé)' END AS tranche,
       COUNT(*) AS nb_prix
FROM fait_prix
GROUP BY tranche
ORDER BY tranche;

-- 1-e. Fraîcheur par carburant (part de chaque tranche, comme la barre à 100 %)
SELECT dc.code_carburant,
       CASE WHEN f.anciennete_jours <= 7  THEN '1. 0 à 7 jours'
            WHEN f.anciennete_jours <= 30 THEN '2. 8 à 30 jours'
            ELSE                               '3. Plus de 30 jours (périmé)' END AS tranche,
       COUNT(*) AS nb_prix,
       ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY dc.code_carburant), 1) AS pct
FROM fait_prix f
JOIN dim_carburant dc ON dc.carburant_key = f.carburant_key
GROUP BY dc.code_carburant, tranche
ORDER BY dc.code_carburant, tranche;

-- 1-f. Test du filtre "Région = Corse"
--   attendu : Gazole 126 | SP95 126 | GPLc 12 | SP98 1 (E10 et E85 absents)
SELECT dc.code_carburant,
       COUNT(*)                                       AS prix_publies,
       SUM(f.est_perime = 0 AND f.est_aberrant = 0)   AS analysables,
       SUM(f.est_perime)                              AS perimes
FROM fait_prix f
JOIN dim_station   ds ON ds.station_key   = f.station_key
JOIN dim_carburant dc ON dc.carburant_key = f.carburant_key
WHERE ds.nom_region = 'Corse'
GROUP BY dc.code_carburant;

--   attendu pour la Corse : 265 prix publiés, 143 analysables, 53.96 %
SELECT COUNT(*)                                                   AS prix_publies,
       SUM(f.est_perime = 0 AND f.est_aberrant = 0)                AS analysables,
       ROUND(100 * AVG(f.est_perime = 0 AND f.est_aberrant = 0), 2) AS pct_analysables
FROM fait_prix f
JOIN dim_station ds ON ds.station_key = f.station_key
WHERE ds.nom_region = 'Corse';


-- =====================================================================
--  TABLEAU DE BORD 2 : GÉOGRAPHIE DES PRIX (Gazole)
--  Cette requête sert aussi au tableau de bord 5 (clustering).
-- =====================================================================

-- 2-a. Indicateurs du Gazole par département
--   Colonnes : nb_prix (= "Nb stations dép."), médiane, IQR en c€,
--   écart sur un plein de 50 L, part de prix périmés.
--   attendu (IQR, nb_prix) : Paris 26.40 (30) | Hauts-de-Seine 22.65 (62)
--     | Seine-Saint-Denis 21.50 (78) | Alpes-Maritimes 20.50 (124)
--     | Val-d'Oise 19.90 (97)
--   attendu Paris : médiane 2.250, écart 50 L = 13.20 €, périmés (tous
--     carburants) = 12.3 %
--   attendu : 94 départements avec retenu = 'oui' (au moins 30 prix)
WITH g AS (
    SELECT ds.nom_departement AS dep,
           f.prix_litre,
           ROW_NUMBER() OVER (PARTITION BY ds.nom_departement ORDER BY f.prix_litre) - 1 AS rn,
           COUNT(*)     OVER (PARTITION BY ds.nom_departement) - 1                       AS nm1
    FROM fait_prix f
    JOIN dim_station ds ON ds.station_key = f.station_key
    WHERE f.carburant_key = 1 AND f.est_perime = 0 AND f.est_aberrant = 0
),
q AS (
    -- pour chaque quantile p : a = valeur sous la position, b = valeur au-dessus,
    -- f = partie décimale de la position (interpolation linéaire)
    SELECT dep,
           MAX(nm1) + 1 AS nb_prix,
           MAX(CASE WHEN rn = FLOOR(nm1 * 0.25) THEN prix_litre END) AS a25,
           MAX(CASE WHEN rn = CEIL (nm1 * 0.25) THEN prix_litre END) AS b25,
           MAX(nm1 * 0.25) - FLOOR(MAX(nm1 * 0.25))                  AS f25,
           MAX(CASE WHEN rn = FLOOR(nm1 * 0.50) THEN prix_litre END) AS a50,
           MAX(CASE WHEN rn = CEIL (nm1 * 0.50) THEN prix_litre END) AS b50,
           MAX(nm1 * 0.50) - FLOOR(MAX(nm1 * 0.50))                  AS f50,
           MAX(CASE WHEN rn = FLOOR(nm1 * 0.75) THEN prix_litre END) AS a75,
           MAX(CASE WHEN rn = CEIL (nm1 * 0.75) THEN prix_litre END) AS b75,
           MAX(nm1 * 0.75) - FLOOR(MAX(nm1 * 0.75))                  AS f75
    FROM g
    GROUP BY dep
),
res AS (
    SELECT dep, nb_prix,
           a50 + (b50 - a50) * f50 AS mediane,
           100 * ((a75 + (b75 - a75) * f75) - (a25 + (b25 - a25) * f25)) AS iqr_cts
    FROM q
),
p AS (
    SELECT ds.nom_departement AS dep,
           ROUND(100 * AVG(f.est_perime), 1)                                          AS pct_perimes_tous_carburants,
           ROUND(100 * AVG(CASE WHEN f.carburant_key = 1 THEN f.est_perime END), 1)   AS pct_perimes_gazole
    FROM fait_prix f
    JOIN dim_station ds ON ds.station_key = f.station_key
    GROUP BY ds.nom_departement
)
SELECT res.dep                          AS departement,
       res.nb_prix,
       IF(res.nb_prix >= 30, 'oui', 'non') AS retenu,
       ROUND(res.mediane, 3)            AS mediane_gazole,
       ROUND(res.iqr_cts, 2)            AS iqr_cts,
       ROUND(res.iqr_cts * 0.5, 2)      AS ecart_plein_50L_eur,
       p.pct_perimes_tous_carburants,
       p.pct_perimes_gazole
FROM res
JOIN p ON p.dep = res.dep
ORDER BY res.iqr_cts DESC;

-- 2-b. Nombre de départements retenus pour le clustering (Gazole)
--   attendu : 94
SELECT COUNT(*) AS departements_retenus FROM (
    SELECT ds.code_departement
    FROM fait_prix f
    JOIN dim_station ds ON ds.station_key = f.station_key
    WHERE f.carburant_key = 1 AND f.est_perime = 0 AND f.est_aberrant = 0
    GROUP BY ds.code_departement
    HAVING COUNT(*) >= 30
) t;
--   Pour E10 : remplacer carburant_key = 1 par 5 ; pour SP98 : par 6.

-- 2-c. Départements les moins chers en Gazole (moyenne, sans seuil de volume)
--   attendu (recette d'origine) : Haute-Corse, Corse-du-Sud, Yvelines
SELECT ds.nom_departement,
       COUNT(*)                     AS nb_prix,
       ROUND(AVG(f.prix_litre), 3)  AS prix_moyen
FROM fait_prix f
JOIN dim_station ds ON ds.station_key = f.station_key
WHERE f.carburant_key = 1 AND f.est_perime = 0 AND f.est_aberrant = 0
GROUP BY ds.nom_departement
ORDER BY prix_moyen
LIMIT 5;

-- 2-d. Le palier à 2,250 € : combien de prix, dans combien de départements ?
--   L'audit d'origine mentionnait 1 362 stations dans 93 départements.
--   Cette requête précise de quel carburant il s'agit.
SELECT dc.code_carburant,
       COUNT(*)                          AS nb_prix,
       COUNT(DISTINCT ds.code_departement) AS nb_departements
FROM fait_prix f
JOIN dim_station   ds ON ds.station_key   = f.station_key
JOIN dim_carburant dc ON dc.carburant_key = f.carburant_key
WHERE f.prix_litre = 2.250
GROUP BY dc.code_carburant;


-- =====================================================================
--  TABLEAU DE BORD 3 : AUTOROUTE ET LEVIERS D'ÉCONOMIE
-- =====================================================================

-- 3-a. Surcoût autoroute par carburant (feuille "surcoût autoroute")
--   attendu (médiane route / autoroute -> surcoût c€ et %) :
--     Gazole 2.399 / 2.478 -> +7.9 c€ (+3.3 %)
--     SP98   2.229 / 2.329 -> +10.0 c€ (+4.5 %)
--     E10    2.099 / 2.234 -> +13.5 c€ (+6.4 %)
--     GPLc   1.039 / 1.150 -> +11.1 c€ (+10.7 %)
--     E85    0.879 / 1.039 -> +16.0 c€ (+18.2 %)
--     SP95   2.189 / 2.198 -> +0.9 c€ (seulement 7 prix sur autoroute : non significatif)
WITH r AS (
    SELECT f.carburant_key, ds.type_route, f.prix_litre,
           ROW_NUMBER() OVER (PARTITION BY f.carburant_key, ds.type_route ORDER BY f.prix_litre) AS rn,
           COUNT(*)     OVER (PARTITION BY f.carburant_key, ds.type_route)                       AS n
    FROM fait_prix f
    JOIN dim_station ds ON ds.station_key = f.station_key
    WHERE f.est_perime = 0 AND f.est_aberrant = 0
),
med AS (
    SELECT carburant_key, type_route, MAX(n) AS nb_prix, AVG(prix_litre) AS mediane
    FROM r
    WHERE rn IN (FLOOR((n + 1) / 2), CEIL((n + 1) / 2))
    GROUP BY carburant_key, type_route
),
piv AS (
    SELECT carburant_key,
           MAX(CASE WHEN type_route = 'R' THEN mediane  END) AS med_route,
           MAX(CASE WHEN type_route = 'A' THEN mediane  END) AS med_autoroute,
           MAX(CASE WHEN type_route = 'R' THEN nb_prix  END) AS nb_route,
           MAX(CASE WHEN type_route = 'A' THEN nb_prix  END) AS nb_autoroute
    FROM med
    GROUP BY carburant_key
)
SELECT dc.code_carburant,
       ROUND(p.med_route, 3)                                          AS mediane_route,
       ROUND(p.med_autoroute, 3)                                      AS mediane_autoroute,
       p.nb_route, p.nb_autoroute,
       ROUND(100 * (p.med_autoroute - p.med_route), 1)                AS surcout_cts,
       ROUND(100 * (p.med_autoroute - p.med_route) / p.med_route, 1)  AS surcout_pct,
       ROUND(50 * (p.med_autoroute - p.med_route), 2)                 AS surcout_plein_50L_eur
FROM piv p
JOIN dim_carburant dc ON dc.carburant_key = p.carburant_key
ORDER BY dc.carburant_key;

-- 3-b. Leviers d'économie sur un plein de 50 L (feuille "Leviers d'économie")
--   attendu : Autoroute Gazole 3.95 | Autoroute E10 6.75 | SP98 au lieu d'E10 6.50
--   (le levier "Paris" = colonne ecart_plein_50L_eur de la requête 2-a : 13.20)
--   (le levier "automate" = requête 3-c : environ 0.20)
WITH r AS (
    SELECT f.carburant_key, ds.type_route, f.prix_litre,
           ROW_NUMBER() OVER (PARTITION BY f.carburant_key, ds.type_route ORDER BY f.prix_litre) AS rn,
           COUNT(*)     OVER (PARTITION BY f.carburant_key, ds.type_route)                       AS n
    FROM fait_prix f
    JOIN dim_station ds ON ds.station_key = f.station_key
    WHERE f.est_perime = 0 AND f.est_aberrant = 0
),
med AS (
    SELECT carburant_key, type_route, AVG(prix_litre) AS mediane
    FROM r
    WHERE rn IN (FLOOR((n + 1) / 2), CEIL((n + 1) / 2))
    GROUP BY carburant_key, type_route
),
piv AS (
    SELECT carburant_key,
           MAX(CASE WHEN type_route = 'R' THEN mediane END) AS med_route,
           MAX(CASE WHEN type_route = 'A' THEN mediane END) AS med_autoroute
    FROM med
    GROUP BY carburant_key
)
SELECT 'Autoroute - Gazole' AS levier,
       ROUND(50 * (med_autoroute - med_route), 2) AS euros_plein_50L
FROM piv WHERE carburant_key = 1
UNION ALL
SELECT 'Autoroute - E10',
       ROUND(50 * (med_autoroute - med_route), 2)
FROM piv WHERE carburant_key = 5
UNION ALL
SELECT 'SP98 au lieu d''E10 (route)',
       ROUND(50 * ((SELECT med_route FROM piv WHERE carburant_key = 6)
                 - (SELECT med_route FROM piv WHERE carburant_key = 5)), 2);

-- 3-c. Automate 24/24 contre station avec personnel (Gazole, route)
--   attendu : Oui n=4741, moyenne 2.387, 11.2 % exactement à 2.399
--             Non n=3413, moyenne 2.383,  9.8 % exactement à 2.399
--   écart sur un plein de 50 L : environ 0.20 EUR (effet négligeable)
WITH a AS (
    SELECT ds.automate_24_24 AS type_station, f.prix_litre
    FROM fait_prix f
    JOIN dim_station ds ON ds.station_key = f.station_key
    WHERE f.carburant_key = 1 AND f.est_perime = 0 AND f.est_aberrant = 0
      AND ds.type_route = 'R'
)
SELECT type_station,
       COUNT(*)                          AS n,
       ROUND(AVG(prix_litre), 3)         AS moyenne,
       ROUND(AVG(prix_litre = 2.399) * 100, 1) AS pct_exactement_2_399
FROM a
GROUP BY type_station;

WITH a AS (
    SELECT ds.automate_24_24 AS type_station, f.prix_litre
    FROM fait_prix f
    JOIN dim_station ds ON ds.station_key = f.station_key
    WHERE f.carburant_key = 1 AND f.est_perime = 0 AND f.est_aberrant = 0
      AND ds.type_route = 'R'
)
SELECT ROUND(50 * (AVG(CASE WHEN type_station = 'Oui' THEN prix_litre END)
                 - AVG(CASE WHEN type_station = 'Non' THEN prix_litre END)), 2) AS ecart_plein_50L_eur
FROM a;


-- =====================================================================
--  TABLEAU DE BORD 4 : QUALITÉ DE SERVICE (RUPTURES)
-- =====================================================================

-- 4-a. Nombre total de ruptures temporaires
--   attendu : 4694
SELECT COUNT(*) AS ruptures_temporaires
FROM fait_rupture
WHERE type_rupture = 'temporaire';

-- 4-b. Taux de rupture par carburant
--   taux = ruptures temporaires / (ruptures temporaires + prix publiés)
--   attendu : Gazole 683 ruptures, 8964 prix -> 7.08 %
--   Les taux vont de 25.75 % (le plus touché) à 7.08 % (Gazole).
--   ATTENTION : une capture Tableau affichait 5.94 % pour le Gazole.
--   683 / (683 + 8964) = 7.08 % : si Tableau affiche toujours 5.94 %,
--   le champ "Nb prix (carburant)" ou "Taux de rupture" est faussé par
--   un filtre ou par le modèle de relations.
SELECT dc.code_carburant,
       r.nb_ruptures_temp,
       p.nb_prix,
       ROUND(100 * r.nb_ruptures_temp / (r.nb_ruptures_temp + p.nb_prix), 2) AS taux_rupture_pct
FROM (SELECT carburant_key, COUNT(*) AS nb_ruptures_temp
      FROM fait_rupture
      WHERE type_rupture = 'temporaire'
      GROUP BY carburant_key) r
JOIN (SELECT carburant_key, COUNT(*) AS nb_prix
      FROM fait_prix
      GROUP BY carburant_key) p ON p.carburant_key = r.carburant_key
JOIN dim_carburant dc ON dc.carburant_key = r.carburant_key
ORDER BY taux_rupture_pct DESC;

-- 4-c. Ruptures temporaires par carburant et tranche de durée
--   attendu pour le Gazole : total 683, réparti en 19 / 98 / 109 / 457
--   -> cette requête dit à quelle tranche correspond chaque nombre
--   (utile pour vérifier l'ordre et les couleurs de la barre empilée)
SELECT dc.code_carburant,
       CASE WHEN r.duree_jours IS NULL THEN '5. Date inconnue'
            WHEN r.duree_jours <= 7    THEN '1. 0 à 7 jours'
            WHEN r.duree_jours <= 30   THEN '2. 8 à 30 jours'
            WHEN r.duree_jours <= 365  THEN '3. 1 à 12 mois'
            ELSE                            '4. Plus d''un an' END AS tranche,
       COUNT(*) AS nb_ruptures
FROM fait_rupture r
JOIN dim_carburant dc ON dc.carburant_key = r.carburant_key
WHERE r.type_rupture = 'temporaire'
GROUP BY dc.code_carburant, tranche
ORDER BY dc.code_carburant, tranche;

-- 4-d. Répartition globale des ruptures temporaires par tranche
--   attendu : total 4694 ; "Plus d'un an" ≈ 22 % du total
SELECT CASE WHEN duree_jours IS NULL THEN '5. Date inconnue'
            WHEN duree_jours <= 7    THEN '1. 0 à 7 jours'
            WHEN duree_jours <= 30   THEN '2. 8 à 30 jours'
            WHEN duree_jours <= 365  THEN '3. 1 à 12 mois'
            ELSE                          '4. Plus d''un an' END AS tranche,
       COUNT(*) AS nb_ruptures,
       ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct
FROM fait_rupture
WHERE type_rupture = 'temporaire'
GROUP BY tranche
ORDER BY tranche;


-- =====================================================================
--  TABLEAU DE BORD 5 : TYPOLOGIE DES DÉPARTEMENTS (clustering)
--  Le k-means lui-même n'est pas reproductible en SQL. On vérifie ici
--  ses ENTRÉES : la requête 2-a donne, pour chaque département, la
--  médiane, l'IQR et la part de prix périmés utilisées par Tableau.
--  Contrôles utiles :
--   - 94 départements retenus (requête 2-b)
--   - Paris : médiane 2.250, IQR 26.40, périmés 12.3 % (tous carburants)
--   - les deux départements corses : environ 45 % de prix périmés
-- =====================================================================
