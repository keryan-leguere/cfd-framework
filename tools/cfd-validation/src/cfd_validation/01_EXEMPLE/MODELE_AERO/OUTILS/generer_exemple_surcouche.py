#!/usr/bin/env python3
"""Écrit PYTHON/2_SURCOUCHE/exemple_calcul_aero.py : le script minimal qui appelle calcul_aero.

    python OUTILS/generer_exemple_surcouche.py                    # le modèle en place

Un point aux références des ``PARAMETRES`` de ``ModeleAero``, un balayage en Mach et en
incidence, un lot dispersé si le modèle a des lois. À relancer quand les références ou les
bornes des ``PARAMETRES`` changent.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    return sq.generer("exemple_surcouche", __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
