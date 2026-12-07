"""Analyse d'un lot : bilans temps / impulsion, trim, ACP, figures, CLI."""

from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from cfd_trajcast.cli.main import EXIT_OK, main
from cfd_trajcast.data.lot import DeclarationLot, ErreurLot, Lot
from cfd_trajcast.engine.analyse_lot import analyser
from cfd_trajcast.engine.figure_ensemble import cfd_plot_disponible
from cfd_trajcast.paths import EXEMPLE_DIR

COLONNES = {"t": "time", "mach": "Mach", "altitude": "Altitude", "alpha": "alpha", "beta": "beta",
            "DM": "dm"}


def _lot(tmp: Path, n_tirs: int = 3) -> Lot:
    """Tirs synthétiques : montée puis descente du Mach, δm = −α exactement."""
    t = np.arange(0.0, 20.0, 0.5)
    for i in range(n_tirs):
        mach = 0.5 + 2.0 * np.sin(np.pi * t / 20.0) + 0.1 * i
        alpha = 10.0 * np.cos(np.pi * t / 10.0) + i
        pd.DataFrame({"time": t, "Mach": mach, "Altitude": 300.0 * t, "alpha": alpha,
                      "beta": 0.2 * alpha, "dm": -alpha}).to_csv(tmp / f"tir_{i}.csv", index=False)
    decl = DeclarationLot.depuis_dict(
        {"fichiers": "tir_*.csv", "colonnes": COLONNES, "phases": ["montée", "descente"],
         "evenements": {"seuils": [{"nom": "Mach max", "maximum": "mach"}]}}, tmp)
    return Lot.depuis_declaration(decl)


def test_bilans_somment_a_un(tmp_path: Path) -> None:
    a = analyser(_lot(tmp_path))
    for colonne in ("part_temps", "part_impulsion"):
        assert a.par_phase[colonne].sum() == pytest.approx(1.0)
        assert a.tranches_alphat[colonne].sum() == pytest.approx(1.0)
    assert a.tranches_alphat["part_temps_au_dessus"].iloc[0] == pytest.approx(1.0)
    assert a.impulsion_totale == pytest.approx(float((a.lot["qbar"] * a.lot["dt"]).sum()))


def test_evenement_extremum_et_phases(tmp_path: Path) -> None:
    lot = _lot(tmp_path)
    assert all(e[0].t == 10.0 for e in lot.evenements.values())  # sin maximal à t = 10 s
    assert set(analyser(lot).par_phase["phase"]) == {"montée", "descente"}


def test_extremum_au_bord_ignore(tmp_path: Path) -> None:
    t = np.arange(5.0)
    pd.DataFrame({"time": t, "Mach": t + 1, "Altitude": t, "alpha": t, "beta": t}).to_csv(
        tmp_path / "tir_0.csv", index=False)
    decl = DeclarationLot.depuis_dict(
        {"fichiers": "tir_*.csv", "colonnes": {k: v for k, v in COLONNES.items() if k != "DM"},
         "evenements": {"seuils": [{"nom": "Apogée", "maximum": "altitude"}]}}, tmp_path)
    lot = Lot.depuis_declaration(decl)
    assert lot.evenements["tir_0"] == ()
    assert any(c.code == "evenement_absent" for c in lot.constats)


def test_seuil_deux_formes_refuse(tmp_path: Path) -> None:
    with pytest.raises(ErreurLot, match="une seule"):
        DeclarationLot.depuis_dict(
            {"fichiers": "*.csv", "colonnes": COLONNES,
             "evenements": {"seuils": [{"nom": "x", "maximum": "mach", "condition": "mach > 1"}]}}, tmp_path)


def test_trim_exact(tmp_path: Path) -> None:
    (aj,) = analyser(_lot(tmp_path)).trim
    assert (aj.x, aj.y) == ("alpha", "DM")
    assert aj.pente == pytest.approx(-1.0) and aj.ordonnee == pytest.approx(0.0, abs=1e-9)
    assert aj.r2 == pytest.approx(1.0)
    assert aj.equation().startswith("δm = −1.000·α")


def test_acp_voit_les_correlations(tmp_path: Path) -> None:
    a = analyser(_lot(tmp_path))
    # β = 0,2 α et δm = −α : ces trois grandeurs n'apportent qu'une direction.
    assert a.variance_acp.sum() == pytest.approx(1.0)
    assert a.dimension_acp < len(a.variables_acp) - 1


def test_analyse_exemple() -> None:
    a = analyser(Lot.depuis_yaml(EXEMPLE_DIR / "LOT.yaml"))
    assert len(a.par_tir) == 24
    # Le constat du §2.4 de cfd-doe/00_DOC/03 : beaucoup de temps à forte incidence, peu d'impulsion.
    au_dessus_10 = a.tranches_alphat.set_index("alphat_bas").loc[10.0]
    assert au_dessus_10["part_temps_au_dessus"] > 0.2
    assert au_dessus_10["part_impulsion_au_dessus"] < 0.01
    assert {aj.y for aj in a.trim} == {"DM", "DN"}
    assert "NPR" in a.variables_acp


@pytest.mark.skipif(not cfd_plot_disponible(), reason="cfd-plot absent")
def test_figures_et_cli(tmp_path: Path) -> None:
    sortie = tmp_path / "ANALYSE"
    with warnings.catch_warnings():
        warnings.filterwarnings("error", category=UserWarning)  # glyphe manquant = erreur
        warnings.filterwarnings("ignore", category=DeprecationWarning)
        code = main(["analyser", str(EXEMPLE_DIR / "LOT.yaml"), "--sortie", str(sortie), "--formats", "svg"])
    assert code == EXIT_OK
    noms = sorted(p.name for p in (sortie / "FIGURES").iterdir())
    assert noms == ["01_historiques.svg", "02_mach_altitude.svg", "03_incidence_mach.svg",
                    "04_plan_alpha_beta.svg", "05_trim.svg", "06_temps_impulsion.svg", "07_acp.svg"]
    assert len(pd.read_csv(sortie / "lot_conditions.csv")) == 4698
    assert len(pd.read_csv(sortie / "par_tir.csv")) == 24


def _lot_scenarios(tmp: Path) -> Lot:
    """Deux scénarios de deux tirs, mis bout à bout ; le second vole plus vite."""
    t = np.arange(0.0, 20.0, 0.5)
    for nom, gain in (("SC_LENT", 1.0), ("SC_RAPIDE", 1.5)):
        morceaux = []
        for i in range(2):
            alpha = 5.0 * np.cos(np.pi * t / 10.0) + i
            morceaux.append(pd.DataFrame({
                "time": t, "Mach": gain * (0.5 + 2.0 * np.sin(np.pi * t / 20.0)),
                "Altitude": 300.0 * t, "alpha": alpha, "beta": 0.1 * alpha, "dm": -alpha}))
        pd.concat(morceaux).to_csv(tmp / f"{nom}.csv", index=False)
    decl = DeclarationLot.depuis_dict(
        {"fichiers": "SC_*.csv", "colonnes": COLONNES, "tirs_concatenes": True}, tmp)
    return Lot.depuis_declaration(decl)


def test_par_scenario(tmp_path: Path) -> None:
    a = analyser(_lot_scenarios(tmp_path))
    ps = a.par_scenario.set_index("scenario")
    assert list(ps.index) == ["SC_LENT", "SC_RAPIDE"]
    assert ps["tirs"].tolist() == [2, 2]
    assert ps["part_temps"].sum() == pytest.approx(1.0)
    assert ps["part_impulsion"].sum() == pytest.approx(1.0)
    # q̄ ∝ M² : le scénario rapide porte plus d'impulsion pour le même temps
    assert ps.loc["SC_RAPIDE", "part_impulsion"] > ps.loc["SC_LENT", "part_impulsion"]
    assert ps.loc["SC_RAPIDE", "mach_max"] == pytest.approx(1.5 * ps.loc["SC_LENT", "mach_max"])
    assert set(a.par_tir["scenario"]) == {"SC_LENT", "SC_RAPIDE"}


def test_par_scenario_vide_pour_un_seul_scenario(tmp_path: Path) -> None:
    assert analyser(_lot(tmp_path)).par_scenario.empty


@pytest.mark.skipif(not cfd_plot_disponible(), reason="cfd-plot absent")
def test_figure_scenarios_et_csv(tmp_path: Path) -> None:
    _lot_scenarios(tmp_path)
    (tmp_path / "LOT.yaml").write_text(
        "lot:\n  fichiers: SC_*.csv\n  tirs_concatenes: true\n"
        "  colonnes: {t: time, mach: Mach, altitude: Altitude, alpha: alpha, beta: beta, DM: dm}\n",
        encoding="utf-8")
    sortie = tmp_path / "A"
    with warnings.catch_warnings():
        warnings.filterwarnings("error", category=UserWarning)
        warnings.filterwarnings("ignore", category=DeprecationWarning)
        code = main(["analyser", str(tmp_path / "LOT.yaml"), "--sortie", str(sortie), "--formats", "svg"])
    assert code == EXIT_OK
    assert (sortie / "FIGURES" / "08_scenarios.svg").is_file()
    assert len(pd.read_csv(sortie / "par_scenario.csv")) == 2


def test_cli_sans_figures(tmp_path: Path) -> None:
    sortie = tmp_path / "A"
    assert main(["analyser", str(EXEMPLE_DIR / "LOT.yaml"), "--sortie", str(sortie), "--sans-figures"]) == EXIT_OK
    assert not (sortie / "FIGURES").exists()
    assert (sortie / "tranches_alphat.csv").is_file()


def test_classes_impulsion() -> None:
    """Le plus petit ensemble de cellules qui porte 50 %, puis 90, 99 % ; le reste ; les vides."""
    from cfd_trajcast.engine.figures_lot import classes_impulsion

    x = np.array([0.5, 1.5, 2.5, 3.5])
    y = np.full(4, 0.5)
    poids = np.array([9.0, 50.0, 1.0, 40.0])
    classes = classes_impulsion(x, y, poids, np.arange(6.0), np.array([0.0, 1.0]))
    assert classes[:, 0].tolist() == [2, 0, 3, 1, -1]
    # Une seule cellule chargée porte tout : classe 0, les autres vides.
    seule = classes_impulsion(np.array([0.5]), np.array([0.5]), np.array([1.0]),
                              np.arange(3.0), np.array([0.0, 1.0]))
    assert seule[:, 0].tolist() == [0, -1]
