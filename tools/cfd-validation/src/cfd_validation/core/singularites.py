"""Nœuds d'une table qui méritent un coup d'œil : valeurs non finies, pics isolés.

Ce n'est **pas** un contrôle : c'est une liste de nœuds à regarder, classée, que
l'inspection montre sur ses coupes. Une faute de saisie (``3.478`` pour
``0.3478``, un signe perdu) y monte en tête.

**Résidu.** Le long de l'axe ``k``, chaque nœud intérieur est comparé à la droite
qui joint ses deux voisins (grille non uniforme prise en compte) :
``r = v_i − ((x_{i+1} − x_i)·v_{i−1} + (x_i − x_{i−1})·v_{i+1}) / (x_{i+1} − x_{i−1})``,
rapporté à l'échelle de l'axe : le résidu médian de la table le long de cet axe
(robuste : une faute ne la déplace pas), au moins ``1e-4 ×`` l'étendue des
valeurs — une table linéaire selon un axe, ou nulle sur des plans entiers (un
incrément de gouverne), a un résidu médian nul, et chaque arrondi y crierait.

**Score : le minimum sur les axes.** Une faute de saisie écarte le nœud de ses
voisins *dans toutes les directions* ; une vraie raideur — le pic transsonique
d'un CX — ne le fait que le long de son axe (Mach), et reste régulière le long
des autres (alpha). Prendre le plus petit score des axes où le nœud est
intérieur sépare les deux. Mesuré sur les dix tables de MODELE_AERO, nœud fauté
tiré au hasard : un seul faux positif à 10 (DCXB, score 10.7) ; une valeur ×10
et un signe perdu sont trouvés 8 fois sur 10, un décalage de 10 % de l'étendue
3 fois sur 10 (les manqués sont au bord, ou sous la raideur naturelle).

**Angle mort.** Un nœud au bord d'un axe n'est jugé que par les autres axes ; un
coin (au bord de tous) ne l'est jamais. Un résidu extrapolé depuis les deux
voisins intérieurs a été essayé : sa dispersion naturelle relève l'échelle et
fait perdre plus de fautes qu'il n'en trouve.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

__all__ = ["PLANCHER", "SEUIL", "Singularite", "chercher_singularites"]

#: Score au-delà duquel un nœud est signalé.
SEUIL = 10.0
#: Échelle minimale des résidus, en fraction de l'étendue des valeurs de la table.
PLANCHER = 1e-4


@dataclass(frozen=True)
class Singularite:
    """Un nœud signalé : indices (base 0, ordre des axes), raison, score, axe le plus parlant."""

    indices: tuple[int, ...]
    raison: str  # "non fini" | "pic"
    score: float
    axe: int | None = None
    attendu: float | None = None  # la droite des voisins le long de ``axe``


def _residus(v: NDArray[np.float64], g: NDArray[np.float64], k: int) -> NDArray[np.float64]:
    """Résidu de chaque nœud intérieur le long de l'axe ``k`` (NaN aux bords)."""
    w = np.moveaxis(v, k, -1)
    r = np.full(w.shape, np.nan)
    h0 = g[1:-1] - g[:-2]
    h1 = g[2:] - g[1:-1]
    with np.errstate(invalid="ignore"):
        r[..., 1:-1] = w[..., 1:-1] - (h1 * w[..., :-2] + h0 * w[..., 2:]) / (h0 + h1)
    return np.moveaxis(r, -1, k)


def chercher_singularites(
    valeurs: NDArray[np.float64], grilles: tuple[NDArray[np.float64], ...], *, seuil: float = SEUIL, maximum: int = 50
) -> list[Singularite]:
    """Les nœuds non finis, puis les pics, du plus fort au plus faible (``maximum`` au plus)."""
    v = np.asarray(valeurs, dtype=np.float64)
    trouves: list[Singularite] = [
        Singularite(tuple(int(i) for i in idx), "non fini", float("inf")) for idx in np.argwhere(~np.isfinite(v))
    ]
    finies = v[np.isfinite(v)]
    if finies.size == 0:
        return trouves[:maximum]
    plancher = PLANCHER * max(float(finies.max() - finies.min()), float(np.abs(finies).max()), 1e-300)

    score = np.full(v.shape, np.inf)
    axe = np.full(v.shape, -1)
    attendu = np.full(v.shape, np.nan)
    juge = np.zeros(v.shape, dtype=bool)
    for k, g in enumerate(grilles):
        if len(g) < 3:
            continue
        r = _residus(v, np.asarray(g, dtype=np.float64), k)
        a = np.abs(r)
        echelle = max(float(np.median(a[np.isfinite(a)])), plancher) if np.isfinite(a).any() else np.inf
        with np.errstate(invalid="ignore", divide="ignore"):
            s = np.where(np.isfinite(a), a / echelle, np.inf)
        plus_petit = s < score
        score = np.where(plus_petit, s, score)
        axe = np.where(plus_petit, k, axe)
        attendu = np.where(plus_petit, v - r, attendu)
        juge |= np.isfinite(a)
    signales = juge & np.isfinite(score) & (score > seuil) & np.isfinite(v)
    pics = sorted(
        (Singularite(tuple(int(i) for i in idx), "pic", float(score[tuple(idx)]), int(axe[tuple(idx)]),
                     float(attendu[tuple(idx)]))
         for idx in np.argwhere(signales)),
        key=lambda s: (-s.score, s.indices),
    )
    return (trouves + pics)[:maximum]
