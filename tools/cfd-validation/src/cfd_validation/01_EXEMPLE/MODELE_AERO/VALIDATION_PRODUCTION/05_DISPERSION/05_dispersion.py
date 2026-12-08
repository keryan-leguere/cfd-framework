#!/usr/bin/env python3
"""Test des dispersions du modèle aéro (production) : les bonnes lois, et le modèle qui y répond.

    cd ../../PYTHON && bash construire.sh     # une fois
    cd ../VALIDATION_PRODUCTION/05_DISPERSION
    python 05_dispersion.py                    # 500 tirages des lois du modèle (lois_dispersion.yaml), 4 points de vol
    python 05_dispersion.py --tirages 2000     # un plus gros lot
    python 05_dispersion.py --graine 7         # un autre lot
    python 05_dispersion.py --polaires 100     # faisceaux de 100 tirages sur les polaires

Tout se règle dans ``../dispersion_modele.py`` ; les six contrôles sont dans
``../controle_dispersion.py``. Le code est toujours appelé tel quel : aucune
option ne modifie ni le tirage ni ses sorties. Nécessite cfd-dispersion (et
cfd-plot pour les figures). Voir ``README.md``.

Code de retour : 0 conforme, 2 non conforme, 1 erreur (module absent, option inconnue).
"""

from __future__ import annotations

import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION_PRODUCTION/ : tables_modele, dispersion_modele, controle_dispersion

import dispersion_modele as cfg  # noqa: E402
from tables_modele import PYTHON, analyseur, charger_modele, metadonnees  # noqa: E402


def main() -> int:
    p = analyseur(__doc__.splitlines()[0])
    p.add_argument("--tirages", type=int, default=cfg.N_TIRAGES, help=f"taille du lot (défaut {cfg.N_TIRAGES})")
    p.add_argument("--graine", type=int, default=cfg.GRAINE, help=f"graine du lot (défaut {cfg.GRAINE})")
    p.add_argument("--module", default="aerolib", help="module f2py à tester (défaut aerolib)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces (défaut SORTIE/nominal)")
    p.add_argument("--sans-figures", action="store_true", help="ne pas tracer les figures")
    p.add_argument("--polaires", type=int, default=cfg.N_POLAIRES, metavar="N",
                   help=f"tirages par faisceau des polaires dispersées (défaut {cfg.N_POLAIRES})")
    p.add_argument("--sans-polaires", action="store_true",
                   help="ni polaires dispersées ni leurs chiffres (~30 s de moins) ; --sans-figures les omet aussi")
    p.add_argument("--jobs", type=int, default=-1, help="processus pour les figures (défaut -1 : tous)")
    args = p.parse_args()
    if args.polaires < 1:
        print("erreur : --polaires doit valoir au moins 1", file=sys.stderr)
        return 1
    if args.tirages < 20:
        print("erreur : --tirages doit valoir au moins 20 (en deçà, rien ne se juge)", file=sys.stderr)
        return 1
    try:
        import controle_dispersion
    except ImportError as erreur:
        print(f"{erreur}\n  → pip install -e tools/cfd-dispersion", file=sys.stderr)
        return 1

    modele = charger_modele(args.module, args.dossier)
    if modele is None:
        return 1
    scenario = "nominal"
    try:
        conforme = controle_dispersion.executer(
            modele,
            sortie=args.sortie or ICI / "SORTIE" / scenario,
            identifiant="VAL-DSP-05",
            scenario=scenario,
            metadonnees=metadonnees(modele, scenario),
            n_tirages=args.tirages,
            graine=args.graine,
            figures=not args.sans_figures,
            jobs=args.jobs,
            polaires=not (args.sans_polaires or args.sans_figures),
            n_polaires=args.polaires,
        )
    except ValueError as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    return 0 if conforme else 2


if __name__ == "__main__":
    sys.exit(main())
