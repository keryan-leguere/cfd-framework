"""Les six familles de lois de dispersion, sans OpenTURNS : moments, support, densité.

Le format est celui de cfd-dispersion (``{Type, M, ET}`` pour chaque composante,
biais et facteur d'échelle), relu ici pour **montrer** une loi, jamais pour en
tirer. ``ET`` est une **demi-étendue**, pas un écart-type :

====  ==================  ================================  ==================
type  libellé             distribution                      support
====  ==================  ================================  ==================
1     Nulle               Dirac(0)                          {0}
2     Constante           Dirac(M)                          {M}
3     Uniforme            Uniforme(M − ET, M + ET)          M ± ET
4     Gaussienne          Normale(M, σ = ET/2)              R entier
5     Gaussienne ±3σ      Normale(M, ET/2) tronquée à ±3σ   M ± 1.5·ET
6     Gaussienne ±2σ      Normale(M, ET/2) tronquée à ±2σ   M ± ET
====  ==================  ================================  ==================

``ET = 0`` ramène les types 3 à 6 à Dirac(M), comme cfd-dispersion. Pour les
types tronqués, ``sigma`` est l'écart-type **de la loi tronquée**
(``σ·√(1 − 2kφ(k)/(2Φ(k) − 1))``), pas le σ = ET/2 de la gaussienne mère, qui
reste dans ``sigma_mere`` : c'est le second qu'on lit dans la table des lois,
le premier qu'on voit dans un histogramme.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

__all__ = [
    "LIBELLES_TYPE",
    "TRONCATURE",
    "TYPES",
    "Composante",
    "facteur_effectif",
]

LIBELLES_TYPE = {
    1: "Nulle",
    2: "Constante",
    3: "Uniforme",
    4: "Gaussienne",
    5: "Gaussienne ±3σ",
    6: "Gaussienne ±2σ",
}
TYPES = tuple(LIBELLES_TYPE)
#: Multiple de σ = ET/2 auquel les types tronqués sont coupés.
TRONCATURE = {5: 3.0, 6: 2.0}


def _phi(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def _Phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


@dataclass(frozen=True)
class Composante:
    """Une composante (biais ou facteur) : ``type``, ``M``, ``ET`` (demi-étendue)."""

    type: int
    M: float
    ET: float

    def __post_init__(self) -> None:
        t = self.type
        if isinstance(t, bool) or not float(t).is_integer() or int(t) not in LIBELLES_TYPE:
            raise ValueError(f"type de loi {t!r} : attendu l'un de {list(TYPES)}")
        for nom in ("M", "ET"):
            v = getattr(self, nom)
            if isinstance(v, bool) or not isinstance(v, (int, float, np.integer, np.floating)) or not math.isfinite(v):
                raise ValueError(f"{nom} = {v!r} : attendu un nombre fini")
        if self.ET < 0:
            raise ValueError(f"ET = {self.ET} : une demi-étendue est positive ou nulle")
        object.__setattr__(self, "type", int(t))
        object.__setattr__(self, "M", float(self.M))
        object.__setattr__(self, "ET", float(self.ET))

    @property
    def libelle(self) -> str:
        return LIBELLES_TYPE[self.type]

    @property
    def dirac(self) -> bool:
        """Masse en un point : types 1 et 2, ou ``ET = 0``."""
        return self.type in (1, 2) or self.ET == 0.0

    @property
    def centre(self) -> float:
        """Le point de la masse (Dirac) ou le centre de la loi."""
        return 0.0 if self.type == 1 else self.M

    @property
    def sigma_mere(self) -> float | None:
        """σ = ET/2 de la gaussienne déclarée (types 4 à 6) ; ``None`` ailleurs."""
        return 0.5 * self.ET if self.type in (4, 5, 6) else None

    @property
    def moyenne(self) -> float:
        return self.centre  # toutes les familles sont symétriques autour de leur centre

    @property
    def sigma(self) -> float:
        """Écart-type de la loi elle-même (tronquée comprise)."""
        if self.dirac:
            return 0.0
        if self.type == 3:
            return self.ET / math.sqrt(3.0)
        s = 0.5 * self.ET
        if self.type == 4:
            return s
        k = TRONCATURE[self.type]
        return s * math.sqrt(1.0 - 2.0 * k * _phi(k) / (2.0 * _Phi(k) - 1.0))

    @property
    def support(self) -> tuple[float, float]:
        """Bornes du support ; ``±inf`` pour la gaussienne non tronquée."""
        if self.dirac:
            return (self.centre, self.centre)
        if self.type == 3:
            return (self.M - self.ET, self.M + self.ET)
        if self.type == 4:
            return (-math.inf, math.inf)
        demi = TRONCATURE[self.type] * 0.5 * self.ET
        return (self.M - demi, self.M + demi)

    def densite(self, x: NDArray[np.float64]) -> NDArray[np.float64]:
        """Densité en ``x`` ; refusée pour une masse de Dirac."""
        if self.dirac:
            raise ValueError("une masse de Dirac n'a pas de densité")
        x = np.asarray(x, dtype=np.float64)
        a, b = self.support
        dedans = (x >= a) & (x <= b)
        if self.type == 3:
            return np.where(dedans, 1.0 / (2.0 * self.ET), 0.0)
        s = 0.5 * self.ET
        f = np.exp(-0.5 * ((x - self.M) / s) ** 2) / (s * math.sqrt(2.0 * math.pi))
        if self.type == 4:
            return f
        k = TRONCATURE[self.type]
        return np.where(dedans, f / (2.0 * _Phi(k) - 1.0), 0.0)

    def courbe(self, n: int = 241) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """``(x, densité)`` pour un tracé : le support, ou ±4σ pour la gaussienne.

        Une loi à support borné reçoit ses deux bornes deux fois (densité à
        gauche, puis 0), pour que le tracé tombe verticalement au bord.
        """
        if self.dirac:
            raise ValueError("une masse de Dirac n'a pas de courbe de densité")
        a, b = self.support
        if not math.isfinite(a):
            a, b = self.M - 4.0 * self.sigma, self.M + 4.0 * self.sigma
            x = np.linspace(a, b, n)
            return x, self.densite(x)
        x = np.linspace(a, b, n)
        y = self.densite(x)
        return np.concatenate(([a], x, [b])), np.concatenate(([0.0], y, [0.0]))


#: ``facteur appliqué = a + b·FE`` pour chaque convention de cfd-dispersion (``c' = biais + facteur·c``).
CONVENTIONS_AFFINES = {
    "lineaire": (0.0, 1.0, "biais + FE · c"),
    "pourcentage": (1.0, 0.01, "biais + (1 + FE/100) · c"),
    "relatif": (1.0, 1.0, "biais + (1 + FE) · c"),
}
__all__ += ["CONVENTIONS_AFFINES"]


def facteur_effectif(fe: Composante, convention: str) -> tuple[float, float, tuple[float, float]]:
    """``(moyenne, sigma, support)`` du facteur qui multiplie ``c``, ``a + b·FE``, selon la convention."""
    if convention not in CONVENTIONS_AFFINES:
        raise ValueError(f"convention {convention!r} : attendu l'une de {', '.join(CONVENTIONS_AFFINES)}")
    a, b, _ = CONVENTIONS_AFFINES[convention]
    lo, hi = fe.support
    return a + b * fe.moyenne, abs(b) * fe.sigma, (a + b * lo, a + b * hi)
