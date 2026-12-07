-- =====================================================================================
-- Contrôles et démonstration, à lancer dans Navicat après le chargement
-- Exécuter une requête à la fois : sélectionner les lignes, puis « Exécuter la sélection ».
-- =====================================================================================

USE carburants_dw;

-- ------------------------------------------------------------------ 1. Volumes et dernier chargement

SELECT 'fait_prix_departement_jour' AS table_faits, COUNT(*) AS lignes, MIN(date_id) AS premier, MAX(date_id) AS dernier FROM fait_prix_departement_jour
UNION ALL SELECT 'fait_prix_national_jour', COUNT(*), MIN(date_id), MAX(date_id) FROM fait_prix_national_jour
UNION ALL SELECT 'fait_prix_route_jour', COUNT(*), MIN(date_id), MAX(date_id) FROM fait_prix_route_jour
UNION ALL SELECT 'fait_prix_pays_semaine', COUNT(*), MIN(date_id), MAX(date_id) FROM fait_prix_pays_semaine
UNION ALL SELECT 'fait_marche_jour', COUNT(*), MIN(date_id), MAX(date_id) FROM fait_marche_jour
UNION ALL SELECT 'fait_consommation_pays_annee', COUNT(*), MIN(annee), MAX(annee) FROM fait_consommation_pays_annee;

SELECT * FROM journal_chargement ORDER BY id DESC LIMIT 12;

-- ------------------------------------------------------------------ 2. Qualité

-- Aucune ligne de faits sans sa dimension (les clés étrangères le garantissent : 0 attendu partout)
SELECT COUNT(*) AS faits_sans_departement
FROM fait_prix_departement_jour f LEFT JOIN dim_departement d ON d.code_departement = f.code_departement
WHERE d.code_departement IS NULL;

-- Départements ajoutés sans nom par le chargement (codes absents du référentiel MongoDB)
SELECT code_departement, departement FROM dim_departement WHERE departement = code_departement;

-- Quartiles cohérents : q1 <= médiane <= q3 (0 attendu)
SELECT COUNT(*) AS quartiles_incoherents FROM fait_prix_departement_jour WHERE NOT (q1 <= prix_median AND prix_median <= q3);

-- Décomposition cohérente : (HT + accises) x (1 + TVA) = TTC, à 1 millième près (0 attendu)
SELECT COUNT(*) AS decompositions_incoherentes
FROM fait_prix_pays_semaine
WHERE ABS((prix_ht + accises_et_autres) * (1 + taux_tva / 100) - prix_ttc) > 0.001;

-- ------------------------------------------------------------------ 3. Démonstration des procédures

CALL ps_comparer_france(NULL, 'gazole');            -- la France et ses voisins, dernière semaine
CALL ps_comparer_france('2026-04-15', 'gazole');    -- en pleine crise, n'importe quel jour de la semaine
CALL ps_plein_transporteur(NULL, 500);               -- le classement change pour un professionnel
CALL ps_departements_extremes(NULL, 'gazole', 5);    -- les 5 départements les moins et les plus chers
CALL ps_evolution('ES', 'gazole', '2026-02-01', '2026-08-31');   -- la baisse de TVA espagnole
CALL ps_controle_bulletin_vs_collecte('gazole');     -- deux sources indépendantes face à face

SELECT fn_remboursement_pro('IT', 0.6729) AS remboursement_italie,
       fn_remboursement_pro('FR', 0.6075) AS remboursement_france;

-- ------------------------------------------------------------------ 4. Requêtes d'analyse (SQL avancé)

-- Écart moyen avec la France par voisin et par année, Gazole (fenêtre + agrégat)
SELECT d.annee, p.nom AS pays,
       ROUND(100 * AVG(f.prix_ttc - fr.prix_ttc), 1) AS ecart_ttc_ct,
       ROUND(100 * AVG(f.prix_ht - fr.prix_ht), 1)   AS ecart_ht_ct
FROM fait_prix_pays_semaine f
JOIN fait_prix_pays_semaine fr ON fr.date_id = f.date_id AND fr.carburant_id = f.carburant_id AND fr.code_pays = 'FR'
JOIN dim_pays p ON p.code_pays = f.code_pays
JOIN dim_date d ON d.date_id = f.date_id
WHERE f.carburant_id = 1 AND p.voisin_france AND d.annee >= 2019
GROUP BY d.annee, p.nom
ORDER BY d.annee, ecart_ttc_ct;

-- Les régions françaises les plus chères le dernier jour, Gazole (médiane des départements)
SELECT dep.region, COUNT(*) AS departements, ROUND(AVG(f.prix_median), 3) AS prix_moyen_des_medianes,
       RANK() OVER (ORDER BY AVG(f.prix_median) DESC) AS rang
FROM fait_prix_departement_jour f
JOIN dim_departement dep ON dep.code_departement = f.code_departement
WHERE f.carburant_id = 1 AND f.date_id = (SELECT MAX(date_id) FROM fait_prix_departement_jour)
GROUP BY dep.region;

-- Surcoût de l'autoroute par mois (médiane autoroute − médiane route), en centimes
SELECT d.annee, d.mois, c.code AS carburant,
       ROUND(100 * AVG(a.prix_median - r.prix_median), 1) AS surcout_autoroute_ct
FROM fait_prix_route_jour a
JOIN fait_prix_route_jour r ON r.date_id = a.date_id AND r.carburant_id = a.carburant_id AND r.type_route = 'R'
JOIN dim_date d ON d.date_id = a.date_id
JOIN dim_carburant c ON c.carburant_id = a.carburant_id
WHERE a.type_route = 'A' AND c.code IN ('gazole', 'e10')
GROUP BY d.annee, d.mois, c.code
ORDER BY d.annee, d.mois, c.code;
