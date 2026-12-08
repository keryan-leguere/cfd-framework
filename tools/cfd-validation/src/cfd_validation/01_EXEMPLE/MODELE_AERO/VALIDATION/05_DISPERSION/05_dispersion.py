#!/usr/bin/env python3
"""Test des dispersions du modèle aéro : les bonnes lois, et le modèle qui y répond.

    cd ../../PYTHON && bash construire.sh     # une fois
    cd ../VALIDATION/05_DISPERSION
    python 05_dispersion.py                    # 500 tirages des lois du modèle (lois_dispersion.yaml), 4 points de vol
    python 05_dispersion.py --tirages 2000     # un plus gros lot
    python 05_dispersion.py --graine 7         # un autre lot
    python 05_dispersion.py --polaires 100     # faisceaux de 100 tirages sur les polaires
    python 05_dispersion.py --defaut lois      # ET pris pour un écart-type au tirage : NON CONFORME
    python 05_dispersion.py --defaut modele    # le code applique F·(B + c) sur CZ : NON CONFORME

Tout se règle dans ``../dispersion_modele.py`` (lois reprises de la classe,
sondes, points de vol, taille du lot, tolérances) ; les contrôles sont dans
``../controle_dispersion.py``. Nécessite cfd-dispersion (et cfd-plot pour les
figures).

Code de retour : 0 conforme, 2 non conforme, 1 erreur.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION/ : tables_modele, dispersion_modele, controle_dispersion

import dispersion_modele as cfg  # noqa: E402
from tables_modele import PYTHON, ModeleAero, charger_modele, metadonnees  # noqa: E402

DEFAUTS_DEMO = ("lois", "modele")


def lois_et_sigma() -> dict[str, dict[str, float]]:
    """Démonstration : les lois relues avec ET pris pour un écart-type (ET doublé), l'erreur la plus coûteuse."""
    return {c: {**loi, "Biais_ET": 2.0 * loi["Biais_ET"], "FE_ET": 2.0 * loi["FE_ET"]} for c, loi in cfg.DICT_LAW.items()}


def biais_dans_le_facteur(modele: ModeleAero) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """Démonstration : un CZ dispersé en F·(B + c) au lieu de B + F·c, simulé sur la sonde du vrai code."""
    del modele

    def alterer(appels: pd.DataFrame) -> pd.DataFrame:
        appels = appels.copy()
        nominale, dispersee = cfg.SONDES["CZ"]
        appels[dispersee] = appels["fcz"] * (appels["bcz"] + appels[nominale])
        return appels

    return alterer


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tirages", type=int, default=cfg.N_TIRAGES, help=f"taille du lot (défaut {cfg.N_TIRAGES})")
    p.add_argument("--graine", type=int, default=cfg.GRAINE, help=f"graine du lot (défaut {cfg.GRAINE})")
    p.add_argument("--defaut", choices=DEFAUTS_DEMO, default=None,
                   help="lois : ET doublé au tirage ; modele : CZ = F·(B + c) — verdict NON CONFORME")
    p.add_argument("--module", default="aerolib", help="module f2py à tester (défaut aerolib)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces (défaut SORTIE/<scénario>)")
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
    scenario = f"defaut_{args.defaut}" if args.defaut else "nominal"
    options: dict[str, Any] = {}
    if args.defaut == "lois":
        options["lois_de_tirage"] = lois_et_sigma()
    elif args.defaut == "modele":
        options["alterer"] = biais_dans_le_facteur(modele)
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
            **options,
        )
    except ValueError as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    return 0 if conforme else 2


if __name__ == "__main__":
    sys.exit(main())
