"""Occupation d'une grille de table par un nuage de points (``00_DOC/03_DOMAINE_TRAJECTOIRES.md`` §3.3).

La **grille** est celle de la future table : un jeu de niveaux croissants par axe. Chaque
point du nuage tombe dans une **cellule** (l'hyper-rectangle entre deux niveaux consécutifs
de chaque axe). Une interpolation multilinéaire n'y lit que les 2ⁿ **sommets** de la
cellule : si tous les sommets des cellules visitées sont calculés, aucun point du nuage
n'est extrapolé. Le domaine à calculer est donc l'ensemble de ces sommets.

Tout est en indices entiers : une cellule ``c`` (forme ``(d,)``, ``0 ≤ c[k] ≤ n_k − 2``) a
pour sommets les nœuds ``c + o``, ``o ∈ {0, 1}^d``. Les ensembles se comparent par **clé**
(indice aplati, :func:`numpy.ravel_multi_index`).

NumPy seulement.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import product

import numpy as np
from numpy.typing import ArrayLike, NDArray

__all__ = [
    "Grille",
    "Occupation",
    "cles",
    "dilater",
    "hdr",
    "noeuds_par_bandes",
    "occuper",
    "sommets",
    "sommets_tous_presents",
]

Entiers = NDArray[np.int64]
Reels = NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class Grille:
    """Niveaux de chaque axe de la table, strictement croissants, au moins deux par axe."""

    axes: tuple[str, ...]
    niveaux: tuple[Reels, ...]

    def __post_init__(self) -> None:
        if len(self.axes) != len(self.niveaux) or not self.axes:
            raise ValueError("grille : un jeu de niveaux par axe, au moins un axe")
        if len(set(self.axes)) != len(self.axes):
            raise ValueError("grille : axe en double")
        for nom, n in zip(self.axes, self.niveaux):
            if n.ndim != 1 or n.size < 2 or np.any(np.diff(n) <= 0):
                raise ValueError(
                    f"grille, axe {nom} : au moins deux niveaux strictement croissants"
                )

    @property
    def dimension(self) -> int:
        return len(self.axes)

    @property
    def forme_noeuds(self) -> tuple[int, ...]:
        return tuple(int(n.size) for n in self.niveaux)

    @property
    def forme_cellules(self) -> tuple[int, ...]:
        return tuple(int(n.size) - 1 for n in self.niveaux)

    @property
    def n_noeuds(self) -> int:
        """Nœuds du pavé complet : ce que coûterait la table entière."""
        return int(np.prod(self.forme_noeuds, dtype=np.int64))

    def index(self, nom: str) -> int:
        return self.axes.index(nom)

    def coordonnees(self, noeuds: Entiers) -> Reels:
        """Valeurs physiques des nœuds ``(m, d)`` d'indices donnés."""
        return np.stack([self.niveaux[k][noeuds[:, k]] for k in range(self.dimension)], axis=1)

    def localiser(self, points: ArrayLike) -> tuple[Entiers, NDArray[np.bool_]]:
        """Cellule de chaque point ``(n, d)`` et masque « dans la grille ».

        Un point hors des niveaux extrêmes est rangé dans la cellule du bord (ce qu'une table
        ferait en extrapolant) et signalé ``False`` : aucun choix de nœuds ne le couvre.
        Un point exactement sur le dernier niveau appartient à la dernière cellule.
        """
        x = np.asarray(points, dtype=float)
        if x.ndim != 2 or x.shape[1] != self.dimension:
            raise ValueError(f"points : forme (n, {self.dimension}) attendue, reçu {x.shape}")
        idx = np.empty(x.shape, dtype=np.int64)
        dedans = np.ones(len(x), dtype=bool)
        for k, n in enumerate(self.niveaux):
            dedans &= (x[:, k] >= n[0]) & (x[:, k] <= n[-1])
            idx[:, k] = np.clip(np.searchsorted(n, x[:, k], side="right") - 1, 0, n.size - 2)
        return idx, dedans


def cles(indices: Entiers, forme: Sequence[int]) -> Entiers:
    """Clé entière unique de chaque ligne d'indices (cellules ou nœuds)."""
    if len(indices) == 0:
        return np.zeros(0, dtype=np.int64)
    return np.asarray(np.ravel_multi_index(tuple(indices.T), tuple(forme)), dtype=np.int64)


def _decalages(dimension: int) -> Entiers:
    return np.array(list(product((0, 1), repeat=dimension)), dtype=np.int64)


def sommets(cellules: Entiers) -> Entiers:
    """Nœuds (sans doublon, triés) de toutes les cellules ``(m, d)`` données."""
    if len(cellules) == 0:
        return np.zeros((0, cellules.shape[1]), dtype=np.int64)
    d = cellules.shape[1]
    tous = (cellules[:, None, :] + _decalages(d)[None]).reshape(-1, d)
    return np.unique(tous, axis=0)


def sommets_tous_presents(cellules: Entiers, noeuds: Entiers, grille: Grille) -> NDArray[np.bool_]:
    """Pour chaque cellule ``(n, d)`` : ses 2ᵈ sommets sont-ils tous dans ``noeuds`` ?

    C'est le vrai critère de non-extrapolation d'un point : sa cellule n'a pas besoin d'avoir
    été visitée, il suffit que ses sommets aient été calculés pour une cellule voisine.
    """
    forme = grille.forme_noeuds
    connus = cles(noeuds, forme)
    ok = np.ones(len(cellules), dtype=bool)
    for o in _decalages(grille.dimension):
        ok &= np.isin(cles(cellules + o, forme), connus)
    return ok


@dataclass(frozen=True, eq=False)
class Occupation:
    """Cellules visitées, poids cumulés de chacune, et cellule de chaque point."""

    grille: Grille
    cellules: Entiers  # (m, d), sans doublon
    poids: Mapping[str, Reels]  # nom -> (m,), somme des poids des points de la cellule
    inverse: Entiers  # (n,) cellule de chaque point, indice dans ``cellules``
    dans_grille: NDArray[np.bool_]  # (n,)

    @property
    def noeuds(self) -> Entiers:
        return sommets(self.cellules)


def occuper(
    grille: Grille, points: ArrayLike, poids: Mapping[str, ArrayLike] | None = None
) -> Occupation:
    """Range les points dans les cellules ; cumule chaque poids par cellule.

    Les points hors grille sont rangés au bord (voir :meth:`Grille.localiser`) mais comptés
    dans ``dans_grille`` : à signaler, puisqu'aucun nœud ne les couvrira.
    """
    idx, dedans = grille.localiser(points)
    cellules, inverse = np.unique(idx, axis=0, return_inverse=True)
    inverse = np.asarray(inverse, dtype=np.int64).ravel()
    cumuls = {
        nom: np.bincount(inverse, weights=np.asarray(w, dtype=float), minlength=len(cellules))
        for nom, w in (poids or {}).items()
    }
    return Occupation(grille, np.asarray(cellules, dtype=np.int64), cumuls, inverse, dedans)


def hdr(poids: ArrayLike, fraction: float) -> Entiers:
    """Région de plus haute densité discrète : les cellules les plus lourdes jusqu'à ``fraction``.

    Renvoie les indices des cellules retenues (les plus lourdes d'abord) : le plus petit
    ensemble de cellules dont le poids cumulé atteint ``fraction`` du total.
    """
    w = np.asarray(poids, dtype=float)
    if not 0 < fraction <= 1:
        raise ValueError("fraction : dans ]0, 1]")
    if w.size == 0 or w.sum() <= 0:
        return np.zeros(0, dtype=np.int64)
    ordre = np.argsort(w, kind="stable")[::-1]
    cumul = np.cumsum(w[ordre]) / w.sum()
    k = int(np.searchsorted(cumul, fraction - 1e-12)) + 1
    return np.asarray(ordre[: min(k, w.size)], dtype=np.int64)


def dilater(
    cellules: Entiers, grille: Grille, marges: Mapping[int, int], *, diagonales: bool = False
) -> Entiers:
    """Ajoute les cellules voisines, ``marges[k]`` cellules de part et d'autre sur l'axe ``k``.

    ``diagonales=False`` (défaut) : voisines le long d'un seul axe à la fois (en croix), ce
    qui coûte peu ; ``True`` : tout le produit des décalages, voisines en diagonale comprises
    (3ᵈ − 1 voisines à une cellule de marge sur chaque axe, cher en grande dimension).
    """
    d = grille.dimension
    if not marges or all(m == 0 for m in marges.values()):
        return cellules
    if any(m < 0 for m in marges.values()):
        raise ValueError("marges : des entiers positifs")
    if diagonales:
        plages = [range(-marges.get(k, 0), marges.get(k, 0) + 1) for k in range(d)]
        decalages = np.array(list(product(*plages)), dtype=np.int64)
    else:
        liste = [np.zeros(d, dtype=np.int64)]
        for k, m in marges.items():
            for s in range(1, m + 1):
                for signe in (-1, 1):
                    e = np.zeros(d, dtype=np.int64)
                    e[k] = signe * s
                    liste.append(e)
        decalages = np.array(liste)
    haut = np.array(grille.forme_cellules, dtype=np.int64) - 1
    tous = np.clip((cellules[:, None, :] + decalages[None]).reshape(-1, d), 0, haut)
    return np.asarray(np.unique(tous, axis=0), dtype=np.int64)


def noeuds_par_bandes(grille: Grille, points: ArrayLike, axe: int, bornes: Sequence[float]) -> int:
    """Nœuds d'un pavé **par bande** de l'axe ``axe`` (la méthode de cfd-traj, pour comparaison).

    Dans chaque bande ``[b_i, b_{i+1}]`` : les niveaux de ``axe`` compris dans la bande, et sur
    les autres axes les niveaux qui encadrent les points de la bande (du niveau juste
    sous le minimum au niveau juste au-dessus du maximum). Les pavés se recouvrent aux
    niveaux de frontière : le compte les additionne, comme cfd-traj.
    """
    x = np.asarray(points, dtype=float)
    total = 0
    for bas, haut in zip(bornes[:-1], bornes[1:]):
        dans = (x[:, axe] >= bas) & (x[:, axe] <= haut)
        n = int(((grille.niveaux[axe] >= bas) & (grille.niveaux[axe] <= haut)).sum())
        if not dans.any() or n == 0:
            continue
        for k, niv in enumerate(grille.niveaux):
            if k == axe:
                continue
            lo, hi = float(x[dans, k].min()), float(x[dans, k].max())
            i_lo = max(int(np.searchsorted(niv, lo, side="right")) - 1, 0)
            i_hi = min(int(np.searchsorted(niv, hi, side="left")), niv.size - 1)
            n *= i_hi - i_lo + 1
        total += n
    return total
