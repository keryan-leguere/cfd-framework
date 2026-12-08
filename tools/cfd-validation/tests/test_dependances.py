"""Axes calculés par le modèle (``Dependance``) : le solveur, la déclaration, les trois tests de table.

Le « code » factice calcule l'axe de sa table à partir de ses entrées, avec des
``if`` : ``eta_tab = k · eta · (0.2 + √|1 − M²|)`` (un autre branchement au-delà de
``eta = 0.8``), puis lit sa table T(mach, eta_tab) par interpolation
multilinéaire. Écrire l'inverse (eta en fonction de eta_tab, mach, k) serait
possible ici, pénible en général : on déclare seulement la dépendance, et les
entrées à imposer sont retrouvées par résolution.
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
    Dependance,
    ErreurTable,
    TableReference,
    relire_tables,
    valider_lecture_tables,
)
from cfd_validation.core.bornes import interpoler
from cfd_validation.core.resolution import resoudre
from cfd_validation.engine.bornes_tables import verifier_bornes
from cfd_validation.engine.dependances import systemes
from cfd_validation.engine.injection import piloter
from cfd_validation.engine.interpolation_tables import verifier_interpolation
from cfd_validation.engine.polaires import calculer_polaires

# --------------------------------------------------------------------------
# core : le solveur
# --------------------------------------------------------------------------


def _sans_index(f: Callable[[np.ndarray], np.ndarray]) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    return lambda x, i: f(x)


def test_une_inconnue_avec_des_if() -> None:
    mach = np.array([0.5, 0.8, 1.2, 2.0])  # l'autre entrée, différente d'un point à l'autre

    def f(x: np.ndarray, i: np.ndarray) -> np.ndarray:
        m = mach[i]
        return np.where(m < 1, x[:, 0] * np.sqrt(np.abs(1 - m * m)), x[:, 0] * np.sqrt(np.abs(m * m - 1)))

    r = resoudre(f, np.full(4, 0.3), [(0.0, 2.0)], np.full((4, 1), 0.5), 1e-12)
    assert r.resolu.all() and np.all(np.abs(r.residu) <= 1e-12)
    np.testing.assert_allclose(r.x[:, 0], 0.3 / np.sqrt(np.abs(1 - mach**2)), rtol=1e-12)


def test_plusieurs_racines_la_plus_proche_du_depart() -> None:
    carre = _sans_index(lambda x: x[:, 0] ** 2)
    r = resoudre(carre, [4.0, 4.0], [(-5.0, 5.0)], [[-1.0], [3.0]], 1e-12)
    assert r.x[:, 0].tolist() == [-2.0, 2.0]


def test_saut_sans_racine_non_resolu() -> None:
    marche = _sans_index(lambda x: np.where(x[:, 0] < 1.0, 0.0, 2.0))
    r = resoudre(marche, [1.0, 2.0], [(0.0, 2.0)], [[0.5], [0.5]], 1e-9)
    assert r.resolu.tolist() == [False, True] and np.isnan(r.x[0, 0])


def test_systeme_polaire() -> None:
    def polaire(x: np.ndarray, i: np.ndarray) -> np.ndarray:
        a, b = np.radians(x[:, 0]), np.radians(x[:, 1])
        at = np.degrees(np.arccos(np.clip(np.cos(a) * np.cos(b), -1, 1)))
        return np.column_stack([at, np.degrees(np.arctan2(np.sin(b), np.sin(a) * np.cos(b)))])

    cibles = np.array([[t, p] for t in (5.0, 20.0) for p in (-90.0, 0.0, 45.0, 90.0, 180.0)])
    r = resoudre(polaire, cibles, [(-30.0, 30.0), (-30.0, 30.0)], np.zeros((len(cibles), 2)), 1e-9)
    assert r.resolu.all()
    np.testing.assert_allclose(polaire(r.x, np.arange(len(cibles))), cibles, atol=1e-9)
    # φA = −180° n'est pas atteignable (atan2 rend +180° sur l'axe β = +0) : non résolu, pas faux
    assert not resoudre(polaire, [[10.0, -180.0]], [(-30.0, 30.0), (-30.0, 30.0)], [[0.0, 0.0]], 1e-9).resolu[0]


def test_plus_d_inconnues_que_d_equations() -> None:
    somme = _sans_index(lambda x: x[:, 0] + x[:, 1])
    # x seul : 3/10 de ses bornes ; y seul : 3/100 → c'est y qui bouge
    r = resoudre(somme, [3.0], [(-5.0, 5.0), (0.0, 100.0)], [[0.0, 0.0]], 1e-12)
    assert r.x.tolist() == [[0.0, 3.0]] and r.bougees.tolist() == [[False, True]]
    # ni l'un ni l'autre seul n'atteint 9 : les deux bougent (pas de norme minimale depuis 0)
    r = resoudre(somme, [9.0], [(-5.0, 5.0), (-5.0, 5.0)], [[0.0, 0.0]], 1e-9)
    assert r.resolu[0] and r.bougees.all()
    np.testing.assert_allclose(r.x[0], [4.5, 4.5], atol=1e-6)


def test_solveur_refuse() -> None:
    f = _sans_index(lambda x: x[:, 0])
    with pytest.raises(ValueError, match="bornes"):
        resoudre(f, [1.0], [(1.0, 0.0)], [[0.0]], 1e-9)
    with pytest.raises(ValueError, match="tolérance"):
        resoudre(f, [1.0], [(0.0, 2.0)], [[0.0]], 0.0)
    with pytest.raises(ValueError, match="rend"):
        resoudre(_sans_index(lambda x: np.zeros(3)), [1.0], [(0.0, 2.0)], [[0.0]], 1e-9)


# --------------------------------------------------------------------------
# Le code factice : un axe calculé avec des if
# --------------------------------------------------------------------------

GM = np.array([0.5, 0.8, 1.2, 1.6])
GE = np.array([0.0, 0.1, 0.2, 0.3])
V = 1.0 + 2.0 * GM[:, None] + 3.0 * GE[None, :] + 0.5 * GM[:, None] * GE[None, :]
DEFAUTS = {"mach": 0.9, "eta": 0.2, "k": 1.0, "w": 0}
REGLES = [("sature", "sature"), ("extrapole", "extrapole")]
JUSTIFICATION = "entrées retrouvées par résolution : l'axe retombe à quelques ULP du nœud"


def eta_calcule(df: pd.DataFrame) -> Any:
    """Ce que le code calcule, avec ses if : la relation **directe**."""
    m, e, k = (df[c].to_numpy(dtype=float) for c in ("mach", "eta", "k"))
    base = np.where(m < 1.0, e * (0.2 + np.sqrt(np.abs(1.0 - m * m))), e * (0.2 + np.sqrt(np.abs(m * m - 1.0))))
    return k * np.where(e > 0.8, base + 0.1 * (e - 0.8), base)


def code(faute: str | None = None) -> Callable[[pd.DataFrame], pd.DataFrame]:
    def evaluer(df: pd.DataFrame) -> pd.DataFrame:
        m = df["mach"].to_numpy(dtype=float)
        et = eta_calcule(df)
        if faute == "axe":  # le code calcule son axe autrement que la spécification
            et = 1.01 * et
        s = interpoler(V, [GM, GE], np.column_stack([m, et]), REGLES)
        if faute == "valeur":  # une valeur lue fausse au nœud (0.8, 0.2)
            s = np.where((m == 0.8) & (np.abs(et - 0.2) < 1e-6), s + 1e-3, s)
        return df.assign(s=s, eta_tab=et)
    return evaluer


def table(par: str = "relation", **kw: Any) -> TableReference:
    dep = kw.pop("dependance", None) or Dependance(
        entrees=("eta", "mach", "k"), libres=("eta",), bornes={"eta": (-1.0, 1.5)},
        **({"relation": eta_calcule} if par == "relation" else {"sonde": "eta_tab"}),
    )
    return TableReference("T", V, {"mach": GM, "eta_tab": GE}, sonde="s", dependances={"eta_tab": dep},
                          rtol=1e-12, justification=JUSTIFICATION,
                          bornes={"mach": "sature", "eta_tab": "extrapole"}, **kw)


# --------------------------------------------------------------------------
# data : la déclaration
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("kw", "motif"), [
    ({"entrees": ()}, "sans entrée"),
    ({"entrees": ("eta",)}, "l'une ou l'autre"),
    ({"entrees": ("eta",), "relation": eta_calcule, "sonde": "x"}, "l'une ou l'autre"),
    ({"entrees": ("eta",), "relation": eta_calcule, "libres": ("mach",)}, "hors des entrées"),
    ({"entrees": ("eta",), "relation": eta_calcule, "bornes": {"eta": (1.0, 0.0)}}, "min < max"),
    ({"entrees": ("eta",), "relation": eta_calcule, "bornes": {"mach": (0.0, 1.0)}}, "hors des entrées"),
    ({"entrees": ("eta",), "relation": eta_calcule, "tolerance": 0.0}, "> 0"),
])
def test_dependance_refusee(kw: dict[str, Any], motif: str) -> None:
    with pytest.raises(ErreurTable, match=motif):
        Dependance(**kw)


def test_dependance_sur_un_axe_inconnu() -> None:
    with pytest.raises(ErreurTable, match="pas un axe"):
        TableReference("T", V, {"mach": GM, "eta_tab": GE}, sonde="s",
                       dependances={"eta": Dependance(("eta",), relation=eta_calcule)})
    t = TableReference("T", V, {"mach": GM, "eta_tab": GE}, sonde="s",
                       dependances={"eta_tab": {"entrees": ("eta",), "relation": eta_calcule}})  # dict accepté
    assert isinstance(t.dependances["eta_tab"], Dependance)
    assert t.dependances["eta_tab"].decrire("eta_tab") == "eta_tab = f(eta)"


def test_axe_non_entree_refuse_nomme_les_deux_voies() -> None:
    t = TableReference("T", V, {"mach": GM, "eta_tab": GE}, sonde="s")
    with pytest.raises(ErreurTable, match=r"vers_entrees .* ou une Dependance"):
        relire_tables([t], code(), DEFAUTS)


# --------------------------------------------------------------------------
# engine : l'injection
# --------------------------------------------------------------------------


def _noeuds() -> pd.DataFrame:
    return pd.DataFrame([{"mach": m, "eta_tab": e} for e in GE for m in GM])


@pytest.mark.parametrize("par", ["relation", "sonde"])
def test_entrees_retrouvees(par: str) -> None:
    pilote, pilotees = piloter(table(par), DEFAUTS, _noeuds(), code())
    assert pilotees == ("mach", "eta", "k")  # k : tenue (dans la dépendance, pas libre)
    df = pd.DataFrame({k: pilote.get(k, np.full(16, v)) for k, v in DEFAUTS.items()})
    np.testing.assert_allclose(eta_calcule(df), _noeuds()["eta_tab"], atol=1e-10)
    assert (pilote["k"] == 1.0).all()


def test_systemes_regroupent_les_libres_partagees() -> None:
    a = Dependance(("alpha", "beta"), relation=lambda d: d["alpha"], bornes={"alpha": (-1, 1), "beta": (-1, 1)})
    t = TableReference("P", np.zeros((2, 2, 2)), {"at": [0, 1], "m": [0, 1], "ph": [0, 1]}, sonde="s",
                       dependances={"at": a, "ph": a})
    (s,) = systemes(t, {"m"})
    assert (s.axes, s.libres, s.tenues) == (("at", "ph"), ("alpha", "beta"), ())


def test_libre_sans_bornes_ou_deja_pilotee() -> None:
    sans = Dependance(("eta", "mach", "k"), relation=eta_calcule, bornes={"eta": (-1.0, 1.5)})
    with pytest.raises(ErreurTable, match="k sans bornes"):  # libres par défaut : eta et k
        relire_tables([table(dependance=sans)], code(), DEFAUTS)
    prise = Dependance(("eta", "mach"), relation=eta_calcule, libres=("mach",), bornes={"mach": (0, 2)})
    with pytest.raises(ErreurTable, match="mach déjà"):
        relire_tables([table(dependance=prise)], code(), DEFAUTS)
    hors = Dependance(("eta", "q"), relation=eta_calcule, bornes={"eta": (-1, 1)})
    with pytest.raises(ErreurTable, match="cite q"):
        relire_tables([table(dependance=hors)], code(), DEFAUTS)


def test_sans_solution_nomme_les_points() -> None:
    etroite = Dependance(("eta", "mach", "k"), relation=eta_calcule, libres=("eta",), bornes={"eta": (0.0, 0.25)})
    with pytest.raises(ErreurTable, match=r"sans solution pour eta_tab = f\(eta, mach, k\), eta dans \[0, 0.25\]"):
        relire_tables([table(dependance=etroite)], code(), DEFAUTS)


# --------------------------------------------------------------------------
# Les trois tests de table
# --------------------------------------------------------------------------


@pytest.mark.parametrize("par", ["relation", "sonde"])
def test_lecture_conforme_puis_faute(par: str) -> None:
    ok = relire_tables([table(par)], code(), DEFAUTS)
    assert ok.conforme and ok.tables[0].n_valeurs == 16
    faux = relire_tables([table(par)], code("valeur"), DEFAUTS)
    assert not faux.conforme and faux.tables[0].n_echecs == 1


def test_axe_mal_calcule_vu_par_la_relation_pas_par_la_sonde() -> None:
    """La relation est la spécification : un code qui calcule l'axe autrement lit ailleurs, et échoue.
    La sonde fait confiance au calcul du code : elle ne voit que la lecture (le test 04 juge les formules)."""
    assert not relire_tables([table("relation")], code("axe"), DEFAUTS).conforme
    assert relire_tables([table("sonde")], code("axe"), DEFAUTS).conforme


def test_combinaisons_tiennent_les_entrees_de_la_dependance() -> None:
    res = relire_tables([table()], code(), DEFAUTS, combinaisons={"k": [0.5, 2.0], "w": [0, 1]})
    b = res.tables[0]
    assert res.conforme and b.combinaisons_ignorees == ("k",) and len(b.combinaisons) == 2


def test_bornes_et_interpolation() -> None:
    bornes = verifier_bornes([table()], code(), DEFAUTS)
    assert bornes.conforme
    assert {f.face.nom: f.observe for f in bornes.tables[0].faces}["eta_tab+"] == "extrapole"
    interp = verifier_interpolation([table()], code(), DEFAUTS)
    assert interp.conforme
    polaires = calculer_polaires([table()], code(), DEFAUTS)
    assert {p.axe for p in polaires} == {"mach", "eta_tab"}


def test_pieces_disent_la_dependance(tmp_path: Path) -> None:
    res = valider_lecture_tables([table()], code(), DEFAUTS, sortie=tmp_path, figures=False, afficher=False)
    assert res.conforme
    resume = json.loads((tmp_path / "resume.json").read_text())
    assert resume["tables"][0]["axes_calcules"] == {"eta_tab": "eta_tab = f(eta, mach, k)"}
    assert "eta_tab = f(eta, mach, k) (résolu)" in (tmp_path / "lecture_tables.log").read_text()
