"""Session HTTP commune : nouvelles tentatives automatiques en cas d'erreur passagère."""

from __future__ import annotations

import logging

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import USER_AGENT

log = logging.getLogger(__name__)


def creer_session() -> requests.Session:
    """Session qui retente 5 fois (attente 2 s, 4 s, 8 s…) sur 429 et erreurs serveur 5xx."""
    session = requests.Session()
    retry = Retry(total=5, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=("GET",), respect_retry_after_header=True)
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    return session


def get_json(session: requests.Session, url: str, params: dict | None = None, timeout: int = 180):
    """GET qui renvoie le JSON décodé. Le fichier complet pèse ~28 Mo : délai généreux."""
    reponse = session.get(url, params=params, timeout=timeout)
    reponse.raise_for_status()
    log.info("Téléchargé : %.1f Mo", len(reponse.content) / 1e6)
    return reponse.json()
