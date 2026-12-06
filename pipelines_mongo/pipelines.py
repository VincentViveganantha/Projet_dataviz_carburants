BORNES = (0.5, 4.0)
JOURS_PERIME = 30          # un prix non mis à jour depuis plus de 30 jours n'est plus compté
JOURS_PENURIE = 30         # une rupture « temporaire » de plus de 30 jours est un abandon probable
PLEIN_LITRES = 50


DERNIER_RELEVE = [
    {"$match": {"$expr": {"$gte": ["$date_releve",
                                   {"$dateSubtract": {"startDate": "$$NOW", "unit": "day", "amount": 7}}]}}},
    {"$setWindowFields": {"output": {"dernier_jour": {"$max": "$date_releve"}}}},   # sans fenêtre = toute la sélection
    {"$match": {"$expr": {"$eq": ["$date_releve", "$dernier_jour"]}}},
]


def selection_jour(jour=None):
    """Les relevés d'un jour donné (datetime à minuit UTC), ou du dernier jour collecté."""
    return DERNIER_RELEVE if jour is None else [{"$match": {"date_releve": jour}}]


def percentile_exact(tableau, p):
    """Percentile exact d'un tableau déjà trié, avec la même interpolation que PySpark :
    position = p × (n − 1), puis moyenne pondérée des deux valeurs qui l'entourent.
    ($median et $percentile de MongoDB ne proposent qu'un calcul approché.)"""
    return {"$let": {
        "vars": {"a": tableau, "pos": {"$multiply": [p, {"$subtract": [{"$size": tableau}, 1]}]}},
        "in": {"$let": {
            "vars": {"bas": {"$arrayElemAt": ["$$a", {"$toInt": {"$floor": "$$pos"}}]},
                     "haut": {"$arrayElemAt": ["$$a", {"$toInt": {"$ceil": "$$pos"}}]},
                     "poids": {"$subtract": ["$$pos", {"$floor": "$$pos"}]}},
            "in": {"$add": ["$$bas", {"$multiply": [{"$subtract": ["$$haut", "$$bas"]}, "$$poids"]}]}}}}}


# Un document par station -> une ligne par prix ; on garde les prix valides et non périmés,
# puis on rattache la station (département, région, route ou autoroute).
def prix_valides(jour=None):
    return selection_jour(jour) + [
        {"$project": {"station_id": 1, "date_releve": 1, "prix": {"$objectToArray": {"$ifNull": ["$prix", {}]}}}},
        {"$unwind": "$prix"},
        {"$project": {"station_id": 1, "date_releve": 1, "carburant": "$prix.k",
                      "valeur": "$prix.v.valeur", "maj": "$prix.v.maj",
                      # le prix a-t-il été publié ce jour-là (jour compté à l'heure de Paris) ?
                      "change_ce_jour": {"$eq": [
                          {"$dateToString": {"date": "$prix.v.maj", "format": "%Y-%m-%d", "timezone": "Europe/Paris"}},
                          {"$dateToString": {"date": "$date_releve", "format": "%Y-%m-%d"}}]}}},
        {"$match": {"$expr": {"$and": [
            {"$gte": ["$valeur", BORNES[0]]},
            {"$lte": ["$valeur", BORNES[1]]},
            {"$gte": ["$maj", {"$dateSubtract": {"startDate": "$date_releve", "unit": "day",
                                                 "amount": JOURS_PERIME}}]}]}}},
        {"$lookup": {"from": "stations", "localField": "station_id", "foreignField": "_id", "as": "station"}},
        {"$unwind": "$station"},
    ]


# Après un $group qui a rassemblé les prix dans « valeurs » : tri, puis quartiles exacts
QUARTILES_EXACTS = [
    {"$set": {"valeurs": {"$sortArray": {"input": "$valeurs", "sortBy": 1}}}},
    {"$set": {"q1": percentile_exact("$valeurs", 0.25),
              "prix_median": percentile_exact("$valeurs", 0.5),
              "q3": percentile_exact("$valeurs", 0.75)}},
    {"$unset": "valeurs"},
]


# 1. prix du jour par département
PRIX_DEPARTEMENT_JOUR = prix_valides() + [
    {"$group": {
        "_id": {"code_departement": "$station.code_departement", "carburant": "$carburant"},
        "departement": {"$first": "$station.departement"},
        "region": {"$first": "$station.region"},
        "date_releve": {"$first": "$date_releve"},
        "nb_stations": {"$sum": 1},
        "valeurs": {"$push": "$valeur"},
        "prix_min": {"$min": "$valeur"},
        "prix_max": {"$max": "$valeur"}}},
    {"$match": {"nb_stations": {"$gte": 5}}},          # trop peu de stations : médiane peu fiable
    *QUARTILES_EXACTS,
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
SURCOUT_AUTOROUTE = prix_valides() + [
    {"$match": {"station.type_route": {"$in": ["R", "A"]}}},
    {"$group": {"_id": {"carburant": "$carburant", "type_route": "$station.type_route"},
                "date_releve": {"$first": "$date_releve"},
                "nb": {"$sum": 1},
                "valeurs": {"$push": "$valeur"}}},
    *QUARTILES_EXACTS,
    {"$group": {"_id": "$_id.carburant",                 # une ligne par carburant : route et autoroute côte à côte
                "date_releve": {"$first": "$date_releve"},
                "mediane_route": {"$max": {"$cond": [{"$eq": ["$_id.type_route", "R"]}, "$prix_median", None]}},
                "mediane_autoroute": {"$max": {"$cond": [{"$eq": ["$_id.type_route", "A"]}, "$prix_median", None]}},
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
# Chaque prix vendu et chaque rupture deviennent un « élément ». Une rupture déclarée temporaire
# depuis plus de 30 jours n'est plus une pénurie : la station a très probablement arrêté ce
# carburant sans le déclarer (même logique que les prix périmés). Le taux de rupture ne compte que
# les pénuries en cours, avec la formule de analyses.sql (requête 4-b) :
#   pénuries en cours / (pénuries en cours + prix publiés).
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
    {"$addFields": {"statut": {"$switch": {"branches": [
        {"case": {"$eq": ["$elements.genre", "prix"]}, "then": "prix"},
        {"case": {"$eq": ["$elements.genre", "definitive"]}, "then": "definitive"},
        {"case": {"$gt": ["$duree_jours", JOURS_PENURIE]}, "then": "abandon"}],
        "default": "penurie"}}}},                          # temporaire de 30 jours ou moins (ou date inconnue)
    {"$group": {
        "_id": "$elements.carburant",
        "date_releve": {"$first": "$date_releve"},
        "nb_prix_publies": {"$sum": {"$cond": [{"$eq": ["$statut", "prix"]}, 1, 0]}},
        "nb_penuries_en_cours": {"$sum": {"$cond": [{"$eq": ["$statut", "penurie"]}, 1, 0]}},
        "nb_abandons_probables": {"$sum": {"$cond": [{"$eq": ["$statut", "abandon"]}, 1, 0]}},
        "nb_ruptures_definitives": {"$sum": {"$cond": [{"$eq": ["$statut", "definitive"]}, 1, 0]}},
        "penurie_0_7_jours": {"$sum": {"$cond": [{"$and": [{"$eq": ["$statut", "penurie"]},
                                                           {"$ne": ["$duree_jours", None]},
                                                           {"$lte": ["$duree_jours", 7]}]}, 1, 0]}},
        "penurie_8_30_jours": {"$sum": {"$cond": [{"$and": [{"$eq": ["$statut", "penurie"]},
                                                            {"$gt": ["$duree_jours", 7]}]}, 1, 0]}},
        "penurie_date_inconnue": {"$sum": {"$cond": [{"$and": [{"$eq": ["$statut", "penurie"]},
                                                               {"$eq": ["$duree_jours", None]}]}, 1, 0]}},
        "abandon_1_12_mois": {"$sum": {"$cond": [{"$and": [{"$eq": ["$statut", "abandon"]},
                                                           {"$lte": ["$duree_jours", 365]}]}, 1, 0]}},
        "abandon_plus_d_un_an": {"$sum": {"$cond": [{"$and": [{"$eq": ["$statut", "abandon"]},
                                                              {"$gt": ["$duree_jours", 365]}]}, 1, 0]}},
        "duree_mediane_penurie_jours": {"$median": {
            "input": {"$cond": [{"$eq": ["$statut", "penurie"]}, "$duree_jours", None]},
            "method": "approximate"}}}},
    {"$addFields": {"taux_rupture_pct": {"$cond": [
        {"$gt": [{"$add": ["$nb_penuries_en_cours", "$nb_prix_publies"]}, 0]},
        {"$round": [{"$multiply": [{"$divide": ["$nb_penuries_en_cours",
                                                {"$add": ["$nb_penuries_en_cours", "$nb_prix_publies"]}]}, 100]}, 2]},
        None]}}},
    {"$project": {"_id": 0, "carburant": "$_id", "date_releve": 1, "taux_rupture_pct": 1,
                  "nb_prix_publies": 1, "nb_penuries_en_cours": 1, "penurie_0_7_jours": 1,
                  "penurie_8_30_jours": 1, "penurie_date_inconnue": 1, "duree_mediane_penurie_jours": 1,
                  "nb_abandons_probables": 1, "abandon_1_12_mois": 1, "abandon_plus_d_un_an": 1,
                  "nb_ruptures_definitives": 1}},
    {"$sort": {"taux_rupture_pct": -1}},
]

# 4. qui monte, qui baisse (7 jours)
# Source : la couche Gold (prix_departement_jour), historique + collectes quotidiennes.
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


def merge(collection, cles):
    """Étape $merge : ajoute les lignes nouvelles, remplace celles qui existent déjà (mêmes clés).
    Relancer ne crée donc aucun doublon. L'_id d'une ligne déjà présente est conservé.
    La collection doit avoir un index unique sur ces clés."""
    return {"$merge": {"into": collection, "on": cles,
                       "whenMatched": [{"$replaceWith": {"$mergeObjects": ["$$new", {"_id": "$_id"}]}}],
                       "whenNotMatched": "insert"}}


# 5. Gold du jour : les mêmes agrégats que PySpark (notebook 02, fonction agreger), calculés à
# partir de la collecte et ajoutés aux collections Gold avec $merge (chargement incrémental).
# Mêmes noms de champs, même arrondi à 4 décimales, mêmes quartiles exacts.
GOLD = {  # niveau -> (collection Gold, clés d'une ligne)
    "departement": ("prix_departement_jour", ["code_departement", "carburant", "jour"]),
    "national": ("prix_national_jour", ["carburant", "jour"]),
    "route": ("prix_route_jour", ["type_route", "carburant", "jour"]),
}


def gold_du_jour(niveau, jour=None, ecrire=True, avec_approx=False):
    collection, cles = GOLD[niveau]
    groupe = {"carburant": "$carburant"}
    filtre = []
    if niveau == "departement":
        groupe["code_departement"] = "$station.code_departement"
        filtre = [{"$match": {"station.code_departement": {"$ne": None}}}]
    elif niveau == "route":
        groupe["type_route"] = "$station.type_route"
        filtre = [{"$match": {"station.type_route": {"$in": ["R", "A"]}}}]
    accumulateurs = {
        "jour": {"$first": "$date_releve"},
        "nb_stations": {"$sum": 1},
        "valeurs": {"$push": "$valeur"},
        "prix_moyen": {"$avg": "$valeur"},
        "prix_min": {"$min": "$valeur"},
        "prix_max": {"$max": "$valeur"},
        "nb_stations_ayant_change": {"$sum": {"$cond": ["$change_ce_jour", 1, 0]}}}
    if avec_approx:                                    # pour le contrôle : la médiane approchée de MongoDB
        accumulateurs["prix_median_approx"] = {"$median": {"input": "$valeur", "method": "approximate"}}
    etapes = prix_valides(jour) + filtre + [
        {"$group": {"_id": groupe, **accumulateurs}},
        *QUARTILES_EXACTS,
        {"$project": {"_id": 0, **{k: f"$_id.{k}" for k in groupe}, "jour": 1, "nb_stations": 1,
                      "prix_median": {"$round": ["$prix_median", 4]},
                      "q1": {"$round": ["$q1", 4]}, "q3": {"$round": ["$q3", 4]},
                      "iqr": {"$round": [{"$subtract": ["$q3", "$q1"]}, 4]},
                      "prix_moyen": {"$round": ["$prix_moyen", 4]},
                      "prix_min": 1, "prix_max": 1, "nb_stations_ayant_change": 1,
                      **({"prix_median_approx": {"$round": ["$prix_median_approx", 4]}} if avec_approx else {}),
                      "source": {"$literal": "collecte"}, "calcule_le": "$$NOW"}},
    ]
    if ecrire:
        etapes.append(merge(collection, cles))
    return etapes


# nom -> (collection lue, pipeline, collection écrite avec --sauver, clés de l'historique)
# Clés None : la collection est remplacée chaque jour ($out), on garde la photo du jour.
# Clés données : la ligne du jour est ajoutée ($merge), on garde l'historique jour après jour.
PIPELINES = {
    "01_prix_departement_jour": ("releves_quotidiens", PRIX_DEPARTEMENT_JOUR, "ind_prix_departement_jour", None),
    "02_surcout_autoroute": ("releves_quotidiens", SURCOUT_AUTOROUTE, "ind_surcout_autoroute",
                             ["carburant", "date_releve"]),
    "03_ruptures": ("releves_quotidiens", RUPTURES, "ind_ruptures", ["carburant", "date_releve"]),
    "04_evolution_7_jours": ("prix_national_jour", EVOLUTION_7_JOURS, "ind_evolution_7_jours", None),
}

# Les pipelines du Gold du jour, sous leur forme « dernier jour collecté », pour Compass
PIPELINES_GOLD = {f"05_gold_{niveau}": ("releves_quotidiens", gold_du_jour(niveau), GOLD[niveau][0])
                  for niveau in GOLD}
