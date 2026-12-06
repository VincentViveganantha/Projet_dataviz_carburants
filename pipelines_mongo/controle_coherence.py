"""Contrôle de cohérence : MongoDB (pipelines du Gold du jour) contre PySpark (Gold de l'historique).

Les deux calculent le prix médian du jour. On les compare sur le seul jour présent dans les deux
sources : le dernier jour de l'historique (03/12/2026), qui a aussi été collecté.
Rien n'est écrit dans les collections Gold : le pipeline est lancé sans son étape $merge.

    python pipelines_mongo/controle_coherence.py
    python pipelines_mongo/controle_coherence.py --jour 2026-12-03

Deux écarts sont mesurés :
1. médiane MongoDB exacte contre médiane PySpark. Petits écarts attendus : la collecte du 03/12 a eu
   lieu à 18 h 25, alors que l'historique garde le dernier prix publié dans la journée ;
2. médiane MongoDB approchée ($median) contre médiane exacte, sur les mêmes données :
   c'est la raison pour laquelle le Gold du jour calcule la médiane exacte.
"""

import argparse
import csv
import sys
from datetime import date, datetime
from pathlib import Path
from statistics import median

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipelines import GOLD, gold_du_jour  # noqa: E402

TOLERANCE = 0.0001          # en euros : en dessous, deux médianes sont considérées identiques
NOMS = {"departement": "par département", "national": "national", "route": "par type de route"}


def resume_ecarts(ecarts):
    a = [abs(e) for e in ecarts]
    if not a:
        return "aucune paire"
    identiques = sum(x <= TOLERANCE for x in a)
    return (f"{identiques}/{len(a)} identiques ({identiques / len(a):.1%}) · "
            f"écart médian {median(a) * 100:.2f} ct · écart max {max(a) * 100:.2f} ct")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--jour", type=date.fromisoformat, help="AAAA-MM-JJ (défaut : dernier jour de l'historique)")
    args = p.parse_args()

    from carburants.db import connexion
    db = connexion()
    if args.jour:
        jour = datetime(args.jour.year, args.jour.month, args.jour.day)
    else:
        hist = db.prix_national_jour.find_one({"source": {"$ne": "collecte"}}, {"jour": 1}, sort=[("jour", -1)])
        jour = hist["jour"]
    if not db.releves_quotidiens.count_documents({"date_releve": jour}, limit=1):
        print(f"Aucune collecte le {jour:%d/%m/%Y} : comparaison impossible.")
        return 1
    print(f"Comparaison MongoDB / PySpark pour le {jour:%d/%m/%Y}\n")

    lignes_csv = []
    for niveau, (collection, cles) in GOLD.items():
        cles_sans_jour = [c for c in cles if c != "jour"]
        calcul = list(db.releves_quotidiens.aggregate(
            gold_du_jour(niveau, jour, ecrire=False, avec_approx=True), allowDiskUse=True))
        reference = {tuple(d.get(c) for c in cles_sans_jour): d
                     for d in db[collection].find({"jour": jour, "source": {"$ne": "collecte"}})}
        ecarts_pyspark, ecarts_approx, ecarts_stations = [], [], []
        for d in calcul:
            cle = tuple(d.get(c) for c in cles_sans_jour)
            ref = reference.get(cle)
            ecarts_approx.append(d["prix_median_approx"] - d["prix_median"])
            if ref is None:
                continue
            ecarts_pyspark.append(d["prix_median"] - ref["prix_median"])
            ecarts_stations.append(d["nb_stations"] - ref["nb_stations"])
            lignes_csv.append({"niveau": niveau, **dict(zip(cles_sans_jour, cle)),
                               "nb_stations_mongodb": d["nb_stations"], "nb_stations_pyspark": ref["nb_stations"],
                               "mediane_mongodb_exacte": d["prix_median"], "mediane_pyspark": ref["prix_median"],
                               "mediane_mongodb_approchee": d["prix_median_approx"],
                               "ecart_exacte_pyspark": round(d["prix_median"] - ref["prix_median"], 4),
                               "ecart_approchee_exacte": round(d["prix_median_approx"] - d["prix_median"], 4)})
        print(f"--- {NOMS[niveau]} : {len(calcul)} lignes MongoDB, {len(reference)} lignes PySpark, "
              f"{len(ecarts_pyspark)} en commun")
        print(f"  médiane exacte MongoDB  vs PySpark       : {resume_ecarts(ecarts_pyspark)}")
        print(f"  médiane approchée       vs exacte MongoDB : {resume_ecarts(ecarts_approx)}")
        if ecarts_stations:
            print(f"  nombre de stations : écart médian {median(ecarts_stations):+.0f}, "
                  f"de {min(ecarts_stations):+d} à {max(ecarts_stations):+d}")

    if lignes_csv:
        dossier = RACINE / "data" / "resultats"
        dossier.mkdir(parents=True, exist_ok=True)
        chemin = dossier / "controle_mongodb_pyspark.csv"
        colonnes = list(dict.fromkeys(c for l in lignes_csv for c in l))
        with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=colonnes, delimiter=";")
            w.writeheader()
            w.writerows(lignes_csv)
        print(f"\nDétail ligne par ligne : {chemin}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
