"""Les dispersions hors du code : ``Dispersions`` (lois, tirages, sondes) et ``valider_dispersion`` (C1 à C6).

Le « code » est ici une fonction Python de quelques lignes : deux coefficients, l'un
avec biais et facteur, l'autre avec un facteur seul, encadrés de leurs sondes. Le
Fortran compilé est éprouvé par ``test_modele_aero.py``.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from cfd_validation import Dispersions, ErreurDispersion, valider_dispersion

LOIS = """\
convention: lineaire
lois:
  CA: {arg_biais: bca,  arg_fe: fca, Biais_Type: 5, Biais_M: 0.0, Biais_ET: 0.02, FE_Type: 6, FE_M: 1.0, FE_ET: 0.1}
  CN: {arg_biais: null, arg_fe: fcn, Biais_Type: 1, Biais_M: 0.0, Biais_ET: 0.0,  FE_Type: 3, FE_M: 1.0, FE_ET: 0.2}
"""
NEUTRE = {"bca": 0.0, "fca": 1.0, "fcn": 1.0}
POINTS = {"P1": {"mach": 0.5, "alpha": 2.0}, "P2": {"mach": 0.8, "alpha": -4.0}, "P3": {"mach": 1.2, "alpha": 8.0}}


@pytest.fixture
def lois(tmp_path: Path) -> Path:
    fichier = tmp_path / "lois.yaml"
    fichier.write_text(LOIS, encoding="utf-8")
    return fichier


@pytest.fixture
def dispersions(lois: Path) -> Dispersions:
    return Dispersions(lois)


def code(entrees: pd.DataFrame, *, ca: Callable[..., Any] | None = None) -> pd.DataFrame:
    """Un code dispersé : c' = B + F · c, une sonde avant, une sonde après ; arguments absents au neutre."""
    d = entrees.copy()
    for nom, v in NEUTRE.items():
        d[nom] = d.get(nom, v)
    d["valid_dsp_ca_nom"] = 0.3 + 0.1 * d["mach"]
    d["valid_dsp_cn_nom"] = 0.05 * d["alpha"]
    d["valid_dsp_ca"] = (ca or (lambda b, f, c: b + f * c))(d["bca"], d["fca"], d["valid_dsp_ca_nom"])
    d["valid_dsp_cn"] = d["fcn"] * d["valid_dsp_cn_nom"]
    d["ca"], d["cn"] = d["valid_dsp_ca"], d["valid_dsp_cn"]
    return d


# --------------------------------------------------------------------------
# Le fichier des lois (sans cfd-dispersion)
# --------------------------------------------------------------------------


def test_lues(dispersions: Dispersions, lois: Path) -> None:
    assert dispersions and dispersions.convention == "lineaire"
    assert dispersions.correspondance == {"CA": ("bca", "fca"), "CN": (None, "fcn")}
    assert dispersions.arguments == ("bca", "fca", "fcn")
    assert dispersions.sondes["CA"] == ("valid_dsp_ca_nom", "valid_dsp_ca")
    assert set(dispersions.lues.table["CA"]) == {"Biais_Type", "Biais_M", "Biais_ET", "FE_Type", "FE_M", "FE_ET"}
    assert dispersions.lues is dispersions.lues  # lu une fois
    lois.write_text(LOIS.replace("FE_ET: 0.1}", "FE_ET: 0.3}"), encoding="utf-8")
    assert dispersions.lues.table["CA"]["FE_ET"] == 0.3  # relu quand le contenu change


def test_correlation_lue(lois: Path) -> None:
    lois.write_text(LOIS + "correlation:\n  CA, CN: 0.6\n", encoding="utf-8")
    assert Dispersions(lois).lues.correlation == {("CA", "CN"): 0.6}


_L = "Biais_Type: 1, Biais_M: 0, Biais_ET: 0, FE_Type: 2, FE_M: 1, FE_ET: 0"


@pytest.mark.parametrize(("texte", "motif"), [
    ("convention: lineaire\n", "section « lois »"),
    ("lois: {}\n", "section « lois »"),
    (f"lois: {{A: {{arg_biais: null, arg_fe: fa, {_L}}}}}\nautre: 1\n", "inconnue.*autre"),
    (f"lois: {{A: {{arg_fe: fa, {_L}}}}}\n", "arg_biais"),
    (f"lois: {{A: {{arg_biais: ba, arg_fe: null, {_L}}}}}\n", "arg_fe ne peut pas"),
    (f"lois: {{A: {{arg_biais: null, arg_fe: 3, {_L}}}}}\n", "argument 3"),
    ("lois: {A: {arg_biais: null, arg_fe: fa, Biais_Type: 3, Biais_M: 0, Biais_ET: 0.1, FE_Type: 2, FE_M: 1, FE_ET: 0}}\n",
     "biais est demandé"),
    (f"lois:\n  A: {{arg_biais: null, arg_fe: fa, {_L}}}\n  B: {{arg_biais: null, arg_fe: fa, {_L}}}\n",
     "fa reçoit lois.A et lois.B"),
    (f"convention: 3\nlois: {{A: {{arg_biais: null, arg_fe: fa, {_L}}}}}\n", "convention = 3"),
    ("lois: {A\n", "illisible"),
])
def test_fichier_refuse(lois: Path, texte: str, motif: str) -> None:
    lois.write_text(texte, encoding="utf-8")
    with pytest.raises(ErreurDispersion, match=motif):
        _ = Dispersions(lois).lues


def test_fichier_absent_nomme(tmp_path: Path) -> None:
    with pytest.raises(ErreurDispersion, match=r"rien\.yaml introuvable"):
        _ = Dispersions(tmp_path / "rien.yaml").lues


def test_sans_dispersion() -> None:
    """``Dispersions(None)`` : rien n'est ajouté nulle part, un tirage est refusé."""
    vide, df = Dispersions(None), pd.DataFrame({"mach": [0.5]})
    assert not vide and vide.correspondance == {} and vide.arguments == () and vide.sondes == {}
    assert vide.completer({"xref": 1.0}) == {"xref": 1.0} and vide.tirage_neutre() == {}
    assert vide.croiser(df) is df
    with pytest.raises(ErreurDispersion, match="sans dispersion"):
        vide.croiser(df, 3)
    with pytest.raises(ErreurDispersion, match="sans dispersion"):
        _ = vide.convention


def test_cfd_dispersion_absent(dispersions: Dispersions, monkeypatch: pytest.MonkeyPatch) -> None:
    """Lire le fichier, poser le numéro 0 : sans cfd-dispersion. Tirer : l'erreur dit quoi installer."""
    monkeypatch.setitem(sys.modules, "cfd_dispersion", None)
    assert dispersions.arguments and dispersions.croiser(pd.DataFrame({"mach": [0.5]}))["tirage"].tolist() == [0]
    for demande in (dispersions.tirage_neutre, lambda: dispersions.croiser(pd.DataFrame({"mach": [0.5]}), 2)):
        with pytest.raises(ErreurDispersion, match="pip install"):
            demande()


# --------------------------------------------------------------------------
# Tirages
# --------------------------------------------------------------------------


def test_tirage_neutre_et_completer(dispersions: Dispersions) -> None:
    pytest.importorskip("cfd_dispersion")
    assert dispersions.tirage_neutre() == NEUTRE
    assert dispersions.completer({"xref": 1.0}) == {"xref": 1.0, **NEUTRE}
    with pytest.raises(ErreurDispersion, match="fca : valeur écrite"):
        dispersions.completer({"fca": 1.0})


def test_croiser(dispersions: Dispersions) -> None:
    """Chaque ligne × chaque tirage, tirage en boucle externe ; même lot partout ; graine reproductible."""
    pytest.importorskip("cfd_dispersion")
    df = pd.DataFrame({"mach": [0.5, 0.8]}, index=["a", "b"])
    lot = dispersions.croiser(df, 5, graine=3)
    assert lot["tirage"].tolist() == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4] and lot["mach"].tolist() == [0.5, 0.8] * 5
    assert (lot.groupby("tirage")[["bca", "fca", "fcn"]].nunique() == 1).all().all() and lot["fca"].nunique() == 5
    pd.testing.assert_frame_equal(dispersions.croiser(df, 5, graine=3), lot)
    assert not dispersions.croiser(df, 5, graine=4)["fca"].equals(lot["fca"])
    neutre = dispersions.croiser(df)
    assert list(neutre.columns) == ["mach", "tirage"] and list(neutre.index) == ["a", "b"] and "tirage" not in df
    numerote = df.assign(tirage=7)
    assert dispersions.croiser(numerote) is numerote  # déjà croisé par l'appelant


@pytest.mark.parametrize("n", [0, -1, 2.5, True, "3"])
def test_croiser_n_tirage_refuse(dispersions: Dispersions, n: Any) -> None:
    with pytest.raises(ErreurDispersion, match="entier ≥ 1"):
        dispersions.croiser(pd.DataFrame({"mach": [0.5]}), n)


@pytest.mark.parametrize("colonne", ["fca", "tirage"])
def test_croiser_colonne_deja_la(dispersions: Dispersions, colonne: str) -> None:
    with pytest.raises(ErreurDispersion, match=f"{colonne} déjà présente.*pas les deux"):
        dispersions.croiser(pd.DataFrame({"mach": [0.5], colonne: [1]}), 2)


def test_colonnes_du_tirage(dispersions: Dispersions) -> None:
    complet = {"CA": {"Biais": 0.01, "FE": 1.1}, "CN": {"Biais": 0.0, "FE": 0.9}}
    assert dispersions.colonnes_du_tirage(complet) == {"bca": 0.01, "fca": 1.1, "fcn": 0.9}
    with pytest.raises(ErreurDispersion, match=r"CN manquant\(s\)"):
        dispersions.colonnes_du_tirage({"CA": complet["CA"]})
    with pytest.raises(ErreurDispersion, match="CZ hors des lois"):
        dispersions.colonnes_du_tirage({**complet, "CZ": complet["CA"]})
    with pytest.raises(ErreurDispersion, match="qu'un facteur"):
        dispersions.colonnes_du_tirage({**complet, "CN": {"Biais": 0.1, "FE": 1.0}})


# --------------------------------------------------------------------------
# Vers cfd-dispersion
# --------------------------------------------------------------------------


def test_vers_cfd_dispersion(dispersions: Dispersions) -> None:
    """Renommés, pas recopiés ; sondes en plus si elles sont là ; exigées avec ``sondes=True``."""
    sortie = code(pd.DataFrame([{**p, "tirage": 0} for p in POINTS.values()]).assign(fca=1.2))
    plat = dispersions.vers_cfd_dispersion(sortie)
    assert not {"bca", "fca", "fcn"} & set(plat.columns) and plat["CA_FE"].tolist() == [1.2] * 3
    assert (plat["CN_Biais"] == 0.0).all()  # le code n'a qu'un facteur
    assert plat["CA"].equals(sortie["valid_dsp_ca"]) and plat["CA_nominal"].equals(sortie["valid_dsp_ca_nom"])
    assert "CA" not in dispersions.vers_cfd_dispersion(sortie, sondes=False)
    pd.testing.assert_frame_equal(dispersions.vers_cfd_dispersion(sortie, sondes=True), plat)
    autre = sortie.rename(columns={"valid_dsp_cn_nom": "valid_nom_cn"})  # les sondes d'un autre code
    assert "CN" not in dispersions.vers_cfd_dispersion(autre) and "CA" in dispersions.vers_cfd_dispersion(autre)
    with pytest.raises(ErreurDispersion, match=r"(?s)CN : valid_dsp_cn_nom.*valid_nom_cn"):
        dispersions.vers_cfd_dispersion(autre, sondes=True)
    with pytest.raises(ErreurDispersion, match=r"absente.*tirage"):
        dispersions.vers_cfd_dispersion(sortie.drop(columns="tirage"))


def test_noms_de_sondes_declares(lois: Path) -> None:
    d = Dispersions(lois, sonde_nominale="nom_{c}", sonde_dispersee="disp_{c}")
    assert d.sondes == {"CA": ("nom_ca", "disp_ca"), "CN": ("nom_cn", "disp_cn")}


# --------------------------------------------------------------------------
# valider_dispersion
# --------------------------------------------------------------------------


def _en_echec(res: Any) -> set[str]:
    return {c.code for c in res.controles if not c.conforme}


def test_code_conforme_et_pieces(dispersions: Dispersions, tmp_path: Path) -> None:
    pytest.importorskip("cfd_dispersion")
    sortie = tmp_path / "D"
    res = valider_dispersion(dispersions, code, POINTS, n_tirages=300, sortie=sortie, figures=False, afficher=False)
    assert res.conforme and [c.code for c in res.controles] == ["C1", "C2", "C3", "C4", "C5", "C6"]
    assert (res.controle("C4").detail["identiques"] == res.controle("C4").detail["n"]).all()  # au bit près
    assert len(res.appels) == 900 and len(res.tirages) == 300
    resume = json.loads((sortie / "resume.json").read_text(encoding="utf-8"))
    assert resume["conforme"] and resume["controle"] == "dispersion" and len(resume["controles"]) == 6
    journal = (sortie / "dispersion.log").read_text(encoding="utf-8")
    assert "Pièces produites (SHA-256)" in journal and "RESULTATS/C4_reponse.csv" in journal
    assert {p.name for p in (sortie / "RESULTATS").iterdir()} == {
        "tirages.csv", "appels.csv", "identifies.csv", "C1_lois_tirees.csv", "C2_lois_appliquees.csv",
        "C3_identification.csv", "C4_reponse.csv", "C5_loi_delivree.csv", "C6_neutre_nominal.csv"}


@pytest.mark.parametrize(("faute", "attendu"), [
    (lambda b, f, c: f * (b + c), {"C3", "C4"}),  # biais appliqué avant le facteur : la loi bouge peu ici
    (lambda b, f, c: b + 1.001 * f * c, {"C3", "C4"}),  # trop petit pour les lois, pas pour la réponse
])
def test_fautes_du_code(dispersions: Dispersions, faute: Any, attendu: set[str]) -> None:
    pytest.importorskip("cfd_dispersion")
    res = valider_dispersion(dispersions, lambda d: code(d, ca=faute), POINTS, n_tirages=300, sortie=None, afficher=False)
    assert attendu <= _en_echec(res) and not res.controle("C4").conforme and res.controle("C1").conforme


def test_et_pris_pour_sigma(dispersions: Dispersions) -> None:
    """L'erreur la plus coûteuse : le code répond bien, les lois tirées ne sont pas les bonnes."""
    pytest.importorskip("cfd_dispersion")
    doubles = {c: {**loi, "Biais_ET": 2 * loi["Biais_ET"], "FE_ET": 2 * loi["FE_ET"]}
               for c, loi in dispersions.lues.table.items()}
    res = valider_dispersion(dispersions, code, POINTS, n_tirages=300, lois_de_tirage=doubles, sortie=None, afficher=False)
    assert _en_echec(res) == {"C1", "C2", "C5"}


def test_nominale_qui_bouge(dispersions: Dispersions) -> None:
    """La sonde nominale posée après la dispersion : C6 le dit."""
    pytest.importorskip("cfd_dispersion")

    def apres(d: pd.DataFrame) -> pd.DataFrame:
        s = code(d)
        s["valid_dsp_ca_nom"] = s["valid_dsp_ca"]
        return s

    res = valider_dispersion(dispersions, apres, POINTS, n_tirages=200, sortie=None, afficher=False)
    assert "C6" in _en_echec(res)


@pytest.mark.parametrize(("points", "motif"), [
    ({"P1": POINTS["P1"]}, "au moins deux points"),
    ({n: {**p, "alpha": 0.0} for n, p in POINTS.items()}, "CN : valeur nominale nulle"),
    ({n: {**p, "mach": 0.5} for n, p in POINTS.items()}, "inséparables"),
    ({}, "aucun point"),
])
def test_points_de_vol_refuses(dispersions: Dispersions, points: Any, motif: str) -> None:
    pytest.importorskip("cfd_dispersion")
    with pytest.raises(ErreurDispersion, match=motif):
        valider_dispersion(dispersions, code, points, n_tirages=20, sortie=None, afficher=False)


def test_lot_trop_petit_refuse(dispersions: Dispersions) -> None:
    pytest.importorskip("cfd_dispersion")
    with pytest.raises(ErreurDispersion, match="en deçà de 20"):
        valider_dispersion(dispersions, code, POINTS, n_tirages=5, sortie=None, afficher=False)


def test_tolerance_declaree(dispersions: Dispersions) -> None:
    """Un code en FMA rate l'identité d'1 ULP : refusé par défaut, admis avec une tolérance déclarée."""
    pytest.importorskip("cfd_dispersion")
    fma = lambda d: code(d, ca=lambda b, f, c: np.nextafter(b + f * c, np.inf))  # noqa: E731
    strict = valider_dispersion(dispersions, fma, POINTS, n_tirages=50, sortie=None, afficher=False)
    assert not strict.controle("C4").conforme and strict.controle("C4").detail["ulp_max"].max() == 1.0
    admis = valider_dispersion(dispersions, fma, POINTS, n_tirages=50, rtol=2.3e-16, justification="FMA : 1 ULP",
                               sortie=None, afficher=False)
    assert admis.controle("C4").conforme
