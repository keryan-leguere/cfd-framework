"""Déclarer les formules d'un code : ce qu'on attend qu'il calcule, et ses symétries.

Deux sortes de contrôle, déclarés une fois et rejoués sur des points tirés dans
le domaine :

- :class:`Formule` — une sortie du code doit valoir une expression de ses
  entrées, de ses sondes (les valeurs lues dans les tables) et de ses autres
  sorties. ``attendu`` reçoit le tableau rendu par le code (entrées, sorties,
  sondes) et rend la valeur attendue, une par point. C'est l'oracle : écrit
  d'après la spécification, pas recopié du code ;

  .. code-block:: python

      Formule("CX", sortie="cx", famille="reconstruction",
              expression="CX = CX_tab + ΔCX_β + ipropu·ΔCX_prop + biais",
              attendu=lambda d: d.valid_tab_cx + d.valid_tab_dcxb
                                + np.where(d.ipropu == 1, d.valid_tab_dcxp, 0.0) + d.biaicx)

- :class:`Symetrie` — le code appelé au point miroir rend, sortie par sortie,
  la même valeur au signe près : ``s(S·x) = p·s(x)``, avec ``p = ±1`` la
  **parité** de la sortie. ``transformation`` est ``{entrée: facteur}`` (le plus
  souvent −1) ou une fonction ``DataFrame → DataFrame`` ; ``fixes`` impose des
  entrées avant de tirer le miroir (une symétrie qui ne tient qu'à gouverne
  nulle, par exemple).

  .. code-block:: python

      Symetrie("latérale", transformation={"beta": -1, "yg": -1, "dn": -1},
               parites={"cx": 1, "cy": -1, "cz": 1, "cl": -1, "cm": 1, "cn": -1})

Tolérance : par défaut l'identité bit pour bit — une formule écrite dans l'ordre
des opérations du code doit retomber exactement, un changement de signe est
exact. Une tolérance déclarée l'est avec sa justification, comme pour les
tables.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Union

import pandas as pd

from cfd_validation.core.tolerance import ORIGINE_DECLAREE, ORIGINE_DEFAUT, Tolerance

__all__ = [
    "FAMILLE_FORMULE",
    "FAMILLE_SYMETRIE",
    "TOLERANCE_FORMULE",
    "TOLERANCE_SYMETRIE",
    "ErreurFormule",
    "Formule",
    "Symetrie",
]

FAMILLE_FORMULE = "formule"
FAMILLE_SYMETRIE = "symétrie"
TOLERANCE_FORMULE = Tolerance(
    rtol=0.0, atol=0.0, origine=ORIGINE_DEFAUT,
    justification="La formule refait le calcul du code dans le même ordre : identité bit pour bit.",
)
TOLERANCE_SYMETRIE = Tolerance(
    rtol=0.0, atol=0.0, origine=ORIGINE_DEFAUT,
    justification="Un changement de signe est exact : identité bit pour bit.",
)

#: Une transformation : ``{entrée: facteur}``, ou une fonction du tableau des points.
Transformation = Union[Mapping[str, float], Callable[[pd.DataFrame], pd.DataFrame]]


class ErreurFormule(ValueError):
    """Déclaration de formule ou de symétrie invalide."""


def _tolerance(nom: str, rtol: float | None, atol: float | None, justification: str | None,
               defaut: Tolerance) -> Tolerance:
    if rtol is None and atol is None:
        if justification is not None:
            raise ErreurFormule(f"{nom} : une justification sans tolérance (rtol=, atol=)")
        return defaut
    try:
        return Tolerance(rtol=rtol or 0.0, atol=atol or 0.0, justification=justification, origine=ORIGINE_DECLAREE)
    except (TypeError, ValueError) as erreur:
        raise ErreurFormule(f"{nom} : {erreur}") from None


@dataclass(frozen=True)
class Formule:
    """Une sortie du code doit valoir ``attendu(tableau)``.

    Attributes
    ----------
    nom
        Ce que la formule vérifie, tel qu'affiché (« CX », « Cm au CDG »).
    sortie
        La colonne du code comparée.
    attendu
        ``DataFrame → valeurs`` : reçoit tout ce que rend le code (entrées,
        sorties, sondes) et calcule la valeur attendue de ``sortie``.
    expression
        La formule en clair, pour le rapport (``CX = CX_tab + ΔCX_β + …``).
    famille
        Pour grouper au rapport : « reconstruction », « transport »… (défaut « formule »).
    description
        Une phrase : d'où vient la formule (spécification, document, équation).
    rtol, atol, justification
        Tolérance déclarée ; sans elle, l'identité bit pour bit.
    """

    nom: str
    sortie: str
    attendu: Callable[[pd.DataFrame], Any]
    expression: str = ""
    famille: str = FAMILLE_FORMULE
    description: str = ""
    rtol: float | None = None
    atol: float | None = None
    justification: str | None = None

    def __post_init__(self) -> None:
        if not str(self.nom).strip():
            raise ErreurFormule("une formule sans nom")
        if not callable(self.attendu):
            raise ErreurFormule(f"{self.nom} : attendu doit être une fonction du tableau rendu par le code")
        self.tolerance  # noqa: B018 — valide rtol/atol dès la déclaration

    @property
    def tolerance(self) -> Tolerance:
        return _tolerance(self.nom, self.rtol, self.atol, self.justification, TOLERANCE_FORMULE)


@dataclass(frozen=True)
class Symetrie:
    """Le code au point miroir : ``sortie(S·x) = parité · sortie(x)`` pour chaque sortie déclarée.

    Attributes
    ----------
    nom
        « latérale », « longitudinale »…
    transformation
        ``{entrée: facteur}`` (−1 : changement de signe) ou ``DataFrame → DataFrame``.
    parites
        ``{sortie: +1 ou −1}`` : paire ou impaire sous la symétrie.
    fixes
        Entrées imposées sur tous les points avant de tirer le miroir (la symétrie
        n'est vraie qu'à gouverne nulle, CDG dans le plan…).
    expression, famille, description, rtol, atol, justification
        Comme pour :class:`Formule` ; ``expression`` se déduit de ``transformation``
        quand c'est un dictionnaire.
    """

    nom: str
    transformation: Transformation
    parites: Mapping[str, int]
    fixes: Mapping[str, Any] = field(default_factory=dict)
    expression: str = ""
    famille: str = FAMILLE_SYMETRIE
    description: str = ""
    rtol: float | None = None
    atol: float | None = None
    justification: str | None = None

    def __post_init__(self) -> None:
        if not str(self.nom).strip():
            raise ErreurFormule("une symétrie sans nom")
        if not self.parites:
            raise ErreurFormule(f"symétrie {self.nom} : aucune sortie (parites=)")
        mauvaises = {k: v for k, v in self.parites.items() if v not in (1, -1)}
        if mauvaises:
            raise ErreurFormule(f"symétrie {self.nom} : parité ±1 attendue, reçu {mauvaises}")
        if isinstance(self.transformation, Mapping):
            if not self.transformation:
                raise ErreurFormule(f"symétrie {self.nom} : transformation vide")
        elif not callable(self.transformation):
            raise ErreurFormule(f"symétrie {self.nom} : transformation = {{entrée: facteur}} ou une fonction")
        object.__setattr__(self, "parites", dict(self.parites))
        object.__setattr__(self, "fixes", dict(self.fixes))
        self.tolerance  # noqa: B018

    @property
    def tolerance(self) -> Tolerance:
        return _tolerance(f"symétrie {self.nom}", self.rtol, self.atol, self.justification, TOLERANCE_SYMETRIE)

    def decrire_transformation(self) -> str:
        """``beta → −beta, yg → −yg`` (ou l'``expression`` déclarée)."""
        if self.expression:
            return self.expression
        if not isinstance(self.transformation, Mapping):
            return "transformation déclarée par une fonction"
        termes = []
        for k, f in self.transformation.items():
            termes.append(f"{k} → −{k}" if f == -1 else f"{k} → {f:g}·{k}")
        return ", ".join(termes)

    def miroir(self, points: pd.DataFrame) -> pd.DataFrame:
        """Les points transformés (``0.0 − x`` plutôt que ``−x`` : pas de −0 dans les CSV)."""
        if not isinstance(self.transformation, Mapping):
            image = self.transformation(points.copy())
            if not isinstance(image, pd.DataFrame) or len(image) != len(points):
                raise ErreurFormule(f"symétrie {self.nom} : la transformation doit rendre un DataFrame de même longueur")
            return image.reset_index(drop=True)
        image = points.copy()
        for k, f in self.transformation.items():
            if k not in image.columns:
                raise ErreurFormule(f"symétrie {self.nom} : {k} n'est pas une entrée des points "
                                    f"({', '.join(map(str, image.columns))})")
            col = image[k]
            if f == -1:
                image[k] = (0 - col) if col.dtype.kind in "iu" else (0.0 - col)
            else:
                image[k] = col * f + (0 if col.dtype.kind in "iu" else 0.0)
        return image
