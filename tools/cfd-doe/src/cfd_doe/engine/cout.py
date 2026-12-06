"""Coût d'un calcul en équivalents configuration complète, d'après ses symétries.

Un point de calcul fixé par une symétrie g de l'engin (g·x = x) donne un écoulement lui-même
symétrique par g : on peut le mailler sur un domaine réduit. Le **stabilisateur** de x —
les éléments du groupe de la partie 1 qui le fixent, identité comprise — dit lequel :

* 1 élément : maillage complet (coût 1) ;
* 2 éléments : demi-maillage, un plan de symétrie (coût ½) ;
* k éléments : secteur 1/k (en polaire, sur l'axe αt = 0 sans braquage : 1/2N).

Le groupe est celui qu'exporte la partie 1 (``symetries_exportees``) : en cartésien, il ne
contient que les symétries exprimables par changements de signe (miroirs V/H, rotation 180°),
ce qui sous-estime l'économie d'un engin cruciforme — l'estimation est prudente.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from cfd_doe.engine.remplissage import Contexte
from cfd_doe.engine.repliement import image, sur_axe

__all__ = ["LigneCout", "libelle_maillage", "stabilisateurs", "tableau_cout"]

TOLERANCE = 1e-7


def _ecart_angle(a: NDArray[np.float64], b: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.abs((a - b + 180.0) % 360.0 - 180.0)


def stabilisateurs(c: Contexte, valeurs: Mapping[str, NDArray[np.float64]]) -> NDArray[np.int64]:
    """Nombre d'éléments du groupe (identité comprise) qui fixent chaque point."""
    n = len(next(iter(valeurs.values())))
    base = {
        v: np.asarray(valeurs[v], dtype=float) if v in valeurs else np.full(n, c.reference[v])
        for v in c.variables
    }
    reference = sur_axe(base)
    compte = np.ones(n, dtype=np.int64)
    for s in c.symetries:
        im = sur_axe(image(s, base))
        egal = np.ones(n, dtype=bool)
        for v in c.variables:
            if v == "phia":
                egal &= _ecart_angle(im[v], reference[v]) <= TOLERANCE
            else:
                egal &= np.abs(im[v] - reference[v]) <= TOLERANCE
        compte += egal
    return compte


def libelle_maillage(k: int) -> str:
    """complet, demi, 1/k."""
    return {1: "complet", 2: "demi"}.get(k, f"secteur 1/{k}")


@dataclass(frozen=True)
class LigneCout:
    """Les nœuds d'un niveau de fidélité, répartis par maillage."""

    niveau: str
    noeuds: int
    par_maillage: Mapping[int, int]

    @property
    def equivalents(self) -> float:
        """Coût en configurations complètes : Σ 1/|stabilisateur|."""
        return float(sum(n / k for k, n in self.par_maillage.items()))


def tableau_cout(
    stab: NDArray[np.int64], niveaux: NDArray[np.str_] | None = None, ordre: Sequence[str] = ()
) -> list[LigneCout]:
    """Une ligne par niveau, cumulée (un niveau large contient les plus étroits).

    ``ordre`` : les niveaux du plus étroit au plus large ; sans niveaux, une ligne « masque ».
    """

    def ligne(nom: str, garde: NDArray[np.bool_]) -> LigneCout:
        ks, ns = np.unique(stab[garde], return_counts=True)
        return LigneCout(nom, int(garde.sum()), {int(k): int(n) for k, n in zip(ks, ns)})

    if niveaux is None or not ordre:
        return [ligne("masque", np.ones(len(stab), dtype=bool))]
    return [ligne(nom, np.isin(niveaux, list(ordre[: k + 1]))) for k, nom in enumerate(ordre)]
