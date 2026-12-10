"""La règle de couches et le confinement des bibliothèques lourdes, vérifiés sur les imports (AST).

cli/     →  report, engine, data, core
report/  →          engine, data, core
engine/  →                  data, core
data/    →                        core
core/    →  math et numpy seulement

Chaque bibliothèque lourde ou optionnelle n'est importée que par un module : le
jour où elle manque ou change d'API, on sait où regarder.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "src" / "cfd_trajcast"

AUTORISE: dict[str, frozenset[str]] = {
    "core": frozenset(),
    "data": frozenset({"core"}),
    "engine": frozenset({"core", "data"}),
    "report": frozenset({"core", "data", "engine"}),
    "gui": frozenset({"core", "data", "engine", "report"}),
    "cli": frozenset({"core", "data", "engine", "report", "gui"}),
}
#: core ne connaît que NumPy.
PERMISES_DANS_CORE = {"numpy", "math", "dataclasses", "__future__", "collections", "typing", "functools"}
#: Les modules de l'interface : seuls à importer Qt.
_GUI = {p.relative_to(SOURCE).as_posix() for p in (SOURCE / "gui").glob("*.py")}
#: Bibliothèque → seuls modules (relatifs à SOURCE) autorisés à l'importer.
CONFINEES = {
    "PyQt5": _GUI,
    "qtpy": _GUI,
    "pyvistaqt": {"engine/rendu/pyvista_interactif.py", "gui/sonde_vtk.py"},
    "pyvista": {"engine/rendu/pyvista_.py", "engine/rendu/pyvista_interactif.py", "gui/sonde_vtk.py"},
    "vtk": {"engine/rendu/pyvista_.py", "engine/rendu/pyvista_interactif.py"},
    "vtkmodules": {"engine/rendu/pyvista_.py", "engine/rendu/pyvista_interactif.py"},
    "bpy": {"engine/rendu/blender.py"},
    "mathutils": {"engine/rendu/blender.py"},
    "matplotlib": {"engine/telemetrie.py", "engine/figure_ensemble.py", "engine/figure_vent.py",
                   "engine/vue3d_mpl.py", "engine/figures_lot.py", "engine/artistes_ensemble.py",
                   "engine/courbes.py", "gui/canevas.py"},
    "mpl_toolkits": {"engine/figure_ensemble.py", "engine/vue3d_mpl.py", "engine/artistes_ensemble.py"},
    "cfd_plot": {"engine/figure_ensemble.py"},
    "cascadio": {"data/maquette.py"},
    "trimesh": {"data/maquette.py"},
    "rocketpy": {"data/rocketpy_.py"},
    "rich": {"report/theme.py", "report/console.py", "report/rendu.py", "report/lot.py", "report/analyse.py",
             "cli/main.py"},
    "imageio_ffmpeg": {"engine/encodage.py", "engine/diagnostic.py"},
    "PIL": {"engine/encodage.py", "engine/montage.py", "engine/effets.py", "engine/decor_ensemble.py"},
}


def _modules() -> list[Path]:
    return sorted(
        p for p in SOURCE.rglob("*.py") if "__pycache__" not in p.parts and "01_EXEMPLE" not in p.parts
    )


def _couche(chemin: Path) -> str | None:
    parts = chemin.relative_to(SOURCE).parts
    return parts[0] if len(parts) > 1 and parts[0] in AUTORISE else None


def _imports(chemin: Path) -> list[str]:
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    noms: list[str] = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            noms += [a.name for a in noeud.names]
        elif isinstance(noeud, ast.ImportFrom) and noeud.module and noeud.level == 0:
            noms.append(noeud.module)
    return noms


@pytest.mark.parametrize("chemin", _modules(), ids=lambda p: str(p.relative_to(SOURCE)))
def test_couches(chemin: Path) -> None:
    couche = _couche(chemin)
    if couche is None:
        return
    permises = AUTORISE[couche] | {couche}
    fautifs = [
        n for n in _imports(chemin)
        if n.startswith("cfd_trajcast.") and n.split(".")[1] in AUTORISE and n.split(".")[1] not in permises
    ]
    assert not fautifs, f"{chemin.name} ({couche}) importe {fautifs}"


@pytest.mark.parametrize("chemin", _modules(), ids=lambda p: str(p.relative_to(SOURCE)))
def test_core_numpy_seulement(chemin: Path) -> None:
    if _couche(chemin) != "core":
        return
    fautifs = [
        n for n in _imports(chemin)
        if n.split(".")[0] not in PERMISES_DANS_CORE and not n.startswith("cfd_trajcast.core")
    ]
    assert not fautifs, f"{chemin.name} importe {fautifs}"


@pytest.mark.parametrize("chemin", _modules(), ids=lambda p: str(p.relative_to(SOURCE)))
def test_bibliotheques_confinees(chemin: Path) -> None:
    relatif = chemin.relative_to(SOURCE).as_posix()
    fautifs = [
        n for n in _imports(chemin)
        if n.split(".")[0] in CONFINEES and relatif not in CONFINEES[n.split(".")[0]]
    ]
    assert not fautifs, f"{relatif} importe {fautifs}"


@pytest.mark.parametrize("chemin", _modules(), ids=lambda p: str(p.relative_to(SOURCE)))
def test_docstring_et_annotations_reportees(chemin: Path) -> None:
    """Chaque module a une docstring ; s'il contient du code, il reporte ses annotations.

    Le report (``from __future__ import annotations``) permet d'écrire ``X | None``
    en restant compatible Python 3.9.
    """
    contenu = chemin.read_text(encoding="utf-8")
    arbre = ast.parse(contenu)
    assert ast.get_docstring(arbre), chemin.name
    if len(arbre.body) > 1:
        assert "from __future__ import annotations" in contenu, chemin.name


#: Bibliothèques de l'extra [rendu] : le noyau (lecture, analyse, CLI) doit s'en passer.
RENDU = ("pyvista", "vtk", "vtkmodules", "trimesh", "imageio", "imageio_ffmpeg", "PIL")


def test_noyau_importable_sans_extra_rendu() -> None:
    """``pip install cfd-trajcast`` sans ``[rendu]`` : package, données et CLI s'importent.

    C'est ce dont dépend cfd-doe. Les bibliothèques de rendu sont masquées
    (``sys.modules[nom] = None`` fait échouer tout ``import nom``) dans un processus neuf.
    """
    import subprocess
    import sys

    code = "\n".join([
        "import sys",
        *(f"sys.modules[{nom!r}] = None" for nom in RENDU),
        "import cfd_trajcast",
        "import cfd_trajcast.data.trajectoire, cfd_trajcast.data.configuration",
        "import cfd_trajcast.core.atmosphere, cfd_trajcast.cli.main",
        "cfd_trajcast.Trajectoire",
    ])
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr


def test_exports_paresseux_coherents() -> None:
    """``__all__`` (littéral, pour les outils) et la table des imports paresseux coïncident."""
    import cfd_trajcast

    assert sorted(cfd_trajcast.__all__) == sorted([*cfd_trajcast._EXPORTS, "__version__"])
    for nom in cfd_trajcast._EXPORTS:
        assert getattr(cfd_trajcast, nom) is not None
