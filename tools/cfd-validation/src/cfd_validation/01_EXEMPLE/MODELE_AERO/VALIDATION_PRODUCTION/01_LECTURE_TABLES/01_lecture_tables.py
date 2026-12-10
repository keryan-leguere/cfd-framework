#!/usr/bin/env python3
"""Test de lecture de table du modèle aéro (production) : chaque nœud de chaque table, relu par le code.

    cd ../../PYTHON && bash construire.sh     # une fois : le module instrumenté (sondes /PROBE/)
    cd ../VALIDATION_PRODUCTION/01_LECTURE_TABLES
    python 01_lecture_tables.py                # les 15 tables, entrées libres aux défauts
    python 01_lecture_tables.py --combinaisons # + invariance : toutes les combinaisons des autres entrées
    python 01_lecture_tables.py --combinaisons 3            # chaque entrée bornée en 3 valeurs
    python 01_lecture_tables.py --combinaisons alpha=5 dm=0 # les défauts, alpha en 5, sans dm

Les tables sont déclarées dans ``../tables_modele.py`` : valeurs et grilles lues
dans le COMMON du code, sondes, passage aux entrées, conditions de lecture,
tolérances. Aucune option ne modifie ni la référence ni le code appelé : ce qui
est déclaré est exactement ce qui est vérifié. Voir ``README.md``.

Code de retour : 0 conforme, 2 non conforme, 1 erreur (module absent, option inconnue).
"""

from __future__ import annotations

import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION_PRODUCTION/ : tables_modele

from tables_modele import (  # noqa: E402
    DEFAUTS,
    PYTHON,
    ErreurModele,
    analyseur,
    charger_modele,
    declarer_tables,
    lire_combinaisons,
    metadonnees,
    option_combinaisons,
)

from cfd_validation import ErreurTable, valider_lecture_tables  # noqa: E402


def main() -> int:
    p = analyseur(__doc__.splitlines()[0])
    option_combinaisons(p)
    p.add_argument("--module", default=None, help="module f2py à tester (défaut : celui de la classe)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces (défaut SORTIE/<scénario>)")
    p.add_argument("--sans-figures", action="store_true", help="ne pas tracer la figure de synthèse")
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
        res = valider_lecture_tables(
            declarer_tables(modele),
            evaluer=modele.calcul_aero_elementaire,
            defauts=DEFAUTS,
            combinaisons=valeurs,
            identifiant="VAL-TAB-01",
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
