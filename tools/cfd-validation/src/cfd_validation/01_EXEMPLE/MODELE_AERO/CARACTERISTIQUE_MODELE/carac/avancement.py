"""Combien de temps reste-t-il ? Par phase, et en tout.

Le coût d'une étude ne se devine pas : il dépend des grilles, du type de trajectoire, des itérations
de l'équilibrage. On le **répète** donc d'abord avec un modèle fictif, instantané (``repeter``) : les
mêmes calculs, les mêmes familles, sans rien tracer. Quelques secondes donnent, phase par phase, le
nombre de points demandés au modèle et le nombre de figures. Il ne reste qu'à mesurer sa cadence
pendant le vrai calcul (``Cadence``).

Un modèle lent reçoit ses points par paquets (``carac.aero``) : l'avancement bouge, et Ctrl-C répond.
"""

from __future__ import annotations

import contextlib
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .aero import Aero
from .modele import SORTIES_REQUISES, Source
from .silence import BAVARD

#: Coût supposé d'une figure (s) tant qu'aucune n'a été tracée, tous processus confondus.
PRIOR_FIGURE = 0.8 / max(1, min(8, os.cpu_count() or 1))
#: Hors d'un terminal (journal, tâche de calcul) : une ligne au plus toutes les tant de secondes.
PERIODE_LIGNES = 30.0


# -- la répétition ----------------------------------------------------------------------


@dataclass
class Travail:
    """Ce qu'une phase demande : appels et points du modèle, figures, et le reste du calcul (s)."""

    appels: int = 0
    points: int = 0
    figures: int = 0
    autre: float = 0.0


def _fictif(df: pd.DataFrame, domaine: int, en_plus: tuple[str, ...]) -> pd.DataFrame:
    """Une fusée stable et équilibrable : seuls comptent le nombre de points et la forme.

    Des braquages non linéaires et couplés : l'équilibrage y fait à peu près autant d'itérations que sur
    un vrai modèle. Un Mach sur quatre n'est pas équilibrable : ces points-là coûtent le plus cher.
    """
    a, b, dl, dm, dn, x = (df[c].to_numpy(dtype=float) for c in ("alpha_deg", "beta_deg", "DL", "DM", "DN", "xcdg"))
    s = {c: np.full(len(df), 0.01) for c in (*SORTIES_REQUISES, *en_plus)}
    bras = 0.05 + 0.002 * np.abs(x)
    lacet = np.where(np.round(df["Mach"].to_numpy(dtype=float) * 100) % 4 == 0, 0.0, 0.1)
    s.update(CA=0.3 + 0.001 * a**2, CN=0.2 * a + 0.03 * dm, CY=-0.2 * b - 0.03 * dn, Cl=0.02 * dl + 1e-4 * b,
             Cm=-bras * a * (1 + 0.004 * np.abs(a)) + 0.1 * dm * (1 - 8e-4 * dm**2) + 2e-4 * np.abs(b) * a,
             Cn=bras * b + lacet * dn * (1 - 8e-4 * dn**2) + 2e-4 * a * (1 + b), Clp=np.full(len(df), -5.0), Cmq=np.full(len(df), -200.0),
             Cnr=np.full(len(df), -200.0), iDomai=np.full(len(df), domaine))
    return pd.DataFrame(s)


def aero_fictif(aero: Aero, selon_z: tuple[str, ...]) -> Aero:
    """Le même modèle vu de l'extérieur (références, bornes, domaines), mais instantané et muet."""
    domaine = next((n for n in (*aero.domaines, *range(1, 100)) if aero.dans_domaine(np.array([n]))[0]), 1)
    en_plus = aero.source.en_plus

    def fonction(df: pd.DataFrame) -> pd.DataFrame:
        return _fictif(df, domaine, en_plus)

    def dispersee(df: pd.DataFrame, n: int, _graine: int | None) -> pd.DataFrame:
        d = pd.concat([_fictif(df, domaine, en_plus)] * n, ignore_index=True)
        return d.assign(tirage=np.repeat(np.arange(1, n + 1), len(df)))

    source: Source = replace(aero.source, fonction=fonction, silence=BAVARD,
                             dispersee=dispersee if aero.source.dispersee is not None else None)
    fictif = Aero(source, tuple(aero.bornes["mach"]))  # type: ignore[arg-type]
    chercher = fictif.depend_de_l_altitude

    def depend(*args: Any, **options: Any) -> tuple[str, ...]:
        chercher(*args, **options)  # pour compter ses points
        return selon_z

    fictif.depend_de_l_altitude = depend  # type: ignore[method-assign]
    return fictif


# -- la cadence ---------------------------------------------------------------------------


@dataclass
class Cadence:
    """Le temps d'un appel de n points, t ≈ a + b·n, ajusté sur les appels déjà faits (moindres carrés, a et b ≥ 0)."""

    n: int = 0
    sx: float = 0.0
    sy: float = 0.0
    sxx: float = 0.0
    sxy: float = 0.0

    def noter(self, points: int, duree: float) -> None:
        self.n += 1
        self.sx += points
        self.sy += duree
        self.sxx += points * points
        self.sxy += points * duree

    def prevoir(self, appels: int, points: int) -> float:
        if not self.n or points <= 0:
            return 0.0
        b = self.sy / max(self.sx, 1.0)  # tout au prorata des points
        a, det = 0.0, self.n * self.sxx - self.sx**2
        if self.n >= 3 and det > 1e-9 * self.n * self.sxx:
            pente = (self.n * self.sxy - self.sx * self.sy) / det
            origine = (self.sy - pente * self.sx) / self.n
            if pente >= 0.0 and origine >= 0.0:
                a, b = origine, pente
            elif pente < 0.0:  # le coût ne dépend pas du nombre de points
                a, b = self.sy / self.n, 0.0
        return a * max(appels, 1) + b * points


def duree(s: float) -> str:
    """« 45 s », « 3 min 20 », « 1 h 05 » — arrondi à ce qu'une prévision peut dire."""
    s = max(0.0, s)
    if s < 1:
        return "moins de 1 s"
    if s < 10:
        return f"{round(s)} s"
    if s < 60:
        return f"{5 * round(s / 5)} s"
    if s < 600:
        m, r = divmod(10 * round(s / 10), 60)
        return f"{m} min" + (f" {r:02d}" if r else "")
    if s < 3570:
        return f"{round(s / 60)} min"
    h, m = divmod(round(s / 60), 60)
    return f"{h} h {m:02d}"


# -- le suivi ---------------------------------------------------------------------------------


@dataclass
class Phase:
    cle: str
    titre: str
    prevu: Travail = field(default_factory=Travail)
    fait: Travail = field(default_factory=Travail)
    finie: bool = False


class Suivi:
    """Les phases d'une exécution : ``with suivi.phase(cle)`` ; le modèle et l'atelier disent ce qu'ils font."""

    def __init__(self, console: Any) -> None:
        self.console = console
        self.phases: dict[str, Phase] = {}
        self.cadence = Cadence()
        self._figures = [0, 0.0]  # tracées, secondes
        self._courante: Phase | None = None
        self._debut = self._depuis = self._vu = time.monotonic()
        self._restes = (0.0, 0.0)  # (phase, tout) au dernier évènement
        self._progres: Any = None
        self._taches: tuple[Any, ...] | None = None
        self._ligne = time.monotonic()
        self._cadences: dict[str, Cadence] = {"": self.cadence}

    # -- ce qui est prévu ------------------------------------------------------------

    def prevoir(self, phases: list[tuple[str, str, Travail]]) -> None:
        """Ajoute des phases à venir, ou remplace la prévision de celles qu'on connaît."""
        for cle, titre, travail in phases:
            if cle in self.phases:
                self.phases[cle].prevu = travail
            else:
                self.phases[cle] = Phase(cle, titre, travail)
        self._recompter()

    def changer_de_modele(self, nom: str) -> None:
        """Un autre modèle (comparaison) a sa propre cadence ; tant qu'elle manque, celle du premier sert."""
        self.cadence = self._cadences.setdefault(nom, Cadence())

    def abandonner(self, prefixe: str) -> None:
        """Les phases dont la clé commence ainsi n'auront pas lieu (un modèle comparé qui échoue)."""
        for cle, p in self.phases.items():
            p.finie = p.finie or cle.startswith(prefixe)

    # -- ce qui se passe ----------------------------------------------------------------

    def appel(self, points: int, secondes: float, *, entier: bool = True) -> None:
        """``points`` calculés par le modèle en ``secondes`` ; ``entier`` : le dernier paquet d'un appel."""
        self.cadence.noter(points, secondes)
        if self._courante is not None:
            self._courante.fait.points += points
            self._courante.fait.appels += int(entier)
        self._recompter()

    def figures(self, nombre: int, secondes: float) -> None:
        self._figures[0] += nombre
        self._figures[1] += secondes
        if self._courante is not None:
            self._courante.fait.figures += nombre
        self._recompter()

    def _prevoir(self, travail: Travail, fait: Travail | None = None) -> float:
        f = fait or Travail()
        cadence = self.cadence if self.cadence.n else next((c for c in self._cadences.values() if c.n), self.cadence)
        points = max(0, travail.points - f.points)
        par_figure = self._figures[1] / self._figures[0] if self._figures[0] else PRIOR_FIGURE
        a_faire = points / travail.points if travail.points else 1.0
        return (cadence.prevoir(max(0, travail.appels - f.appels), points)
                + max(0, travail.figures - f.figures) * par_figure + travail.autre * a_faire)

    def _recompter(self) -> None:
        phase = self._prevoir(self._courante.prevu, self._courante.fait) if self._courante is not None else 0.0
        suite = sum(self._prevoir(p.prevu) for p in self.phases.values() if not p.finie and p is not self._courante)
        self._restes, self._vu = (phase, phase + suite), time.monotonic()
        self._montrer()

    def reste(self) -> tuple[float, float]:
        """Secondes restantes, (phase, tout) ; entre deux évènements, le temps qui passe en est retiré."""
        ecoule = time.monotonic() - self._vu
        phase, tout = self._restes
        return max(0.0, phase - ecoule), max(0.0, tout - ecoule)

    def _parts(self) -> tuple[float, float]:
        phase, tout = self.reste()
        maintenant = time.monotonic()
        passe, total = maintenant - self._depuis, maintenant - self._debut
        return passe / max(passe + phase, 1e-9), total / max(total + tout, 1e-9)

    # -- affichage -------------------------------------------------------------------------

    def _montrer(self) -> None:
        if self._courante is None:
            return
        if self._progres is None:
            maintenant = time.monotonic()
            if not self.console.is_terminal and maintenant - self._ligne > PERIODE_LIGNES:
                self._ligne = maintenant
                part, _ = self._parts()
                phase, tout = self.reste()
                self.console.print(f"  … {self._courante.titre} : {100 * part:.0f} %, reste environ {duree(phase)}"
                                   + (f", {duree(tout)} en tout" if tout > phase + 1 else ""))
        elif self._taches is not None:
            for tache, part in zip(self._taches, self._parts()):
                self._progres.update(tache, completed=100 * part)

    @contextmanager
    def phase(self, cle: str, titre: str | None = None) -> Iterator[Phase]:
        """Une phase en cours : barre, part faite, temps restant ; puis celui de toutes les phases à venir."""
        p = self.phases.setdefault(cle, Phase(cle, titre or cle))
        self._courante, self._depuis = p, time.monotonic()
        self._recompter()
        try:
            if self.console.is_terminal:
                with self._barres(p.titre):
                    yield p
            else:
                yield p
        finally:
            p.finie, self._courante = True, None
            self._recompter()

    @contextmanager
    def _barres(self, titre: str) -> Iterator[None]:
        from rich.progress import BarColumn, Progress, ProgressColumn, SpinnerColumn, TextColumn
        from rich.text import Text

        suivi = self

        class Reste(ProgressColumn):
            def render(self, task: Any) -> Text:
                # la part faite avance aussi entre deux évènements : sans cela la barre attend la fin d'un gros appel
                rang = task.fields["rang"]
                task.completed = 100 * suivi._parts()[rang]
                s = suivi.reste()[rang]
                return Text(f"reste ~{duree(s)}" if s >= 1.0 else "presque fini" if suivi.cadence.n else "mesure…", style="cyan")

        with Progress(SpinnerColumn(), TextColumn("{task.description}"), Reste(), BarColumn(bar_width=28),
                      TextColumn("{task.percentage:>3.0f} %"), console=self.console, transient=True,
                      redirect_stdout=sys.stdout.isatty(), redirect_stderr=sys.stderr.isatty()) as progres:
            self._progres = progres
            autres = any(not q.finie and q is not self._courante for q in self.phases.values())
            self._taches = (progres.add_task(titre, total=100, rang=0),)
            if autres:
                self._taches = (*self._taches, progres.add_task("[dim]Ensemble[/]", total=100, rang=1))
            try:
                yield
            finally:
                self._progres, self._taches = None, None


class _Compteur:
    """Reçoit ce que dirait un ``Suivi``, pour la répétition."""

    def __init__(self) -> None:
        self.travail = Travail()

    def appel(self, points: int, _secondes: float, *, entier: bool = True) -> None:
        self.travail.appels += int(entier)
        self.travail.points += points

    def figures(self, nombre: int, _secondes: float) -> None:
        self.travail.figures += nombre


def mesurer(fictif: Aero, faire: Any, *, atelier: Any = None) -> Travail:
    """Le travail que demande ``faire()`` quand le modèle est ``fictif`` ; un échec ne compte que ce qui précède."""
    compteur = _Compteur()
    fictif.suivi = compteur
    if atelier is not None:
        atelier.suivi = compteur
    t0 = time.perf_counter()
    with contextlib.suppress(Exception):  # la fusée fictive ne convient pas à un calcul : la prévision sera courte, rien d'autre
        faire()
    compteur.travail.autre = time.perf_counter() - t0
    return compteur.travail


def repeter(aero: Aero, v: Any, sections: list[tuple[str, str, Any]], *, figures: bool, formats: tuple[str, ...],
            selon_z: tuple[str, ...], apres: Any = None) -> list[tuple[str, str, Travail]]:
    """``[(clé, titre, travail)]`` de chaque section, dans l'ordre, et de ce qui suit (``apres(atelier)`` : le site).

    ``sections`` : ``(clé, titre, faire(atelier))``. Rien n'est écrit, aucun avertissement n'est émis.
    """
    from .figures import Atelier

    fictif = aero_fictif(aero, selon_z)
    boite: list[Any] = []
    mesurer(fictif, lambda: boite.append(Atelier(v, fictif, None, Path("."), formats=formats, figures=False)))
    if not boite:
        return []
    atelier = boite[0]
    atelier.repetition = figures
    travaux = [(cle, titre, mesurer(fictif, lambda f=faire: f(atelier), atelier=atelier)) for cle, titre, faire in sections]
    if apres is not None:
        travaux.append(("site", "Site", mesurer(fictif, lambda: apres(atelier), atelier=atelier)))
    return travaux
