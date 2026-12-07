"""Cours du pétrole (Brent) et taux de change euro/dollar, en données quotidiennes.

- Brent, en dollars par baril. Trois sources, essayées dans l'ordre :
  1. l'API officielle de la Réserve fédérale de Saint-Louis (FRED), série DCOILBRENTEU (prix spot),
     si une clé gratuite FRED_API_KEY est dans le .env ;
  2. le fichier CSV public de FRED (même série, sans clé, mais FRED le refuse souvent aux programmes) ;
  3. Yahoo Finance, contrat à terme Brent le plus proche (BZ=F), sans clé. Ce n'est pas le prix spot,
     mais l'écart est de quelques dollars au plus : suffisant pour suivre la tendance.
- Euro/dollar : taux de référence de la Banque centrale européenne (dollars pour 1 euro), par son API,
  sinon par son fichier historique (même taux, autre serveur), sinon par Yahoo Finance (EURUSD=X).

On en tire le Brent en euros par litre : un baril fait 158,987 litres. C'est le coût de la matière
première, à comparer au prix hors taxes à la pompe.
"""

from __future__ import annotations

import csv
import io
import logging
import zipfile
import os
from datetime import date, datetime, timedelta, timezone
from io import StringIO

import requests

from .. import config  # noqa: F401  (charge le .env)

log = logging.getLogger("carburants.marches")

URL_FRED_API = "https://api.stlouisfed.org/fred/series/observations"
URL_FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"
URL_YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/BZ=F"
URL_EUR_USD = "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A"
URL_EUR_USD_FICHIER = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
URL_YAHOO_EUR_USD = "https://query1.finance.yahoo.com/v8/finance/chart/EURUSD=X"
LITRES_PAR_BARIL = 158.987

NAVIGATEUR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
DELAIS = (10, 30)          # 10 s pour se connecter, 30 s pour lire, un seul essai


class SourceIndisponible(Exception):
    pass


def _get(url: str, params: dict, entetes: dict | None = None) -> requests.Response:
    try:
        reponse = requests.get(url, params=params, headers=entetes or NAVIGATEUR, timeout=DELAIS)
    except requests.RequestException as erreur:
        raise SourceIndisponible(type(erreur).__name__) from erreur
    if reponse.status_code != 200:
        raise SourceIndisponible(f"HTTP {reponse.status_code} : {reponse.text[:150].strip()}")
    return reponse


def _csv(texte: str) -> list[dict]:
    return list(csv.DictReader(StringIO(texte.lstrip("﻿"))))


def _nombre(valeur):
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return None                      # FRED note « . » ou vide les jours sans cotation


# ---------- Brent ----------

def _brent_fred_api(depuis: date) -> dict:
    cle = os.getenv("FRED_API_KEY")
    if not cle:
        raise SourceIndisponible("pas de FRED_API_KEY dans le .env")
    donnees = _get(URL_FRED_API, {"series_id": "DCOILBRENTEU", "api_key": cle, "file_type": "json",
                                  "observation_start": depuis.isoformat()}).json()
    return {date.fromisoformat(o["date"]): v for o in donnees.get("observations", [])
            if (v := _nombre(o.get("value"))) is not None}


def _brent_fred_csv(depuis: date) -> dict:
    texte = _get(URL_FRED_CSV, {"id": "DCOILBRENTEU", "cosd": depuis.isoformat()}).text
    serie = {}
    for ligne in _csv(texte):
        jour = ligne.get("observation_date") or ligne.get("DATE")
        valeur = _nombre(ligne.get("DCOILBRENTEU"))
        if jour and valeur is not None and date.fromisoformat(jour) >= depuis:
            serie[date.fromisoformat(jour)] = valeur
    return serie


def _yahoo(url: str, depuis: date, decimales: int) -> dict:
    debut = int(datetime(depuis.year, depuis.month, depuis.day, tzinfo=timezone.utc).timestamp())
    fin = int((datetime.now(timezone.utc) + timedelta(days=1)).timestamp())
    donnees = _get(url, {"period1": debut, "period2": fin, "interval": "1d"}).json()
    resultat = donnees["chart"]["result"][0]
    clotures = resultat["indicators"]["quote"][0]["close"]
    return {datetime.fromtimestamp(t, timezone.utc).date(): round(c, decimales)
            for t, c in zip(resultat["timestamp"], clotures) if c is not None}


def _brent_yahoo(depuis: date) -> dict:
    return _yahoo(URL_YAHOO, depuis, 2)


SOURCES_BRENT = [("FRED (API)", "spot", _brent_fred_api),
                 ("FRED (CSV)", "spot", _brent_fred_csv),
                 ("Yahoo Finance BZ=F", "contrat à terme", _brent_yahoo)]


def _premiere_source(quoi: str, sources: list) -> tuple[dict, str]:
    """Essaie les sources dans l'ordre et garde la première qui répond. Renvoie (série, source utilisée)."""
    for nom, nature, fonction, depuis in sources:
        try:
            serie = fonction(depuis)
        except (SourceIndisponible, zipfile.BadZipFile, KeyError, IndexError, TypeError, ValueError) as erreur:
            log.info("%s via %s : indisponible (%s)", quoi, nom, str(erreur)[:80])
            continue
        if serie:
            return serie, f"{nom} ({nature})"
    raise SourceIndisponible(f"aucune source n'a répondu pour : {quoi}")


def brent(depuis: date) -> tuple[dict, str]:
    return _premiere_source("Brent", [(n, t, f, depuis) for n, t, f in SOURCES_BRENT])


# ---------- Euro/dollar ----------

def _change_bce_api(depuis: date) -> dict:
    # La BCE semble refuser les faux navigateurs : on se présente sous le nom du projet.
    texte = _get(URL_EUR_USD, {"format": "csvdata", "startPeriod": depuis.isoformat()},
                 {"User-Agent": config.USER_AGENT, "Accept": "text/csv"}).text
    serie = {}
    for ligne in _csv(texte):
        valeur = _nombre(ligne.get("OBS_VALUE"))
        if ligne.get("TIME_PERIOD") and valeur is not None:
            serie[date.fromisoformat(ligne["TIME_PERIOD"])] = valeur
    return serie


def _change_bce_fichier(depuis: date) -> dict:
    """Fichier historique de la BCE (zip d'un CSV : une ligne par jour, une colonne par devise)."""
    contenu = _get(URL_EUR_USD_FICHIER, {}, {"User-Agent": config.USER_AGENT}).content
    with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
        texte = archive.read(archive.namelist()[0]).decode("utf-8")
    serie = {}
    for ligne in _csv(texte):
        ligne = {k.strip(): v for k, v in ligne.items() if k}
        valeur = _nombre(ligne.get("USD"))
        if ligne.get("Date") and valeur is not None and date.fromisoformat(ligne["Date"]) >= depuis:
            serie[date.fromisoformat(ligne["Date"])] = valeur
    return serie


def _change_yahoo(depuis: date) -> dict:
    return _yahoo(URL_YAHOO_EUR_USD, depuis, 4)


SOURCES_CHANGE = [("BCE (API)", "taux de référence", _change_bce_api),
                  ("BCE (fichier historique)", "taux de référence", _change_bce_fichier),
                  ("Yahoo Finance EURUSD=X", "cours de clôture", _change_yahoo)]


def eur_usd(depuis: date) -> tuple[dict, str]:
    return _premiere_source("euro/dollar", [(n, t, f, depuis) for n, t, f in SOURCES_CHANGE])


def combiner(serie_brent: dict, serie_change: dict, source_brent: str | None = None,
             source_change: str | None = None) -> list[dict]:
    """Un document par jour ouvré ; le taux de change d'un jour sans cotation BCE reprend le précédent."""
    documents, dernier_change = [], None
    for jour in sorted(set(serie_brent) | set(serie_change)):
        dernier_change = serie_change.get(jour, dernier_change)
        doc = {"jour": datetime(jour.year, jour.month, jour.day)}
        if jour in serie_change:
            doc["eur_usd"] = serie_change[jour]
            doc["source_change"] = source_change
        if jour in serie_brent:
            doc["brent_usd_baril"] = serie_brent[jour]
            doc["source_brent"] = source_brent
            if dernier_change:
                doc["brent_eur_litre"] = round(serie_brent[jour] / dernier_change / LITRES_PAR_BARIL, 5)
        documents.append(doc)
    return documents
