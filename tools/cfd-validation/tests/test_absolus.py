"""Tables en valeur absolue (``TableReference(absolus=…)``), sans compilateur.

Le faux code lit une table ``T(mach, |alpha|, |beta|)`` en prenant lui-même la
valeur absolue de ses entrées — ou en l'oubliant sur beta (``faute="beta"``),
la faute que la déclaration doit faire voir : une seule déclaration, chaque
point joué des deux côtés, et les échecs du seul côté ``−beta``.

La fonction tabulée est multilinéaire en (mach, |alpha|, |beta|) : l'oracle la
reproduit exactement dans la grille comme au-delà (extrapolation linéaire).
"""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from conftest import glyphes_manquants_en_erreur
from rich.console import Console

from cfd_validation import (
    ErreurTable,
    Polaires,
    TableReference,
    relire_tables,
    tracer_polaires_tables,
    verifier_bornes,
    verifier_interpolation,
)
from cfd_validation.data.tables import ErreurTable as _ErreurTable
from cfd_validation.engine.injection import COLONNE_MIROIR, deplier_absolus
from cfd_validation.engine.polaires import COLONNE_MIROIR as MIROIR_NOEUD
from cfd_validation.engine.polaires import calculer_polaires
from cfd_validation.report.lecture_tables import rendre_lecture_tables

GM = np.array([0.5, 1.0, 2.0])
GA = np.array([0.0, 5.0, 10.0, 20.0])
GB = np.array([0.0, 4.0, 8.0])
DEFAUTS = {"mach": 1.0, "alpha": 0.0, "beta": 0.0, "z": 0}
MOINS = "−"


def f(m: Any, a: Any, b: Any) -> Any:
    return 1.0 + 0.2 * m + 0.03 * a - 0.05 * b + 0.01 * a * b + 0.002 * m * a * b


V = f(GM[:, None, None], GA[None, :, None], GB[None, None, :])


def table(**kw: Any) -> TableReference:
    base: dict[str, Any] = {"bornes": {"mach": "sature", "alpha": "extrapole", "beta": "extrapole"},
                            "absolus": ("alpha", "beta")}
    base.update(kw)
    return TableReference("T", V, {"mach": GM, "alpha": GA, "beta": GB}, sonde="s", **base)


def _maille(g: np.ndarray, x: float, sature: bool) -> tuple[int, float]:
    i = min(max(int(np.searchsorted(g, x, side="right")) - 1, 0), len(g) - 2)
    t = (x - g[i]) / (g[i + 1] - g[i])
    return i, (min(max(t, 0.0), 1.0) if sature else t)


def code(faute: str | None = None) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """Trilinéaire, écrit indépendamment de l'oracle ; ``faute="beta"`` : pas d'ABS sur beta."""

    def evaluer(df: pd.DataFrame) -> pd.DataFrame:
        sortie = []
        for m, a, b in zip(df["mach"], df["alpha"], df["beta"]):
            a, b = abs(a), (b if faute == "beta" else abs(b))
            mailles = [_maille(GM, m, True), _maille(GA, a, False), _maille(GB, b, False)]
            v = 0.0
            for coin in np.ndindex(2, 2, 2):
                p = 1.0
                for (_, t), c in zip(mailles, coin):
                    p *= t if c else 1.0 - t
                v += p * V[tuple(i + c for (i, _), c in zip(mailles, coin))]
            sortie.append(v)
        return pd.DataFrame({"s": sortie})

    return evaluer


# --------------------------------------------------------------------------
# déclaration
# --------------------------------------------------------------------------


def test_declaration() -> None:
    t = table()
    assert t.absolus == ("alpha", "beta") and t.decrire_absolus == "|alpha|, |beta|"
    # Une consigne simple sur un axe absolu qui commence à 0 : le côté min devient inatteignable.
    assert t.bornes["beta"] == ("inatteignable", "extrapole")
    assert TableReference("U", V, {"mach": GM, "alpha": GA, "beta": GB}, sonde="s",
                          absolus="beta").consignes_axe("beta") == ("inatteignable", None)
    # Ordre des axes, pas de la déclaration.
    assert table(absolus=("beta", "alpha")).absolus == ("alpha", "beta")
    with pytest.raises(ErreurTable, match="n'est pas un axe"):
        table(absolus=("gamma",))
    with pytest.raises(ErreurTable, match="nœuds ≥ 0"):
        TableReference("U", [1.0, 2.0], {"beta": [-1.0, 1.0]}, sonde="s", absolus=("beta",))
    with pytest.raises(_ErreurTable, match="inatteignable"):
        table(bornes={"beta": ("sature", "extrapole")})


def test_deplier() -> None:
    t = table()
    cles = pd.DataFrame({"mach": [1.0, 1.0, 1.0], "alpha": [0.0, 5.0, 5.0], "beta": [4.0, 0.0, 8.0]})
    deplie, signes = deplier_absolus(t, cles)
    # + : 3 ; −alpha : 2 (alpha ≠ 0) ; −beta : 2 (beta ≠ 0) ; −alpha −beta : 1.
    assert deplie[COLONNE_MIROIR].tolist() == ["+"] * 3 + [f"{MOINS}alpha"] * 2 + [f"{MOINS}beta"] * 2 \
        + [f"{MOINS}alpha {MOINS}beta"]
    assert (deplie[["alpha", "beta"]].to_numpy() >= 0).all()  # les clés restent en coordonnées de table
    assert signes["alpha"].tolist() == [0.0, 5.0, 5.0, -5.0, -5.0, 0.0, 5.0, -5.0]
    assert signes["beta"].tolist() == [4.0, 0.0, 8.0, 0.0, 8.0, -4.0, -8.0, -8.0]
    assert not np.signbit(signes.to_numpy()[signes.to_numpy() == 0]).any()  # jamais de −0
    sans = TableReference("U", V, {"mach": GM, "alpha": GA, "beta": GB}, sonde="s")
    d, s = deplier_absolus(sans, cles)
    assert COLONNE_MIROIR not in d.columns and s.equals(cles)


# --------------------------------------------------------------------------
# les trois tests
# --------------------------------------------------------------------------


def test_lecture_des_deux_cotes() -> None:
    res = relire_tables([table()], code(), DEFAUTS)
    b = res.tables[0]
    assert res.bit_identique
    # 36 nœuds ; miroirs : alpha ≠ 0 (27), beta ≠ 0 (24), les deux (18).
    assert b.n_valeurs == 36 + 27 + 24 + 18
    assert set(b.echecs_par_miroir()) == {"+", f"{MOINS}alpha", f"{MOINS}beta", f"{MOINS}alpha {MOINS}beta"}
    # L'entrée injectée est signée ; la colonne de l'axe garde la coordonnée de table.
    r = b.resultats
    assert (r["beta"] >= 0).all()
    assert b.resume()["miroirs"][f"{MOINS}beta"] == {"echecs": 0, "appels": 24}


def test_lecture_valeur_absolue_oubliee() -> None:
    res = relire_tables([table()], code("beta"), DEFAUTS)
    b = res.tables[0]
    assert not res.conforme
    par = b.echecs_par_miroir()
    assert par["+"][0] == 0 and par[f"{MOINS}alpha"][0] == 0  # beta > 0 : rien à voir
    assert par[f"{MOINS}beta"][0] > 0 and par[f"{MOINS}alpha {MOINS}beta"][0] > 0
    assert set(b.echecs()[COLONNE_MIROIR]) == {f"{MOINS}beta", f"{MOINS}alpha {MOINS}beta"}
    texte = io.StringIO()
    rendre_lecture_tables(Console(file=texte, width=80, color_system=None), res)
    sortie = texte.getvalue()
    assert "tabulée en |alpha|, |beta|" in sortie and "dépend du côté joué" in sortie
    assert f"joué en {MOINS}beta" in sortie


def test_bornes_des_deux_cotes() -> None:
    res = verifier_bornes([table()], code(), DEFAUTS)
    b = res.tables[0]
    assert res.conforme
    assert {(f.axe, f.cote, f.consigne) for f in b.non_testees} == {("alpha", "min", "inatteignable"),
                                                                    ("beta", "min", "inatteignable")}
    face_beta = next(f for f in b.faces if f.face.axe == "beta" and f.face.cote == "max")
    assert face_beta.observe == "extrapole"
    # La face beta+ est jouée en beta = +8.8 et en beta = −8.8.
    r = b.resultats[b.resultats["face"] == face_beta.face.nom]
    assert set(r[COLONNE_MIROIR]) >= {"+", f"{MOINS}beta"}
    assert not verifier_bornes([table()], code("beta"), DEFAUTS).conforme


def test_bornes_grille_qui_ne_commence_pas_a_zero() -> None:
    g = np.array([2.0, 5.0, 10.0])
    t = TableReference("W", 3.0 * g, {"beta": g}, sonde="s", absolus=("beta",),
                       bornes={"beta": ("sature", "extrapole")})

    def evaluer(df: pd.DataFrame) -> pd.DataFrame:
        x = np.abs(df["beta"].to_numpy())
        return pd.DataFrame({"s": np.where(x < 2.0, 6.0, 3.0 * x)})

    res = verifier_bornes([t], evaluer, {"beta": 0.0}, ecart=0.5)
    b = res.tables[0]
    assert res.conforme and not b.non_testees
    bas = next(f for f in b.faces if f.face.cote == "min")
    assert bas.face.valeur == 0.0  # 2 − 0.5 × 8 < 0 : ramené à 0, qui n'a pas de miroir
    assert b.resultats.loc[b.resultats["face"] == bas.face.nom, COLONNE_MIROIR].tolist() == ["+"]


def test_interpolation_des_deux_cotes() -> None:
    res = verifier_interpolation([table()], code(), DEFAUTS)
    assert res.conforme
    assert f"{MOINS}alpha {MOINS}beta" in set(res.tables[0].resultats[COLONNE_MIROIR])
    faux = verifier_interpolation([table()], code("beta"), DEFAUTS)
    assert not faux.conforme
    assert set(faux.tables[0].echecs()[COLONNE_MIROIR]) <= {f"{MOINS}beta", f"{MOINS}alpha {MOINS}beta"}


# --------------------------------------------------------------------------
# polaires
# --------------------------------------------------------------------------


def test_polaire_symetrique() -> None:
    spec = {"T": Polaires(abscisses=("beta",), noeuds={"mach": [1.0], "alpha": [5.0, -5.0]})}
    (p,) = calculer_polaires([table()], code(), DEFAUTS, spec)
    assert p.miroir and p.n_courbes == 2
    x = np.unique(p.code["beta"])
    assert x[0] == pytest.approx(-8.8) and x[-1] == pytest.approx(8.8) and 0.0 in x
    np.testing.assert_array_equal(x, -x[::-1])  # abscisses symétriques
    # Nœuds posés en ±beta, les images marquées ; valeurs de la table en |beta|, |alpha|.
    n = p.noeuds[p.noeuds["alpha"] == -5.0]
    assert n["beta"].tolist() == [-8.0, -4.0, 0.0, 4.0, 8.0]
    assert n[MIROIR_NOEUD].tolist() == [True, True, False, False, False]
    np.testing.assert_allclose(n["valeur"], f(1.0, 5.0, np.abs(n["beta"])), rtol=1e-14)
    # La courbe du code est symétrique en beta, et alpha = ±5 donnent la même courbe.
    for _, c in p.code.groupby("alpha"):
        c = c.sort_values("beta")
        np.testing.assert_allclose(c["valeur"].to_numpy(), c["valeur"].to_numpy()[::-1], rtol=1e-14)
    (q,) = calculer_polaires([table()], code("beta"), DEFAUTS, spec)
    c = q.code[q.code["alpha"] == 5.0].sort_values("beta")["valeur"].to_numpy()
    assert not np.allclose(c, c[::-1])  # la faute se voit : la moitié négative n'est pas le reflet


def test_absolu_en_degres_code_en_radians() -> None:
    """Table en |beta| degrés, code en radians : axe ``beta_deg`` absolu, ``vers_entrees`` convertit.

    Le signe est mis sur ``beta_deg`` avant la conversion : le code reçoit ±radians(|beta|).
    """
    recus: list[float] = []

    def en_radians(faute: str | None = None) -> Callable[[pd.DataFrame], pd.DataFrame]:
        def evaluer(df: pd.DataFrame) -> pd.DataFrame:
            recus.extend(df["beta"])
            return code(faute)(df.assign(beta=np.degrees(df["beta"])))
        return evaluer

    t = TableReference("T", V, {"mach": GM, "alpha": GA, "beta_deg": GB}, sonde="s",
                       absolus=("alpha", "beta_deg"),
                       bornes={"mach": "sature", "alpha": "extrapole", "beta_deg": "extrapole"},
                       vers_entrees=lambda d: {"beta": np.radians(d["beta_deg"].to_numpy())},
                       rtol=1e-12, atol=1e-15, justification="aller-retour degrés → radians → degrés")
    assert t.bornes["beta_deg"] == ("inatteignable", "extrapole")
    res = relire_tables([t], en_radians(), DEFAUTS)
    assert res.conforme
    assert res.tables[0].resume()["miroirs"][f"{MOINS}beta_deg"] == {"echecs": 0, "appels": 24}
    assert min(recus) == pytest.approx(-np.radians(8.0), abs=0) and max(recus) == np.radians(8.0)
    assert verifier_bornes([t], en_radians(), DEFAUTS).conforme
    assert verifier_interpolation([t], en_radians(), DEFAUTS).conforme
    # La valeur absolue oubliée se voit encore, du seul côté −beta_deg.
    par = relire_tables([t], en_radians("beta"), DEFAUTS).tables[0].echecs_par_miroir()
    assert par["+"][0] == 0 and par[f"{MOINS}beta_deg"][0] > 0
    # Polaire symétrique en degrés, sur l'axe de la table.
    spec = {"T": Polaires(abscisses=("beta_deg",), noeuds={"mach": [1.0], "alpha": [5.0]})}
    (p,) = calculer_polaires([t], en_radians(), DEFAUTS, spec)
    c = p.code.sort_values("beta_deg")
    assert p.miroir and c["beta_deg"].iloc[0] == pytest.approx(-8.8)
    np.testing.assert_allclose(c["valeur"].to_numpy(), c["valeur"].to_numpy()[::-1], rtol=1e-12)


def test_polaire_noeud_absent_refuse() -> None:
    with pytest.raises(ErreurTable, match="n'est pas un nœud"):
        calculer_polaires([table()], code(), DEFAUTS, {"T": Polaires(noeuds={"alpha": [-6.0]})})


def test_polaires_svg_miroir(tmp_path: Path) -> None:
    pytest.importorskip("cfd_plot")
    spec = {"T": Polaires(abscisses=("beta", "mach"), noeuds={"mach": [1.0], "alpha": [5.0, 10.0]})}
    with glyphes_manquants_en_erreur():
        fichiers = tracer_polaires_tables([table()], code(), DEFAUTS, tmp_path, polaires=spec,
                                          libelles={"beta": (r"$\beta$", "°"), "alpha": (r"$\alpha$", "°")})
    noms = sorted(str(p.relative_to(tmp_path)) for p in fichiers)
    simple = next(n for n in noms if n.startswith("T/POLAIRE_BETA/") and "SUPERPOSITION" not in n
                  and "COTE_A_COTE" not in n)
    svg = (tmp_path / simple).read_text()
    assert "Miroir" in svg and "image miroir" in svg
    assert any("SUPERPOSITION" in n for n in noms if n.startswith("T/POLAIRE_BETA/"))


def test_garde_courbes_max() -> None:
    with pytest.raises(ErreurTable, match="courbes_max="):
        calculer_polaires([table()], code(), DEFAUTS, courbes_max=5)
