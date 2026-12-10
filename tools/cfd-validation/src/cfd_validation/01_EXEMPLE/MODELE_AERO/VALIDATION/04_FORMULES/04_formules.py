#!/usr/bin/env python3
"""Test des formules du modèle aéro : le code calcule-t-il ce que dit sa spécification ?

    cd ../../PYTHON && bash construire.sh     # une fois
    cd ../VALIDATION/04_FORMULES
    python 04_formules.py                      # 2000 points tirés dans les bornes (et le domaine d'init)
    python 04_formules.py --points 20000       # plus de points
    python 04_formules.py --graine 7           # un autre tirage
    python 04_formules.py --defaut             # ΔCX_prop ajouté deux fois propulsion allumée : NON CONFORME

Les formules et les symétries sont déclarées dans ``../formules_modele.py`` :
dispersion de chaque valeur lue (AERDSP, B + F·table), reconstruction des
coefficients (somme des tables lues et dispersées, d'après les sondes, et
des incréments), transport des moments au CDG, efforts (amortissement compris),
domaine de vol, symétries latérale et longitudinale. Le code est appelé une fois sur des points tirés en hypercube
latin dans les bornes de ``3_DONNEES/defauts_calcul.yaml`` (les arguments d'init dans
``DOMAINE_INIT``), une fois de plus par symétrie, au point miroir. Un échec
est attribué aux entrées sur lesquelles il se concentre.

Code de retour : 0 conforme, 2 non conforme.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION/ : tables_modele, formules_modele

from formules_modele import (  # noqa: E402
    EFFORTS,
    GRAINE,
    POINTS,
    declarer_formules,
    declarer_symetries,
    points_formules,
)
from tables_modele import PYTHON, ModeleAeroElementaire, charger_modele, metadonnees  # noqa: E402

from cfd_validation import valider_formules  # noqa: E402


def propulsion_doublee(modele: ModeleAeroElementaire) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """Démonstration : un CX qui ajoute ΔCX_prop deux fois quand la propulsion est allumée.

    Simulé en Python sur la sortie du vrai code, comme le Fortran fautif le
    ferait : le CX faux est aussi celui que voient le transport et les efforts, si
    bien que Cm, Cn, fx, my et mz sont recalculés avec lui, dans l'ordre des
    opérations de AERCAL. Seule
    la reconstruction de CX échoue, sur les seuls points ipropu = 1 : le
    rapport l'attribue à ipropu.
    """
    def evaluer(points: pd.DataFrame) -> pd.DataFrame:
        s = modele.calcul_aero_elementaire(points)
        s["cx"] = s["cx"] + np.where(s["ipropu"] == 1, s["valid_dsp_dcxp"], 0.0)
        inverse = 1.0 / s["lref"]  # ULREF
        rx, ry, rz = ((s[r] - s[g]) * inverse for r, g in (("xref", "xg"), ("yref", "yg"), ("zref", "zg")))
        s["cm"] = (s["valid_dsp_cm"] + s["valid_dsp_dcmg"]) + rz * s["cx"] - rx * s["cz"]
        s["cn"] = s["valid_dsp_cn"] + rx * s["cy"] - ry * s["cx"]
        for effort in ("fx", "my", "mz"):
            s[effort] = EFFORTS[effort](s)
        return s

    return evaluer


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--points", type=int, default=POINTS, help=f"points tirés (défaut {POINTS})")
    p.add_argument("--graine", type=int, default=GRAINE, help=f"graine du tirage (défaut {GRAINE})")
    p.add_argument("--defaut", action="store_true",
                   help="ΔCX_prop ajouté deux fois propulsion allumée, simulé (verdict NON CONFORME)")
    p.add_argument("--module", default=None, help="module f2py à tester (défaut : celui de la classe)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces (défaut SORTIE/<scénario>)")
    p.add_argument("--sans-figures", action="store_true", help="ne pas tracer les figures")
    args = p.parse_args()
    if args.points < 1:
        print("erreur : --points doit valoir au moins 1", file=sys.stderr)
        return 1

    modele = charger_modele(args.module, args.dossier)
    if modele is None:
        return 1
    scenario = "defaut" if args.defaut else "nominal"
    points, domaine = points_formules(modele, args.points, args.graine)
    res = valider_formules(
        declarer_formules(),
        evaluer=propulsion_doublee(modele) if args.defaut else modele.calcul_aero_elementaire,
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
