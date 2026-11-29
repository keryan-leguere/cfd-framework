#!/usr/bin/env python3
"""Le début de la classe du modèle, d'un seul tenant, à coller dans PYTHON/modele_<code>.py.

    python OUTILS/generer_classe.py --module moncode            # liste les routines, puis s'arrête
    python OUTILS/generer_classe.py --module moncode --calcul moncal --init monini moncfg \\
        --classe ModeleMonCode --nom MONCODE --version 2.1
    python OUTILS/generer_classe.py --module aerolib --depuis modele_aero:ModeleAero

Imprime le bloc qui va de la ligne ``class …(ModeleF2py):`` jusqu'après les
défauts : docstring, ``BIBLIOTHEQUE``, ``DOSSIER``, ``PHASES_INIT``,
``PHASE_CALCUL``, ``SONDES`` (un COMMON de scalaires réels est proposé en sondes),
``NOM``, ``VERSION``, ``PARAMETRES``, ``DEFAUTS_PARAMETRES``, puis ``DEFAUTS``
(phases d'init) et ``DEFAUTS_CALCUL`` (calcul), une ligne par argument avec son
type f2py, enfin ``BORNES`` (domaine de chaque argument) et ``COMBINAISONS``
(celles de ``--combinaisons`` dans la validation) ; la validation les reprend telles quelles (``VALIDATION/tables_modele.py``).
Il remplace tel quel le haut de la classe ; les méthodes (``vers_elementaire``,
``completer_sorties``…) suivent. La liste des COMMON clôt la sortie.

Avec ``--depuis``, la classe existante est aussi **vérifiée** contre le module :
phases, sondes, clés hors de leur phase, arguments sans valeur, entier donné en
réel, ``DEFAUTS_PARAMETRES`` (mêmes clés que ``PARAMETRES``, ramenés par
``vers_elementaire`` au point de ``DEFAUTS_CALCUL``). Code de sortie 1 si un
problème est trouvé.

``--sortie FICHIER`` écrit aussi le bloc dans ce fichier.
Les YAML de points de vol : generer_yaml_elementaire.py, generer_yaml_calcul_aero.py.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    p = sq.arguments_communs(__doc__.splitlines()[0])
    p.add_argument("--classe", help="nom de la classe (défaut : celle de --depuis, sinon Modele<Module>)")
    p.add_argument("--version", help="VERSION du code (défaut : celle de --depuis, sinon 1.0)")
    p.add_argument("--sortie", type=Path, help="écrire aussi le bloc dans ce fichier")
    args = p.parse_args(argv)
    ctx = sq.preparer(args)
    if isinstance(ctx, int):
        return ctx

    texte, a_renseigner = sq.bloc_classe(
        ctx.nom_module, ctx.init, ctx.calcul, ctx.sondes, ctx.valeurs,
        classe=args.classe or (ctx.classe.__name__ if ctx.classe else None),
        docstring=inspect.getdoc(ctx.classe) if ctx.classe else None,
        nom=ctx.nom, version=args.version or getattr(ctx.classe, "VERSION", None),
        parametres=ctx.parametres, defauts_parametres=ctx.defauts_parametres,
        bornes=ctx.bornes, combinaisons=ctx.combinaisons,
        dispersion=ctx.dispersion, convention=ctx.convention, dict_law=ctx.dict_law)

    print(sq.titre("PYTHON/modele_<code>.py : début de la classe, jusqu'après les défauts"))
    print("#   imports du fichier : from pathlib import Path ; from typing import Any, ClassVar ;")
    print("#   from modele_f2py import ModeleF2py")
    print(texte)
    sq.imprimer_communs(ctx.blocs)
    if args.sortie:
        args.sortie.parent.mkdir(parents=True, exist_ok=True)
        args.sortie.write_text(texte, encoding="utf-8")
        print(f"écrit : {args.sortie}")

    if a_renseigner:
        print(f"{a_renseigner} valeur(s) à renseigner (marquées « {sq.A_RENSEIGNER} »)", file=sys.stderr)
    if ctx.classe is None:
        return 0
    problemes = sq.verifier_classe(ctx.classe, ctx.module)
    for probleme in problemes:
        print(f"✗ {args.depuis} : {probleme}", file=sys.stderr)
    if not problemes:
        print(f"✓ {args.depuis} cohérente avec {args.module}", file=sys.stderr)
    return 1 if problemes else 0


if __name__ == "__main__":
    sys.exit(main())
