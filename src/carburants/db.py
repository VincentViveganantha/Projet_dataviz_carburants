"""Écriture dans MongoDB. Toutes les écritures sont des upserts : relancer ne crée aucun doublon.

Collections :
- stations           : référentiel, 1 document par station (mis à jour s'il change)
- releves_quotidiens : 1 document par station et par jour (prix + ruptures)
- journal_collectes  : trace de chaque exécution (volumes, contrôles, taille de la base)
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from .config import MONGO_DB, MONGO_URI


def _en_datetime(valeur):
    """MongoDB ne stocke pas de date sans heure : un jour devient minuit UTC."""
    if isinstance(valeur, date) and not isinstance(valeur, datetime):
        return datetime(valeur.year, valeur.month, valeur.day, tzinfo=timezone.utc)
    return valeur


def connexion():
    from pymongo import MongoClient

    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=15000, appname="carburants")
    client.admin.command("ping")             # échoue tout de suite si Atlas est injoignable
    return client[MONGO_DB]


def creer_index(db) -> None:
    from pymongo import ASCENDING

    db.releves_quotidiens.create_index([("station_id", ASCENDING), ("date_releve", ASCENDING)],
                                       unique=True, name="uniq_station_jour")
    db.releves_quotidiens.create_index("date_releve")
    db.stations.create_index("code_departement")


def ecrire_stations(db, stations: list[dict], vu_le: datetime) -> dict:
    from pymongo import UpdateOne

    ops = [UpdateOne({"_id": s["_id"]},
                     {"$set": {**{k: v for k, v in s.items() if k != "_id"}, "derniere_vue": vu_le},
                      "$setOnInsert": {"premiere_vue": vu_le}},     # écrit seulement à la création
                     upsert=True) for s in stations]
    if not ops:
        return {"nouvelles": 0, "modifiees": 0}
    res = db.stations.bulk_write(ops, ordered=False)
    return {"nouvelles": res.upserted_count, "modifiees": res.modified_count}


def ecrire_releves(db, releves: list[dict]) -> dict:
    from pymongo import UpdateOne

    ops = []
    for r in releves:
        cle = {"station_id": r["station_id"], "date_releve": _en_datetime(r["date_releve"])}
        champs = {k: v for k, v in r.items() if k not in cle}
        ops.append(UpdateOne(cle, {"$set": champs}, upsert=True))
    if not ops:
        return {"nouveaux": 0, "remplaces": 0}
    res = db.releves_quotidiens.bulk_write(ops, ordered=False)
    return {"nouveaux": res.upserted_count, "remplaces": res.modified_count}


def taille_base_mo(db) -> float:
    """Taille des données de la base, pour surveiller le plafond de 512 Mo d'Atlas gratuit."""
    return round(db.command("dbStats")["dataSize"] / 1e6, 1)


def journaliser(db, rapport: dict) -> None:
    db.journal_collectes.insert_one({**rapport, "termine_le": datetime.now(timezone.utc)})
