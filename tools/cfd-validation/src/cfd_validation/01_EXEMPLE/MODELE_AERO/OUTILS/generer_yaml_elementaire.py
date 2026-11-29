#!/usr/bin/env python3
"""Écrit PYTHON/exemple_pdv_elementaire.yaml : des points de vol en arguments Fortran.

    python OUTILS/generer_yaml_elementaire.py --module aerolib --depuis modele_aero:ModeleAero
    python OUTILS/generer_yaml_elementaire.py --module moncode --calcul moncal --init monini
    python OUTILS/generer_yaml_elementaire.py ... --sortie /ailleurs/pdv.yaml --ecraser

Pour ``calcul_aero_elementaire`` (``python calcul_yaml.py exemple_pdv_elementaire.yaml``) :
les arguments de la phase de calcul, tous obligatoires, au point de
``DEFAUTS_CALCUL`` ; ceux des phases d'init en commentaire (facultatifs :
absents, ce sont les ``DEFAUTS`` de la classe). Puis un point de référence et un
balayage de la première clé autour de sa valeur, à ajuster. ``sondes: true`` si
la classe (ou le module) a des COMMON de sondes.

Noms, ordre et types viennent des docstrings f2py ; sans ``--depuis``, les
valeurs valent 0 ou 0.0 et sont marquées ``À RENSEIGNER``. Un fichier existant
qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    p = sq.arguments_communs(__doc__.splitlines()[0])
    p.add_argument("--sortie", type=Path, default=sq.PYTHON / sq.YAML_ELEMENTAIRE,
                   help=f"fichier écrit (défaut PYTHON/{sq.YAML_ELEMENTAIRE})")
    p.add_argument("--ecraser", action="store_true", help="remplacer un fichier existant qui diffère")
    args = p.parse_args(argv)
    ctx = sq.preparer(args)
    if isinstance(ctx, int):
        return ctx
    texte = sq.yaml_elementaire(ctx.init, ctx.calcul, ctx.valeurs, nom=ctx.nom_affiche, sondes=bool(ctx.sondes),
                                dispersion=bool(ctx.dispersion))
    a_renseigner = texte.count(sq.A_RENSEIGNER)
    if a_renseigner:
        print(f"{a_renseigner} valeur(s) à renseigner (marquées « {sq.A_RENSEIGNER} »)", file=sys.stderr)
    return 0 if sq.ecrire_yaml(args.sortie, texte, ecraser=args.ecraser) else 1


if __name__ == "__main__":
    sys.exit(main())
