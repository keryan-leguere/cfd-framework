#!/usr/bin/env python3
"""Écrit PYTHON/exemple_pdv.yaml : des points de vol en paramètres standard (calcul_aero).

    python OUTILS/generer_yaml_calcul_aero.py --module aerolib --depuis modele_aero:ModeleAero
    python OUTILS/generer_yaml_calcul_aero.py ... --sortie /ailleurs/pdv.yaml --ecraser

Pour ``calcul_aero`` (``python calcul_yaml.py exemple_pdv.yaml``) : les
``PARAMETRES`` de la classe, tous obligatoires, au point de
``DEFAUTS_PARAMETRES`` ; les arguments des phases d'init en commentaire
(facultatifs : absents, ce sont les ``DEFAUTS`` de la classe). Puis un point de
référence et un balayage de la première clé autour de sa valeur, à ajuster.

Les paramètres sont ceux de la surcouche, pas du Fortran : ``--depuis`` est donc
obligatoire, et la classe doit avoir des ``PARAMETRES``. Avant d'écrire, le
script vérifie que ``vers_elementaire(DEFAUTS_PARAMETRES)`` redonne
``DEFAUTS_CALCUL`` — le point de départ est alors celui de
exemple_pdv_elementaire.yaml et de la validation ; sinon il n'écrit rien (code 1).
Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    p = sq.arguments_communs(__doc__.splitlines()[0])
    p.add_argument("--sortie", type=Path, default=sq.PYTHON / sq.YAML_CALCUL_AERO,
                   help=f"fichier écrit (défaut PYTHON/{sq.YAML_CALCUL_AERO})")
    p.add_argument("--ecraser", action="store_true", help="remplacer un fichier existant qui diffère")
    args = p.parse_args(argv)
    if not args.depuis:
        print("erreur : --depuis module:Classe est obligatoire (les PARAMETRES sont ceux de la classe)",
              file=sys.stderr)
        return 1
    ctx = sq.preparer(args)
    if isinstance(ctx, int):
        return ctx
    assert ctx.classe is not None
    if not ctx.parametres:
        print(f"erreur : {args.depuis} n'a pas de PARAMETRES (pas de surcouche calcul_aero) : "
              f"utiliser generer_yaml_elementaire.py", file=sys.stderr)
        return 1
    problemes = sq.verifier_parametres(ctx.classe, ctx.classe(ctx.module))
    if problemes:
        for probleme in problemes:
            print(f"✗ {args.depuis} : {probleme}", file=sys.stderr)
        print("rien d'écrit", file=sys.stderr)
        return 1
    texte = sq.yaml_calcul_aero(ctx.init, ctx.parametres, ctx.defauts_parametres, ctx.valeurs, nom=ctx.nom_affiche,
                               dispersion=bool(ctx.dispersion))
    a_renseigner = texte.count(sq.A_RENSEIGNER)
    if a_renseigner:
        print(f"{a_renseigner} valeur(s) à renseigner (marquées « {sq.A_RENSEIGNER} »)", file=sys.stderr)
    return 0 if sq.ecrire_yaml(args.sortie, texte, ecraser=args.ecraser) else 1


if __name__ == "__main__":
    sys.exit(main())
