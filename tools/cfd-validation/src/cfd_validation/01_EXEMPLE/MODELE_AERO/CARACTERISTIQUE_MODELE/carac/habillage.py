"""Crochets ``on_before_save`` de batch_plot / batch_carto : ce que les figures ajoutent aux courbes.

Tous sont des dataclasses figées de niveau module, donc picklables : ``batch_plot``
garde son pool de processus (``n_jobs``) — un lambda l'en priverait.

- ``Domaines`` : les régimes du modèle (``idomai``) en bandes derrière une courbe en Mach ;
- ``Butees`` : les butées de gouverne, et la zone au-delà hachurée ;
- ``Reperes`` : droites de référence (zéro, valeurs admissibles, nz = 1 en abscisse) ;
- ``Encart`` : la silhouette de la fusée, en haut à droite, avec CDG et foyer ;
- ``IsoCarte`` : une iso-ligne remarquable sur une carte (nz admissible…).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

#: Gris des zones « hors domaine ».
GRIS_HORS = "#9AA0A6"


def _filtrer(df: Any, context: Any, colonnes_ignorees: tuple[str, ...] = ()) -> Any:
    """Les lignes de ``df`` du point de vol et des balayages figés de la figure (égalité stricte)."""
    sous = df
    for cle, valeur in {**context.flight_point, **context.fixed_sweeps}.items():
        if cle in sous.columns and cle not in colonnes_ignorees:
            sous = sous[sous[cle] == valeur]
    return sous


@dataclass(frozen=True)
class Domaines:
    """Bandes ``plot_domains`` sur toute figure dont l'abscisse est ``colonne`` (le Mach).

    ``machs``/``idomai`` : le balayage de référence (``Aero.domaine_mach``) ;
    ``noms`` : ``idomai → nom`` du modèle ; ceux de ``hors`` (hors domaine) en gris hachuré.
    """

    machs: tuple[float, ...]
    idomai: tuple[int, ...]
    noms: tuple[tuple[int, str], ...]
    colonne: str = "mach"
    hors: tuple[int, ...] = (0,)

    def teintes(self) -> dict[int, str]:
        """``{idomai: couleur}`` des domaines valides, dans l'ordre des numéros : celles des bandes et de la planche A.

        Par rang et non par numéro : la première couleur de la palette est le noir, et un domaine 0
        valide serait gris comme une zone hors domaine.
        """
        from cfd_plot import palette_colors
        from cfd_plot.palettes import DEFAULT_PALETTE

        valides = sorted({n for n, _ in self.noms} - set(self.hors))
        couleurs = palette_colors(DEFAULT_PALETTE, n=8)[1:]
        return {n: couleurs[k % len(couleurs)] for k, n in enumerate(valides)}

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        if context.sweep_key != self.colonne or context.carto_sweep_key is not None:
            return
        from cfd_plot import Domain, plot_domains

        teintes = self.teintes()

        domaines: dict[int, Any] = {}
        for valeur, nom in self.noms:
            if valeur in self.hors:
                domaines[valeur] = Domain(name=nom, color=GRIS_HORS, hatch="////", alpha=0.18)
            else:
                domaines[valeur] = Domain(name=nom, color=teintes[valeur])
        ax.set_xlim(*ax.get_xlim())
        # sur un zoom, les seuls domaines visibles : le nom d'un autre s'écrirait hors du cadre
        machs, numeros = np.asarray(self.machs), np.asarray(self.idomai)
        vus = (machs >= min(ax.get_xlim())) & (machs <= max(ax.get_xlim()))
        if vus.sum() >= 2:
            machs, numeros = machs[vus], numeros[vus]
        plot_domains(ax, machs, numeros, domains=domaines,
                     extend="axes", label_kwargs={"fontsize": 7.5})


@dataclass(frozen=True)
class Butees:
    """Butée de gouverne ``± butee`` : droites et zone au-delà hachurée.

    Horizontales sur les figures dont la grandeur est dans ``y_keys``, verticales sur
    celles dont l'abscisse est dans ``x_keys``.
    """

    butee: float
    y_keys: tuple[str, ...] = ()
    x_keys: tuple[str, ...] = ()
    libelle: str = "butée"

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        if context.carto_sweep_key is not None:
            return
        b = self.butee
        if context.y_key in self.y_keys:
            bas, haut = ax.get_ylim()
            bas, haut = min(bas, -1.12 * b), max(haut, 1.12 * b)
            for signe in (1.0, -1.0):
                ax.axhline(signe * b, color="0.25", lw=0.9, ls=(0, (5, 2)), zorder=1.5)
                debut, fin = (b, haut) if signe > 0 else (bas, -b)
                ax.axhspan(debut, fin, facecolor="none", edgecolor="0.7", hatch="////", lw=0.0, zorder=0.5)
                ax.text(0.99, signe * b, f"{self.libelle} {'+' if signe > 0 else '−'}{b:g}°",
                        transform=ax.get_yaxis_transform(), ha="right", va="bottom" if signe > 0 else "top",
                        fontsize=7, color="0.25", zorder=1.6,
                        bbox={"boxstyle": "round,pad=0.1", "facecolor": "white", "edgecolor": "none", "alpha": 0.85})
            ax.set_ylim(bas, haut)
        if context.sweep_key in self.x_keys:
            gauche, droite = ax.get_xlim()
            for signe in (1.0, -1.0):
                x = signe * b
                if not gauche < x < droite:
                    continue
                ax.axvline(x, color="0.25", lw=0.9, ls=(0, (5, 2)), zorder=1.5)
                debut, fin = (x, droite) if signe > 0 else (gauche, x)
                ax.axvspan(debut, fin, facecolor="none", edgecolor="0.7", hatch="////", lw=0.0, zorder=0.5)
                ax.text(x, 0.02, f" {self.libelle} {'+' if signe > 0 else '−'}{b:g}° ",
                        transform=ax.get_xaxis_transform(), rotation=90, ha="right" if signe < 0 else "left",
                        va="bottom", fontsize=7, color="0.25", zorder=1.6)
            ax.set_xlim(gauche, droite)


@dataclass(frozen=True)
class IsoFinesse:
    """Droites d'iso-finesse ``Cz = f·Cx`` en gris sur les polaires ``Cz(Cx)`` (abscisse ``x_key``)."""

    x_key: str

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        if context.sweep_key != self.x_key or context.carto_sweep_key is not None:
            return
        (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
        if x1 <= 0 or y1 <= 0:
            return
        f_max = y1 / max(x0, 1e-9) if x0 > 0 else y1 / (0.05 * x1)
        pas = _pas_rond(f_max / 5.0)
        f = pas
        while f < f_max:
            xs = np.array([max(x0, 0.0), x1])
            ax.plot(xs, f * xs, color="0.6", lw=0.6, ls=(0, (3, 2)), zorder=0.8)
            # étiquette au bord où la droite sort du cadre
            x_bord = min(x1, y1 / f)
            ax.text(x_bord, f * x_bord, f" f = {f:g} ".replace(".", ","), fontsize=6.5, color="0.45",
                    ha="right", va="top" if x_bord < x1 else "bottom",
                    rotation=0, zorder=0.9, clip_on=True)
            f += pas
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)


def _pas_rond(x: float) -> float:
    """Le pas « rond » (1, 2, 5 × 10ⁿ) le plus proche au-dessus de ``x``."""
    if not np.isfinite(x) or x <= 0:
        return 1.0
    e = np.floor(np.log10(x))
    for m in (1.0, 2.0, 5.0, 10.0):
        if m * 10**e >= x:
            return float(m * 10**e)
    return float(10 ** (e + 1))


@dataclass(frozen=True)
class Reperes:
    """Droites de référence : ``hlignes`` par grandeur, ``vlignes`` par abscisse, ``((clé, ((valeur, libellé), …)), …)``."""

    hlignes: tuple[tuple[str, tuple[tuple[float, str], ...]], ...] = ()
    vlignes: tuple[tuple[str, tuple[tuple[float, str], ...]], ...] = ()

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        if context.carto_sweep_key is not None:
            return
        for cle, lignes in self.hlignes:
            if cle != context.y_key:
                continue
            for valeur, libelle in lignes:
                ax.axhline(valeur, color="0.3", lw=0.7, ls="-" if not libelle else (0, (4, 2)), zorder=1.2)
                if libelle:
                    ax.text(0.01, valeur, libelle, transform=ax.get_yaxis_transform(), ha="left", va="bottom",
                            fontsize=7, color="0.3")
                bas, haut = ax.get_ylim()
                if not bas <= valeur <= haut:
                    marge = 0.05 * (haut - bas)
                    ax.set_ylim(min(bas, valeur - marge), max(haut, valeur + marge))
        for cle, lignes in self.vlignes:
            if cle != context.sweep_key:
                continue
            for valeur, libelle in lignes:
                gauche, droite = ax.get_xlim()
                if not gauche <= valeur <= droite:  # hors de portée : le repère reste visible, et le dit
                    marge = 0.05 * (droite - gauche)
                    gauche, droite = min(gauche, valeur - marge), max(droite, valeur + marge)
                ax.axvline(valeur, color="0.3", lw=0.9, ls=(0, (4, 2)), zorder=1.2)
                ax.set_xlim(gauche, droite)
                if libelle:
                    ax.annotate(libelle, (valeur, 0.03), xycoords=ax.get_xaxis_transform(), xytext=(-3, 0),
                                textcoords="offset points", rotation=90, ha="right", va="bottom", fontsize=7,
                                color="0.3", zorder=1.6)


@dataclass(frozen=True)
class Encart:
    """La silhouette en haut à droite des figures de ``y_keys`` (toutes si vide).

    ``cdg`` : (x, libellé) ; ``foyers`` : par Mach, ((mach, x), …) — le foyer
    dessiné est celui du Mach de la figure (point de vol ``mach``), interpolé ; sans
    Mach dans le point de vol, celui de ``mach_defaut``. Les courbes sont gardées
    sous l'encart en relevant la limite haute de l'axe y.
    """

    silhouette: Any
    cdg: tuple[tuple[float, str], ...]
    foyers: tuple[tuple[float, float], ...]
    y_keys: tuple[str, ...] = ()
    mach_defaut: float = 0.8
    boite: tuple[float, float, float, float] = (0.50, 0.70, 0.485, 0.27)
    libelle_foyer: str = "Foyer"
    #: entrées de légende au-delà desquelles la légende sort du cadre (elle couvrirait l'encart)
    legende_max_dedans: int = 5

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        if (self.y_keys and context.y_key not in self.y_keys) or context.carto_sweep_key is not None:
            return
        from matplotlib.patches import Rectangle

        from . import silhouette as sh

        mach = float(context.flight_point.get("mach", context.fixed_sweeps.get("mach", self.mach_defaut)))
        machs, xs = zip(*self.foyers) if self.foyers else ((), ())
        foyers = []
        if machs:
            x_f = float(np.interp(mach, machs, xs))
            if np.isfinite(x_f):
                foyers.append((x_f, f"{self.libelle_foyer} M {mach:.2f}".replace(".", ","), sh.COULEUR_FOYER))
        _degager_haut(ax, self.boite[1] - 0.03)
        x0, y0, w, h = self.boite
        encart = ax.inset_axes([x0, y0, w, h])
        sh.dessiner(encart, self.silhouette, cdg=list(self.cdg), foyers=foyers, police=6.0,
                    taille_symbole=0.28 * self.silhouette.diametre,
                    ecart=0.34 * self.silhouette.longueur)
        encart.set_facecolor("white")
        encart.patch.set_alpha(0.9)
        # une réserve invisible : la légende « best » contourne l'encart
        # un cartouche blanc sous la silhouette (les bandes de domaine ne la traversent pas) ; c'est aussi
        # la réserve que la légende « best » contourne
        ax.add_patch(Rectangle((x0, y0), w, h, transform=ax.transAxes, facecolor="white", alpha=0.88,
                               edgecolor="0.8", lw=0.5, zorder=2.5, gid="encart_reserve"))
        legende = ax.get_legend()
        if legende is not None:
            from cfd_plot import make_legend

            if len(legende.get_texts()) > self.legende_max_dedans:
                # une grande légende ne trouve pas de place à côté de l'encart : hors du cadre, à droite
                make_legend(ax, loc="upper left", bbox_to_anchor=(1.02, 1.0), borderaxespad=0.0)
            else:
                make_legend(ax, loc="best")


def _degager_haut(ax: Any, fraction: float) -> None:
    """Relève la limite haute de y pour que toutes les données soient sous ``fraction`` de la hauteur."""
    ys = [np.asarray(ln.get_ydata(), dtype=float) for ln in ax.get_lines() if len(ln.get_ydata())]
    ys = [y[np.isfinite(y)] for y in ys]
    ys = [y for y in ys if y.size]
    if not ys:
        return
    bas, haut = ax.get_ylim()
    y_max = max(float(y.max()) for y in ys)
    # la donnée la plus haute doit tomber à « fraction » de la hauteur : haut' = bas + (y_max − bas) / fraction
    nouveau = bas + (y_max - bas) / fraction
    if nouveau > haut:
        ax.set_ylim(bas, nouveau)


@dataclass(frozen=True)
class IsoCarte:
    """Une iso-ligne ``valeur`` de ``colonne`` sur les panneaux de carte de ``y_keys``.

    ``tables`` : par source (configuration), les lignes de la carte. L'iso-ligne est
    tracée en trait épais blanc doublé de noir, étiquetée ``libelle``.
    """

    tables: tuple[tuple[str, Any], ...]
    colonne: str
    valeur: float
    libelle: str
    y_keys: tuple[str, ...] = field(default_factory=tuple)
    #: False : pas d'étiquette sur la ligne (elle tombe dans un coin serré de la carte) ; l'appelant
    #: la nomme alors dans le sous-titre (« trait blanc : … »)
    sur_ligne: bool = True

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        if context.carto_sweep_key is None or context.carto_source is None:
            return
        if self.y_keys and context.y_key not in self.y_keys:
            return
        table = dict(self.tables).get(context.carto_source)
        if table is None:
            return
        sous = _filtrer(table, context)
        x_col, y_col = context.x_spec["col_name"], context.carto_sweep_spec["col_name"]
        grille = sous.pivot_table(index=y_col, columns=x_col, values=self.colonne)
        # pivot_table oublie les rangées sans valeur : la ligne passerait alors au travers d'une zone exclue
        grille = grille.reindex(index=np.unique(sous[y_col]), columns=np.unique(sous[x_col]))
        z = grille.to_numpy(dtype=float)
        if not np.isfinite(z).any() or not (np.nanmin(z) < self.valeur < np.nanmax(z)):
            return
        x, y = np.meshgrid(grille.columns.to_numpy(dtype=float), grille.index.to_numpy(dtype=float))
        import matplotlib.patheffects as pe

        cs = ax.contour(x, y, z, levels=[self.valeur], colors="white", linewidths=1.6, zorder=6)
        _effets_contour(cs, [pe.Stroke(linewidth=3.0, foreground="black"), pe.Normal()])
        # étiquette posée là où la ligne est la plus loin des autres (à 85 % de l'abscisse, où les cartes
        # sont en général régulières), pas au hasard du placement automatique qui la mettait au creux
        # transsonique au milieu des étiquettes du champ
        if not self.sur_ligne:
            return
        sommets = _sommets(cs)
        place = None
        if len(sommets):
            cible = x.min() + 0.85 * (x.max() - x.min())
            place = [tuple(sommets[np.argmin(np.abs(sommets[:, 0] - cible))])]
        etiquettes = ax.clabel(cs, fmt={self.valeur: self.libelle}, fontsize=7, inline=True, manual=place or False)
        for t in etiquettes:
            t.set_path_effects([pe.withStroke(linewidth=2.0, foreground="white")])
            t.set_color("black")


@dataclass(frozen=True)
class SousTitreCarte:
    """Le sous-titre d'une carte en gris fin, comme sur les autres figures.

    batch_carto écrit titre et sous-titre dans un seul ``suptitle`` en gras. Le
    crochet garde la deuxième ligne **vide** (sa hauteur reste réservée par la mise
    en page) et y écrit le sous-titre, ancré sous la première ligne.
    """

    taille: float = 9.0

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        if context.carto_sweep_key is None or getattr(fig, "_cfd_sous_titre", False):
            return
        _raccourcir_barres(fig)
        titre = fig._suptitle
        if titre is None or "\n" not in titre.get_text():
            return
        ligne1, ligne2 = titre.get_text().split("\n", 1)
        titre.set_text(f"{ligne1}\n ")
        titre.set_verticalalignment("top")
        # ancré sur le titre lui-même (xycoords = l'artiste : fractions de sa boîte, relues au tracé) :
        # la 2ᵉ ligne, vide, occupe la moitié basse de la boîte ; son milieu est au quart de la hauteur
        from matplotlib.text import Annotation

        fig.add_artist(Annotation(
            ligne2, xy=(0.5, 0.25), xycoords=titre, ha="center", va="center", fontsize=self.taille,
            color="0.4", fontfamily="TeX Gyre Heros"))
        fig._cfd_sous_titre = True



def _effets_contour(cs: Any, effets: list[Any]) -> None:
    """Pose des effets de tracé sur un ContourSet, quelle que soit la version de Matplotlib.

    Depuis 3.8, un ContourSet est un artiste (``set_path_effects``) ; avant, ce n'en est pas un
    — ``cs.set(...)`` y lève « 'QuadContourSet' object has no attribute 'set' » — et les
    effets se posent sur chacune de ses ``collections``.
    """
    if hasattr(cs, "set_path_effects"):
        cs.set_path_effects(effets)
    else:  # pragma: no cover - Matplotlib < 3.8
        for collection in cs.collections:
            collection.set_path_effects(effets)


def _sommets(cs: Any) -> np.ndarray:
    """Les sommets d'un ContourSet, quelle que soit la version de Matplotlib (``collections`` avant 3.8)."""
    if hasattr(cs, "get_paths"):
        chemins = cs.get_paths()
    else:  # pragma: no cover - Matplotlib < 3.8
        chemins = [c for col in cs.collections for c in col.get_paths()]
    morceaux = [c.vertices for c in chemins if len(c.vertices)]
    return np.concatenate(morceaux) if morceaux else np.empty((0, 2))


def _raccourcir_barres(fig: Any) -> None:
    """Libellé de barre de couleur plus haut que la barre → symbole et unité seulement.

    Sur une carte courte, « Incrément de moment de tangage du braquage, ΔCm (-) »
    dépassait le haut de la figure. Le nom complet est déjà dans le titre ; la barre
    garde ce qui la lit : le symbole et l'unité (la partie après la dernière virgule).
    """
    # la mise en page (constrained) n'a pas encore placé la barre : un tracé à blanc la fixe,
    # sans quoi la barre mesure toute la hauteur et rien ne dépasse jamais
    if hasattr(fig, "draw_without_rendering"):
        fig.draw_without_rendering()
    else:  # pragma: no cover - Matplotlib < 3.6
        fig.canvas.draw()
    rendu = fig.canvas.get_renderer()
    for ax in fig.axes:
        libelle = ax.yaxis.label
        texte = libelle.get_text()
        if not texte or ", " not in texte or ax.get_position().width > 0.06:
            continue
        hauteur = ax.get_window_extent(rendu).height
        if libelle.get_window_extent(rendu).height > hauteur:
            libelle.set_text(texte.rsplit(", ", 1)[1])
