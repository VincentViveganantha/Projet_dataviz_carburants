"""Point d'entrée de la collecte : python scripts/collecte.py [--decouvrir | --test]"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from carburants.collecte import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
