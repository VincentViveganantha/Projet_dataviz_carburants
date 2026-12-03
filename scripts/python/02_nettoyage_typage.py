"""
Étape 2 - Import / ETL : nettoyage et typage du relevé avant chargement dans MySQL.

Entrée  : data/raw/prix-carburants_20261030.csv  (47 colonnes, champs JSON et listes)
Sortie  : data/clean/*.csv  -> un fichier par table MySQL, prêts pour l'Import Wizard de Navicat
          (UTF-8, séparateur ';', ligne d'en-tête, décimales avec '.', dates 'AAAA-MM-JJ HH:MM:SS',
           valeur absente = champ vide -> cocher "Empty string as NULL" dans Navicat)

Pourquoi un script plutôt que des retouches manuelles : chaque transformation est écrite,
commentée et rejouable. Le résultat est identique à chaque exécution (traçabilité).

Usage : python scripts/02_nettoyage_typage.py [chemin_du_csv_brut]
"""
import csv
import json
import sys
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
SRC_DEFAUT = RACINE / "data" / "raw" / "prix-carburants_20261030.csv"
SORTIE = RACINE / "data" / "clean"

# Référentiel carburants : identifiants repris de la source (champ @id du JSON "prix").
CARBURANTS = [
    # id, code, libellé, famille
    (1, "Gazole", "Gazole (B7)", "Diesel"),
    (2, "SP95", "Sans-plomb 95 (E5)", "Essence"),
    (3, "E85", "Superéthanol E85", "Superéthanol"),
    (4, "GPLc", "GPL carburant", "GPL"),
    (5, "E10", "Sans-plomb 95-E10", "Essence"),
    (6, "SP98", "Sans-plomb 98", "Essence"),
]
ID_CARBURANT = {code: i for i, code, _, _ in CARBURANTS}

SEUIL_PERIME_J = 30   # règle qualité définie en phase 1 (audit)
IQR_K = 3             # seuil des valeurs aberrantes, calculé par carburant ET par segment route/autoroute
DATE_MIN_VALIDE = pd.Timestamp("2000-01-01")


def lire_brut(path):
    # Tout en texte : on type nous-mêmes, colonne par colonne (évite la perte des zéros
    # de tête des codes postaux / départements et les conversions implicites).
    return pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str)


def to_datetime(serie):
    # La source publie "2026-10-30T17:00:13+00:00" ; on garde l'heure telle que publiée,
    # sans fuseau (type DATETIME de MySQL). Les dates antérieures à 2000 sont des erreurs
    # de saisie (ex. "0216-03-02") : remplacées par NULL.
    s = serie.str.slice(0, 19).str.replace("T", " ", regex=False)
    d = pd.to_datetime(s, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    return d.where(d >= DATE_MIN_VALIDE)


def json_liste(valeur):
    # Les champs JSON valent tantôt un objet, tantôt une liste d'objets : on normalise en liste.
    if pd.isna(valeur):
        return []
    j = json.loads(valeur)
    return j if isinstance(j, list) else [j]


def construire_tables(df):
    t = {}
    anomalies = []

    # ---------- Géographie (3NF : région -> département -> station) ----------
    # 4 stations n'ont ni ville ni département : le département est déduit du code postal
    # (2 premiers caractères, hors Corse) et la région du référentiel construit ci-dessous.
    manque = df["code_departement"].isna()
    df.loc[manque, "code_departement"] = df.loc[manque, "Code postal"].str[:2]
    for sid in df.loc[manque, "id"]:
        anomalies.append((sid, None, "GEO_DEDUITE", "Département déduit du code postal, ville inconnue"))

    dep = (df.dropna(subset=["Département"])
             .drop_duplicates("code_departement")[["code_departement", "Département", "code_region"]]
             .rename(columns={"Département": "nom_departement"}))
    reg = (df.dropna(subset=["Région"]).drop_duplicates("code_region")[["code_region", "Région"]]
             .rename(columns={"Région": "nom_region"}))
    t["region"] = reg.sort_values("code_region")
    t["departement"] = dep.sort_values("code_departement")

    # ---------- Station ----------
    st = pd.DataFrame({
        "id_station": df["id"].astype("int64"),
        "adresse": df["Adresse"].str.strip(),
        "code_postal": df["Code postal"],
        "ville": df["Ville"].str.strip(),
        "code_departement": df["code_departement"],
        "type_route": df["pop"],                                    # R = route, A = autoroute
        "latitude": (pd.to_numeric(df["latitude"]) / 100000).round(6),   # source x 100 000
        "longitude": (pd.to_numeric(df["longitude"]) / 100000).round(6),
        "automate_24_24": (df["Automate 24-24 (oui/non)"] == "Oui").astype(int),
    })
    t["station"] = st

    # ---------- Carburant ----------
    t["carburant"] = pd.DataFrame(CARBURANTS, columns=["id_carburant", "code_carburant",
                                                       "libelle_carburant", "famille"])

    # ---------- Prix : dépivotage des 6 colonnes "Prix X" -> 1 ligne par station x carburant ----------
    blocs = []
    for _, code, _, _ in CARBURANTS:
        b = pd.DataFrame({
            "id_station": st["id_station"],
            "id_carburant": ID_CARBURANT[code],
            "prix_litre": pd.to_numeric(df[f"Prix {code}"], errors="coerce"),
            "date_maj": to_datetime(df[f"Prix {code} mis à jour le"]),
            "type_route": df["pop"],
        })
        blocs.append(b.dropna(subset=["prix_litre"]))
    px = pd.concat(blocs, ignore_index=True)

    date_ref = px["date_maj"].max()             # date du relevé = mise à jour la plus récente
    px["anciennete_jours"] = (date_ref - px["date_maj"]).dt.days
    px["est_perime"] = (px["anciennete_jours"] > SEUIL_PERIME_J).astype(int)

    # Valeurs aberrantes : IQR x 3 par carburant ET par segment (les prix autoroute sont
    # structurellement plus chers ; un seuil national les marquerait à tort comme erreurs).
    px["est_aberrant"] = 0
    for (_, _), g in px.groupby(["id_carburant", "type_route"]):
        q1, q3 = g["prix_litre"].quantile([.25, .75])
        bas, haut = q1 - IQR_K * (q3 - q1), q3 + IQR_K * (q3 - q1)
        px.loc[g.index, "est_aberrant"] = ((g["prix_litre"] < bas) | (g["prix_litre"] > haut)).astype(int)
    for r in px[px["est_aberrant"] == 1].itertuples():
        anomalies.append((r.id_station, r.id_carburant, "PRIX_ABERRANT", f"{r.prix_litre:.3f} EUR/L"))
    t["prix"] = px.drop(columns="type_route")

    # ---------- Ruptures (champ JSON "rupture") ----------
    lignes = []
    for sid, val in zip(st["id_station"], df["rupture"]):
        for r in json_liste(val):
            lignes.append({"id_station": sid, "id_carburant": int(r["@id"]),
                           "type_rupture": r["@type"] or "non_renseigne",
                           "date_debut": r["@debut"]})
    ru = pd.DataFrame(lignes)
    ru["date_debut"] = to_datetime(ru["date_debut"])
    nb_dates_ko = ru["date_debut"].isna().sum()
    # 290 doublons station x carburant : on garde la rupture la plus récente (clé primaire unique).
    ru = (ru.sort_values("date_debut", na_position="first")
            .drop_duplicates(["id_station", "id_carburant"], keep="last"))
    ru["duree_jours"] = (date_ref - ru["date_debut"]).dt.days.clip(lower=0)
    t["rupture"] = ru.sort_values(["id_station", "id_carburant"])

    # ---------- Services (relation plusieurs-à-plusieurs -> table de liaison) ----------
    # Lecture du JSON "services" plutôt que de la colonne texte : la colonne texte sépare par
    # des virgules alors que "Vente de gaz domestique (Butane, Propane)" en contient une.
    liens = []
    for sid, val in zip(st["id_station"], df["services"]):
        if pd.isna(val):
            continue
        s = json.loads(val)["service"]
        for nom in ([s] if isinstance(s, str) else s):
            liens.append((sid, nom.strip()))
    liens = pd.DataFrame(liens, columns=["id_station", "libelle_service"]).drop_duplicates()
    sv = pd.DataFrame({"libelle_service": sorted(liens["libelle_service"].unique())})
    sv.insert(0, "id_service", range(1, len(sv) + 1))
    t["service"] = sv
    t["station_service"] = liens.merge(sv, on="libelle_service")[["id_station", "id_service"]] \
                                .sort_values(["id_station", "id_service"])

    # ---------- Métadonnées du relevé (lignage) ----------
    t["releve"] = pd.DataFrame([{
        "id_releve": 1, "fichier_source": None, "date_releve": date_ref,
        "nb_stations": len(st), "nb_prix": len(px), "nb_ruptures": len(t["rupture"]),
    }])

    t["anomalie"] = pd.DataFrame(anomalies, columns=["id_station", "id_carburant", "type_anomalie", "detail"])
    stats = {"date_ref": date_ref, "dates_rupture_invalides": int(nb_dates_ko),
             "doublons_rupture_supprimes": len(lignes) - len(t["rupture"])}
    return t, stats


def exporter(tables, dossier):
    dossier.mkdir(parents=True, exist_ok=True)
    for nom, d in tables.items():
        d = d.copy()
        for c in d.columns:
            if pd.api.types.is_datetime64_any_dtype(d[c]):
                d[c] = d[c].dt.strftime("%Y-%m-%d %H:%M:%S")
            if c in ("anciennete_jours", "duree_jours", "id_carburant") and d[c].dtype == float:
                d[c] = d[c].astype("Int64")
        # UTF-8 sans BOM (le BOM perturbe la 1re colonne dans certains assistants d'import)
        d.to_csv(dossier / f"{nom}.csv", sep=";", index=False, encoding="utf-8",
                 quoting=csv.QUOTE_MINIMAL, lineterminator="\n", float_format="%.6g")


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC_DEFAUT
    df = lire_brut(src)
    tables, stats = construire_tables(df)
    tables["releve"]["fichier_source"] = src.name
    exporter(tables, SORTIE)
    print(f"Relevé de référence : {stats['date_ref']}")
    for nom, d in tables.items():
        print(f"  {nom:16} {len(d):>6} lignes")
    print(f"Dates de rupture invalides -> NULL : {stats['dates_rupture_invalides']}")
    print(f"Doublons de rupture supprimés      : {stats['doublons_rupture_supprimes']}")
