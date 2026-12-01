"""Tables au format N/TX/T et tables lues sous condition, sans compilateur.

Le « code » factice est la fonction multilinéaire exacte ; sous condition, il
ne lit la table que pour ``x > 0.5`` et rend une sonde NaN ailleurs, comme le
``IF (MACH .GT. MDCXB)`` de l'exemple.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from cfd_validation import (
    ErreurTable,
    TableReference,
    relire_tables,
    valider_lecture_tables,
    verifier_bornes,
    verifier_interpolation,
)
from cfd_validation.core.conditions import Condition, analyser_conditions, masque_conditions
from cfd_validation.engine.polaires import calculer_polaires

GX = np.array([0.0, 1.0, 3.0])
GY = np.array([-10.0, 0.0, 10.0, 20.0])
DEFAUTS = {"x": 1.0, "y": 0.0, "z": 0}


def f(x: Any, y: Any) -> Any:
    return 2.0 + 0.5 * x - 0.03 * y + 0.01 * x * y


V = f(GX[:, None], GY[None, :])


def code(seuil: float | None = 0.5, ailleurs: str = "nan") -> Callable[[pd.DataFrame], pd.DataFrame]:
    """Lit la table (exactement) pour x > seuil ; ailleurs NaN, ou une valeur fausse (``ailleurs="faux"``)."""

    def evaluer(df: pd.DataFrame) -> pd.DataFrame:
        x, y = df["x"].to_numpy(dtype=float), df["y"].to_numpy(dtype=float)
        s = f(x, y)
        if seuil is not None:
            s = np.where(x > seuil, s, np.nan if ailleurs == "nan" else s + 1.0)
        return df.assign(s=s)

    return evaluer


def table(**kw: Any) -> TableReference:
    return TableReference("T", V, {"x": GX, "y": GY}, sonde="s", **kw)


# --------------------------------------------------------------------------
# core : l'écriture d'une condition
# --------------------------------------------------------------------------


def test_conditions_analysees() -> None:
    cs = analyser_conditions({"mach": ["> 0.8", "<= 1.5"], "ipropu": "== 1"})
    assert cs == (Condition("mach", ">", 0.8), Condition("mach", "<=", 1.5), Condition("ipropu", "==", 1.0))
    m = masque_conditions(cs, {"mach": np.array([0.8, 0.9, 1.5, 1.6, np.nan]), "ipropu": np.array([1, 1, 1, 1, 1])}, 5)
    assert m.tolist() == [False, True, True, False, False]  # un NaN ne satisfait rien
    assert cs[0].decrire() == "mach > 0.8" and cs[0].intervalle() == (0.8, False, np.inf, False)
    assert Condition("x", "!=", 0.0).intervalle() is None


@pytest.mark.parametrize("ecrite", ["0.8", "> abc", "=> 1", ">", [], "mach > 0.8", 0.8])
def test_condition_mal_ecrite_refusee(ecrite: Any) -> None:
    with pytest.raises(ErreurTable, match="condition"):
        table(conditions={"x": ecrite})


# --------------------------------------------------------------------------
# data : le format N/TX/T
# --------------------------------------------------------------------------


def test_depuis_ntx_extrait_grilles_et_valeurs() -> None:
    """TX(K, J) complétée au-delà de NT(K) ; T dimensionnée plus grand : seul T(1:N1, 1:N2) compte."""
    nt = np.array([3, 4], dtype=np.int32)
    tx = np.zeros((2, 6))
    tx[0, :3], tx[1, :4] = GX, GY
    tx[0, 3:] = -99.0  # le remplissage d'une ligne courte ne doit pas être lu
    grand = np.full((5, 6), np.nan)
    grand[:3, :4] = V
    for valeurs in (V, grand):
        t = TableReference.depuis_ntx("T", nt, tx, valeurs, axes=("x", "y"), sonde="s")
        assert t.forme == (3, 4) and t.axes["x"].tolist() == GX.tolist() and t.axes["y"].tolist() == GY.tolist()
        assert np.array_equal(t.valeurs, V)
    assert relire_tables([t], code(None), DEFAUTS).conforme


@pytest.mark.parametrize(("nt", "tx", "valeurs", "axes", "motif"), [
    ([3, 4], np.zeros((3, 6)), V, ("x", "y"), "lignes de TX 3"),
    ([3, 4], np.zeros((2, 6)), V, ("x",), "axes déclarés 1"),
    ([3, 7], np.zeros((2, 6)), np.zeros((3, 7)), ("x", "y"), r"NT\(2\) = 7 .* TX n'a que 6"),
    ([3, 4], np.zeros((2, 6)), np.zeros((3, 3)), ("x", "y"), r"NT\(2\) = 4 .* T n'a que 3"),
    ([3, 1], np.zeros((2, 6)), V, ("x", "y"), "entiers ≥ 2"),
    ([3, 4], np.zeros(6), V, ("x", "y"), "2 dimensions"),
])
def test_depuis_ntx_refuse(nt: Any, tx: Any, valeurs: Any, axes: Any, motif: str) -> None:
    with pytest.raises(ErreurTable, match=motif):
        TableReference.depuis_ntx("T", nt, tx, valeurs, axes=axes, sonde="s")


def test_depuis_ntx_grille_non_croissante_refusee() -> None:
    """Une ligne de TX lue en colonne (TX(J, K)) donne une grille incohérente : refusée par TableReference."""
    tx = np.zeros((2, 6))
    tx[0, :3], tx[1, :4] = GX, GY
    with pytest.raises(ErreurTable):
        TableReference.depuis_ntx("T", [3, 4], tx.T.copy().reshape(2, 6), V, axes=("x", "y"), sonde="s")


# --------------------------------------------------------------------------
# engines : ce qui est hors condition n'est pas jugé
# --------------------------------------------------------------------------


@pytest.mark.parametrize("ailleurs", ["nan", "faux"])
def test_lecture_sous_condition(ailleurs: str) -> None:
    """x = 0 est hors de x > 0.5 : ses 4 nœuds sont appelés mais non jugés, que le code y rende NaN ou autre chose."""
    t = table(conditions={"x": "> 0.5"})
    res = relire_tables([t], code(ailleurs=ailleurs), DEFAUTS)
    b = res.tables[0]
    assert res.conforme and b.n_hors_condition == 4 and b.n_valeurs == 8
    assert (b.resultats["x"] > 0.5).all()
    assert b.resume()["conditions"] == "x > 0.5" and b.resume()["hors_condition"] == 4
    assert not relire_tables([table()], code(ailleurs=ailleurs), DEFAUTS).conforme  # sans condition : échec


def test_condition_sur_une_entree_non_pilotee() -> None:
    """Condition sur z (que la table ne pilote pas) : le défaut doit la satisfaire, sinon refus avec le remède."""
    with pytest.raises(ErreurTable, match="fixer z dans fixes"):
        relire_tables([table(conditions={"z": "== 1"})], code(None), DEFAUTS)
    res = relire_tables([table(conditions={"z": "== 1"}, fixes={"z": 1})], code(None), DEFAUTS)
    assert res.conforme and res.tables[0].n_hors_condition == 0
    # combinée, une valeur hors condition n'est simplement pas jugée
    res = relire_tables([table(conditions={"z": ">= 0"})], code(None), DEFAUTS, combinaisons={"z": [-1, 0, 1]})
    assert res.conforme and res.tables[0].n_hors_condition == 12  # 12 nœuds × la combinaison z = −1


def test_condition_inconnue_ou_jamais_vraie() -> None:
    with pytest.raises(ErreurTable, match="pas des entrées du modèle"):
        relire_tables([table(conditions={"mach": "> 0.8"})], code(None), DEFAUTS)
    with pytest.raises(ErreurTable, match="aucun nœud"):
        relire_tables([table(conditions={"x": "> 10"})], code(None), DEFAUTS)


def test_bornes_sous_condition() -> None:
    """La face x− (x = −0.3) est entière hors condition : non testée, « hors condition », pas en échec."""
    t = table(conditions={"x": "> 0.5"}, bornes={"x": "extrapole", "y": "extrapole"})  # le faux code extrapole
    res = verifier_bornes([t], code(), DEFAUTS)
    b = res.tables[0]
    assert res.conforme
    assert [f.face.nom for f in b.faces] == ["x+", "y−", "y+"]
    assert [(f.nom, f.consigne) for f in b.non_testees] == [("x−", "hors condition")]
    # x− : ses 4 points ; y− et y+ : leur point x = 0 chacun
    assert b.n_hors_condition == 6 and all(f.n_points == 2 for f in b.faces if f.face.axe == "y")


def test_interpolation_sous_condition() -> None:
    res = verifier_interpolation([table(conditions={"x": "> 0.5"})], code(), DEFAUTS)
    b = res.tables[0]
    assert res.conforme and b.n_hors_condition > 0 and (b.resultats["x"] > 0.5).all()


def test_polaires_sous_condition() -> None:
    """En x, la zone hors condition est connue ; en y, la courbe x = 0 n'est pas tracée."""
    polaires = calculer_polaires([table(conditions={"x": "> 0.5"})], code(), DEFAUTS)
    en_x, en_y = polaires
    assert en_x.axe == "x" and en_x.domaine_condition == (0.5, np.inf) and en_x.courbes_hors_condition == 0
    assert en_y.axe == "y" and en_y.domaine_condition is None and en_y.courbes_hors_condition == 1
    assert sorted(en_y.noeuds["x"].unique().tolist()) == [1.0, 3.0] and en_y.n_courbes == 2


def test_rapport_et_resume_disent_la_condition(tmp_path: Path) -> None:
    res = valider_lecture_tables([table(conditions={"x": "> 0.5"})], code(), DEFAUTS, sortie=tmp_path,
                                 afficher=False, figures=False)
    journal = (tmp_path / "lecture_tables.log").read_text()
    assert "lue si x > 0.5" in journal and "4 nœuds hors condition" in " ".join(journal.split())
    resume = json.loads((tmp_path / "resume.json").read_text())
    assert resume["tables"][0]["conditions"] == "x > 0.5" and res.conforme


def test_polaire_hachure_hors_condition(tmp_path: Path) -> None:
    """La polaire en x porte la zone « Hors condition » ; celle en y, non (x n'y est qu'une condition)."""
    pytest.importorskip("cfd_plot")
    from conftest import glyphes_manquants_en_erreur

    from cfd_validation import tracer_polaires_tables

    with glyphes_manquants_en_erreur():
        fichiers = tracer_polaires_tables([table(conditions={"x": "> 0.5"})], code(), DEFAUTS, tmp_path,
                                          superposer=False, cote_a_cote=False)
    en_x = [p for p in fichiers if "POLAIRE_X" in str(p)]
    en_y = [p for p in fichiers if "POLAIRE_Y" in str(p)]
    assert en_x and all("Hors condition" in p.read_text() for p in en_x)
    assert len(en_y) == 2 and not any("Hors condition" in p.read_text() for p in en_y)  # x = 0 non tracée
