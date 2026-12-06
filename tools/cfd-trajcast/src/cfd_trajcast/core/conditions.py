"""Conditions de vol d'un instant : angles aérodynamiques, poids temporels, pression dynamique.

Tout ce qui ne demande ni position ni attitude : c'est la matière d'un *lot* de
trajectoires (``data/lot.py``) donné directement en (t, Mach, altitude, α, β…).

Angles en **degrés**, conventions de cfd-doe (``cfd_doe/core/angles.py``,
``00_DOC/01_BASE_AERO.md`` §2) recopiées ici pour que les deux paquets parlent du même
φa : x avant, y droite, z bas ; αt = acos(cos α cos β) ; φa = atan2(sin β, sin α cos β)
ramené dans [0, 360[, et φa = 0 par convention quand αt = 0.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray

from cfd_trajcast.core.atmosphere import GAMMA, pression

__all__ = [
    "ALPHAT_PHIA_DEFINI",
    "ecart_angulaire",
    "incidence_totale",
    "pas_temporels",
    "pression_dynamique",
    "roulis_aerodynamique",
]

Tableau = NDArray[np.float64]

#: En dessous de cette incidence totale (deg), φa n'a pas de sens : on ne le compare pas.
ALPHAT_PHIA_DEFINI = 0.5


def incidence_totale(alpha: ArrayLike, beta: ArrayLike) -> Tableau:
    """αt = acos(cos α cos β), en degrés."""
    c = np.cos(np.radians(alpha)) * np.cos(np.radians(beta))
    return np.asarray(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))), dtype=float)


def roulis_aerodynamique(alpha: ArrayLike, beta: ArrayLike) -> Tableau:
    """φa = atan2(sin β, sin α cos β) dans [0, 360[ ; 0 là où αt est nul."""
    a, b = np.radians(np.asarray(alpha, dtype=float)), np.radians(np.asarray(beta, dtype=float))
    phia = np.mod(np.degrees(np.arctan2(np.sin(b), np.sin(a) * np.cos(b))), 360.0)
    phia = np.where(phia >= 360.0 - 1e-9, 0.0, phia)
    return np.asarray(np.where(incidence_totale(alpha, beta) <= 1e-9, 0.0, phia), dtype=float)


def ecart_angulaire(a: ArrayLike, b: ArrayLike) -> Tableau:
    """Écart a − b ramené dans ]−180, 180] (deg)."""
    d = np.mod(np.asarray(a, dtype=float) - np.asarray(b, dtype=float) + 180.0, 360.0) - 180.0
    return np.asarray(np.where(d == -180.0, 180.0, d), dtype=float)


def pas_temporels(t: ArrayLike) -> Tableau:
    """Poids temporel de chaque instant : demi-intervalles centrés (méthode des trapèzes).

    ``dt[i] = (t[i+1] − t[i−1]) / 2`` à l'intérieur, demi-pas aux extrémités : la somme vaut
    exactement la durée ``t[-1] − t[0]``, et un échantillonnage irrégulier pèse juste.
    """
    tt = np.asarray(t, dtype=float)
    if tt.size < 2:
        return np.zeros_like(tt)
    d = np.diff(tt)
    dt = np.empty_like(tt)
    dt[0], dt[-1] = d[0] / 2, d[-1] / 2
    dt[1:-1] = (d[:-1] + d[1:]) / 2
    return dt


def pression_dynamique(mach: ArrayLike, altitude: ArrayLike) -> Tableau:
    """q̄ = ½ ρ V² = ½ GAMMA p(h) M² (Pa), atmosphère standard, altitude géométrique en m."""
    m = np.asarray(mach, dtype=float)
    return np.asarray(0.5 * GAMMA * pression(altitude) * m * m, dtype=float)
