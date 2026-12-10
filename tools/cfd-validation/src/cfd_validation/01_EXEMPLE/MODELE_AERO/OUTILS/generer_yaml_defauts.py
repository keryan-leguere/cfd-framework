#!/usr/bin/env python3
"""Écrit PYTHON/3_DONNEES/defauts_init.yaml : les valeurs par défaut des phases d'init.

    python OUTILS/generer_yaml_defauts.py                        # le modèle en place
    python OUTILS/generer_yaml_defauts.py --module moncode --calcul moncal --init monini mondsp --lois mondsp

Une section par phase d'init, dans l'ordre d'appel, une ligne par argument avec son
type. Les arguments que remplissent les lois de dispersion ne sont pas écrits : leur
valeur par défaut est le tirage neutre de cfd-dispersion, rappelé en commentaire.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    return sq.generer("defauts", __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
