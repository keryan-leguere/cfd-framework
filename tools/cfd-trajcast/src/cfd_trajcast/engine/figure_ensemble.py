"""Vue d'ensemble en **figure paper** (Matplotlib 3D, style ``paper`` de cfd-plot) et en
**vidéo sans rendu 3D** (la même figure animée, ``cfd_plot.anim``).

Ni OpenGL ni écran : Matplotlib dessine en 2D la projection d'une scène 3D. C'est ce
qui rend la figure prête pour un article — police, graduations, cadre et couleurs
sont ceux de toutes les figures cfd-plot, la sortie est vectorielle (PDF, SVG) — et
la vidéo possible sur une machine sans GPU.

Conventions de la figure
------------------------
* Toujours le **NED classique** : axes Nord, Est, Bas, Bas positif vers le sol (les
  valeurs négatives sont donc au-dessus du sol). En ``repere: ned_local``, seul le zéro
  de l'axe Bas change : il est au point de départ.
* Tracé en ``x = Est``, ``y = Nord``, ``z = Bas`` avec l'axe ``z`` **inversé** : le haut
  de l'image est le haut du ciel, et le trièdre affiché (Est, Nord, Haut) est direct.
  Mettre Nord en ``x`` donnerait (Nord, Est, Haut), indirect : l'image serait le
  **miroir** du vol — un virage à droite s'y lirait à gauche.
* **Proportions vraies** (boîte proportionnelle aux étendues) et projection
  **orthographique** par défaut : une distance se lit pareil au premier plan et au
  fond. ``projection="persp"`` reprend la perspective de la vidéo (angle ``champ``).
* Le **plan horizontal** est le plancher de la boîte (``plan`` de la vue : au point le
  plus bas du vol par défaut, donc Bas = 0 en NED local).
* Nombres et titres d'axes mesurés et posés à distance fixe de la boîte
  (:class:`~cfd_trajcast.engine.artistes_ensemble.Graduations`), en français (espace fine
  des milliers, vrai signe moins, virgule décimale).
* Événements : petits marqueurs **à côté** du vol, reliés par un trait fin, pour ne pas
  cacher la maquette ; couleur Okabe-Ito et forme propres à chacun (la figure se lit aussi
  en noir et blanc).
* **Mise en page au service du vol** : légende à droite d'un vol haut, dessous pour un
  vol long, selon ce qui donne la plus grande boîte.
* La maquette, agrandie, est ombrée en niveaux de gris (Lambert à deux faces : le
  sens des faces d'un STL n'est pas garanti) et triée par profondeur par Matplotlib.

cfd-plot est exigé ici (et seulement ici) : sans lui, ``cfd-trajcast ensemble`` se
replie sur le schéma SVG maison (:mod:`cfd_trajcast.engine.schema_ensemble`).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import NDArray

from cfd_trajcast.core import rotations as rot
from cfd_trajcast.core.camera import (
    ENU_VERS_NED,
    ParametresEnsemble,
    azimut_ensemble,
    boite_ensemble,
    echelle_ensemble,
    glisser_sur_plan,
    ned_ensemble,
    origine_ensemble,
    titres_axes_ensemble,
)
from cfd_trajcast.data.maquette import Maquette
from cfd_trajcast.data.trajectoire import Trajectoire
from cfd_trajcast.engine.etiquettes import Rect, emprises, normale_au_vol, placer
from cfd_trajcast.engine.schema_ensemble import POINTS_TRACE, _resoudre_poses, simplifier

if TYPE_CHECKING:
    from cfd_trajcast.engine.artistes_ensemble import Graduations, MarqueurEvenement

__all__ = [
    "FORMATS_FIGURE",
    "PROJECTIONS",
    "AnimationEnsemble",
    "ErreurFigure",
    "FigureEnsemble",
    "MiseEnPageAnimation",
    "SceneEnsemble",
    "animation_ensemble",
    "axes_ensemble",
    "cfd_plot_disponible",
    "decor_ensemble",
    "dpi_png",
    "en_trace",
    "figure_ensemble",
    "graduer_ensemble",
    "marqueurs_ensemble",
    "nombre_fr",
    "ombrer",
]

Tableau = NDArray[np.float64]

FORMATS_FIGURE = ("pdf", "svg", "png")
PROJECTIONS = ("ortho", "persp")
#: Faces de la maquette au plus : figure fixe, puis animation (redessinée à chaque image).
FACES_FIGURE = 3000
FACES_ANIMATION = 1200
#: Couleurs des événements : Okabe-Ito sans le noir (réservé à la trajectoire).
COULEURS_EVENEMENTS = ("#E69F00", "#0072B2", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442")
MARQUEURS_EVENEMENTS = ("o", "s", "D", "^", "v", "P", "X")
#: Points par pouce des PNG : au moins, et au plus.
DPI_PNG = 600
DPI_PNG_MAX = 1200
#: Un PNG remplit au moins cet écran sans être agrandi (4K) : 300 dpi sur une figure de 14 cm ne
#: faisaient que 1 640 pixels, flous en plein écran.
ECRAN_PNG = (3840, 2160)
#: Hauteur maximale de la figure, en part de sa largeur.
HAUTEUR_PAR_LARGEUR = 1.7
_CM = 1 / 2.54
_LUMIERE = np.array([-0.35, 0.45, -0.82]) / np.linalg.norm([-0.35, 0.45, -0.82])  # NED, d'en haut


def dpi_png(largeur: float, hauteur: float) -> float:
    """Résolution d'un PNG de ``largeur × hauteur`` pouces : net sur un écran 4K en plein écran.

    En plein écran, l'image est ajustée à l'écran : elle est nette si elle en atteint la
    largeur **ou** la hauteur.
    """
    plein = min(ECRAN_PNG[0] / max(largeur, 1e-6), ECRAN_PNG[1] / max(hauteur, 1e-6))
    return float(min(DPI_PNG_MAX, max(DPI_PNG, np.ceil(plein))))


class ErreurFigure(RuntimeError):
    """cfd-plot absent, ou demande impossible."""


def sans_mise_en_page(fig: Any) -> None:
    """Coupe la mise en page automatique de *fig* (moteur ``"none"``).

    ``Figure.set_layout_engine`` n'existe qu'à partir de Matplotlib 3.6 ; avant, « constrained »
    et « tight » sont deux booléens indépendants. Une machine fournit souvent un Matplotlib plus
    ancien que celui demandé (paquet système, module, conteneur) : on sonde la méthode plutôt
    qu'un numéro de version.
    """
    regler = getattr(fig, "set_layout_engine", None)
    if regler is not None:
        regler("none")
        return
    # Matplotlib < 3.6.
    if hasattr(fig, "set_constrained_layout"):
        fig.set_constrained_layout(False)
    if hasattr(fig, "set_tight_layout"):
        fig.set_tight_layout(False)


def _cfd_plot() -> Any:
    try:
        import cfd_plot  # type: ignore[import-untyped,unused-ignore]
    except ImportError as exc:
        raise ErreurFigure(
            "la figure paper et l'animation sans rendu demandent le paquet cfd-plot "
            "(tools/cfd-plot du dépôt : pip install tools/cfd-plot)"
        ) from exc
    return cfd_plot


def cfd_plot_disponible() -> bool:
    """cfd-plot est-il importable ici ?"""
    try:
        _cfd_plot()
    except ErreurFigure:
        return False
    return True


# -- nombres ----------------------------------------------------------------------------
_MOINS = "\u2212"


def _espace_fine() -> str:
    """L'espace fine (U+2009) si Matplotlib sait la trouver, sinon l'insécable (U+00A0).

    TeX Gyre Termes (style ``paper``) n'a pas l'espace fine : Matplotlib ≥ 3.6 la prend
    glyphe par glyphe dans la police suivante de la liste (repli de police), Matplotlib < 3.6
    n'a pas ce repli et dessine un carré vide — Termes a l'insécable.
    """
    import matplotlib.font_manager as fm

    return "\u2009" if hasattr(fm.FontManager, "_find_fonts_by_props") else "\u00a0"


def _nombre(v: float, decimales: int = 0) -> str:
    """``-1250`` → ``−1 250`` (espace fine, vrai signe moins) ; ``3.7`` (1 déc.) → ``3,7``."""
    fine = _espace_fine()
    texte = f"{v:,.{decimales}f}".replace(",", fine).replace(".", ",").replace("-", _MOINS)
    if not texte.strip(_MOINS + "0," + fine):  # « −0 », « −0,0 » : pas de signe
        return texte.lstrip(_MOINS)
    return texte


def _secondes(t: float) -> str:
    return f"{_nombre(t, 1)}\u00a0s"


# -- scène ------------------------------------------------------------------------------
@dataclass(frozen=True)
class FigureEnsemble:
    """Une figure paper écrite : ``fichiers`` (un par format), ``legende`` = légende proposée."""

    fichiers: tuple[Path, ...]
    poses: tuple[float, ...]
    echelle: float
    repere: str
    projection: str
    legende: str
    taille_cm: tuple[float, float]


@dataclass(frozen=True)
class AnimationEnsemble:
    """Une vidéo sans rendu 3D écrite."""

    chemin: Path
    images: int
    ips: int
    duree: float
    taille: tuple[int, int]
    encodeur: str
    repere: str
    processus: int = 1


def _maillage(maquette: Maquette, faces_max: int) -> tuple[Tableau, NDArray[np.int64]]:
    sommets = np.asarray(maquette.sommets, dtype=float)
    faces = np.asarray(maquette.faces, dtype=np.int64)
    cellule = maquette.taille / 400
    while len(faces) > faces_max and cellule <= maquette.taille / 15:
        sommets, faces = simplifier(np.asarray(maquette.sommets, dtype=float),
                                    np.asarray(maquette.faces, dtype=np.int64), cellule)
        cellule *= 1.5
    return sommets, faces


def _trace(xyz_ned: Tableau) -> Tableau:
    """NED → coordonnées tracées (x = Est, y = Nord, z = Bas)."""
    return np.asarray(xyz_ned, dtype=float)[..., [1, 0, 2]]


class _Scene:
    """Les données de la vue d'ensemble, prêtes à tracer (coordonnées x = Est, y = Nord, z = Bas)."""

    def __init__(self, traj: Trajectoire, maquette: Maquette, params: ParametresEnsemble,
                 sol_altitude: float, faces_max: int) -> None:
        self.traj, self.params = traj, params
        self.t = np.linspace(traj.t[0], traj.t[-1], max(POINTS_TRACE, int(60 * (traj.t[-1] - traj.t[0]))))
        trace_enu, _ = traj.etat(self.t)
        self.origine = origine_ensemble(trace_enu, params.repere)
        self.ned = ned_ensemble(trace_enu, self.origine)
        self.xyz = _trace(self.ned)
        boite = boite_ensemble(trace_enu, sol_altitude, self.origine, params.plan)
        self.sol = boite.sol
        # Bornes tracées : x = Est, y = Nord, z = Bas ; le plancher est le plan horizontal.
        self.bas, self.haut = boite.bas[[1, 0, 2]], boite.haut[[1, 0, 2]]
        self.echelle = echelle_ensemble(trace_enu, maquette.taille, params)
        self.sommets, self.faces = _maillage(maquette, faces_max)
        self.azimut = azimut_ensemble(trace_enu, params)
        self.evenements = [(e.nom, float(e.t)) for e in traj.evenements if traj.t[0] <= e.t <= traj.t[-1]]
        self.titres = titres_axes_ensemble(params.repere)

    def position(self, t: float | Tableau) -> Tableau:
        return _trace(ned_ensemble(self.traj.etat(np.atleast_1d(np.asarray(t, dtype=float)))[0], self.origine))

    def vers_trace(self, points_enu: Tableau) -> Tableau:
        """Points ENU → coordonnées tracées (x = Est, y = Nord, z = Bas, origine du repère)."""
        return _trace(ned_ensemble(points_enu, self.origine))

    def fusee(self, t: float) -> tuple[Tableau, Tableau]:
        """Triangles (n, 3, 3) en coordonnées tracées, et leur gris (n,) ombré."""
        positions, attitudes = self.traj.etat(np.array([t]))
        r = self.echelle * (ENU_VERS_NED @ rot.vers_matrice(attitudes[0]))
        centre = ned_ensemble(positions[0], self.origine)
        x = self.echelle * self.sommets[:, 0]
        axe = r[:, 0] / self.echelle
        centre = centre + glisser_sur_plan(self.sol - centre[2], -axe[2], float(x.min()), float(x.max())) * axe
        monde = centre[None, :] + self.sommets @ r.T
        tri = monde[self.faces]
        normales = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n = np.linalg.norm(normales, axis=1)
        normales = normales / np.where(n > 0, n, 1.0)[:, None]
        gris = 0.30 + 0.55 * np.abs(normales @ _LUMIERE) ** 1.2
        return _trace(tri), gris

    def regard(self) -> tuple[float, float]:
        """(élévation, azimut) Matplotlib : l'azimut NED se mesure depuis le Nord vers l'Est,
        celui de Matplotlib depuis +x (Est) vers +y (Nord)."""
        return float(self.params.elevation), float(90.0 - self.azimut)

    def espacer(self, instants: tuple[float, ...]) -> tuple[float, ...]:
        """Poses par défaut : on saute celles à moins d'une maquette d'une pose gardée (deux
        événements rapprochés — Mach 1 et fin de propulsion — superposeraient deux maquettes)."""
        if len(instants) < 2:
            return instants
        p = self.position(np.array(instants))
        longueur = self.echelle * float(np.ptp(self.sommets, axis=0).max())
        gardes: list[int] = []
        for i in range(len(instants)):
            if all(np.linalg.norm(p[i] - p[j]) >= longueur for j in gardes):
                gardes.append(i)
        return tuple(instants[i] for i in gardes)


def _axes(cp: Any, fig: Any, scene: _Scene, rect: Sequence[float], projection: str) -> Any:
    """Les axes 3D : boîte en proportions vraies, Bas vers le bas, regard et projection."""
    ax = fig.add_axes(rect, projection="3d", computed_zorder=False)
    cp.true_proportions(ax, scene.bas, scene.haut)
    ax.set_zlim(scene.haut[2], scene.bas[2])  # Bas vers le bas de l'image : le ciel en haut
    cp.tidy_axes3d(ax)
    el, az = scene.regard()
    ax.view_init(elev=el, azim=az)
    if projection == "persp":
        try:
            ax.set_proj_type("persp", focal_length=1 / np.tan(np.radians(scene.params.champ) / 2))
        except TypeError:  # Matplotlib < 3.6 : pas de focal_length, champ fixe de 90°
            import warnings

            warnings.warn(f"Matplotlib < 3.6 : perspective à champ fixe de 90° (champ demandé "
                          f"{scene.params.champ:g}°)", stacklevel=2)
            ax.set_proj_type("persp")
    else:
        ax.set_proj_type("ortho")
    return ax


def _graduer(ax: Any, scene: _Scene, *, corps: float = 8.0, corps_titre: float = 9.5) -> Graduations:
    """Nombres et titres des trois axes (artiste ajouté à la figure)."""
    from cfd_trajcast.engine.artistes_ensemble import Graduations

    titres = (scene.titres[1], scene.titres[0], scene.titres[2])  # x = Est, y = Nord, z = Bas
    g = Graduations(ax, titres, _nombre, corps=corps, corps_titre=corps_titre)
    ax.figure.add_artist(g)
    return g


# -- mise en page (pouces) ----------------------------------------------------------------
def _boite_px(ax: Any) -> Rect:
    """Rectangle (pixels) de la boîte projetée."""
    coins = _cfd_plot().box3d_corners_px(ax)
    (x0, y0), (x1, y1) = coins.min(axis=0), coins.max(axis=0)
    return float(x0), float(y0), float(x1), float(y1)


def _poser_boite(ax: Any, x: float, y: float, largeur: float) -> float:
    """Pose la boîte projetée : coin bas-gauche en ``(x, y)``, ``largeur`` (pouces). Renvoie sa hauteur.

    Matplotlib dessine la 3D dans le plus grand carré des axes : on donne aux axes un carré
    dont la taille et la place découlent de celles de la boîte (elles sont proportionnelles).
    """
    fig = ax.figure
    for _ in range(2):  # le premier passage peut partir d'axes qui ne sont pas carrés
        ax.apply_aspect()
        x0, y0, x1, y1 = (v / fig.dpi for v in _boite_px(ax))
        cadre = ax.get_position()
        lf, hf = fig.get_size_inches()
        cote = min(cadre.width * lf, cadre.height * hf)
        cx, cy = (cadre.x0 + cadre.width / 2) * lf, (cadre.y0 + cadre.height / 2) * hf
        k = largeur / (x1 - x0)
        nouveau = k * cote
        # Le centre du carré garde sa place relative à la boîte.
        ncx, ncy = x + k * (cx - x0), y + k * (cy - y0)
        ax.set_position([(ncx - nouveau / 2) / lf, (ncy - nouveau / 2) / hf, nouveau / lf, nouveau / hf])
    ax.apply_aspect()
    _, y0, _, y1 = _boite_px(ax)
    return float((y1 - y0) / fig.dpi)


def _debords(ax: Any, graduations: Graduations, contenu: Sequence[Rect] = ()) -> tuple[float, float, float, float]:
    """(gauche, bas, droite, haut) : ce que nombres, titres et ``contenu`` (rectangles, pixels)
    prennent autour de la boîte projetée, en pouces."""
    x0, y0, x1, y1 = _boite_px(ax)
    e = graduations.emprise()
    rects = [(float(e.x0), float(e.y0), float(e.x1), float(e.y1)), *contenu]
    a = np.array(rects)
    dpi = ax.figure.dpi
    return (max(0.0, x0 - float(a[:, 0].min())) / dpi, max(0.0, y0 - float(a[:, 1].min())) / dpi,
            max(0.0, float(a[:, 2].max()) - x1) / dpi, max(0.0, float(a[:, 3].max()) - y1) / dpi)


def _rects_maquette(ax: Any, scene: _Scene, instants: Sequence[float]) -> list[Rect]:
    """Silhouettes (pixels) de la maquette posée à ``instants``."""
    from cfd_trajcast.engine.artistes_ensemble import projeter_points

    out: list[Rect] = []
    for t in instants:
        tri, _ = scene.fusee(t)
        out += emprises(projeter_points(ax, tri.reshape(-1, 3)[::3]))
    return out


def _decor(ax: Any, scene: _Scene, *, aplombs: bool = True) -> Any:
    """Sol, trace au sol, fils à plomb des événements ; renvoie la trace au sol (légende)."""
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # type: ignore[import-untyped,unused-ignore]

    b, h, s = scene.bas, scene.haut, scene.sol
    sol = [[(b[0], b[1], s), (h[0], b[1], s), (h[0], h[1], s), (b[0], h[1], s)]]
    ax.add_collection3d(Poly3DCollection(sol, facecolor="0.94", edgecolor="0.70", linewidth=0.4, zorder=0.5))
    (trace_sol,) = ax.plot(scene.xyz[:, 0], scene.xyz[:, 1], np.full(len(scene.xyz), s), color="0.62",
                           linewidth=0.7, zorder=1.0, label="Trace horizontale")
    if aplombs:
        for _, te in scene.evenements:
            p = scene.position(te)[0]
            ax.plot([p[0], p[0]], [p[1], p[1]], [p[2], s], color="0.55", linewidth=0.5,
                    linestyle=(0, (1.5, 1.5)), zorder=1.5)
    return trace_sol


def _marqueurs(ax: Any, scene: _Scene, graduations: Graduations | None = None,
               taille: float = 4.2) -> list[tuple[float, MarqueurEvenement]]:
    """Un petit marqueur par événement, à côté du vol (couleur et forme propres à chacun).

    La place de chacun est cherchée à l'écran : hors de la silhouette de la maquette à tous
    les événements, hors du vol, des graduations et des autres marqueurs.
    """
    from cfd_trajcast.engine.artistes_ensemble import MarqueurEvenement, projeter_points

    if not scene.evenements:
        return []
    ax.apply_aspect()
    pt = ax.figure.dpi / 72.0
    trace = projeter_points(ax, scene.xyz[::max(1, len(scene.xyz) // 400)])
    demi = 0.8 * pt
    occupe: list[Rect] = [(float(x) - demi, float(y) - demi, float(x) + demi, float(y) + demi) for x, y in trace]
    occupe += _rects_maquette(ax, scene, [te for _, te in scene.evenements])
    if graduations is not None:
        occupe += graduations.rects()
    cote = (taille + 2.0) * pt
    out = []
    for k, (_, te) in enumerate(scene.evenements):
        p3 = scene.position(te)[0]
        p = projeter_points(ax, p3[None, :])[0]
        i = int(np.argmin(np.hypot(*(trace - p).T)))
        rect = placer(p, (cote, cote), normale_au_vol(trace, i), occupe, ecart=5.0 * pt, pas=3.0 * pt)
        occupe.append(rect)
        centre = np.array([(rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2])
        dx, dy = (centre - p) / pt
        m = MarqueurEvenement(ax, p3, (float(dx), float(dy)), marker=MARQUEURS_EVENEMENTS[k % 7],
                              couleur=COULEURS_EVENEMENTS[k % 7], taille=taille)
        ax.figure.add_artist(m)
        out.append((te, m))
    return out


def _poignees_evenements(scene: _Scene) -> list[Any]:
    """Entrées de légende des événements."""
    from matplotlib.lines import Line2D

    return [Line2D([], [], linestyle="none", marker=MARQUEURS_EVENEMENTS[k % 7], markersize=4.6,
                   color=COULEURS_EVENEMENTS[k % 7], markeredgecolor="black", markeredgewidth=0.4,
                   label=f"{nom} ({_secondes(te)})") for k, (nom, te) in enumerate(scene.evenements)]


def _poly_fusee(ax: Any, scene: _Scene, t: float, zorder: float) -> Any:
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # type: ignore[import-untyped,unused-ignore]

    tri, gris = scene.fusee(t)
    couleurs = np.column_stack([gris, gris, gris * 1.04, np.ones_like(gris)]).clip(0, 1)
    poly = Poly3DCollection(tri, facecolors=couleurs, edgecolors=couleurs, linewidths=0.15, zorder=zorder)
    ax.add_collection3d(poly)
    return poly


def _proxy_fusee(echelle: float) -> Any:
    from matplotlib.patches import Patch

    texte = f"Maquette (agrandie ×{_espace_fine()}{_nombre(echelle)})" if echelle > 1 else "Maquette"
    return Patch(facecolor="0.55", edgecolor="0.30", linewidth=0.5, label=texte)


def _taille_legende(fig: Any, poignees: Sequence[Any], colonnes: int) -> tuple[Any, float, float]:
    """(légende, largeur, hauteur) en pouces, sur ``colonnes`` colonnes ; posée en (0, 0)."""
    legende = fig.legend(handles=list(poignees), loc="lower left", bbox_to_anchor=(0.0, 0.0), ncol=colonnes,
                         frameon=True, fontsize=8, borderaxespad=0.0, columnspacing=1.2, handlelength=1.6,
                         handletextpad=0.5, labelspacing=0.35)
    legende.get_frame().set_linewidth(0.5)
    b = legende.get_window_extent(fig.canvas.get_renderer())
    return legende, float(b.width) / fig.dpi, float(b.height) / fig.dpi


def _legende_proposee(scene: _Scene, poses: tuple[float, ...], projection: str) -> str:
    t0, t1 = float(scene.traj.t[0]), float(scene.traj.t[-1])
    repere = ("repère NED local (origine verticale au point de départ)" if scene.params.repere == "ned_local"
              else "repère NED")
    morceaux = [f"Vue d'ensemble du vol de {_secondes(t0)} à {_secondes(t1)}, {repere}."]
    if poses:
        quand = ", ".join(_secondes(t) for t in poses)
        agrandie = f"agrandie {_nombre(scene.echelle)} fois, " if scene.echelle > 1 else ""
        morceaux.append(f"Maquette {agrandie}posée à {quand}.")
    morceaux.append("Projection orthographique, proportions vraies." if projection == "ortho"
                    else "Projection perspective, proportions vraies.")
    return " ".join(morceaux)


# -- figure fixe ------------------------------------------------------------------------
def _mettre_en_page(fig: Any, ax: Any, scene: _Scene, graduations: Graduations, poignees: Sequence[Any],
                    instants: Sequence[float], titre: str, largeur: float, hauteur_max: float) -> None:
    """Taille de la figure, place de la boîte et de la légende (pouces).

    Nombres, titres et légende ont une taille fixe, en points. La boîte prend le reste, et
    la légende va du côté qui lui en laisse le plus : à droite d'un vol haut, dessous pour un
    vol long — à droite, elle réduisait un vol horizontal au tiers de la figure.
    """
    marge, ecart = 0.05, 0.14
    marqueurs = _marqueurs(ax, scene)
    h_titre = 0.0
    if titre:
        texte = fig.text(0.0, 0.0, titre, fontsize=10, ha="center", va="top")
        h_titre = float(texte.get_window_extent().height) / fig.dpi + 0.08
    # Légende : sa taille à droite (une colonne) et dessous (autant de colonnes qu'il en tient).
    l_droite = h_droite = l_dessous = h_dessous = 0.0
    colonnes = 1
    if poignees:
        for n in range(1, len(poignees) + 1):
            legende, w, h = _taille_legende(fig, poignees, n)
            legende.remove()
            if n == 1:
                l_droite, h_droite, l_dessous, h_dessous = w, h, w, h
            elif w <= largeur - 2 * marge and h < h_dessous - 1e-6:
                colonnes, l_dessous, h_dessous = n, w, h
    boite = 0.6 * largeur
    rapport = _poser_boite(ax, 0.0, 0.0, boite) / boite
    dessous = False
    g = b = d = h = 0.0
    for _ in range(4):
        contenu = _rects_maquette(ax, scene, instants)
        for _, m in marqueurs:
            q, r = m.position_px()[1], 4.0 * fig.dpi / 72
            contenu.append((float(q[0]) - r, float(q[1]) - r, float(q[0]) + r, float(q[1]) + r))
        g, b, d, h = _debords(ax, graduations, contenu)
        en_largeur = largeur - 2 * marge - g - d
        en_hauteur = hauteur_max - 2 * marge - b - h - h_titre
        a_droite = min(en_largeur - ecart - l_droite, en_hauteur / rapport)
        en_dessous = min(en_largeur, (en_hauteur - ecart - h_dessous) / rapport)
        if poignees:
            dessous = a_droite < 0.8 * en_dessous
            boite = en_dessous if dessous else a_droite
        else:
            boite = min(en_largeur, en_hauteur / rapport)
        boite = max(boite, 0.25 * largeur)
        _poser_boite(ax, 0.0, 0.0, boite)
        for _, m in marqueurs:
            m.remove()
        marqueurs = _marqueurs(ax, scene, graduations)
    h_boite = boite * rapport
    l_vue, h_vue = g + boite + d, b + h_boite + h
    if not poignees:
        l_fig, h_fig = l_vue, h_vue
    elif dessous:
        l_fig, h_fig = max(l_vue, l_dessous), h_vue + ecart + h_dessous
    else:
        l_fig, h_fig = l_vue + ecart + l_droite, max(h_vue, h_droite)
    l_fig, h_fig = l_fig + 2 * marge, h_fig + 2 * marge + h_titre
    fig.set_size_inches(l_fig, h_fig)
    if poignees and dessous:
        x, y = (l_fig - l_vue) / 2 + g, marge + h_dessous + ecart + b
    elif poignees:
        x, y = marge + g, marge + (h_fig - h_titre - 2 * marge - h_vue) / 2 + b
    else:
        x, y = marge + g, marge + b
    _poser_boite(ax, x, y, boite)
    if poignees:
        legende, w, h_leg = _taille_legende(fig, poignees, colonnes if dessous else 1)
        ancre = ((l_fig - w) / 2, marge) if dessous else (marge + l_vue + ecart, y + h_boite / 2 - h_leg / 2)
        ancre = (ancre[0], float(np.clip(ancre[1], marge, max(marge, h_fig - h_titre - marge - h_leg))))
        legende.set_bbox_to_anchor((ancre[0] / l_fig, ancre[1] / h_fig), transform=fig.transFigure)
    if titre:
        texte.set_position((0.5, 1 - marge / h_fig))


def figure_ensemble(
    trajectoire: Trajectoire,
    maquette: Maquette,
    parametres: ParametresEnsemble | None = None,
    chemin: str | Path | None = None,
    *,
    sol_altitude: float = 0.0,
    poses: int | Sequence[float | str] | None = None,
    largeur_cm: float = 12.0,
    hauteur_max_cm: float | None = None,
    formats: Sequence[str] = FORMATS_FIGURE,
    projection: str = "ortho",
    titre: str = "",
    legende: bool = True,
) -> FigureEnsemble:
    """La vue d'ensemble en figure paper ; écrite en ``chemin``.<format> pour chaque format.

    ``poses`` : comme :func:`~cfd_trajcast.engine.schema_ensemble.schema_ensemble` (défaut :
    aux événements). ``largeur_cm`` : largeur de la figure, légende comprise ; la hauteur suit
    les proportions du vol, jusqu'à ``hauteur_max_cm`` (défaut : 1,7 fois la largeur) —
    un vol presque vertical donne alors une figure plus étroite, pas une page entière.
    ``legende`` : encadré des éléments et des événements, à droite ou dessous selon ce qui
    laisse la plus grande boîte.
    """
    cp = _cfd_plot()
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    if projection not in PROJECTIONS:
        raise ErreurFigure(f"projection : {', '.join(PROJECTIONS)}")
    inconnus = [f for f in formats if f not in FORMATS_FIGURE]
    if inconnus or not formats:
        raise ErreurFigure(f"formats : parmi {', '.join(FORMATS_FIGURE)} (reçu : {', '.join(formats) or 'aucun'})")
    if not 4 <= largeur_cm <= 40:
        raise ErreurFigure("largeur_cm : entre 4 et 40 cm")
    hauteur_max = HAUTEUR_PAR_LARGEUR * largeur_cm if hauteur_max_cm is None else float(hauteur_max_cm)
    if not 4 <= hauteur_max <= 100:
        raise ErreurFigure("hauteur_max_cm : entre 4 et 100 cm")
    params = parametres or ParametresEnsemble()
    scene = _Scene(trajectoire, maquette, params, sol_altitude, FACES_FIGURE)
    instants = _resoudre_poses(trajectoire, poses)
    if poses is None:
        instants = scene.espacer(instants)

    with cp.style_context("paper"):
        # Figure + canevas Agg, jamais pyplot : pyplot choisirait le backend Qt dès que PyQt5 est
        # installé (interface) et chargerait Qt sans en avoir besoin (cf. gui/_qt.py).
        fig = Figure(figsize=(6.0, 6.0))
        FigureCanvasAgg(fig)
        sans_mise_en_page(fig)
        ax = _axes(cp, fig, scene, (0.0, 0.0, 1.0, 1.0), projection)
        trace_sol = _decor(ax, scene)
        (ligne,) = ax.plot(*scene.xyz.T, color="black", linewidth=1.4, zorder=2.0, label="Trajectoire")
        # Maquettes, de la plus lointaine à la plus proche (ordre de dessin entre poses).
        if instants:
            positions = scene.position(np.array(instants))
            el, az = np.radians(scene.regard())
            vers_oeil = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), -np.sin(el)])
            ordre = np.argsort(positions @ vers_oeil)
            for rang, k in enumerate(ordre):
                _poly_fusee(ax, scene, instants[k], 3.0 + 0.01 * rang)
            evenements = {round(te, 6) for _, te in scene.evenements}
            for tp, p in zip(instants, positions):
                if round(tp, 6) not in evenements:
                    ax.text(p[0], p[1], p[2], f"  {_secondes(tp)}", fontsize=7, color="0.25", zorder=5.0)
        graduations = _graduer(ax, scene)
        cp.fit_box3d(ax, fill=0.95)
        poignees = [ligne, trace_sol] + ([_proxy_fusee(scene.echelle)] if instants else [])
        poignees += _poignees_evenements(scene)
        _mettre_en_page(fig, ax, scene, graduations, poignees if legende else [], instants, titre,
                        largeur_cm * _CM, hauteur_max * _CM)
        l_po, h_po = (float(v) for v in fig.get_size_inches())
        fichiers: list[Path] = []
        if chemin is not None:
            base = Path(chemin)
            if base.suffix.lower().lstrip(".") in FORMATS_FIGURE:
                base = base.with_suffix("")
            base.parent.mkdir(parents=True, exist_ok=True)
            for fmt in formats:
                # Pas de with_suffix : « vol_M0.85 » perdrait son « .85 ».
                sortie = base.parent / f"{base.name}.{fmt}"
                # bbox_inches explicite : le style paper rogne (« tight »), ici tout est déjà au format.
                fig.savefig(sortie, format=fmt, dpi=dpi_png(l_po, h_po), bbox_inches=fig.bbox_inches)
                fichiers.append(sortie)
        taille = (l_po / _CM, h_po / _CM)
    return FigureEnsemble(
        fichiers=tuple(fichiers), poses=instants, echelle=scene.echelle, repere=params.repere,
        projection=projection, legende=_legende_proposee(scene, instants, projection),
        taille_cm=(float(taille[0]), float(taille[1])),
    )


# -- animation ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MiseEnPageAnimation:
    """Format et placement de l'animation, en pouces : ``dpi`` fixe l'échelle des textes.

    ``boite`` : coin bas-gauche et largeur de la boîte projetée ; ``panneau`` : abscisse du
    panneau de droite ; ``pas`` : interligne de la liste des événements, ``corps`` son corps (pt).
    """

    largeur: float
    hauteur: float
    dpi: float
    boite: tuple[float, float, float]
    panneau: float
    pas: float = 0.30
    corps: float = 10.0

    @property
    def pixels(self) -> tuple[int, int]:
        return round(self.largeur * self.dpi), round(self.hauteur * self.dpi)


#: Hauteur de référence de l'animation (pouces) : les corps de texte sont pensés pour elle.
HAUTEUR_ANIMATION = 5.4
#: Panneau : du haut de l'image (titre exclu) au premier événement, et marge du bas (pouces).
_PANNEAU_HAUT, _PANNEAU_BAS = 1.95, 0.42


def _textes_panneau(scene: _Scene, vitesse_max: float, altitude_max: float, corps: float,
                    ) -> list[tuple[str, float, float]]:
    """Les textes les plus larges du panneau : (texte, corps, retrait en pouces)."""
    t_fin = float(scene.traj.t[-1])
    textes = [(f"t = {_secondes(t_fin)}", 16.0, 0.0),
              (f"Altitude   {_nombre(altitude_max)} m", 10.0, 0.0),
              (f"Vitesse    {_nombre(vitesse_max)} m/s", 10.0, 0.0),
              ("Événements", 10.0, 0.0)]
    textes += [(f"{nom} — {_secondes(te)}", corps, 0.22) for nom, te in scene.evenements]
    if scene.echelle > 1:
        textes.append((f"Maquette agrandie ×{_espace_fine()}{_nombre(scene.echelle)}", 8.0, 0.0))
    return textes


def _format_animation(cp: Any, scene: _Scene, reference: tuple[int, int], titre: str, vitesse_max: float,
                      altitude_max: float, ajuster: bool) -> MiseEnPageAnimation:
    """Où vont la boîte et le panneau, et — ``ajuster`` — le format de l'image.

    ``reference`` est le cadre. La boîte prend toute la hauteur, ou toute la largeur que lui
    laisse le panneau ; en format automatique, l'image est ensuite rognée à ce contenu : un
    vol vertical y perd de la largeur, un vol long de la hauteur (la moitié au plus).
    """
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    dpi = reference[1] / HAUTEUR_ANIMATION
    l_ref, h_ref = reference[0] / dpi, HAUTEUR_ANIMATION
    marge = 0.14
    h_titre = 0.36 if titre else 0.0
    n = len(scene.evenements)
    # La liste des événements se resserre (et rapetisse) pour tenir au-dessus de la note du bas.
    place = h_ref - h_titre - _PANNEAU_HAUT - _PANNEAU_BAS
    pas = min(0.30, place / max(n, 1))
    corps = float(np.clip(pas * 72 * 0.62, 5.0, 10.0))
    with cp.style_context("paper"):
        fig = Figure(figsize=(h_ref, h_ref), dpi=dpi)
        FigureCanvasAgg(fig)
        sans_mise_en_page(fig)
        ax = _axes(cp, fig, scene, (0.0, 0.0, 1.0, 1.0), "ortho")
        graduations = _graduer(ax, scene)
        cp.fit_box3d(ax, fill=0.95)
        l_panneau = max(fig.text(0, 0, texte, fontsize=c).get_window_extent().width / dpi + retrait
                        for texte, c, retrait in _textes_panneau(scene, vitesse_max, altitude_max, corps))
        l_titre = (fig.text(0, 0, titre, fontsize=12, fontfamily=cp.TITLE_FONT).get_window_extent().width / dpi
                   if titre else 0.0)
        # La maquette passe partout le long du vol : ses débords se mesurent à quelques instants.
        instants = np.linspace(float(scene.traj.t[0]), float(scene.traj.t[-1]), 12)
        boite = 3.0
        rapport = _poser_boite(ax, 0.0, 0.0, boite) / boite
        g = b = d = h = 0.0
        for _ in range(3):
            g, b, d, h = _debords(ax, graduations, _rects_maquette(ax, scene, [float(t) for t in instants]))
            en_largeur = l_ref - 4 * marge - g - d - l_panneau
            en_hauteur = h_ref - 2 * marge - h_titre - b - h
            boite = max(0.5, min(en_largeur, en_hauteur / rapport))
            _poser_boite(ax, 0.0, 0.0, boite)
    l_vue, h_vue = g + boite + d, b + boite * rapport + h
    largeur, hauteur = l_ref, h_ref
    if ajuster:
        largeur = min(l_ref, max(l_vue + l_panneau + 4 * marge, l_titre + 2 * marge))
        h_panneau = _PANNEAU_HAUT + pas * n + _PANNEAU_BAS
        hauteur = min(h_ref, max(max(h_vue + 2 * marge, h_panneau) + h_titre, h_ref / 2))
        # Dimensions paires (yuv420p).
        largeur, hauteur = (2 * np.ceil(v * dpi / 2 - 1e-6) / dpi for v in (largeur, hauteur))
    panneau = largeur - l_panneau - marge
    x = marge + (panneau - 2 * marge - l_vue) / 2 + g
    y = (hauteur - h_titre - h_vue) / 2 + b
    return MiseEnPageAnimation(largeur=float(largeur), hauteur=float(hauteur), dpi=float(dpi),
                               boite=(float(x), float(y), float(boite)), panneau=float(panneau),
                               pas=float(pas), corps=corps)


def _troncon_animation(chemin: str, instants: Sequence[float], *, processus: int, tenir_fin: bool,
                       trajectoire: Trajectoire, maquette: Maquette, parametres: ParametresEnsemble | None,
                       **arguments: Any) -> AnimationEnsemble:
    """Un tronçon de l'animation, dans un processus de :func:`~cfd_trajcast.engine.parallele.par_troncons`."""
    return animation_ensemble(trajectoire, maquette, parametres, chemin, instants, processus=processus,
                              tenir_fin=tenir_fin, **arguments)


def animation_ensemble(
    trajectoire: Trajectoire,
    maquette: Maquette,
    parametres: ParametresEnsemble | None,
    chemin: str | Path,
    instants: Sequence[float] | Tableau,
    *,
    ips: float = 30.0,
    resolution: tuple[int, int] = (1920, 1080),
    sol_altitude: float = 0.0,
    titre: str = "",
    crf: int = 18,
    progression: Callable[[int, int], None] | None = None,
    ajuster: bool = False,
    processus: int | None = None,
    tenir_fin: bool = True,
    mise_en_page: MiseEnPageAnimation | None = None,
) -> AnimationEnsemble:
    """La figure de la vue d'ensemble, animée : MP4 sans rendu 3D.

    ``instants`` : instant de vol de chaque image (ceux de la vidéo rendue :
    :func:`~cfd_trajcast.core.temps.instants_de_vol`, ralentis compris). La trajectoire se
    trace au fil du vol (le reste en gris clair), la maquette la parcourt avec son
    attitude, les événements s'allument quand ils sont atteints, et un panneau à droite
    donne l'instant, l'altitude et la vitesse.

    ``ajuster`` : format automatique — ``resolution`` n'est plus qu'un cadre, dont l'image
    prend la largeur ou la hauteur que demande son contenu. ``processus`` : convention de
    :mod:`~cfd_trajcast.engine.parallele` (tous les cœurs sauf un par défaut ; chaque image ne
    dépend que de son instant, la vidéo se fabrique par tronçons). ``tenir_fin`` : une seconde de pause sur la dernière image.
    """
    from cfd_trajcast.engine.parallele import par_troncons

    cp = _cfd_plot()
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D

    t_vol = np.asarray(instants, dtype=float)
    if t_vol.ndim != 1 or len(t_vol) < 1:
        raise ErreurFigure("animation : au moins un instant")
    params = parametres or ParametresEnsemble()
    scene = _Scene(trajectoire, maquette, params, sol_altitude, FACES_ANIMATION)
    fps = max(1, round(ips))
    chemin = Path(chemin)
    t_dense = np.linspace(float(trajectoire.t[0]), float(trajectoire.t[-1]), 2000)
    vitesse_max = float(np.max(np.linalg.norm(trajectoire.vitesse_a(t_dense), axis=1)))
    altitude_max = float(np.max(trajectoire.etat(t_dense)[0][:, 2]))
    if mise_en_page is None:
        mise_en_page = _format_animation(cp, scene, resolution, titre, vitesse_max, altitude_max, ajuster)
        resolution = mise_en_page.pixels

    en_parallele = par_troncons(
        _troncon_animation, chemin, [float(t) for t in t_vol], processus=processus, taille=resolution,
        progression=progression, trajectoire=trajectoire, maquette=maquette, parametres=params, ips=ips,
        resolution=resolution, sol_altitude=sol_altitude, titre=titre, crf=crf, mise_en_page=mise_en_page,
    )
    if en_parallele is not None:
        from cfd_trajcast.engine.encodage import sonder_video

        info = sonder_video(chemin)
        return AnimationEnsemble(chemin=chemin, images=info.n_images, ips=fps, duree=info.n_images / fps,
                                 taille=(info.largeur, info.hauteur), encodeur="ffmpeg-stream",
                                 repere=params.repere, processus=en_parallele[0])

    largeur_px, _ = resolution
    mp = mise_en_page
    with cp.style_context("paper"):
        fig = Figure(figsize=(mp.largeur, mp.hauteur), dpi=mp.dpi)
        FigureCanvasAgg(fig)
        sans_mise_en_page(fig)
        ax = _axes(cp, fig, scene, (0.0, 0.0, 1.0, 1.0), "ortho")
        graduations = _graduer(ax, scene)
        cp.fit_box3d(ax, fill=0.95)
        _poser_boite(ax, *mp.boite)
        _decor(ax, scene)
        chemin_vol = cp.PathReveal(
            ax, scene.t, *scene.xyz.T,
            ghost_kw={"color": "0.80", "linewidth": 1.0, "zorder": 1.8},
            trail_kw={"color": "black", "linewidth": 1.6, "zorder": 2.0},
            head_kw={"marker": "", "zorder": 2.1},
        )
        marqueurs = _marqueurs(ax, scene, graduations)
        for _, m in marqueurs:
            m.set_visible(False)
        fusee = _poly_fusee(ax, scene, float(t_vol[0]), 3.0)

        def ecrire(x: float, y: float, texte: str, corps: float, **options: Any) -> Any:
            """Texte de la figure, en pouces depuis le coin bas-gauche."""
            return fig.text(x / mp.largeur, y / mp.hauteur, texte, fontsize=corps, **options)

        haut = mp.hauteur - 0.12
        if titre:
            ecrire(0.14, haut, titre, 12, va="top", fontfamily=cp.TITLE_FONT)
            haut -= 0.36

        # Panneau de droite : instant, altitude, vitesse, puis les événements atteints.
        x0 = mp.panneau
        horloge = ecrire(x0, haut - 0.10, "", 16, va="top")
        lignes = ecrire(x0, haut - 0.60, "", 10, va="top", linespacing=1.6)
        etiquettes = []
        y0 = haut + 0.12 - _PANNEAU_HAUT
        for k, (nom, te) in enumerate(scene.evenements):
            y = y0 - mp.pas * (k + 0.5)
            point = Line2D([(x0 + 0.06) / mp.largeur], [y / mp.hauteur], transform=fig.transFigure, linestyle="none",
                           marker=MARQUEURS_EVENEMENTS[k % 7], markersize=0.6 * mp.corps,
                           color=COULEURS_EVENEMENTS[k % 7], markeredgecolor="black", markeredgewidth=0.5)
            fig.add_artist(point)
            texte = ecrire(x0 + 0.22, y, f"{nom} — {_secondes(te)}", mp.corps, va="center")
            etiquettes.append((te, point, texte))
        if scene.evenements:
            ecrire(x0, y0 + 0.06, "Événements", 10, color="0.35")
        if scene.echelle > 1:
            ecrire(x0, 0.14, f"Maquette agrandie ×{_espace_fine()}{_nombre(scene.echelle)}", 8, color="0.40")

        vitesses = trajectoire.vitesse_a(t_vol)
        altitudes = trajectoire.etat(t_vol)[0][:, 2]
        with cp.animate(fig, chemin, fps=fps, width_px=largeur_px, hold_first=0.0,
                        hold_last=1.0 if tenir_fin else 0.0, crf=crf) as anim:
            for k, t in enumerate(t_vol):
                chemin_vol.update(float(t))
                tri, gris = scene.fusee(float(t))
                couleurs = np.column_stack([gris, gris, gris * 1.04, np.ones_like(gris)]).clip(0, 1)
                fusee.set_verts(tri)
                fusee.set_facecolor(couleurs)
                fusee.set_edgecolor(couleurs)
                for te, m in marqueurs:
                    m.set_visible(bool(t >= te - 1e-9))
                for te, point, texte in etiquettes:
                    atteint = bool(t >= te - 1e-9)
                    point.set_alpha(1.0 if atteint else 0.25)
                    texte.set_color("black" if atteint else "0.70")
                horloge.set_text(f"t = {_secondes(float(t))}")
                lignes.set_text(f"Altitude   {_nombre(float(altitudes[k]))} m\n"
                                f"Vitesse    {_nombre(float(np.linalg.norm(vitesses[k])))} m/s")
                anim.capture()
                if progression is not None:
                    progression(k + 1, len(t_vol))
    resultat = anim.result
    assert resultat is not None
    return AnimationEnsemble(
        chemin=resultat.paths[0], images=resultat.n_frames, ips=fps, duree=resultat.duration_s,
        taille=resultat.size_px, encodeur=resultat.backend, repere=params.repere,
    )


def ombrer(triangles_trace: Tableau) -> Tableau:
    """Couleurs RGBA ``(n, 4)`` des triangles (coordonnées tracées) : Lambert à deux faces, en gris."""
    tri = np.asarray(triangles_trace, dtype=float)[..., [1, 0, 2]]  # retour en NED pour la lumière
    normales = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n = np.linalg.norm(normales, axis=1)
    normales = normales / np.where(n > 0, n, 1.0)[:, None]
    gris = 0.30 + 0.55 * np.abs(normales @ _LUMIERE) ** 1.2
    return np.column_stack([gris, gris, gris * 1.04, np.ones_like(gris)]).clip(0, 1)


# Noms publics des briques de la scène, pour la vue interactive (engine/vue3d_mpl.py).
SceneEnsemble = _Scene
axes_ensemble = _axes
graduer_ensemble = _graduer
decor_ensemble = _decor
marqueurs_ensemble = _marqueurs
en_trace = _trace
nombre_fr = _nombre
