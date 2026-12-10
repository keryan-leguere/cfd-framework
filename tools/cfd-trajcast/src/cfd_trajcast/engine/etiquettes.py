"""Où poser une étiquette (ou un marqueur) d'événement sans cacher la fusée ni le vol.

Un marqueur posé **sur** le point du vol cache la maquette, dont le corps ne fait que
quelques pixels d'épaisseur, justement là où elle est dessinée. Les quatre sorties de la
vue d'ensemble (figure, animation, schéma SVG, rendu) l'écartent donc du point, relié par
un trait fin. La recherche est la même pour toutes, en coordonnées d'écran — pixels ou
points, ``y`` vers le haut ou vers le bas, peu importe : on part de la normale au vol, du
côté extérieur à la courbe, et on s'éloigne jusqu'à trouver une place libre.

NumPy seulement.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray

from cfd_trajcast.core.camera import BoiteEnsemble, pas_inferieur

__all__ = ["Rect", "attache", "emprises", "espacer_valeurs", "normale_au_vol", "placer", "se_recouvrent",
           "valeurs_graduees"]

Tableau = NDArray[np.float64]
Rect = tuple[float, float, float, float]

#: Directions essayées, en degrés autour de la normale : d'un côté, de l'autre, puis de biais.
DIRECTIONS = (0, 180, 25, -25, 155, 205, 50, -50, 130, 230, 75, -75, 105, 255)


def se_recouvrent(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def emprises(xy: Tableau, morceaux: int = 12) -> list[Rect]:
    """Ce que couvre un nuage de points allongé (la maquette projetée), en petits rectangles.

    Une fusée de biais ne remplit pas son rectangle englobant : découpée le long de son
    grand axe, elle ne réserve que sa silhouette.
    """
    xy = np.asarray(xy, dtype=float)
    xy = xy[np.isfinite(xy).all(axis=1)]
    if len(xy) == 0:
        return []
    centre = xy.mean(axis=0)
    _, _, vt = np.linalg.svd(xy - centre, full_matrices=False)
    s = (xy - centre) @ vt[0]
    if not np.ptp(s) > 0:
        return [(float(xy[:, 0].min()), float(xy[:, 1].min()), float(xy[:, 0].max()), float(xy[:, 1].max()))]
    tranche = np.minimum(((s - s.min()) / np.ptp(s) * morceaux).astype(int), morceaux - 1)
    out = []
    for k in range(morceaux):
        p = xy[tranche == k]
        if len(p):
            out.append((float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())))
    return out


def normale_au_vol(trace: Tableau, k: int) -> Tableau:
    """Normale unitaire à la courbe projetée ``trace`` au point ``k``, du côté opposé à son
    centre (l'extérieur d'une cloche, là où il n'y a rien)."""
    n = len(trace)
    pas = max(1, n // 200)
    tangente = trace[min(n - 1, k + pas)] - trace[max(0, k - pas)]
    longueur = float(np.hypot(*tangente))
    normale = np.array([-tangente[1], tangente[0]]) / longueur if longueur > 1e-9 else np.array([1.0, 0.0])
    if (trace[k] - trace.mean(axis=0)) @ normale < 0:
        normale = -normale
    return np.asarray(normale, dtype=float)


def placer(point: Tableau, taille: tuple[float, float], normale: Tableau, occupe: Sequence[Rect], *,
           ecart: float, pas: float, essais: int = 14,
           dedans: Callable[[Rect], bool] | None = None) -> Rect:
    """Le rectangle ``taille`` libre le plus proche de ``point``, à ``ecart`` au moins.

    ``occupe`` : ce qu'il ne doit pas recouvrir ; ``dedans`` : condition supplémentaire (tenir
    dans l'image). Rien de libre : la première position qui satisfait ``dedans``.
    """
    w, h = taille
    premier: Rect | None = None
    repli: Rect | None = None
    angle0 = float(np.arctan2(normale[1], normale[0]))
    for k in range(essais):
        d = ecart + k * pas
        for deg in DIRECTIONS:
            a = angle0 + np.radians(deg)
            u = np.array([np.cos(a), np.sin(a)])
            # Distance du point au bord du rectangle, pas à son centre : un texte long s'écarte
            # plus quand il est de côté que quand il est au-dessus.
            recul = min(w / 2 / max(abs(u[0]), 1e-9), h / 2 / max(abs(u[1]), 1e-9))
            c = np.asarray(point, dtype=float) + (d + recul) * u
            rect = (float(c[0] - w / 2), float(c[1] - h / 2), float(c[0] + w / 2), float(c[1] + h / 2))
            premier = premier or rect
            if dedans is not None and not dedans(rect):
                continue
            repli = repli or rect
            if not any(se_recouvrent(rect, o) for o in occupe):
                return rect
    resultat = repli or premier
    assert resultat is not None
    return resultat


def valeurs_graduees(boite: BoiteEnsemble, axe: int) -> Tableau:
    """Valeurs étiquetées sur l'axe ``axe`` : les graduations de la grille (pas commun aux trois
    axes, proportions vraies), affinées (1, 2, 5 × 10ⁿ) jusqu'à en avoir quatre — un vol de 2 km
    de portée pour 7 km de haut aurait sinon « 0 » pour seule graduation."""
    pas = boite.pas
    for _ in range(5):
        valeurs = boite.graduations(axe, pas)
        if len(valeurs) >= 4:
            break
        pas = pas_inferieur(pas)
    return valeurs


def espacer_valeurs(valeurs: Tableau, pieds: Tableau, tailles: list[tuple[float, float]], jeu: float,
                    ) -> NDArray[np.int64]:
    """Indices d'une valeur sur 1, 2, 4 ou 5 (multiples ronds) telle que les nombres ne se touchent pas."""
    if len(valeurs) < 2:
        return np.arange(len(valeurs), dtype=np.int64)
    rangs = np.round(valeurs / (valeurs[1] - valeurs[0])).astype(int)
    k = np.arange(len(valeurs), dtype=np.int64)
    for saut in (1, 2, 5, 10, 20):
        k = np.flatnonzero(rangs % saut == 0).astype(np.int64)
        if all(abs(pieds[b][0] - pieds[a][0]) >= (tailles[a][0] + tailles[b][0]) / 2 + jeu
               or abs(pieds[b][1] - pieds[a][1]) >= (tailles[a][1] + tailles[b][1]) / 2 + 0.3 * jeu
               for a, b in zip(k, k[1:])):
            break
    return k


def attache(rect: Rect, point: Tableau) -> Tableau:
    """Le point du rectangle le plus proche de ``point`` : où accrocher le trait de rappel."""
    return np.array([np.clip(point[0], rect[0], rect[2]), np.clip(point[1], rect[1], rect[3])], dtype=float)
