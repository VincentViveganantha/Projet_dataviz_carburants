"""Flux instantané v2 des prix des carburants (data.economie.gouv.fr).

Une ligne par station. On la découpe en deux documents :
- la STATION (référentiel : adresse, département, route/autoroute, services) ;
- le RELEVÉ du jour (prix, date de mise à jour et rupture de chaque carburant).

Le code accepte deux formes de prix, car l'API expose les deux :
- des colonnes à plat : gazole_prix, gazole_maj, sp95_prix… ;
- un champ « prix » qui contient une liste JSON : [{"@nom": "Gazole", "@valeur": "1.789", "@maj": "…"}, …].
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from ..config import CARBURANTS, FUSEAU, URL_INSTANTANE
from ..http_client import get_json

log = logging.getLogger(__name__)

# Nom affiché dans les données → identifiant utilisé dans le projet
NOMS_CARBURANTS = {"gazole": "gazole", "sp95": "sp95", "e85": "e85", "gplc": "gplc",
                   "e10": "e10", "sp98": "sp98"}


# ----------------------------------------------------------------------------- petits convertisseurs
def _nombre(valeur) -> float | None:
    """« 1.789 », « 1,789 », 1.789 → 1.789 ; vide ou illisible → None (inconnu, pas 0)."""
    if valeur in (None, ""):
        return None
    try:
        return float(str(valeur).replace(",", "."))
    except ValueError:
        return None


def _date_heure(valeur) -> datetime | None:
    """Texte ISO de l'API → datetime UTC.

    L'API donne l'heure légale de Paris, mais l'étiquette « +00:00 » (UTC). Vérifié le 04/12/2026 :
    pour un même prix, sa date maj avait exactement 1 h d'avance (heure d'hiver) sur celle du fichier
    annuel officiel. On lit donc l'heure affichée comme une heure de Paris, quel que soit son fuseau,
    puis on la convertit en UTC (changement d'heure été / hiver compris)."""
    if not valeur:
        return None
    try:
        d = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.replace(tzinfo=ZoneInfo(FUSEAU)).astimezone(timezone.utc)


def _liste(valeur) -> list[str]:
    """Liste, texte « a;b;c », texte JSON ou None → liste de textes propres."""
    if valeur in (None, ""):
        return []
    if isinstance(valeur, list):
        return [str(v).strip() for v in valeur if str(v).strip()]
    texte = str(valeur)
    if texte.startswith("["):
        try:
            return _liste(json.loads(texte))
        except json.JSONDecodeError:
            pass
    return [v.strip() for v in texte.split(";") if v.strip()]


def _cle_carburant(nom: str) -> str | None:
    """« Gazole », « SP95 », « GPLc »… → « gazole », « sp95 », « gplc »."""
    return NOMS_CARBURANTS.get(str(nom).strip().lower())


# ----------------------------------------------------------------------------- lecture d'une station
def _coordonnees(rec: dict) -> tuple[float | None, float | None]:
    """Latitude / longitude en degrés. L'API donne geom {lat, lon}, sinon des valeurs × 100 000."""
    geom = rec.get("geom")
    if isinstance(geom, dict) and geom.get("lat") is not None:
        return _nombre(geom.get("lat")), _nombre(geom.get("lon"))
    lat, lon = _nombre(rec.get("latitude")), _nombre(rec.get("longitude"))
    if lat is not None and abs(lat) > 90:          # 4882000 → 48.82
        lat, lon = lat / 100_000, (lon / 100_000 if lon is not None else None)
    return lat, lon


def _prix(rec: dict) -> dict:
    """{carburant: {"valeur": 1.789, "maj": datetime}} pour chaque carburant vendu."""
    prix = {}
    for c in CARBURANTS:                                   # forme 1 : colonnes à plat
        valeur = _nombre(rec.get(f"{c}_prix"))
        if valeur is not None:
            prix[c] = {"valeur": valeur, "maj": _date_heure(rec.get(f"{c}_maj"))}
    if prix:
        return prix
    brut = rec.get("prix")                                 # forme 2 : liste JSON
    if isinstance(brut, str):
        try:
            brut = json.loads(brut)
        except json.JSONDecodeError:
            brut = None
    if isinstance(brut, dict):                             # un seul carburant → un dict, pas une liste
        brut = [brut]
    for p in brut or []:
        c = _cle_carburant(p.get("@nom") or p.get("nom", ""))
        valeur = _nombre(p.get("@valeur") or p.get("valeur"))
        if c and valeur is not None:
            prix[c] = {"valeur": valeur, "maj": _date_heure(p.get("@maj") or p.get("maj"))}
    return prix


def _ruptures(rec: dict) -> dict:
    """{carburant: {"type": "temporaire" | "definitive", "debut": datetime | None}}."""
    ruptures = {}
    for c in CARBURANTS:
        type_rupture = rec.get(f"{c}_rupture_type")
        if type_rupture:
            ruptures[c] = {"type": str(type_rupture).lower(),
                           "debut": _date_heure(rec.get(f"{c}_rupture_debut"))}
    for champ, type_rupture in [("carburants_rupture_temporaire", "temporaire"),
                                ("carburants_rupture_definitive", "definitive")]:
        for nom in _liste(rec.get(champ)):
            c = _cle_carburant(nom)
            if c and c not in ruptures:
                ruptures[c] = {"type": type_rupture, "debut": None}
    return ruptures


def transformer(enregistrements: list[dict], jour: date, collecte_le: datetime):
    """Réponse brute de l'API → (stations, relevés, compteurs de contrôle)."""
    stations, releves = [], []
    controle = {"lignes_recues": len(enregistrements), "sans_id": 0, "sans_prix": 0}
    for rec in enregistrements:
        station_id = rec.get("id")
        if station_id in (None, ""):
            controle["sans_id"] += 1
            continue
        station_id = str(station_id)
        lat, lon = _coordonnees(rec)
        stations.append({
            "_id": station_id,
            "adresse": rec.get("adresse"),
            "ville": rec.get("ville"),
            "cp": str(rec["cp"]) if rec.get("cp") is not None else None,
            "code_departement": rec.get("code_departement"),
            "departement": rec.get("departement"),
            "code_region": rec.get("code_region"),
            "region": rec.get("region"),
            "latitude": lat,
            "longitude": lon,
            "type_route": rec.get("pop"),                    # R = route, A = autoroute
            "automate_24_24": str(rec.get("horaires_automate_24_24", "")).lower() == "oui",
            "services": _liste(rec.get("services_service")),
        })
        prix, ruptures = _prix(rec), _ruptures(rec)
        if not prix:
            controle["sans_prix"] += 1
        if prix or ruptures:
            releves.append({"station_id": station_id, "date_releve": jour,
                            "collecte_le": collecte_le, "prix": prix, "ruptures": ruptures,
                            "fuseau_maj": FUSEAU})     # marque des relevés aux heures corrigées
    controle["stations"] = len(stations)
    controle["releves"] = len(releves)
    controle["prix"] = sum(len(r["prix"]) for r in releves)
    return stations, releves, controle


def telecharger(session) -> list[dict]:
    """Télécharge toutes les stations du flux instantané (un seul appel, ~28 Mo)."""
    donnees = get_json(session, URL_INSTANTANE)
    if isinstance(donnees, dict):            # certaines versions enveloppent la liste : {"results": [...]}
        donnees = donnees.get("results", [])
    log.info("Flux instantané : %d stations reçues", len(donnees))
    return donnees
