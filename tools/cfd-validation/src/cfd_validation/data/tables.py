"""Déclaration d'une table de référence pour le test de lecture de table.

Une table, c'est :

- ses **valeurs**, un tableau à N dimensions tel que le code le voit (pour un
  code encapsulé par f2py, la variable du COMMON rempli par le BLOCK DATA) ;
- ses **axes**, dans l'ordre des indices Fortran, chacun avec sa grille ;
- la **sonde**, la colonne que l'évaluateur rend avec la valeur lue par le code ;
- le passage des colonnes de la table aux **entrées du modèle** : direct quand
  une colonne porte le nom d'une entrée, sinon par ``vers_entrees`` (la relation
  inverse : (alphaT, phiA) → (alpha, beta)), ou, quand l'inverse est trop
  pénible à écrire, par une **dépendance** (``dependances``) : on dit seulement
  de quelles entrées l'axe dépend (``eta_tab = f(eta, mach)``, la relation
  directe ou une sonde du code qui rend l'axe calculé), et les entrées à
  imposer sont **retrouvées par résolution numérique** (``Dependance``) ;
- les entrées **fixées** pour cette table (``ipropu = 1`` pour qu'une table de
  propulsion soit seulement lue) ;
- les **conditions** de lecture (``mach > 0.8`` pour une table que le code ne
  lit qu'en transsonique) : un point qui n'y satisfait pas n'est pas appelé,
  il est compté « hors condition » et n'est pas jugé ;
- les axes tabulés en **valeur absolue** (``absolus``) : le code lit ``|beta|``,
  la table n'a que des nœuds positifs ; chaque point est alors joué des deux
  côtés, ``beta = +|beta|`` et ``beta = −|beta|`` (toutes les combinaisons de
  signes pour plusieurs axes : alpha, beta, dm…) — une seule déclaration ;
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

from cfd_validation.core.bornes import CONSIGNES, INATTEIGNABLE
from cfd_validation.core.conditions import Condition, analyser_conditions, decrire_conditions
from cfd_validation.core.noeuds import (
    coordonnees_noeuds,
    decrire_forme,
    verifier_forme,
    verifier_grille,
)
from cfd_validation.core.tolerance import ORIGINE_DECLAREE, ORIGINE_DEFAUT, Tolerance
from cfd_validation.data.specification import ErreurSpecification

__all__ = ["JUSTIFICATION_NOEUD", "Dependance", "ErreurTable", "Inversion", "TableReference"]

#: Justification de la tolérance par défaut (identité bit pour bit).
JUSTIFICATION_NOEUD = (
    "Sur un nœud, les poids d'interpolation valent exactement 0 ou 1 : "
    "le code doit rendre la valeur de la table au bit près."
)

#: ``vers_entrees(df_axes) -> {entrée: valeurs}`` : colonnes de la table → entrées du modèle.
Inversion = Callable[[pd.DataFrame], Mapping[str, Any]]


class ErreurTable(ErreurSpecification):
    """Une table mal déclarée (forme, axes, sonde, entrées)."""


#: ``relation(df) -> valeurs de l'axe`` : ``df`` a une colonne par entrée du modèle, une ligne par point.
Relation = Callable[[pd.DataFrame], Any]


@dataclass(frozen=True)
class Dependance:
    """Un axe de table que le modèle **calcule** à partir de ses entrées : ``axe = f(entrées)``.

    Plutôt que d'écrire la relation inverse (``vers_entrees``), on déclare de
    quoi l'axe dépend ; pour chaque point à jouer (un nœud, un point hors
    bornes, un point dans une maille), les entrées **libres** sont retrouvées
    numériquement pour que ``f(entrées) = valeur de l'axe``
    (``core/resolution.resoudre``). ``f`` est donnée de l'une de deux façons :

    - ``relation`` : la relation **directe**, en Python (``df`` → valeurs ; ``df``
      porte toutes les entrées du modèle) — plus simple à écrire que l'inverse,
      même avec des ``if`` (``np.where``) ;
    - ``sonde`` : la colonne de l'évaluateur où **le code lui-même** rend la
      valeur de l'axe qu'il a calculée (une sonde posée juste avant la lecture de
      la table) — rien à réécrire, le code est appelé pendant la résolution.

    Parameters
    ----------
    entrees
        Les entrées du modèle dont dépend l'axe (``("eta", "mach")``).
    relation, sonde
        L'une ou l'autre (voir plus haut).
    libres
        Les entrées à résoudre. Par défaut : celles de ``entrees`` qu'aucun
        autre axe ne pilote et que ``fixes`` n'impose (``mach`` étant l'axe
        Mach de la table, il reste ``eta``). Les entrées de ``entrees`` qui ne
        sont pas libres restent à la valeur du point (axe, ``fixes``, défaut) et
        sont **tenues** : les combinaisons ne les font pas varier, l'axe calculé
        changerait.
    bornes
        ``{libre: (min, max)}``, le domaine de recherche, obligatoire pour chaque
        libre. Une solution hors de ces bornes n'existe pas pour le solveur.
    tolerance
        Écart toléré sur l'axe, ``|f(x) − valeur| ≤ tolerance`` (absolu). Par
        défaut, 1e-9 × l'étendue de la grille de l'axe. Le code lit alors la
        table un peu à côté du nœud : déclarer la tolérance de la table en
        conséquence (comme pour une inversion qui ne retombe pas au bit près).
    points_balayage
        Une équation, une inconnue : points de la grille de balayage qui
        encadre les racines (65). Deux racines dans une même maille de cette
        grille passent inaperçues.
    description
        Ce qui s'écrit dans le rapport ; par défaut ``axe = f(entrées)``.

    **Plusieurs solutions** (souvent ; une infinité quand il y a plus de libres
    que d'axes calculés) : la retenue est **la plus proche des défauts du
    modèle**, en fraction des bornes ; avec plus de libres que d'équations, on
    n'en bouge que le nombre nécessaire, les autres restant à leur défaut.
    Détails et limites : ``00_DOC/03_LECTURE_TABLES.md`` §4.
    """

    entrees: Sequence[str]
    relation: Relation | None = None
    sonde: str | None = None
    libres: Sequence[str] | None = None
    bornes: Mapping[str, Any] = field(default_factory=dict)
    tolerance: float | None = None
    points_balayage: int = 65
    description: str = ""

    def __post_init__(self) -> None:
        entrees = (self.entrees,) if isinstance(self.entrees, str) else tuple(str(e) for e in self.entrees)
        if not entrees:
            raise ErreurTable("dépendance sans entrée : déclarer entrees=(…)")
        if len(set(entrees)) != len(entrees):
            raise ErreurTable(f"dépendance : entrées en double ({', '.join(entrees)})")
        if (self.relation is None) == (self.sonde is None):
            raise ErreurTable("dépendance : déclarer relation= (la relation directe) ou sonde= (la colonne où le "
                              "code rend l'axe calculé), l'une ou l'autre")
        if self.relation is not None and not callable(self.relation):
            raise ErreurTable("dépendance : relation doit être une fonction df -> valeurs")
        libres = None
        if self.libres is not None:
            libres = (self.libres,) if isinstance(self.libres, str) else tuple(str(e) for e in self.libres)
            hors = [e for e in libres if e not in entrees]
            if hors or not libres:
                raise ErreurTable(f"dépendance : libres {', '.join(hors) or '(vide)'} hors des entrées "
                                  f"({', '.join(entrees)})")
        bornes: dict[str, tuple[float, float]] = {}
        for e, b in dict(self.bornes).items():
            try:
                lo, hi = (float(v) for v in b)
            except (TypeError, ValueError):
                raise ErreurTable(f"dépendance : bornes[{e}] doit être (min, max), reçu {b!r}") from None
            if not (np.isfinite(lo) and np.isfinite(hi) and lo < hi):
                raise ErreurTable(f"dépendance : bornes[{e}] = ({lo}, {hi}) : finies, min < max")
            if e not in entrees:
                raise ErreurTable(f"dépendance : bornes pour {e}, hors des entrées ({', '.join(entrees)})")
            bornes[str(e)] = (lo, hi)
        if self.tolerance is not None and not (float(self.tolerance) > 0):
            raise ErreurTable(f"dépendance : tolerance = {self.tolerance} : > 0 attendu")
        if int(self.points_balayage) < 3:
            raise ErreurTable("dépendance : points_balayage ≥ 3")
        object.__setattr__(self, "entrees", entrees)
        object.__setattr__(self, "libres", libres)
        object.__setattr__(self, "bornes", bornes)

    def decrire(self, axe: str) -> str:
        """``eta_tab = f(eta, mach)`` (ou la description déclarée), avec la sonde le cas échéant."""
        texte = self.description or f"{axe} = f({', '.join(self.entrees)})"
        return f"{texte} [sonde {self.sonde}]" if self.sonde else texte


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
    dependances
        ``{axe: Dependance(...)}`` : l'alternative à ``vers_entrees`` quand
        l'inverse est trop pénible à écrire — l'axe est déclaré comme calculé
        par le modèle à partir d'entrées, et les entrées à imposer sont
        retrouvées par résolution (voir :class:`Dependance`). Un axe ainsi
        déclaré n'est jamais injecté directement, même s'il porte le nom d'une
        entrée.
    fixes
        Entrées imposées pour cette table, par-dessus les défauts.
    conditions
        Où le code lit la table : ``{"mach": "> 0.8"}``, ou une liste de
        comparaisons combinées par ET (``{"mach": ["> 0.8", "<= 1.5"]}``), sur
        des entrées du modèle. Un point injecté qui n'y satisfait pas n'est pas
        appelé : il est compté « hors condition », jamais jugé.
    absolus
        Axes tabulés en **valeur absolue** : le code lit ``ABS(BETA)``, la grille
        ne porte que des valeurs ≥ 0. Nommer l'axe comme l'entrée (``beta``) :
        chaque point est joué pour ``+|beta|`` et ``−|beta|`` (et, pour
        plusieurs axes, pour chaque combinaison de signes), le signe appliqué à
        la colonne de l'axe **avant** l'injection (``vers_entrees`` reçoit donc
        la valeur signée). Un nœud nul n'a pas de miroir. Côté min, une grille
        qui commence à 0 est ``inatteignable`` (``|beta| < 0`` n'existe pas),
        sans avoir à le déclarer.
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
    absolus: Sequence[str] = ()
    dependances: Mapping[str, Dependance] = field(default_factory=dict)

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
        object.__setattr__(self, "absolus", self._lire_absolus(grilles))
        object.__setattr__(self, "bornes", self._lire_bornes(grilles))
        try:
            analyser_conditions(self.conditions, quoi=f"table {self.nom}, condition")
        except ValueError as erreur:
            raise ErreurTable(str(erreur)) from None
        object.__setattr__(self, "conditions", dict(self.conditions))
        dependances: dict[str, Dependance] = {}
        for axe, dep in dict(self.dependances).items():
            if axe not in grilles:
                raise ErreurTable(f"table {self.nom} : dépendance pour {axe}, qui n'est pas un axe "
                                  f"({', '.join(grilles)})")
            if isinstance(dep, Mapping):
                dep = Dependance(**dep)
            if not isinstance(dep, Dependance):
                raise ErreurTable(f"table {self.nom} : dependances[{axe}] doit être une Dependance")
            dependances[str(axe)] = dep
        object.__setattr__(self, "dependances", dependances)
        try:
            self.tolerance  # noqa: B018 — valide rtol/atol dès la déclaration
        except (TypeError, ValueError) as erreur:
            raise ErreurTable(f"table {self.nom} : {erreur}") from None

    def _lire_absolus(self, grilles: Mapping[str, Any]) -> tuple[str, ...]:
        """Les axes en valeur absolue, dans l'ordre des axes ; grille ≥ 0 exigée."""
        demandes = (self.absolus,) if isinstance(self.absolus, str) else tuple(self.absolus)
        noms = [str(a) for a in demandes]
        inconnus = [a for a in noms if a not in grilles]
        if inconnus:
            raise ErreurTable(f"table {self.nom}, absolus : {', '.join(inconnus)} n'est pas un axe ({', '.join(grilles)})")
        if len(set(noms)) != len(noms):
            raise ErreurTable(f"table {self.nom}, absolus : axe en double ({', '.join(noms)})")
        for a in noms:
            if grilles[a][0] < 0:
                raise ErreurTable(
                    f"table {self.nom} : {a} déclaré en valeur absolue, mais sa grille commence à "
                    f"{grilles[a][0]:g} — une table en |{a}| n'a que des nœuds ≥ 0"
                )
        return tuple(a for a in grilles if a in noms)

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
            if axe in self.absolus and grilles[axe][0] == 0 and paire[0] != INATTEIGNABLE:
                if isinstance(consigne, str):  # « extrapole » pour les deux côtés : le côté min n'existe pas
                    paire = (INATTEIGNABLE, consigne)
                else:
                    raise ErreurTable(
                        f"table {self.nom}, bornes de {axe} : côté min {paire[0]!r}, mais {axe} est en valeur "
                        f"absolue et sa grille commence à 0 — |{axe}| < 0 n'existe pas (inatteignable)"
                    )
            propres[axe] = (str(paire[0]), str(paire[1]))
        return propres

    def consignes_axe(self, axe: str) -> tuple[str | None, str | None]:
        """``(consigne min, consigne max)`` déclarées, ou impliquées par ``absolus`` ; ``None`` : non déclarée.

        Un axe en valeur absolue dont la grille commence à 0 est inatteignable
        côté min même sans déclaration.
        """
        if axe in self.bornes:
            c_min, c_max = self.bornes[axe]
            return (str(c_min), str(c_max))
        if axe in self.absolus and self.axes[axe][0] == 0:
            return (INATTEIGNABLE, None)
        return (None, None)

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
    def decrire_absolus(self) -> str:
        """``|beta|, |dm|`` ; chaîne vide sans axe en valeur absolue."""
        return ", ".join(f"|{a}|" for a in self.absolus)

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
