"""Prépare les fichiers CSV du graphe Neo4j à partir de MongoDB (dernier jour collecté).

    python graphe_neo4j/preparer_graphe.py
    python graphe_neo4j/preparer_graphe.py --import-dir "C:\\...\\import"   # copie aussi les CSV pour LOAD CSV
    python graphe_neo4j/preparer_graphe.py --jour 2026-12-06

Fichiers écrits dans data/neo4j/ :
- departements.csv : code, nom, région (la dimension `departements` de MongoDB)
- stations.csv     : une ligne par station collectée ce jour-là, avec ses coordonnées et le
                     nombre de stations à moins de 5 km (contexte de concurrence)
- prix.csv         : une ligne par station et par carburant : prix du jour, date de mise à jour,
                     prix périmé ou non, écart à la médiane du département (en euros)
- voisins.csv      : pour chaque station, ses 5 voisines les plus proches à moins de 10 km

Mêmes règles que le reste du projet : prix valides entre 0,5 et 4 €/L, périmés au-delà de 30 jours
sans mise à jour (ils sont gardés dans le graphe, marqués périmés, et exclus des calculs).
"""

import argparse
import csv
import shutil
import sys
from datetime import date
from pathlib import Path
from statistics import median

import numpy as np

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))

from carburants.carte import code_departement, lire_donnees, lire_jour, preparer  # noqa: E402

NB_VOISINES = 5           # les 5 stations les plus proches...
RAYON_VOISINES_KM = 10    # ... à moins de 10 km
RAYON_CONCURRENCE_KM = 5  # pour compter les concurrentes proches
RAYON_TERRE_KM = 6371.0
DOSSIER = RACINE / "data" / "neo4j"


def distances_par_bloc(lat, lon, taille=500):
    """Distances (km) de chaque station à toutes les autres, par blocs pour tenir en mémoire.
    Les coordonnées deviennent des points sur une sphère : l'angle entre deux points donne la distance."""
    phi, lam = np.radians(lat), np.radians(lon)
    xyz = np.column_stack([np.cos(phi) * np.cos(lam), np.cos(phi) * np.sin(lam), np.sin(phi)])
    for debut in range(0, len(xyz), taille):
        cos_angle = np.clip(xyz[debut:debut + taille] @ xyz.T, -1.0, 1.0)
        km = RAYON_TERRE_KM * np.arccos(cos_angle)
        km[np.arange(len(km)), np.arange(debut, debut + len(km))] = np.inf   # pas soi-même
        yield debut, km


def voisines(lignes):
    """Pour chaque station : ses voisines (au plus 5, à moins de 10 km) et le nombre de stations à moins de 5 km."""
    lat = np.array([l["latitude"] for l in lignes], dtype=float)
    lon = np.array([l["longitude"] for l in lignes], dtype=float)
    paires, nb_proches = [], np.zeros(len(lignes), dtype=int)
    for debut, km in distances_par_bloc(lat, lon):
        nb_proches[debut:debut + len(km)] = (km <= RAYON_CONCURRENCE_KM).sum(axis=1)
        plus_proches = np.argpartition(km, NB_VOISINES, axis=1)[:, :NB_VOISINES]
        for i, colonnes in enumerate(plus_proches):
            for j in sorted(colonnes, key=lambda c: km[i, c]):
                if km[i, j] <= RAYON_VOISINES_KM:
                    paires.append((lignes[debut + i]["_id"], lignes[j]["_id"], round(float(km[i, j]), 3)))
    return paires, nb_proches


def ecrire_csv(nom, colonnes, lignes):
    chemin = DOSSIER / nom
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(colonnes)
        w.writerows(lignes)
    return chemin


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--jour", type=date.fromisoformat, help="AAAA-MM-JJ (défaut : dernier jour collecté)")
    p.add_argument("--import-dir", type=Path, help="dossier « import » de l'instance Neo4j : les CSV y sont copiés")
    args = p.parse_args()

    from carburants.db import connexion
    db = connexion()
    jour = lire_jour(db, args.jour)
    stations, releves = lire_donnees(db, jour)
    lignes = [l for l in preparer(stations, releves, jour) if l.get("code_departement")]
    for l in lignes:
        l["code_departement"] = code_departement(l["code_departement"])
    print(f"Collecte du {jour:%d/%m/%Y} : {len(lignes)} stations localisées")

    # Médiane du jour par département et par carburant (prix à jour seulement), pour l'écart de chaque station
    groupes = {}
    for l in lignes:
        for c, px in l["prix"].items():
            if not px["perime"]:
                groupes.setdefault((l["code_departement"], c), []).append(px["valeur"])
    medianes = {k: median(v) for k, v in groupes.items()}

    paires, nb_proches = voisines(lignes)
    DOSSIER.mkdir(parents=True, exist_ok=True)

    deps = {d["_id"]: d for d in db.departements.find()}
    fichiers = [
        ecrire_csv("departements.csv", ["code", "nom", "region"],
                   [[code, deps.get(code, {}).get("departement", code), deps.get(code, {}).get("region", "")]
                    for code in sorted({l["code_departement"] for l in lignes})]),
        ecrire_csv("stations.csv",
                   ["id", "latitude", "longitude", "adresse", "ville", "cp", "code_departement",
                    "autoroute", "automate_24_24", "nb_stations_5km"],
                   [[l["_id"], l["latitude"], l["longitude"], l.get("adresse") or "", l.get("ville") or "",
                     l.get("cp") or "", l["code_departement"], str(l.get("type_route") == "A").lower(),
                     str(bool(l.get("automate_24_24"))).lower(), int(n)]
                    for l, n in zip(lignes, nb_proches)]),
        ecrire_csv("prix.csv", ["station_id", "carburant", "prix", "maj", "perime", "ecart_mediane_dep"],
                   [[l["_id"], c, px["valeur"], px["maj"].isoformat() if px["maj"] else "",
                     str(px["perime"]).lower(),
                     "" if px["perime"] or (l["code_departement"], c) not in medianes
                     else round(px["valeur"] - medianes[(l["code_departement"], c)], 4)]
                    for l in lignes for c, px in l["prix"].items()]),
        ecrire_csv("voisins.csv", ["station_a", "station_b", "distance_km"], paires),
    ]

    isolees = int((nb_proches == 0).sum())
    print(f"{len(paires)} relations de voisinage ({NB_VOISINES} au plus par station, à moins de "
          f"{RAYON_VOISINES_KM} km) ; {isolees} stations sans concurrente à moins de {RAYON_CONCURRENCE_KM} km")
    for f in fichiers:
        print(f"  {f.name:<18} {sum(1 for _ in open(f, encoding='utf-8')) - 1:>6} lignes")
    if args.import_dir:
        for f in fichiers:
            shutil.copy(f, args.import_dir / f.name)
        print(f"CSV copiés dans {args.import_dir}")
    else:
        print(f"CSV dans {DOSSIER} : à copier dans le dossier « import » de l'instance Neo4j.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
