"""Les pièces CSV : chaque réel au plus court, relu au bit près.

``0.3`` et ``0.29999999999999999`` désignent le même double : le premier est
lisible, les deux sont exacts. Ces tests vérifient que les pièces sont écrites
au plus court (``data.lecture.ecrire_csv``) et qu'elles se relisent bit pour bit
— y compris pour les doubles qui n'ont pas d'écriture courte.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from cfd_validation import (
    TableReference,
    lire_table,
    valider_bornes_tables,
    valider_integration,
    valider_interpolation_tables,
    valider_lecture_tables,
)
from cfd_validation.data.lecture import ecrire_csv

# Des doubles difficiles : sans écriture courte, extrêmes, sous-normaux, zéros signés.
DIFFICILES = np.array([
    0.1 + 0.2, 1 / 3, 2 / 3, np.pi, np.nextafter(0.3, 1.0), np.nextafter(0.3, 0.0),
    5e-324, 2.2250738585072014e-308, 1.7976931348623157e308, -0.0, 0.0, 1e22, 1e23, 123456789.123456789,
])


def _bits(x: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(x, dtype=np.float64).view(np.int64)


def _meme_bits(relu: pd.DataFrame, ecrit: pd.DataFrame) -> None:
    assert list(relu.columns) == list(ecrit.columns)
    for col in ecrit.columns:
        if pd.api.types.is_float_dtype(ecrit[col]):
            a, b = relu[col].to_numpy(dtype=np.float64), ecrit[col].to_numpy()
            assert np.array_equal(np.isnan(a), np.isnan(b)), col
            assert np.array_equal(_bits(a[~np.isnan(a)]), _bits(b[~np.isnan(b)])), col


def test_ecriture_la_plus_courte(tmp_path: Path) -> None:
    df = pd.DataFrame({"mach": [0.3, 0.6, 0.8, 1.2], "lref": [0.2, 0.2, 0.2, 0.2], "cx": [0.3478, 0.1 + 0.2, -0.0, 1e-9]})
    texte = ecrire_csv(df, tmp_path / "t.csv").read_text().splitlines()
    assert texte == ["mach,lref,cx", "0.3,0.2,0.3478", "0.6,0.2,0.30000000000000004", "0.8,0.2,-0.0", "1.2,0.2,1e-09"]
    _meme_bits(lire_table(tmp_path / "t.csv"), df)


def test_relu_au_bit_pres(tmp_path: Path) -> None:
    rng = np.random.default_rng(0)
    aleatoires = rng.normal(size=20_000) * 10.0 ** rng.integers(-30, 30, size=20_000)
    df = pd.DataFrame({"x": np.concatenate([DIFFICILES, aleatoires, [np.nan, np.inf, -np.inf]])})
    _meme_bits(lire_table(ecrire_csv(df, tmp_path / "x.csv")), df)


# -- les pièces des quatre contrôles -----------------------------------------

MACH = np.array([0.3, 0.6, 0.8, 1.2])
ALPHA = np.array([-0.1, 0.0, 0.7, 2.3])
VALEURS = np.add.outer(MACH / 3, ALPHA * 0.1)  # que des réels sans écriture « ronde » à 17 chiffres
DEFAUTS = {"mach": 0.8, "alpha": 0.0}


def _table() -> TableReference:
    return TableReference("T", VALEURS, {"mach": MACH, "alpha": ALPHA}, sonde="s", bornes={"alpha": "extrapole"})


def _code(df: pd.DataFrame) -> pd.DataFrame:
    """Interpolation bilinéaire de VALEURS, saturée en Mach, extrapolée en alpha."""
    m = np.clip(df["mach"].to_numpy(dtype=float), MACH[0], MACH[-1])
    a = df["alpha"].to_numpy(dtype=float)
    i = np.clip(np.searchsorted(MACH, m) - 1, 0, len(MACH) - 2)
    j = np.clip(np.searchsorted(ALPHA, a) - 1, 0, len(ALPHA) - 2)
    t = (m - MACH[i]) / (MACH[i + 1] - MACH[i])
    u = (a - ALPHA[j]) / (ALPHA[j + 1] - ALPHA[j])
    v = ((1 - t) * (1 - u) * VALEURS[i, j] + t * (1 - u) * VALEURS[i + 1, j]
         + (1 - t) * u * VALEURS[i, j + 1] + t * u * VALEURS[i + 1, j + 1])
    return df.assign(s=v)


CONTROLES: dict[str, Callable[[Path], Any]] = {
    "lecture": lambda d: valider_lecture_tables([_table()], _code, DEFAUTS, sortie=d, figures=False, afficher=False),
    "bornes": lambda d: valider_bornes_tables([_table()], _code, DEFAUTS, sortie=d, figures=False, afficher=False),
    "interpolation": lambda d: valider_interpolation_tables([_table()], _code, DEFAUTS, sortie=d, figures=False,
                                                            afficher=False, polaires=False),
}


@pytest.mark.parametrize("controle", list(CONTROLES))
def test_pieces_des_tables(tmp_path: Path, controle: str) -> None:
    res = CONTROLES[controle](tmp_path)
    fichier = tmp_path / "RESULTATS" / "T.csv"
    texte = fichier.read_text()
    assert "0.3," in texte and "0.29999999999999999" not in texte  # lisible…
    _meme_bits(lire_table(fichier), res.tables[0].resultats)  # … et exact
    if controle == "lecture":
        assert "0.29999999999999999" not in (tmp_path / "TABLES" / "T.csv").read_text()
        _meme_bits(lire_table(tmp_path / "TABLES" / "T.csv"), res.tables[0].table.table_plate())


def test_pieces_integration(tmp_path: Path) -> None:
    ref = pd.DataFrame({"mach": np.repeat(MACH, 4), "alpha": np.tile(ALPHA, 4)})
    ref = _code(ref)
    res = valider_integration(ref, ref, entrees=["mach", "alpha"], sorties=["s"], sortie=tmp_path,
                              figures=False, afficher=False)
    for nom, ecrit in (("lignes.csv", res.lignes), ("ecarts.csv", res.ecarts)):
        texte = (tmp_path / nom).read_text()
        assert "0.29999999999999999" not in texte, nom
        _meme_bits(lire_table(tmp_path / nom), ecrit)
