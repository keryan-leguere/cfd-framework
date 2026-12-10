#!/usr/bin/env python3
"""Test des dispersions du modèle aéro : les bonnes lois, et le modèle qui y répond.

    cd ../../PYTHON && bash construire.sh     # une fois
    cd ../VALIDATION/05_DISPERSION
    python 05_dispersion.py                    # 500 tirages des lois du modèle, 4 points de vol
    python 05_dispersion.py --tirages 2000     # un plus gros lot
    python 05_dispersion.py --graine 7         # un autre lot
    python 05_dispersion.py --polaires 100     # faisceaux de 100 tirages sur les polaires
    python 05_dispersion.py --defaut lois      # ET pris pour un écart-type au tirage : NON CONFORME
    python 05_dispersion.py --defaut modele    # le code applique F·(B + c) sur CZ : NON CONFORME

Tout se règle dans ``../dispersion_modele.py`` (points de vol, taille du lot,
tolérances) ; les six contrôles sont dans le paquet, ``valider_dispersion``.
Nécessite cfd-dispersion (et cfd-plot pour les figures). Voir ``README.md``.

Code de retour : 0 conforme, 2 non conforme, 1 erreur.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import pandas as pd

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION/ : tables_modele, dispersion_modele

import dispersion_modele as cfg  # noqa: E402
from tables_modele import (  # noqa: E402
    DEFAUTS,
    LIBELLES,
    POLAIRES,
    PYTHON,
    ModeleAeroElementaire,
    charger_modele,
    declarer_tables,
    metadonnees,
)

from cfd_validation import ErreurDispersion, valider_dispersion  # noqa: E402


def lois_et_sigma() -> dict[str, dict[str, float]]:
    """Démonstration : ET pris pour un écart-type (ET doublé), l'erreur la plus coûteuse."""
    return {c: {**loi, "Biais_ET": 2.0 * loi["Biais_ET"], "FE_ET": 2.0 * loi["FE_ET"]}
            for c, loi in cfg.DISPERSIONS.lues.table.items()}


def biais_dans_le_facteur(modele: ModeleAeroElementaire) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """Démonstration : un CZ dispersé en F·(B + c) au lieu de B + F·c, simulé sur la sonde du vrai code."""
    nominale, dispersee = cfg.DISPERSIONS.sondes["CZ"]

    def evaluer(points: pd.DataFrame) -> pd.DataFrame:
        sortie = modele.calcul_aero_elementaire(points)
        sortie[dispersee] = sortie["fcz"] * (sortie["bcz"] + sortie[nominale])
        return sortie

    return evaluer


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tirages", type=int, default=cfg.N_TIRAGES, help=f"taille du lot (défaut {cfg.N_TIRAGES})")
    p.add_argument("--graine", type=int, default=cfg.GRAINE, help=f"graine du lot (défaut {cfg.GRAINE})")
    p.add_argument("--defaut", choices=("lois", "modele"), default=None,
                   help="lois : ET doublé au tirage ; modele : CZ = F·(B + c) — verdict NON CONFORME")
    p.add_argument("--module", default=None, help="module f2py à tester (défaut : celui de la classe)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces (défaut SORTIE/<scénario>)")
    p.add_argument("--sans-figures", action="store_true", help="ne pas tracer les figures")
    p.add_argument("--polaires", type=int, default=cfg.N_POLAIRES, metavar="N",
                   help=f"tirages par faisceau des polaires dispersées (défaut {cfg.N_POLAIRES})")
    p.add_argument("--sans-polaires", action="store_true",
                   help="ni polaires dispersées ni leurs chiffres ; --sans-figures les omet aussi")
    p.add_argument("--jobs", type=int, default=-1, help="processus pour les figures (défaut -1 : tous)")
    args = p.parse_args()
    if args.polaires < 1:
        print("erreur : --polaires doit valoir au moins 1", file=sys.stderr)
        return 1

    modele = charger_modele(args.module, args.dossier)
    if modele is None:
        return 1
    scenario = f"defaut_{args.defaut}" if args.defaut else "nominal"
    sans_polaires = args.sans_polaires or args.sans_figures
    try:
        res = valider_dispersion(
            cfg.DISPERSIONS,
            evaluer=biais_dans_le_facteur(modele) if args.defaut == "modele" else modele.calcul_aero_elementaire,
            points_de_vol=cfg.POINTS_DE_VOL,
            lois_de_tirage=lois_et_sigma() if args.defaut == "lois" else None,
            n_tirages=args.tirages, graine=args.graine, methode=cfg.METHODE,
            alpha=cfg.ALPHA, **cfg.REPONSE, identification_rtol=cfg.IDENTIFICATION_RTOL,
            sorties=modele.colonnes_sortie,
            tables=declarer_tables(modele), defauts=DEFAUTS, table_de=cfg.TABLES, polaires=POLAIRES,
            n_polaires=0 if sans_polaires else args.polaires, libelles=LIBELLES,
            identifiant="VAL-DSP-05",
            metadonnees=metadonnees(modele, scenario),
            sortie=args.sortie or ICI / "SORTIE" / scenario,
            figures=not args.sans_figures, n_jobs=args.jobs, nettoyer=True,
        )
    except ErreurDispersion as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    return 0 if res.conforme else 2


if __name__ == "__main__":
    sys.exit(main())
