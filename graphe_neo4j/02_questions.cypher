// Les questions métier posées au graphe (Gazole ; remplacer 'gazole' par 'e10', 'sp98'… pour un autre carburant)
// Les relations VOISINE_DE sont orientées (A a B parmi ses 5 plus proches) ; -[:VOISINE_DE]- les lit dans les deux sens.
// Les prix périmés (plus de 30 jours sans mise à jour) sont exclus.

// 0. Le schéma du graphe (capture pour le jury)
CALL db.schema.visualization();

// 0 bis. Une station et ses voisines, affichées en graphe (changer la ville)
MATCH (s:Station)-[r:VOISINE_DE]-(v:Station)
WHERE toLower(s.ville) = 'mur-de-sologne'
OPTIONAL MATCH (v)-[p:VEND]->(c:Carburant {nom: 'gazole'})
RETURN s, r, v, p, c;


// 1. La voisine moins chère : pour chaque station, la voisine la moins chère et l'économie sur un plein
MATCH (s:Station)-[vs:VEND]->(c:Carburant {nom: 'gazole'})
WHERE NOT vs.perime
MATCH (s)-[d:VOISINE_DE]-(v:Station)-[vv:VEND]->(c)
WHERE NOT vv.perime AND vv.prix < vs.prix
WITH s, vs, v, vv, d
ORDER BY vv.prix
WITH s, vs, head(collect({station: v, prix: vv.prix, km: d.distance_km})) AS moins_chere
RETURN s.ville AS ville, s.adresse AS station, vs.prix AS prix,
       moins_chere.station.ville AS ville_voisine, moins_chere.prix AS prix_voisine,
       moins_chere.km AS distance_km,
       round((vs.prix - moins_chere.prix) * 50, 2) AS economie_plein_50L_eur,
       round((vs.prix - moins_chere.prix) * 500, 2) AS economie_plein_poids_lourd_500L_eur
ORDER BY economie_plein_50L_eur DESC
LIMIT 20;

// 1 bis. Le bilan : combien de stations ont une voisine au moins 5 centimes moins chère à moins de 5 km ?
MATCH (s:Station)-[vs:VEND]->(c:Carburant {nom: 'gazole'})
WHERE NOT vs.perime
OPTIONAL MATCH (s)-[d:VOISINE_DE]-(v:Station)-[vv:VEND]->(c)
WHERE NOT vv.perime AND d.distance_km <= 5 AND vs.prix - vv.prix >= 0.05
WITH s, count(v) > 0 AS a_une_voisine_moins_chere
RETURN count(*) AS stations,
       sum(CASE WHEN a_une_voisine_moins_chere THEN 1 ELSE 0 END) AS avec_voisine_5cts_moins_chere,
       round(100.0 * sum(CASE WHEN a_une_voisine_moins_chere THEN 1 ELSE 0 END) / count(*), 1) AS part_pct;


// 2. Autoroute contre sortie : chaque station d'autoroute face à sa voisine hors autoroute la plus proche
MATCH (a:Station {autoroute: true})-[va:VEND]->(c:Carburant {nom: 'gazole'})
WHERE NOT va.perime
MATCH (a)-[d:VOISINE_DE]-(r:Station {autoroute: false})-[vr:VEND]->(c)
WHERE NOT vr.perime
WITH a, va, r, vr, d
ORDER BY d.distance_km
WITH a, va, head(collect({prix: vr.prix, km: d.distance_km})) AS sortie
RETURN count(*) AS stations_autoroute_comparees,
       round(percentileCont(va.prix - sortie.prix, 0.5) * 100, 1) AS surcout_median_cts,
       round(avg(va.prix - sortie.prix) * 100, 1) AS surcout_moyen_cts,
       round(percentileCont(va.prix - sortie.prix, 0.5) * 50, 2) AS surcout_median_plein_50L_eur,
       round(avg(sortie.km), 1) AS distance_moyenne_km;


// 3. Les voisines s'alignent-elles ? Écart de prix entre voisines, contre deux stations du même
//    département éloignées de plus de 20 km l'une de l'autre
MATCH (a:Station)-[d:VOISINE_DE]->(b:Station),
      (a)-[va:VEND]->(c:Carburant {nom: 'gazole'})<-[vb:VEND]-(b)
WHERE NOT va.perime AND NOT vb.perime
RETURN 'voisines (moins de 10 km)' AS paires, count(*) AS nombre,
       round(percentileCont(abs(va.prix - vb.prix), 0.5) * 100, 2) AS ecart_median_cts,
       round(avg(abs(va.prix - vb.prix)) * 100, 2) AS ecart_moyen_cts
UNION
MATCH (dep:Departement)<-[:DANS]-(a:Station)-[va:VEND]->(c:Carburant {nom: 'gazole'}),
      (dep)<-[:DANS]-(b:Station)-[vb:VEND]->(c)
WHERE a.id < b.id AND NOT va.perime AND NOT vb.perime
  AND point.distance(a.lieu, b.lieu) > 20000
RETURN 'même département, à plus de 20 km' AS paires, count(*) AS nombre,
       round(percentileCont(abs(va.prix - vb.prix), 0.5) * 100, 2) AS ecart_median_cts,
       round(avg(abs(va.prix - vb.prix)) * 100, 2) AS ecart_moyen_cts;


// 4. Contexte : les stations sans concurrente proche sont-elles plus chères que leur département ?
MATCH (s:Station)-[v:VEND]->(:Carburant {nom: 'gazole'})
WHERE NOT v.perime AND v.ecart_mediane_dep IS NOT NULL
WITH CASE
       WHEN s.nb_stations_5km = 0 THEN '1. aucune concurrente à 5 km'
       WHEN s.nb_stations_5km <= 2 THEN '2. une ou deux'
       WHEN s.nb_stations_5km <= 9 THEN '3. de trois à neuf'
       ELSE '4. dix et plus' END AS concurrence,
     v.ecart_mediane_dep AS ecart
RETURN concurrence, count(*) AS stations,
       round(percentileCont(ecart, 0.5) * 100, 1) AS ecart_median_a_la_mediane_dep_cts
ORDER BY concurrence;


// 3 bis. La même comparaison sans les stations d'autoroute (leur prix tient à l'emplacement, pas aux voisines)
MATCH (a:Station {autoroute: false})-[d:VOISINE_DE]->(b:Station {autoroute: false}),
      (a)-[va:VEND]->(c:Carburant {nom: 'gazole'})<-[vb:VEND]-(b)
WHERE NOT va.perime AND NOT vb.perime
RETURN 'voisines hors autoroute (moins de 10 km)' AS paires, count(*) AS nombre,
       round(percentileCont(abs(va.prix - vb.prix), 0.5) * 100, 2) AS ecart_median_cts,
       round(avg(abs(va.prix - vb.prix)) * 100, 2) AS ecart_moyen_cts
UNION
MATCH (dep:Departement)<-[:DANS]-(a:Station {autoroute: false})-[va:VEND]->(c:Carburant {nom: 'gazole'}),
      (dep)<-[:DANS]-(b:Station {autoroute: false})-[vb:VEND]->(c)
WHERE a.id < b.id AND NOT va.perime AND NOT vb.perime
  AND point.distance(a.lieu, b.lieu) > 20000
RETURN 'même département hors autoroute, à plus de 20 km' AS paires, count(*) AS nombre,
       round(percentileCont(abs(va.prix - vb.prix), 0.5) * 100, 2) AS ecart_mediagit add graphe_neo4j .gitignore capturesn_cts,
       round(avg(abs(va.prix - vb.prix)) * 100, 2) AS ecart_moyen_cts;
