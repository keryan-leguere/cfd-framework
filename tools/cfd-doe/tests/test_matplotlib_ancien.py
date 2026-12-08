"""Les figures se tracent aussi sur un Matplotlib antérieur à 3.7.

Retour utilisateur (E2E, partie 04) : ``cfd-doe domaine --figures`` s'arrêtait sur
« 'outside lower center' is not a valid value for loc », le placement ``outside``
des légendes de figure n'existant que depuis Matplotlib 3.7. On le simule ici :
``Figure.legend`` lève la même erreur pour tout ``loc`` en ``outside``, et chaque
commande qui trace des légendes de figure doit aboutir quand même.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from cfd_doe.cli.main import main
from cfd_doe.paths import EXEMPLE_DIR

pytest.importorskip("cfd_plot")


@pytest.fixture
def matplotlib_ancien(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """``Figure.legend`` comme avant 3.7 ; renvoie les ``loc`` réellement employés."""
    from matplotlib.figure import Figure

    origine = Figure.legend
    employes: list[str] = []

    def legend(self: Any, *args: Any, **kwargs: Any) -> Any:
        loc = kwargs.get("loc")
        if isinstance(loc, str) and loc.startswith("outside"):
            raise ValueError(f"{loc!r} is not a valid value for loc")
        employes.append(str(loc))
        return origine(self, *args, **kwargs)

    monkeypatch.setattr(Figure, "legend", legend)
    return employes


def test_domaine_figures(tmp_path: Path, matplotlib_ancien: list[str]) -> None:
    dossier = tmp_path / "F"
    etude = str(EXEMPLE_DIR / "ETUDE_FUSEE.yaml")
    assert main(["domaine", etude, "--figures", str(dossier)]) == 0
    assert {p.name for p in dossier.iterdir()} == {"domaine_reperes.svg", "domaine_braquages.svg"}
    assert "upper center" in matplotlib_ancien  # le repli a bien servi


def test_remplir_figures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, matplotlib_ancien: list[str]
) -> None:
    assert main(["exemple", str(tmp_path / "ex")]) == 0
    monkeypatch.chdir(tmp_path / "ex")
    assert main(["remplir", "REMPLISSAGE_FUSEE.yaml"]) == 0
    figures = list((tmp_path / "ex" / "DOE" / "FIGURES").glob("*.png"))
    assert len(figures) >= 4
    assert "upper center" in matplotlib_ancien
