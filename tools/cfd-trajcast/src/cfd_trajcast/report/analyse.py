"""Rapport terminal de ``cfd-trajcast analyser`` : phases, incidence vs impulsion, trim, ACP."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
from rich import box
from rich.console import Group, RenderableType
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from cfd_trajcast.engine.analyse_lot import AnalyseLot
from cfd_trajcast.engine.figures_lot import FigureLot
from cfd_trajcast.report import theme
from cfd_trajcast.report.lot import _n

__all__ = ["rapport_analyse", "rapport_fichiers"]


def _pc(x: float) -> str:
    """Pourcentage lisible jusqu'aux très petites parts (0,005 %)."""
    v = 100 * x
    if v == 0:
        return "0 %"
    if v >= 1:
        return f"{v:.1f} %"
    return f"{v:.2g} %"


def _table(titre: str, colonnes: Sequence[tuple[str, str]]) -> Table:
    table = Table(box=box.SIMPLE_HEAD, header_style=theme.ENTETE, title_style=theme.TITRE,
                  title=titre, title_justify="left")
    for nom, justif in colonnes:
        table.add_column(nom, justify=justif, no_wrap=True)  # type: ignore[arg-type]
    return table


def _phases(a: AnalyseLot) -> Table:
    t = _table("Phases", [("phase", "left"), ("temps", "right"), ("impulsion", "right"),
                          ("Mach", "right"), ("αt max", "right"), ("q̄ max (kPa)", "right")])
    for _, r in a.par_phase.iterrows():
        t.add_row(str(r["phase"]), _pc(r["part_temps"]), _pc(r["part_impulsion"]),
                  f"{_n(r['mach_min'])} – {_n(r['mach_max'])}", f"{_n(r['alphat_max'])}°",
                  _n(r["qbar_max"] / 1000))
    return t


def _tranches(a: AnalyseLot) -> Table:
    t = _table("Incidence totale : temps et impulsion q̄·dt", [
        ("αt (°)", "left"), ("temps", "right"), ("impulsion", "right"),
        ("temps ≥", "right"), ("impulsion ≥", "right")])
    for _, r in a.tranches_alphat.iterrows():
        haut = r["alphat_haut"]
        tranche = f"{_n(r['alphat_bas'])} – {_n(haut)}" if np.isfinite(haut) else f"≥ {_n(r['alphat_bas'])}"
        style = theme.ACCENT if r["part_impulsion"] < 0.01 <= r["part_temps"] else theme.VALEUR
        t.add_row(tranche, _pc(r["part_temps"]), Text(_pc(r["part_impulsion"]), style=style),
                  _pc(r["part_temps_au_dessus"]), _pc(r["part_impulsion_au_dessus"]))
    return t


def _trim(a: AnalyseLot) -> Table | None:
    if not a.trim:
        return None
    t = _table("Trim (moindres carrés)", [("droite", "left"), ("résidu rms", "right"),
                                           ("résidu max", "right"), ("R²", "right")])
    for aj in a.trim:
        t.add_row(aj.equation(), f"{_n(aj.residu_rms)}°", f"{_n(aj.residu_max)}°", f"{aj.r2:.4f}")
    return t


def _resume(a: AnalyseLot) -> Table:
    lot = a.lot
    t = Table(box=None, show_header=False, padding=(0, 2))
    t.add_column(style=theme.DISCRET)
    t.add_column(style=theme.VALEUR)
    t.add_row("lot", f"{lot.n_tirs} tirs, {lot.n_instants} instants, "
                     f"{_n(float(lot['dt'].sum()))} s de vol cumulé")
    t.add_row("impulsion aéro", f"∫ q̄ dt = {_n(a.impulsion_totale / 1000)} kPa·s")
    i = int(np.argmax(a.par_tir["alphat_max"]))
    pire = a.par_tir.iloc[i]
    t.add_row("αt maximal", f"{_n(pire['alphat_max'])}° ({pire['tir']}, t = {_n(pire['t_alphat_max'])} s, "
                            f"Mach {_n(pire['mach_alphat_max'])}, {pire['phase_alphat_max']})")
    parts = ", ".join(f"{_pc(p)}" for p in a.variance_acp[:a.dimension_acp])
    t.add_row("dimension (ACP)", Text(f"{a.dimension_acp} composante(s) pour 95 % sur "
                                      f"{len(a.variables_acp)} grandeurs ({parts})"))
    return t


def rapport_analyse(a: AnalyseLot, chemin: Path, verbeux: bool = False) -> RenderableType:
    """Résumé, phases, incidence/impulsion, trim ; avec ``verbeux``, les plages et un tir par ligne."""
    blocs: list[RenderableType] = [_resume(a), Text(""), _phases(a), _tranches(a)]
    if (trim := _trim(a)) is not None:
        blocs.append(trim)
    if a.par_scenario is not None and len(a.par_scenario):
        s = _table("Scénarios", [("scénario", "left"), ("tirs", "right"), ("durée moy.", "right"),
                                 ("Mach max", "right"), ("αt max", "right"), ("αt q99", "right"),
                                 ("temps", "right"), ("impulsion", "right")])
        for _, r in a.par_scenario.iterrows():
            s.add_row(str(r["scenario"]), str(r["tirs"]), f"{_n(r['duree_moyenne_s'])} s",
                      _n(r["mach_max"]), f"{_n(r['alphat_max'])}°", f"{_n(r['alphat_q99'])}°",
                      _pc(r["part_temps"]), _pc(r["part_impulsion"]))
        blocs.append(s)
    if verbeux:
        p = _table("Plages", [("grandeur", "left"), ("min", "right"), ("q 0,1 %", "right"),
                              ("q 99,9 %", "right"), ("max", "right")])
        for _, r in a.plages.iterrows():
            p.add_row(str(r["grandeur"]), _n(r["min"]), _n(r["q0.1%"]), _n(r["q99.9%"]), _n(r["max"]))
        blocs.append(p)
        tirs = _table("Tirs", [("tir", "left"), ("durée", "right"), ("Mach max", "right"),
                               ("alt. max (km)", "right"), ("αt max", "right"), ("à Mach", "right")])
        for _, r in a.par_tir.iterrows():
            tirs.add_row(str(r["tir"]), f"{_n(r['duree_s'])} s", _n(r["mach_max"]),
                         _n(r["altitude_max"] / 1000), f"{_n(r['alphat_max'])}°", _n(r["mach_alphat_max"]))
        blocs.append(tirs)
    return Panel(Group(*blocs), title=Text(f"cfd-trajcast · analyse · {chemin.name}", style=theme.TITRE),
                 title_align="left", border_style=theme.DISCRET, box=box.ROUNDED)


def rapport_fichiers(fichiers: Sequence[Path], figures: Sequence[FigureLot]) -> RenderableType:
    """Ce qui a été écrit, et la légende proposée de chaque figure."""
    blocs: list[RenderableType] = []
    for f in fichiers:
        blocs.append(Text(f"• {f}", style=theme.VALEUR))
    for fig in figures:
        texte = Text(f"• {fig.nom} ", style=theme.ACCENT)
        texte.append(f"({', '.join(p.suffix.lstrip('.') for p in fig.fichiers)})", style=theme.DISCRET)
        texte.append(f"\n  {fig.legende}", style=theme.DISCRET)
        blocs.append(texte)
    return Panel(Group(*blocs), title=Text("Fichiers écrits", style=theme.TITRE), title_align="left",
                 border_style=theme.DISCRET, box=box.ROUNDED)
