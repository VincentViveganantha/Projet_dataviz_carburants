"""Bulletin pétrolier hebdomadaire de la Commission européenne (Weekly Oil Bulletin).

Fichier « Price developments 2005 onwards » : un classeur Excel, une ligne par semaine (le lundi),
et pour chaque pays un bloc de colonnes par produit. Prix en euros pour 1 000 litres, tous pays
convertis en euros par la Commission.

Feuilles utilisées :
- « Prices with taxes » / « Prices wo taxes » : prix moyen national, toutes taxes comprises / hors taxes
- « VAT » : taux de TVA par pays et par produit, avec leur date d'entrée en vigueur
- « Consumption » : consommation annuelle par pays et par produit (milliers de tonnes)

Le prix se décompose ainsi : TTC = (HT + accises + autres taxes) × (1 + TVA). On en tire, en euros
par litre et sans conversion de devises : la TVA = TTC − TTC / (1 + TVA), et les accises et autres
taxes = TTC / (1 + TVA) − HT.
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO

from ..http_client import creer_session

URL_HISTORIQUE = ("https://energy.ec.europa.eu/document/download/906e60ca-8b6a-44e7-8589-652854d2fd3f_en"
                  "?filename=Weekly_Oil_Bulletin_Prices_History_maticni_4web.xlsx")

# produit du Bulletin -> nom dans le projet (ceux qu'on vend en station)
PRODUITS = {"euro95": "sp95", "diesel": "gazole", "LPG": "gplc"}
COLONNES_TVA = {"euro95": 2, "diesel": 3, "LPG": 7}      # colonnes de la feuille VAT
PAYS_UE = ["AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU", "IE",
           "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK"]


def telecharger(url: str = URL_HISTORIQUE) -> bytes:
    reponse = creer_session().get(url, timeout=180)
    reponse.raise_for_status()
    return reponse.content


def _classeur(contenu: bytes):
    from openpyxl import load_workbook
    return load_workbook(BytesIO(contenu), read_only=True, data_only=True)


def _prix(feuille) -> dict:
    """{(date, pays, produit): prix en € par litre} pour une feuille de prix."""
    lignes = list(feuille.iter_rows(values_only=True))
    entetes = lignes[0]
    colonnes = {}                       # (pays, produit) -> index de colonne
    for i, nom in enumerate(entetes):
        if not isinstance(nom, str) or "_price_" not in nom:
            continue
        pays, reste = nom.split("_", 1)
        produit = reste.rsplit("_tax_", 1)[-1]
        if pays in PAYS_UE and produit in PRODUITS:
            colonnes[(pays, produit)] = i
    resultat = {}
    for ligne in lignes[3:]:
        jour = ligne[0]
        if not isinstance(jour, datetime):
            continue                    # lignes de notes en fin de feuille
        for (pays, produit), i in colonnes.items():
            valeur = ligne[i]
            if isinstance(valeur, (int, float)) and valeur > 0:
                resultat[(jour.date(), pays, PRODUITS[produit])] = round(valeur / 1000, 5)
    return resultat


def _tva(feuille) -> dict:
    """{(pays, produit): [(depuis, taux %), …] du plus récent au plus ancien}."""
    historique, pays = {}, None
    for ligne in list(feuille.iter_rows(values_only=True))[4:]:
        if isinstance(ligne[0], str) and ligne[0].endswith("_"):
            pays = ligne[0][:-1]
        if pays is None or not isinstance(ligne[1], datetime):
            continue
        for produit, i in COLONNES_TVA.items():
            if isinstance(ligne[i], (int, float)):
                historique.setdefault((pays, PRODUITS[produit]), []).append((ligne[1].date(), float(ligne[i])))
    for liste in historique.values():
        liste.sort(reverse=True)
    return historique


def taux_en_vigueur(historique: list, jour) -> float | None:
    for depuis, taux in historique:     # du plus récent au plus ancien
        if depuis <= jour:
            return taux
    return None


def _consommation(feuille) -> list[dict]:
    lignes = list(feuille.iter_rows(values_only=True))
    entetes = lignes[0]
    colonnes = {}
    for i, nom in enumerate(entetes):
        if isinstance(nom, str) and "_consumption_" in nom:
            pays, produit = nom.split("_consumption_")
            if pays in PAYS_UE and produit in PRODUITS:
                colonnes[(pays, produit)] = i
    sortie = []
    for ligne in lignes[2:]:
        if not isinstance(ligne[0], int):
            continue
        for (pays, produit), i in colonnes.items():
            if isinstance(ligne[i], (int, float)):
                sortie.append({"pays": pays, "carburant": PRODUITS[produit], "annee": ligne[0],
                               "consommation_kt": round(float(ligne[i]), 1)})
    return sortie


def transformer(contenu: bytes, depuis=None) -> tuple[list[dict], list[dict], dict]:
    """Classeur -> (prix hebdomadaires décomposés, consommations annuelles, contrôle)."""
    classeur = _classeur(contenu)
    ttc = _prix(classeur["Prices with taxes"])
    ht = _prix(classeur["Prices wo taxes"])
    tva = _tva(classeur["VAT"])
    prix, sans_tva = [], 0
    for (jour, pays, carburant), prix_ttc in ttc.items():
        if depuis and jour < depuis:
            continue
        doc = {"semaine": datetime(jour.year, jour.month, jour.day), "pays": pays, "carburant": carburant,
               "prix_ttc": prix_ttc, "prix_ht": ht.get((jour, pays, carburant))}
        taux = taux_en_vigueur(tva.get((pays, carburant), []), jour)
        if taux is None:
            sans_tva += 1
        else:
            avant_tva = prix_ttc / (1 + taux / 100)
            doc["taux_tva"] = taux
            doc["tva"] = round(prix_ttc - avant_tva, 5)
            if doc["prix_ht"] is not None:
                doc["accises_et_autres"] = round(avant_tva - doc["prix_ht"], 5)
                doc["part_taxes_pct"] = round(100 * (prix_ttc - doc["prix_ht"]) / prix_ttc, 2)
        prix.append(doc)
    semaines = sorted({d["semaine"] for d in prix})
    controle = {"lignes": len(prix), "semaines": len(semaines), "pays": len({d["pays"] for d in prix}),
                "premiere_semaine": semaines[0] if semaines else None,
                "derniere_semaine": semaines[-1] if semaines else None,
                "sans_prix_ht": sum(1 for d in prix if d["prix_ht"] is None), "sans_tva": sans_tva}
    return prix, _consommation(classeur["Consumption"]), controle
