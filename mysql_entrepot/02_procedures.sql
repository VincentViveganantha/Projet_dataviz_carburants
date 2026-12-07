-- =====================================================================================
-- Fonctions, procédures stockées et vues de l'entrepôt carburants_dw
-- Relançable : chaque objet est supprimé puis recréé.
-- Dans Navicat : ouvrir une requête sur carburants_dw, coller le fichier, « Exécuter ».
-- =====================================================================================

USE carburants_dw;

DELIMITER $$

-- ------------------------------------------------------------------ fonctions

-- Remboursement d'accise sur le Gazole professionnel (camions de 7,5 t et plus), en € par litre.
-- Montant fixe pour la plupart des pays ; en Italie, tout ce qui dépasse le taux réduit de 403,22 € / 1 000 L.
DROP FUNCTION IF EXISTS fn_remboursement_pro$$
CREATE FUNCTION fn_remboursement_pro(p_code_pays CHAR(2), p_accises DECIMAL(7, 5))
    RETURNS DECIMAL(7, 5)
    READS SQL DATA
BEGIN
    DECLARE v_montant DECIMAL(7, 5);
    IF p_code_pays = 'IT' THEN
        RETURN GREATEST(0, p_accises - 0.40322);
    END IF;
    SELECT remboursement_pro_eur_l INTO v_montant FROM dim_pays WHERE code_pays = p_code_pays;
    RETURN COALESCE(v_montant, 0);
END$$

-- Dernière semaine disponible du Bulletin, en date_id
DROP FUNCTION IF EXISTS fn_derniere_semaine$$
CREATE FUNCTION fn_derniere_semaine()
    RETURNS INT
    READS SQL DATA
BEGIN
    RETURN (SELECT MAX(date_id) FROM fait_prix_pays_semaine);
END$$

-- La semaine du Bulletin qui contient un jour donné (le lundi), en date_id ; NULL si le jour est NULL
DROP FUNCTION IF EXISTS fn_semaine_du$$
CREATE FUNCTION fn_semaine_du(p_jour DATE)
    RETURNS INT
    READS SQL DATA
BEGIN
    RETURN (SELECT lundi.date_id FROM dim_date d JOIN dim_date lundi ON lundi.jour = d.lundi_semaine
            WHERE d.jour = p_jour);
END$$

-- ------------------------------------------------------------------ procédures

-- 1. La France face à ses voisins pour une semaine (n'importe quel jour de la semaine, NULL = la dernière).
--    Rangs sur les 27 pays (1 = le moins cher) et écart avec la France en centimes.
--    Exemple : CALL ps_comparer_france(NULL, 'gazole');
DROP PROCEDURE IF EXISTS ps_comparer_france$$
CREATE PROCEDURE ps_comparer_france(IN p_semaine DATE, IN p_carburant VARCHAR(10))
BEGIN
    DECLARE v_date_id INT;
    SET v_date_id = COALESCE(fn_semaine_du(p_semaine), fn_derniere_semaine());

    WITH semaine AS (
        SELECT f.code_pays, p.nom, p.voisin_france, f.prix_ttc, f.prix_ht,
               f.prix_ttc - f.prix_ht AS taxes, f.accises_et_autres, f.tva, f.part_taxes_pct,
               RANK() OVER (ORDER BY f.prix_ttc)                AS rang_ttc,
               RANK() OVER (ORDER BY f.prix_ht)                 AS rang_ht,
               RANK() OVER (ORDER BY f.prix_ttc - f.prix_ht)    AS rang_taxes
        FROM fait_prix_pays_semaine f
        JOIN dim_pays p      ON p.code_pays = f.code_pays
        JOIN dim_carburant c ON c.carburant_id = f.carburant_id
        WHERE f.date_id = v_date_id AND c.code = p_carburant
    )
    SELECT (SELECT jour FROM dim_date WHERE date_id = v_date_id) AS semaine,
           s.nom AS pays, ROUND(s.prix_ttc, 3) AS prix_ttc, ROUND(s.prix_ht, 3) AS prix_ht,
           ROUND(s.taxes, 3) AS taxes, ROUND(s.accises_et_autres, 3) AS accises, ROUND(s.tva, 3) AS tva,
           s.part_taxes_pct, s.rang_ttc, s.rang_ht, s.rang_taxes,
           ROUND(100 * (s.prix_ttc - fr.prix_ttc), 1) AS ecart_ttc_vs_france_ct,
           ROUND(100 * (s.prix_ht - fr.prix_ht), 1)   AS ecart_ht_vs_france_ct
    FROM semaine s
    CROSS JOIN (SELECT prix_ttc, prix_ht FROM semaine WHERE code_pays = 'FR') fr
    WHERE s.voisin_france OR s.code_pays = 'FR'
    ORDER BY s.prix_ttc;
END$$

-- 2. Le plein du transporteur : prix sans TVA (récupérée par l'entreprise) et après remboursement
--    d'accise, pour un plein de p_litres litres et 32 000 litres par an.
--    Exemple : CALL ps_plein_transporteur(NULL, 500);
DROP PROCEDURE IF EXISTS ps_plein_transporteur$$
CREATE PROCEDURE ps_plein_transporteur(IN p_semaine DATE, IN p_litres INT)
BEGIN
    DECLARE v_date_id INT;
    SET v_date_id = COALESCE(fn_semaine_du(p_semaine), fn_derniere_semaine());
    SET p_litres = COALESCE(p_litres, 500);

    WITH pro AS (
        SELECT p.nom, f.code_pays, f.prix_ttc, f.prix_ttc - f.tva AS hors_tva,
               fn_remboursement_pro(f.code_pays, f.accises_et_autres) AS remboursement
        FROM fait_prix_pays_semaine f
        JOIN dim_pays p ON p.code_pays = f.code_pays
        WHERE f.date_id = v_date_id AND f.carburant_id = 1
          AND (p.voisin_france OR f.code_pays IN ('FR', 'NL', 'PT'))
    ), classement AS (
        SELECT *, hors_tva - remboursement AS prix_pro,
               RANK() OVER (ORDER BY prix_ttc)                   AS rang_particulier,
               RANK() OVER (ORDER BY hors_tva - remboursement)   AS rang_transporteur
        FROM pro
    )
    SELECT c.nom AS pays, ROUND(c.prix_ttc, 3) AS prix_particulier, c.rang_particulier,
           ROUND(c.hors_tva, 3) AS hors_tva, ROUND(c.remboursement, 4) AS remboursement,
           ROUND(c.prix_pro, 3) AS prix_transporteur, c.rang_transporteur,
           ROUND(c.prix_pro * p_litres, 2)  AS cout_plein,
           ROUND(c.prix_pro * 32000, 0)     AS cout_annuel_camion,
           ROUND((c.prix_pro - fr.prix_pro) * 32000, 0) AS ecart_annuel_vs_france
    FROM classement c
    CROSS JOIN (SELECT prix_pro FROM classement WHERE code_pays = 'FR') fr
    ORDER BY c.prix_pro;
END$$

-- 3. Les p_n départements les plus chers et les moins chers un jour donné (NULL = dernier jour).
--    Exemple : CALL ps_departements_extremes(NULL, 'gazole', 5);
DROP PROCEDURE IF EXISTS ps_departements_extremes$$
CREATE PROCEDURE ps_departements_extremes(IN p_jour DATE, IN p_carburant VARCHAR(10), IN p_n INT)
BEGIN
    DECLARE v_date_id INT;
    DECLARE v_carburant TINYINT;
    SELECT carburant_id INTO v_carburant FROM dim_carburant WHERE code = p_carburant;
    SET v_date_id = COALESCE((SELECT date_id FROM dim_date WHERE jour = p_jour),
                             (SELECT MAX(date_id) FROM fait_prix_departement_jour WHERE carburant_id = v_carburant));
    SET p_n = COALESCE(p_n, 5);

    WITH jour AS (
        SELECT d.departement, d.region, f.prix_median, f.nb_stations,
               f.prix_median - n.prix_median AS ecart_national,
               ROW_NUMBER() OVER (ORDER BY f.prix_median)       AS rang_moins_cher,
               ROW_NUMBER() OVER (ORDER BY f.prix_median DESC)  AS rang_plus_cher
        FROM fait_prix_departement_jour f
        JOIN dim_departement d        ON d.code_departement = f.code_departement
        JOIN fait_prix_national_jour n ON n.date_id = f.date_id AND n.carburant_id = f.carburant_id
        WHERE f.date_id = v_date_id AND f.carburant_id = v_carburant AND f.nb_stations >= 5
    )
    SELECT (SELECT jour FROM dim_date WHERE date_id = v_date_id) AS jour,
           CASE WHEN rang_moins_cher <= p_n THEN 'moins cher' ELSE 'plus cher' END AS groupe,
           departement, region, ROUND(prix_median, 3) AS prix_median,
           ROUND(100 * ecart_national, 1) AS ecart_national_ct, nb_stations
    FROM jour
    WHERE rang_moins_cher <= p_n OR rang_plus_cher <= p_n
    ORDER BY prix_median;
END$$

-- 4. Évolution d'un pays sur une période : prix TTC, hors taxes et Brent de la semaine.
--    Exemple : CALL ps_evolution('FR', 'gazole', '2026-01-01', '2026-12-31');
DROP PROCEDURE IF EXISTS ps_evolution$$
CREATE PROCEDURE ps_evolution(IN p_pays CHAR(2), IN p_carburant VARCHAR(10), IN p_debut DATE, IN p_fin DATE)
BEGIN
    SELECT d.jour AS semaine, ROUND(f.prix_ttc, 3) AS prix_ttc, ROUND(f.prix_ht, 3) AS prix_ht,
           ROUND(f.prix_ttc - f.prix_ht, 3) AS taxes,
           ROUND(b.brent_eur_litre, 3) AS brent_eur_litre,
           ROUND(f.prix_ht - b.brent_eur_litre, 3) AS raffinage_transport_marges
    FROM fait_prix_pays_semaine f
    JOIN dim_date d      ON d.date_id = f.date_id
    JOIN dim_carburant c ON c.carburant_id = f.carburant_id
    LEFT JOIN (SELECT dd.lundi_semaine, AVG(m.brent_eur_litre) AS brent_eur_litre
               FROM fait_marche_jour m JOIN dim_date dd ON dd.date_id = m.date_id
               GROUP BY dd.lundi_semaine) b ON b.lundi_semaine = d.jour
    WHERE f.code_pays = p_pays AND c.code = p_carburant AND d.jour BETWEEN p_debut AND p_fin
    ORDER BY d.jour;
END$$

-- 5. Contrôle croisé : le prix France du Bulletin européen (le lundi) face à la médiane nationale
--    de nos stations le même jour. Deux sources indépendantes doivent concorder.
--    Exemple : CALL ps_controle_bulletin_vs_collecte('gazole');
DROP PROCEDURE IF EXISTS ps_controle_bulletin_vs_collecte$$
CREATE PROCEDURE ps_controle_bulletin_vs_collecte(IN p_carburant VARCHAR(10))
BEGIN
    SELECT d.jour AS lundi, ROUND(b.prix_ttc, 3) AS bulletin_ue, ROUND(n.prix_median, 3) AS mediane_stations,
           ROUND(100 * (b.prix_ttc - n.prix_median), 1) AS ecart_ct, n.nb_stations
    FROM fait_prix_pays_semaine b
    JOIN dim_carburant c          ON c.carburant_id = b.carburant_id
    JOIN fait_prix_national_jour n ON n.date_id = b.date_id AND n.carburant_id = b.carburant_id
    JOIN dim_date d               ON d.date_id = b.date_id
    WHERE b.code_pays = 'FR' AND c.code = p_carburant
    ORDER BY d.jour DESC;
END$$

DELIMITER ;

-- ------------------------------------------------------------------ vues pour Power BI

-- Prix par département et par jour, avec les noms (Power BI n'a pas à faire les jointures)
CREATE OR REPLACE VIEW v_prix_departement_jour AS
SELECT d.jour, d.annee, d.mois, d.semaine_iso, f.code_departement, dep.departement, dep.region,
       c.code AS carburant, c.libelle AS carburant_libelle, f.nb_stations, f.prix_median, f.q1, f.q3,
       f.prix_moyen, f.prix_min, f.prix_max, f.nb_stations_ayant_change, f.source
FROM fait_prix_departement_jour f
JOIN dim_date d          ON d.date_id = f.date_id
JOIN dim_departement dep ON dep.code_departement = f.code_departement
JOIN dim_carburant c     ON c.carburant_id = f.carburant_id;

-- Prix européens par semaine, avec le Brent moyen de la semaine
CREATE OR REPLACE VIEW v_prix_pays_semaine AS
SELECT d.jour AS semaine, d.annee, f.code_pays, p.nom AS pays, p.voisin_france, c.code AS carburant,
       f.prix_ttc, f.prix_ht, f.prix_ttc - f.prix_ht AS taxes, f.accises_et_autres, f.tva, f.taux_tva,
       f.part_taxes_pct, b.brent_eur_litre, f.prix_ht - b.brent_eur_litre AS raffinage_transport_marges
FROM fait_prix_pays_semaine f
JOIN dim_date d      ON d.date_id = f.date_id
JOIN dim_pays p      ON p.code_pays = f.code_pays
JOIN dim_carburant c ON c.carburant_id = f.carburant_id
LEFT JOIN (SELECT dd.lundi_semaine, AVG(m.brent_eur_litre) AS brent_eur_litre
           FROM fait_marche_jour m JOIN dim_date dd ON dd.date_id = m.date_id
           GROUP BY dd.lundi_semaine) b ON b.lundi_semaine = d.jour;

-- Décomposition de la dernière semaine, prête pour un graphique empilé
CREATE OR REPLACE VIEW v_decomposition_derniere_semaine AS
SELECT d.jour AS semaine, p.nom AS pays, f.code_pays, p.voisin_france, c.code AS carburant,
       f.prix_ht, f.accises_et_autres, f.tva, f.prix_ttc, f.part_taxes_pct
FROM fait_prix_pays_semaine f
JOIN dim_date d      ON d.date_id = f.date_id
JOIN dim_pays p      ON p.code_pays = f.code_pays
JOIN dim_carburant c ON c.carburant_id = f.carburant_id
WHERE f.date_id = (SELECT MAX(date_id) FROM fait_prix_pays_semaine);

-- Indicateurs par pays sur les 52 dernières semaines (Gazole) avec taxe carbone et raffinage
CREATE OR REPLACE VIEW v_europe_52_semaines AS
SELECT p.code_pays, p.nom AS pays, p.voisin_france, p.taxe_carbone_eur_t_2026, p.raffineries_2025,
       p.capacite_raffinage_mt_2025, ROUND(AVG(f.prix_ttc), 4) AS prix_ttc, ROUND(AVG(f.prix_ht), 4) AS prix_ht,
       ROUND(AVG(f.prix_ttc - f.prix_ht), 4) AS taxes, ROUND(AVG(f.accises_et_autres), 4) AS accises,
       ROUND(100 * p.capacite_raffinage_mt_2025 * 1000 / cons.consommation_kt, 1) AS couverture_raffinage_pct
FROM fait_prix_pays_semaine f
JOIN dim_pays p ON p.code_pays = f.code_pays
LEFT JOIN (SELECT code_pays, SUM(consommation_kt) AS consommation_kt FROM fait_consommation_pays_annee
           WHERE annee = (SELECT MAX(annee) FROM fait_consommation_pays_annee) GROUP BY code_pays) cons
       ON cons.code_pays = p.code_pays
WHERE f.carburant_id = 1
  AND f.date_id > (SELECT CAST(DATE_FORMAT(DATE_SUB(MAX(jour), INTERVAL 52 WEEK), '%Y%m%d') AS UNSIGNED)
                   FROM dim_date WHERE date_id = (SELECT MAX(date_id) FROM fait_prix_pays_semaine))
GROUP BY p.code_pays, p.nom, p.voisin_france, p.taxe_carbone_eur_t_2026, p.raffineries_2025,
         p.capacite_raffinage_mt_2025, cons.consommation_kt;
