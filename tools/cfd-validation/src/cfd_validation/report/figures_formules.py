"""Figures du test des formules (cfd-plot, profil « paper », SVG par défaut).

- ``01_synthese`` : une barre par contrôle, groupés par famille — la part des
  points identiques bit pour bit, dans la tolérance, en échec ; à droite, le
  plus grand écart en ULP et la marge maximale. Toute la campagne d'un coup d'œil.
- ``02_marges`` : pour chaque contrôle qui n'est pas identique bit pour bit, la
  marge (écart / tolérance, axe linéaire dans [−1, 1] puis logarithmique) de
  chaque point contre la valeur attendue ; la bande bleue est l'acceptation.
  Un contrôle à l'identité bit pour bit n'a pas de marge finie (la tolérance
  est nulle) : il est tracé en **ULP signés** (0 : identique ; ±1, ±2… :
  flottants voisins ; 10¹⁵ : une autre valeur), sur le même genre d'axe.
- ``03_echec_<k>_<contrôle>`` : pour un contrôle en échec, sa marge contre
  chaque entrée variable, la plus liée à l'échec d'abord (V de Cramér au titre
  du panneau) — c'est là qu'on voit *où* la formule casse.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from cfd_validation.engine.formules import BilanControle, ResultatFormules
from cfd_validation.report.figures import (
    _CODE,
    BLEU,
    CIEL,
    COLONNES,
    PAGE,
    VERMILLON,
    _axe_marge,
    _enregistrer,
    _fichier,
    _grille,
    _legende_figure,
    _paginer,
    _points,
    _style,
    _suffixe,
)
from cfd_validation.report.figures_tables import FORMATS_TABLES

__all__ = ["tracer_figures_formules"]

#: Panneaux d'entrée par figure d'échec.
ENTREES_MAX = 9


def _ascii(nom: str) -> str:
    return unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()


def _tramer(ax: Any, n: int) -> None:
    """Au-delà de quelques milliers de marqueurs, le nuage en image : le SVG reste léger, axes et texte vectoriels."""
    if n > 1000:
        for coll in ax.collections:
            coll.set_rasterized(True)


def _ulp_signes(c: BilanControle) -> np.ndarray:
    d = c.resultats
    return np.asarray(np.sign(d["ecart"].to_numpy(dtype=float)) * d["ulp"].to_numpy(dtype=float), dtype=float)


def _axe_ulp(ax: Any, ulp: np.ndarray) -> None:
    """Axe y symlog en ULP signés : linéaire dans [−1, 1], une graduation par puissance de dix choisie."""
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

    ax.set_yscale("symlog", linthresh=1.0, linscale=0.6)
    finis = np.abs(ulp[np.isfinite(ulp)])
    haut = max(2.0, float(finis.max()) * 3.0) if finis.size else 2.0
    ax.set_ylim(-haut, haut)
    decade_max = max(1, math.ceil(math.log10(haut)))
    pas = max(1, math.ceil(decade_max / 4))
    decades = [10.0**e for e in range(pas, decade_max + 1, pas) if 10.0**e <= haut]
    ax.yaxis.set_major_locator(FixedLocator([-d for d in reversed(decades)] + [0.0] + decades))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(
        lambda v, _p: "0" if v == 0 else ("−" if v < 0 else "") + f"$10^{{{round(math.log10(abs(v)))}}}$"))
    ax.axhline(0.0, color="0.3", lw=0.5, zorder=1)


def _ordonnee(ax: Any, c: BilanControle) -> tuple[np.ndarray, str]:
    """Marge (tolérance non nulle), sinon ULP signés ; prépare l'axe, rend (valeurs, libellé)."""
    if c.tolerance.exacte:
        u = _ulp_signes(c)
        _axe_ulp(ax, u)
        return u, "Écart (ULP signés)"
    marges = c.resultats["marge"].to_numpy(dtype=float)
    _axe_marge(ax, marges)
    return marges, "Marge = Δ / tolérance"


def _ulp_texte(x: float) -> str:
    return f"{x:.0f}" if x < 1e6 else f"{x:.2g}".replace("e+", "e")


def _codes(c: BilanControle) -> np.ndarray:
    return np.array([_CODE[s] for s in c.resultats["statut"]], dtype=np.int64)


def figure_synthese(res: ResultatFormules, chemin: Path, formats: Sequence[str]) -> list[Path]:
    from matplotlib.patches import Patch

    controles = list(res.controles)
    rangs: list[tuple[str, BilanControle | None]] = []
    for famille in res.familles:
        rangs.append((famille.capitalize(), None))
        rangs += [(c.nom, c) for c in controles if c.famille == famille]
    with _style() as cp:
        hauteur = 0.24 * len(rangs) + 1.1
        fig, ax = cp.new_figure(figsize=(PAGE, hauteur), layout="constrained")
        y = np.arange(len(rangs))[::-1]
        for yi, (nom, c) in zip(y, rangs):
            if c is None:
                ax.text(-0.02, yi, nom, transform=ax.get_yaxis_transform(), ha="right", va="center",
                        fontsize=7.5, fontweight="bold")
                continue
            n = max(c.n_points, 1)
            gauche = 0.0
            for part, couleur in ((c.n_identiques / n, BLEU), (c.n_toleres / n, CIEL), (c.n_echecs / n, VERMILLON)):
                if part > 0:
                    ax.barh(yi, part, left=gauche, height=0.62, color=couleur, lw=0)
                gauche += part
            ulp = _ulp_texte(c.max_ulp)
            texte = f"{ulp} ULP" + ("" if c.tolerance.exacte or c.conforme else f" · marge {c.max_marge:.3g}")
            if not c.conforme:
                texte = f"{c.n_echecs}/{c.n_points} en échec · " + texte
            ax.text(1.02, yi, texte, transform=ax.get_yaxis_transform(), va="center", fontsize=6.5,
                    color=VERMILLON if not c.conforme else "0.3")
        ax.set_yticks(y, [nom if c is not None else "" for nom, c in rangs], fontsize=7)
        ax.set_xlim(0, 1)
        ax.set_ylim(-0.6, len(rangs) - 0.4)
        ax.xaxis.set_major_formatter(lambda v, _p: f"{v:.0%}".replace("%", " %"))
        ax.tick_params(axis="y", length=0)
        ax.set_xlabel("Part des points")
        cp.set_title(ax, f"{res.identifiant} — Formules et symétries", fontsize=9.5, color="black")
        cp.set_subtitle(ax, f"{len(res.points)} points ; à droite, le plus grand écart en ULP",
                        fontsize=7.5, fontweight="normal", color="0.45")
        poignees = [Patch(color=BLEU, label="Identique bit pour bit"), Patch(color=CIEL, label="Dans la tolérance"),
                    Patch(color=VERMILLON, label="En échec")]
        try:
            fig.legend(handles=poignees, loc="outside lower center", ncol=3, frameon=False)
        except ValueError:
            fig.legend(handles=poignees, loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=3, frameon=False)
        return _enregistrer(fig, chemin, formats)


def figure_marges(res: ResultatFormules, chemin: Path, formats: Sequence[str]) -> list[Path]:
    a_montrer = [c for c in res.controles if c.n_identiques < c.n_points]
    if not a_montrer:
        return []
    pages = _paginer(a_montrer)
    fichiers: list[Path] = []
    for p, page in enumerate(pages):
        with _style() as cp:
            fig, axes = _grille(cp, len(page))
            for ax, c in zip(axes, page):
                y, libelle = _ordonnee(ax, c)
                _points(ax, c.resultats["valeur_ATTENDUE"].to_numpy(dtype=float), y, _codes(c), legende=True)
                _tramer(ax, len(y))
                cp.set_title(ax, c.nom, fontsize=8.5)
                cp.set_subtitle(ax, f"{c.relation}  —  {c.tolerance.decrire()}", fontsize=6.0, color="0.45")
                ax.set_xlabel(f"{c.sortie} attendu")
                ax.set_ylabel(libelle)
            _legende_figure(fig, axes)
            cp.set_suptitle(fig, f"{res.identifiant} — Écart de chaque point : marge (bande : accepté) ou ULP si bit pour bit",
                            fontsize=9.5)
            fichiers += _enregistrer(fig, chemin.with_name(chemin.name + _suffixe(p, len(pages))), formats)
    return fichiers


def figure_echec(res: ResultatFormules, c: BilanControle, chemin: Path, formats: Sequence[str]) -> list[Path]:
    """La marge d'un contrôle en échec contre chaque entrée variable, la plus liée d'abord."""
    pts = c.resultats
    variables = [n for n in res.points.columns if n in pts.columns and pts[n].nunique() > 1]
    v_par_entree = {d.entree: d.v for d in c.dependances}
    ordre = sorted(variables, key=lambda n: -v_par_entree.get(n, 0.0))[:ENTREES_MAX]
    if not ordre:
        return []
    codes = _codes(c)
    with _style() as cp:
        fig, axes = _grille(cp, len(ordre))
        for i, (ax, nom) in enumerate(zip(axes, ordre)):
            y, libelle = _ordonnee(ax, c)
            _points(ax, pts[nom].to_numpy(dtype=float), y, codes, legende=True)
            _tramer(ax, len(y))
            v = v_par_entree.get(nom)
            cp.set_title(ax, nom, fontsize=8.5, color=VERMILLON if v is not None else "black")
            if v is not None:
                cp.set_subtitle(ax, f"échecs liés : V = {v:.2f}", fontsize=6.5, color=VERMILLON)
            ax.set_xlabel(nom)
            if i % COLONNES == 0:
                ax.set_ylabel(libelle)
        _legende_figure(fig, axes)
        cp.set_suptitle(fig, f"{c.nom} : {c.relation} — {c.n_echecs}/{c.n_points} en échec, selon chaque entrée",
                        fontsize=9.5)
        return _enregistrer(fig, chemin, formats)


def tracer_figures_formules(res: ResultatFormules, dossier: Path, *, formats: Sequence[str] = FORMATS_TABLES) -> list[Path]:
    """Toutes les figures sous ``dossier`` ; lève ``FiguresIndisponibles`` sans cfd-plot."""
    dossier.mkdir(parents=True, exist_ok=True)
    fichiers = figure_synthese(res, dossier / "01_synthese", formats)
    fichiers += figure_marges(res, dossier / "02_marges", formats)
    for k, c in enumerate(res.controles, start=1):
        if not c.conforme:
            fichiers += figure_echec(res, c, dossier / f"03_echec_{k:02d}_{_fichier(_ascii(c.nom))}", formats)
    return fichiers

