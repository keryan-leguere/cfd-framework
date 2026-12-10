"""L'affichage d'un calcul : ``SuiviCalcul`` et les grandes lettres du nom du modèle."""

from __future__ import annotations

import io
import string
from collections.abc import Iterator

import pandas as pd
import pytest
from rich.console import Console

from cfd_validation import SuiviCalcul
from cfd_validation.report import suivi_calcul
from cfd_validation.report.banniere import grandes_lettres


@pytest.fixture(autouse=True)
def _rien_de_presente(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(suivi_calcul, "_PRESENTES", {})
    yield


def _console(**options: object) -> Console:
    return Console(file=io.StringIO(), width=100, highlight=False, **options)  # type: ignore[arg-type]


def _texte(c: Console) -> str:
    assert isinstance(c.file, io.StringIO)
    return c.file.getvalue()


DF = pd.DataFrame({"mach": [0.5, 0.5, 1.0, 1.0], "alpha": [-4.0, 8.0, -4.0, 8.0], "beta": 0.0, "xg": 1.2})


def _calculer(c: Console, df: pd.DataFrame = DF, **options: object) -> None:
    with SuiviCalcul("AERO", "2.1", "calcul", df, len(df), console=c, **options) as suivi:  # type: ignore[arg-type]
        suivi.avancer(len(df))
        suivi.bilan(df.assign(ierr=[0, 0, 2, 0]), {"ierr": {0: "nominal", 2: "hors grille"}}, resultats=[])


def test_entete_plan_et_bilan() -> None:
    c = _console()
    _calculer(c, module="/x/aerolib.so", note="non modélisé : Clr")
    t = _texte(c)
    assert "version 2.1" in t and "█" in t and "4 point(s)" in t and "−4 → 8" in t
    assert "xg = 1,2" in t and "1 autre(s) à 0" in t and "non modélisé : Clr" in t
    assert "✓ calcul : 4 calcul(s)" in t and "0 nominal × 3" in t and "2 hors grille × 1" in t
    assert "\n\n\n" not in t  # pas de barre, ni de vide à sa place, hors terminal


def test_entete_une_fois_plan_si_l_etude_change() -> None:
    c = _console()
    _calculer(c)
    _calculer(c)
    assert _texte(c).count("version 2.1") == 1 and _texte(c).count("4 point(s)") == 1 and _texte(c).count("✓") == 2
    with SuiviCalcul("AERO", "2.1", "calcul", DF, 12, n_tirage=3, console=c):
        pass
    assert "4 point(s) × 3 tirage(s) = 12 calculs" in _texte(c)
    with SuiviCalcul("AERO", "2.1", "calcul", DF, 4, module="/autre/aerolib.so", console=c):
        pass  # un second modèle du même nom se présente aussi
    assert _texte(c).count("version 2.1") == 2


def test_muet() -> None:
    c = _console()
    _calculer(c, actif=False)
    assert _texte(c) == ""


def test_interruption_annoncee_et_transmise() -> None:
    c = _console()
    with pytest.raises(ValueError, match="casse"), SuiviCalcul("AERO", "1", "calcul", DF, 4, console=c) as suivi:
        suivi.avancer(2)
        raise ValueError("casse")
    assert "✗" in _texte(c) and "✓" not in _texte(c)


def test_tableau_vide_et_noms_a_crochets() -> None:
    """Ni division par zéro, ni balise Rich lue dans un nom de colonne."""
    c = _console()
    with SuiviCalcul("A[red]", "1", "calcul", DF.iloc[:0].rename(columns={"mach": "[b]mach"}), 0, console=c) as suivi:
        suivi.bilan(DF.iloc[:0])
    with SuiviCalcul("A[red]", "1", "calcul", DF.rename(columns={"mach": "[b]mach"}), 4, console=c):
        pass
    assert "[b]mach" in _texte(c) and "A[red]" in _texte(c)


def test_barre_en_terminal() -> None:
    c = _console(force_terminal=True)
    _calculer(c)
    assert "100 %" in _texte(c)


def test_grandes_lettres() -> None:
    for blocs in (True, False):
        lignes = grandes_lettres("AERO_V2", 100, blocs=blocs)
        assert lignes and max(map(len, lignes)) <= 100
        assert len(lignes) == (3 if blocs else 5)
    assert set("".join(grandes_lettres("AB", 80, blocs=False))) <= {"#", " "}
    assert not grandes_lettres("UN_NOM_BEAUCOUP_TROP_LONG_POUR_TENIR", 40)  # trop large : le nom en clair suffit
    assert not grandes_lettres("é?", 80)  # pas dans la police
    for lettre in string.ascii_uppercase + string.digits:
        assert grandes_lettres(lettre, 80), lettre
