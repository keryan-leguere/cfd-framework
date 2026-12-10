#!/usr/bin/env python3
"""Écrit PYTHON/1_ELEMENTAIRE/exemple_pdv_elementaire.yaml : des points de vol en arguments Fortran.

    python OUTILS/generer_yaml_elementaire.py                    # le modèle en place
    python OUTILS/generer_yaml_elementaire.py --module moncode --calcul moncal --init monini

Pour ``python PYTHON/calcul_yaml.py exemple_pdv_elementaire.yaml`` : les arguments de
la phase de calcul, aux valeurs de ``defauts_calcul.yaml``, ceux des phases d'init en
commentaire ; puis un point de référence et un balayage du domaine.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    return sq.generer("elementaire", __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
