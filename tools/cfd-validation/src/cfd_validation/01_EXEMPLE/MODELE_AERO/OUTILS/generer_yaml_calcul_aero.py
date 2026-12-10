#!/usr/bin/env python3
"""Écrit PYTHON/2_SURCOUCHE/exemple_pdv.yaml : des points de vol en paramètres d'usage (calcul_aero).

    python OUTILS/generer_yaml_calcul_aero.py                    # le modèle en place

Pour ``python PYTHON/calcul_yaml.py exemple_pdv.yaml`` : les ``PARAMETRES`` de
``ModeleAero`` à leur référence, les arguments des phases d'init en commentaire ; puis
un point de référence et un balayage du domaine. À relancer quand les
``PARAMETRES`` changent.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    return sq.generer("calcul_aero", __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
