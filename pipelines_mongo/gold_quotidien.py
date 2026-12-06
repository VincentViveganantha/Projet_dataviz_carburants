"""Ajoute chaque jour la collecte à la couche Gold (pipelines 05, $merge).

Le Gold de l'historique (PySpark, notebook 02) s'arrête au dernier jour du fichier annuel.
Ce script calcule les mêmes agrégats à partir des relevés collectés après ce jour, et les ajoute
aux collections prix_departement_jour, prix_national_jour et prix_route_jour.
Les lignes de l'historique ne sont jamais touchées. Relancer ne crée aucun doublon.

    python pipelines_mongo/gold_quotidien.py               # jours manquants + dernier jour (rattrapage compris)
    python pipelines_mongo/gold_quotidien.py --tout        # recalcule tous les jours collectés
    python pipelines_mongo/gold_quotidien.py --jour 2026-12-05
"""

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipelines import GOLD, gold_du_jour  # noqa: E402


def minuit(d: date) -> datetime:
    """Les jours sont rangés dans MongoDB à minuit UTC (date sans heure)."""
    return datetime(d.year, d.month, d.day)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--jour", type=date.fromisoformat, help="un seul jour (AAAA-MM-JJ)")
    p.add_argument("--tout", action="store_true", help="recalcule tous les jours collectés après l'historique")
    args = p.parse_args()

    from carburants.db import connexion
    db = connexion()

    # Le dernier jour de l'historique : au-delà, le Gold vient de la collecte
    hist = db.prix_national_jour.find_one({"source": {"$ne": "collecte"}}, {"jour": 1}, sort=[("jour", -1)])
    fin_historique = hist["jour"] if hist else datetime(1970, 1, 1)
    jours_collectes = sorted(d for d in db.releves_quotidiens.distinct("date_releve") if d > fin_historique)
    deja_faits = set(db.prix_national_jour.distinct("jour", {"source": "collecte"}))
    print(f"Historique jusqu'au {fin_historique:%d/%m/%Y} ; jours collectés après : {len(jours_collectes)}")

    if args.jour:
        if minuit(args.jour) <= fin_historique:
            print("Ce jour fait partie de l'historique (PySpark) : il n'est pas recalculé.")
            return 1
        a_traiter = [minuit(args.jour)]
    elif args.tout:
        a_traiter = jours_collectes
    else:   # les jours jamais calculés, et toujours le dernier (la collecte du jour a pu être relancée)
        a_traiter = sorted({d for d in jours_collectes if d not in deja_faits} | set(jours_collectes[-1:]))

    if not a_traiter:
        print("Rien à calculer.")
        return 0

    for jour in a_traiter:
        bilan = []
        for niveau, (collection, _) in GOLD.items():
            list(db.releves_quotidiens.aggregate(gold_du_jour(niveau, jour), allowDiskUse=True))
            n = db[collection].count_documents({"jour": jour, "source": "collecte"})
            bilan.append(f"{collection} {n:>4}")
        print(f"{jour:%d/%m/%Y} : " + " | ".join(bilan))

    print(f"Gold à jour jusqu'au {max(a_traiter):%d/%m/%Y}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
