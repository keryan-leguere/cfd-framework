#!/usr/bin/env python3
"""Écrit PYTHON/2_SURCOUCHE/modele_aero.py : le squelette de la surcouche, qui marche tel quel.

    python OUTILS/generer_surcouche.py --module moncode --calcul moncal --ecraser
    python OUTILS/generer_surcouche.py --sortie /ailleurs/modele_aero.py     # modèle en place

Chaque argument du calcul devient un paramètre du même nom, chaque sortie une sortie
du même nom. Il reste quatre morceaux à adapter, un argument à la fois, le fichier
tournant à chaque étape : ``PARAMETRES``, ``SORTIES``, ``vers_elementaire``,
``vers_sorties``. Le bas du fichier (« commun à tous les codes ») ne se touche pas.

Une surcouche déjà adaptée serait perdue : le script refuse de la remplacer sans
``--ecraser``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    return sq.generer("surcouche", __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
