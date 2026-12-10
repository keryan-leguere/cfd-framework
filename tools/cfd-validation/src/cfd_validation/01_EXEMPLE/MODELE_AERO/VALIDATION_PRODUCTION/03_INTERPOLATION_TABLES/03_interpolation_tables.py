#!/usr/bin/env python3
"""Test d'interpolation de table du modèle aéro (production) : entre les nœuds, le code interpole-t-il la table ?

    cd ../../PYTHON && bash construire.sh          # une fois
    cd ../VALIDATION_PRODUCTION/03_INTERPOLATION_TABLES
    python 03_interpolation_tables.py               # les 15 tables, ¼ ½ ¾ de chaque maille + centres, polaires
    python 03_interpolation_tables.py --jobs 1      # polaires tracées sur 1 processus (défaut : tous)
    python 03_interpolation_tables.py --combinaisons  # + chaque point rejoué pour les valeurs de defauts_calcul.yaml
    python 03_interpolation_tables.py --combinaisons 3 # chaque entrée bornée en 3 valeurs (polaires : aux défauts)

Les tables, leurs polaires et les libellés des axes sont déclarés dans
``../tables_modele.py``. Le code est toujours appelé tel quel : aucune option
ne remplace l'évaluateur. Voir ``README.md``.

Code de retour : 0 conforme, 2 non conforme, 1 erreur (module absent, option inconnue).
"""

from __future__ import annotations

import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION_PRODUCTION/ : tables_modele

from tables_modele import (  # noqa: E402
    DEFAUTS,
    LIBELLES,
    POLAIRES,
    PYTHON,
    ErreurModele,
    analyseur,
    charger_modele,
    declarer_tables,
    lire_combinaisons,
    metadonnees,
    option_combinaisons,
)

from cfd_validation import COURBES_MAX, ErreurTable, valider_interpolation_tables  # noqa: E402


def main() -> int:
    p = analyseur(__doc__.splitlines()[0])
    p.add_argument("--fractions", type=float, nargs="+", default=[0.25, 0.5, 0.75],
                   help="positions dans chaque maille, strictement entre 0 et 1 (défaut 0.25 0.5 0.75)")
    p.add_argument("--jobs", type=int, default=-1, help="processus pour tracer les polaires (défaut -1 : tous)")
    p.add_argument("--courbes-max", type=int, default=COURBES_MAX, metavar="N",
                   help=f"garde : une table dont les polaires dépasseraient N courbes est refusée "
                        f"(défaut {COURBES_MAX} ; restreindre plutôt par POLAIRES dans tables_modele.py)")
    p.add_argument("--sans-superposition", action="store_true",
                   help="ne pas tracer les figures superposées (fold « overlay » de batch_plot)")
    p.add_argument("--sans-cote-a-cote", action="store_true",
                   help="ne pas tracer les planches côte à côte (fold « subplot » de batch_plot)")
    option_combinaisons(p)
    p.add_argument("--module", default=None, help="module f2py à tester (défaut : celui de la classe)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces (défaut SORTIE/<scénario>)")
    p.add_argument("--sans-figures", action="store_true", help="ne pas tracer les polaires")
    args = p.parse_args()

    try:
        valeurs, scenario_comb = lire_combinaisons(args)
    except ErreurModele as erreur:  # avant tout chargement : une erreur d'appel, pas un verdict
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    modele = charger_modele(args.module, args.dossier)
    if modele is None:
        return 1
    scenario = scenario_comb or "nominal"
    try:
        res = valider_interpolation_tables(
            declarer_tables(modele),
            evaluer=modele.calcul_aero_elementaire,
            defauts=DEFAUTS,
            fractions=args.fractions,
            combinaisons=valeurs,
            polaires=POLAIRES,
            libelles=LIBELLES,
            superposer=not args.sans_superposition,
            courbes_max=args.courbes_max,
            cote_a_cote=not args.sans_cote_a_cote,
            n_jobs=args.jobs,
            identifiant="VAL-TAB-03",
            metadonnees=metadonnees(modele, scenario),
            sortie=args.sortie or ICI / "SORTIE" / scenario,
            figures=not args.sans_figures,
            nettoyer=True,
        )
    except ErreurTable as erreur:  # rien n'a été jugé : une erreur d'appel ou de déclaration
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    return 0 if res.conforme else 2


if __name__ == "__main__":
    sys.exit(main())
