"""Déclaration d'une table de référence pour le test de lecture de table.

Une table, c'est :

- ses **valeurs**, un tableau à N dimensions tel que le code le voit (pour un
  code encapsulé par f2py, la variable du COMMON rempli par le BLOCK DATA) ;
- ses **axes**, dans l'ordre des indices Fortran, chacun avec sa grille ;
- la **sonde**, la colonne que l'évaluateur rend avec la valeur lue par le code ;
- le passage des colonnes de la table aux **entrées du modèle** : direct quand
  une colonne porte le nom d'une entrée, sinon par ``vers_entrees`` (la relation
  inverse : (alphaT, phiA) → (alpha, beta)) ;
- les entrées **fixées** pour cette table (``ipropu = 1`` pour qu'une table de
  propulsion soit seulement lue) ;
- les **conditions** de lecture (``mach > 0.8`` pour une table que le code ne
  lit qu'en transsonique) : un point qui n'y satisfait pas n'est pas appelé,
  il est compté « hors condition » et n'est pas jugé ;
- la tolérance et sa justification — par défaut l'identité bit pour bit, ce que
  doit rendre une interpolation dont les poids valent 0 ou 1 sur un nœud.

Une table stockée au format **N/TX/T** — ``NT(K)`` points par paramètre,
``TX(K, J)`` leurs grilles, ``T(N1, …, Nn)`` les valeurs — se déclare par
``TableReference.depuis_ntx``, qui en extrait grilles et valeurs.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from cfd_validation.core.bornes import CONSIGNES
from cfd_validation.core.conditions import Condition, analyser_conditions, decrire_conditions
from cfd_validation.core.noeuds import (
    coordonnees_noeuds,
    decrire_forme,
    verifier_forme,
    verifier_grille,
)
from cfd_validation.core.tolerance import ORIGINE_DECLAREE, ORIGINE_DEFAUT, Tolerance
from cfd_validation.data.specification import ErreurSpecification

__all__ = ["JUSTIFICATION_NOEUD", "ErreurTable", "Inversion", "TableReference"]

#: Justification de la tolérance par défaut (identité bit pour bit).
JUSTIFICATION_NOEUD = (
    "Sur un nœud, les poids d'interpolation valent exactement 0 ou 1 : "
    "le code doit rendre la valeur de la table au bit près."
)

#: ``vers_entrees(df_axes) -> {entrée: valeurs}`` : colonnes de la table → entrées du modèle.
Inversion = Callable[[pd.DataFrame], Mapping[str, Any]]


class ErreurTable(ErreurSpecification):
    """Une table mal déclarée (forme, axes, sonde, entrées)."""


@dataclass(frozen=True)
class TableReference:
    """Une table à relire sur ses nœuds.

    Parameters
    ----------
    nom
        Nom de la table dans le rapport et les fichiers (``CX``, ``DCMG``).
    valeurs
        Tableau à N dimensions, axes dans l'ordre des indices Fortran.
    axes
        ``{colonne: grille}``, dans l'ordre des indices. Une colonne qui porte le
        nom d'une entrée du modèle y est injectée telle quelle.
    sonde
        Colonne rendue par l'évaluateur avec la valeur lue par le code.
    vers_entrees
        ``f(df) -> {entrée: valeurs}``, ``df`` ayant une colonne par axe et une
        ligne par nœud : reconstruit les entrées du modèle quand les colonnes de
        la table n'en sont pas (``alphat`` → ``alpha``, ``beta``).
    fixes
        Entrées imposées pour cette table, par-dessus les défauts.
    conditions
        Où le code lit la table : ``{"mach": "> 0.8"}``, ou une liste de
        comparaisons combinées par ET (``{"mach": ["> 0.8", "<= 1.5"]}``), sur
        des entrées du modèle. Un point injecté qui n'y satisfait pas n'est pas
        appelé : il est compté « hors condition », jamais jugé.
    rtol, atol, justification
        Tolérance ; par défaut identité bit pour bit (``JUSTIFICATION_NOEUD``).
    description
        Ce que la table représente, repris dans le rapport.
    bornes
        Consigne hors grille, par axe : ``{"alpha": "extrapole"}`` pour les deux
        côtés, ou ``{"alphat": ("inatteignable", "extrapole")}`` côté min puis
        côté max ; ``sature``, ``extrapole`` ou ``inatteignable``. Sert au test
        des bornes ; un axe absent prend la consigne par défaut de ce test.
    """

    nom: str
    valeurs: Any
    axes: Mapping[str, Any]
    sonde: str
    vers_entrees: Inversion | None = None
    fixes: Mapping[str, Any] = field(default_factory=dict)
    rtol: float | None = None
    atol: float | None = None
    justification: str | None = None
    description: str = ""
    bornes: Mapping[str, Any] = field(default_factory=dict)
    conditions: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.nom or not str(self.nom).strip():
            raise ErreurTable("une table sans nom")
        if not self.sonde:
            raise ErreurTable(f"table {self.nom} : sonde non déclarée")
        if not self.axes:
            raise ErreurTable(f"table {self.nom} : aucun axe déclaré")
        try:
            valeurs = np.array(self.valeurs, dtype=np.float64, copy=True)
            grilles = {str(a): np.array(g, dtype=np.float64, copy=True).ravel() for a, g in self.axes.items()}
            for a, g in grilles.items():
                verifier_grille(f"{a} (table {self.nom})", g)
            verifier_forme(self.nom, valeurs.shape, {a: len(g) for a, g in grilles.items()})
        except (TypeError, ValueError) as erreur:
            raise ErreurTable(str(erreur)) from None
        if len(grilles) != len(self.axes):
            raise ErreurTable(f"table {self.nom} : noms d'axes en double")
        object.__setattr__(self, "valeurs", valeurs)
        object.__setattr__(self, "axes", grilles)
        object.__setattr__(self, "fixes", dict(self.fixes))
        object.__setattr__(self, "bornes", self._lire_bornes(grilles))
        try:
            analyser_conditions(self.conditions, quoi=f"table {self.nom}, condition")
        except ValueError as erreur:
            raise ErreurTable(str(erreur)) from None
        object.__setattr__(self, "conditions", dict(self.conditions))
        try:
            self.tolerance  # noqa: B018 — valide rtol/atol dès la déclaration
        except (TypeError, ValueError) as erreur:
            raise ErreurTable(f"table {self.nom} : {erreur}") from None

    def _lire_bornes(self, grilles: Mapping[str, Any]) -> dict[str, tuple[str, str]]:
        """``{axe: (consigne min, consigne max)}`` ; refuse un axe ou une consigne inconnus."""
        propres: dict[str, tuple[str, str]] = {}
        for axe, consigne in dict(self.bornes).items():
            if axe not in grilles:
                raise ErreurTable(f"table {self.nom}, bornes : {axe} n'est pas un axe ({', '.join(grilles)})")
            paire = (consigne, consigne) if isinstance(consigne, str) else tuple(consigne)
            if len(paire) != 2 or any(c not in CONSIGNES for c in paire):
                raise ErreurTable(
                    f"table {self.nom}, bornes de {axe} : {consigne!r} — attendu une consigne "
                    f"ou un couple (min, max) parmi {', '.join(CONSIGNES)}"
                )
            propres[axe] = (str(paire[0]), str(paire[1]))
        return propres

    @classmethod
    def depuis_ntx(
        cls, nom: str, nt: Any, tx: Any, valeurs: Any, axes: Sequence[str], **kw: Any
    ) -> TableReference:
        """Une table au format N/TX/T, telle que le code la stocke.

        - ``nt`` : ``NT(K)``, le nombre de points du paramètre K ;
        - ``tx`` : ``TX(K, J)``, le J-ième point du paramètre K — le paramètre en
          **premier** indice, la ligne remplie jusqu'à ``NT(K)``, le reste ignoré ;
        - ``valeurs`` : ``T(N1, …, Nn)``, premier indice selon le premier
          paramètre ; aux dimensions exactes ou dimensionné plus grand (seul
          ``T(1:N1, …, 1:Nn)`` est lu) ;
        - ``axes`` : le nom de chaque paramètre, dans l'ordre de K.

        Pour un code f2py, les trois tableaux sont les variables du COMMON :
        ``TableReference.depuis_ntx("CM", lire("bloc.ntcm"), lire("bloc.txcm"),
        lire("bloc.tcm"), axes=("mach", "alpha", …), sonde=…)``. Le reste des
        arguments (sonde, consignes, tolérance…) est celui de ``TableReference``.
        """
        n = np.asarray(nt).ravel()
        x = np.asarray(tx, dtype=np.float64)
        v = np.asarray(valeurs, dtype=np.float64)
        noms = [str(a) for a in axes]
        if x.ndim != 2:
            raise ErreurTable(f"table {nom} : TX doit avoir 2 dimensions (paramètre, point), reçu {x.ndim}")
        if not np.all(np.equal(np.mod(n, 1), 0)) or np.any(n < 2):
            raise ErreurTable(f"table {nom} : NT = {n.tolist()} — attendu des entiers ≥ 2")
        tailles = {"axes déclarés": len(noms), "NT": n.size, "lignes de TX": x.shape[0], "dimensions de T": v.ndim}
        if len(set(tailles.values())) != 1:
            raise ErreurTable(f"table {nom} : nombres de paramètres incohérents — "
                              + ", ".join(f"{k} {w}" for k, w in tailles.items()))
        k_n = [int(k) for k in n]
        for k, (a, nk) in enumerate(zip(noms, k_n)):
            if nk > x.shape[1]:
                raise ErreurTable(f"table {nom} : NT({k + 1}) = {nk} pour {a}, mais TX n'a que {x.shape[1]} colonnes")
            if nk > v.shape[k]:
                raise ErreurTable(f"table {nom} : NT({k + 1}) = {nk} pour {a}, mais T n'a que {v.shape[k]} "
                                  f"valeurs selon son indice {k + 1}")
        grilles = {a: x[k, :nk].copy() for k, (a, nk) in enumerate(zip(noms, k_n))}
        return cls(nom, v[tuple(slice(0, nk) for nk in k_n)], grilles, **kw)

    @property
    def liste_conditions(self) -> tuple[Condition, ...]:
        """Les conditions de lecture, analysées."""
        return analyser_conditions(self.conditions)

    @property
    def decrire_conditions(self) -> str:
        """``mach > 0.8`` ; chaîne vide sans condition."""
        return decrire_conditions(self.liste_conditions)

    @property
    def grilles(self) -> tuple[NDArray[np.float64], ...]:
        return tuple(self.axes.values())

    @property
    def noms_axes(self) -> tuple[str, ...]:
        return tuple(self.axes)

    @property
    def forme(self) -> tuple[int, ...]:
        return tuple(len(g) for g in self.grilles)

    @property
    def n_noeuds(self) -> int:
        return int(np.prod(self.forme))

    @property
    def decrire_forme(self) -> str:
        return decrire_forme(self.forme)

    @property
    def tolerance(self) -> Tolerance:
        if self.rtol is None and self.atol is None:
            return Tolerance(0.0, 0.0, self.justification or JUSTIFICATION_NOEUD, ORIGINE_DEFAUT)
        return Tolerance(
            float(self.rtol or 0.0), float(self.atol or 0.0), self.justification, ORIGINE_DECLAREE
        )

    def table_plate(self) -> pd.DataFrame:
        """Une ligne par nœud, ordre de lecture Fortran : colonnes des axes, puis ``valeur``."""
        _, coords = coordonnees_noeuds(self.grilles)
        df = pd.DataFrame(coords, columns=list(self.noms_axes))
        df["valeur"] = np.asarray(self.valeurs).ravel(order="F")
        return df
