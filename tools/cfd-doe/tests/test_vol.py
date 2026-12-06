"""``VOL.yaml`` et ``cfd-doe vol`` sur le lot d'exemple de cfd-trajcast."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml

from cfd_doe.cli.main import main
from cfd_doe.data.vol import ErreurVol, charger_vol, vol_depuis_dict

cfd_trajcast = pytest.importorskip("cfd_trajcast")

from cfd_doe.data.lot import charger_lot  # noqa: E402
from cfd_doe.engine.domaine_vol import construire_domaine, ecrire_domaine  # noqa: E402

LOT = Path(cfd_trajcast.__file__).parent / "01_EXEMPLE" / "LOT.yaml"
MACH = [0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.7]


def _vol(dossier: Path, **plus: object) -> Path:
    contenu = {
        "nom": "essai",
        "lot": str(LOT),
        "grille": {
            "mach": MACH,
            "alpha": {"pas": 2.5},
            "beta": {"pas": 2.5},
            "DM": {"pas": 2.5},
            "DN": {"pas": 2.5},
        },
        "marge": {"alpha": 1, "beta": 1},
        "bandes": {"axe": "mach", "bornes": [0.1, 0.8, 1.2, 2.0, 3.0, 4.7]},
        "validation": {"tirages": 2, "appris": [6, 18]},
        **plus,
    }
    p = dossier / "VOL.yaml"
    p.write_text(yaml.safe_dump(contenu, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return p


@pytest.mark.parametrize(
    ("cle", "valeur", "message"),
    [
        ("inconnue", 1, "inconnue"),
        ("poids", "masse", "poids"),
        ("marge", {"gamma": 1}, "pas un axe"),
        ("grille", {"mach": [1, 0.5]}, "croissants"),
        ("grille", {"alpha": {"pas": 2.5, "de": 0}}, "vont ensemble"),
        ("grille", {"alpha": {"pas": 2.5, "valeurs": [0, 1]}}, "soit valeurs, soit pas"),
        ("bandes", {"axe": "NPR", "bornes": [0, 1]}, "pas un axe"),
        ("validation", {"tenus_a_l_ecart": 1.5}, "tenus_a_l_ecart"),
        ("hdr", [0.99, 2], "hdr"),
    ],
)
def test_vol_refuse(tmp_path: Path, cle: str, valeur: object, message: str) -> None:
    d = yaml.safe_load(_vol(tmp_path).read_text(encoding="utf-8"))
    d[cle] = valeur
    with pytest.raises(ErreurVol, match=message):
        vol_depuis_dict(d, tmp_path)


def test_lot_introuvable(tmp_path: Path) -> None:
    with pytest.raises(ErreurVol, match="introuvable"):
        vol_depuis_dict({"lot": "absent.yaml", "grille": {"mach": [0, 1]}}, tmp_path)


def test_domaine_sur_le_lot_d_exemple(tmp_path: Path) -> None:
    vol = charger_vol(_vol(tmp_path))
    lot = charger_lot(vol.lot, vol.base)
    assert lot.n_tirs == 24
    d = construire_domaine(vol, lot)
    # niveaux d'un pas : multiples du pas qui encadrent le lot
    alpha = d.grille.niveaux[1]
    assert alpha[0] <= lot["alpha"].min() and alpha[-1] >= lot["alpha"].max()
    assert np.allclose(alpha / 2.5, np.round(alpha / 2.5))
    noeuds = {c.methode: c.noeuds for c in d.comparaison}
    pave = noeuds["pavé global (grille complète)"]
    # l'ordre du §4.1 : pavé ≫ bandes ≫ cellules + marge > cellules > HDR 99,9 % > HDR 99 %
    assert pave > noeuds["pavés par bande de mach"] > noeuds["cellules visitées + marge"]
    assert noeuds["cellules visitées + marge"] > noeuds["cellules visitées"]
    assert noeuds["cellules visitées"] > noeuds["99,9 % du poids « impulsion »"]
    assert noeuds["99,9 % du poids « impulsion »"] > noeuds["99 % du poids « impulsion »"]
    assert noeuds["cellules visitées"] / pave < 0.01
    assert d.couverture_lot.instants == 1.0  # le lot ne s'extrapole jamais lui-même
    assert [p.n_appris for p in d.generalisation] == [6, 18]
    assert all(0.9 < p.instants <= 1 for p in d.generalisation)

    ecrits = {p.name for p, _ in ecrire_domaine(d, tmp_path / "S")}
    assert {"noeuds.csv", "cellules.csv", "comparaison.csv", "couverture.csv"} <= ecrits
    relus = np.loadtxt(tmp_path / "S" / "noeuds.csv", delimiter="\t", skiprows=1)
    assert relus.shape == (len(d.noeuds), 5)
    # chaque nœud relu tombe sur un niveau de la grille
    for k, niv in enumerate(d.grille.niveaux):
        assert np.isin(relus[:, k], niv).all()


def test_axe_absent_du_lot(tmp_path: Path) -> None:
    vol = charger_vol(_vol(tmp_path, grille={"mach": MACH, "Reynolds": [1, 2]}, marge={}))
    with pytest.raises(ErreurVol, match="Reynolds"):
        construire_domaine(vol, charger_lot(vol.lot, vol.base))


def test_axe_libre_npr(tmp_path: Path) -> None:
    vol = charger_vol(
        _vol(
            tmp_path,
            grille={
                "mach": MACH,
                "alpha": {"pas": 5},
                "NPR": [1, 3, 10, 30, 100, 300, 1000, 3000, 10000],
            },
            marge={},
        )
    )
    d = construire_domaine(vol, charger_lot(vol.lot, vol.base), avec_validation=False)
    assert d.grille.axes == ("mach", "alpha", "NPR")
    assert d.couverture_lot.instants == 1.0
    assert not d.generalisation


def test_cli_vol(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    chemin = _vol(tmp_path)
    assert main(["vol", str(chemin), "--sortie", str(tmp_path / "OUT"), "-v"]) == 0
    sortie = capsys.readouterr().out
    assert "Nœuds à calculer" in sortie and "Couverture de 6 tirs" in sortie
    assert "Cellules les plus lourdes" in sortie
    assert (tmp_path / "OUT" / "noeuds.csv").is_file()


def test_cli_vol_erreur(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p = tmp_path / "VOL.yaml"
    p.write_text("grille: {mach: [0, 1]}\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        main(["vol", str(p)])
    assert e.value.code == 1
    assert "lot" in capsys.readouterr().err


def test_cli_vol_figures(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pytest.importorskip("cfd_plot")
    import warnings

    chemin = _vol(tmp_path)
    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=".*Glyph.*")
        code = main(
            ["vol", str(chemin), "--sans-csv", "--figures", str(tmp_path / "F"), "--formats", "svg"]
        )
    assert code == 0
    assert {p.name for p in (tmp_path / "F").iterdir()} == {
        "01_noeuds.svg",
        "02_couverture.svg",
        "03_occupation.svg",
        "04_marges.svg",
        "05_hors_domaine.svg",
    }
