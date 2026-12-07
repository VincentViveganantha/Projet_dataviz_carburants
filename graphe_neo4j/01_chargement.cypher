// Chargement du graphe des stations (Neo4j Browser ou Query, une instruction après l'autre)
// Préalable : python graphe_neo4j/preparer_graphe.py, puis les 4 CSV copiés dans le dossier « import » de l'instance.
//
// Modèle :
//   (:Station)-[:DANS]->(:Departement)-[:DANS]->(:Region)
//   (:Station)-[:VEND {prix, maj, perime, ecart_mediane_dep}]->(:Carburant)
//   (:Station)-[:VOISINE_DE {distance_km}]->(:Station)     5 plus proches à moins de 10 km

// 0. Repartir d'une base vide (comme dans le TP) : à lancer seulement pour tout recharger
MATCH (n) DETACH DELETE n;

// 1. Contraintes d'unicité : elles créent aussi les index utilisés par MERGE et MATCH
CREATE CONSTRAINT station_id IF NOT EXISTS FOR (s:Station) REQUIRE s.id IS UNIQUE;
CREATE CONSTRAINT departement_code IF NOT EXISTS FOR (d:Departement) REQUIRE d.code IS UNIQUE;
CREATE CONSTRAINT region_nom IF NOT EXISTS FOR (r:Region) REQUIRE r.nom IS UNIQUE;
CREATE CONSTRAINT carburant_nom IF NOT EXISTS FOR (c:Carburant) REQUIRE c.nom IS UNIQUE;

// 2. Régions et départements
LOAD CSV WITH HEADERS FROM 'file:///departements.csv' AS l
MERGE (r:Region {nom: l.region})
MERGE (d:Departement {code: l.code})
SET d.nom = l.nom
MERGE (d)-[:DANS]->(r);

// 3. Stations, rattachées à leur département
LOAD CSV WITH HEADERS FROM 'file:///stations.csv' AS l
MATCH (d:Departement {code: l.code_departement})
MERGE (s:Station {id: l.id})
SET s.adresse = l.adresse,
    s.ville = l.ville,
    s.cp = l.cp,
    s.lieu = point({latitude: toFloat(l.latitude), longitude: toFloat(l.longitude)}),
    s.autoroute = l.autoroute = 'true',
    s.automate_24_24 = l.automate_24_24 = 'true',
    s.nb_stations_5km = toInteger(l.nb_stations_5km)
MERGE (s)-[:DANS]->(d);

// 4. Carburants et prix du jour
LOAD CSV WITH HEADERS FROM 'file:///prix.csv' AS l
MATCH (s:Station {id: l.station_id})
MERGE (c:Carburant {nom: l.carburant})
MERGE (s)-[v:VEND]->(c)
SET v.prix = toFloat(l.prix),
    v.maj = CASE l.maj WHEN '' THEN null ELSE datetime(l.maj) END,
    v.perime = l.perime = 'true',
    v.ecart_mediane_dep = toFloat(l.ecart_mediane_dep);

// 5. Voisinage : la relation qui fait l'intérêt du graphe
LOAD CSV WITH HEADERS FROM 'file:///voisins.csv' AS l
MATCH (a:Station {id: l.station_a})
MATCH (b:Station {id: l.station_b})
MERGE (a)-[r:VOISINE_DE]->(b)
SET r.distance_km = toFloat(l.distance_km);

// 6. Contrôle : nombre de nœuds et de relations par type
MATCH (n) RETURN labels(n)[0] AS type, count(*) AS nombre ORDER BY nombre DESC;
MATCH ()-[r]->() RETURN type(r) AS relation, count(*) AS nombre ORDER BY nombre DESC;
