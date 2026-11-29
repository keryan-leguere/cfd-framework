"""Le test des formules, sur un faux code Python (pas de compilateur) : formules, symétries, attribution, pièces."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import glyphes_manquants_en_erreur
from rich.console import Console

from cfd_validation import (
    ErreurFormule,
    Formule,
    Symetrie,
    tirer_points,
    valider_formules,
    verifier_formules,
)
from cfd_validation.formules import nom_fichier

BORNES = {"a": (-2.0, 2.0), "b": (-1.0, 1.0), "k": (0, 1)}


def code(faute: bool = False) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """y = sonde + b avec sonde = 2a ; z = a·b ; avec ``faute``, y décalé de 1e-3 quand k = 1."""
    def evaluer(df: pd.DataFrame) -> pd.DataFrame:
        sortie = df.copy()
        sortie["sonde"] = 2.0 * df["a"]
        sortie["y"] = sortie["sonde"] + df["b"] + np.where((df["k"] == 1) & faute, 1e-3, 0.0)
        sortie["z"] = df["a"] * df["b"]
        return sortie
    return evaluer


def points(n: int = 400) -> pd.DataFrame:
    return pd.DataFrame(tirer_points(BORNES, n, graine=3))


FORMULE_Y = Formule("Y", "y", attendu=lambda d: d["sonde"] + d["b"], expression="y = 2a + b", famille="reconstruction")
SYMETRIE = Symetrie("miroir", {"a": -1, "b": -1}, parites={"y": -1, "z": 1})


def test_tirer_points_hypercube_latin() -> None:
    """Un point par tranche de chaque entrée réelle ; les entiers à parts égales ; même graine, mêmes points."""
    p = tirer_points(BORNES, 100, graine=1)
    for nom in ("a", "b"):
        lo, hi = BORNES[nom]
        tranches = np.floor((p[nom] - lo) / (hi - lo) * 100).astype(int)
        assert sorted(tranches) == list(range(100))
    assert p["k"].dtype.kind == "i" and sorted(np.bincount(p["k"])) == [50, 50]
    np.testing.assert_array_equal(tirer_points(BORNES, 100, graine=1)["a"], p["a"])
    assert not np.array_equal(tirer_points(BORNES, 100, graine=2)["a"], p["a"])
    with pytest.raises(ValueError, match="invalides"):
        tirer_points({"x": (1.0, 0.0)}, 10)


def test_formule_et_symetrie_conformes() -> None:
    res = verifier_formules([FORMULE_Y], code(), points(), symetries=[SYMETRIE])
    assert res.conforme and res.bit_identique and res.verdict == "CONFORME — identique bit pour bit"
    assert [c.nom for c in res.controles] == ["Y", "miroir · y", "miroir · z"]
    assert res.familles == ["reconstruction", "symétrie"]
    sym = res.controle("miroir · y")
    assert sym.relation == "y(S·x) = −y(x)" and sym.transformation == "a → −a, b → −b"
    assert {"miroir_a", "miroir_b"} <= set(sym.resultats.columns)  # le point miroir, dans le CSV
    assert res.n_evaluations == 3 * 400


def test_formule_fausse_attribuee_a_son_entree() -> None:
    """L'échec ne touche que k = 1 : attribué à k, V = 1, rien aux autres entrées."""
    res = verifier_formules([FORMULE_Y], code(faute=True), points())
    c = res.controle("Y")
    assert not res.conforme and c.n_echecs == int((points()["k"] == 1).sum())
    assert [d.entree for d in c.dependances] == ["k"]
    d = c.dependances[0]
    assert d.v == pytest.approx(1.0) and d.niveau == "1" and d.taux == 1.0 and d.taux_ailleurs == 0.0
    assert res.motifs_non_conformite == [f"Y : {c.n_echecs}/400 hors tolérance, dépend de k (V = 1.00)"]


def test_symetrie_brisee_et_tolerance_declaree() -> None:
    """z déclaré impair alors qu'il est pair : échec ; une tolérance déclarée est gardée, avec sa justification."""
    fausse = Symetrie("miroir", {"a": -1}, parites={"z": 1}, rtol=1e-12, atol=1e-15, justification="arrondi")
    res = verifier_formules([], code(), points(), symetries=[fausse])
    c = res.controle("miroir · z")
    assert not c.conforme and c.tolerance.justification == "arrondi" and c.tolerance.origine == "declaree"
    fixee = Symetrie("pair en a à b nul", {"a": -1}, parites={"z": 1, "y": -1}, fixes={"b": 0.0})
    assert verifier_formules([], code(), points(), symetries=[fixee]).conforme  # z = a·0 = 0 : pair ; y = 2a : impair


def test_declarations_refusees() -> None:
    with pytest.raises(ErreurFormule, match="parité ±1"):
        Symetrie("s", {"a": -1}, parites={"y": 2})
    with pytest.raises(ErreurFormule, match="justification sans tolérance"):
        Formule("F", "y", attendu=lambda d: d["y"], justification="pourquoi pas")
    with pytest.raises(ErreurFormule, match="noms en double"):
        verifier_formules([FORMULE_Y, FORMULE_Y], code(), points())
    with pytest.raises(ErreurFormule, match=r"colonne 'inconnue' absente"):
        verifier_formules([Formule("F", "y", attendu=lambda d: d["inconnue"])], code(), points())
    with pytest.raises(ErreurFormule, match="w n'est pas une colonne rendue"):
        verifier_formules([Formule("F", "w", attendu=lambda d: d["y"])], code(), points())
    with pytest.raises(ErreurFormule, match="q n'est pas une entrée des points"):
        verifier_formules([], code(), points(), symetries=[Symetrie("s", {"q": -1}, parites={"y": 1})])


def test_sondes_nan_hors_tolerance() -> None:
    """Une sonde NaN contre un code fini : NON_FINI, marge infinie — jamais pris pour un accord."""
    def avec_nan(df: pd.DataFrame) -> pd.DataFrame:
        s = code()(df)
        s.loc[0, "sonde"] = math.nan
        return s
    res = verifier_formules([FORMULE_Y], avec_nan, points())
    c = res.controle("Y")
    assert c.n_echecs == 1 and c.resultats.loc[0, "statut"] == "NON_FINI" and math.isinf(c.max_marge)


def test_valider_formules_pieces(tmp_path: Path) -> None:
    pytest.importorskip("cfd_plot")
    console = Console(record=True, width=100)
    with glyphes_manquants_en_erreur():
        res = valider_formules([FORMULE_Y], code(faute=True), points(), symetries=[SYMETRIE], domaine=BORNES,
                               sortie=tmp_path, console=console, identifiant="FOR-TEST")
    sortie = console.export_text()
    assert "Test des formules FOR-TEST" in sortie and "L'échec dépend de k" in sortie and "Reconstruction" in sortie
    noms = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file())
    # la faute (+δ à k = 1) casse aussi l'imparité de y : y(S·x) = −y(x) + 2δ
    assert noms == ["FIGURES/01_synthese.svg", "FIGURES/02_marges.svg", "FIGURES/03_echec_01_Y.svg",
                    "FIGURES/03_echec_02_miroir_y.svg", "POINTS.csv",
                    "RESULTATS/01_Y.csv", "RESULTATS/02_miroir_y.csv", "RESULTATS/03_miroir_z.csv",
                    "formules.log", "resume.json"]
    resume = json.loads((tmp_path / "resume.json").read_text())
    assert resume["controle"] == "formules" and not resume["conforme"] and resume["points"] == 400
    assert resume["domaine"] == {"a": [-2.0, 2.0], "b": [-1.0, 1.0], "k": [0, 1]}
    journal = (tmp_path / "formules.log").read_text()
    assert "Pièces produites (SHA-256)" in journal and "RESULTATS/01_Y.csv" in journal
    assert res.fichiers[-1] == tmp_path / "formules.log"


def test_nom_fichier_translittere() -> None:
    assert nom_fichier("latérale · cy") == "laterale_cy" and nom_fichier("Cm au CDG") == "Cm_au_CDG"
