#!/usr/bin/env python3
r"""Écrit PYTHON/1_ELEMENTAIRE/modele_aero_elementaire.py : l'encapsulation primaire du code.

    python OUTILS/generer_classe.py --module moncode             # liste les routines, puis s'arrête
    python OUTILS/generer_classe.py --module moncode --calcul moncal --init monini mondsp \
        --lois mondsp --nom MONCODE --version 2.1 --ecraser

Le fichier entier, sans rien à y compléter : module, phases, sondes (les COMMON de
scalaires réels), nom, version, fichiers de 3_DONNEES, dispersions. ``--lois`` :
la phase qui reçoit biais et facteurs ; sans elle, ``Dispersions(None)``. La classe garde
son nom, que la validation et calcul_yaml.py importent. Sans option, le fichier du
modèle en place est réécrit à l'identique. La liste des COMMON clôt la sortie :
ce sont les ``lire("bloc.var")`` de ``VALIDATION/tables_modele.py``.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    args = sq.arguments_communs(__doc__.splitlines()[0], "classe").parse_args(argv)
    ctx = sq.preparer(args)
    if isinstance(ctx, int):
        return ctx
    ecrit = sq.ecrire(args.sortie, sq.produire("classe", ctx), ecraser=args.ecraser)
    sq.imprimer_communs(ctx.blocs)
    return 0 if ecrit else 1


if __name__ == "__main__":
    sys.exit(main())
