"""Rapport terminal de ``cfd-trajcast lot`` : ce qui a été lu, comment, et ce qui cloche."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from rich import box
from rich.console import Group, RenderableType
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from cfd_trajcast.data.constats import ALERTE, ERREUR
from cfd_trajcast.data.lot import CALCULEES, ROLES, Lot
from cfd_trajcast.report import theme
from cfd_trajcast.report.console import _constats, _court

__all__ = ["LIBELLES", "rapport_lot", "rapport_proposition"]

#: Libellé et unité de chaque grandeur canonique ou calculée.
LIBELLES: dict[str, tuple[str, str]] = {
    "t": ("temps", "s"),
    "mach": ("Mach", "–"),
    "altitude": ("altitude", "m"),
    "alpha": ("incidence α", "°"),
    "beta": ("dérapage β", "°"),
    "phia": ("roulis aéro φa", "°"),
    "DL": ("braquage δl", "°"),
    "DM": ("braquage δm", "°"),
    "DN": ("braquage δn", "°"),
    "alphat": ("incidence totale αt", "°"),
    "qbar": ("pression dynamique q̄", "Pa"),
    "dt": ("poids temporel dt", "s"),
}


def _n(x: float) -> str:
    """Nombre lisible sans exposant pour les ordres de grandeur d'un vol (espace des milliers)."""
    if abs(x) >= 1000:
        return f"{x:,.0f}".replace(",", "\u202f")
    if x != 0 and abs(x) < 1e-3:
        return f"{x:.1e}"
    return f"{x:.4g}"


def _entete(lot: Lot) -> Table:
    table = Table(box=None, show_header=False, padding=(0, 2))
    table.add_column(style=theme.DISCRET)
    table.add_column(style=theme.VALEUR)
    dossiers = sorted({str(p.parent) for p in lot.fichiers})
    table.add_row("fichiers", f"{len(lot.fichiers)} dans {', '.join(_court(d) for d in dossiers)}")
    duree = lot.duree()
    table.add_row("tirs", Text(f"{lot.n_tirs}", style=theme.ACCENT))
    if len(lot.noms_scenarios) > 1:
        compte = np.bincount(lot.scenario_des_tirs(), minlength=len(lot.noms_scenarios))
        table.add_row("scénarios", ", ".join(f"{n} ({c} tirs)" for n, c in zip(lot.noms_scenarios, compte)))
    table.add_row("instants", f"{lot.n_instants} (durée par tir {_n(duree.min())} à {_n(duree.max())} s)")
    for cle, valeur in lot.declaration.decrire():
        table.add_row(cle, valeur)
    if len(lot.noms_phases) > 1:
        parts = [float(lot["dt"][lot.phase == i].sum() / lot["dt"].sum()) for i in range(len(lot.noms_phases))]
        table.add_row("phases", " → ".join(f"{n} ({p:.0%})" for n, p in zip(lot.noms_phases, parts)))
    return table


def _colonnes(lot: Lot) -> Table:
    decl = lot.declaration
    table = Table(box=box.SIMPLE_HEAD, header_style=theme.ENTETE, title_style=theme.TITRE,
                  title="Grandeurs", title_justify="left")
    for nom, justif in (("grandeur", "left"), ("source", "left"), ("unité", "left"),
                        ("min", "right"), ("max", "right")):
        table.add_column(nom, justify=justif, no_wrap=True)  # type: ignore[arg-type]
    for nom in [*[r for r in ROLES if r in lot.valeurs], *CALCULEES]:
        libelle, unite = LIBELLES[nom]
        v = lot[nom]
        source = (Text(decl.colonnes[nom]) if nom in decl.colonnes
                  else Text("calculé", style=theme.DISCRET))
        table.add_row(libelle, source, unite, _n(float(v.min())), _n(float(v.max())))
    for nom, role in lot.roles_autres.items():
        v = lot[nom]
        source = Text(nom)
        source.append(f" ({role})", style=theme.ACCENT if role == "axe" else theme.DISCRET)
        table.add_row(nom, source, "fichier", _n(float(np.min(v))), _n(float(np.max(v))))
    return table


def _evenements(lot: Lot) -> Table | None:
    noms = list(dict.fromkeys(e.nom for evts in lot.evenements.values() for e in evts))
    if not noms:
        return None
    table = Table(box=box.SIMPLE_HEAD, header_style=theme.ENTETE, title_style=theme.TITRE,
                  title="Événements", title_justify="left")
    for nom, justif in (("événement", "left"), ("tirs", "right"), ("t min", "right"),
                        ("t médian", "right"), ("t max", "right")):
        table.add_column(nom, justify=justif, no_wrap=True)  # type: ignore[arg-type]
    for nom in noms:
        t = np.array([e.t for evts in lot.evenements.values() for e in evts if e.nom == nom])
        table.add_row(nom, f"{len(t)}/{lot.n_tirs}", _n(t.min()), _n(float(np.median(t))), _n(t.max()))
    return table


def rapport_lot(lot: Lot, chemin: Path) -> RenderableType:
    """Ce qui a été lu, les plages de chaque grandeur, les événements, les constats, le verdict."""
    n_err = sum(c.niveau == ERREUR for c in lot.constats)
    n_alerte = sum(c.niveau == ALERTE for c in lot.constats)
    if n_err:
        verdict = Text(f"{n_err} erreur(s), {n_alerte} alerte(s) : à corriger avant l'analyse",
                       style=theme.ERREUR)
    elif n_alerte:
        verdict = Text(f"{n_alerte} alerte(s) : à lire", style=theme.ATTENTION)
    else:
        verdict = Text("lot lisible", style=theme.OK)
    blocs: list[RenderableType] = [_entete(lot), Text(""), _colonnes(lot)]
    if (evts := _evenements(lot)) is not None:
        blocs.append(evts)
    if lot.constats:
        blocs.append(_constats(lot.constats))
    blocs.append(verdict)
    return Panel(Group(*blocs), title=Text(f"cfd-trajcast · lot · {chemin.name}", style=theme.TITRE),
                 title_align="left", border_style=theme.DISCRET, box=box.ROUNDED)


def rapport_proposition(proposition: Mapping[str, Any], remarques: list[str]) -> RenderableType:
    """La section ``lot:`` devinée, prête à coller, et ce qu'il reste à vérifier."""
    texte = yaml.safe_dump(dict(proposition), allow_unicode=True, sort_keys=False)
    blocs: list[RenderableType] = [Syntax(texte, "yaml", background_color="default")]
    for r in remarques:
        blocs.append(Text(f"• {r}", style=theme.ATTENTION))
    return Panel(Group(*blocs), title=Text("cfd-trajcast · lot · proposition", style=theme.TITRE),
                 title_align="left", border_style=theme.DISCRET, box=box.ROUNDED)
