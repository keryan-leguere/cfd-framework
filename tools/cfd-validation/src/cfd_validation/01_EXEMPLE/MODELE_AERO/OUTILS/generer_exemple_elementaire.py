#!/usr/bin/env python3
"""Écrit PYTHON/1_ELEMENTAIRE/exemple_elementaire.py : le script minimal qui appelle calcul_aero_elementaire.

    python OUTILS/generer_exemple_elementaire.py                    # le modèle en place

Un point aux valeurs de 3_DONNEES/defauts_calcul.yaml, un balayage des deux premiers
arguments sur leur domaine, un lot dispersé si le modèle a des lois. À relancer quand les
arguments du Fortran, leurs valeurs ou leurs domaines changent.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    return sq.generer("exemple_elementaire", __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
