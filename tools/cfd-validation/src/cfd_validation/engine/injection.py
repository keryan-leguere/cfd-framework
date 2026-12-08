"""Des colonnes d'une table aux entrées du modèle : le point qu'on injecte.

Partagé par les trois tests de table (lecture, bornes, interpolation), comme
les **combinaisons** : chaque point rejoué pour le produit des valeurs des
entrées que la table ne pilote pas (``appeler_combine``), et l'attribution d'un
échec à l'une d'elles (``Combinable.dependances``). Pour chaque point (une
ligne de ``axes_df``, une colonne par axe de la table), dans cet ordre :

1. les ``defauts`` — leurs clés sont la liste des entrées du modèle ;
2. les ``fixes`` de la table ;
3. les colonnes de la table : directement quand une colonne porte le nom d'une
   entrée, sinon par ``vers_entrees`` (la relation inverse de celle du code) ;
4. les axes **calculés** (``TableReference.dependances``) : les entrées libres
   retrouvées par résolution numérique (``engine/dependances.py``), les autres
   entrées du point restant celles des étapes 1 à 3.

Les axes en **valeur absolue** (``TableReference.absolus``) se **déplient**
avant l'injection (``deplier_absolus``) : chaque point est répété pour chaque
combinaison de signes de ces axes (``+``, ``−beta``, ``−alpha −beta``…, colonne
``miroir``), la colonne de l'axe prenant la valeur signée ; l'oracle, lui, reste
calculé sur ``|x|``, la coordonnée de la table. Un nœud nul n'a pas de miroir
(``−0`` est le même point).

Les **conditions** de lecture de la table (``mach > 0.8``) se jugent sur ce
point injecté : ``dans_condition`` dit, point par point, si le code doit lire
la table. Les engines retirent les autres de ce qu'ils jugent et les comptent.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from cfd_validation.core.conditions import masque_conditions
from cfd_validation.data.tables import ErreurTable, TableReference
from cfd_validation.engine.dependances import resoudre_dependances

__all__ = [
    "COLONNE_MIROIR",
    "MIROIR_DIRECT",
    "Appel",
    "AppelCombine",
    "Combinable",
    "appeler",
    "appeler_combine",
    "dans_condition",
    "deplier_absolus",
    "nom_miroir",
    "piloter",
    "produit_combinaisons",
    "verifier_combinaisons",
    "verifier_defauts",
]


#: Colonne qui dit, pour une table en valeur absolue, de quel côté le point a été joué.
COLONNE_MIROIR = "miroir"
#: Le point tel que la table le décrit, tous les axes en valeur absolue du côté positif.
MIROIR_DIRECT = "+"


def nom_miroir(negatifs: Sequence[str]) -> str:
    """``+`` ; ``−beta`` ; ``−alpha −beta``."""
    return " ".join(f"\u2212{a}" for a in negatifs) if negatifs else MIROIR_DIRECT


def deplier_absolus(table: TableReference, cles: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``(cles dépliées, axes signés)`` : chaque ligne répétée pour chaque combinaison de signes.

    ``cles`` porte au moins une colonne par axe de la table, en coordonnées de la
    table (``|beta|``). Rend ``cles`` répétée bloc par bloc — miroir ``+`` d'abord,
    puis chaque combinaison de signes, sans les lignes dont un axe à nier vaut 0 —
    avec la colonne ``miroir`` en plus, et les colonnes des axes **signées**, à
    injecter. Sans axe en valeur absolue : ``cles`` inchangée, sans colonne ``miroir``.
    """
    axes = list(table.noms_axes)
    if not table.absolus:
        return cles.reset_index(drop=True), cles[axes].reset_index(drop=True)
    blocs, signes = [], []
    # Ordre : +, −premier axe, −deuxième, −premier −deuxième… (le premier axe varie le plus vite).
    for renverses in itertools.product((False, True), repeat=len(table.absolus)):
        negatifs = renverses[::-1]
        nies = [a for a, n in zip(table.absolus, negatifs) if n]
        garde = np.ones(len(cles), dtype=bool)
        for a in nies:
            garde &= cles[a].to_numpy(dtype=np.float64) != 0.0
        bloc = cles.loc[garde].copy()
        bloc[COLONNE_MIROIR] = nom_miroir(nies)
        signe = bloc[axes].copy()
        for a in nies:
            signe[a] = 0.0 - signe[a].to_numpy(dtype=np.float64)  # 0.0 − x : jamais de −0
        blocs.append(bloc)
        signes.append(signe)
    return pd.concat(blocs, ignore_index=True), pd.concat(signes, ignore_index=True)


def _colonne(valeurs: Any, n: int, quoi: str) -> np.ndarray:
    a = np.asarray(valeurs)
    if a.ndim == 0:
        return np.full(n, a.item())
    a = a.ravel()
    if a.size != n:
        raise ErreurTable(f"{quoi} : {a.size} valeurs pour {n} points")
    return a


def verifier_defauts(table: TableReference, defauts: Mapping[str, Any]) -> None:
    """Colonnes sans entrée ni inversion, entrées fixées inconnues : refusées et nommées."""
    non_entrees = [a for a in table.noms_axes if a not in defauts and a not in table.dependances]
    if non_entrees and table.vers_entrees is None:
        raise ErreurTable(
            f"table {table.nom} : {', '.join(non_entrees)} n'est pas une entrée du modèle "
            f"({', '.join(defauts)}) — déclarer vers_entrees pour reconstruire les entrées, ou une "
            "Dependance (l'axe calculé par le modèle, les entrées retrouvées par résolution)"
        )
    for axe, dep in table.dependances.items():
        hors = [e for e in dep.entrees if e not in defauts]
        if hors:
            raise ErreurTable(f"table {table.nom} : la dépendance de {axe} cite {', '.join(hors)}, pas des "
                              f"entrées du modèle ({', '.join(defauts)})")
    inconnues = sorted(set(table.fixes) - set(defauts))
    if inconnues:
        raise ErreurTable(f"table {table.nom} : fixes inconnues du vecteur de défauts : {', '.join(inconnues)}")
    inconnues = sorted({c.entree for c in table.liste_conditions} - set(defauts))
    if inconnues:
        raise ErreurTable(f"table {table.nom} : conditions sur {', '.join(inconnues)}, pas des entrées du modèle "
                          f"({', '.join(defauts)})")


def dans_condition(table: TableReference, entrees: pd.DataFrame) -> np.ndarray:
    """Vrai pour chaque point injecté où le code doit lire la table (toujours vrai sans condition)."""
    return masque_conditions(table.liste_conditions, {k: entrees[k].to_numpy() for k in entrees.columns}, len(entrees))


def _verifier_conditions(table: TableReference, base: Mapping[str, Any], pilotees: Sequence[str]) -> None:
    """Une entrée conditionnée que la table ne pilote pas doit, à sa valeur injectée, satisfaire la condition."""
    for c in table.liste_conditions:
        if c.entree in pilotees:
            continue
        if not bool(c.evaluer(base[c.entree])):
            raise ErreurTable(
                f"table {table.nom} : condition {c.decrire()} fausse à la valeur injectée {c.entree} = "
                f"{base[c.entree]} — aucun point ne serait lu ; fixer {c.entree} dans fixes"
            )


def piloter(
    table: TableReference,
    defauts: Mapping[str, Any],
    axes_df: pd.DataFrame,
    evaluer: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
) -> tuple[dict[str, np.ndarray], tuple[str, ...]]:
    """``({entrée: valeurs}, entrées pilotées)`` pour les points de ``axes_df``.

    Seules les entrées pilotées par la table figurent dans le dictionnaire ; les
    autres prennent leur valeur fixée ou par défaut. ``evaluer`` ne sert qu'aux
    dépendances lues par une sonde du code.
    """
    verifier_defauts(table, defauts)
    n = len(axes_df)
    pilote: dict[str, np.ndarray] = {a: axes_df[a].to_numpy() for a in table.noms_axes
                                     if a in defauts and a not in table.dependances}
    if table.vers_entrees is not None:
        rendu = table.vers_entrees(axes_df.copy())
        if not isinstance(rendu, (Mapping, pd.DataFrame)):
            raise ErreurTable(f"table {table.nom} : vers_entrees doit rendre un dict {{entrée: valeurs}}")
        cles = list(rendu.keys())
        hors = sorted(str(k) for k in cles if k not in defauts)
        if hors:
            raise ErreurTable(
                f"table {table.nom} : vers_entrees rend {', '.join(hors)}, pas des entrées du modèle "
                f"({', '.join(defauts)})"
            )
        for k in cles:
            pilote[str(k)] = _colonne(rendu[k], n, f"table {table.nom}, vers_entrees[{k}]")
    pilote.update(resoudre_dependances(table, defauts, axes_df, pilote, evaluer))
    pilotees = tuple(k for k in defauts if k in pilote)
    conflit = sorted(set(pilotees) & set(table.fixes))
    if conflit:
        raise ErreurTable(f"table {table.nom} : {', '.join(conflit)} à la fois fixée et pilotée par la table")
    _verifier_conditions(table, {**defauts, **table.fixes}, pilotees)
    return pilote, pilotees



@dataclass(frozen=True)
class Appel:
    """Un appel de l'évaluateur pour une table : ce qu'on a injecté, ce que la sonde rend."""

    entrees: pd.DataFrame
    code: np.ndarray
    pilotees: tuple[str, ...]
    #: Vrai où le code doit lire la table (conditions de lecture) ; les autres points ne se jugent pas.
    dans_condition: np.ndarray


def appeler(
    table: TableReference,
    evaluer: Callable[[pd.DataFrame], pd.DataFrame],
    defauts: Mapping[str, Any],
    axes_df: pd.DataFrame,
) -> Appel:
    """Injecte les points de ``axes_df`` (une colonne par axe), un seul appel, et lit la sonde."""
    pilote, pilotees = piloter(table, defauts, axes_df, evaluer)
    base = {**defauts, **table.fixes}
    n = len(axes_df)
    entrees = pd.DataFrame({k: (pilote[k] if k in pilote else np.full(n, base[k])) for k in defauts})
    return Appel(entrees=entrees, code=_evaluer(table, evaluer, entrees), pilotees=pilotees,
                 dans_condition=dans_condition(table, entrees))


# ---------------------------------------------------------------------------
# Combinaisons
# ---------------------------------------------------------------------------


def verifier_combinaisons(defauts: Mapping[str, Any], combinaisons: Mapping[str, Iterable[Any]] | None) -> dict[str, tuple[Any, ...]]:
    """``{entrée: valeurs}`` en tuples ; une entrée hors des défauts, ou sans valeur, est refusée."""
    propres: dict[str, tuple[Any, ...]] = {}
    for k, v in (combinaisons or {}).items():
        if k not in defauts:
            raise ErreurTable(f"combinaisons : {k} n'est pas une entrée du vecteur de défauts")
        valeurs = tuple(v) if not isinstance(v, (str, bytes)) and isinstance(v, Iterable) else (v,)
        if not valeurs:
            raise ErreurTable(f"combinaisons : aucune valeur pour {k}")
        propres[k] = valeurs
    return propres


def produit_combinaisons(
    table: TableReference, combinaisons: Mapping[str, tuple[Any, ...]], pilotees: Sequence[str], base: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], tuple[str, ...], bool]:
    """``(liste, ignorées, défauts_hors_produit)`` ; la combinaison 0 est toujours celle des défauts.

    Le produit des valeurs des entrées libres reste **complet** : si les défauts en
    sont un élément, il devient la combinaison 0 ; sinon la combinaison 0 s'y
    ajoute. Un produit amputé d'un élément ferait varier, sous l'attribution, le
    taux d'échec d'une entrée sans effet.
    """
    libres = [k for k in combinaisons if k not in pilotees and k not in table.fixes]
    ignorees = tuple(k for k in combinaisons if k not in libres)
    if not libres:
        return [{}], ignorees, False
    produit = [dict(zip(libres, v)) for v in itertools.product(*(combinaisons[k] for k in libres))]
    for i, c in enumerate(produit):
        if all(base[k] == v for k, v in c.items()):
            return [c, *produit[:i], *produit[i + 1:]], ignorees, False
    return [{}, *produit], ignorees, True


@dataclass(frozen=True)
class AppelCombine:
    """Les points de ``axes_df`` rejoués pour chaque combinaison : bloc 0 = défauts, puis le produit.

    ``numero[i]`` est la combinaison de la ligne ``i`` ; les points d'un bloc sont
    dans l'ordre de ``axes_df``, d'où ``np.tile`` pour répéter ce qui n'en dépend pas.
    """

    entrees: pd.DataFrame
    code: np.ndarray
    pilotees: tuple[str, ...]
    numero: np.ndarray
    combinaisons: tuple[Mapping[str, Any], ...]
    ignorees: tuple[str, ...]
    defauts_hors_produit: bool
    #: Vrai où le code doit lire la table (conditions de lecture) ; les autres points ne se jugent pas.
    dans_condition: np.ndarray


def _evaluer(table: TableReference, evaluer: Callable[[pd.DataFrame], pd.DataFrame], entrees: pd.DataFrame) -> np.ndarray:
    sortie = evaluer(entrees.copy())
    if not isinstance(sortie, pd.DataFrame):
        raise ErreurTable(f"table {table.nom} : l'évaluateur doit rendre un DataFrame, reçu {type(sortie).__name__}")
    if len(sortie) != len(entrees):
        raise ErreurTable(f"table {table.nom} : l'évaluateur rend {len(sortie)} lignes pour {len(entrees)} points")
    if table.sonde not in sortie.columns:
        colonnes = ", ".join(map(str, list(sortie.columns)[:30]))
        raise ErreurTable(f"table {table.nom} : sonde « {table.sonde} » absente de la sortie de l'évaluateur ({colonnes})")
    return pd.to_numeric(sortie[table.sonde], errors="coerce").to_numpy(dtype=np.float64)


def appeler_combine(
    table: TableReference,
    evaluer: Callable[[pd.DataFrame], pd.DataFrame],
    defauts: Mapping[str, Any],
    axes_df: pd.DataFrame,
    combinaisons: Mapping[str, tuple[Any, ...]],
) -> AppelCombine:
    """Comme ``appeler``, chaque point rejoué pour chaque combinaison ; toujours un seul appel."""
    pilote, pilotees = piloter(table, defauts, axes_df, evaluer)
    base = {**defauts, **table.fixes}
    liste, ignorees, hors_produit = produit_combinaisons(table, combinaisons, pilotees, base)
    n = len(axes_df)
    blocs = [pd.DataFrame({k: (pilote[k] if k in pilote else np.full(n, c.get(k, base[k]))) for k in defauts})
             for c in liste]
    entrees = pd.concat(blocs, ignore_index=True)
    return AppelCombine(
        entrees=entrees, code=_evaluer(table, evaluer, entrees), pilotees=pilotees,
        numero=np.repeat(np.arange(len(liste)), n), combinaisons=tuple(liste),
        ignorees=ignorees, defauts_hors_produit=hors_produit,
        dans_condition=dans_condition(table, entrees),
    )


class Combinable:
    """Ce que les bilans de table tirent de leurs combinaisons ; sans champ (mixin de dataclass).

    Le bilan porte ``resultats`` (colonnes ``combinaison``, ``conforme`` et une par
    entrée injectée), ``combinaisons`` et ``defauts_hors_produit``.
    """

    resultats: pd.DataFrame
    combinaisons: tuple[Mapping[str, Any], ...]
    defauts_hors_produit: bool

    @property
    def entrees_combinees(self) -> tuple[str, ...]:
        """Les entrées que les combinaisons font varier, dans l'ordre de déclaration."""
        return tuple(dict.fromkeys(k for c in self.combinaisons for k in c))

    def decrire_combinaison(self, numero: int) -> str:
        """``défauts`` (et ses valeurs combinées) pour la combinaison 0, ``beta=5, ipropu=1`` sinon."""
        c = self.combinaisons[numero]
        texte = ", ".join(f"{k}={v:g}" if isinstance(v, float) else f"{k}={v}" for k, v in c.items())
        if numero == 0:
            return f"défauts ({texte})" if texte else "défauts"
        return texte

    def echecs_par_combinaison(self) -> pd.Series:
        """Nombre d'échecs par combinaison (combinaisons sans échec omises)."""
        e = self.resultats.loc[~self.resultats["conforme"].to_numpy(dtype=bool)]
        return e.groupby("combinaison").size() if len(e) else pd.Series(dtype=np.int64)

    def dependances(self) -> dict[str, dict[Any, tuple[int, int]]]:
        """Entrées combinées dont dépend le résultat : ``{entrée: {valeur: (échecs, appels)}}``.

        Le plan est un produit complet : une entrée sans effet a le **même** taux
        d'échec pour chacune de ses valeurs. Une entrée dont le taux varie d'une
        valeur à l'autre est celle dont le code dépend (sonde placée après
        l'incrément propulsif : échecs pour ``ipropu = 1`` seulement).
        """
        r = self.resultats
        conforme = r["conforme"].to_numpy(dtype=bool)
        if conforme.all() or len(self.combinaisons) < 2:
            return {}
        # Sur le produit complet seulement : des défauts hors produit (xg = 1.2 contre
        # {1.0, 1.4}) n'apparaîtraient qu'une fois et prendraient un taux propre sans
        # rien dire de l'entrée.
        dans = (r["combinaison"] > 0).to_numpy() if self.defauts_hors_produit else np.ones(len(r), dtype=bool)
        produit = r.loc[dans]
        echec = ~conforme[dans]
        liees: dict[str, dict[Any, tuple[int, int]]] = {}
        for k in self.entrees_combinees:
            valeurs = produit[k].to_numpy()
            par_valeur = {v.item() if isinstance(v, np.generic) else v: (int(echec[valeurs == v].sum()), int((valeurs == v).sum()))
                          for v in pd.unique(valeurs)}
            taux = {round(e / n, 12) for e, n in par_valeur.values() if n}
            if len(taux) > 1:
                liees[k] = par_valeur
        return liees

    def echecs_par_miroir(self) -> dict[str, tuple[int, int]]:
        """``{miroir: (échecs, appels)}`` d'une table en valeur absolue ; ``{}`` sinon.

        Des échecs du seul côté ``−beta`` : le code ne prend pas la valeur
        absolue de beta (il lit la table en ``beta`` signé).
        """
        r = self.resultats
        if COLONNE_MIROIR not in r.columns or not len(r):
            return {}
        echec = ~r["conforme"].to_numpy(dtype=bool)
        miroirs = r[COLONNE_MIROIR].to_numpy()
        return {str(m): (int(echec[miroirs == m].sum()), int((miroirs == m).sum())) for m in pd.unique(miroirs)}

    def resume_combinaisons(self) -> dict[str, Any]:
        """Les clés communes des ``resume()`` : nombre, ignorées, dépendances, miroirs."""
        return {
            "miroirs": {m: {"echecs": e, "appels": n} for m, (e, n) in self.echecs_par_miroir().items()},
            "combinaisons": len(self.combinaisons),
            "combinaisons_ignorees": list(getattr(self, "combinaisons_ignorees", ())),
            "dependances": {k: {str(v): {"echecs": e, "appels": n} for v, (e, n) in d.items()}
                            for k, d in self.dependances().items()},
        }
