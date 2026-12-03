"""
Phase 1 - Audit qualité du flux instantané "Prix des carburants en France" (v2).

Objectif : objectiver la qualité de la source AVANT de concevoir le modèle et l'ETL.
Chaque contrôle produit un indicateur chiffré et alimente le rapport
`docs/audit/rapport_audit.csv` (une ligne = un contrôle).

Usage : python scripts/01_audit_qualite.py [data/raw/prix-carburants_20261030.csv]
"""
import json
import sys
from pathlib import Path

import pandas as pd

CARBURANTS = ["Gazole", "SP95", "SP98", "E10", "E85", "GPLc"]
SEUIL_FRAICHEUR_J = 30          # un prix non mis à jour depuis 30 j est jugé "périmé"
IQR_K = 3                       # outlier = hors [Q1 - 3*IQR ; Q3 + 3*IQR] par carburant


def charger(path: str) -> pd.DataFrame:
    # Source : séparateur ';', encodage UTF-8 avec BOM. Tout est lu en texte
    # pour ne perdre aucun zéro de tête (codes postaux, départements).
    return pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str)


def audit(df: pd.DataFrame) -> pd.DataFrame:
    res = []

    def ajout(domaine, controle, valeur, total, regle):
        res.append({"domaine": domaine, "controle": controle, "nb": int(valeur),
                    "total": int(total), "taux_%": round(100 * valeur / total, 1) if total else None,
                    "regle_de_traitement": regle})

    n = len(df)
    # Date de référence = mise à jour la plus récente du fichier (et non la date du jour),
    # pour que l'audit soit reproductible sur un fichier archivé.
    dates_maj = pd.concat([pd.to_datetime(df[f"Prix {c} mis à jour le"], utc=True, errors="coerce")
                           for c in CARBURANTS])
    ref = dates_maj.max()

    # 1. Unicité / doublons
    ajout("Unicité", "Identifiant station dupliqué", df["id"].duplicated().sum(), n, "Rejet (clé primaire)")
    ajout("Unicité", "Même adresse + code postal", df.duplicated(["Adresse", "Code postal"]).sum(), n,
          "Conservé, signalé (stations distinctes possibles : autoroute sens 1/2)")

    ajout("Complétude", "Station sans aucun prix publié", df["prix"].isna().sum(), n,
          "Station chargée dans DIM_STATION, aucune ligne dans FAIT_PRIX")

    # 2. Complétude par carburant
    for c in CARBURANTS:
        p = pd.to_numeric(df[f"Prix {c}"], errors="coerce")
        ajout("Complétude", f"Prix {c} absent", p.isna().sum(), n,
              "Normal si carburant non distribué : pas de ligne de fait")

    # 3. Fraîcheur et 4. Valeurs aberrantes
    for c in CARBURANTS:
        p = pd.to_numeric(df[f"Prix {c}"], errors="coerce")
        d = pd.to_datetime(df[f"Prix {c} mis à jour le"], utc=True, errors="coerce")
        renseigne = p.notna().sum()
        age = (ref - d).dt.days
        ajout("Fraîcheur", f"Prix {c} > {SEUIL_FRAICHEUR_J} j", (age > SEUIL_FRAICHEUR_J).sum(), renseigne,
              "Chargé avec flag EST_PERIME = 1, exclu des KPI de prix par défaut")
        # Seuils calculés PAR SEGMENT (R = route, A = autoroute) : les prix autoroute sont
        # structurellement plus chers (~ +9 c€ sur le Gazole) et seraient sinon faussement
        # détectés comme aberrants (64 des 94 "outliers" Gazole globaux sont des stations A).
        aberrant = pd.Series(False, index=df.index)
        for seg, g in p.groupby(df["pop"]):
            q1, q3 = g.quantile([.25, .75])
            bas, haut = q1 - IQR_K * (q3 - q1), q3 + IQR_K * (q3 - q1)
            aberrant |= (df["pop"] == seg) & ((p < bas) | (p > haut))
        ajout("Validité", f"Prix {c} aberrant (IQR x{IQR_K} par segment route/autoroute)", aberrant.sum(), renseigne,
              "Chargé avec flag EST_ABERRANT = 1, exclu des KPI, liste envoyée en rejet")

    # 5. Format / géographie
    ajout("Format", "Code postal ≠ 5 caractères", (df["Code postal"].str.len() != 5).sum(), n, "Rejet")
    lat = pd.to_numeric(df["latitude"], errors="coerce") / 100000
    lon = pd.to_numeric(df["longitude"], errors="coerce") / 100000
    hors_fr = ~lat.between(41, 51.2) | ~lon.between(-5.5, 9.7)
    ajout("Validité", "Coordonnées hors métropole (après division par 100 000)", hors_fr.sum(), n,
          "Coordonnées mises à NULL, station conservée")
    cp_dep = df["Code postal"].str[:2]
    incoh = (cp_dep != df["code_departement"]) & ~df["code_departement"].str.startswith("2")
    ajout("Cohérence", "Début du code postal ≠ code département", incoh.sum(), n,
          "Signalé (cas réels : communes limitrophes), le département de la source fait foi")

    # 6. Cohérence prix / disponibilité déclarée
    for c in CARBURANTS:
        p = pd.to_numeric(df[f"Prix {c}"], errors="coerce")
        dispo = df["Carburants disponibles"].fillna("").str.split(",").apply(lambda l: c in l)
        ajout("Cohérence", f"{c} déclaré disponible sans prix", (dispo & p.isna()).sum(), n, "Signalé")

    # 7. Champs semi-structurés
    ajout("Structure", "Champ 'prix' JSON non parsable", df["prix"].dropna().apply(_json_ko).sum(),
          df["prix"].notna().sum(), "Rejet de la ligne prix")
    ajout("Structure", "Services contenant 'Butane, Propane' (virgule interne)",
          df["Services proposés"].fillna("").str.contains("Butane, Propane", regex=False).sum(), n,
          "Remplacement par 'Butane/Propane' avant découpage")

    out = pd.DataFrame(res)
    out.attrs["date_reference"] = str(ref)
    return out


def _json_ko(s):
    try:
        json.loads(s)
        return False
    except ValueError:
        return True


def stats_prix(df: pd.DataFrame) -> pd.DataFrame:
    lignes = []
    for c in CARBURANTS:
        p = pd.to_numeric(df[f"Prix {c}"], errors="coerce").dropna()
        lignes.append({"carburant": c, "nb_stations": len(p), "min": p.min(), "q1": p.quantile(.25),
                       "mediane": p.median(), "moyenne": p.mean(), "q3": p.quantile(.75), "max": p.max()})
    return pd.DataFrame(lignes).round(3)


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "data/raw/prix-carburants_20261030.csv"
    df = charger(src)
    out_dir = Path("docs/audit")
    out_dir.mkdir(parents=True, exist_ok=True)
    rapport = audit(df)
    rapport.to_csv(out_dir / "rapport_audit.csv", sep=";", index=False, encoding="utf-8-sig")
    stats_prix(df).to_csv(out_dir / "stats_prix.csv", sep=";", index=False, encoding="utf-8-sig")
    print(f"{len(df)} stations, {df.shape[1]} colonnes, référence {rapport.attrs['date_reference']}")
    print(rapport.to_string(index=False))
    print(stats_prix(df).to_string(index=False))
