"""Occupation d'une grille de table (``core/occupation.py``) et couverture (``engine/couverture.py``).

Les fonctions vectorisées sont comparées à une version naïve (boucles, ensembles de tuples) :
celle des scripts de démonstration ``00_DOC/03_DEMO``, qu'elles remplacent.
"""

from __future__ import annotations

from itertools import product

import numpy as np
import pytest

from cfd_doe.core.occupation import (
    Grille,
    dilater,
    hdr,
    noeuds_par_bandes,
    occuper,
    sommets,
    sommets_tous_presents,
)
from cfd_doe.data.lot import ErreurLot, LotVol
from cfd_doe.data.vol import Validation
from cfd_doe.engine.couverture import couvrir, hors_domaine, validation_croisee


def _grille() -> Grille:
    return Grille(
        ("mach", "alpha", "beta"),
        (
            np.array([0.1, 0.5, 0.9, 1.2, 2.0, 3.0]),
            np.arange(-10, 12.5, 2.5),
            np.arange(-5, 7.5, 2.5),
        ),
    )


def _nuage(n: int = 400, graine: int = 0) -> np.ndarray:
    rng = np.random.default_rng(graine)
    m = rng.uniform(0.1, 3.0, n)
    a = np.clip(rng.normal(0, 3, n), -10, 10)
    b = np.clip(rng.normal(0, 1.5, n), -5, 5)
    return np.stack([m, a, b], 1)


def _cellule_naive(g: Grille, x: np.ndarray) -> tuple[int, ...]:
    out = []
    for k, niv in enumerate(g.niveaux):
        i = 0
        while i < niv.size - 2 and x[k] >= niv[i + 1]:
            i += 1
        out.append(i)
    return tuple(out)


def test_grille_refuse_les_niveaux_non_croissants() -> None:
    with pytest.raises(ValueError, match="croissants"):
        Grille(("a",), (np.array([0.0, 0.0, 1.0]),))
    with pytest.raises(ValueError, match="double"):
        Grille(("a", "a"), (np.array([0.0, 1.0]), np.array([0.0, 1.0])))


def test_localiser_egale_la_version_naive_et_range_le_dernier_niveau() -> None:
    g = _grille()
    x = _nuage()
    idx, dedans = g.localiser(x)
    assert dedans.all()
    assert [tuple(r) for r in idx] == [_cellule_naive(g, p) for p in x]
    bord, ok = g.localiser(np.array([[3.0, 10.0, 5.0], [3.5, 0.0, 0.0]]))
    assert tuple(bord[0]) == (4, 7, 3)  # dernier niveau -> dernière cellule
    assert ok.tolist() == [True, False]  # Mach 3,5 hors grille


def test_sommets_et_cellules_egalent_la_version_naive() -> None:
    g = _grille()
    x = _nuage()
    occ = occuper(g, x, {"un": np.ones(len(x))})
    attendu_cellules = {_cellule_naive(g, p) for p in x}
    assert {tuple(c) for c in occ.cellules} == attendu_cellules
    attendu_noeuds = {
        tuple(c[k] + o[k] for k in range(3))
        for c in attendu_cellules
        for o in product((0, 1), repeat=3)
    }
    assert {tuple(n) for n in occ.noeuds} == attendu_noeuds
    assert occ.poids["un"].sum() == len(x)
    # l'inverse renvoie bien chaque point à sa cellule
    assert all(
        tuple(occ.cellules[occ.inverse[i]]) == _cellule_naive(g, x[i]) for i in range(len(x))
    )


def test_hdr_prend_les_plus_lourdes_jusqu_a_la_part() -> None:
    w = np.array([1.0, 50.0, 30.0, 19.0])
    assert sorted(hdr(w, 0.5).tolist()) == [1]
    assert sorted(hdr(w, 0.8).tolist()) == [1, 2]
    assert sorted(hdr(w, 0.99).tolist()) == [1, 2, 3]
    assert sorted(hdr(w, 1.0).tolist()) == [0, 1, 2, 3]
    with pytest.raises(ValueError):
        hdr(w, 0.0)


def test_dilater_en_croix_et_en_diagonale() -> None:
    g = _grille()
    c = np.array([[2, 4, 2]])
    croix = {tuple(r) for r in dilater(c, g, {1: 1, 2: 1})}
    assert croix == {(2, 4, 2), (2, 3, 2), (2, 5, 2), (2, 4, 1), (2, 4, 3)}
    diag = {tuple(r) for r in dilater(c, g, {1: 1, 2: 1}, diagonales=True)}
    assert len(diag) == 9 and (2, 3, 1) in diag
    # au bord : rabattu dans la grille
    bord = {tuple(r) for r in dilater(np.array([[0, 0, 0]]), g, {0: 2})}
    assert bord == {(0, 0, 0), (1, 0, 0), (2, 0, 0)}
    assert dilater(c, g, {}) is c


def test_sommets_tous_presents_ne_demande_pas_la_cellule_visitee() -> None:
    g = _grille()
    a = np.array([[1, 1, 1]])
    b = np.array([[1, 2, 1]])  # voisine : partage une face, pas tous les sommets
    noeuds = sommets(np.vstack([a, b]))
    assert sommets_tous_presents(np.vstack([a, b]), noeuds, g).all()
    assert not sommets_tous_presents(np.array([[1, 3, 1]]), sommets(a), g).any()
    # cellule jamais visitée mais dont les sommets sont fournis par ses voisines
    tour = np.array([[i, j, 0] for i in (0, 2) for j in (0, 1, 2)] + [[1, 0, 0], [1, 2, 0]])
    assert sommets_tous_presents(np.array([[1, 1, 0]]), sommets(tour), g).all()


def test_noeuds_par_bandes() -> None:
    g = Grille(("m", "a"), (np.array([0.0, 1.0, 2.0, 3.0]), np.arange(-5.0, 6.0, 1.0)))
    x = np.array([[0.5, -1.5], [0.7, 0.5], [2.5, 3.2]])
    # bande [0, 1] : 2 niveaux de m ; a dans [-2, 1] -> 4 niveaux = 8
    # bande [1, 3] : 3 niveaux de m ; a dans [3, 4] -> 2 niveaux = 6
    assert noeuds_par_bandes(g, x, 0, [0.0, 1.0, 3.0]) == 14


# --- couverture -----------------------------------------------------------------------------


def _lot(n_tirs: int = 12, graine: int = 1) -> LotVol:
    rng = np.random.default_rng(graine)
    m, a, b, tir = [], [], [], []
    for i in range(n_tirs):
        t = np.linspace(0, 1, 60)
        m.append(0.2 + 2.6 * t)
        a.append(4 * np.sin(6 * t + rng.uniform(0, 6)) * np.exp(-t))
        b.append(rng.normal(0, 0.8) * np.cos(4 * t))
        tir.append(np.full(60, i))
    a_, b_ = np.concatenate(a), np.concatenate(b)
    valeurs = {
        "mach": np.concatenate(m),
        "alpha": a_,
        "beta": b_,
        "alphat": np.degrees(np.arccos(np.cos(np.radians(a_)) * np.cos(np.radians(b_)))),
        "dt": np.full(len(a_), 1 / 60),
        "qbar": np.full(len(a_), 1e4),
        "t": np.tile(np.linspace(0, 1, 60), n_tirs),
    }
    return LotVol(
        valeurs, np.concatenate(tir).astype(np.int64), tuple(f"tir_{i:02d}" for i in range(n_tirs))
    )


def test_lotvol_refuse_une_grandeur_absente() -> None:
    with pytest.raises(ErreurLot, match="qbar"):
        LotVol(
            {
                "mach": np.zeros(1),
                "alpha": np.zeros(1),
                "beta": np.zeros(1),
                "alphat": np.zeros(1),
                "dt": np.zeros(1),
            },
            np.zeros(1, dtype=np.int64),
            ("a",),
        )


def test_le_lot_est_couvert_par_ses_propres_noeuds() -> None:
    g, lot = _grille(), _lot()
    from cfd_doe.engine.couverture import noeuds_du_lot, points_du_lot

    c = couvrir(lot, g, noeuds_du_lot(lot, g, {}, False))
    assert c.instants == c.temps == c.impulsion == 1.0
    # un domaine vide ne couvre rien, et chaque instant est nommé
    vide = couvrir(lot, g, np.zeros((0, 3), dtype=np.int64))
    assert vide.instants == 0
    manques = hors_domaine(lot, g, vide.couvert)
    assert len(manques) == lot.n_instants
    assert manques[0]["tir"] == "tir_00" and manques[0]["cause"] == "sommet non calculé"
    assert points_du_lot(lot, g).shape == (lot.n_instants, 3)


def test_validation_croisee_monte_avec_le_lot_et_la_marge() -> None:
    g, lot = _grille(), _lot(n_tirs=16)
    v = Validation(tenus_a_l_ecart=0.25, tirages=4, graine=3, appris=(2, 12))
    points, dernier, test = validation_croisee(lot, g, {}, False, v)
    assert [p.n_appris for p in points] == [2, 12]
    assert all(p.n_test == 4 for p in points)
    assert points[1].instants >= points[0].instants
    assert points[1].noeuds > points[0].noeuds
    assert dernier is not None and test is not None and test.n_tirs == 4
    avec_marge, _, _ = validation_croisee(lot, g, {1: 1, 2: 1}, False, v)
    assert avec_marge[0].instants >= points[0].instants
    assert avec_marge[0].noeuds > points[0].noeuds


def test_sous_lot_renumerote() -> None:
    lot = _lot(n_tirs=5)
    s = lot.sous_lot([4, 1])
    assert s.noms_tirs == ("tir_04", "tir_01")
    assert sorted(set(s.tir.tolist())) == [0, 1]
    assert s.n_instants == 120
