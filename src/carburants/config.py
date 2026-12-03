"""Configuration : variables d'environnement et constantes du projet."""

from __future__ import annotations

import os
from pathlib import Path

RACINE_PROJET = Path(__file__).resolve().parents[2]

# En local (PyCharm), les secrets sont lus dans le fichier .env (jamais versionné).
# Sur GitHub Actions, ils viennent des Secrets du dépôt.
try:
    from dotenv import load_dotenv

    load_dotenv(RACINE_PROJET / ".env")
except ImportError:
    pass

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "carburants")

# Flux instantané v2 (mis à jour toutes les 10 minutes), export complet en JSON.
# « exports » renvoie toutes les stations d'un coup, sans la limite de 10 000 lignes de « records ».
URL_INSTANTANE = os.getenv(
    "URL_INSTANTANE",
    "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/"
    "prix-des-carburants-en-france-flux-instantane-v2/exports/json",
)

USER_AGENT = os.getenv("CARBURANTS_USER_AGENT",
                       "observatoire-carburants/1.0 (projet etudiant data analyst)")

# Carburants suivis, avec la clé officielle (la même que dim_carburant dans MySQL)
CARBURANTS = {"gazole": 1, "sp95": 2, "e85": 3, "gplc": 4, "e10": 5, "sp98": 6}

# Les jours de relevé sont comptés à l'heure de Paris (un relevé à 00h30 appartient au bon jour)
FUSEAU = "Europe/Paris"

# Contrôle de volume : la France compte environ 9 800 stations dans le flux
MIN_STATIONS_ATTENDUES = 8000
