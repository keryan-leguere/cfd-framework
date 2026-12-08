"""Retrouver les entrées qui donnent une valeur d'axe : ``f(x) = cible``, point par point.

Un axe de table que le modèle **calcule** à partir de ses entrées (``eta_tab =
f(eta, mach)``, avec des ``if``) n'a pas toujours de relation inverse simple à
écrire. On résout alors ``f(x) = cible`` numériquement, pour tous les points à
la fois : ``f(x, index)`` est vectorisée, ``index`` disant à quel point
appartient chaque ligne (les autres entrées — un autre axe, les défauts —
diffèrent d'un point à l'autre).

Le problème a souvent **plusieurs solutions**, voire une infinité (plus
d'entrées libres que d'équations). La règle :

    on garde la solution **la plus proche du point de départ** (les défauts du
    modèle), la distance étant mesurée en fraction des bornes de recherche.

Selon le nombre ``k`` d'équations (d'axes calculés) et ``m`` d'inconnues
(d'entrées libres) :

- ``k = m = 1`` — **balayage puis bissection**, la méthode sûre : ``f`` est
  évaluée sur une grille régulière des bornes (``points_balayage``), chaque
  changement de signe de ``f − cible`` encadre une racine, on retient
  l'encadrement le plus proche du départ, puis on le réduit par bissection
  jusqu'à deux flottants voisins, dont on garde celui de plus petit résidu. Une
  fonction discontinue (un ``if``) est admise : une bissection qui converge sur
  un saut, et non sur une racine, a un résidu trop grand et le point est
  déclaré **non résolu**. Deux racines dans une même maille du balayage se
  compensent et passent inaperçues : augmenter ``points_balayage``.
- ``k = m ≥ 2`` — **Newton amorti** (jacobienne par différences finies,
  pseudo-inverse, pas réduit tant que le résidu ne baisse pas), depuis le
  départ, puis, pour les seuls points non résolus, depuis une grille de départs
  dans les bornes ; la première solution trouvée est gardée. On part du départ,
  sans garantie que la solution trouvée soit la plus proche.
- ``m > k`` (une infinité de solutions) — on ne bouge que ``k`` entrées à la
  fois, les autres restant au départ : chaque sous-ensemble de ``k`` libres est
  résolu comme ci-dessus (ordre de déclaration), et chaque point garde la
  solution la plus proche du départ. Un point qu'aucun sous-ensemble ne résout
  est confié à Newton sur toutes les libres, depuis le départ (la pseudo-inverse
  y donne le pas de norme minimale).

Un point est **résolu** quand ``|f(x) − cible| ≤ tolerance`` sur chaque
équation, ``x`` restant dans les bornes (vérifié une dernière fois sur la
valeur rendue). Les autres sont rendus ``NaN``, ``resolu = False`` : à
l'appelant de les refuser en les nommant.

NumPy seulement : ``f`` est fournie par l'appelant (une relation Python, ou le
code lui-même lu par une sonde).
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

__all__ = ["POINTS_BALAYAGE", "Resolution", "resoudre"]

#: Points de la grille de balayage d'une inconnue (une équation, une inconnue).
POINTS_BALAYAGE = 65
#: Itérations de Newton au plus, par départ.
ITERATIONS_NEWTON = 60
#: Pas des différences finies, en fraction de l'étendue des bornes.
PAS_RELATIF = 1e-7

#: ``f(x, index)`` : ``x`` (N, m), ``index`` (N,) le point de chaque ligne → (N, k) ou (N,).
Fonction = Callable[[NDArray[np.float64], NDArray[np.intp]], NDArray[np.float64]]
Tableau = NDArray[np.float64]


@dataclass(frozen=True)
class Resolution:
    """Le résultat, point par point.

    ``x`` (n, m) : les entrées trouvées (``NaN`` si non résolu) ; ``residu``
    (n, k) : ``f(x) − cible`` ; ``resolu`` (n,) ; ``bougees`` (n, m) : les
    entrées que la solution retenue a déplacées du départ ; ``distance`` (n,) :
    son écart au départ, en fraction des bornes (norme euclidienne).
    """

    x: Tableau
    residu: Tableau
    resolu: NDArray[np.bool_]
    bougees: NDArray[np.bool_]
    distance: Tableau


def _evaluer(f: Fonction, x: Tableau, index: NDArray[np.intp], k: int) -> Tableau:
    if len(x) == 0:
        return np.zeros((0, k))
    y = np.asarray(f(x, index), dtype=np.float64)
    if y.ndim == 1:
        y = y[:, None]
    if y.shape != (len(x), k):
        raise ValueError(f"la fonction rend {y.shape} valeurs pour {len(x)} points et {k} équations")
    return y


def _distance(x: Tableau, depart: Tableau, etendue: Tableau) -> Tableau:
    return np.asarray(np.sqrt(np.sum(((x - depart) / etendue) ** 2, axis=1)), dtype=np.float64)


def _bissection(f: Fonction, cibles: Tableau, bornes: Tableau, depart: Tableau, tolerance: Tableau,
                points_balayage: int) -> tuple[Tableau, NDArray[np.bool_]]:
    """Une équation, une inconnue : balayage, encadrement le plus proche du départ, bissection."""
    n = len(cibles)
    tous = np.arange(n)
    lo, hi = float(bornes[0, 0]), float(bornes[0, 1])
    grille = np.linspace(lo, hi, points_balayage)
    # Un appel pour tout le balayage : points × grille, le point de chaque ligne dans l'index.
    g = _evaluer(f, np.tile(grille, n)[:, None], np.repeat(tous, points_balayage), 1)
    g = g.reshape(n, points_balayage) - cibles[:, :1]
    d0 = depart[:, 0]
    a, b = np.full(n, np.nan), np.full(n, np.nan)
    meilleure = np.full(n, np.inf)
    for i in range(points_balayage):  # racines exactes sur la grille : un encadrement de largeur nulle
        d = np.abs(grille[i] - d0)
        prendre = (g[:, i] == 0.0) & (d < meilleure)
        a[prendre], b[prendre], meilleure[prendre] = grille[i], grille[i], d[prendre]
    for i in range(points_balayage - 1):
        x0, x1 = grille[i], grille[i + 1]
        d = np.where((d0 >= x0) & (d0 <= x1), 0.0, np.minimum(np.abs(d0 - x0), np.abs(d0 - x1)))
        prendre = ((g[:, i] * g[:, i + 1]) < 0.0) & (d < meilleure)
        a[prendre], b[prendre], meilleure[prendre] = x0, x1, d[prendre]
    trouve = np.isfinite(a)
    ga = np.full(n, np.nan)
    if trouve.any():
        ga[trouve] = _evaluer(f, a[trouve][:, None], tous[trouve], 1)[:, 0] - cibles[trouve, 0]
    actifs = trouve & (a != b)
    for _ in range(2200):  # au pire ~2100 moitiés d'un double à l'autre ; ~60 en pratique
        if not actifs.any():
            break
        idx = np.flatnonzero(actifs)
        mil = a[idx] + (b[idx] - a[idx]) / 2.0
        fini = (mil <= a[idx]) | (mil >= b[idx])  # a et b voisins : plus rien entre eux
        actifs[idx[fini]] = False
        idx, mil = idx[~fini], mil[~fini]
        if not len(idx):
            break
        gm = _evaluer(f, mil[:, None], idx, 1)[:, 0] - cibles[idx, 0]
        zero = gm == 0.0
        a[idx[zero]], b[idx[zero]] = mil[zero], mil[zero]
        actifs[idx[zero]] = False
        meme = (np.sign(gm) == np.sign(ga[idx])) & ~zero
        a[idx[meme]], ga[idx[meme]] = mil[meme], gm[meme]
        b[idx[~meme & ~zero]] = mil[~meme & ~zero]
    x = np.where(trouve, a, np.nan)
    if trouve.any():  # des deux bornes finales, celle dont le résidu est le plus petit
        fin = np.flatnonzero(trouve)
        ra = np.abs(_evaluer(f, a[fin][:, None], fin, 1)[:, 0] - cibles[fin, 0])
        rb = np.abs(_evaluer(f, b[fin][:, None], fin, 1)[:, 0] - cibles[fin, 0])
        x[fin] = np.where(rb < ra, b[fin], a[fin])
    return x[:, None], trouve


def _departs(bornes: Tableau) -> list[Tableau]:
    """Grille de départs déterministe dans les bornes : 5 niveaux en 1D, 3 jusqu'à 4D, 2 au-delà ; 81 au plus."""
    m = len(bornes)
    niveaux = 5 if m == 1 else 3 if m <= 4 else 2
    fractions = (np.arange(niveaux) + 0.5) / niveaux
    return [bornes[:, 0] + np.array(c) * (bornes[:, 1] - bornes[:, 0])
            for c in itertools.product(fractions, repeat=m)][:81]


def _newton_depuis(f: Fonction, cibles: Tableau, bornes: Tableau, x0: Tableau, index: NDArray[np.intp],
                   tolerance: Tableau) -> tuple[Tableau, NDArray[np.bool_]]:
    """Newton amorti, vectorisé, depuis ``x0`` (n, m) pour les points ``index`` ; rend (x, convergé)."""
    m = x0.shape[1]
    k = cibles.shape[1]
    lo, hi = bornes[:, 0], bornes[:, 1]
    x = np.clip(x0.astype(np.float64), lo, hi)
    r = _evaluer(f, x, index, k) - cibles
    ok = np.all(np.abs(r) <= tolerance, axis=1)
    actifs = ~ok & np.all(np.isfinite(r), axis=1)
    facteurs = np.array([1.0, 0.5, 0.25, 0.125])
    for _ in range(ITERATIONS_NEWTON):
        if not actifs.any():
            break
        idx = np.flatnonzero(actifs)
        xi, ri, pts = x[idx], r[idx], index[idx]
        # Jacobienne par différences avant (en arrière contre la borne haute), un appel pour toutes les colonnes.
        h = PAS_RELATIF * (hi - lo)
        pas = np.where(xi + h > hi, -h, h)
        decales = np.repeat(xi[None, :, :], m, axis=0)
        for j in range(m):
            decales[j, :, j] += pas[:, j]
        fd = _evaluer(f, decales.reshape(-1, m), np.tile(pts, m), k).reshape(m, len(idx), k) - cibles[idx][None]
        jac = np.transpose((fd - ri[None]) / pas.T[:, :, None], (1, 2, 0))  # (n, k, m)
        jac = np.where(np.isfinite(jac), jac, 0.0)
        delta = -np.einsum("nmk,nk->nm", np.linalg.pinv(jac), ri)
        # Pas amorti : 1, ½, ¼, ⅛ essayés d'un coup ; le meilleur, s'il fait baisser le résidu.
        essais = np.clip(xi[None] + facteurs[:, None, None] * delta[None], lo, hi)
        re = _evaluer(f, essais.reshape(-1, m), np.tile(pts, len(facteurs)), k).reshape(len(facteurs), len(idx), k)
        re = re - cibles[idx][None]
        normes = np.where(np.all(np.isfinite(re), axis=2), np.max(np.abs(re) / tolerance, axis=2), np.inf)
        meilleur = np.argmin(normes, axis=0)
        colonne = np.arange(len(idx))
        baisse = normes[meilleur, colonne] < np.max(np.abs(ri) / tolerance, axis=1)
        x[idx[baisse]] = essais[meilleur[baisse], colonne[baisse]]
        r[idx[baisse]] = re[meilleur[baisse], colonne[baisse]]
        actifs[idx[~baisse]] = False  # plus de progrès : on s'arrête là pour ce point
        ok[idx] = np.all(np.abs(r[idx]) <= tolerance, axis=1)
        actifs &= ~ok
    return x, ok


def _newton(f: Fonction, cibles: Tableau, bornes: Tableau, depart: Tableau,
            tolerance: Tableau) -> tuple[Tableau, NDArray[np.bool_]]:
    """Newton depuis le départ, puis depuis la grille de départs pour les seuls points non résolus."""
    tous = np.arange(len(cibles))
    x, ok = _newton_depuis(f, cibles, bornes, depart, tous, tolerance)
    for d in _departs(bornes):
        if ok.all():
            break
        reste = np.flatnonzero(~ok)
        xr, okr = _newton_depuis(f, cibles[reste], bornes, np.repeat(d[None, :], len(reste), axis=0), reste, tolerance)
        x[reste[okr]] = xr[okr]
        ok[reste[okr]] = True
    return x, ok


def _carre(f: Fonction, cibles: Tableau, bornes: Tableau, depart: Tableau, tolerance: Tableau,
           points_balayage: int) -> tuple[Tableau, NDArray[np.bool_]]:
    if bornes.shape[0] == 1 and cibles.shape[1] == 1:
        return _bissection(f, cibles, bornes, depart, tolerance, points_balayage)
    return _newton(f, cibles, bornes, depart, tolerance)


def resoudre(
    f: Fonction,
    cibles: Sequence[Sequence[float]] | Tableau,
    bornes: Sequence[tuple[float, float]] | Tableau,
    depart: Sequence[Sequence[float]] | Tableau,
    tolerance: Sequence[float] | Tableau | float,
    *,
    points_balayage: int = POINTS_BALAYAGE,
) -> Resolution:
    """Résout ``f(x) = cible`` pour chaque point ; ``x`` dans ``bornes``, la solution la plus proche de ``depart``.

    ``f(x, index)`` : ``(N, m)`` et le point de chaque ligne → ``(N, k)`` (ou
    ``(N,)`` pour ``k = 1``), vectorisée ; ``cibles`` (n, k) ; ``bornes`` (m, 2) ;
    ``depart`` (n, m), ramené dans les bornes ; ``tolerance`` (k,) ou scalaire,
    absolue, par équation. Méthode et choix entre plusieurs solutions : voir le
    module.
    """
    c = np.asarray(cibles, dtype=np.float64)
    c = c[:, None] if c.ndim == 1 else c
    bo = np.asarray(bornes, dtype=np.float64).reshape(-1, 2)
    n, k = c.shape
    m = len(bo)
    if np.any(~np.isfinite(bo)) or np.any(bo[:, 1] <= bo[:, 0]):
        raise ValueError(f"bornes de recherche invalides : {bo.tolist()} (finies, min < max)")
    tol = np.broadcast_to(np.asarray(tolerance, dtype=np.float64), (k,)).copy()
    if np.any(~(tol > 0)):
        raise ValueError("la tolérance de résolution doit être > 0")
    if points_balayage < 3:
        raise ValueError("points_balayage : au moins 3")
    d = np.asarray(depart, dtype=np.float64).reshape(n, m)
    d = np.clip(np.where(np.isfinite(d), d, (bo[:, 0] + bo[:, 1]) / 2.0), bo[:, 0], bo[:, 1])
    etendue = bo[:, 1] - bo[:, 0]
    if n == 0:
        return Resolution(np.zeros((0, m)), np.zeros((0, k)), np.zeros(0, dtype=bool),
                          np.zeros((0, m), dtype=bool), np.zeros(0))

    if m <= k:
        x, ok = _carre(f, c, bo, d, tol, points_balayage)
    else:
        # Plus d'inconnues que d'équations : k bougent à la fois, les autres restent au départ.
        x, ok = np.full((n, m), np.nan), np.zeros(n, dtype=bool)
        meilleure = np.full(n, np.inf)
        for libres in itertools.combinations(range(m), k):
            sel = list(libres)

            def restreinte(z: Tableau, index: NDArray[np.intp], sel: list[int] = sel) -> Tableau:
                plein = d[index].copy()
                plein[:, sel] = z
                return f(plein, index)

            xs, oks = _carre(restreinte, c, bo[sel], d[:, sel], tol, points_balayage)
            plein = d.copy()
            plein[:, sel] = xs
            dist = _distance(plein, d, etendue)
            mieux = oks & (dist < meilleure)
            x[mieux], meilleure[mieux], ok[mieux] = plein[mieux], dist[mieux], True
        if not ok.all():
            reste = np.flatnonzero(~ok)

            def sur_reste(z: Tableau, index: NDArray[np.intp]) -> Tableau:
                return f(z, reste[index])

            xr, okr = _newton(sur_reste, c[reste], bo, d[reste], tol)
            x[reste[okr]] = xr[okr]
            ok[reste[okr]] = True

    x = np.where(ok[:, None], x, np.nan)
    residu = np.full((n, k), np.nan)
    if ok.any():  # contrôle final, sur la valeur rendue
        i = np.flatnonzero(ok)
        residu[i] = _evaluer(f, x[i], i, k) - c[i]
        perdus = i[~np.all(np.abs(residu[i]) <= tol, axis=1)]
        ok[perdus] = False
        x[perdus] = np.nan
    return Resolution(
        x=x, residu=residu, resolu=ok,
        bougees=np.where(ok[:, None], x != d, False),
        distance=np.where(ok, _distance(np.where(ok[:, None], x, d), d, etendue), np.nan),
    )
