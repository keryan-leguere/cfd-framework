"""Figures de ``cfd-doe vol`` : ce que coûte chaque description du domaine, et ce qu'elle couvre.

* ``01_noeuds`` : nœuds à calculer par description (pavé, bandes, cellules, HDR), échelle log ;
* ``02_couverture`` : couverture de tirs tenus à l'écart contre le nombre de tirs appris,
  et nœuds correspondants — tant que la courbe monte, le lot est trop petit ;
* ``03_occupation`` : une vignette par cellule de Mach (les plus lourdes d'abord), plan des deux
  axes suivants, la grille de table en fond : cellules visitées teintées par leur part du poids
  (projetées sur les autres axes), instants du lot en gris, nœuds du domaine en points ;
* ``04_marges`` : nœuds contre couverture de tirs non vus, une marge candidate par point ;
* ``05_hors_domaine`` : αt contre Mach, le lot en gris, les instants manqués nommés en couleur ;
* ``06_masque`` : nœuds du masque projetés sur (Mach, premier angle), par niveau de fidélité ;
* ``07_scenarios`` : chaque scénario tenu à l'écart — part de ses instants que le domaine des
  autres couvre, et nœuds qu'il est seul à demander.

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
            if c.methode.startswith(("pavé", "pavés", "sous-domaines"))
            else BLEU
            if c.methode.startswith("cellules")
            else VERT
            if c.methode.startswith("niveau")
            else VERMILLON
            if c.methode.startswith("masque")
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
            f"gris : pavés, sous-domaines ; bleu : cellules visitées\norange : part {_POIDS[d.vol.poids]} (HDR)"
            + (" ; vert : niveaux ; vermillon : masque" if d.masque is not None else ""),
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


def figure_marges(d: DomaineVol, chemin: Path, formats: Sequence[str]) -> Path | None:
    choix = [m for m in d.marges if m.point is not None]
    if not choix:
        return None
    marques = ["o", "s", "^", "D", "v", "P"]
    with _style() as cp:
        fig, ax = cp.new_figure(figsize=(PAGE, 3.0))
        for k, m in enumerate(choix):
            assert m.point is not None
            couleur = VERMILLON if m.retenue else BLEU
            ax.plot(
                [m.noeuds, m.noeuds],
                [100 * m.point.instants_min, 100 * m.point.instants],
                color=couleur,
                lw=1.0,
                alpha=0.6,
                zorder=2,
            )
            ax.plot(
                m.noeuds,
                100 * m.point.instants,
                marques[k % len(marques)],
                color=couleur,
                ms=5.5,
                zorder=3,
                label=m.nom + (" (retenue)" if m.retenue else ""),
            )
        ax.set_xscale("log")
        ax.set_xlabel("nœuds du domaine (lot entier, échelle logarithmique)")
        ax.set_ylabel("instants couverts (%)")
        xs = [m.noeuds for m in choix]
        ax.set_xlim(min(xs) / 1.3, max(xs) * 1.3)
        ax.legend(loc="lower right", frameon=False)
        _virgule(ax)
        p0 = choix[0].point
        assert p0 is not None
        _titre(
            ax,
            "Choix de la marge : ce qu'elle coûte, ce qu'elle couvre",
            f"instants de {p0.n_test} tirs non vus couverts par le domaine appris sur "
            f"{p0.n_appris} ({d.vol.validation.tirages} tirages)\npoint : moyenne ; trait : "
            "jusqu'au pire tirage",
        )
        return _enregistrer(fig, chemin, formats)


def figure_hors_domaine(d: DomaineVol, chemin: Path, formats: Sequence[str]) -> Path:
    with _style() as cp:
        fig, ax = cp.new_figure(figsize=(PAGE, 3.2))
        brut = d.lot_brut
        ax.plot(brut["mach"], brut["alphat"], ".", color="0.75", ms=1.5, label="lot", zorder=1)
        n_lot = int((~d.couverture_lot.couvert).sum())
        if n_lot:
            m = ~d.couverture_lot.couvert
            ax.plot(
                d.lot["mach"][m],
                d.lot["alphat"][m],
                "x",
                color="k",
                ms=4,
                label=f"lot, hors domaine ({n_lot})",
                zorder=4,
            )
        if d.couverture_test is not None and d.lot_test is not None:
            m = ~d.couverture_test.couvert
            if m.any():
                ax.plot(
                    d.lot_test["mach"][m],
                    d.lot_test["alphat"][m],
                    "o",
                    mfc="none",
                    color=VERMILLON,
                    ms=4,
                    label=f"tirs non vus, manqués ({int(m.sum())})",
                    zorder=3,
                )
        if d.repli is not None and d.repli.hors_etude is not None:
            he = d.repli.hors_etude
            ax.plot(
                he["mach"],
                he["alphat"],
                "s",
                color=ORANGE,
                ms=3.5,
                label=f"hors de l'étude ({he.n_instants})",
                zorder=4,
            )
        ax.set_xlabel("Mach")
        ax.set_ylabel("αt (°)")
        ax.set_ylim(bottom=0)
        ax.legend(loc="upper right", frameon=False, markerscale=1.5)
        _virgule(ax)
        _titre(
            ax,
            "Instants que le domaine ne couvre pas",
            "gris : tout le lot ; noir : instants du lot hors domaine ; vermillon : instants de "
            "tirs tenus à l'écart (dernier tirage)\nque le domaine appris sans eux ne couvre pas",
        )
        return _enregistrer(fig, chemin, formats)


def figure_masque(d: DomaineVol, chemin: Path, formats: Sequence[str]) -> Path | None:
    if d.masque is None or d.repli is None:
        return None
    angle = next((a for a in ("alpha", "alphat") if a in d.masque), None)
    if angle is None or "mach" not in d.masque:
        return None
    with _style() as cp:
        fig, ax = cp.new_figure(figsize=(PAGE, 3.4))
        ax.plot(
            d.lot["mach"], d.lot[angle], ".", color="0.75", ms=1.5, zorder=1, label="lot replié"
        )
        ordre = [nom for nom, _ in d.vol.fidelite] or ["masque"]
        niveaux = d.niveau if d.niveau is not None else np.array(["masque"] * len(d.masque["mach"]))
        couleurs = [VERMILLON, BLEU, VERT, ORANGE]
        paires = np.stack([d.masque["mach"], d.masque[angle]], axis=1)
        for k, nom in reversed(list(enumerate(ordre))):
            garde = np.isin(niveaux, ordre[: k + 1])
            uniques, compte = np.unique(np.round(paires[garde], 9), axis=0, return_counts=True)
            if not len(uniques):
                continue
            ax.scatter(
                uniques[:, 0],
                uniques[:, 1],
                s=6 + 30 * np.sqrt(compte / compte.max()),
                color=couleurs[k % len(couleurs)],
                alpha=0.9,
                linewidths=0,
                zorder=10 - k,
                label=f"{nom} : {_n(int(garde.sum()))} nœuds",
            )
        ax.set_xlabel("Mach")
        ax.set_ylabel(_symbole(angle) + " (°)")
        ax.legend(loc="upper right", frameon=False, markerscale=1.2)
        _virgule(ax)
        _titre(
            ax,
            f"Nœuds du masque projetés sur (Mach, {_symbole(angle)})",
            "taille : nombre de nœuds derrière la projection (autres angles, braquages, "
            "paramètres croisés)\nles niveaux larges contiennent les étroits",
        )
        return _enregistrer(fig, chemin, formats)


def figure_scenarios(d: DomaineVol, chemin: Path, formats: Sequence[str]) -> Path | None:
    lignes = [sc for sc in d.scenarios if sc.couverture is not None]
    if not lignes:
        return None
    from matplotlib.ticker import FuncFormatter

    noms = [sc.nom for sc in lignes]
    y = np.arange(len(lignes))[::-1]
    inst = [100 * sc.couverture.instants for sc in lignes]  # type: ignore[union-attr]
    imp = [100 * sc.couverture.impulsion for sc in lignes]  # type: ignore[union-attr]
    propres = [max(sc.noeuds_propres, 0) for sc in lignes]
    with _style() as cp:
        fig, (ax1, ax2) = cp.new_figure(
            figsize=(PAGE, 1.3 + 0.38 * len(lignes)),
            ncols=2,
            sharey=True,
            gridspec_kw={"width_ratios": [3, 2]},
        )
        h = 0.38
        ax1.barh(y + h / 2, inst, h, color=BLEU, label="instants")
        ax1.barh(y - h / 2, imp, h, color=ORANGE, label="impulsion q̄·dt")
        for yy, a, b in zip(y, inst, imp):
            ax1.text(a, yy + h / 2, f" {_pc(a / 100)}", va="center", fontsize=6.5)
            ax1.text(b, yy - h / 2, f" {_pc(b / 100)}", va="center", fontsize=6.5)
        bas = min(90.0, math.floor(min([*inst, *imp]) / 5) * 5)
        ax1.set_xlim(bas, 101.6)
        ax1.axvline(100, color="0.5", lw=0.6, ls=":")
        ax1.set_xlabel("couvert (%)")
        ax1.set_yticks(y)
        ax1.set_yticklabels(noms)
        ax1.set_ylim(-0.7, len(lignes) - 0.3)
        ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=2, frameon=False)
        ax2.barh(y, propres, 0.6, color=VERMILLON)
        for yy, n in zip(y, propres):
            ax2.text(n, yy, f" {_n(n)}", va="center", fontsize=6.5)
        ax2.set_xlabel("nœuds")
        ax2.set_xlim(0, max([*propres, 1]) * 1.3)
        virgule = FuncFormatter(lambda x, _: f"{x:g}".replace(".", ","))
        ax1.xaxis.set_major_formatter(virgule)
        ax2.xaxis.set_major_formatter(FuncFormatter(lambda x, _: _n(round(x))))
        ax1.tick_params(axis="y", which="minor", left=False)
        _titre(ax1, "Couverture par les autres scénarios", "chaque scénario tenu à l'écart")
        _titre(ax2, "Nœuds en propre", "domaine du lot moins celui des autres")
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
    for nom, fonction in (
        ("03_occupation", figure_occupation),
        ("04_marges", figure_marges),
        ("05_hors_domaine", figure_hors_domaine),
        ("06_masque", figure_masque),
        ("07_scenarios", figure_scenarios),
    ):
        ecrit = fonction(d, dossier / nom, formats)
        if ecrit is not None:
            ecrits.append(ecrit)
    return ecrits
