BORNES = (0.5, 4.0)
JOURS_PERIME = 30
PLEIN_LITRES = 50


DERNIER_RELEVE = [
    {"$match": {"$expr": {"$gte": ["$date_releve",
                                   {"$dateSubtract": {"startDate": "$$NOW", "unit": "day", "amount": 7}}]}}},
    {"$setWindowFields": {"output": {"dernier_jour": {"$max": "$date_releve"}}}},   # sans fenêtre = toute la sélection
    {"$match": {"$expr": {"$eq": ["$date_releve", "$dernier_jour"]}}},
]

# Un document par station -> une ligne par prix ; on garde les prix valides et non périmés,
# puis on rattache la station (département, région, route ou autoroute).
PRIX_VALIDES_DU_JOUR = DERNIER_RELEVE + [
    {"$project": {"station_id": 1, "date_releve": 1, "prix": {"$objectToArray": {"$ifNull": ["$prix", {}]}}}},
    {"$unwind": "$prix"},
    {"$project": {"station_id": 1, "date_releve": 1, "carburant": "$prix.k",
                  "valeur": "$prix.v.valeur", "maj": "$prix.v.maj"}},
    {"$match": {"$expr": {"$and": [
        {"$gte": ["$valeur", BORNES[0]]},
        {"$lte": ["$valeur", BORNES[1]]},
        {"$gte": ["$maj", {"$dateSubtract": {"startDate": "$date_releve", "unit": "day",
                                             "amount": JOURS_PERIME}}]}]}}},
    {"$lookup": {"from": "stations", "localField": "station_id", "foreignField": "_id", "as": "station"}},
    {"$unwind": "$station"},
]

# 1. prix du jour par département
PRIX_DEPARTEMENT_JOUR = PRIX_VALIDES_DU_JOUR + [
    {"$group": {
        "_id": {"code_departement": "$station.code_departement", "carburant": "$carburant"},
        "departement": {"$first": "$station.departement"},
        "region": {"$first": "$station.region"},
        "date_releve": {"$first": "$date_releve"},
        "nb_stations": {"$sum": 1},
        "prix_median": {"$median": {"input": "$valeur", "method": "approximate"}},
        "quartiles": {"$percentile": {"input": "$valeur", "p": [0.25, 0.75], "method": "approximate"}},
        "prix_min": {"$min": "$valeur"},
        "prix_max": {"$max": "$valeur"}}},
    {"$match": {"nb_stations": {"$gte": 5}}},          # trop peu de stations : médiane peu fiable
    {"$addFields": {
        "q1": {"$arrayElemAt": ["$quartiles", 0]},
        "q3": {"$arrayElemAt": ["$quartiles", 1]}}},
    {"$addFields": {
        "iqr": {"$round": [{"$subtract": ["$q3", "$q1"]}, 3]},
        "ecart_plein_eur": {"$round": [{"$multiply": [{"$subtract": ["$q3", "$q1"]}, PLEIN_LITRES]}, 2]}}},
    {"$setWindowFields": {"partitionBy": "$_id.carburant", "sortBy": {"prix_median": -1},
                          "output": {"rang_plus_cher": {"$rank": {}}}}},
    {"$project": {"_id": 0, "code_departement": "$_id.code_departement", "carburant": "$_id.carburant",
                  "departement": 1, "region": 1, "date_releve": 1, "nb_stations": 1,
                  "prix_median": {"$round": ["$prix_median", 3]}, "q1": {"$round": ["$q1", 3]},
                  "q3": {"$round": ["$q3", 3]}, "iqr": 1, "ecart_plein_eur": 1,
                  "prix_min": 1, "prix_max": 1, "rang_plus_cher": 1}},
    {"$sort": {"carburant": 1, "rang_plus_cher": 1}},
]

# 2. surcoût autoroute du jour
SURCOUT_AUTOROUTE = PRIX_VALIDES_DU_JOUR + [
    {"$match": {"station.type_route": {"$in": ["R", "A"]}}},
    {"$group": {"_id": {"carburant": "$carburant", "type_route": "$station.type_route"},
                "date_releve": {"$first": "$date_releve"},
                "nb": {"$sum": 1},
                "mediane": {"$median": {"input": "$valeur", "method": "approximate"}}}},
    {"$group": {"_id": "$_id.carburant",                 # une ligne par carburant : route et autoroute côte à côte
                "date_releve": {"$first": "$date_releve"},
                "mediane_route": {"$max": {"$cond": [{"$eq": ["$_id.type_route", "R"]}, "$mediane", None]}},
                "mediane_autoroute": {"$max": {"$cond": [{"$eq": ["$_id.type_route", "A"]}, "$mediane", None]}},
                "nb_route": {"$max": {"$cond": [{"$eq": ["$_id.type_route", "R"]}, "$nb", None]}},
                "nb_autoroute": {"$max": {"$cond": [{"$eq": ["$_id.type_route", "A"]}, "$nb", None]}}}},
    {"$match": {"mediane_route": {"$ne": None}, "mediane_autoroute": {"$ne": None}}},
    {"$addFields": {"ecart": {"$subtract": ["$mediane_autoroute", "$mediane_route"]}}},
    {"$project": {"_id": 0, "carburant": "$_id", "date_releve": 1, "nb_route": 1, "nb_autoroute": 1,
                  "mediane_route": {"$round": ["$mediane_route", 3]},
                  "mediane_autoroute": {"$round": ["$mediane_autoroute", 3]},
                  "surcout_cts": {"$round": [{"$multiply": ["$ecart", 100]}, 1]},
                  "surcout_pct": {"$round": [{"$multiply": [{"$divide": ["$ecart", "$mediane_route"]}, 100]}, 1]},
                  "surcout_plein_eur": {"$round": [{"$multiply": ["$ecart", PLEIN_LITRES]}, 2]},
                  "fiable": {"$gte": ["$nb_autoroute", 30]}}},     # SP95 : très peu de stations d'autoroute
    {"$sort": {"surcout_pct": -1}},
]

# 3. ruptures du jour
# Un seul passage sur les relevés : chaque prix vendu et chaque rupture deviennent un « élément ».
# On distingue ainsi les ruptures temporaires (une panne) des définitives (le carburant n'est plus vendu),
# et le taux de rupture suit la même formule que analyses.sql (requête 4-b) :
#   ruptures temporaires / (ruptures temporaires + prix publiés).
RUPTURES = DERNIER_RELEVE + [
    {"$project": {"date_releve": 1, "elements": {"$concatArrays": [
        {"$map": {"input": {"$objectToArray": {"$ifNull": ["$prix", {}]}},
                  "in": {"carburant": "$$this.k", "genre": "prix", "debut": None}}},
        {"$map": {"input": {"$objectToArray": {"$ifNull": ["$ruptures", {}]}},
                  "in": {"carburant": "$$this.k", "genre": "$$this.v.type", "debut": "$$this.v.debut"}}}]}}},
    {"$unwind": "$elements"},
    {"$addFields": {"duree_jours": {"$cond": [
        {"$and": [{"$eq": ["$elements.genre", "temporaire"]}, {"$ne": ["$elements.debut", None]}]},
        {"$dateDiff": {"startDate": "$elements.debut", "endDate": "$date_releve", "unit": "day"}}, None]}}},
    {"$addFields": {"temporaire": {"$eq": ["$elements.genre", "temporaire"]}}},
    {"$group": {
        "_id": "$elements.carburant",
        "date_releve": {"$first": "$date_releve"},
        "nb_prix_publies": {"$sum": {"$cond": [{"$eq": ["$elements.genre", "prix"]}, 1, 0]}},
        "nb_ruptures_temporaires": {"$sum": {"$cond": ["$temporaire", 1, 0]}},
        "nb_ruptures_definitives": {"$sum": {"$cond": [{"$eq": ["$elements.genre", "definitive"]}, 1, 0]}},
        "temp_0_7_jours": {"$sum": {"$cond": [{"$and": ["$temporaire", {"$ne": ["$duree_jours", None]},
                                                        {"$lte": ["$duree_jours", 7]}]}, 1, 0]}},
        "temp_8_30_jours": {"$sum": {"$cond": [{"$and": ["$temporaire", {"$gt": ["$duree_jours", 7]},
                                                         {"$lte": ["$duree_jours", 30]}]}, 1, 0]}},
        "temp_1_12_mois": {"$sum": {"$cond": [{"$and": ["$temporaire", {"$gt": ["$duree_jours", 30]},
                                                        {"$lte": ["$duree_jours", 365]}]}, 1, 0]}},
        "temp_plus_d_un_an": {"$sum": {"$cond": [{"$and": ["$temporaire", {"$gt": ["$duree_jours", 365]}]}, 1, 0]}},
        "temp_date_inconnue": {"$sum": {"$cond": [{"$and": ["$temporaire", {"$eq": ["$duree_jours", None]}]}, 1, 0]}},
        "duree_mediane_jours": {"$median": {"input": "$duree_jours", "method": "approximate"}}}},
    {"$addFields": {"taux_rupture_pct": {"$cond": [
        {"$gt": [{"$add": ["$nb_ruptures_temporaires", "$nb_prix_publies"]}, 0]},
        {"$round": [{"$multiply": [{"$divide": ["$nb_ruptures_temporaires",
                                                {"$add": ["$nb_ruptures_temporaires", "$nb_prix_publies"]}]}, 100]}, 2]},
        None]}}},
    {"$project": {"_id": 0, "carburant": "$_id", "date_releve": 1, "nb_prix_publies": 1,
                  "nb_ruptures_temporaires": 1, "nb_ruptures_definitives": 1, "taux_rupture_pct": 1,
                  "temp_0_7_jours": 1, "temp_8_30_jours": 1, "temp_1_12_mois": 1, "temp_plus_d_un_an": 1,
                  "temp_date_inconnue": 1, "duree_mediane_jours": 1}},
    {"$sort": {"taux_rupture_pct": -1}},
]

# 4. qui monte, qui baisse (7 jours)
# Source : la couche Gold de l'historique (prix_departement_jour, écrite par PySpark).
# On part de la petite collection nationale pour trouver le dernier jour, puis on ne va chercher
# dans la grande collection départementale que les 8 jours utiles ($lookup avec un sous-pipeline).
EVOLUTION_7_JOURS = [
    {"$group": {"_id": None, "dernier_jour": {"$max": "$jour"}}},
    {"$lookup": {"from": "prix_departement_jour", "let": {"dj": "$dernier_jour"},
                 "pipeline": [{"$match": {"$expr": {"$and": [
                     {"$gte": ["$jour", {"$dateSubtract": {"startDate": "$$dj", "unit": "day", "amount": 7}}]},
                     {"$lte": ["$jour", "$$dj"]}]}}}],
                 "as": "d"}},
    {"$unwind": "$d"},
    {"$replaceWith": {"$mergeObjects": ["$d", {"dernier_jour": "$dernier_jour"}]}},
    {"$addFields": {"j7": {"$dateSubtract": {"startDate": "$dernier_jour", "unit": "day", "amount": 7}}}},
    {"$group": {
        "_id": {"code_departement": "$code_departement", "carburant": "$carburant"},
        "dernier_jour": {"$first": "$dernier_jour"},
        "prix_jour": {"$max": {"$cond": [{"$eq": ["$jour", "$dernier_jour"]}, "$prix_median", None]}},
        "prix_j7": {"$max": {"$cond": [{"$eq": ["$jour", "$j7"]}, "$prix_median", None]}},
        "nb_stations": {"$max": {"$cond": [{"$eq": ["$jour", "$dernier_jour"]}, "$nb_stations", None]}}}},
    {"$match": {"prix_jour": {"$ne": None}, "prix_j7": {"$ne": None}, "nb_stations": {"$gte": 5}}},
    {"$addFields": {"variation": {"$subtract": ["$prix_jour", "$prix_j7"]}}},
    {"$lookup": {"from": "departements", "localField": "_id.code_departement", "foreignField": "_id",
                 "as": "dep"}},
    {"$unwind": {"path": "$dep", "preserveNullAndEmptyArrays": True}},
    {"$setWindowFields": {"partitionBy": "$_id.carburant", "sortBy": {"variation": -1},
                          "output": {"rang_hausse": {"$rank": {}}}}},
    {"$project": {"_id": 0, "code_departement": "$_id.code_departement", "carburant": "$_id.carburant",
                  "departement": "$dep.departement", "region": "$dep.region", "dernier_jour": 1,
                  "nb_stations": 1, "prix_j7": 1, "prix_jour": 1,
                  "variation_cts": {"$round": [{"$multiply": ["$variation", 100]}, 1]},
                  "variation_pct": {"$round": [{"$multiply": [{"$divide": ["$variation", "$prix_j7"]}, 100]}, 2]},
                  "rang_hausse": 1}},
    {"$sort": {"carburant": 1, "rang_hausse": 1}},
]

# nom -> (collection lue, pipeline, collection écrite avec --sauver)
PIPELINES = {
    "01_prix_departement_jour": ("releves_quotidiens", PRIX_DEPARTEMENT_JOUR, "ind_prix_departement_jour"),
    "02_surcout_autoroute": ("releves_quotidiens", SURCOUT_AUTOROUTE, "ind_surcout_autoroute"),
    "03_ruptures": ("releves_quotidiens", RUPTURES, "ind_ruptures"),
    "04_evolution_7_jours": ("prix_national_jour", EVOLUTION_7_JOURS, "ind_evolution_7_jours"),
}
