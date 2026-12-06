"""Les polaires des tables : la courbe du code le long d'un axe, et les nœuds de la table.

Pour chaque table et chaque abscisse retenue (:class:`~cfd_validation.data.polaires.Polaires`),
un seul appel de l'évaluateur : pour chaque condition (un nœud de chacun des
autres axes), les abscisses de :func:`~cfd_validation.core.mailles.abscisses_polaire`
— nœuds, mailles subdivisées, prolongement de ``ecart × étendue`` de chaque côté,
rien d'un côté que la table déclare inatteignable.

Les polaires ne rendent **pas** de verdict : elles montrent, d'un coup d'œil, ce
que les trois tests vérifient point par point — la courbe passe par les nœuds
(lecture), elle est droite entre eux (interpolation), elle sature ou se
prolonge au-delà des bornes selon la consigne (bornes).

Une table lue sous **condition** (``mach > 0.8``) : une courbe dont aucun point
ne satisfait la condition n'est pas tracée (comptée), et quand l'abscisse est
l'entrée conditionnée, la partie hors condition est marquée sur la figure.

Une table en **valeur absolue** sur l'abscisse (``absolus``) : la polaire est
tracée sur l'entrée **signée**, des deux côtés de 0 — le code appelé en
``−x`` comme en ``+x`` — et les nœuds de la table posés en ``±x`` (colonne
``miroir`` : vrai pour les images). La courbe doit être symétrique ; une moitié
négative qui s'en écarte est un code qui ne prend pas la valeur absolue.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from cfd_validation.core.bornes import INATTEIGNABLE
from cfd_validation.core.mailles import abscisses_polaire
from cfd_validation.data.polaires import COURBES_MAX, Polaires
from cfd_validation.data.tables import ErreurTable, TableReference
from cfd_validation.engine.injection import appeler
from cfd_validation.engine.lecture_tables import Evaluateur

__all__ = ["COLONNE_MIROIR", "COLONNE_VALEUR", "Polaire", "calculer_polaires"]

#: Colonne de la grandeur dans les tableaux d'une polaire.
COLONNE_VALEUR = "valeur"
#: Colonne des nœuds : vrai pour l'image miroir d'un nœud (abscisse en valeur absolue).
COLONNE_MIROIR = "miroir"


@dataclass(frozen=True)
class Polaire:
    """Les polaires d'une table le long d'un axe, toutes conditions comprises.

    ``code`` et ``noeuds`` ont une colonne par axe de la table et ``valeur`` :
    la courbe du code (dense, prolongée) et les nœuds de la table, pour les
    mêmes conditions.
    """

    table: TableReference
    axe: str
    conditions: tuple[str, ...]
    superpose: str | None
    code: pd.DataFrame
    noeuds: pd.DataFrame
    bornes: tuple[float, float]
    consignes: tuple[str | None, str | None]
    prolongements: tuple[float, float]
    #: Ce que la condition de lecture laisse de l'abscisse, ``(min, max)`` (infinis si non bornée) ;
    #: ``None`` quand l'abscisse n'est pas l'entrée conditionnée.
    domaine_condition: tuple[float, float] | None = None
    #: Courbes non tracées : aucun de leurs points ne satisfait la condition de lecture.
    courbes_hors_condition: int = 0
    #: L'abscisse est en valeur absolue : la polaire est tracée des deux côtés de 0.
    miroir: bool = False

    @property
    def nom(self) -> str:
        return self.table.nom

    @property
    def n_courbes(self) -> int:
        return int((~self.noeuds[COLONNE_MIROIR].to_numpy(dtype=bool)).sum()) // len(self.table.axes[self.axe])

    @property
    def n_appels(self) -> int:
        return len(self.code)


def _conditions(table: TableReference, spec: Polaires, axe: str) -> tuple[list[str], pd.DataFrame]:
    """Les autres axes et leurs combinaisons de nœuds retenus (premier axe le plus rapide)."""
    autres = [a for a in table.noms_axes if a != axe]
    if not autres:
        return [], pd.DataFrame(index=range(1))
    grilles = [spec.noeuds_condition(table, a) for a in autres]
    lignes = [tuple(reversed(p)) for p in itertools.product(*reversed(grilles))]
    return autres, pd.DataFrame(lignes, columns=autres)


def _croiser(conditions: pd.DataFrame, axe: str, x: np.ndarray, colonnes: Sequence[str]) -> pd.DataFrame:
    """Chaque condition × chaque abscisse, colonnes dans l'ordre de la table."""
    n_c, n_x = len(conditions), len(x)
    df = conditions.loc[conditions.index.repeat(n_x)].reset_index(drop=True)
    df[axe] = np.tile(x, n_c)
    return df[list(colonnes)]


def _superpose(spec: Polaires, autres: Sequence[str], conditions: pd.DataFrame) -> str | None:
    varient = [a for a in autres if conditions[a].nunique() > 1]
    if spec.superposer is not None and spec.superposer in varient:
        return spec.superposer
    return varient[0] if varient else None


def _polaire(
    table: TableReference, evaluer: Evaluateur, defauts: Mapping[str, Any], spec: Polaires,
    axe: str, ecart: float,
) -> Polaire:
    grille = table.axes[axe]
    c_min, c_max = table.consignes_axe(axe)
    prolongements = (0.0 if c_min == INATTEIGNABLE else ecart, 0.0 if c_max == INATTEIGNABLE else ecart)
    x = abscisses_polaire(grille, subdivisions=spec.subdivisions,
                          ecart_min=prolongements[0], ecart_max=prolongements[1])
    miroir = axe in table.absolus
    abscisses_noeuds = grille
    images = np.zeros(len(grille), dtype=bool)
    if miroir:
        # |x| ne descend pas sous 0 : le prolongement côté min s'arrête à 0, puis chaque
        # abscisse est jouée des deux côtés (0.0 − x : pas de −0).
        x = x[x >= 0.0]
        if prolongements[0] > 0 and grille[0] > 0:
            x = np.union1d(x, [0.0])
        x = np.union1d(0.0 - x[x > 0], x)
        positifs = grille[grille > 0]
        abscisses_noeuds = np.concatenate([0.0 - positifs[::-1], grille])
        images = np.concatenate([np.ones(len(positifs), dtype=bool), images])
    autres, conditions = _conditions(table, spec, axe)
    colonnes = table.noms_axes
    points = _croiser(conditions, axe, x, colonnes)
    appel = appeler(table, evaluer, defauts, points)
    code = points.copy()
    code[COLONNE_VALEUR] = appel.code

    noeuds = _croiser(conditions, axe, abscisses_noeuds, colonnes)
    # La table se lit en |x| sur ses axes en valeur absolue (abscisse comme conditions).
    indices = [np.searchsorted(table.axes[a], np.abs(v) if a in table.absolus else v)
               for a, v in ((a, noeuds[a].to_numpy()) for a in colonnes)]
    noeuds[COLONNE_VALEUR] = table.valeurs[tuple(indices)]
    noeuds[COLONNE_MIROIR] = np.tile(images, len(conditions))

    # Conditions de lecture : une courbe sans aucun point dans la condition n'est pas tracée.
    gardees = appel.dans_condition.reshape(len(conditions), len(x)).any(axis=1)
    if not gardees.all():
        code = code.loc[np.repeat(gardees, len(x))].reset_index(drop=True)
        noeuds = noeuds.loc[np.repeat(gardees, len(abscisses_noeuds))].reset_index(drop=True)
        conditions = conditions.loc[gardees].reset_index(drop=True)
    return Polaire(
        table=table, axe=axe, conditions=tuple(autres), superpose=_superpose(spec, autres, conditions),
        code=code, noeuds=noeuds, bornes=(float(grille[0]), float(grille[-1])),
        consignes=(c_min, c_max), prolongements=prolongements,
        domaine_condition=_domaine_condition(table, axe), courbes_hors_condition=int((~gardees).sum()),
        miroir=miroir,
    )


def _domaine_condition(table: TableReference, axe: str) -> tuple[float, float] | None:
    """``(min, max)`` que les conditions laissent à l'abscisse quand elle est l'entrée conditionnée."""
    lo, hi = -math.inf, math.inf
    trouve = False
    for c in table.liste_conditions:
        intervalle = c.intervalle() if c.entree == axe else None
        if intervalle is None:
            continue
        trouve = True
        lo, hi = max(lo, intervalle[0]), min(hi, intervalle[2])
    return (lo, hi) if trouve else None


def calculer_polaires(
    tables: Sequence[TableReference],
    evaluer: Evaluateur,
    defauts: Mapping[str, Any],
    polaires: Mapping[str, Polaires] | None = None,
    *,
    ecart: float = 0.10,
    courbes_max: int = COURBES_MAX,
) -> tuple[Polaire, ...]:
    """Les polaires de chaque table (``polaires[nom]``, sinon toutes les abscisses, tous les nœuds).

    Une table dont les polaires dépasseraient ``courbes_max`` courbes est
    refusée : c'est le cas d'une table 5D laissée à ses défauts, qu'il faut
    restreindre par ``Polaires(noeuds=…)``.
    """
    if not (ecart >= 0):
        raise ErreurTable(f"écart {ecart!r} : une fraction positive de l'étendue est attendue")
    specs = dict(polaires or {})
    noms = {t.nom for t in tables}
    inconnues = sorted(set(specs) - noms)
    if inconnues:
        raise ErreurTable(f"polaires déclarées pour {', '.join(inconnues)}, qui n'est pas une table testée")
    rendu: list[Polaire] = []
    for table in tables:
        spec = specs.get(table.nom, Polaires())
        spec.verifier(table)
        abscisses = spec.axes_abscisses(table)
        n_courbes = sum(len(_conditions(table, spec, a)[1]) for a in abscisses)
        if n_courbes > courbes_max:
            raise ErreurTable(
                f"polaires de {table.nom} : {n_courbes} courbes (plus de {courbes_max}) — restreindre les "
                f"conditions, par exemple Polaires(noeuds={{\"{table.noms_axes[-1]}\": [...]}}), ou les abscisses ; "
                f"ou relever la garde : courbes_max={n_courbes} (valider_interpolation_tables, tracer_polaires_tables)"
            )
        rendu += [_polaire(table, evaluer, defauts, spec, a, ecart) for a in abscisses]
    return tuple(rendu)
