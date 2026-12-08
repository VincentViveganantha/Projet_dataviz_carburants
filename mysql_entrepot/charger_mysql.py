"""Charge l'entrepôt MySQL « carburants_dw » depuis MongoDB Atlas.

    python mysql_entrepot/charger_mysql.py --tout     # premier chargement : schéma, procédures, tout l'historique
    python mysql_entrepot/charger_mysql.py            # ensuite : les 21 derniers jours (ou semaines) seulement
    python mysql_entrepot/charger_mysql.py --schema   # recrée seulement le schéma, les procédures et les vues

Connexion MySQL lue dans le .env (jamais versionné) :
    MYSQL_HOST=localhost
    MYSQL_PORT=3306
    MYSQL_USER=root
    MYSQL_PASSWORD=...

Chaque ligne est écrite avec INSERT … ON DUPLICATE KEY UPDATE : relancer ne crée aucun doublon,
une ligne déjà présente est mise à jour. Chaque chargement est tracé dans la table journal_chargement.
"""

import argparse
import logging
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))

from carburants.config import CARBURANTS  # noqa: E402  (charge aussi le .env)

DOSSIER = Path(__file__).resolve().parent
BASE = "carburants_dw"
JOURS_RECHARGES = 21               # mode incrémental : on recharge les 3 dernières semaines
PAQUET = 2000                      # lignes par requête INSERT

log = logging.getLogger("carburants.mysql")

LIBELLES = {"gazole": "Gazole", "sp95": "SP95", "e85": "E85 (superéthanol)", "gplc": "GPLc",
            "e10": "SP95-E10", "sp98": "SP98"}
TYPES_ROUTE = {"A": "Autoroute", "R": "Route"}
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# Remboursement d'accise sur le Gazole professionnel en 2026 (€ par litre).
# None pour l'Italie : la règle (accise − 403,22 € / 1 000 L) est dans la fonction SQL fn_remboursement_pro.
# Les pays absents de ce tableau n'ont pas été étudiés : NULL dans la base.
REMBOURSEMENTS = {
    "FR": (0.1556, "15,56 € par hectolitre (2026, hors Corse)"),
    "BE": (0.1913, "191,30 € pour 1 000 L (diesel professionnel 2026)"),
    "ES": (0.0490, "49 € pour 1 000 L, plafond 50 000 L par véhicule et par an"),
    "IT": (None, "accise − 403,22 € pour 1 000 L (fonction fn_remboursement_pro)"),
    "DE": (0.0, "aucun"), "LU": (0.0, "aucun"), "NL": (0.0, "aucun"), "PT": (0.0, "aucun"),
}

COLONNES_PRIX_FRANCE = ["nb_stations", "prix_median", "q1", "q3", "iqr", "prix_moyen", "prix_min", "prix_max",
                        "nb_stations_ayant_change", "source"]


# ---------------------------------------------------------------- outils

def date_id(jour) -> int:
    return jour.year * 10000 + jour.month * 100 + jour.day


def en_date(valeur) -> date:
    return valeur.date() if isinstance(valeur, datetime) else valeur


def connexion_mysql(avec_base=True):
    import pymysql

    return pymysql.connect(host=os.getenv("MYSQL_HOST", "localhost"), port=int(os.getenv("MYSQL_PORT", "3306")),
                           user=os.getenv("MYSQL_USER", "root"), password=os.getenv("MYSQL_PASSWORD", ""),
                           database=BASE if avec_base else None, charset="utf8mb4", autocommit=False)


def instructions(texte: str):
    """Découpe un fichier SQL en instructions, en respectant DELIMITER (procédures et fonctions)."""
    separateur, tampon = ";", []
    for ligne in texte.splitlines():
        brute = ligne.strip()
        if brute.startswith("--") or not brute:
            continue                                   # commentaire ou ligne vide
        if brute.upper().startswith("DELIMITER"):
            separateur = brute.split()[1]
            continue
        tampon.append(ligne)
        if brute.endswith(separateur):
            instruction = "\n".join(tampon).rstrip()[: -len(separateur)].strip()
            tampon = []
            if instruction:
                yield instruction
    if "".join(tampon).strip():
        yield "\n".join(tampon).strip()


def executer_fichier(connexion, nom: str) -> int:
    n = 0
    with connexion.cursor() as cur:
        for instruction in instructions((DOSSIER / nom).read_text(encoding="utf-8")):
            cur.execute(instruction)
            n += 1
    connexion.commit()
    return n


def ecrire(connexion, table: str, colonnes: list[str], cles: list[str], lignes: list[tuple]) -> None:
    """INSERT … ON DUPLICATE KEY UPDATE par paquets : ajoute les lignes nouvelles, met à jour les autres."""
    if not lignes:
        return
    a_mettre_a_jour = [c for c in colonnes if c not in cles] or cles[:1]
    debut = f"INSERT INTO {table} ({', '.join(colonnes)}) VALUES "
    fin = " AS n ON DUPLICATE KEY UPDATE " + ", ".join(f"{c} = n.{c}" for c in a_mettre_a_jour)
    gabarit = "(" + ", ".join(["%s"] * len(colonnes)) + ")"
    with connexion.cursor() as cur:
        for i in range(0, len(lignes), PAQUET):
            valeurs = ", ".join(cur.mogrify(gabarit, ligne) for ligne in lignes[i:i + PAQUET])
            cur.execute(debut + valeurs + fin)
    connexion.commit()


def compter(connexion, table: str) -> int:
    with connexion.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        return cur.fetchone()[0]


def journaliser(connexion, table, mode, depuis, lues, duree):
    with connexion.cursor() as cur:
        cur.execute("INSERT INTO journal_chargement (table_cible, mode, depuis, lignes_lues, lignes_table, duree_s) "
                    "VALUES (%s, %s, %s, %s, %s, %s)", (table, mode, depuis, lues, compter(connexion, table), duree))
    connexion.commit()


# ---------------------------------------------------------------- évolutions du schéma

# Colonnes ajoutées après la création de la base : CREATE TABLE IF NOT EXISTS ne modifie pas une table
# existante, et MySQL ne connaît pas « ADD COLUMN IF NOT EXISTS ». On regarde donc information_schema.
COLONNES_AJOUTEES = {
    ("dim_departement", "latitude"): "DECIMAL(8, 5) NULL COMMENT 'station la plus proche du point médian des stations'",
    ("dim_departement", "longitude"): "DECIMAL(8, 5) NULL",
    ("dim_departement", "nb_stations_geo"): "SMALLINT NULL COMMENT 'stations ayant servi au calcul du point central'",
}


def migrer(cx) -> None:
    with cx.cursor() as cur:
        for (table, colonne), definition in COLONNES_AJOUTEES.items():
            cur.execute("SELECT COUNT(*) FROM information_schema.columns "
                        "WHERE table_schema = %s AND table_name = %s AND column_name = %s", (BASE, table, colonne))
            if cur.fetchone()[0] == 0:
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {colonne} {definition}")
                log.info("Colonne ajoutée : %s.%s", table, colonne)
    cx.commit()


# ---------------------------------------------------------------- dimensions

def code_departement(valeur) -> str:
    """« 1 » → « 01 », « 2a » → « 2A » : la même écriture que la collection departements."""
    v = str(valeur).strip().upper()
    return v.zfill(2) if v.isdigit() and len(v) < 2 else v


def points_centraux(mongo) -> dict:
    """Point de référence de chaque département, pour la carte de Power BI.

    On calcule le point médian des stations (médiane des latitudes et des longitudes : une station mal
    géolocalisée ne le déplace pas), puis on retient LA STATION LA PLUS PROCHE de ce point. Une vraie
    station du département est forcément dans le département, alors que le point médian d'un département
    en croissant peut tomber chez le voisin (celui des Hauts-de-Seine tombe dans le bois de Boulogne, à Paris).
    Sans ce point, Power BI devine le département d'après son nom (et place la Vienne à Vienna)."""
    from statistics import median

    coordonnees: dict[str, list] = {}
    for s in mongo.stations.find({"latitude": {"$ne": None}, "longitude": {"$ne": None},
                                  "code_departement": {"$ne": None}},
                                 {"latitude": 1, "longitude": 1, "code_departement": 1}):
        lat, lon = s["latitude"], s["longitude"]
        if 41 <= lat <= 52 and -5.5 <= lon <= 10:              # France métropolitaine, Corse comprise
            coordonnees.setdefault(code_departement(s["code_departement"]), []).append((lat, lon))

    points = {}
    for dep, pts in coordonnees.items():
        lat_m, lon_m = median(p[0] for p in pts), median(p[1] for p in pts)
        lat, lon = min(pts, key=lambda p: (p[0] - lat_m) ** 2 + ((p[1] - lon_m) * 0.7) ** 2)  # cos(46°) ≈ 0,7
        points[dep] = (round(lat, 5), round(lon, 5), len(pts))
    return points


def charger_dimensions(cx, mongo) -> set[str]:
    # Le calendrier va jusqu'à la fin de l'année suivante : il avance tout seul à chaque chargement,
    # et une ligne de fait trouve toujours sa date (sinon la clé étrangère la refuserait).
    debut, fin = date(2005, 1, 1), date(date.today().year + 1, 12, 31)
    jours = [debut + timedelta(days=i) for i in range((fin - debut).days + 1)]
    ecrire(cx, "dim_date",
           ["date_id", "jour", "annee", "trimestre", "mois", "nom_mois", "annee_iso", "semaine_iso",
            "lundi_semaine", "jour_semaine", "nom_jour", "est_weekend"],
           ["date_id"],
           [(date_id(j), j, j.year, (j.month - 1) // 3 + 1, j.month, MOIS[j.month - 1], j.isocalendar()[0],
             j.isocalendar()[1], j - timedelta(days=j.weekday()), j.isoweekday(), JOURS[j.weekday()],
             j.weekday() >= 5) for j in jours])

    ecrire(cx, "dim_carburant", ["carburant_id", "code", "libelle"], ["carburant_id"],
           [(i, code, LIBELLES[code]) for code, i in CARBURANTS.items()])
    ecrire(cx, "dim_type_route", ["type_route", "libelle"], ["type_route"], list(TYPES_ROUTE.items()))

    departements = list(mongo.departements.find())
    centres = points_centraux(mongo)
    ecrire(cx, "dim_departement",
           ["code_departement", "departement", "code_region", "region", "latitude", "longitude", "nb_stations_geo"],
           ["code_departement"],
           [(d["_id"], d.get("departement") or d["_id"], d.get("code_region"), d.get("region"),
             *centres.get(d["_id"], (None, None, None))) for d in departements])
    sans_point = sorted(d["_id"] for d in departements if d["_id"] not in centres)
    if sans_point:
        log.warning("Départements sans point central (aucune station géolocalisée) : %s", ", ".join(sans_point))

    pays = list(mongo.pays.find())
    ecrire(cx, "dim_pays",
           ["code_pays", "nom", "voisin_france", "taxe_carbone_eur_t_2026", "taxe_carbone_depuis",
            "raffineries_2025", "capacite_raffinage_mt_2025", "remboursement_pro_eur_l", "regle_remboursement"],
           ["code_pays"],
           [(p["_id"], p["nom"], bool(p.get("voisin_france")), p.get("taxe_carbone_eur_t_2026"),
             p.get("taxe_carbone_depuis"), p.get("raffineries_2025"), p.get("capacite_raffinage_mt_2025"),
             *REMBOURSEMENTS.get(p["_id"], (None, None))) for p in pays])
    log.info("Dimensions : %d jours, %d carburants, %d départements, %d pays",
             len(jours), len(CARBURANTS), len(departements), len(pays))
    return {d["_id"] for d in departements}


# ---------------------------------------------------------------- faits

def depuis_quand(cx, table: str, tout: bool):
    """Mode incrémental : on repart quelques jours avant la dernière date déjà chargée."""
    if tout:
        return None
    with cx.cursor() as cur:
        cur.execute(f"SELECT MAX(d.jour) FROM {table} f JOIN dim_date d ON d.date_id = f.date_id")
        dernier = cur.fetchone()[0]
    return None if dernier is None else dernier - timedelta(days=JOURS_RECHARGES)


def filtre_date(champ: str, depuis):
    return {} if depuis is None else {champ: {"$gte": datetime(depuis.year, depuis.month, depuis.day)}}


def charger_france(cx, mongo, tout: bool, departements_connus: set[str]) -> None:
    for collection, table, dimension in [("prix_departement_jour", "fait_prix_departement_jour", "code_departement"),
                                         ("prix_national_jour", "fait_prix_national_jour", None),
                                         ("prix_route_jour", "fait_prix_route_jour", "type_route")]:
        t0, depuis = time.time(), depuis_quand(cx, table, tout)
        docs = list(mongo[collection].find(filtre_date("jour", depuis), {"_id": 0}))
        docs = [d for d in docs if d.get("carburant") in CARBURANTS and d.get("prix_median") is not None]

        if dimension == "code_departement":           # un code absent du référentiel : on l'ajoute, signalé
            inconnus = {d["code_departement"] for d in docs} - departements_connus
            if inconnus:
                log.warning("Départements absents de la collection departements, ajoutés sans nom : %s",
                            ", ".join(sorted(inconnus)))
                ecrire(cx, "dim_departement", ["code_departement", "departement"], ["code_departement"],
                       [(c, c) for c in inconnus])
                departements_connus |= inconnus

        cles = ["date_id"] + ([dimension] if dimension else []) + ["carburant_id"]
        lignes = [(date_id(en_date(d["jour"])), *([d[dimension]] if dimension else []), CARBURANTS[d["carburant"]],
                   *[d.get(c) for c in COLONNES_PRIX_FRANCE[:-1]], d.get("source") or "historique")
                  for d in docs]
        ecrire(cx, table, cles + COLONNES_PRIX_FRANCE, cles, lignes)
        duree = round(time.time() - t0, 1)
        journaliser(cx, table, "complet" if depuis is None else "incrémental", depuis, len(lignes), duree)
        log.info("%-28s %8d lignes lues depuis %s (%.1f s)", table, len(lignes), depuis or "le début", duree)


def charger_europe(cx, mongo, tout: bool) -> None:
    t0, depuis = time.time(), depuis_quand(cx, "fait_prix_pays_semaine", tout)
    docs = [d for d in mongo.prix_europe_hebdo.find(filtre_date("semaine", depuis), {"_id": 0})
            if d.get("carburant") in CARBURANTS]
    colonnes = ["prix_ttc", "prix_ht", "taux_tva", "tva", "accises_et_autres", "part_taxes_pct"]
    ecrire(cx, "fait_prix_pays_semaine", ["date_id", "code_pays", "carburant_id"] + colonnes,
           ["date_id", "code_pays", "carburant_id"],
           [(date_id(en_date(d["semaine"])), d["pays"], CARBURANTS[d["carburant"]], *[d.get(c) for c in colonnes])
            for d in docs])
    journaliser(cx, "fait_prix_pays_semaine", "complet" if depuis is None else "incrémental", depuis, len(docs),
                round(time.time() - t0, 1))
    log.info("%-28s %8d lignes lues depuis %s", "fait_prix_pays_semaine", len(docs), depuis or "le début")

    t0, depuis = time.time(), depuis_quand(cx, "fait_marche_jour", tout)
    docs = list(mongo.marches_quotidiens.find(filtre_date("jour", depuis), {"_id": 0}))
    colonnes = ["brent_usd_baril", "eur_usd", "brent_eur_litre", "source_brent"]
    ecrire(cx, "fait_marche_jour", ["date_id"] + colonnes, ["date_id"],
           [(date_id(en_date(d["jour"])), *[d.get(c) for c in colonnes]) for d in docs])
    journaliser(cx, "fait_marche_jour", "complet" if depuis is None else "incrémental", depuis, len(docs),
                round(time.time() - t0, 1))
    log.info("%-28s %8d lignes lues depuis %s", "fait_marche_jour", len(docs), depuis or "le début")

    t0 = time.time()
    docs = [d for d in mongo.consommation_europe.find({}, {"_id": 0}) if d.get("carburant") in CARBURANTS]
    ecrire(cx, "fait_consommation_pays_annee", ["annee", "code_pays", "carburant_id", "consommation_kt"],
           ["annee", "code_pays", "carburant_id"],
           [(d["annee"], d["pays"], CARBURANTS[d["carburant"]], d["consommation_kt"]) for d in docs])
    journaliser(cx, "fait_consommation_pays_annee", "complet", None, len(docs), round(time.time() - t0, 1))
    log.info("%-28s %8d lignes lues", "fait_consommation_pays_annee", len(docs))


def controle(cx, mongo) -> None:
    """Comptages MongoDB face à MySQL : les deux doivent être égaux après un chargement complet.

    Côté MongoDB, on applique les mêmes filtres qu'au chargement (carburants suivis, médiane connue) :
    sinon un document volontairement écarté apparaîtrait à tort comme un « ÉCART »."""
    carburant_suivi = {"carburant": {"$in": list(CARBURANTS)}}
    prix_france = {**carburant_suivi, "prix_median": {"$ne": None}}
    paires = [("prix_departement_jour", "fait_prix_departement_jour", prix_france),
              ("prix_national_jour", "fait_prix_national_jour", prix_france),
              ("prix_route_jour", "fait_prix_route_jour", prix_france),
              ("prix_europe_hebdo", "fait_prix_pays_semaine", carburant_suivi),
              ("marches_quotidiens", "fait_marche_jour", {}),
              ("consommation_europe", "fait_consommation_pays_annee", carburant_suivi)]
    log.info("%-24s %10s %10s", "Contrôle", "MongoDB", "MySQL")
    for collection, table, filtre in paires:
        n_mongo, n_mysql = mongo[collection].count_documents(filtre), compter(cx, table)
        log.info("%-24s %10d %10d  %s", table[5:], n_mongo, n_mysql, "ok" if n_mongo == n_mysql else "ÉCART")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tout", action="store_true", help="recharge tout l'historique")
    parser.add_argument("--schema", action="store_true", help="recrée seulement le schéma, les procédures et les vues")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")

    cx = connexion_mysql(avec_base=False)
    log.info("Schéma : %d instructions", executer_fichier(cx, "01_schema.sql"))
    cx.close()
    cx = connexion_mysql()
    migrer(cx)
    log.info("Fonctions, procédures et vues : %d instructions", executer_fichier(cx, "02_procedures.sql"))
    if args.schema:
        return 0

    from carburants.db import connexion as connexion_mongo
    mongo = connexion_mongo()
    t0 = time.time()
    departements = charger_dimensions(cx, mongo)
    charger_france(cx, mongo, args.tout, departements)
    charger_europe(cx, mongo, args.tout)
    controle(cx, mongo)
    log.info("Chargement terminé en %.0f s", time.time() - t0)
    cx.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
