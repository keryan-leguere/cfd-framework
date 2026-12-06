"""Contrôle qualitatif d'un jalon de la partie 3 : sorties à relire, rangées dans ``02_CONTROLE/<jalon>/``.

    python 02_CONTROLE/generer_controle.py --jalon P3

Chaque jalon écrit la sortie console (``console.txt``), les tableaux et les figures (SVG pour
le livrable, PNG pour la relecture), plus un ``MANIFESTE.txt`` qui dit quoi regarder. Seul le
manifeste est versionné. Demande cfd-trajcast (lot d'exemple) et cfd-plot (figures).
"""

from __future__ import annotations

import argparse
import io
import shutil
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from pathlib import Path

import yaml

ICI = Path(__file__).resolve().parent

#: Grille du document 03 (§4.1) : 18 niveaux de Mach, 2,5° sur les angles.
MACH = [0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.7]


def _lot_exemple() -> Path:
    import cfd_trajcast

    return Path(cfd_trajcast.__file__).parent / "01_EXEMPLE" / "LOT.yaml"


def controle_p3(sortie: Path) -> list[str]:
    from cfd_doe.cli.main import main

    vol = {
        "nom": "lot d'exemple de cfd-trajcast",
        "lot": str(_lot_exemple()),
        "grille": {
            "mach": MACH,
            "alpha": {"pas": 2.5},
            "beta": {"pas": 2.5},
            "DM": {"pas": 2.5},
            "DN": {"pas": 2.5},
        },
        "poids": "impulsion",
        "hdr": [0.99, 0.999],
        "marge": {"alpha": 1, "beta": 1},
        "bandes": {"axe": "mach", "bornes": [0.1, 0.8, 1.2, 2.0, 3.0, 4.7]},
        "validation": {"tenus_a_l_ecart": 0.25, "tirages": 5, "graine": 0},
    }
    chemin = sortie / "VOL.yaml"
    chemin.write_text(yaml.safe_dump(vol, allow_unicode=True, sort_keys=False), encoding="utf-8")
    tampon = io.StringIO()
    import os

    os.environ["COLUMNS"] = "100"
    with redirect_stdout(tampon):
        code = main(
            [
                "vol",
                str(chemin),
                "-v",
                "--sortie",
                str(sortie / "DOMAINE_VOL"),
                "--figures",
                str(sortie / "FIGURES"),
                "--formats",
                "svg",
                "png",
            ]
        )
    (sortie / "console.txt").write_text(tampon.getvalue(), encoding="utf-8")
    return [
        f"code de sortie : {code}",
        "console.txt : rapport de cfd-doe vol -v (grille, nœuds par description, couverture)",
        "DOMAINE_VOL/ : noeuds.csv, cellules.csv, comparaison.csv, couverture.csv, hors_domaine.csv",
        "FIGURES/01_noeuds : l'ordre pavé ≫ bandes ≫ cellules + marge > cellules > HDR, échelle log",
        "FIGURES/02_couverture : la couverture monte-t-elle encore au plus grand lot appris ?",
        "FIGURES/03_occupation : chaque instant gris est-il dans une cellule teintée ; les nœuds",
        "  vermillon encadrent-ils les cellules visitées (marge α, β d'une cellule) ?",
    ]


JALONS: dict[str, Callable[[Path], list[str]]] = {"P3": controle_p3}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jalon", required=True, choices=sorted(JALONS))
    args = parser.parse_args()
    sortie = ICI / args.jalon
    manifeste = sortie / "MANIFESTE.txt"
    garde = manifeste.read_text(encoding="utf-8") if manifeste.is_file() else None
    if sortie.exists():
        shutil.rmtree(sortie)
    sortie.mkdir(parents=True)
    lignes = JALONS[args.jalon](sortie)
    manifeste.write_text(
        f"Jalon {args.jalon} — régénérer : python 02_CONTROLE/generer_controle.py --jalon {args.jalon}\n\n"
        + "\n".join(lignes)
        + "\n",
        encoding="utf-8",
    )
    del garde
    print(manifeste.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
