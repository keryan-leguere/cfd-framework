"""Façade des dispersions : les tirages d'un modèle, et le test qui les valide.

    from cfd_validation import Dispersions, valider_dispersion

    dispersions = Dispersions("3_DONNEES/lois_dispersion.yaml")
    res = valider_dispersion(
        dispersions,
        evaluer=modele.calcul_aero_elementaire,
        points_de_vol={"P1": {"mach": 0.8, "alpha": 4.0, ...}, "P2": {...}},
        tables=declarer_tables(modele), defauts=DEFAUTS,     # facultatifs : les polaires dispersées
        sortie="DISPERSION",
    )

Les six contrôles C1 à C6 sont décrits dans
:mod:`cfd_validation.engine.controle_dispersion`. Nécessite cfd-dispersion.

Pièces dans ``sortie`` :

- ``RESULTATS/`` : ``tirages.csv``, ``appels.csv``, ``identifies.csv``, un CSV par
  contrôle, ``polaires_faisceaux.csv`` ;
- ``FIGURES/`` (cfd-plot et cfd-dispersion), dont ``POLAIRES/`` ;
- ``resume.json`` ; ``dispersion.log``, le rapport complet, écrit en dernier avec
  le SHA-256 de chaque autre pièce.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd
from rich.console import Console

from cfd_validation.data.lecture import ecrire_csv
from cfd_validation.data.polaires import Polaires
from cfd_validation.data.tables import TableReference
from cfd_validation.engine.controle_dispersion import (
    IDENTIFIANT_DEFAUT,
    JUSTIFICATION_DEFAUT,
    ResultatDispersion,
    verifier_dispersion,
)
from cfd_validation.engine.dispersion import Dispersions
from cfd_validation.integration import _vider
from cfd_validation.report.console import rendre_fichiers
from cfd_validation.report.dispersion import ecrire_journal_dispersion, rendre_dispersion
from cfd_validation.report.figures import FiguresIndisponibles
from cfd_validation.report.figures_dispersion import tracer_figures_dispersion
from cfd_validation.report.figures_polaires import Libelles
from cfd_validation.report.figures_polaires_dispersion import tracer_polaires_dispersees

__all__ = ["NOM_JOURNAL", "valider_dispersion"]

NOM_JOURNAL = "dispersion.log"
#: Fichier CSV de chaque contrôle.
_CSV = {"C1": "C1_lois_tirees", "C2": "C2_lois_appliquees", "C3": "C3_identification", "C4": "C4_reponse",
        "C5": "C5_loi_delivree", "C6": "C6_neutre_nominal"}


def valider_dispersion(
    dispersions: Dispersions,
    evaluer: Callable[[pd.DataFrame], pd.DataFrame],
    points_de_vol: Mapping[str, Mapping[str, Any]],
    *,
    n_tirages: int = 500,
    graine: int = 2026,
    methode: str = "mc",
    alpha: float = 0.05,
    rtol: float = 0.0,
    atol: float = 0.0,
    justification: str = JUSTIFICATION_DEFAUT,
    identification_rtol: float = 1e-9,
    tables: Sequence[TableReference] = (),
    defauts: Mapping[str, Any] | None = None,
    table_de: Mapping[str, str] | None = None,
    polaires: Mapping[str, Polaires] | None = None,
    n_polaires: int = 50,
    libelles: Libelles | None = None,
    lois_de_tirage: Mapping[str, Mapping[str, float]] | None = None,
    sorties: Sequence[str] | None = None,
    n_jobs: int = -1,
    identifiant: str = IDENTIFIANT_DEFAUT,
    description: str | None = None,
    metadonnees: Mapping[str, Any] | None = None,
    sortie: str | Path | None = "DISPERSION",
    figures: bool = True,
    afficher: bool = True,
    console: Console | None = None,
    nettoyer: bool = False,
) -> ResultatDispersion:
    """Vérifie les lois tirées, les lois appliquées et la réponse du code aux tirages.

    Parameters
    ----------
    dispersions
        Les :class:`~cfd_validation.Dispersions` du modèle : lois, arguments, sondes.
    evaluer
        ``DataFrame des points → DataFrame`` : entrées, sorties et sondes, une ligne par point ;
        les arguments dispersés absents prennent leur valeur neutre.
    points_de_vol
        ``{nom: {argument: valeur}}``, au moins deux, où chaque coefficient dispersé est lu,
        non nul, et différent d'un point à l'autre (sinon B et F sont inséparables).
    n_tirages, graine, methode
        Le lot, rejoué à chaque point de vol. ``mc`` est le seul plan i.i.d., ce que suppose
        Kolmogorov–Smirnov.
    alpha
        Risque de rejet à tort de chaque famille de tests, corrigé pour leur nombre (Šidák).
    rtol, atol, justification
        Tolérance de C4 (défaut : au bit près). Une compilation en FMA demande
        ``rtol=2.3e-16`` (1 ULP), à justifier.
    identification_rtol
        Tolérance de C3, sur les (B, F) résolus par moindres carrés.
    tables, defauts, table_de, polaires, n_polaires, libelles
        Les polaires dispersées (sans verdict) : tables déclarées, valeurs des entrées
        qu'elles ne pilotent pas, ``{coefficient: table}`` (défaut : même nom),
        restriction des polaires, tirages par faisceau (0 : pas de polaires), libellés.
    lois_de_tirage
        D'autres lois pour **tirer** (les contrôles jugent toujours contre celles du modèle) :
        sert à montrer qu'un mauvais tirage est détecté.
    sorties
        Les sorties comparées entre « tirage neutre » et « sans tirage » (défaut : toutes).
    n_jobs, identifiant, description, metadonnees, sortie, figures, afficher, console, nettoyer
        Comme pour les autres contrôles ; ``n_jobs=-1`` : tous les processeurs pour les figures.
    """
    res = verifier_dispersion(
        dispersions, evaluer, points_de_vol, n_tirages=n_tirages, graine=graine, methode=methode, alpha=alpha,
        rtol=rtol, atol=atol, justification=justification, identification_rtol=identification_rtol, tables=tables,
        defauts=defauts, table_de=table_de, polaires=polaires, n_polaires=n_polaires, lois_de_tirage=lois_de_tirage,
        sorties=sorties, identifiant=identifiant, description=description, metadonnees=metadonnees)
    console = console or Console(highlight=False)
    if afficher:
        rendre_dispersion(console, res)
    if sortie is None:
        return res

    dossier = Path(sortie)
    if nettoyer and dossier.exists():
        _vider(dossier)
    resultats = dossier / "RESULTATS"
    resultats.mkdir(parents=True, exist_ok=True)
    pieces = [ecrire_csv(res.tirages, resultats / "tirages.csv"), ecrire_csv(res.appels, resultats / "appels.csv"),
              ecrire_csv(res.identifies, resultats / "identifies.csv")]
    pieces += [ecrire_csv(c.detail, resultats / f"{_CSV[c.code]}.csv") for c in res.controles]
    if res.polaires:
        pieces.append(ecrire_csv(res.faisceaux, resultats / "polaires_faisceaux.csv"))
    if figures:
        try:
            pieces += tracer_figures_dispersion(res, dossier / "FIGURES", n_jobs=n_jobs)
            if res.polaires:
                pieces += tracer_polaires_dispersees(res.polaires, res.lois, dispersions.convention,
                                                     dossier / "FIGURES" / "POLAIRES", libelles=libelles, n_jobs=n_jobs)
        except FiguresIndisponibles as erreur:
            warnings.warn(str(erreur), stacklevel=2)
            if afficher:
                console.print(f"[yellow]{erreur}[/] — rapport, journal et CSV sont écrits quand même.")

    resume = dossier / "resume.json"
    journal = dossier / NOM_JOURNAL
    res = replace(res, fichiers=(*pieces, resume, journal))
    resume.write_text(json.dumps(res.resume(), ensure_ascii=False, indent=2), encoding="utf-8")
    ecrire_journal_dispersion(res, journal, pieces=[*pieces, resume], racine=dossier)
    if afficher:
        dossier_figures = dossier / "FIGURES"
        n_figures = sum(dossier_figures in f.parents for f in res.fichiers)
        rendre_fichiers(console, [f for f in res.fichiers if dossier_figures not in f.parents], racine=dossier)
        if n_figures:
            console.print(f"  FIGURES/ : {n_figures} figures")
    return res
