"""L'affichage d'un modèle pendant qu'il calcule : en-tête, plan, avancement, bilan.

    with SuiviCalcul(nom, version, "calcul_aero", entrees, len(df), actif=verbose) as suivi:
        sortie = calculer(df, progres=suivi.avancer)
        suivi.bilan(sortie, codes={"iDomai": {1: "subsonique"}})

Le premier appel montre tout : le nom du modèle, le module, les variables balayées, la
barre. Les suivants vont à l'essentiel : l'en-tête n'est pas répété, le plan ne revient que
si l'étude change (autres colonnes balayées, autre nombre de calculs) — un modèle appelé
dans une boucle donne une ligne par appel. ``actif=False`` : rien n'est écrit, et l'objet
ne coûte rien.

Le bilan compte les codes rendus (domaine de vol, erreur) et les résultats non finis : un
point hors domaine se voit sans ouvrir le tableau.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import Any

import numpy as np
import pandas as pd
from rich.console import Console, Group
from rich.markup import escape
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TaskID,
    TextColumn,
    TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

from cfd_validation.report import theme
from cfd_validation.report.banniere import grandes_lettres

__all__ = ["SuiviCalcul"]

#: Variables balayées listées dans le plan ; au-delà, leur nombre.
BALAYEES_MAX = 12
#: Codes distincts comptés dans le bilan ; au-delà, la colonne n'est pas un code.
CODES_MAX = 12

#: Les modèles déjà présentés dans ce processus, et la dernière étude montrée pour chacun.
_PRESENTES: dict[tuple[str, ...], tuple[Any, ...]] = {}


def _entier(n: int) -> str:
    return f"{n:,}".replace(",", "\u00a0")


def _valeur(v: Any) -> str:
    """Une valeur du plan, à la française : « −0,25 », « 15 000 », « PLEIN »."""
    if isinstance(v, (bool, np.bool_)) or not isinstance(v, (int, float, np.integer, np.floating)):
        return str(v)
    if float(v).is_integer() and abs(float(v)) < 1e15:
        return _entier(int(v)).replace("-", "−")
    return f"{float(v):.6g}".replace(".", ",").replace("-", "−")


def _duree(s: float) -> str:
    if s < 1.0:
        return f"{1000.0 * s:.0f} ms"
    if s < 60.0:
        return f"{s:.1f} s".replace(".", ",")
    return f"{int(s // 60)} min {int(s % 60):02d} s"


class SuiviCalcul:
    """L'affichage d'un appel. ``entrees`` : le tableau donné ; ``calculs`` : le nombre d'appels du code ;
    ``note`` : une ligne ajoutée au plan."""

    def __init__(self, nom: str, version: str, fonction: str, entrees: pd.DataFrame, calculs: int, *,
                 actif: bool = True, module: str | Path | None = None, n_tirage: int | None = None,
                 note: str = "", console: Console | None = None) -> None:
        self.actif = bool(actif)
        if not self.actif:
            return
        self.nom, self.version, self.fonction = nom, version, fonction
        self.entrees, self.calculs, self.n_tirage = entrees, int(calculs), n_tirage
        self.module = str(module) if module is not None else ""
        self.note = note
        self.console = console if console is not None else Console(highlight=False)
        self._barre: Progress | None = None
        self._tache: TaskID | None = None
        self._debut = 0.0
        self._faits = 0
        self._bilan: list[Text] = []

    # -- déroulement ---------------------------------------------------------------

    def __enter__(self) -> SuiviCalcul:
        if not self.actif:
            return self
        balayees, fixes = self._variables()
        modele = (self.nom, self.version, self.module)
        etude = (self.fonction, self.calculs, self.n_tirage, tuple(balayees))
        if modele not in _PRESENTES:
            self.console.print(self._entete())
        if _PRESENTES.get(modele) != etude:
            self.console.print(self._plan(balayees, fixes))
        _PRESENTES[modele] = etude
        self._debut = time.perf_counter()
        self._barre = Progress(
            TextColumn("  {task.description}"), BarColumn(bar_width=30, complete_style="cyan", finished_style="green"),
            TextColumn("{task.percentage:>3.0f} %"), MofNCompleteColumn(), TextColumn("· reste"), TimeRemainingColumn(),
            console=self.console, transient=True)
        self._tache = self._barre.add_task(escape(self.fonction), total=self.calculs)
        if self.console.is_terminal:  # dans un fichier ou un tube : pas de barre, la ligne de bilan suffit
            self._barre.start()
        return self

    def avancer(self, faits: int) -> None:
        """``faits`` : le nombre de calculs terminés depuis le début."""
        if not self.actif:
            return
        self._faits = faits
        if self._barre is not None and self._tache is not None:
            self._barre.update(self._tache, completed=faits)

    def __exit__(self, genre: type[BaseException] | None, erreur: BaseException | None, trace: TracebackType | None) -> None:
        if not self.actif:
            return
        if self._barre is not None and self.console.is_terminal:
            self._barre.stop()
        duree = time.perf_counter() - self._debut
        if genre is not None:
            self.console.print(Text(f"  ✗ {self.fonction} interrompu après {_entier(self._faits)} calcul(s) sur "
                                    f"{_entier(self.calculs)}", style=theme.ERREUR))
            return
        cadence = f" · {_entier(round(self.calculs / duree))} calculs/s" if self.calculs and duree > 0.0 else ""
        ligne = Text("  ")
        ligne.append("✓ ", style=theme.OK)
        ligne.append(f"{self.fonction} : {_entier(self.calculs)} calcul(s) en {_duree(duree)}")
        ligne.append(cadence, style=theme.DISCRET)
        self.console.print(ligne)
        for texte in self._bilan:
            self.console.print(texte)

    def bilan(self, sortie: pd.DataFrame, codes: Mapping[str, Mapping[Any, str]] | None = None, *,
              resultats: Sequence[str] = (), csv: str | Path | None = None) -> None:
        """Ce que l'on dira à la fin. ``codes`` : ``{colonne: {code: sens}}`` ; ``resultats`` : colonnes à vérifier finies."""
        if not self.actif:
            return
        for colonne, noms in (codes or {}).items():
            if colonne not in sortie:
                continue
            comptes = sortie[colonne].value_counts().sort_index()
            if not 0 < len(comptes) <= CODES_MAX:
                continue
            cases = " · ".join(f"{c}{f' {noms[c]}' if c in noms else ''} × {_entier(int(n))}" for c, n in comptes.items())
            self._bilan.append(Text(f"    {colonne} : {cases}", style=theme.DISCRET))
        presentes = [c for c in resultats if c in sortie and pd.api.types.is_float_dtype(sortie[c])]
        if presentes:
            finis = np.isfinite(sortie[presentes].to_numpy(dtype=float))
            if not finis.all():
                fautives = [c for c, ok in zip(presentes, finis.all(axis=0)) if not ok]
                self._bilan.append(Text(f"    ⚠ {_entier(int((~finis.all(axis=1)).sum()))} ligne(s) avec une valeur non finie "
                                        f"({', '.join(fautives[:6])}{'…' if len(fautives) > 6 else ''})", style=theme.ATTENTION))
        if csv is not None:
            self._bilan.append(Text(f"    → {csv}", style=theme.DISCRET))

    # -- morceaux --------------------------------------------------------------------

    def _variables(self) -> tuple[list[str], list[str]]:
        """Les colonnes qui varient d'une ligne à l'autre, et les autres."""
        balayees: list[str] = []
        fixes: list[str] = []
        for c in self.entrees.columns:
            varie = len(self.entrees) > 1 and self.entrees[c].nunique(dropna=False) > 1
            (balayees if varie else fixes).append(str(c))
        return balayees, fixes

    def _entete(self) -> Panel:
        lignes = grandes_lettres(self.nom, self.console.width - 6, blocs="utf" in (self.console.encoding or "").lower())
        titre = Text("\n".join(lignes) if lignes else self.nom, style=theme.TITRE, no_wrap=True)
        sous = Text(f"{self.nom} " if lignes else "")
        sous.append(f"version {self.version}", style=theme.ACCENT)
        morceaux = [titre, Text(""), sous]
        if self.module:
            fichier = Path(self.module)
            debut = f"module {fichier.name.split('.')[0]}"
            place = self.console.width - 6 - len(debut) - 4
            dossier = str(fichier.parent)
            if len(dossier) > place:  # la fin du chemin est ce qui distingue deux modèles
                dossier = "…" + dossier[-max(place - 1, 1):]
            morceaux.append(Text(debut + (f" de {dossier}" if fichier.is_absolute() else ""), style=theme.DISCRET))
        return Panel(Group(*morceaux), border_style="blue", expand=False, padding=(0, 2))

    def _plan(self, balayees: list[str], fixes: list[str]) -> Group:
        points = len(self.entrees)
        ligne = Text(f"  {self.fonction} : ")
        ligne.append(f"{_entier(points)} point(s)", style=theme.ACCENT)
        if self.n_tirage is not None:
            ligne.append(f" × {_entier(self.n_tirage)} tirage(s) = ")
            ligne.append(f"{_entier(self.calculs)} calculs", style=theme.ACCENT)
        blocs: list[Any] = [ligne]
        if balayees:
            t = Table(show_header=False, show_edge=False, box=None, padding=(0, 2, 0, 0))
            t.add_column(no_wrap=True)
            t.add_column(justify="right", style=theme.DISCRET, no_wrap=True)
            t.add_column(no_wrap=True, overflow="ellipsis")
            for c in balayees[:BALAYEES_MAX]:
                t.add_row(f"    {escape(c)}", f"{_entier(self.entrees[c].nunique(dropna=False))} valeurs", escape(self._etendue(c)))
            blocs.append(t)
            if len(balayees) > BALAYEES_MAX:
                blocs.append(Text(f"    … et {len(balayees) - BALAYEES_MAX} autre(s) colonne(s) qui varient", style=theme.DISCRET))
        if points and fixes:
            posees = [(c, self.entrees[c].iloc[0]) for c in fixes]
            non_nulles = [f"{c} = {_valeur(v)}" for c, v in posees if not (isinstance(v, (int, float, np.number)) and v == 0)]
            reste = len(fixes) - len(non_nulles)
            texte = " · ".join(non_nulles) + (f"{' · ' if non_nulles else ''}{reste} autre(s) à 0" if reste else "")
            blocs.append(Text(f"    fixes : {texte}", style=theme.DISCRET))
        if self.note:
            blocs.append(Text(f"    {self.note}", style=theme.DISCRET))
        return Group(*blocs)

    def _etendue(self, colonne: str) -> str:
        valeurs = self.entrees[colonne]
        if pd.api.types.is_numeric_dtype(valeurs) and not pd.api.types.is_bool_dtype(valeurs):
            return f"{_valeur(valeurs.min())} → {_valeur(valeurs.max())}"
        uniques = [str(v) for v in valeurs.unique()[:4]]
        return ", ".join(uniques) + (", …" if valeurs.nunique(dropna=False) > 4 else "")
