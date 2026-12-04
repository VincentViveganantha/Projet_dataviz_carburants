"""Correction ponctuelle des heures des relevés collectés avant le 04/12/2026.

L'API donne l'heure de Paris étiquetée UTC : les dates maj (et début de rupture) des premiers relevés
sont donc en avance d'1 h en hiver (2 h en été). Ce script relit chaque heure comme une heure de Paris.

Il ne traite que les relevés SANS le champ « fuseau_maj » (ceux écrits avant la correction du code),
puis le leur ajoute : le relancer ne corrige jamais deux fois.

    python scripts/corriger_heures_api.py --test   # compte seulement
    python scripts/corriger_heures_api.py          # corrige
"""

import argparse
import sys
from datetime import timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from carburants import db as base  # noqa: E402
from carburants.config import FUSEAU  # noqa: E402

PARIS = ZoneInfo(FUSEAU)


def heure_de_paris(d):
    """L'heure affichée (étiquetée UTC à tort) relue comme heure de Paris, puis convertie en UTC."""
    if d is None:
        return None
    return d.replace(tzinfo=PARIS).astimezone(timezone.utc)


def corriger(doc):
    prix = {c: {**p, "maj": heure_de_paris(p.get("maj"))} for c, p in (doc.get("prix") or {}).items()}
    ruptures = {c: {**r, "debut": heure_de_paris(r.get("debut"))} for c, r in (doc.get("ruptures") or {}).items()}
    return {"prix": prix, "ruptures": ruptures, "fuseau_maj": FUSEAU}


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--test", action="store_true", help="compte les relevés à corriger, sans rien écrire")
    args = p.parse_args()

    from pymongo import UpdateOne

    db = base.connexion()
    filtre = {"fuseau_maj": {"$exists": False}}
    docs = list(db.releves_quotidiens.find(filtre, {"prix": 1, "ruptures": 1}))
    print(f"Relevés à corriger : {len(docs):,}")
    if args.test or not docs:
        return 0
    ops = [UpdateOne({"_id": d["_id"], **filtre}, {"$set": corriger(d)}) for d in docs]
    res = db.releves_quotidiens.bulk_write(ops, ordered=False)
    print(f"Relevés corrigés : {res.modified_count:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
