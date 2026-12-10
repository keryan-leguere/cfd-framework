#!/usr/bin/env python3
"""Test des formules du modèle aéro (production) : le code calcule-t-il ce que dit sa spécification ?

    cd ../../PYTHON && bash construire.sh     # une fois
    cd ../VALIDATION_PRODUCTION/04_FORMULES
    python 04_formules.py                      # 2000 points tirés dans les bornes (et le domaine d'init)
    python 04_formules.py --points 20000       # plus de points
    python 04_formules.py --graine 7           # un autre tirage

Les formules et les symétries sont déclarées dans ``../formules_modele.py``.
Le code est toujours appelé tel quel : aucune option ne modifie ses sorties.
Voir ``README.md``.

Code de retour : 0 conforme, 2 non conforme, 1 erreur (module absent, option inconnue).
"""

from __future__ import annotations

import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION_PRODUCTION/ : tables_modele, formules_modele

from formules_modele import (  # noqa: E402
    GRAINE,
    POINTS,
    declarer_formules,
    declarer_symetries,
    points_formules,
)
from tables_modele import PYTHON, analyseur, charger_modele, metadonnees  # noqa: E402

from cfd_validation import valider_formules  # noqa: E402


def main() -> int:
    p = analyseur(__doc__.splitlines()[0])
    p.add_argument("--points", type=int, default=POINTS, help=f"points tirés (défaut {POINTS})")
    p.add_argument("--graine", type=int, default=GRAINE, help=f"graine du tirage (défaut {GRAINE})")
    p.add_argument("--module", default=None, help="module f2py à tester (défaut : celui de la classe)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces (défaut SORTIE/nominal)")
    p.add_argument("--sans-figures", action="store_true", help="ne pas tracer les figures")
    args = p.parse_args()
    if args.points < 1:
        print("erreur : --points doit valoir au moins 1", file=sys.stderr)
        return 1

    modele = charger_modele(args.module, args.dossier)
    if modele is None:
        return 1
    scenario = "nominal"
    points, domaine = points_formules(modele, args.points, args.graine)
    res = valider_formules(
        declarer_formules(),
        evaluer=modele.calcul_aero_elementaire,
        points=points,
        symetries=declarer_symetries(),
        domaine=domaine,
        identifiant="VAL-FOR-04",
        description=("Le modèle calcule ce que dit sa spécification : reconstruction des coefficients à partir "
                     "des tables lues, transport des moments au CDG, efforts et amortissement, domaine de vol, "
                     "symétries latérale et longitudinale."),
        metadonnees={**metadonnees(modele, scenario), "constantes": "tirées avec les autres arguments (DOMAINE_INIT)",
                     "tirage": f"hypercube latin, {args.points} points, graine {args.graine}"},
        sortie=args.sortie or ICI / "SORTIE" / scenario,
        figures=not args.sans_figures,
        nettoyer=True,
    )
    return 0 if res.conforme else 2


if __name__ == "__main__":
    sys.exit(main())
