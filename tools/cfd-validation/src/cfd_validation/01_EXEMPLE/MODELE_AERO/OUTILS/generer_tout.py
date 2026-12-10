#!/usr/bin/env python3
"""Pose les fichiers d'un nouveau code dans PYTHON/, d'un coup ; il reste à remplir les marques.

    cd PYTHON && bash construire.sh moncode                      # 1. compiler SOURCES/
    python ../OUTILS/generer_tout.py --module moncode            # 2. voir ses routines
    python ../OUTILS/generer_tout.py --module moncode --calcul moncal \\
        --init monini moncfg mondsp --lois mondsp --nom MONCODE --ecraser      # 3. écrire

    1_ELEMENTAIRE/modele_aero_elementaire.py     complet
    1_ELEMENTAIRE/exemple_pdv_elementaire.yaml
    1_ELEMENTAIRE/exemple_elementaire.py
    2_SURCOUCHE/modele_aero.py                   forme standard, à relire : nez, domaines, signes
    2_SURCOUCHE/exemple_pdv.yaml
    2_SURCOUCHE/exemple_calcul_aero.py
    3_DONNEES/defauts_init.yaml                  valeurs À RENSEIGNER
    3_DONNEES/defauts_calcul.yaml                valeurs et domaines À RENSEIGNER
    3_DONNEES/lois_dispersion.yaml               lois à regrouper et À RENSEIGNER (avec --lois)

Ensuite : remplir les trois YAML de 3_DONNEES, puis ``python OUTILS/verifier_modele.py``,
qui dit ce qui manque encore. ``--destination`` écrit ailleurs que dans PYTHON/.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq


def main(argv: list[str] | None = None) -> int:
    p = sq.arguments_communs(__doc__.splitlines()[0])
    p.add_argument("--destination", type=Path, default=sq.PYTHON, help="dossier des trois sous-dossiers (défaut PYTHON/)")
    args = p.parse_args(argv)
    if not args.module:
        print("erreur : generer_tout.py est pour un code neuf : --module (et --calcul, --init, --lois).\n"
              "  Modèle en place : un générateur par fichier, ou verifier_modele.py", file=sys.stderr)
        return 1
    ctx = sq.preparer(args)
    if isinstance(ctx, int):
        return ctx
    produits = [p for p in sq.FICHIERS if p != "lois" or ctx.dispersion]
    cibles = {p: args.destination / sq.FICHIERS[p].relative_to(sq.PYTHON) for p in produits}
    textes = {p: sq.produire(p, ctx) for p in produits}
    if not args.ecraser:  # tout ou rien : pas de dossier à moitié remplacé
        bloques = [c for p, c in cibles.items() if c.exists() and c.read_text(encoding="utf-8") != textes[p]]
        if bloques:
            print("✗ existe(nt) et diffère(nt), rien n'est écrit (--ecraser pour remplacer) :", file=sys.stderr)
            for c in bloques:
                print(f"    {c}", file=sys.stderr)
            return 1
    for produit in produits:
        sq.ecrire(cibles[produit], textes[produit], ecraser=True)
    print()
    sq.imprimer_communs(ctx.blocs)
    print("\nEnsuite : remplir 3_DONNEES, puis python OUTILS/verifier_modele.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
