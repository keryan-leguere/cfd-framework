"""Points d'essai dans un domaine : hypercube latin, reproductible.

Pour vérifier une formule, peu importe où l'on appelle le code, pourvu que
chaque entrée parcoure tout son domaine : un hypercube latin met exactement un
point dans chacune des ``n`` tranches de chaque entrée, là où un tirage
uniforme en laisse vides par hasard. La graine fixe le tirage : deux exécutions
appellent le code aux mêmes points.

Une entrée à **bornes entières** est un argument entier (même convention que
``BORNES`` dans la classe du modèle) : ses valeurs sont les entiers de
l'intervalle, en proportions égales.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
from numpy.typing import NDArray

__all__ = ["est_entier", "tirer_points"]


def est_entier(bornes: tuple[Any, Any]) -> bool:
    """Vrai si les deux bornes sont des entiers Python (``bool`` exclu)."""
    return all(isinstance(b, (int, np.integer)) and not isinstance(b, bool) for b in bornes)


def tirer_points(bornes: Mapping[str, tuple[Any, Any]], n: int, *, graine: int = 0) -> dict[str, NDArray[Any]]:
    """``n`` points d'un hypercube latin dans le pavé ``bornes`` ``{entrée: (min, max)}``.

    Réels : un point par tranche ``[k/n, (k+1)/n[`` de chaque entrée, position
    tirée dans la tranche, tranches mélangées indépendamment par entrée. Entiers :
    les valeurs de ``min`` à ``max`` réparties à parts égales, puis mélangées.
    Un intervalle de longueur nulle donne une constante.
    """
    if n < 1:
        raise ValueError(f"n doit valoir au moins 1, reçu {n}")
    rng = np.random.default_rng(graine)
    points: dict[str, NDArray[Any]] = {}
    for nom, (lo, hi) in bornes.items():
        if not (np.isfinite(float(lo)) and np.isfinite(float(hi))) or float(lo) > float(hi):
            raise ValueError(f"{nom} : bornes ({lo}, {hi}) invalides")
        if est_entier((lo, hi)):
            valeurs = np.arange(int(lo), int(hi) + 1, dtype=np.int64)
            points[nom] = rng.permutation(np.resize(valeurs, n))
        else:
            u = (rng.permutation(n) + rng.random(n)) / n
            points[nom] = float(lo) + u * (float(hi) - float(lo)) + 0.0  # + 0.0 : pas de −0
    return points
