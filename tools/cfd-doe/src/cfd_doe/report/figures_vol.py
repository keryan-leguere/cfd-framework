"""Figures de ``cfd-doe vol`` : ce que coûte chaque description du domaine, et ce qu'elle couvre.

* ``01_noeuds`` : nœuds à calculer par description (pavé, bandes, cellules, HDR), échelle log ;
* ``02_couverture`` : couverture de tirs tenus à l'écart contre le nombre de tirs appris,
  et nœuds correspondants — tant que la courbe monte, le lot est trop petit ;
* ``03_occupation`` : une vignette par cellule de Mach (les plus lourdes d'abord), plan des deux
  axes suivants, la grille de table en fond : cellules visitées teintées par leur part du poids
  (projetées sur les autres axes), instants du lot en gris, nœuds du domaine en points.

Tracées par ``cfd-plot`` (profil « paper ») ; sans lui, :class:`FiguresIndisponibles`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from cfd_doe.data.format import formater_nombre
from cfd_doe.engine.couverture import points_du_lot
from cfd_doe.engine.domaine_vol import DomaineVol
from cfd_doe.report.figures import (
    BLEU,
    ORANGE,
    PAGE,
    VERMILLON,
    VERT,
    FiguresIndisponibles,
    _enregistrer,
    _n,
    _style,
    _titre,
    _virgule,
)

__all__ = ["FORMATS_VOL", "FiguresIndisponibles", "tracer_figures_vol"]

FORMATS_VOL = ("svg", "pdf")
#: Vignettes de la figure d'occupation : au plus autant de cellules de Mach.
VIGNETTES_MAX = 12

_POIDS = {"temps": "du temps", "impulsion": "de l'impulsion q̄·dt", "uniforme": "des instants"}
_SYMBOLES = {
    "alpha": "α",
    "beta": "β",
    "alphat": "αt",
    "phia": "φa",
    "mach": "Mach",
    "DL": "δl",
    "DM": "δm",
    "DN": "δn",
    "altitude": "altitude",
}


def _symbole(axe: str) -> str:
    return _SYMBOLES.get(axe, axe)


def _unite(axe: str) -> str:
    if axe in {"alpha", "beta", "alphat", "phia", "DL", "DM", "DN"}:
        return " (°)"
    return " (m)" if axe == "altitude" else ""


def _pc(x: float) -> str:
    v = 100 * x
    return f"{formater_nombre(v, 1 if v >= 10 else 2 if v >= 0.1 else 3)} %"


def figure_noeuds(d: DomaineVol, chemin: Path, formats: Sequence[str]) -> Path:
    with _style() as cp:
        lignes = d.comparaison
        fig, ax = cp.new_figure(figsize=(PAGE, 0.42 * len(lignes) + 1.3))
        y = np.arange(len(lignes))[::-1]
        couleurs = [
            "0.6"
            if c.methode.startswith(("pavé", "pavés"))
            else BLEU
            if c.methode.startswith("cellules")
            else ORANGE
            for c in lignes
        ]
        n = np.array([c.noeuds for c in lignes], dtype=float)
        ax.barh(y, n, color=couleurs, height=0.62, zorder=2)
        ax.set_xscale("log")
        ax.set_yticks(y)
        ax.set_yticklabels([c.methode for c in lignes])
        ax.set_xlim(max(1.0, n.min() / 3), n.max() * 12)
        for yi, c in zip(y, lignes):
            ax.text(
                c.noeuds * 1.15,
                yi,
                f"{_n(c.noeuds)}  ({_pc(c.part_pave)})",
                va="center",
                fontsize=8,
                color="0.2",
            )
        ax.set_xlabel("nœuds à calculer (échelle logarithmique)")
        ax.grid(axis="x", which="major", color="0.88", zorder=0)
        ax.grid(axis="y", visible=False)
        _titre(
            ax,
            "Nœuds à calculer selon la description du domaine",
            f"{d.lot.n_tirs} tirs, grille {' × '.join(str(v.size) for v in d.grille.niveaux)} "
            f"({' × '.join(_symbole(a) for a in d.grille.axes)})\n"
            f"gris : pavés ; bleu : cellules visitées ; orange : part {_POIDS[d.vol.poids]} (HDR)",
        )
        return _enregistrer(fig, chemin, formats)


def figure_couverture(d: DomaineVol, chemin: Path, formats: Sequence[str]) -> Path:
    with _style() as cp:
        g = d.generalisation
        fig, (ax, ax2) = cp.new_figure(1, 2, figsize=(PAGE, 2.9))
        x = np.array([p.n_appris for p in g])
        for valeur, nom, couleur, marque in (
            ([p.instants for p in g], "instants", BLEU, "o"),
            ([p.temps for p in g], "temps", VERT, "s"),
            ([p.impulsion for p in g], "impulsion q̄·dt", ORANGE, "^"),
        ):
            ax.plot(x, 100 * np.array(valeur), marker=marque, color=couleur, label=nom, ms=4)
        ax.fill_between(
            x,
            100 * np.array([p.instants_min for p in g]),
            100 * np.array([p.instants for p in g]),
            color=BLEU,
            alpha=0.15,
            linewidth=0,
            label="pire tirage (instants)",
        )
        ax.axhline(100, color="0.5", lw=0.8, ls=":")
        ax.set_xlabel("tirs appris")
        ax.set_ylabel("part couverte (%)")
        ax.legend(loc="lower right", frameon=False)
        _virgule(ax)
        _titre(
            ax,
            "Couverture de tirs non vus",
            f"{g[0].n_test} tirs tenus à l'écart, {d.vol.validation.tirages} tirages",
        )
        ax2.plot(x, [p.noeuds for p in g], marker="o", color=BLEU, ms=4)
        ax2.axhline(
            len(d.noeuds),
            color=VERMILLON,
            lw=0.9,
            ls="--",
            label=f"lot entier ({d.lot.n_tirs} tirs)",
        )
        ax2.set_xlabel("tirs appris")
        ax2.set_ylabel("nœuds du domaine")
        ax2.set_ylim(bottom=0)
        ax2.legend(loc="lower right", frameon=False)
        _virgule(ax2)
        _titre(ax2, "Nœuds du domaine appris", "moyenne des tirages")
        return _enregistrer(fig, chemin, formats)


def _axes_plan(d: DomaineVol) -> tuple[int, int, int] | None:
    """(axe des vignettes, x, y) : Mach si présent, puis α, β de préférence."""
    axes = d.grille.axes
    if len(axes) < 3:
        return None
    vignette = axes.index("mach") if "mach" in axes else 0
    reste = [i for i in range(len(axes)) if i != vignette]
    preferes = [axes.index(a) for a in ("alpha", "beta") if a in axes]
    ordre = preferes + [i for i in reste if i not in preferes]
    return vignette, ordre[0], ordre[1]


def figure_occupation(d: DomaineVol, chemin: Path, formats: Sequence[str]) -> Path | None:
    choix = _axes_plan(d)
    if choix is None:
        return None
    kv, kx, ky = choix
    g, occ = d.grille, d.occupation
    w = occ.poids[d.vol.poids]
    total = float(w.sum()) or 1.0
    # poids par cellule de Mach, puis les plus lourdes (rangées par Mach croissant)
    par_v = np.bincount(occ.cellules[:, kv], weights=w, minlength=g.forme_cellules[kv])
    retenues = np.sort(np.argsort(par_v)[::-1][: min(VIGNETTES_MAX, int((par_v > 0).sum()))])
    n = len(retenues)
    colonnes = min(4, n)
    rangees = math.ceil(n / colonnes)
    points = points_du_lot(d.lot, g)
    idx, _ = g.localiser(points)
    nx, ny = g.niveaux[kx], g.niveaux[ky]
    import matplotlib as mpl
    from matplotlib.colors import LogNorm
    from matplotlib.patches import Rectangle

    parts = []
    for iv in retenues:
        sel = occ.cellules[:, kv] == iv
        cle = occ.cellules[sel][:, [kx, ky]]
        cumul: dict[tuple[int, int], float] = {}
        for (a, b), p in zip(map(tuple, cle), w[sel]):
            cumul[(a, b)] = cumul.get((a, b), 0.0) + float(p)
        parts.append({k: v / total for k, v in cumul.items()})
    positives = [v for p in parts for v in p.values() if v > 0]
    plancher = max(min(positives), 1e-6)
    norme = LogNorm(vmin=plancher, vmax=max(positives))
    carte = mpl.colormaps["Blues"]

    with _style() as cp:
        largeur = PAGE
        fig, axes = cp.new_figure(
            rangees,
            colonnes,
            figsize=(largeur, 1.95 * rangees + 1.2),
            sharex=True,
            sharey=True,
            squeeze=False,
        )
        for k, iv in enumerate(retenues):
            ax = axes.flat[k]
            for (a, b), part in parts[k].items():
                ax.add_patch(
                    Rectangle(
                        (nx[a], ny[b]),
                        nx[a + 1] - nx[a],
                        ny[b + 1] - ny[b],
                        facecolor=carte(norme(max(part, plancher))),
                        edgecolor="0.55",
                        linewidth=0.4,
                        zorder=1,
                    )
                )
            dans = idx[:, kv] == iv
            ax.scatter(
                points[dans, kx],
                points[dans, ky],
                s=1.2,
                color="0.25",
                alpha=0.35,
                linewidths=0,
                zorder=3,
                rasterized=True,
            )
            nd = d.noeuds[(d.noeuds[:, kv] == iv) | (d.noeuds[:, kv] == iv + 1)]
            proj = np.unique(nd[:, [kx, ky]], axis=0)
            ax.scatter(nx[proj[:, 0]], ny[proj[:, 1]], s=4, color=VERMILLON, linewidths=0, zorder=4)
            bas, haut = g.niveaux[kv][iv], g.niveaux[kv][iv + 1]
            ax.set_title(
                f"{_symbole(g.axes[kv])} {formater_nombre(bas, 3)} – "
                f"{formater_nombre(haut, 3)} · {_pc(float(par_v[iv]) / total)}",
                fontsize=8,
                loc="left",
            )
            for v in nx:
                ax.axvline(v, color="0.9", lw=0.4, zorder=0)
            for v in ny:
                ax.axhline(v, color="0.9", lw=0.4, zorder=0)
            _virgule(ax)
        for ax in axes.flat[n:]:
            ax.set_visible(False)
        # cadre commun : l'étendue visitée, une cellule de garde
        vis = occ.cellules[np.isin(occ.cellules[:, kv], retenues)]
        ix0, ix1 = int(vis[:, kx].min()), int(vis[:, kx].max())
        iy0, iy1 = int(vis[:, ky].min()), int(vis[:, ky].max())
        x0, x1 = nx[max(ix0 - 1, 0)], nx[min(ix1 + 2, nx.size - 1)]
        y0, y1 = ny[max(iy0 - 1, 0)], ny[min(iy1 + 2, ny.size - 1)]
        axes.flat[0].set_xlim(x0, x1)
        axes.flat[0].set_ylim(y0, y1)
        for ax in axes[-1]:
            ax.set_xlabel(_symbole(g.axes[kx]) + _unite(g.axes[kx]))
        for ax in axes[:, 0]:
            ax.set_ylabel(_symbole(g.axes[ky]) + _unite(g.axes[ky]))
        autres = [a for i, a in enumerate(g.axes) if i not in (kv, kx, ky)]
        sm = mpl.cm.ScalarMappable(norm=norme, cmap=carte)
        barre = fig.colorbar(sm, ax=axes, shrink=0.6, pad=0.02)
        barre.set_label(f"part {_POIDS[d.vol.poids]} (cellule)")
        projection = f"projetées sur {', '.join(_symbole(a) for a in autres)} ; " if autres else ""
        fig.suptitle(
            f"Cellules visitées par cellule de {_symbole(g.axes[kv])}, plan "
            f"({_symbole(g.axes[kx])}, {_symbole(g.axes[ky])})\n"
            f"{n} cellules de {_symbole(g.axes[kv])} les plus lourdes ; {projection}"
            "gris : instants du lot ; vermillon : nœuds du domaine",
            x=0.02,
            ha="left",
            fontsize=9,
            linespacing=1.5,
        )
        return _enregistrer(fig, chemin, formats)


def tracer_figures_vol(
    d: DomaineVol, dossier: str | Path, formats: Sequence[str] = FORMATS_VOL
) -> list[Path]:
    """Les figures du domaine de vol ; renvoie le premier fichier de chacune."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    ecrits = [figure_noeuds(d, dossier / "01_noeuds", formats)]
    if d.generalisation:
        ecrits.append(figure_couverture(d, dossier / "02_couverture", formats))
    occupation = figure_occupation(d, dossier / "03_occupation", formats)
    if occupation is not None:
        ecrits.append(occupation)
    return ecrits
