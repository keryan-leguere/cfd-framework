"""Conditions de lecture d'une table : ``mach > 0.8``, sans ``eval``.

Une table n'est parfois lue par le code que sur une partie du domaine : un
incrément transsonique n'existe qu'au-dessus de Mach 0.8, une table de
propulsion que moteur allumé. Ce qui est hors de la condition n'est pas une
valeur fausse, c'est une valeur que le code n'a pas à lire : les tests de table
ne l'appellent pas et le disent.

Une condition porte sur **une entrée du modèle** et s'écrit comme une
comparaison à un nombre : ``"> 0.8"``, ``">= 1"``, ``"< 20"``, ``"<= 1.5"``,
``"== 1"``, ``"!= 0"``. Plusieurs sur la même entrée se combinent par ET
(``["> 0.8", "<= 1.5"]``), plusieurs entrées aussi.
"""

from __future__ import annotations

import math
import operator
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

__all__ = ["OPERATEURS", "Condition", "analyser_conditions", "decrire_conditions", "masque_conditions"]

#: Opérateurs admis, du plus long au plus court (``>=`` avant ``>``).
OPERATEURS: dict[str, Callable[[Any, Any], Any]] = {
    ">=": operator.ge, "<=": operator.le, "==": operator.eq, "!=": operator.ne,
    ">": operator.gt, "<": operator.lt,
}
_MOTIF = re.compile(r"^\s*(>=|<=|==|!=|>|<)\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*$")


@dataclass(frozen=True)
class Condition:
    """``entree operateur valeur`` : ``Condition("mach", ">", 0.8)``."""

    entree: str
    operateur: str
    valeur: float

    def evaluer(self, x: Any) -> NDArray[np.bool_]:
        """Vrai où la condition tient ; un NaN ne la satisfait jamais."""
        a = np.asarray(x, dtype=np.float64)
        with np.errstate(invalid="ignore"):
            return np.asarray(OPERATEURS[self.operateur](a, self.valeur), dtype=bool) & np.isfinite(a)

    def decrire(self) -> str:
        return f"{self.entree} {self.operateur} {self.valeur:g}"

    def intervalle(self) -> tuple[float, bool, float, bool] | None:
        """``(min, min_compris, max, max_compris)`` pour ``<``, ``<=``, ``>``, ``>=``, ``==`` ; ``None`` pour ``!=``."""
        v = self.valeur
        return {
            ">": (v, False, math.inf, False), ">=": (v, True, math.inf, False),
            "<": (-math.inf, False, v, False), "<=": (-math.inf, False, v, True),
            "==": (v, True, v, True),
        }.get(self.operateur)


def analyser_conditions(conditions: Mapping[str, Any], quoi: str = "conditions") -> tuple[Condition, ...]:
    """``{"mach": "> 0.8"}`` ou ``{"mach": ["> 0.8", "<= 1.5"]}`` → conditions ; refus nommé sinon."""
    sortie: list[Condition] = []
    for entree, texte in dict(conditions).items():
        textes = [texte] if isinstance(texte, str) else list(texte) if isinstance(texte, (list, tuple)) else None
        if not textes:
            raise ValueError(f"{quoi} de {entree} : {texte!r} — attendu « > 0.8 » ou une liste de telles comparaisons")
        for t in textes:
            m = _MOTIF.match(str(t))
            if m is None:
                raise ValueError(
                    f"{quoi} de {entree} : {t!r} — attendu un opérateur ({', '.join(OPERATEURS)}) "
                    "suivi d'un nombre, par exemple « > 0.8 »"
                )
            sortie.append(Condition(str(entree), m.group(1), float(m.group(2))))
    return tuple(sortie)


def masque_conditions(conditions: tuple[Condition, ...], colonnes: Mapping[str, Any], n: int) -> NDArray[np.bool_]:
    """Vrai pour les ``n`` points où toutes les conditions tiennent ; ``colonnes`` = ``{entrée: valeurs}``."""
    masque = np.ones(n, dtype=bool)
    for c in conditions:
        masque &= np.broadcast_to(c.evaluer(colonnes[c.entree]), (n,))
    return masque


def decrire_conditions(conditions: tuple[Condition, ...]) -> str:
    """``mach > 0.8 et mach <= 1.5`` ; chaîne vide sans condition."""
    return " et ".join(c.decrire() for c in conditions)
