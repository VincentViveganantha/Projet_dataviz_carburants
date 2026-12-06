"""Allège la collection Gold prix_departement_jour (à lancer une fois).

Chaque ligne y répétait le nom du département, son code région et le nom de sa région :
400 000 fois les mêmes textes. Comme dans un modèle en étoile, ces noms partent dans une petite
collection de dimension, « departements » (une ligne par département), et les lignes de faits
ne gardent que le code_departement, qui sert de clé.

Le notebook 02 fait désormais la même chose à chaque exécution.

    python scripts/alleger_departements.py --test   # mesure seulement
    python scripts/alleger_departements.py
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from carburants.db import connexion  # noqa: E402

CHAMPS_NOMS = ["departement", "code_region", "region"]


def taille_mo(db, collection=None):
    stats = db.command("collStats", collection) if collection else db.command("dbStats")
    return round(stats.get("size", stats.get("dataSize", 0)) / 1e6, 1)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--test", action="store_true", help="mesure sans rien modifier")
    args = p.parse_args()

    db = connexion()
    a_alleger = db.prix_departement_jour.count_documents({"departement": {"$exists": True}})
    print(f"prix_departement_jour : {taille_mo(db, 'prix_departement_jour')} Mo, "
          f"{a_alleger:,} lignes avec les noms | base : {taille_mo(db)} Mo")
    if args.test or not a_alleger:
        return 0

    dims = list(db.prix_departement_jour.aggregate([
        {"$match": {"departement": {"$exists": True}}},
        {"$group": {"_id": "$code_departement", **{c: {"$first": f"${c}"} for c in CHAMPS_NOMS}}},
        {"$sort": {"_id": 1}}]))
    for d in dims:
        db.departements.replace_one({"_id": d["_id"]}, d, upsert=True)
    print(f"departements : {db.departements.count_documents({})} départements")

    res = db.prix_departement_jour.update_many({"departement": {"$exists": True}},
                                               {"$unset": {c: "" for c in CHAMPS_NOMS}})
    print(f"Lignes allégées : {res.modified_count:,}")
    print(f"prix_departement_jour : {taille_mo(db, 'prix_departement_jour')} Mo | base : {taille_mo(db)} Mo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
