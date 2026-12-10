#!/usr/bin/env python3
"""Écrit PYTHON/3_DONNEES/defauts_calcul.yaml : défaut, domaine et combinaisons de chaque argument.

    python OUTILS/generer_yaml_calcul.py                         # le modèle en place
    python OUTILS/generer_yaml_calcul.py --module moncode --calcul moncal

Une ligne par argument de la phase de calcul. ``defaut`` : sa valeur dans la
validation quand aucune table ne le pilote ; ``min``/``max`` : son domaine ;
``combinaisons`` : ses valeurs pour ``--combinaisons``, ou ``non``. Pour un code neuf,
des zéros marqués ``À RENSEIGNER``.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    return sq.generer("calcul", __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
