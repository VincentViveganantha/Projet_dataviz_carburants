"""Exécute les pipelines de l'étape 2b sur MongoDB Atlas, et les exporte pour Compass.

    python pipelines_mongo/executer_pipelines.py                     # les 4 pipelines, résultats affichés + CSV
    python pipelines_mongo/executer_pipelines.py 02_surcout_autoroute  # un seul pipeline
    python pipelines_mongo/executer_pipelines.py --sauver            # + écrit les collections ind_*
    python pipelines_mongo/executer_pipelines.py --exporter-json     # écrit compass/*.json, sans base

Avec --sauver :
- ind_prix_departement_jour et ind_evolution_7_jours sont remplacées ($out) : la photo du jour ;
- ind_surcout_autoroute et ind_ruptures reçoivent la ligne du jour ($merge) : on garde l'historique.
GitHub Actions lance --sauver chaque jour, après la collecte et le Gold du jour.
"""

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipelines import PIPELINES, PIPELINES_GOLD, merge  # noqa: E402

DOSSIER_CSV = RACINE / "data" / "resultats"
DOSSIER_COMPASS = Path(__file__).resolve().parent / "compass"


def aplatir(doc, prefixe=""):
    """{"a": {"b": 1}} -> {"a.b": 1} ; les listes deviennent du JSON ; les dates, du texte ISO."""
    ligne = {}
    for cle, valeur in doc.items():
        nom = f"{prefixe}{cle}"
        if isinstance(valeur, dict):
            ligne.update(aplatir(valeur, nom + "."))
        elif isinstance(valeur, list):
            ligne[nom] = json.dumps(valeur, ensure_ascii=False, default=str)
        elif isinstance(valeur, datetime):
            ligne[nom] = valeur.date().isoformat() if valeur.hour == valeur.minute == 0 else valeur.isoformat()
        else:
            ligne[nom] = valeur
    return ligne


def afficher(nom, resultats, n=12):
    print(f"\n=== {nom} : {len(resultats)} lignes ===")
    lignes = [aplatir(d) for d in resultats[:n]]
    if not lignes:
        print("(aucun résultat)")
        return
    colonnes = list(lignes[0])
    largeurs = {c: max(len(c), *(len(str(l.get(c, ""))) for l in lignes)) for c in colonnes}
    print("  ".join(c.ljust(largeurs[c]) for c in colonnes))
    for l in lignes:
        print("  ".join(str(l.get(c, "")).ljust(largeurs[c]) for c in colonnes))
    if len(resultats) > n:
        print(f"... ({len(resultats) - n} lignes de plus dans le CSV)")


def ecrire_csv(nom, resultats):
    if not resultats:
        return
    DOSSIER_CSV.mkdir(parents=True, exist_ok=True)
    lignes = [aplatir(d) for d in resultats]
    colonnes = list(dict.fromkeys(c for l in lignes for c in l))
    chemin = DOSSIER_CSV / f"{nom}.csv"
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:        # utf-8-sig : accents lisibles dans Excel
        w = csv.DictWriter(f, fieldnames=colonnes, delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    print(f"CSV : {chemin}")


def exporter_json():
    DOSSIER_COMPASS.mkdir(exist_ok=True)
    tous = {nom: (collection, pipeline) for nom, (collection, pipeline, *_) in PIPELINES.items()}
    tous.update({nom: (collection, pipeline) for nom, (collection, pipeline, _) in PIPELINES_GOLD.items()})
    for nom, (collection, pipeline) in tous.items():
        chemin = DOSSIER_COMPASS / f"{nom}.json"
        chemin.write_text(json.dumps(pipeline, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{chemin.name:<32} à coller dans Compass, collection « {collection} »")
    print("Les pipelines 05_gold_* se terminent par $merge : dans Compass, « Run » écrit dans le Gold.")


def main():
    p = argparse.ArgumentParser(description="Pipelines MongoDB de l'étape 2b")
    p.add_argument("noms", nargs="*", choices=[[], *PIPELINES], default=[],
                   help="pipelines à lancer (par défaut : tous)")
    p.add_argument("--sauver", action="store_true", help="écrit le résultat dans les collections ind_*")
    p.add_argument("--exporter-json", action="store_true", help="écrit compass/*.json et s'arrête")
    args = p.parse_args()

    if args.exporter_json:
        exporter_json()
        return 0

    from carburants.db import connexion
    db = connexion()
    from pymongo import ASCENDING

    # Migration : les lignes de ind_ruptures écrites avant la règle des 30 jours n'ont pas le même schéma
    if args.sauver:
        db.ind_ruptures.delete_many({"nb_penuries_en_cours": {"$exists": False}})

    for nom in args.noms or PIPELINES:
        collection, pipeline, cible, cles = PIPELINES[nom]
        if args.sauver and cles is None:            # photo du jour : la collection est remplacée
            list(db[collection].aggregate(pipeline + [{"$out": cible}], allowDiskUse=True))
            resultats = list(db[cible].find({}, {"_id": 0}))
            print(f"\n{nom} -> collection {cible} remplacée")
        elif args.sauver:                           # historique : la ligne du jour est ajoutée
            db[cible].create_index([(c, ASCENDING) for c in cles], unique=True)
            list(db[collection].aggregate(pipeline + [merge(cible, cles)], allowDiskUse=True))
            plus_recent = db[cible].find_one(sort=[("date_releve", -1)])
            resultats = [] if plus_recent is None else list(
                db[cible].find({"date_releve": plus_recent["date_releve"]}, {"_id": 0}).sort("carburant", ASCENDING))
            print(f"\n{nom} -> lignes du jour ajoutées à {cible} "
                  f"({db[cible].count_documents({})} lignes d'historique)")
        else:
            resultats = list(db[collection].aggregate(pipeline, allowDiskUse=True))
        afficher(nom, resultats)
        ecrire_csv(nom, resultats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
