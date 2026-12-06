"""Scénarios : un CSV par scénario, plusieurs tirs bout à bout ; chacun tenu à l'écart.

Le lot d'exemple de cfd-trajcast (24 tirs, un par fichier) est regroupé en trois fichiers de
huit tirs concaténés — le format des lots réels —, plus un quatrième, copie exacte du premier :
un scénario redondant doit être couvert à 100 % et ne demander aucun nœud en propre.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from cfd_doe.data.vol import charger_vol

cfd_trajcast = pytest.importorskip("cfd_trajcast")

from cfd_doe.cli.main import main  # noqa: E402
from cfd_doe.data.lot import charger_lot  # noqa: E402
from cfd_doe.engine.couverture import noeuds_du_lot  # noqa: E402
from cfd_doe.engine.domaine_vol import construire_domaine, ecrire_domaine  # noqa: E402

SOURCE = Path(cfd_trajcast.__file__).parent / "01_EXEMPLE" / "LOT"
CFD_PLOT = importlib.util.find_spec("cfd_plot") is not None


def _scenarios(dossier: Path) -> Path:
    tirs = sorted(SOURCE.glob("tir_*.csv"))
    groupes = {"SC_A": tirs[:8], "SC_B": tirs[8:16], "SC_C": tirs[16:], "SC_A_BIS": tirs[:8]}
    traj = dossier / "TRAJ"
    traj.mkdir()
    for nom, groupe in groupes.items():
        with (traj / f"{nom}.csv").open("w", encoding="utf-8") as f:
            for i, chemin in enumerate(groupe):
                lignes = chemin.read_text(encoding="utf-8").splitlines(keepends=True)
                f.writelines(lignes if i == 0 else lignes[1:])
    lot = {
        "lot": {
            "fichiers": "TRAJ/*.csv",
            "tirs_concatenes": True,
            "colonnes": {
                "t": "time",
                "mach": "Mach",
                "altitude": "Altitude",
                "alpha": "alpha",
                "beta": "beta",
                "DL": "dl",
                "DM": "dm",
                "DN": "dn",
            },
        }
    }
    (dossier / "LOT.yaml").write_text(yaml.safe_dump(lot), encoding="utf-8")
    vol: dict[str, Any] = {
        "nom": "scénarios",
        "lot": "LOT.yaml",
        "grille": {
            "mach": [0.1, 0.5, 0.9, 1.2, 2.0, 3.0, 4.0, 4.7],
            "alpha": {"pas": 5},
            "beta": {"pas": 5},
            "DM": {"pas": 5},
            "DN": {"pas": 5},
        },
        "parametres": {"NPR": [1, 1000]},
        "marge": {"alpha": 1},
        "validation": {"tirages": 1},
        "sortie": {"dossier": "SORTIE"},
    }
    chemin = dossier / "VOL.yaml"
    chemin.write_text(yaml.safe_dump(vol, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return chemin


@pytest.fixture(scope="module")
def cas(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    dossier = tmp_path_factory.mktemp("scenarios")
    vol = charger_vol(_scenarios(dossier))
    lot = charger_lot(vol.lot, vol.base)
    return construire_domaine(vol, lot), vol, lot


def test_lot_lu_par_scenario(cas) -> None:  # type: ignore[no-untyped-def]
    _, _, lot = cas
    assert lot.n_tirs == 32
    assert lot.noms_scenarios == ("SC_A", "SC_A_BIS", "SC_B", "SC_C")
    assert list(lot.tirs_du_scenario("SC_B")) == list(range(16, 24))


def test_une_ligne_par_scenario(cas) -> None:  # type: ignore[no-untyped-def]
    d, _, _ = cas
    assert [s.nom for s in d.scenarios] == ["SC_A", "SC_A_BIS", "SC_B", "SC_C"]
    for s in d.scenarios:
        assert s.tirs == 8 and s.couverture is not None
        assert 0.0 <= s.couverture.instants <= 1.0 and s.noeuds_propres >= 0
    assert sum(s.part_impulsion for s in d.scenarios) == pytest.approx(1.0)


def test_scenario_redondant_entierement_couvert(cas) -> None:  # type: ignore[no-untyped-def]
    d, _, _ = cas
    par_nom = {s.nom: s for s in d.scenarios}
    for nom in ("SC_A", "SC_A_BIS"):  # chacun est couvert par sa copie
        c = par_nom[nom].couverture
        assert c is not None and c.instants == 1.0 and c.impulsion == 1.0
        assert par_nom[nom].noeuds_propres == 0


def test_noeuds_propres_par_difference(cas) -> None:  # type: ignore[no-untyped-def]
    d, vol, _ = cas
    lot, grille = d.lot, d.grille
    marges = {grille.index(a): m for a, m in vol.marge.items()}
    tous = len(noeuds_du_lot(lot, grille, marges, vol.diagonales))
    autres = np.setdiff1d(np.arange(lot.n_tirs), lot.tirs_du_scenario("SC_B"))
    sans = len(noeuds_du_lot(lot.sous_lot(autres), grille, marges, vol.diagonales))
    par_nom = {s.nom: s for s in d.scenarios}
    assert par_nom["SC_B"].noeuds_propres == (tous - sans) * 2  # NPR croisé à 2 niveaux


def test_un_seul_scenario_aucune_ligne(tmp_path: Path) -> None:
    lot_yaml = Path(cfd_trajcast.__file__).parent / "01_EXEMPLE" / "LOT.yaml"
    vol = {
        "nom": "x",
        "lot": str(lot_yaml),
        "grille": {"mach": [0.1, 1.0, 4.7], "alpha": {"pas": 10}, "beta": {"pas": 10}},
        "validation": {"tirages": 1},
    }
    chemin = tmp_path / "VOL.yaml"
    chemin.write_text(yaml.safe_dump(vol), encoding="utf-8")
    v = charger_vol(chemin)
    assert construire_domaine(v, charger_lot(v.lot, v.base)).scenarios == ()


def test_ecrit_csv_et_revue(cas, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    d, _, _ = cas
    ecrire_domaine(d, tmp_path)
    lignes = (tmp_path / "scenarios.csv").read_text(encoding="utf-8").splitlines()
    assert lignes[0].split("\t")[:2] == ["scenario", "tirs"] and len(lignes) == 5
    openpyxl = pytest.importorskip("openpyxl")
    from cfd_doe.report.revue import ecrire_revue

    classeur = openpyxl.load_workbook(ecrire_revue(d, tmp_path / "revue.xlsx"))
    assert "Scénarios" in classeur.sheetnames
    assert classeur["Scénarios"].max_row == 5


@pytest.mark.skipif(not CFD_PLOT, reason="cfd-plot absent")
def test_cli_rapport_et_figure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import warnings

    vol = _scenarios(tmp_path)
    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=".*[Gg]lyph.*missing.*")
        assert main(["vol", str(vol), "--figures", "--formats", "svg"]) == 0
    assert "Scénarios : chacun tenu à l'écart" in capsys.readouterr().out
    assert (tmp_path / "SORTIE" / "FIGURES" / "07_scenarios.svg").is_file()
