"""Des valeurs d'axes calculés aux entrées à imposer : la résolution des ``Dependance``.

Un axe déclaré ``Dependance(entrees=("eta", "mach"), relation=…)`` (ou
``sonde=…``) n'est pas injecté : pour chaque point, on cherche les valeurs des
entrées **libres** telles que ``f(entrées) = valeur de l'axe``. Les axes qui
partagent des libres (``alphat`` et ``phia`` tous deux fonctions de ``alpha``
et ``beta``) forment **un** système, résolu d'un bloc.

Les autres entrées du point (axes directs, ``vers_entrees``, ``fixes``,
défauts) restent celles du point pendant la résolution, et les entrées d'une
dépendance qui ne sont pas libres sont **tenues** à leur valeur : les
combinaisons ne les font pas varier, sinon l'axe calculé bougerait sous la
table.

Un point sans solution dans les bornes de recherche est refusé, nommé : une
table que l'on ne sait pas jouer en un point ne se juge pas en silence.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from cfd_validation.core.resolution import resoudre
from cfd_validation.data.tables import Dependance, ErreurTable, TableReference

__all__ = ["Systeme", "libres_de", "resoudre_dependances", "systemes"]

#: Tolérance par défaut sur un axe calculé, en fraction de l'étendue de sa grille.
TOLERANCE_RELATIVE = 1e-9

Evaluateur = Callable[[pd.DataFrame], pd.DataFrame]


@dataclass(frozen=True)
class Systeme:
    """Un bloc à résoudre : des axes calculés et les entrées libres qu'ils partagent."""

    axes: tuple[str, ...]
    libres: tuple[str, ...]
    tenues: tuple[str, ...]


def libres_de(table: TableReference, axe: str, deja: set[str]) -> tuple[str, ...]:
    """Les entrées libres de la dépendance de ``axe`` : déclarées, ou celles qu'aucun autre ne pilote."""
    dep = table.dependances[axe]
    if dep.libres is not None:
        prises = sorted(set(dep.libres) & deja)
        if prises:
            raise ErreurTable(f"table {table.nom} : dépendance de {axe}, libre(s) {', '.join(prises)} déjà "
                              "pilotée(s) par un axe, vers_entrees ou fixes")
        return tuple(dep.libres)
    libres = tuple(e for e in dep.entrees if e not in deja)
    if not libres:
        raise ErreurTable(f"table {table.nom} : {dep.decrire(axe)} — toutes ces entrées sont déjà pilotées "
                          "(axes, vers_entrees, fixes) : aucune n'est libre pour atteindre les valeurs de l'axe")
    return libres


def systemes(table: TableReference, deja: set[str]) -> list[Systeme]:
    """Les blocs : axes calculés regroupés quand ils partagent une entrée libre (ordre des axes)."""
    libres = {a: libres_de(table, a, deja) for a in table.noms_axes if a in table.dependances}
    blocs: list[tuple[list[str], list[str]]] = []
    for axe, ls in libres.items():
        lies = [b for b in blocs if set(b[1]) & set(ls)]
        axes, inc = [axe], list(ls)
        for b in lies:
            blocs.remove(b)
            axes = b[0] + axes
            inc = b[1] + [x for x in inc if x not in b[1]]
        blocs.append((axes, list(dict.fromkeys(inc))))
    ordre = list(table.noms_axes)
    rendu = []
    for axes, inc in sorted(blocs, key=lambda b: min(ordre.index(a) for a in b[0])):
        tenues = tuple(dict.fromkeys(e for a in axes for e in table.dependances[a].entrees if e not in inc))
        rendu.append(Systeme(tuple(sorted(axes, key=ordre.index)), tuple(inc), tenues))
    return rendu


def _bornes(table: TableReference, s: Systeme) -> list[tuple[float, float]]:
    bornes = []
    for e in s.libres:
        trouvees = [table.dependances[a].bornes[e] for a in s.axes if e in table.dependances[a].bornes]
        if not trouvees:
            raise ErreurTable(f"table {table.nom} : entrée libre {e} sans bornes de recherche — déclarer "
                              f"Dependance(bornes={{'{e}': (min, max)}})")
        bornes.append(trouvees[0])
    return bornes


def _tolerances(table: TableReference, s: Systeme) -> list[float]:
    tol = []
    for a in s.axes:
        dep = table.dependances[a]
        if dep.tolerance is not None:
            tol.append(float(dep.tolerance))
            continue
        g = table.axes[a]
        etendue = float(g[-1] - g[0]) if len(g) > 1 else max(1.0, abs(float(g[0])))
        tol.append(TOLERANCE_RELATIVE * etendue)
    return tol


def _valeurs(rendu: Any, n: int, quoi: str) -> NDArray[np.float64]:
    if isinstance(rendu, pd.DataFrame):
        if rendu.shape[1] != 1:
            raise ErreurTable(f"{quoi} : une colonne attendue, {rendu.shape[1]} reçues")
        rendu = rendu.iloc[:, 0]
    a = np.asarray(pd.to_numeric(pd.Series(np.asarray(rendu).ravel() if np.ndim(rendu) else [rendu] * n),
                                 errors="coerce"), dtype=np.float64)
    if a.size == 1 and n != 1:
        a = np.full(n, a.item())
    if a.size != n:
        raise ErreurTable(f"{quoi} : {a.size} valeurs pour {n} points")
    return a


def _fonction(table: TableReference, s: Systeme, fond: pd.DataFrame,
              evaluer: Evaluateur | None) -> Callable[[NDArray[np.float64], NDArray[np.intp]], NDArray[np.float64]]:
    """``f(x, index)`` du solveur : les entrées du point ``index``, les libres remplacées par ``x``, les axes calculés."""
    deps: list[tuple[str, Dependance]] = [(a, table.dependances[a]) for a in s.axes]
    par_sonde = [d.sonde for _, d in deps if d.sonde is not None]
    if par_sonde and evaluer is None:
        raise ErreurTable(f"table {table.nom} : dépendance lue par une sonde ({', '.join(par_sonde)}) sans évaluateur")

    def f(x: NDArray[np.float64], index: NDArray[np.intp]) -> NDArray[np.float64]:
        df = fond.iloc[index].reset_index(drop=True)
        for j, e in enumerate(s.libres):
            df[e] = x[:, j]
        sortie = None
        if par_sonde:
            assert evaluer is not None
            sortie = evaluer(df.copy())
            if not isinstance(sortie, pd.DataFrame) or len(sortie) != len(df):
                raise ErreurTable(f"table {table.nom} : l'évaluateur doit rendre un DataFrame d'autant de lignes")
            absentes = [c for c in par_sonde if c not in sortie.columns]
            if absentes:
                raise ErreurTable(f"table {table.nom} : sonde de dépendance {', '.join(absentes)} absente de la "
                                  "sortie de l'évaluateur")
        colonnes = []
        for a, d in deps:
            if d.sonde is not None:
                assert sortie is not None
                colonnes.append(_valeurs(sortie[d.sonde], len(df), f"table {table.nom}, sonde {d.sonde}"))
            else:
                assert d.relation is not None
                colonnes.append(_valeurs(d.relation(df.copy()), len(df), f"table {table.nom}, relation de {a}"))
        return np.column_stack(colonnes)

    return f


def resoudre_dependances(
    table: TableReference,
    defauts: Mapping[str, Any],
    axes_df: pd.DataFrame,
    pilote: dict[str, np.ndarray],
    evaluer: Evaluateur | None,
) -> dict[str, np.ndarray]:
    """Les entrées libres de chaque dépendance (et ses entrées tenues), à ajouter à ``pilote``."""
    if not table.dependances:
        return {}
    n = len(axes_df)
    base = {**defauts, **table.fixes}
    deja = set(pilote) | set(table.fixes)
    ajouts: dict[str, np.ndarray] = {}
    for s in systemes(table, deja):
        for e in (*s.libres, *s.tenues):
            if e not in defauts:
                raise ErreurTable(f"table {table.nom} : la dépendance de {', '.join(s.axes)} cite {e}, pas une "
                                  f"entrée du modèle ({', '.join(defauts)})")
        fond = pd.DataFrame({k: (pilote[k] if k in pilote else ajouts[k] if k in ajouts else np.full(n, base[k]))
                             for k in defauts})
        bornes = _bornes(table, s)
        balayage = max(table.dependances[a].points_balayage for a in s.axes)
        res = resoudre(
            _fonction(table, s, fond, evaluer),
            axes_df[list(s.axes)].to_numpy(dtype=np.float64),
            bornes,
            fond[list(s.libres)].to_numpy(dtype=np.float64),
            _tolerances(table, s),
            points_balayage=balayage,
        )
        if not res.resolu.all():
            rates = np.flatnonzero(~res.resolu)
            distincts = list(dict.fromkeys(", ".join(f"{a}={axes_df[a].iloc[i]:g}" for a in s.axes) for i in rates))
            exemples = "; ".join(distincts[:5]) + (" …" if len(distincts) > 5 else "")
            quoi = " ; ".join(table.dependances[a].decrire(a) for a in s.axes)
            raise ErreurTable(
                f"table {table.nom} : {len(rates)}/{n} point(s) sans solution pour {quoi}, "
                f"{', '.join(f'{e} dans [{lo:g}, {hi:g}]' for e, (lo, hi) in zip(s.libres, bornes))} — "
                f"par exemple {exemples}. Élargir Dependance.bornes ; un côté que "
                "les entrées ne peuvent pas atteindre se déclare inatteignable (bornes de la table)."
            )
        for j, e in enumerate(s.libres):
            ajouts[e] = res.x[:, j]
        for e in s.tenues:
            if e not in pilote and e not in ajouts and e not in table.fixes:
                ajouts[e] = fond[e].to_numpy()  # tenue : jamais variée par les combinaisons
    return ajouts
