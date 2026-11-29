"""Façade du test des formules : calcul, rapport, pièces.

    from cfd_validation import Formule, Symetrie, tirer_points, valider_formules

    points = pd.DataFrame(tirer_points({"alpha": (-20.0, 20.0), "beta": (-10.0, 10.0), ...}, 2000))
    res = valider_formules(
        [Formule("CX", sortie="cx", famille="reconstruction",
                 expression="CX = CX_tab + ΔCX_β + biais",
                 attendu=lambda d: d.valid_tab_cx + d.valid_tab_dcxb + d.biaicx)],
        evaluer=modele.calcul_aero_elementaire,
        points=points,
        symetries=[Symetrie("latérale", {"beta": -1, "yg": -1, "dn": -1},
                            parites={"cy": -1, "cl": -1, "cn": -1, "cx": 1, "cz": 1, "cm": 1})],
        sortie="FORMULES",
    )

Pièces dans ``sortie`` :

- ``RESULTATS/<NN>_<contrôle>.csv`` : un point par ligne — entrées (et, pour une
  symétrie, ``miroir_<entrée>``), ``valeur_ATTENDUE``, ``valeur_CODE``,
  ``ecart``, ``ecart_rel``, ``ulp``, ``marge``, ``statut``, ``conforme`` ;
- ``POINTS.csv`` : les points tirés, tels qu'envoyés au code ;
- ``FIGURES/`` (cfd-plot ; ``formats=`` pour PNG/PDF) ;
- ``resume.json`` ; ``formules.log``, le rapport complet, écrit en dernier avec
  le SHA-256 de chaque autre pièce.
"""

from __future__ import annotations

import json
import unicodedata
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd
from rich.console import Console

from cfd_validation.data.formules import Formule, Symetrie
from cfd_validation.data.lecture import ecrire_csv
from cfd_validation.engine.formules import (
    IDENTIFIANT_DEFAUT,
    Evaluateur,
    ResultatFormules,
    verifier_formules,
)
from cfd_validation.integration import _vider
from cfd_validation.report.console import rendre_fichiers
from cfd_validation.report.figures import FiguresIndisponibles, _fichier
from cfd_validation.report.figures_formules import tracer_figures_formules
from cfd_validation.report.figures_tables import FORMATS_TABLES
from cfd_validation.report.formules import ecrire_journal_formules, rendre_formules
from cfd_validation.report.lecture_tables import LIGNES_MAX_TERMINAL

__all__ = ["NOM_JOURNAL", "nom_fichier", "valider_formules"]

NOM_JOURNAL = "formules.log"


def nom_fichier(nom: str) -> str:
    """« latérale · cy » → ``laterale_cy`` : accents translittérés, pas seulement ôtés."""
    return _fichier(unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode())


def valider_formules(
    formules: Sequence[Formule],
    evaluer: Evaluateur,
    points: pd.DataFrame,
    *,
    symetries: Sequence[Symetrie] = (),
    domaine: Mapping[str, tuple[Any, Any]] | None = None,
    identifiant: str = IDENTIFIANT_DEFAUT,
    description: str | None = None,
    metadonnees: Mapping[str, Any] | None = None,
    sortie: str | Path | None = "FORMULES",
    figures: bool = True,
    formats: Sequence[str] = FORMATS_TABLES,
    afficher: bool = True,
    console: Console | None = None,
    lignes_max: int | None = LIGNES_MAX_TERMINAL,
    nettoyer: bool = False,
) -> ResultatFormules:
    """Vérifie que le code calcule ses formules et respecte ses symétries, sur ``points``.

    Parameters
    ----------
    formules
        Les :class:`Formule` : une sortie, et ce qu'elle doit valoir en fonction
        de tout ce que rend le code (entrées, sorties, sondes).
    evaluer
        ``DataFrame des points → DataFrame`` : entrées, sorties et sondes, une ligne par point.
    points
        Les entrées complètes du code, une ligne par point (:func:`tirer_points`
        pour un hypercube latin dans le domaine).
    symetries
        Les :class:`Symetrie` : le code au point miroir rend ± la même sortie.
    domaine
        ``{entrée: (min, max)}`` dont les points sont tirés, pour le rapport.
    identifiant, description, metadonnees, sortie, figures, formats, afficher, console, lignes_max, nettoyer
        Comme pour :func:`valider_lecture_tables`.
    """
    res = verifier_formules(formules, evaluer, points, symetries=symetries, domaine=domaine,
                            identifiant=identifiant, description=description, metadonnees=metadonnees)
    console = console or Console(highlight=False)
    if afficher:
        rendre_formules(console, res, lignes_max=lignes_max)
    if sortie is None:
        return res

    dossier = Path(sortie)
    if nettoyer and dossier.exists():
        _vider(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    pieces: list[Path] = [ecrire_csv(res.points, dossier / "POINTS.csv")]
    (dossier / "RESULTATS").mkdir(exist_ok=True)
    for k, c in enumerate(res.controles, start=1):
        chemin = dossier / "RESULTATS" / f"{k:02d}_{nom_fichier(c.nom)}.csv"
        ecrire_csv(c.resultats, chemin)
        pieces.append(chemin)
    if figures:
        try:
            pieces += tracer_figures_formules(res, dossier / "FIGURES", formats=formats)
        except FiguresIndisponibles as erreur:
            warnings.warn(str(erreur), stacklevel=2)
            if afficher:
                console.print(f"[yellow]{erreur}[/] — rapport, journal et CSV sont écrits quand même.")

    resume = dossier / "resume.json"
    journal = dossier / NOM_JOURNAL
    res = replace(res, fichiers=(*pieces, resume, journal))
    resume.write_text(json.dumps(res.resume(), ensure_ascii=False, indent=2), encoding="utf-8")
    ecrire_journal_formules(res, journal, pieces=[*pieces, resume], racine=dossier)
    if afficher:
        rendre_fichiers(console, res.fichiers, racine=dossier)
    return res
