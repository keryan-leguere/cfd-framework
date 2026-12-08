"""Lois de dispersion, lues pour être montrées : le format de cfd-dispersion, sans cfd-dispersion.

Une table de lois : ``{coefficient: {Biais_Type, Biais_M, Biais_ET, FE_Type,
FE_M, FE_ET}}``, plus, facultatives, les clés du modèle — ``arg_biais`` /
``arg_fe`` (les arguments du code qui reçoivent les composantes) et ``table``
(la table que le coefficient disperse, par défaut celle du même nom).

Le fichier YAML d'un modèle (``lois_dispersion.yaml`` de MODELE_AERO) a la forme
``{convention: lineaire, lois: {…}}`` ; ``lire_lois`` accepte l'un ou l'autre,
un dict ou un chemin. Une corrélation déclarée (``correlation:``) est relevée
mais pas montrée : les bandes de l'inspection supposent biais et facteur
indépendants, et le disent.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from cfd_validation.core.lois import CONVENTIONS_AFFINES, Composante
from cfd_validation.data.specification import ErreurSpecification

__all__ = ["ErreurLois", "LoiCoefficient", "LoisDispersion", "lire_lois"]

CLES_LOI = ("Biais_Type", "Biais_M", "Biais_ET", "FE_Type", "FE_M", "FE_ET")
CLES_MODELE = ("arg_biais", "arg_fe", "table")


class ErreurLois(ErreurSpecification):
    """Une table de lois mal écrite."""


@dataclass(frozen=True)
class LoiCoefficient:
    """La loi d'un coefficient : ses deux composantes, et où elles entrent dans le code."""

    nom: str
    biais: Composante
    fe: Composante
    table: str
    arg_biais: str | None = None
    arg_fe: str | None = None


@dataclass(frozen=True)
class LoisDispersion:
    """Convention, lois par coefficient, source."""

    convention: str
    coefficients: tuple[LoiCoefficient, ...]
    source: str = ""
    correlation: bool = False
    remarques: tuple[str, ...] = field(default=())

    @property
    def formule(self) -> str:
        return CONVENTIONS_AFFINES[self.convention][2]

    def par_table(self) -> dict[str, LoiCoefficient]:
        return {c.table: c for c in self.coefficients}


def _composante(nom: str, d: Mapping[str, Any], prefixe: str) -> Composante:
    try:
        return Composante(d[f"{prefixe}_Type"], d[f"{prefixe}_M"], d[f"{prefixe}_ET"])
    except (TypeError, ValueError) as erreur:
        raise ErreurLois(f"loi de {nom}, {prefixe} : {erreur}") from None


def _loi(nom: str, d: Any) -> LoiCoefficient:
    if not isinstance(d, Mapping):
        raise ErreurLois(f"loi de {nom} : attendu un dictionnaire {{{', '.join(CLES_LOI)}}}, reçu {d!r}")
    manquantes = [c for c in CLES_LOI if c not in d]
    if manquantes:
        raise ErreurLois(f"loi de {nom} : {', '.join(manquantes)} manquant")
    inconnues = sorted(set(d) - set(CLES_LOI) - set(CLES_MODELE))
    if inconnues:
        raise ErreurLois(f"loi de {nom} : clé inconnue {', '.join(inconnues)} "
                         f"(attendu {', '.join(CLES_LOI + CLES_MODELE)})")
    arg_b, arg_f = d.get("arg_biais"), d.get("arg_fe")
    return LoiCoefficient(
        str(nom), _composante(nom, d, "Biais"), _composante(nom, d, "FE"),
        table=str(d.get("table") or nom),
        arg_biais=None if arg_b is None else str(arg_b),
        arg_fe=None if arg_f is None else str(arg_f),
    )


def lire_lois(source: Any, *, convention: str | None = None) -> LoisDispersion:
    """Les lois depuis un dict de lois, un dict ``{convention, lois}``, ou un chemin YAML.

    ``convention`` l'emporte sur celle du fichier ; par défaut ``lineaire``.
    """
    origine = ""
    if isinstance(source, (str, Path)):
        chemin = Path(source)
        try:
            source = yaml.safe_load(chemin.read_text(encoding="utf-8"))
        except OSError as erreur:
            raise ErreurLois(f"{chemin} : {erreur.strerror}") from None
        except yaml.YAMLError as erreur:
            raise ErreurLois(f"{chemin} : YAML illisible — {erreur}") from None
        origine = str(chemin)
    if isinstance(source, LoisDispersion):
        return source
    if not isinstance(source, Mapping):
        raise ErreurLois(f"lois : attendu un dictionnaire ou un fichier YAML, reçu {type(source).__name__}")
    if "lois" in source:
        table = source["lois"]
        conv = convention or source.get("convention") or "lineaire"
        correlation = source.get("correlation") is not None
    else:
        table, conv, correlation = source, convention or "lineaire", False
    if conv not in CONVENTIONS_AFFINES:
        raise ErreurLois(f"convention {conv!r} : attendu l'une de {', '.join(CONVENTIONS_AFFINES)}")
    if not isinstance(table, Mapping) or not table:
        raise ErreurLois("lois : aucune loi déclarée")
    coefficients = tuple(_loi(str(n), d) for n, d in table.items())
    cibles = [c.table for c in coefficients]
    doubles = sorted({t for t in cibles if cibles.count(t) > 1})
    if doubles:
        raise ErreurLois(f"lois : plusieurs lois pour la table {', '.join(doubles)}")
    remarques = ("corrélation déclarée, non montrée : les bandes supposent biais et facteur indépendants",) \
        if correlation else ()
    return LoisDispersion(str(conv), coefficients, origine, correlation, remarques)
