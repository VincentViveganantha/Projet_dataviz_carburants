"""Collecte européenne : Bulletin pétrolier de la Commission, pays de référence, Brent et euro/dollar.

    python scripts/collecte_europe.py --tout        # premier chargement : tout l'historique depuis 2005
    python scripts/collecte_europe.py               # chaque jour : les 8 dernières semaines et les 30 derniers jours
    python scripts/collecte_europe.py --fichier data/raw/europe/Weekly_Oil_Bulletin_Prices_History_maticni_4web.xlsx
    python scripts/collecte_europe.py --test        # télécharge et contrôle, sans rien écrire

Collections MongoDB (écriture en upsert : relancer ne crée aucun doublon) :
- prix_europe_hebdo   : une ligne par pays, carburant et semaine (prix TTC, HT, TVA, accises et autres taxes)
- consommation_europe : une ligne par pays, carburant et année
- pays                : les 27 pays (référentiel versionné referentiels/pays_europe.csv)
- marches_quotidiens  : Brent (dollars par baril, euros par litre) et euro/dollar, un document par jour
"""

import argparse
import csv
import logging
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))

from carburants.sources import bulletin_ue, marches  # noqa: E402

log = logging.getLogger("carburants.europe")
FICHIER_PAYS = RACINE / "referentiels" / "pays_europe.csv"


def lire_pays() -> list[dict]:
    pays = []
    with open(FICHIER_PAYS, encoding="utf-8") as f:
        for ligne in csv.DictReader(f):
            pays.append({
                "_id": ligne["code"], "nom": ligne["nom"],
                "voisin_france": ligne["voisin_france"] == "true",
                "taxe_carbone_eur_t_2026": float(ligne["taxe_carbone_eur_t_2026"]) if ligne["taxe_carbone_eur_t_2026"] else None,
                "taxe_carbone_depuis": int(ligne["taxe_carbone_depuis"]) if ligne["taxe_carbone_depuis"] else None,
                "raffineries_2025": int(ligne["raffineries_2025"]),
                "capacite_raffinage_mt_2025": float(ligne["capacite_raffinage_mt_2025"]),
            })
    return pays


def ecrire(db, collection: str, documents: list[dict], cles: list[str]) -> int:
    from pymongo import ASCENDING, UpdateOne

    if not documents:
        return 0
    if cles != ["_id"]:
        db[collection].create_index([(c, ASCENDING) for c in cles], unique=True)
    ops = [UpdateOne({c: d[c] for c in cles}, {"$set": {k: v for k, v in d.items() if k != "_id"}}, upsert=True)
           for d in documents]
    total = 0
    for i in range(0, len(ops), 5000):
        res = db[collection].bulk_write(ops[i:i + 5000], ordered=False)
        total += res.upserted_count + res.modified_count
    return total


def lire_marche(nom: str, fonction, depuis: date):
    """Une source de marché indisponible n'empêche pas d'écrire le Bulletin : on prévient et on continue."""
    try:
        return fonction(depuis)
    except Exception as erreur:  # noqa: BLE001
        log.warning("%s indisponible (%s) : on continue sans, il sera rattrapé à la prochaine collecte",
                    nom, erreur)
        return None


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tout", action="store_true", help="tout l'historique (premier chargement)")
    p.add_argument("--fichier", type=Path, help="classeur du Bulletin déjà téléchargé (sinon, téléchargé)")
    p.add_argument("--test", action="store_true", help="télécharge et contrôle, sans écrire dans MongoDB")
    args = p.parse_args()

    aujourdhui = datetime.now(timezone.utc).date()
    depuis_bulletin = None if args.tout else aujourdhui - timedelta(weeks=8)
    depuis_marches = date(2005, 1, 1) if args.tout else aujourdhui - timedelta(days=30)

    contenu = args.fichier.read_bytes() if args.fichier else bulletin_ue.telecharger()
    prix, conso, controle = bulletin_ue.transformer(contenu, depuis_bulletin)
    log.info("Bulletin : %(lignes)d prix, %(semaines)d semaines, %(pays)d pays, du %(premiere_semaine)s "
             "au %(derniere_semaine)s (sans prix HT : %(sans_prix_ht)d, sans TVA : %(sans_tva)d)", controle)
    if controle["pays"] < 27:
        log.warning("Seulement %d pays dans le Bulletin (27 attendus)", controle["pays"])

    serie_brent, source_brent = lire_marche("Brent", marches.brent, depuis_marches) or ({}, None)
    serie_change, source_change = lire_marche("euro/dollar", marches.eur_usd, depuis_marches) or ({}, None)
    log.info("Brent : %d jours (source : %s)", len(serie_brent), source_brent or "aucune")
    log.info("Euro/dollar : %d jours (source : %s)", len(serie_change), source_change or "aucune")
    serie = marches.combiner(serie_brent, serie_change, source_brent, source_change)
    avec_brent = [d for d in serie if "brent_eur_litre" in d]
    if avec_brent:
        dernier = avec_brent[-1]
        log.info("Marchés : %d jours ; dernier Brent le %s : %.2f $/baril, soit %.3f €/litre",
                 len(serie), dernier["jour"].date(), dernier["brent_usd_baril"], dernier["brent_eur_litre"])
    else:
        log.warning("Pas de Brent en euros par litre : il faut à la fois le Brent et l'euro/dollar")

    if args.test:
        log.info("Mode test : rien n'est écrit.")
        return 0

    from carburants.db import connexion
    db = connexion()
    log.info("pays : %d", ecrire(db, "pays", lire_pays(), ["_id"]))
    log.info("prix_europe_hebdo : %d lignes écrites ou mises à jour",
             ecrire(db, "prix_europe_hebdo", prix, ["pays", "carburant", "semaine"]))
    log.info("consommation_europe : %d", ecrire(db, "consommation_europe", conso, ["pays", "carburant", "annee"]))
    log.info("marches_quotidiens : %d", ecrire(db, "marches_quotidiens", serie, ["jour"]))
    return 0 if prix else 1


if __name__ == "__main__":
    sys.exit(main())
