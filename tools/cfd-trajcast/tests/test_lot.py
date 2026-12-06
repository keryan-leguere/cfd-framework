"""Lot de trajectoires (conditions de vol) : lecture, contrôles, événements, CLI."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from cfd_trajcast.cli.main import EXIT_CONTROLE, EXIT_ERREUR_ENTREE, EXIT_OK, main
from cfd_trajcast.core import conditions as cond
from cfd_trajcast.core.atmosphere import P0
from cfd_trajcast.data.constats import ERREUR
from cfd_trajcast.data.lot import DeclarationLot, ErreurLot, Lot, proposer_declaration
from cfd_trajcast.paths import EXEMPLE_DIR

COLONNES = {"t": "time", "mach": "Mach", "altitude": "Altitude", "alpha": "alpha", "beta": "beta"}


def _tir(t: np.ndarray, **autres: np.ndarray) -> pd.DataFrame:
    n = len(t)
    d = {"time": t, "Mach": np.linspace(0.3, 2.0, n), "Altitude": np.linspace(0, 5000, n),
         "alpha": np.linspace(-5, 10, n), "beta": np.linspace(2, -3, n)}
    d.update(autres)
    return pd.DataFrame(d)


def _decl(tmp: Path, **kw: object) -> DeclarationLot:
    d: dict[str, object] = {"fichiers": "tir_*.csv", "colonnes": dict(COLONNES)}
    d.update(kw)
    return DeclarationLot.depuis_dict(d, tmp)


# -- core/conditions -----------------------------------------------------------


def _phia_cfd_doe(alpha: float, beta: float) -> float:
    """Recopie littérale de cfd_doe.core.angles.vers_alphat_phia (référence de convention)."""
    a, b = math.radians(alpha), math.radians(beta)
    return math.degrees(math.atan2(math.sin(b), math.sin(a) * math.cos(b))) % 360.0


@pytest.mark.parametrize(("alpha", "beta"), [(5, 0), (0, 5), (-5, 0), (0, -5), (10, 10), (-20, 7), (3, -30)])
def test_phia_convention_cfd_doe(alpha: float, beta: float) -> None:
    assert cond.roulis_aerodynamique(alpha, beta) == pytest.approx(_phia_cfd_doe(alpha, beta), abs=1e-9)


def test_phia_nul_a_incidence_nulle_et_alphat() -> None:
    assert cond.roulis_aerodynamique(0.0, 0.0) == 0.0
    assert cond.incidence_totale(30.0, 0.0) == pytest.approx(30.0)
    assert cond.incidence_totale(0.0, -12.0) == pytest.approx(12.0)


def test_ecart_angulaire_replie() -> None:
    assert cond.ecart_angulaire(359.0, 1.0) == pytest.approx(-2.0)
    assert cond.ecart_angulaire(1.0, 359.0) == pytest.approx(2.0)
    assert cond.ecart_angulaire(0.0, 180.0) == pytest.approx(180.0)


def test_pas_temporels_somment_la_duree() -> None:
    t = np.array([0.0, 0.1, 0.5, 0.6, 2.0])
    dt = cond.pas_temporels(t)
    assert dt.sum() == pytest.approx(2.0)
    assert dt[0] == pytest.approx(0.05) and dt[2] == pytest.approx(0.25)


def test_pression_dynamique_niveau_mer() -> None:
    assert cond.pression_dynamique(1.0, 0.0) == pytest.approx(0.7 * P0)


# -- lecture -------------------------------------------------------------------


def test_lot_exemple() -> None:
    lot = Lot.depuis_yaml(EXEMPLE_DIR / "LOT.yaml")
    assert lot.n_tirs == 24 and lot.n_instants == 4698
    assert lot.braquages == ("DL", "DM", "DN")
    assert lot["dt"].sum() == pytest.approx(lot.duree().sum())
    for i in range(lot.n_tirs):
        t = lot["t"][lot.tir == i]
        assert lot.duree()[i] == pytest.approx(t[-1] - t[0])
    assert set(lot.vers_dataframe().columns) >= {"tir", "phase", "alphat", "qbar", "phia"}


def test_unites_converties(tmp_path: Path) -> None:
    t = np.arange(0.0, 5000.0, 1000.0)  # ms
    df = _tir(t)
    df["Altitude"] = df["Altitude"] / 1000  # km
    df["alpha"], df["beta"] = np.radians(df["alpha"]), np.radians(df["beta"])
    df.to_csv(tmp_path / "tir_1.csv", index=False)
    lot = Lot.depuis_declaration(_decl(tmp_path, unites={"t": "ms", "altitude": "km", "angle": "rad"}))
    assert lot["t"][-1] == pytest.approx(4.0)
    assert lot["altitude"][-1] == pytest.approx(5000.0)
    assert lot["alpha"][0] == pytest.approx(-5.0)


def test_plusieurs_tirs_par_fichier(tmp_path: Path) -> None:
    a, b = _tir(np.arange(5.0)), _tir(np.arange(7.0))
    a["run"], b["run"] = "A", "B"
    pd.concat([a, b]).to_csv(tmp_path / "tir_tous.csv", index=False)
    lot = Lot.depuis_declaration(_decl(tmp_path, colonne_tir="run"))
    assert lot.noms_tirs == ("A", "B")
    assert (lot.tir == 1).sum() == 7


def test_instants_incomplets_retires(tmp_path: Path) -> None:
    df = _tir(np.arange(6.0))
    df.loc[2, "beta"] = np.nan
    df.to_csv(tmp_path / "tir_1.csv", index=False)
    lot = Lot.depuis_declaration(_decl(tmp_path))
    assert lot.n_instants == 5
    assert any(c.code == "instants_incomplets" for c in lot.constats)


def test_temps_non_croissant_refuse(tmp_path: Path) -> None:
    _tir(np.array([0.0, 1.0, 1.0, 2.0])).to_csv(tmp_path / "tir_1.csv", index=False)
    with pytest.raises(ErreurLot, match="dupliqué"):
        Lot.depuis_declaration(_decl(tmp_path))


def test_phia_lu_controle(tmp_path: Path) -> None:
    df = _tir(np.arange(10.0))
    df["phi"] = cond.roulis_aerodynamique(df["alpha"], df["beta"])
    df.to_csv(tmp_path / "tir_1.csv", index=False)
    colonnes = {**COLONNES, "phia": "phi"}
    lot = Lot.depuis_declaration(_decl(tmp_path, colonnes=colonnes))
    assert not any(c.niveau == ERREUR for c in lot.constats)
    df["phi"] = (df["phi"] + 90.0) % 360.0  # autre convention
    df.to_csv(tmp_path / "tir_1.csv", index=False)
    lot = Lot.depuis_declaration(_decl(tmp_path, colonnes=colonnes))
    assert any(c.code == "phia_incoherent" and c.niveau == ERREUR for c in lot.constats)


def test_colonnes_libres_et_roles(tmp_path: Path) -> None:
    _tir(np.arange(4.0), NPR=np.array([5.0, 4.0, 1.0, 1.0]), X=np.ones(4)).to_csv(
        tmp_path / "tir_1.csv", index=False)
    lot = Lot.depuis_declaration(_decl(tmp_path, autres={"NPR": "axe"}))
    assert lot.axes_libres == ("NPR",)
    assert lot.roles_autres["X"] == "info"
    assert any(c.code == "colonne_non_declaree" for c in lot.constats)


@pytest.mark.parametrize(("d", "message"), [
    ({"fichiers": "*.csv", "colonnes": COLONNES, "inconnue": 1}, "clé"),
    ({"fichiers": "*.csv", "colonnes": {"t": "time"}}, "obligatoire"),
    ({"fichiers": "*.csv", "colonnes": COLONNES, "autres": {"NPR": "parametre"}}, "rôle"),
    ({"fichiers": "*.csv", "colonnes": COLONNES, "unites": {"t": "h"}}, "inconnue"),
    ({"fichiers": "*.csv", "colonnes": {**COLONNES, "vitesse": "V"}}, "rôle"),
    ({"fichiers": "*.csv", "colonnes": COLONNES,
      "evenements": {"seuils": [{"nom": "x", "condition": "NPR ~ 1"}]}}, "illisible"),
])
def test_declaration_refusee(tmp_path: Path, d: dict[str, object], message: str) -> None:
    with pytest.raises(ErreurLot, match=message):
        DeclarationLot.depuis_dict(d, tmp_path)


# -- événements, phases, domaine utile -------------------------------------------


def _lot_propulse(tmp: Path) -> None:
    t = np.arange(0.0, 10.0, 0.5)
    for i, fin in enumerate((3.0, 4.0)):
        npr = np.where(t < fin, 6.0, 1.0)
        _tir(t, NPR=npr).to_csv(tmp / f"tir_{i}.csv", index=False)


def test_evenements_par_seuil_et_phases(tmp_path: Path) -> None:
    _lot_propulse(tmp_path)
    lot = Lot.depuis_declaration(_decl(
        tmp_path, autres={"NPR": "axe"}, phases=["propulsé", "balistique"],
        evenements={"seuils": [{"nom": "Fin de propulsion", "condition": "NPR < 1.05"}]}))
    assert [e.t for e in lot.evenements["tir_0"]] == [3.0]
    assert lot.noms_phases == ("propulsé", "balistique")
    t0 = lot["t"][lot.tir == 0]
    assert (lot.phase[lot.tir == 0] == (t0 >= 3.0)).all()


def test_jusqu_a_coupe_le_domaine(tmp_path: Path) -> None:
    _lot_propulse(tmp_path)
    lot = Lot.depuis_declaration(_decl(
        tmp_path, autres={"NPR": "info"}, jusqu_a="Fin de propulsion",
        evenements={"seuils": [{"nom": "Fin de propulsion", "condition": "NPR < 1.05"}]}))
    assert lot["t"][lot.tir == 1].max() == 4.0
    assert lot["dt"][lot.tir == 1].sum() == pytest.approx(4.0)
    with pytest.raises(ErreurLot, match="inconnu"):
        Lot.depuis_declaration(_decl(tmp_path, jusqu_a="Apogée"))


def test_evenements_depuis_fichier(tmp_path: Path) -> None:
    _lot_propulse(tmp_path)
    (tmp_path / "evts.csv").write_text("tir,t,nom\ntir_0,2.0,Apogée\ntir_1,2.5,Apogée\n")
    lot = Lot.depuis_declaration(_decl(tmp_path, evenements={"fichier": "evts.csv"}))
    assert lot.evenements["tir_1"][0].t == 2.5
    assert lot.noms_phases == ("début", "après Apogée")


def test_phases_depuis_colonne(tmp_path: Path) -> None:
    t = np.arange(6.0)
    df = _tir(t)
    df["etat"] = ["rampe", "rampe", "propulse", "propulse", "balistique", "balistique"]
    df.to_csv(tmp_path / "tir_1.csv", index=False)
    lot = Lot.depuis_declaration(_decl(tmp_path, evenements={"colonne": "etat"}, jusqu_a="balistique"))
    assert lot.noms_phases == ("rampe", "propulse", "balistique")
    assert list(lot.phase) == [0, 0, 1, 1, 2]


def test_sous_lot(tmp_path: Path) -> None:
    lot = Lot.depuis_yaml(EXEMPLE_DIR / "LOT.yaml")
    sous = lot.sous_lot([5, 2])
    assert sous.noms_tirs == (lot.noms_tirs[5], lot.noms_tirs[2])
    assert sous.n_instants == int(np.isin(lot.tir, [2, 5]).sum())
    assert set(np.unique(sous.tir)) == {0, 1}


# -- proposition et CLI ----------------------------------------------------------


def test_proposer_declaration() -> None:
    fichiers = sorted((EXEMPLE_DIR / "LOT").glob("*.csv"))
    d, remarques = proposer_declaration(fichiers)
    assert d["lot"]["colonnes"] == {"t": "time", "mach": "Mach", "altitude": "Altitude", "alpha": "alpha",
                                    "beta": "beta", "phia": "phi", "DL": "dl", "DM": "dm", "DN": "dn"}
    assert set(d["lot"]["autres"]) == {"PARA1", "PARA2", "PARA3", "NPR"}
    assert not any("obligatoire" in r for r in remarques)


def test_cli_lot(tmp_path: Path) -> None:
    sortie = tmp_path / "lot.csv"
    assert main(["lot", str(EXEMPLE_DIR / "LOT.yaml"), "--csv", str(sortie)]) == EXIT_OK
    assert len(pd.read_csv(sortie)) == 4698
    assert main(["lot", "--proposer", str(EXEMPLE_DIR / "LOT" / "*.csv")]) == EXIT_OK
    assert main(["lot", str(tmp_path / "absent.yaml")]) == EXIT_ERREUR_ENTREE


def test_cli_lot_erreur_de_controle(tmp_path: Path) -> None:
    df = _tir(np.arange(10.0))
    df["phi"] = 123.0
    df.to_csv(tmp_path / "tir_1.csv", index=False)
    (tmp_path / "LOT.yaml").write_text(
        "lot:\n  fichiers: tir_*.csv\n  colonnes: {t: time, mach: Mach, altitude: Altitude,"
        " alpha: alpha, beta: beta, phia: phi}\n")
    assert main(["lot", str(tmp_path / "LOT.yaml")]) == EXIT_CONTROLE


# -- scénarios : un fichier par scénario, tirs mis bout à bout ----------------------


def _scenario(chemin: Path, n_tirs: int, durees: list[float] | None = None) -> None:
    """Tirs concaténés dans un seul fichier, le temps repartant de 0 à chaque tir."""
    morceaux = []
    for k in range(n_tirs):
        fin = (durees or [10.0] * n_tirs)[k]
        morceaux.append(_tir(np.arange(0.0, fin, 0.5)))
    pd.concat(morceaux).to_csv(chemin, index=False)


def test_tirs_concatenes_et_scenarios(tmp_path: Path) -> None:
    _scenario(tmp_path / "SC_A.csv", 3, [10.0, 12.0, 8.0])
    _scenario(tmp_path / "SC_B.csv", 2)
    decl = DeclarationLot.depuis_dict(
        {"fichiers": "SC_*.csv", "colonnes": dict(COLONNES), "tirs_concatenes": True}, tmp_path)
    lot = Lot.depuis_declaration(decl)
    assert lot.noms_tirs == ("SC_A:001", "SC_A:002", "SC_A:003", "SC_B:001", "SC_B:002")
    assert lot.noms_scenarios == ("SC_A", "SC_B")
    assert lot.scenarios == ("SC_A",) * 3 + ("SC_B",) * 2
    assert list(lot.duree()) == pytest.approx([9.5, 11.5, 7.5, 9.5, 9.5])
    assert list(lot.scenario_des_tirs()) == [0, 0, 0, 1, 1]
    df = lot.vers_dataframe()
    assert list(df.columns[:2]) == ["scenario", "tir"]
    sous = lot.sous_lot([4, 0])
    assert sous.scenarios == ("SC_B", "SC_A")


def test_tirs_concatenes_sans_option_refuse_avec_conseil(tmp_path: Path) -> None:
    _scenario(tmp_path / "tir_A.csv", 2)
    with pytest.raises(ErreurLot, match="tirs_concatenes: true"):
        Lot.depuis_declaration(_decl(tmp_path))


def test_tirs_concatenes_et_colonne_tir_exclusifs(tmp_path: Path) -> None:
    with pytest.raises(ErreurLot, match="s'excluent"):
        _decl(tmp_path, tirs_concatenes=True, colonne_tir="tir")
    with pytest.raises(ErreurLot, match="true ou false"):
        _decl(tmp_path, tirs_concatenes="oui")


def test_tirs_concatenes_nan_dans_le_temps_ne_coupe_pas(tmp_path: Path) -> None:
    df = _tir(np.arange(0.0, 5.0, 0.5))
    df.loc[3, "time"] = np.nan
    pd.concat([df, _tir(np.arange(0.0, 5.0, 0.5))]).to_csv(tmp_path / "tir_A.csv", index=False)
    lot = Lot.depuis_declaration(_decl(tmp_path, tirs_concatenes=True))
    assert lot.n_tirs == 2
    assert any(c.code == "instants_incomplets" for c in lot.constats)
