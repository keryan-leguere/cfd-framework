"""Graduations et événements de la vue d'ensemble, en artistes Matplotlib.

Matplotlib écarte les graduations et les titres d'un axe 3D d'une fraction des **étendues
de la boîte** : sur un vol long et bas, « Bas (m) » part à des centimètres de son axe et les
nombres de Nord se marchent dessus. Ici les textes sont **mesurés** et posés à une
distance fixe, en points, de la boîte projetée. Tout se calcule au moment du dessin, depuis
la projection courante : le même artiste sert à la figure, à l'animation et à la vue
interactive, qu'on tourne, qu'on zoome ou qu'on redimensionne.

Ce module importe Matplotlib à son chargement : ne l'importer que depuis une fonction
(:mod:`cfd_trajcast.engine.figure_ensemble` s'importe sans Matplotlib).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from matplotlib.artist import Artist
from matplotlib.lines import Line2D
from matplotlib.text import Text
from matplotlib.ticker import Locator, NullFormatter
from matplotlib.transforms import Bbox, IdentityTransform
from numpy.typing import NDArray

from cfd_trajcast.core.camera import graduer, pas_inferieur, pas_rond
from cfd_trajcast.engine.etiquettes import Rect, se_recouvrent

__all__ = ["Graduations", "MarqueurEvenement", "projeter_points"]

Tableau = NDArray[np.float64]


def projeter_points(ax: Any, points: Tableau) -> Tableau:
    """Points 3D (coordonnées de l'axe) → pixels de la figure, avec la projection courante."""
    from mpl_toolkits.mplot3d import proj3d  # type: ignore[import-untyped,unused-ignore]

    p = np.atleast_2d(np.asarray(points, dtype=float))
    xs, ys, _ = proj3d.proj_transform(p[:, 0], p[:, 1], p[:, 2], ax.get_proj())
    return np.asarray(ax.transData.transform(np.column_stack([np.asarray(xs), np.asarray(ys)])), dtype=float)


def _limites(ax: Any) -> Tableau:
    """Limites ``(3, 2)`` dans leur ordre d'affichage (Bas est inversé)."""
    return np.array([ax.get_xlim(), ax.get_ylim(), ax.get_zlim()], dtype=float)


class _PasCommun(Locator):
    """Le même pas « rond » sur les trois axes : les mailles de la grille sont des carrés."""

    def __init__(self, ax: Any, k: int) -> None:
        self._ax3d, self._k = ax, k

    def __call__(self) -> Any:
        limites = _limites(self._ax3d)
        a, b = sorted(limites[self._k])
        return graduer(a, b, pas_rond(float(np.ptp(limites, axis=1).max()) / 5))

    def tick_values(self, vmin: float, vmax: float) -> Any:
        return self()


class Graduations(Artist):
    """Nombres, traits et titres des trois axes, posés sur la silhouette de la boîte.

    Nord et Est sur l'arête la plus basse à l'écran, Bas sur l'arête la plus à gauche. Le pas
    de chaque axe est le plus fin qui laisse les nombres respirer.
    """

    def __init__(self, ax: Any, titres: tuple[str, str, str], nombre: Any, *,
                 corps: float = 8.0, corps_titre: float = 9.0, couleur: str = "0.15") -> None:
        super().__init__()
        self.ax3d, self.titres, self.nombre = ax, titres, nombre
        self.corps, self.corps_titre, self.couleur = corps, corps_titre, couleur
        self._cle: Any = None
        self._elements: list[Any] = []
        self._emprise: Bbox = Bbox.null()
        self._rects: list[Rect] = []
        self.set_zorder(10)
        for k, axe in enumerate((ax.xaxis, ax.yaxis, ax.zaxis)):
            axe.set_major_locator(_PasCommun(ax, k))
            axe.set_major_formatter(NullFormatter())
            # Les traits de Matplotlib sont ceux de ses propres arêtes : invisibles, les nôtres
            # sont dessinés ici ; les lignes de grille restent à lui.
            axe.set_tick_params(color=(0, 0, 0, 0))
            axe.line.set_visible(False)
            axe.pane.set_edgecolor("0.35")
            axe.pane.set_linewidth(0.6)

    # -- calcul -----------------------------------------------------------------------------
    def _texte(self, texte: str, corps: float, angle: float = 0.0) -> Text:
        t = Text(0.0, 0.0, texte, fontsize=corps, color=self.couleur, ha="center", va="center", rotation=angle,
                 rotation_mode="default")
        t.set_figure(self.ax3d.figure)
        t.set_transform(IdentityTransform())
        return t

    def _aretes(self) -> list[tuple[int, Tableau, Tableau]]:
        """(axe, segment 3D) de l'arête graduée de chaque axe, et le centre projeté."""
        ax = self.ax3d
        limites = _limites(ax)
        el, az = np.radians(ax.elev), np.radians(ax.azim)
        oeil = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
        # Côté 0 : première limite, côté 1 : seconde ; l'affichage va de l'une à l'autre.
        fond = {(k, c) for k in range(3) for c in (0, 1) if (1 if c else -1) * oeil[k] < 0}
        out = []
        for axe in range(3):
            i, j = (k for k in range(3) if k != axe)
            candidates = []
            for ci in (0, 1):
                for cj in (0, 1):
                    p = np.empty((2, 3))
                    p[:, i], p[:, j], p[:, axe] = limites[i, ci], limites[j, cj], limites[axe]
                    silhouette = ((i, ci) in fond) != ((j, cj) in fond)
                    candidates.append((silhouette, p, projeter_points(ax, p)))
            gardees = [c for c in candidates if c[0]] or candidates
            choix = min(gardees, key=(lambda c: c[2][:, 0].mean()) if axe == 2 else (lambda c: c[2][:, 1].mean()))
            out.append((axe, choix[1], choix[2]))
        return out

    def _calculer(self, renderer: Any) -> None:
        ax = self.ax3d
        limites = _limites(ax)
        cle = (ax.get_proj().tobytes(), limites.tobytes(), ax.figure.dpi, type(renderer).__name__,
               np.asarray(ax.transData.transform([(0.0, 0.0), (1.0, 1.0)])).tobytes())
        if cle == self._cle:
            return
        self._cle, self._elements, self._rects = cle, [], []
        pt = ax.figure.dpi / 72.0
        trait, ecart = 3.0 * pt, 2.5 * pt
        coins = np.array([[limites[0, a], limites[1, b], limites[2, c]]
                          for a in (0, 1) for b in (0, 1) for c in (0, 1)])
        xy = projeter_points(ax, coins)
        centre = projeter_points(ax, limites.mean(axis=1)[None, :])[0]
        emprise = [float(xy[:, 0].min()), float(xy[:, 1].min()), float(xy[:, 0].max()), float(xy[:, 1].max())]
        pas_commun = pas_rond(float(np.ptp(limites, axis=1).max()) / 5)
        for axe, p3, seg in self._aretes():
            direction = seg[1] - seg[0]
            longueur = float(np.hypot(*direction))
            if not longueur > 1e-6:
                continue
            tangente = direction / longueur
            normale = np.array([-tangente[1], tangente[0]])
            if (seg.mean(axis=0) - centre) @ normale < 0:
                normale = -normale
            debord = 0.0
            for pied, texte, w, h in self._valeurs(axe, p3, seg, pas_commun, renderer):
                dans_normale = abs(normale[0]) * w / 2 + abs(normale[1]) * h / 2
                c = pied + (trait + ecart + dans_normale) * normale
                rect = (c[0] - w / 2, c[1] - h / 2, c[0] + w / 2, c[1] + h / 2)
                if any(se_recouvrent(rect, r) for r in self._rects):
                    continue  # le coin commun à deux axes porte déjà la graduation de l'autre
                self._rects.append(rect)
                texte.set_position((c[0], c[1]))
                bout = pied + trait * normale
                self._elements += [self._trait(pied, bout), texte]
                debord = max(debord, 2 * dans_normale)
            # Titre le long de l'arête, au-delà des nombres ; jamais à l'envers.
            angle = float(np.degrees(np.arctan2(tangente[1], tangente[0])))
            angle = angle - 180 if angle > 95 else angle + 180 if angle <= -85 else angle
            titre = self._texte(self.titres[axe], self.corps_titre, angle)
            hauteur = self._texte(self.titres[axe], self.corps_titre).get_window_extent(renderer).height
            milieu = seg.mean(axis=0)
            for _ in range(20):  # de plus en plus loin s'il tombe sur un nombre de l'axe voisin
                c = milieu + (trait + ecart + debord + 2.5 * pt + hauteur / 2) * normale
                titre.set_position((c[0], c[1]))
                b = titre.get_window_extent(renderer)
                if not any(se_recouvrent((b.x0, b.y0, b.x1, b.y1), r) for r in self._rects) or abs(tangente[0]) < 0.95:
                    break
                debord += 2 * pt
            self._rects.append((b.x0, b.y0, b.x1, b.y1))
            self._elements.append(titre)
        for r in self._rects:
            emprise = [min(emprise[0], r[0]), min(emprise[1], r[1]), max(emprise[2], r[2]), max(emprise[3], r[3])]
        self._emprise = Bbox.from_extents(*emprise)

    def _valeurs(self, axe: int, p3: Tableau, seg: Tableau, pas_commun: float,
                 renderer: Any) -> list[tuple[Tableau, Text, float, float]]:
        """Les graduations de l'axe, au pas le plus fin où elles ne se touchent pas.

        On part du pas commun ; un axe court qui en aurait moins de quatre l'affine, un axe
        serré à l'écran l'élargit.
        """
        bas, haut = sorted((p3[0, axe], p3[1, axe]))
        pas = pas_commun
        for _ in range(5):
            if len(graduer(bas, haut, pas)) >= 4:
                break
            pas = pas_inferieur(pas)
        jeu = 0.45 * self.corps * self.ax3d.figure.dpi / 72.0
        meilleur: list[tuple[Tableau, Text, float, float]] = []
        for _ in range(8):
            valeurs = graduer(bas, haut, pas)
            decimales = max(0, int(np.ceil(-np.log10(pas) - 1e-9)))
            points = np.repeat(p3[:1], len(valeurs), axis=0)
            points[:, axe] = valeurs
            pieds = projeter_points(self.ax3d, points) if len(valeurs) else np.empty((0, 2))
            textes = [self._texte(self.nombre(float(v), decimales), self.corps) for v in valeurs]
            tailles = [t.get_window_extent(renderer) for t in textes]
            meilleur = [(p, t, b.width, b.height) for p, t, b in zip(pieds, textes, tailles)]
            serre = any(
                abs(b[0][0] - a[0][0]) < (a[2] + b[2]) / 2 + jeu and abs(b[0][1] - a[0][1]) < (a[3] + b[3]) / 2 + 0.3 * jeu
                for a, b in zip(meilleur, meilleur[1:]))
            if not serre or len(valeurs) <= 1:
                return meilleur
            pas = pas_rond(1.01 * pas)
        return meilleur

    def _trait(self, a: Tableau, b: Tableau) -> Line2D:
        ligne = Line2D([a[0], b[0]], [a[1], b[1]], color=self.couleur, linewidth=0.6)
        ligne.set_figure(self.ax3d.figure)
        ligne.set_transform(IdentityTransform())
        return ligne

    # -- artiste ------------------------------------------------------------------------------
    def draw(self, renderer: Any) -> None:
        if not self.get_visible():
            return
        self._calculer(renderer)
        for e in self._elements:
            e.draw(renderer)
        self.stale = False

    def rects(self) -> list[Rect]:
        """Rectangles (pixels) des nombres et des titres, pour n'y rien poser."""
        self._calculer(self.ax3d.figure.canvas.get_renderer())
        return list(self._rects)

    def emprise(self) -> Bbox:
        """La boîte projetée, ses nombres et ses titres, en pixels de la figure."""
        self._calculer(self.ax3d.figure.canvas.get_renderer())
        return self._emprise

    def textes(self) -> list[str]:
        """Les textes dessinés (pour les contrôles)."""
        self._calculer(self.ax3d.figure.canvas.get_renderer())
        return [e.get_text() for e in self._elements if isinstance(e, Text)]


class MarqueurEvenement(Artist):
    """Un petit marqueur **à côté** du vol, relié par un trait fin au point de l'événement.

    ``decalage`` : du point au marqueur, en points typographiques. La maquette, posée au même
    instant, reste entière.
    """

    def __init__(self, ax: Any, point: Tableau, decalage: tuple[float, float], *, marker: str, couleur: str,
                 taille: float = 4.2) -> None:
        super().__init__()
        self.ax3d = ax
        self.point = np.asarray(point, dtype=float)
        self.decalage = decalage
        self._trait = Line2D([], [], color="0.35", linewidth=0.5)
        self._marque = Line2D([], [], linestyle="none", marker=marker, markersize=taille, color=couleur,
                              markeredgecolor="black", markeredgewidth=0.4)
        self.set_zorder(9)

    def _dans_la_vue(self) -> bool:
        limites = np.sort(_limites(self.ax3d), axis=1)
        jeu = 1e-6 * np.ptp(limites, axis=1)
        return bool(np.all(self.point >= limites[:, 0] - jeu) and np.all(self.point <= limites[:, 1] + jeu))

    def position_px(self) -> tuple[Tableau, Tableau]:
        """(point du vol, marqueur) en pixels de la figure."""
        p = projeter_points(self.ax3d, self.point[None, :])[0]
        return p, p + np.asarray(self.decalage) * self.ax3d.figure.dpi / 72.0

    def draw(self, renderer: Any) -> None:
        if not self.get_visible() or not self._dans_la_vue():
            return
        p, m = self.position_px()
        for ligne, xs, ys in ((self._trait, [p[0], m[0]], [p[1], m[1]]), (self._marque, [m[0]], [m[1]])):
            ligne.set_figure(self.ax3d.figure)
            ligne.set_transform(IdentityTransform())
            ligne.set_data(xs, ys)
            ligne.draw(renderer)
        self.stale = False
