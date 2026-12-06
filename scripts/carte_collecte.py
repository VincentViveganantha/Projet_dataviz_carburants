"""Point d'entrée des cartes : python scripts/carte_collecte.py [--departement 41] [--france] [--ouvrir]"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from carburants.carte import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
