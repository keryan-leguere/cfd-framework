#!/usr/bin/env python3
"""Écrit PYTHON/2_SURCOUCHE/modele_aero.py : la surcouche, sous la forme standard.

    python OUTILS/generer_surcouche.py                                       # modèle en place
    python OUTILS/generer_surcouche.py --module moncode --calcul moncal --ecraser

Les 19 paramètres et les 26 sorties sont les mêmes pour tous les codes (``squelettes.py``). Les
arguments et sorties du Fortran reconnus à leur nom sont reliés ; les autres portent
``À RENSEIGNER``. Un nom ne prouve ni l'unité, ni le signe, ni l'axe : relire chaque ligne de
``vers_elementaire`` et ``vers_sorties``, puis ``CARACTERISTIQUE_MODELE/caracteriser.py --controler``.

Une surcouche corrigée à la main serait perdue : le script refuse de la remplacer sans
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
