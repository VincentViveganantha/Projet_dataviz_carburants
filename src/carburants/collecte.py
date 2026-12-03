"""Collecte quotidienne du flux instantané → MongoDB (étape 1 du workflow).

    python scripts/collecte.py --decouvrir   # 1er lancement : regarder la donnée brute, sans rien écrire
    python scripts/collecte.py --test        # transformer sans MongoDB, résultat dans data/
    python scripts/collecte.py               # collecte réelle (ce que lance GitHub Actions chaque jour)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import db as base
from .config import FUSEAU, MIN_STATIONS_ATTENDUES, RACINE_PROJET
from .http_client import creer_session
from .sources import instantane

log = logging.getLogger("carburants")


def parser_arguments(argv=None):
    p = argparse.ArgumentParser(description="Collecte du flux instantané des prix des carburants")
    p.add_argument("--test", action="store_true", help="n'écrit pas dans MongoDB")
    p.add_argument("--decouvrir", action="store_true",
                   help="enregistre 3 stations brutes et la liste des champs, sans rien transformer")
    return p.parse_args(argv)


def ecrire_json(nom: str, contenu) -> None:
    chemin = RACINE_PROJET / "data" / nom
    chemin.parent.mkdir(exist_ok=True)
    chemin.write_text(json.dumps(contenu, default=str, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Écrit : %s", chemin)


def decouvrir(enregistrements: list[dict]) -> None:
    """Exploration : quels champs l'API renvoie-t-elle, et combien de stations les remplissent ?"""
    presence = Counter(k for rec in enregistrements for k, v in rec.items() if v not in (None, "", []))
    print(f"\n{len(enregistrements):,} stations reçues. Champs (nombre de stations où il est rempli) :")
    for champ, n in sorted(presence.items()):
        print(f"  {champ:<40} {n:>7,}")
    ecrire_json("exemple_api.json", enregistrements[:3])


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                        datefmt="%H:%M:%S")
    args = parser_arguments(argv)
    debut = time.time()
    collecte_le = datetime.now(timezone.utc)
    jour = collecte_le.astimezone(ZoneInfo(FUSEAU)).date()     # le jour du relevé, à l'heure de Paris

    enregistrements = instantane.telecharger(creer_session())
    if args.decouvrir:
        decouvrir(enregistrements)
        return 0

    stations, releves, controle = instantane.transformer(enregistrements, jour, collecte_le)
    rapport = {"jour": jour.isoformat(), "lance_le": collecte_le, **controle}
    if controle["stations"] < MIN_STATIONS_ATTENDUES:
        log.warning("Seulement %d stations (attendu ≥ %d) : flux incomplet ?",
                    controle["stations"], MIN_STATIONS_ATTENDUES)
    if controle["prix"] == 0:
        log.error("Aucun prix lu : le format de l'API a peut-être changé. Lancer --decouvrir.")

    if args.test:
        ecrire_json("test_collecte.json", {"rapport": rapport, "stations": stations[:5],
                                           "releves": releves[:5]})
    else:
        db = base.connexion()
        base.creer_index(db)
        rapport["ecritures_stations"] = base.ecrire_stations(db, stations, collecte_le)
        rapport["ecritures_releves"] = base.ecrire_releves(db, releves)
        rapport["taille_base_mo"] = base.taille_base_mo(db)
        rapport["duree_s"] = round(time.time() - debut, 1)
        base.journaliser(db, rapport)

    log.info("Rapport : %s", json.dumps(rapport, default=str, ensure_ascii=False))
    return 0 if controle["prix"] > 0 else 1        # code 1 = exécution rouge dans GitHub Actions


if __name__ == "__main__":
    sys.exit(main())
