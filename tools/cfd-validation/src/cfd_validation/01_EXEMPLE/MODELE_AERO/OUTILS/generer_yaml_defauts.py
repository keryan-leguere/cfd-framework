#!/usr/bin/env python3
"""Écrit PYTHON/defauts_init.yaml : les valeurs par défaut des arguments des phases d'init.

    python OUTILS/generer_yaml_defauts.py --module aerolib --depuis modele_aero:ModeleAero
    python OUTILS/generer_yaml_defauts.py --module moncode --calcul moncal --init monini moncfg
    python OUTILS/generer_yaml_defauts.py ... --sortie /ailleurs/defauts.yaml --ecraser

Le fichier que lit ``FICHIER_DEFAUTS`` (``ModeleF2py.defauts_init``) : une
section par phase d'init, dans l'ordre d'appel, une ligne par argument avec son
type, les valeurs alignées. Avec ``--depuis``, les valeurs de la classe ; sans,
0 ou 0.0 selon le type, marquées ``À RENSEIGNER``. Les arguments que remplissent
les lois de dispersion de la classe (``FICHIER_LOIS``) ne sont pas écrits : leur
valeur par défaut est le tirage neutre de cfd-dispersion, rappelé en commentaire.

Noms, ordre et types viennent des docstrings f2py. Un fichier existant qui
diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    p = sq.arguments_communs(__doc__.splitlines()[0])
    p.add_argument("--sortie", type=Path, default=None,
                   help=f"fichier écrit (défaut PYTHON/ + FICHIER_DEFAUTS de la classe, sinon {sq.YAML_DEFAUTS})")
    p.add_argument("--ecraser", action="store_true", help="remplacer un fichier existant qui diffère")
    args = p.parse_args(argv)
    ctx = sq.preparer(args)
    if isinstance(ctx, int):
        return ctx
    texte, a_renseigner = sq.yaml_defauts(ctx.init, ctx.valeurs, nom=ctx.nom_affiche,
                                          par_les_lois=ctx.par_les_lois, fichier_lois=ctx.fichier_lois)
    if a_renseigner:
        print(f"{a_renseigner} valeur(s) à renseigner (marquées « {sq.A_RENSEIGNER} »)", file=sys.stderr)
    sortie = args.sortie or sq.PYTHON / ctx.fichier_defauts
    return 0 if sq.ecrire_yaml(sortie, texte, ecraser=args.ecraser) else 1


if __name__ == "__main__":
    sys.exit(main())
