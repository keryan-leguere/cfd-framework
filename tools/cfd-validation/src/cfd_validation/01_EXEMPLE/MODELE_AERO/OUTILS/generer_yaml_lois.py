#!/usr/bin/env python3
"""Écrit PYTHON/3_DONNEES/lois_dispersion.yaml : les lois et les arguments qu'elles remplissent.

    python OUTILS/generer_yaml_lois.py                           # le modèle en place
    python OUTILS/generer_yaml_lois.py --module moncode --calcul moncal --init monini mondsp --lois mondsp

La convention (``lineaire`` : c' = B + F · c), puis une loi par coefficient au format de
cfd-dispersion, avec ``arg_biais`` (``null`` : facteur seul) et ``arg_fe``, les arguments
Fortran qui en reçoivent les composantes. Pour un code neuf, un **squelette** de lois
neutres : ``bcx`` et ``fcx`` font un coefficient CX, les autres arguments de ``--lois`` un
facteur seul — à vérifier, puis à remplir.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    return sq.generer("lois", __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
