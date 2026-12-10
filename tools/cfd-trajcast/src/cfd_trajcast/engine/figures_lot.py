"""Figures d'analyse d'un lot de trajectoires, prêtes pour un livrable (cfd-plot, style paper).

Une fonction par figure, toutes de la forme ``f(analyse, chemin, formats) -> FigureLot`` ;
:func:`tracer_figures_lot` les écrit toutes. Chaque figure rend aussi une **légende
proposée** (le texte de la figure dans le rapport), imprimée par la CLI.

1. ``01_historiques`` : faisceau des tirs en fonction du temps, médiane et bande 5–95 %,
   événements ;
2. ``02_mach_altitude`` : enveloppe de vol ; fond = cellules qui portent 50, 90 et 99 % de
   l'impulsion q̄·dt du lot, iso-q̄ absolues en tiretés ;
3. ``03_incidence_mach`` : αt en fonction du Mach, un panneau par phase, même fond ;
4. ``04_plan_alpha_beta`` : le nuage dans le plan (α, β), couleur = Mach, iso-αt ;
5. ``05_trim`` : braquage en fonction de l'incidence, droite de trim (engin piloté) ;
6. ``06_temps_impulsion`` : part du temps et de l'impulsion q̄·dt par tranche d'αt ;
7. ``07_acp`` : variance portée par chaque composante principale.

**Pourquoi des classes d'impulsion, pas une couleur de q̄.** Une échelle de couleur de q̄ va du
plus petit au plus grand q̄ *du lot* : si le lot vole toujours à fort q̄, la moitié de lui
paraît quand même « peu importante ». La part de l'impulsion totale q̄·dt portée par chaque
cellule est, elle, relative au lot et tient compte du temps passé : c'est le critère des
niveaux de fidélité de cfd-doe (``fidelite: {fin: 0.99}``). Les iso-q̄, elles, sont absolues
(kPa) : elles disent si le lot vole fort ou faible.

Pas de pyplot (``Figure`` + ``FigureCanvasAgg``) : avec PyQt5 installé, pyplot choisirait un
backend Qt de lui-même. Nuages rasterisés (des milliers de points), le reste vectoriel.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cfd_trajcast.engine.analyse_lot import AnalyseLot
from cfd_trajcast.engine.figure_ensemble import (
    FORMATS_FIGURE,
    ErreurFigure,
    _cfd_plot,
    _nombre,
    dpi_png,
)

__all__ = ["FIGURES_LOT", "FORMATS_LOT", "FigureLot", "tracer_figures_lot"]

Tableau = NDArray[np.float64]

#: Formats écrits par défaut : vectoriels, pour le livrable.
FORMATS_LOT = ("svg", "pdf")
_CM = 1 / 2.54
_LARGEUR = 16.0 * _CM
#: Okabe-Ito (sans le noir, réservé à la médiane).
_COULEURS = ("#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442")
_GRIS = "0.62"
_MOINS = "−"


@dataclass(frozen=True)
class FigureLot:
    """Une figure écrite : un fichier par format, et sa légende proposée."""

    nom: str
    fichiers: tuple[Path, ...]
    legende: str


# -- outils -----------------------------------------------------------------------------


def _virgule(v: float, _pos: object = None) -> str:
    """Graduation à la française : virgule décimale, vrai signe moins."""
    texte = f"{v:g}"
    if "e" in texte:
        texte = f"{v:.0f}"
    return texte.replace(".", ",").replace("-", _MOINS)


def _graduer(ax: Any, x: bool = True, y: bool = True) -> None:
    from matplotlib.ticker import FuncFormatter

    if x and ax.get_xscale() == "linear":
        ax.xaxis.set_major_formatter(FuncFormatter(_virgule))
    if y and ax.get_yscale() == "linear":
        ax.yaxis.set_major_formatter(FuncFormatter(_virgule))


def _figure(largeur: float, hauteur: float) -> Any:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(largeur, hauteur), layout="constrained")
    FigureCanvasAgg(fig)
    return fig


def _legende_dessous(fig: Any, poignees: list[Any]) -> None:
    """Légende de figure sous les axes ; ``"outside …"`` n'existe qu'à partir de Matplotlib 3.7."""
    n = min(len(poignees), 4)
    try:
        fig.legend(handles=poignees, loc="outside lower center", ncol=n, frameon=False)
    except ValueError:  # Matplotlib < 3.7 : sous la figure, l'emprise « tight » la garde
        fig.legend(handles=poignees, loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=n,
                   frameon=False)


def _ecrire(fig: Any, chemin: Path, formats: Sequence[str]) -> tuple[Path, ...]:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fichiers = []
    for fmt in formats:
        sortie = chemin.parent / f"{chemin.name}.{fmt}"  # pas de with_suffix (« M0.85 »)
        fig.savefig(sortie, format=fmt, dpi=dpi_png(*fig.get_size_inches()), bbox_inches="tight", pad_inches=0.03)
        fichiers.append(sortie)
    return tuple(fichiers)


def _evenements_medians(a: AnalyseLot) -> list[tuple[str, float]]:
    noms = dict.fromkeys(e.nom for evts in a.lot.evenements.values() for e in evts)
    return [(n, float(np.median([e.t for evts in a.lot.evenements.values() for e in evts if e.nom == n])))
            for n in noms]


def _faisceau(a: AnalyseLot, nom: str, facteur: float) -> tuple[Tableau, Tableau, Tableau, Tableau]:
    """Grille de temps commune, médiane et quantiles 5/95 % sur les tirs en vol à chaque instant."""
    lot = a.lot
    grille = np.linspace(float(lot["t"].min()), float(lot["t"].max()), 400)
    courbes = np.full((lot.n_tirs, grille.size), np.nan)
    for i in range(lot.n_tirs):
        m = lot.tir == i
        t, v = lot["t"][m], lot[nom][m] * facteur
        dedans = (grille >= t[0]) & (grille <= t[-1])
        courbes[i, dedans] = np.interp(grille[dedans], t, v)
    # Médiane et bande tant que **tous** les tirs volent : au-delà, chaque tir qui s'arrête
    # ferait sauter la statistique (escalier) ; les tirs restants gardent leur trait gris.
    assez = np.sum(np.isfinite(courbes), axis=0) == lot.n_tirs
    med = np.full(grille.size, np.nan)
    q05, q95 = med.copy(), med.copy()
    if assez.any():
        med[assez] = np.nanmedian(courbes[:, assez], axis=0)
        q05[assez], q95[assez] = np.nanquantile(courbes[:, assez], [0.05, 0.95], axis=0)
    return grille, med, q05, q95


#: Parts de l'impulsion q̄·dt délimitant les classes du fond (cellules les plus chargées d'abord).
NIVEAUX_IMPULSION = (0.5, 0.9, 0.99)
_COULEURS_IMPULSION = ("#084594", "#4292C6", "#9ECAE1", "#E5EEF6")
#: Iso-q̄ candidates (kPa), gardées si elles traversent le lot.
_ISO_Q_KPA = (1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0)


def classes_impulsion(x: Tableau, y: Tableau, poids: Tableau, bords_x: Tableau, bords_y: Tableau,
                      niveaux: Sequence[float] = NIVEAUX_IMPULSION) -> NDArray[np.int64]:
    """Classe de chaque cellule (``len(bords_x) − 1`` × ``len(bords_y) − 1``).

    Les cellules sont rangées par impulsion décroissante ; une cellule est de classe ``k`` si
    les cellules plus chargées qu'elle portent, ensemble, au moins ``niveaux[k − 1]`` et moins
    de ``niveaux[k]`` de l'impulsion totale : la classe 0 est le plus petit ensemble de
    cellules qui porte ``niveaux[0]`` de l'impulsion, et ainsi de suite ; la dernière classe
    (``len(niveaux)``) est le reste. ``−1`` : cellule vide.
    """
    h, _, _ = np.histogram2d(x, y, bins=(bords_x, bords_y), weights=poids)
    plat = h.ravel()
    total = float(plat.sum())
    classes = np.full(plat.shape, -1, dtype=np.int64)
    if total <= 0:
        return classes.reshape(h.shape)
    ordre = np.argsort(-plat, kind="stable")
    avant = np.cumsum(plat[ordre]) / total - plat[ordre] / total
    classes[ordre] = np.searchsorted(np.asarray(niveaux, dtype=float), avant + 1e-12, side="right")
    classes[plat <= 0] = -1
    return classes.reshape(h.shape)


def _bords(v: Tableau, n: int) -> Tableau:
    bas, haut = float(v.min()), float(v.max())
    if haut <= bas:
        haut = bas + 1.0
    marge = 1e-9 * (haut - bas)
    return np.linspace(bas - marge, haut + marge, n + 1)


def _fond_impulsion(ax: Any, bords_x: Tableau, bords_y: Tableau, classes: NDArray[np.int64],
                    facteur_y: float = 1.0) -> None:
    from matplotlib.colors import BoundaryNorm, ListedColormap

    k = len(NIVEAUX_IMPULSION) + 1
    carte = ListedColormap(list(_COULEURS_IMPULSION[:k]))
    valeurs = np.ma.masked_less(classes.T.astype(float), 0)
    ax.pcolormesh(bords_x, bords_y * facteur_y, valeurs, cmap=carte,
                  norm=BoundaryNorm(np.arange(-0.5, k), k), shading="flat", rasterized=True, zorder=0)


def _poignees_impulsion() -> list[Any]:
    from matplotlib.patches import Patch

    poignees = []
    precedent = 0.0
    for niveau, couleur in zip(NIVEAUX_IMPULSION, _COULEURS_IMPULSION):
        texte = (f"{_nombre(100 * niveau)} % de l'impulsion" if precedent == 0
                 else f"+ {_nombre(100 * (niveau - precedent))} % (→ {_nombre(100 * niveau)} %)")
        poignees.append(Patch(facecolor=couleur, edgecolor="none", label=texte))
        precedent = niveau
    poignees.append(Patch(facecolor=_COULEURS_IMPULSION[len(NIVEAUX_IMPULSION)], edgecolor="0.7",
                          linewidth=0.4,
                          label=f"dernier {_nombre(100 * (1 - NIVEAUX_IMPULSION[-1]))} %"))
    return poignees


def _traces(ax: Any, a: AnalyseLot, x: str, y: str, facteur_y: float = 1.0,
            masque: NDArray[np.bool_] | None = None) -> None:
    lot = a.lot
    for i in range(lot.n_tirs):
        m = lot.tir == i if masque is None else (lot.tir == i) & masque
        if m.sum() > 1:
            ax.plot(lot[x][m], lot[y][m] * facteur_y, color="0.25", linewidth=0.35, alpha=0.45,
                    zorder=2, rasterized=True)


# -- figures ----------------------------------------------------------------------------

_HISTORIQUES: tuple[tuple[str, str, float, str], ...] = (
    ("mach", "Mach", 1.0, "linear"),
    ("altitude", "Altitude (km)", 1e-3, "linear"),
    ("alphat", "αt (°)", 1.0, "linear"),
    ("qbar", "q̄ (kPa)", 1e-3, "log"),
    ("DM", "δm (°)", 1.0, "linear"),
    ("DN", "δn (°)", 1.0, "linear"),
    ("DL", "δl (°)", 1.0, "linear"),
)


def historiques(a: AnalyseLot, chemin: Path, formats: Sequence[str]) -> FigureLot:
    lot = a.lot
    panneaux = [p for p in _HISTORIQUES if p[0] in lot.valeurs]
    for nom in lot.axes_libres:
        echelle = "log" if lot[nom].min() > 0 and lot[nom].max() / lot[nom].min() > 50 else "linear"
        panneaux.append((nom, nom, 1.0, echelle))
    colonnes = 2
    rangees = -(-len(panneaux) // colonnes)
    fig = _figure(_LARGEUR, rangees * 4.4 * _CM + 0.4)
    axes = fig.subplots(rangees, colonnes, sharex=True, squeeze=False).ravel()
    evts = _evenements_medians(a)
    for ax, (nom, libelle, facteur, echelle) in zip(axes, panneaux):
        for i in range(lot.n_tirs):
            m = lot.tir == i
            ax.plot(lot["t"][m], lot[nom][m] * facteur, color=_GRIS, linewidth=0.4, alpha=0.5,
                    rasterized=True, zorder=1)
        grille, med, q05, q95 = _faisceau(a, nom, facteur)
        ax.fill_between(grille, q05, q95, color=_COULEURS[0], alpha=0.22, linewidth=0, zorder=2)
        ax.plot(grille, med, color="black", linewidth=1.1, zorder=3)
        ax.set_yscale(echelle)
        ax.set_ylabel(libelle)
        for k, (_nom_evt, t_evt) in enumerate(evts):
            ax.axvline(t_evt, color=_COULEURS[1 + k % 6], linestyle=":", linewidth=0.9, zorder=2.5)
        _graduer(ax)
    for ax in axes[len(panneaux):]:
        ax.set_visible(False)
    for ax in axes[max(0, len(panneaux) - colonnes):len(panneaux)]:
        ax.set_xlabel("Temps (s)")
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    poignees = [Line2D([], [], color=_GRIS, linewidth=0.8, label=f"tirs ({lot.n_tirs})"),
                Line2D([], [], color="black", linewidth=1.1, label="médiane"),
                Patch(color=_COULEURS[0], alpha=0.22, label="5 – 95 %")]
    poignees += [Line2D([], [], color=_COULEURS[1 + k % 6], linestyle=":", label=f"{n} ({_nombre(t, 1)} s)")
                 for k, (n, t) in enumerate(evts)]
    _legende_dessous(fig, poignees)
    fichiers = _ecrire(fig, chemin, formats)
    return FigureLot(chemin.name, fichiers,
                     f"Historiques des {lot.n_tirs} tirs du lot : chaque tir en gris, médiane en noir, "
                     "bande des quantiles 5 et 95 %, tracées tant que tous les tirs volent ; événements "
                     "à leur instant médian.")


def mach_altitude(a: AnalyseLot, chemin: Path, formats: Sequence[str]) -> FigureLot:
    from cfd_trajcast.core.conditions import pression_dynamique

    lot = a.lot
    fig = _figure(_LARGEUR * 0.8, 9.5 * _CM)
    ax = fig.add_subplot()
    bx, by = _bords(lot["mach"], 40), _bords(lot["altitude"], 40)
    _fond_impulsion(ax, bx, by, classes_impulsion(lot["mach"], lot["altitude"], lot["qbar"] * lot["dt"],
                                                  bx, by), 1e-3)
    _traces(ax, a, "mach", "altitude", 1e-3)
    # Iso-q̄ absolues : elles ne dépendent que de l'atmosphère, pas du lot.
    m = np.linspace(max(1e-3, float(bx[0])), float(bx[-1]), 200)
    h = np.linspace(float(by[0]), float(by[-1]), 200)
    mm, hh = np.meshgrid(m, h)
    q = pression_dynamique(mm.ravel(), hh.ravel()).reshape(mm.shape) * 1e-3
    q_lot = lot["qbar"][lot["qbar"] > 0] * 1e-3
    iso = [v for v in _ISO_Q_KPA if float(q_lot.min()) <= v <= float(q_lot.max())]
    if iso:
        lignes = ax.contour(mm, hh * 1e-3, q, levels=iso, colors="0.15", linewidths=0.6,
                            linestyles="--", zorder=3)
        ax.clabel(lignes, fmt=lambda v: f"{_nombre(v)} kPa", fontsize=6.5, inline_spacing=2)
    ax.set_xlim(float(bx[0]), float(bx[-1]))
    ax.set_ylim(float(by[0]) * 1e-3, float(by[-1]) * 1e-3)
    ax.set_xlabel("Mach")
    ax.set_ylabel("Altitude (km)")
    _graduer(ax)
    _legende_dessous(fig, _poignees_impulsion())
    fichiers = _ecrire(fig, chemin, formats)
    return FigureLot(chemin.name, fichiers,
                     f"Enveloppe de vol du lot ({lot.n_tirs} tirs, traits gris) dans le plan Mach – "
                     "altitude. Fond : cellules (40 × 40) rangées par impulsion aérodynamique q̄·dt "
                     "décroissante ; la teinte la plus foncée est le plus petit ensemble de cellules "
                     "qui porte 50 % de l'impulsion du lot, puis 90 et 99 %. Tiretés : iso-pression "
                     "dynamique, en valeur absolue (kPa).")


def incidence_mach(a: AnalyseLot, chemin: Path, formats: Sequence[str]) -> FigureLot:
    lot = a.lot
    phases = [i for i in range(len(lot.noms_phases)) if (lot.phase == i).any()]
    fig = _figure(_LARGEUR, 7.5 * _CM)
    axes = fig.subplots(1, len(phases), sharey=True, squeeze=False).ravel()
    bx, by = _bords(lot["mach"], 40), _bords(lot["alphat"], 30)
    poids = lot["qbar"] * lot["dt"]
    for ax, i in zip(axes, phases):
        m = lot.phase == i
        # Classes calculées sur tout le lot : une même teinte veut dire la même chose partout.
        classes = classes_impulsion(lot["mach"], lot["alphat"], np.where(m, poids, 0.0), bx, by)
        tout = classes_impulsion(lot["mach"], lot["alphat"], poids, bx, by)
        _fond_impulsion(ax, bx, by, np.where(classes >= 0, tout, -1))
        _traces(ax, a, "mach", "alphat", masque=m)
        part_t = float(lot["dt"][m].sum() / lot["dt"].sum())
        part_i = float(poids[m].sum() / poids.sum())
        ax.set_title(f"{lot.noms_phases[i]} : {_nombre(100 * part_t)} % du temps, "
                     f"{_nombre(100 * part_i)} % de l'impulsion", fontsize=8)
        ax.set_xlim(float(bx[0]), float(bx[-1]))
        ax.set_xlabel("Mach")
        _graduer(ax)
    axes[0].set_ylim(0.0, float(by[-1]))
    axes[0].set_ylabel("Incidence totale αt (°)")
    _legende_dessous(fig, _poignees_impulsion())
    fichiers = _ecrire(fig, chemin, formats)
    return FigureLot(chemin.name, fichiers,
                     "Incidence totale en fonction du Mach, un panneau par phase de vol (traits gris : "
                     "tirs). Fond : classes d'impulsion q̄·dt calculées sur tout le lot (50, 90, 99 %), "
                     "les mêmes dans chaque panneau. Les fortes incidences tombent dans les classes "
                     "claires : peu d'impulsion, donc peu d'effet d'une erreur de coefficient.")


def plan_alpha_beta(a: AnalyseLot, chemin: Path, formats: Sequence[str]) -> FigureLot:
    lot = a.lot
    fig = _figure(_LARGEUR * 0.75, 8.5 * _CM)
    ax = fig.add_subplot()
    nuage = ax.scatter(lot["alpha"], lot["beta"], c=lot["mach"], s=2.0, cmap="plasma", linewidths=0,
                       rasterized=True)
    fig.colorbar(nuage, ax=ax, label="Mach")
    rayon_max = float(lot["alphat"].max())
    theta = np.linspace(0, 2 * np.pi, 200)
    for r in (5.0, 10.0, 20.0, 30.0):
        if r <= rayon_max * 1.1:
            ax.plot(r * np.cos(theta), r * np.sin(theta), color="0.45", linestyle="--", linewidth=0.6)
            ax.annotate(f"{_nombre(r)}°", (r * np.cos(np.pi / 4), r * np.sin(np.pi / 4)), fontsize=6.5,
                        color="0.35", ha="left", va="bottom", xytext=(2, 2), textcoords="offset points")
    ax.axhline(0, color="0.7", linewidth=0.5)
    ax.axvline(0, color="0.7", linewidth=0.5)
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_xlabel("Incidence α (°)")
    ax.set_ylabel("Dérapage β (°)")
    _graduer(ax)
    fichiers = _ecrire(fig, chemin, formats)
    return FigureLot(chemin.name, fichiers,
                     "Nuage des instants dans le plan (α, β), couleur = Mach ; cercles tiretés : "
                     "iso-incidence totale, valeur en degrés (αt ≈ √(α² + β²) aux petits angles).")


def trim(a: AnalyseLot, chemin: Path, formats: Sequence[str]) -> FigureLot | None:
    if not a.trim:
        return None
    lot = a.lot
    fig = _figure(_LARGEUR, 7.0 * _CM)
    axes = fig.subplots(1, len(a.trim), squeeze=False).ravel()
    libelles = {"alpha": "α", "beta": "β", "DM": "δm", "DN": "δn"}
    for ax, aj in zip(axes, a.trim):
        x, y = lot[aj.x], lot[aj.y]
        ax.scatter(x, y, s=4.0, color=_COULEURS[0], alpha=0.6, linewidths=0, rasterized=True, zorder=2)
        xs = np.array([x.min(), x.max()])
        ax.plot(xs, aj.pente * xs + aj.ordonnee, color="black", linewidth=0.8, zorder=3)
        texte = (f"{libelles[aj.y]} = {_nombre(aj.pente, 3)} · {libelles[aj.x]}"
                 f" {'+' if aj.ordonnee >= 0 else _MOINS} {_nombre(abs(aj.ordonnee), 2)}°\n"
                 f"résidu rms {_nombre(aj.residu_rms, 2)}°, max {_nombre(aj.residu_max, 1)}°\n"
                 f"R² = {_nombre(aj.r2, 4)}")
        ax.text(0.03, 0.04, texte, transform=ax.transAxes, fontsize=7, va="bottom",
                bbox={"facecolor": "white", "edgecolor": "0.7", "linewidth": 0.5, "pad": 3})
        ax.set_xlabel(f"{libelles[aj.x]} (°)")
        ax.set_ylabel(f"{libelles[aj.y]} (°)")
        _graduer(ax)
    fichiers = _ecrire(fig, chemin, formats)
    return FigureLot(chemin.name, fichiers,
                     "Braquages en fonction de l'incidence : en vol trimé, le braquage compense "
                     "l'incidence et le nuage se réduit à une bande autour d'une droite.")


def temps_impulsion(a: AnalyseLot, chemin: Path, formats: Sequence[str]) -> FigureLot:
    t = a.tranches_alphat
    fig = _figure(_LARGEUR * 0.8, 7.0 * _CM)
    ax = fig.add_subplot()
    x = np.arange(len(t))
    largeur = 0.38
    plancher = 1e-5
    for decalage, colonne, couleur, nom in ((-largeur / 2, "part_temps", _COULEURS[0], "temps"),
                                             (largeur / 2, "part_impulsion", _COULEURS[3], "impulsion q̄·dt")):
        valeurs = np.maximum(t[colonne].to_numpy(dtype=float) * 100, plancher)
        barres = ax.bar(x + decalage, valeurs, largeur, color=couleur, label=nom)
        for b, v in zip(barres, t[colonne].to_numpy(dtype=float) * 100):
            texte = "0" if v == 0 else _nombre(v, max(1, int(-np.floor(np.log10(v))) + 1 if v < 1 else 1))
            ax.annotate(texte, (b.get_x() + b.get_width() / 2, b.get_height()), xytext=(0, 1.5),
                        textcoords="offset points", ha="center", va="bottom", fontsize=6)
    ax.set_yscale("log")
    ax.set_ylim(plancher * 0.8, 400.0)
    etiquettes = [f"{_nombre(b, 1 if b % 1 else 0)} – {_nombre(h, 1 if h % 1 else 0)}" if np.isfinite(h)
                  else f"> {_nombre(b)}" for b, h in zip(t["alphat_bas"], t["alphat_haut"])]
    ax.set_xticks(x, etiquettes)
    ax.set_xlabel("Tranche d'incidence totale αt (°)")
    ax.set_ylabel("Part du lot (%)")
    ax.legend(frameon=False, loc="upper right")
    fichiers = _ecrire(fig, chemin, formats)
    return FigureLot(chemin.name, fichiers,
                     "Part du temps de vol et de l'impulsion aérodynamique q̄·dt passée dans chaque "
                     "tranche d'incidence totale (échelle logarithmique) : une erreur de coefficient "
                     "pèse en proportion de l'impulsion, pas du temps.")


def acp(a: AnalyseLot, chemin: Path, formats: Sequence[str]) -> FigureLot:
    fig = _figure(_LARGEUR * 0.6, 6.5 * _CM)
    ax = fig.add_subplot()
    n = len(a.variance_acp)
    x = np.arange(1, n + 1)
    ax.bar(x, a.variance_acp * 100, color=_COULEURS[0], label="par composante")
    ax.plot(x, np.cumsum(a.variance_acp) * 100, color="black", marker="o", markersize=3, linewidth=1.0,
            label="cumulée")
    ax.axhline(95, color=_COULEURS[3], linestyle="--", linewidth=0.8)
    ax.annotate("95 %", (0.6, 95), va="bottom", ha="left", fontsize=7, color=_COULEURS[3])
    ax.set_xticks(x)
    ax.set_ylim(0, 105)
    ax.set_xlabel("Composante principale")
    ax.set_ylabel("Variance expliquée (%)")
    ax.legend(frameon=False, loc="center right")
    _graduer(ax, x=False)
    fichiers = _ecrire(fig, chemin, formats)
    return FigureLot(chemin.name, fichiers,
                     f"Analyse en composantes principales du nuage ({', '.join(a.variables_acp)}, centrées "
                     f"réduites, pondérées par le temps) : {a.dimension_acp} composante(s) portent 95 % "
                     "de la variance.")


#: (nom de fichier, fonction) dans l'ordre de numérotation.
def scenarios(a: AnalyseLot, chemin: Path, formats: Sequence[str]) -> FigureLot | None:
    lot = a.lot
    noms = lot.noms_scenarios
    if len(noms) < 2:
        return None
    from matplotlib.lines import Line2D

    fig = _figure(_LARGEUR, 7.5 * _CM)
    ax1, ax2 = fig.subplots(1, 2)
    scen_tir = lot.scenario_des_tirs()
    for i in range(lot.n_tirs):
        m = lot.tir == i
        couleur = _COULEURS[int(scen_tir[i]) % len(_COULEURS)]
        ax1.plot(lot["mach"][m], lot["altitude"][m] * 1e-3, color=couleur, lw=0.6, alpha=0.7)
        ax2.plot(lot["mach"][m], lot["alphat"][m], ".", color=couleur, ms=1.2, alpha=0.6,
                 rasterized=True)
    ax1.set_xlabel("Mach")
    ax1.set_ylabel("Altitude (km)")
    ax2.set_xlabel("Mach")
    ax2.set_ylabel("Incidence totale αt (°)")
    for ax in (ax1, ax2):
        _graduer(ax)
    parts: dict[str, float] = (
        {str(k): float(v) for k, v in zip(a.par_scenario["scenario"], a.par_scenario["part_impulsion"])}
        if len(a.par_scenario) else {}
    )
    poignees = [
        Line2D([], [], color=_COULEURS[k % len(_COULEURS)], lw=1.5,
               label=f"{nom} ({_nombre(100 * float(parts[nom]))} % de l'impulsion)" if nom in parts else nom)
        for k, nom in enumerate(noms)
    ]
    _legende_dessous(fig, poignees)
    fichiers = _ecrire(fig, chemin, formats)
    return FigureLot(chemin.name, fichiers,
                     f"Les {len(noms)} scénarios du lot : enveloppe Mach – altitude (un trait par tir) et "
                     "incidence totale en fonction du Mach, une couleur par scénario.")


FIGURES_LOT: tuple[tuple[str, Callable[[AnalyseLot, Path, Sequence[str]], FigureLot | None]], ...] = (
    ("01_historiques", historiques),
    ("02_mach_altitude", mach_altitude),
    ("03_incidence_mach", incidence_mach),
    ("04_plan_alpha_beta", plan_alpha_beta),
    ("05_trim", trim),
    ("06_temps_impulsion", temps_impulsion),
    ("07_acp", acp),
    ("08_scenarios", scenarios),
)


def tracer_figures_lot(a: AnalyseLot, dossier: str | Path,
                       formats: Sequence[str] = FORMATS_LOT) -> list[FigureLot]:
    """Écrit toutes les figures dans ``dossier`` ; une figure sans objet (pas de trim) est sautée."""
    cp = _cfd_plot()
    inconnus = [f for f in formats if f not in FORMATS_FIGURE]
    if inconnus or not formats:
        raise ErreurFigure(f"formats : parmi {', '.join(FORMATS_FIGURE)} (reçu : {', '.join(formats) or 'aucun'})")
    dossier = Path(dossier)
    ecrites = []
    with cp.style_context("paper"):
        for nom, fonction in FIGURES_LOT:
            figure = fonction(a, dossier / nom, formats)
            if figure is not None:
                ecrites.append(figure)
    return ecrites
