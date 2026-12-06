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


def _executer(arguments: list[str], console: Path) -> int:
    """Lance la CLI cfd-doe, sortie console capturée (100 colonnes)."""
    import os

    from cfd_doe.cli.main import main

    os.environ["COLUMNS"] = "100"
    tampon = io.StringIO()
    with redirect_stdout(tampon):
        code = main(arguments)
    console.write_text(tampon.getvalue(), encoding="utf-8")
    return code


def controle_p4(sortie: Path) -> list[str]:
    """Le lot replié par la partie 1, en cartésien et en polaire, puis la partie 2 sur le masque."""
    lignes: list[str] = []
    for repere, grille, marge in (
        (
            "cartesien",
            {
                "alpha": {"pas": 2.5},
                "beta": {"pas": 2.5},
                "DM": {"pas": 2.5},
                "DN": {"pas": 2.5},
                "DL": {"pas": 2.5},
            },
            {"alpha": 1, "beta": 1},
        ),
        (
            "polaire",
            {
                "alphat": {"pas": 2.5},
                "phia": {"pas": 15},
                "DMB": {"pas": 2.5},
                "DNB": {"pas": 2.5},
                "DL": {"pas": 2.5},
            },
            {"alphat": 1, "phia": 1},
        ),
    ):
        dossier = sortie / repere.upper()
        dossier.mkdir()
        (dossier / "ETUDE.yaml").write_text(
            yaml.safe_dump(
                {
                    "etude": {"nom": "LOT_EXEMPLE"},
                    "trajectoire": "6DOF",
                    "geometrie": "cruciforme",
                    "repere": repere,
                },
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        vol = {
            "nom": f"lot d'exemple, repère {repere}",
            "lot": str(_lot_exemple()),
            "etude": "ETUDE.yaml",
            "grille": {"mach": MACH, **grille},
            "parametres": {"NPR": [1, 10, 100, 1000, 3000]},
            "poids": "impulsion",
            "hdr": [0.99, 0.999],
            "marge": marge,
            "validation": {"tenus_a_l_ecart": 0.25, "tirages": 3, "graine": 0},
        }
        chemin = dossier / "VOL.yaml"
        chemin.write_text(
            yaml.safe_dump(vol, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
        domaine = dossier / "DOMAINE_VOL"
        code_vol = _executer(
            [
                "vol",
                str(chemin),
                "-v",
                "--sortie",
                str(domaine),
                "--figures",
                str(dossier / "FIGURES_VOL"),
                "--formats",
                "svg",
                "png",
            ],
            dossier / "console_vol.txt",
        )
        # la partie 1 sur l'étude telle que cfd-doe vol l'a complétée (plages tirées du lot)
        etude_lot = yaml.safe_load((domaine / "REMPLISSAGE_VOL.yaml").read_text(encoding="utf-8"))[
            "etude"
        ]
        if isinstance(etude_lot, str):
            etude_lot = yaml.safe_load((domaine / etude_lot).read_text(encoding="utf-8"))
        (dossier / "ETUDE_LOT.yaml").write_text(
            yaml.safe_dump(etude_lot, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
        code_dom = _executer(
            [
                "domaine",
                str(dossier / "ETUDE_LOT.yaml"),
                "--verbose",
                "--figures",
                str(dossier / "FIGURES_PARTIE1"),
            ],
            dossier / "console_partie1.txt",
        )
        code_rem = _executer(
            [
                "remplir",
                str(domaine / "REMPLISSAGE_VOL.yaml"),
                "-v",
                "--sortie",
                str(dossier / "DOE"),
            ],
            dossier / "console_partie2.txt",
        )
        lignes.append(
            f"{repere} : codes de sortie vol {code_vol}, domaine {code_dom}, remplir {code_rem}"
        )
    lignes += [
        "",
        "Pour chaque repère (CARTESIEN/, POLAIRE/) :",
        "console_vol.txt : étude, groupe, plages tirées du lot ; ligne « sous-domaines de la",
        "  partie 1 » ≈ pavé / ordre du groupe ; ligne « masque » ≈ « cellules + marge » / ordre",
        "  du groupe ; NPR croisé (×5 sur toutes les lignes)",
        "DOMAINE_VOL/masque.csv : colonnes mach, NPR, variables du repère, sous_domaine",
        "DOMAINE_VOL/REMPLISSAGE_VOL.yaml : lisible, éditable, relance la partie 2 telle quelle",
        "ETUDE_LOT.yaml + console_partie1.txt : la partie 1 sur les plages tirées du lot",
        "console_partie2.txt : un plan « masque », autant de calculs que de lignes de masque.csv",
        "FIGURES_VOL/03_occupation : nuage **replié** (α ≥ 0 ou φa dans le secteur)",
        "FIGURES_PARTIE1/ : domaine de la partie 1, pour situer le domaine de vol",
        "DOE/ : doe.csv + figures de la partie 2 (zones calculé / déduit, points du masque)",
    ]
    return lignes


def controle_p5(sortie: Path) -> list[str]:
    """Le cas polaire de P4 avec deux niveaux de fidélité, coût, marges, revue, six figures."""
    (sortie / "ETUDE.yaml").write_text(
        yaml.safe_dump(
            {
                "etude": {"nom": "LOT_EXEMPLE"},
                "trajectoire": "6DOF",
                "geometrie": "cruciforme",
                "repere": "polaire",
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    vol = {
        "nom": "lot d'exemple, deux niveaux de fidélité",
        "lot": str(_lot_exemple()),
        "etude": "ETUDE.yaml",
        "grille": {
            "mach": MACH,
            "alphat": {"pas": 2.5},
            "phia": {"pas": 15},
            "DMB": {"pas": 2.5},
            "DNB": {"pas": 2.5},
            "DL": {"pas": 2.5},
        },
        "parametres": {"NPR": [1, 10, 100, 1000, 3000]},
        "poids": "impulsion",
        "hdr": [0.99, 0.999],
        "fidelite": {"fin": 0.99, "grossier": "tout"},
        "marge": {"alphat": 1, "phia": 1},
        "bandes": {"axe": "mach", "bornes": [0.1, 0.8, 1.2, 2.0, 3.0, 4.7]},
        "validation": {"tenus_a_l_ecart": 0.25, "tirages": 3, "graine": 0},
    }
    chemin = sortie / "VOL.yaml"
    chemin.write_text(yaml.safe_dump(vol, allow_unicode=True, sort_keys=False), encoding="utf-8")
    domaine = sortie / "DOMAINE_VOL"
    code_vol = _executer(
        [
            "vol",
            str(chemin),
            "-v",
            "--sortie",
            str(domaine),
            "--figures",
            str(sortie / "FIGURES"),
            "--formats",
            "svg",
            "png",
            "--revue",
        ],
        sortie / "console_vol.txt",
    )
    code_rem = _executer(
        ["remplir", str(domaine / "REMPLISSAGE_VOL.yaml"), "--sortie", str(sortie / "DOE")],
        sortie / "console_partie2.txt",
    )
    return [
        f"codes de sortie : vol {code_vol}, remplir {code_rem}",
        "",
        "console_vol.txt :",
        "  « niveau fin » < « niveau grossier » = « cellules visitées + marge » ;",
        "  Choix de la marge : la retenue est-elle au coude (au-delà, peu de couverture en plus) ?",
        "  Coût : nœuds par maillage (complet / demi / secteur), équivalents configuration complète",
        "DOMAINE_VOL/masque.csv : colonnes niveau et maillage ; cout.csv, marges.csv",
        "DOMAINE_VOL/revue.xlsx : 8 feuilles (Synthèse … Hors domaine), lisibles sans le reste",
        "DOMAINE_VOL/REMPLISSAGE_VOL.yaml : un plan factoriel par niveau (niveaux_masque)",
        "console_partie2.txt : plan fin = nœuds « fin », plan grossier = tout le masque",
        "FIGURES/04_marges : coût contre couverture de tirs non vus, par marge",
        "FIGURES/05_hors_domaine : les instants manqués sont-ils au bord (bas Mach, grands αt) ?",
        "FIGURES/06_masque : le niveau fin couvre-t-il le cœur de l'impulsion (Mach 2–4,7) ?",
    ]


JALONS: dict[str, Callable[[Path], list[str]]] = {
    "P3": controle_p3,
    "P4": controle_p4,
    "P5": controle_p5,
}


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
