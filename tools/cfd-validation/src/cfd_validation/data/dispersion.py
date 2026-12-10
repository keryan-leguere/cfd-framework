"""Les lois de dispersion d'un modèle, et les arguments du code qui en reçoivent les tirages.

Le fichier YAML d'un modèle (``lois_dispersion.yaml`` de MODELE_AERO) ::

    convention: lineaire                # la relation que le code applique : c' = B + F · c
    lois:
      CX: {arg_biais: bcx,  arg_fe: fcx, Biais_Type: 5, Biais_M: 0.0, Biais_ET: 0.01,
           FE_Type: 6, FE_M: 1.0, FE_ET: 0.08}
      CY: {arg_biais: null, arg_fe: fcy, Biais_Type: 1, ...}   # le code n'a qu'un facteur
    correlation:                        # facultatif
      CX, CZ: 0.6

Les six clés ``Biais_*`` / ``FE_*`` sont celles de cfd-dispersion, qui les vérifie
au tirage. ``arg_biais`` et ``arg_fe`` nomment les arguments du code : c'est ce
que ce module lit et contrôle, sans importer cfd-dispersion.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

import yaml

from cfd_validation.data.specification import ErreurSpecification

__all__ = ["ErreurDispersion", "LoisModele", "lire_lois_modele"]

#: Clés propres au modèle dans une loi du YAML, ôtées avant cfd-dispersion.
CLES_ARGUMENTS = ("arg_biais", "arg_fe")
#: Sections du fichier.
SECTIONS = ("convention", "lois", "correlation")


class ErreurDispersion(ErreurSpecification):
    """Un fichier de lois mal écrit, ou une demande de tirage impossible."""


class LoisModele(NamedTuple):
    """Le fichier lu : convention, lois au format de cfd-dispersion, arguments du code."""

    convention: str
    table: dict[str, dict[str, float]]
    #: coefficient → (argument du biais | None, argument du facteur)
    correspondance: dict[str, tuple[str | None, str]]
    correlation: Any = None


def lire_lois_modele(chemin: Path) -> LoisModele:
    """Le YAML des lois, vérifié : chaque loi a ses arguments, chaque argument une seule loi."""
    if not chemin.is_file():
        raise ErreurDispersion(f"lois de dispersion : {chemin} introuvable")
    try:
        contenu = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as erreur:
        raise ErreurDispersion(f"{chemin} : YAML illisible — {erreur}") from erreur
    if not isinstance(contenu, Mapping) or not isinstance(contenu.get("lois"), Mapping) or not contenu["lois"]:
        raise ErreurDispersion(f"{chemin} : une section « lois » est attendue (une loi par coefficient)")
    inconnues = sorted(str(c) for c in set(contenu) - set(SECTIONS))
    if inconnues:
        raise ErreurDispersion(f"{chemin} : clé(s) inconnue(s) {', '.join(inconnues)} "
                               f"(attendues : {', '.join(SECTIONS)})")
    convention = contenu.get("convention", "lineaire")
    if not isinstance(convention, str):
        raise ErreurDispersion(f"{chemin} : convention = {convention!r}, un nom est attendu (lineaire…)")

    table: dict[str, dict[str, float]] = {}
    correspondance: dict[str, tuple[str | None, str]] = {}
    vus: dict[str, str] = {}
    for coeff, loi in contenu["lois"].items():
        ou = f"{chemin} : lois.{coeff}"
        if not isinstance(loi, Mapping) or any(c not in loi for c in CLES_ARGUMENTS):
            raise ErreurDispersion(f"{ou} doit donner arg_biais (ou null) et arg_fe")
        arg_biais, arg_fe = loi["arg_biais"], loi["arg_fe"]
        if arg_fe is None:
            raise ErreurDispersion(f"{ou}.arg_fe ne peut pas être null")
        for nom in (arg_biais, arg_fe):
            if nom is None:
                continue
            if not isinstance(nom, str):
                raise ErreurDispersion(f"{ou} : argument {nom!r}, un nom est attendu")
            if nom in vus:
                raise ErreurDispersion(f"{chemin} : {nom} reçoit lois.{vus[nom]} et lois.{coeff}")
            vus[nom] = str(coeff)
        composantes = {k: v for k, v in loi.items() if k not in CLES_ARGUMENTS}
        if arg_biais is None and not _biais_nul(composantes):
            raise ErreurDispersion(f"{ou} : un biais est demandé, le code n'en a pas pour ce coefficient "
                                   "(arg_biais: null) — Biais_Type 1, ou M = ET = 0")
        table[str(coeff)] = composantes
        correspondance[str(coeff)] = (arg_biais, str(arg_fe))

    correlation = contenu.get("correlation")
    if isinstance(correlation, Mapping):  # « CN, Cm » : 0.6 → (CN, Cm) : 0.6, la forme de charger_lois_yaml
        correlation = {tuple(s.strip() for s in str(k).split(",")) if "," in str(k) else k: v
                       for k, v in correlation.items()}
    return LoisModele(convention, table, correspondance, correlation)


def _biais_nul(loi: Mapping[str, Any]) -> bool:
    """Une loi de biais qui ne rend que zéro : type 1 (nulle), ou M = 0 et ET = 0."""
    return int(loi.get("Biais_Type", 1)) == 1 or (float(loi.get("Biais_M", 0.0)) == 0.0
                                                  and float(loi.get("Biais_ET", 0.0)) == 0.0)
