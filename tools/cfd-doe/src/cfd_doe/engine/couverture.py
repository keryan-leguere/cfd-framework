"""Couverture d'un lot par un domaine de nœuds, et généralisation à des tirs non vus (§4.2).

Un instant est **couvert** quand les 2ᵈ sommets de sa cellule sont tous calculés : la table
l'interpole sans extrapoler. Sa propre cellule n'a pas besoin d'avoir été visitée.

* :func:`couvrir` : qui est couvert, en part d'instants, de temps et d'impulsion q̄·dt ;
* :func:`validation_croisee` : le domaine est construit sur ``n`` tirs tirés au hasard, la
  couverture est mesurée sur des tirs **tenus à l'écart**. Tant qu'elle monte avec ``n``, le
  lot est trop petit pour définir le domaine : c'est un indicateur de convergence ;
* :func:`hors_domaine` : la liste nommée des instants non couverts (tir, instant, valeurs).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from cfd_doe.core.occupation import Grille, dilater, occuper, sommets, sommets_tous_presents
from cfd_doe.data.lot import LotVol
from cfd_doe.data.vol import Validation

__all__ = [
    "Couverture",
    "PointCouverture",
    "couvrir",
    "hors_domaine",
    "noeuds_du_lot",
    "points_du_lot",
    "validation_croisee",
]

Entiers = NDArray[np.int64]


def points_du_lot(lot: LotVol, grille: Grille) -> NDArray[np.float64]:
    """Les instants du lot dans l'espace de la grille, ``(n, d)``."""
    return np.stack([lot[axe] for axe in grille.axes], axis=1)


def noeuds_du_lot(
    lot: LotVol, grille: Grille, marges: Mapping[int, int], diagonales: bool
) -> Entiers:
    """Sommets des cellules visitées par le lot, après marge."""
    occ = occuper(grille, points_du_lot(lot, grille))
    return sommets(dilater(occ.cellules, grille, marges, diagonales=diagonales))


@dataclass(frozen=True, eq=False)
class Couverture:
    """Instants couverts, et les trois façons de compter."""

    couvert: NDArray[np.bool_]
    instants: float
    temps: float
    impulsion: float


def couvrir(lot: LotVol, grille: Grille, noeuds: Entiers) -> Couverture:
    """Quels instants du lot la table de nœuds ``noeuds`` interpole-t-elle sans extrapoler ?"""
    idx, dedans = grille.localiser(points_du_lot(lot, grille))
    ok = dedans & sommets_tous_presents(idx, noeuds, grille)
    dt, imp = lot["dt"], lot["qbar"] * lot["dt"]

    def part(w: NDArray[np.float64]) -> float:
        return float(w[ok].sum() / w.sum()) if w.sum() > 0 else 1.0

    return Couverture(ok, float(ok.mean()) if len(ok) else 1.0, part(dt), part(imp))


@dataclass(frozen=True)
class PointCouverture:
    """Moyenne (et pire cas) sur les tirages, pour une taille de lot d'apprentissage."""

    n_appris: int
    n_test: int
    noeuds: float
    instants: float
    instants_min: float
    temps: float
    impulsion: float


def tailles_apprentissage(n_tirs: int, validation: Validation) -> tuple[int, int, tuple[int, ...]]:
    """(tirs de test, tirs apprenables au plus, tailles retenues)."""
    n_test = max(1, round(validation.tenus_a_l_ecart * n_tirs))
    n_max = n_tirs - n_test
    if n_max < 1:
        return n_test, 0, ()
    tailles = validation.appris or tuple(sorted({max(1, n_max * k // 4) for k in (1, 2, 3, 4)}))
    return n_test, n_max, tuple(n for n in tailles if n <= n_max)


def validation_croisee(
    lot: LotVol, grille: Grille, marges: Mapping[int, int], diagonales: bool, validation: Validation
) -> tuple[list[PointCouverture], Couverture | None, LotVol | None]:
    """Couverture de tirs tenus à l'écart par le domaine appris sur ``n`` autres tirs.

    Renvoie un point par taille d'apprentissage, et pour la plus grande, le dernier tirage
    (couverture et lot de test) : de quoi nommer les instants manqués.
    """
    n_test, _, tailles = tailles_apprentissage(lot.n_tirs, validation)
    rng = np.random.default_rng(validation.graine)
    points: list[PointCouverture] = []
    dernier: Couverture | None = None
    test_dernier: LotVol | None = None
    for n_app in tailles:
        mesures = []
        for _ in range(validation.tirages):
            perm = rng.permutation(lot.n_tirs)
            appris, test = lot.sous_lot(perm[:n_app]), lot.sous_lot(perm[lot.n_tirs - n_test :])
            noeuds = noeuds_du_lot(appris, grille, marges, diagonales)
            c = couvrir(test, grille, noeuds)
            mesures.append((len(noeuds), c))
            dernier, test_dernier = c, test
        points.append(
            PointCouverture(
                n_appris=n_app,
                n_test=n_test,
                noeuds=float(np.mean([m[0] for m in mesures])),
                instants=float(np.mean([m[1].instants for m in mesures])),
                instants_min=float(np.min([m[1].instants for m in mesures])),
                temps=float(np.mean([m[1].temps for m in mesures])),
                impulsion=float(np.mean([m[1].impulsion for m in mesures])),
            )
        )
    return points, dernier, test_dernier


def hors_domaine(
    lot: LotVol, grille: Grille, couvert: NDArray[np.bool_], colonnes: Sequence[str] = ()
) -> list[dict[str, object]]:
    """Une ligne par instant non couvert : tir, phase, instant, valeurs des axes, q̄."""
    _, dedans = grille.localiser(points_du_lot(lot, grille))
    lignes: list[dict[str, object]] = []
    for i in np.flatnonzero(~couvert):
        ligne: dict[str, object] = {"tir": lot.noms_tirs[int(lot.tir[i])]}
        if lot.phase is not None:
            ligne["phase"] = lot.noms_phases[int(lot.phase[i])]
        if "t" in lot.valeurs:
            ligne["t"] = float(lot["t"][i])
        for axe in (*grille.axes, *colonnes):
            ligne[axe] = float(lot[axe][i])
        ligne["qbar"] = float(lot["qbar"][i])
        ligne["cause"] = "hors grille" if not dedans[i] else "sommet non calculé"
        lignes.append(ligne)
    return lignes
