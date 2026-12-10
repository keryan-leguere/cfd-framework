"""Décor 2D de la vue d'ensemble rendue en 3D : graduations, titres d'axes, événements, échelle.

La caméra de la vue d'ensemble est **fixe** : tout ce qui est texte se calcule et se
dessine une fois, en un calque RGBA posé ensuite sur chaque image. Ce qui reste en 3D
(VTK) est ce qui doit se cacher derrière le vol ou passer devant : sol, boîte et grilles
du fond, trace, trajet parcouru, maquette.

Pourquoi ne pas laisser VTK écrire : ses graduations sont à l'anglo-saxonne
(« -8000 »), sa police est fixe, ses étiquettes se chevauchent, et sous VTK < 9.6
(la dernière roue pour Python 3.9) ses textes d'axes sont en **3D**, donc flous. Ici,
comme dans le schéma SVG et la figure : DejaVu Sans, nombres à la française (espace
fine, vrai signe moins), textes **mesurés** et posés sans chevauchement — même choix
d'arêtes graduées que le schéma (:mod:`cfd_trajcast.engine.schema_ensemble`).

Le calque est dessiné à la résolution du rendu suréchantillonné, puis réduit avec lui :
traits et textes y gagnent le même anticrénelage que la scène.

Ce module sert aussi à **dimensionner** la vidéo de la vue d'ensemble seule
(:func:`taille_naturelle`) : la largeur — ou la hauteur, pour un vol long — que demandent la
boîte, ses graduations et ses étiquettes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Union

import numpy as np
from numpy.typing import NDArray

from cfd_trajcast.core import rotations as rot
from cfd_trajcast.core.camera import (
    ENU_VERS_NED,
    BoiteEnsemble,
    ParametresEnsemble,
    boite_ensemble,
    cadre_ensemble,
    echelle_ensemble,
    glisser_sur_plan,
    ned_ensemble,
    origine_ensemble,
    projeter,
    titres_axes_ensemble,
)
from cfd_trajcast.engine.etiquettes import (
    Rect,
    attache,
    emprises,
    espacer_valeurs,
    normale_au_vol,
    placer,
    valeurs_graduees,
)
from cfd_trajcast.engine.montage import Calque
from cfd_trajcast.engine.scene import THEMES_ENSEMBLE, Scene
from cfd_trajcast.engine.schema_ensemble import _coin, _faces_du_fond, _nombre, _secondes

__all__ = [
    "CORPS_EVENEMENT",
    "CORPS_GRADUATION",
    "CORPS_NOTE",
    "CORPS_TITRE_AXE",
    "COTE_MAX_RENDU",
    "CameraEcran",
    "Decor",
    "Disque",
    "Ensemble3D",
    "Texte",
    "Trait",
    "construire_decor",
    "melange",
    "mesurer",
    "pose_maquette",
    "preparer_ensemble",
    "rasteriser",
    "reduire",
    "segments_boite",
    "surechantillonnage",
    "taille_naturelle",
    "unite",
]

Tableau = NDArray[np.float64]

#: Espace fine insécable (U+202F) : DejaVu Sans l'a.
_FINE = "\u202f"
#: Corps des textes, en pixels d'une image de 1080 lignes (proportionnels au-delà).
CORPS_GRADUATION = 19.0
CORPS_TITRE_AXE = 22.0
CORPS_EVENEMENT = 18.0
CORPS_NOTE = 17.0
#: Marge autour du contenu quand la vidéo est dimensionnée sur lui (px à 1080 lignes).
MARGE_CONTENU = 18.0


@dataclass(frozen=True)
class CameraEcran:
    """La caméra VTK de la vue, et la taille de l'image en pixels : projette du NED à l'écran."""

    position: Tableau
    vise: Tableau
    haut: Tableau
    champ: float
    largeur: int
    hauteur: int

    def __call__(self, points_ned: Tableau) -> Tableau:
        xy, _ = projeter(points_ned, self.position, self.vise, self.haut, self.champ, self.largeur, self.hauteur)
        return xy


@dataclass(frozen=True)
class Ensemble3D:
    """Ce que la vue d'ensemble montre, en NED : la même chose pour VTK et pour le décor."""

    origine: Tableau
    trace: Tableau
    boite: BoiteEnsemble
    camera: CameraEcran
    evenements: tuple[tuple[str, float, Tableau], ...]
    titres: tuple[str, str, str]
    #: Silhouettes (pixels) de la maquette posée à chaque événement : les étiquettes les évitent.
    silhouettes: tuple[Rect, ...] = ()


def pose_maquette(sommets: Tableau, position_ned: Tableau, attitude: Tableau, echelle: float,
                  sol: float) -> tuple[Tableau, Tableau]:
    """(rotation × échelle, translation) corps → NED de la maquette agrandie, qui glisse sur
    son axe pour ne pas passer sous le plan horizontal (:func:`~cfd_trajcast.core.camera.glisser_sur_plan`)."""
    r = ENU_VERS_NED @ rot.vers_matrice(attitude)
    axe = r[:, 0]
    x = echelle * np.asarray(sommets)[:, 0]
    position = np.asarray(position_ned, dtype=float)
    glisse = glisser_sur_plan(sol - float(position[2]), -float(axe[2]), float(x.min()), float(x.max()))
    return np.asarray(echelle * r, dtype=float), position + glisse * axe


def preparer_ensemble(scene: Scene, params: ParametresEnsemble, taille: tuple[int, int]) -> Ensemble3D:
    """Origine, tracé NED, boîte graduée et caméra de la vue d'ensemble pour une image ``taille``."""
    if scene.trace is None:
        raise ValueError("la vue d'ensemble demande le tracé du vol dans la scène")
    largeur, hauteur = taille
    origine = origine_ensemble(scene.trace, params.repere)
    trace = ned_ensemble(scene.trace, origine)
    boite = boite_ensemble(scene.trace, scene.style.sol_altitude, origine, params.plan)
    position, vise, haut = cadre_ensemble(scene.trace, params, largeur / hauteur, (boite.bas, boite.haut))
    camera = CameraEcran(position, vise, haut, float(params.champ), largeur, hauteur)
    instants = scene.instants_evenements or tuple(float("nan") for _ in scene.evenements)
    evenements = tuple(
        (nom, float(t), ned_ensemble(np.array(pos, dtype=float), origine))
        for (nom, pos), t in zip(scene.evenements, instants)
    )
    silhouettes: list[Rect] = []
    if scene.trace_t is not None and scene.trace_attitudes is not None:
        sommets = np.asarray(scene.maquette.sommets, dtype=float)
        sommets = sommets[::max(1, len(sommets) // 3000)]
        echelle = echelle_ensemble(scene.trace, scene.maquette.taille, params)
        for _, t, p in evenements:
            if np.isfinite(t):
                k = int(np.argmin(np.abs(scene.trace_t - t)))
                m, centre = pose_maquette(sommets, p, scene.trace_attitudes[k], echelle, boite.sol)
                silhouettes += emprises(camera(centre + sommets @ m.T))
    return Ensemble3D(origine=origine, trace=trace, boite=boite, camera=camera, evenements=evenements,
                      titres=titres_axes_ensemble(params.repere), silhouettes=tuple(silhouettes))


def segments_boite(boite: BoiteEnsemble, camera: Tableau) -> tuple[Tableau, Tableau]:
    """Segments 3D (NED) de la boîte graduée vue de ``camera`` : ``(grilles, aretes)``, chacun
    ``(n, 2, 3)`` — grilles aux graduations des faces du fond, puis les douze arêtes."""
    fond = _faces_du_fond(boite, np.asarray(camera, dtype=float))
    grilles = []
    for axe, cote in sorted(fond):
        autres = [i for i in range(3) if i != axe]
        for a, b in (autres, autres[::-1]):
            for v in boite.graduations(a):
                p0 = np.empty(3)
                p0[axe] = (boite.bas, boite.haut)[cote][axe]
                p0[a] = v
                p1 = p0.copy()
                p0[b], p1[b] = boite.bas[b], boite.haut[b]
                grilles.append((p0, p1))
    aretes = []
    for axe in range(3):
        autres = [i for i in range(3) if i != axe]
        for ca in (0, 1):
            for cb in (0, 1):
                c0, c1 = [0, 0, 0], [0, 0, 0]
                c0[autres[0]] = c1[autres[0]] = ca
                c0[autres[1]] = c1[autres[1]] = cb
                c1[axe] = 1
                aretes.append((_coin(boite, c0), _coin(boite, c1)))
    return np.asarray(grilles, dtype=float).reshape(-1, 2, 3), np.asarray(aretes, dtype=float).reshape(-1, 2, 3)


def melange(couleur: str, fond: str, part: float) -> str:
    """``part`` de ``couleur`` sur ``fond`` (``"#rrggbb"``) : un trait opaque qui a l'air estompé."""
    a = np.array([int(couleur[i:i + 2], 16) for i in (1, 3, 5)], dtype=float)
    b = np.array([int(fond[i:i + 2], 16) for i in (1, 3, 5)], dtype=float)
    r, g, bl = (int(v) for v in np.clip(np.round(part * a + (1 - part) * b), 0, 255))
    return f"#{r:02x}{g:02x}{bl:02x}"


# -- primitives ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Trait:
    """Segment, épaisseur en pixels."""

    x0: float
    y0: float
    x1: float
    y1: float
    couleur: str
    epaisseur: float


@dataclass(frozen=True)
class Disque:
    """Pastille pleine cerclée."""

    x: float
    y: float
    rayon: float
    couleur: str
    bord: str
    epaisseur: float


@dataclass(frozen=True)
class Texte:
    """Texte centré en ``(x, y)`` ; ``angle`` en degrés, sens trigonométrique à l'écran.
    ``fond`` : cartouche arrondi de ``marge`` pixels autour du texte (horizontal seulement)."""

    x: float
    y: float
    texte: str
    corps: float
    couleur: str
    angle: float = 0.0
    fond: str | None = None
    opacite_fond: float = 0.88
    bord: str | None = None
    marge: float = 0.0


Element = Union[Trait, Disque, Texte]


@lru_cache(maxsize=64)
def _police(taille: int) -> Any:
    from PIL import ImageFont

    from cfd_trajcast.engine.telemetrie import chemin_police

    return ImageFont.truetype(str(chemin_police()), taille)


def mesurer(texte: str, corps: float) -> tuple[float, float]:
    """(largeur, hauteur) en pixels d'une ligne de texte en DejaVu Sans de ``corps`` pixels."""
    police = _police(max(1, round(corps)))
    montant, descendant = police.getmetrics()
    return float(police.getlength(texte)), float(montant + descendant)


def _rect_texte(t: Texte) -> Rect:
    """Rectangle occupé par un texte horizontal (cartouche compris)."""
    w, h = mesurer(t.texte, t.corps)
    mx, my = (t.marge, 0.45 * t.marge) if t.fond is not None else (0.0, 0.0)
    return (t.x - w / 2 - mx, t.y - h / 2 - my, t.x + w / 2 + mx, t.y + h / 2 + my)


def _rect_tourne(t: Texte) -> Rect:
    """Emprise d'un texte tourné : la boîte alignée qui contient ses quatre coins."""
    w, h = mesurer(t.texte, t.corps)
    a = np.radians(t.angle)
    c, s = abs(np.cos(a)), abs(np.sin(a))
    demi_l, demi_h = (w * c + h * s) / 2, (w * s + h * c) / 2
    return (t.x - demi_l, t.y - demi_h, t.x + demi_l, t.y + demi_h)


@dataclass
class Decor:
    """Les primitives du décor, ce qu'elles occupent, et l'emprise du contenu (note exclue)."""

    elements: list[Element] = field(default_factory=list)
    occupe: list[Rect] = field(default_factory=list)
    emprise: list[float] = field(default_factory=lambda: [np.inf, np.inf, -np.inf, -np.inf])

    def couvrir(self, x0: float, y0: float, x1: float, y1: float) -> None:
        e = self.emprise
        e[0], e[1], e[2], e[3] = min(e[0], x0), min(e[1], y0), max(e[2], x1), max(e[3], y1)

    def couvrir_points(self, xy: Tableau) -> None:
        finis = xy[np.isfinite(xy).all(axis=1)]
        if len(finis):
            self.couvrir(*finis.min(axis=0), *finis.max(axis=0))

    def libre(self, rect: Rect, ecart: float = 0.0) -> bool:
        """Le rectangle, élargi de ``ecart``, ne recouvre rien de ce qui est déjà posé."""
        x0, y0, x1, y1 = rect[0] - ecart, rect[1] - ecart, rect[2] + ecart, rect[3] + ecart
        return all(x1 <= a0 or x0 >= a1 or y1 <= b0 or y0 >= b1 for a0, b0, a1, b1 in self.occupe)

    def poser(self, element: Element, rect: Rect | None = None, *, occuper: bool = True,
              compter: bool = True) -> None:
        self.elements.append(element)
        if rect is not None:
            if occuper:
                self.occupe.append(rect)
            if compter:
                self.couvrir(*rect)


# -- mise en page -------------------------------------------------------------------------
def _graduations(d: Decor, e: Ensemble3D, th: dict[str, str], u: float) -> None:
    """Graduations et titres sur une arête de silhouette par axe : la plus basse à l'écran pour
    Nord et Est, la plus à gauche pour Bas (comme le schéma SVG)."""
    boite, cam = e.boite, e.camera
    fond = _faces_du_fond(boite, cam.position)
    aretes = []
    aretes3d: list[Tableau] = []
    for axe in range(3):
        autres = [i for i in range(3) if i != axe]
        for ca in (0, 1):
            for cb in (0, 1):
                c0, c1 = [0, 0, 0], [0, 0, 0]
                c0[autres[0]] = c1[autres[0]] = ca
                c0[autres[1]] = c1[autres[1]] = cb
                c1[axe] = 1
                aretes.append((axe, (ca, cb), cam(np.array([_coin(boite, c0), _coin(boite, c1)]))))
                aretes3d.append(_coin(boite, c0))
    centre_ecran = cam(((boite.bas + boite.haut) / 2)[None, :])[0]
    corps, corps_titre = CORPS_GRADUATION * u, CORPS_TITRE_AXE * u
    trait, longueur_trait, ecart = max(1.0, 1.4 * u), 8.0 * u, 5.0 * u
    for axe in (2, 0, 1):  # Bas d'abord : son 0 (le plan horizontal) reste affiché
        autres = [i for i in range(3) if i != axe]
        candidates = [(cotes, seg, p3) for (a, cotes, seg), p3 in zip(aretes, aretes3d) if a == axe
                      and ((autres[0], cotes[0]) in fond) != ((autres[1], cotes[1]) in fond)]
        if not candidates:
            candidates = [(cotes, seg, p3) for (a, cotes, seg), p3 in zip(aretes, aretes3d) if a == axe]
        if axe == 2:
            _, seg, origine3d = min(candidates, key=lambda c: float(c[1][:, 0].mean()))
        else:
            _, seg, origine3d = max(candidates, key=lambda c: float(c[1][:, 1].mean()))
        direction = seg[1] - seg[0]
        longueur = float(np.hypot(*direction))
        if not np.isfinite(longueur) or longueur < 1e-6:
            continue
        tangente = direction / longueur
        normale = np.array([-tangente[1], tangente[0]])
        if (seg.mean(axis=0) - centre_ecran) @ normale < 0:
            normale = -normale
        debord = 0.0  # ce que les étiquettes occupent le long de la normale
        valeurs = valeurs_graduees(boite, axe)
        decimales = max(0, int(np.ceil(-np.log10(valeurs[1] - valeurs[0]) - 1e-9))) if len(valeurs) > 1 else 0
        textes = [_nombre(float(v), decimales) for v in valeurs]
        tailles = [mesurer(texte, corps) for texte in textes]
        # En perspective, le milieu d'une arête n'est pas au milieu de son image : on projette.
        points = np.repeat(origine3d[None, :], len(valeurs), axis=0)
        points[:, axe] = valeurs
        pieds = cam(points)
        for k in espacer_valeurs(valeurs, pieds, tailles, 0.45 * corps):
            pied, texte, (w, h) = pieds[k], textes[k], tailles[k]
            dans_normale = abs(normale[0]) * w / 2 + abs(normale[1]) * h / 2
            centre = pied + (longueur_trait + ecart + dans_normale) * normale
            rect = (centre[0] - w / 2, centre[1] - h / 2, centre[0] + w / 2, centre[1] + h / 2)
            if not d.libre(rect, ecart=0.15 * corps):
                continue  # le coin commun à deux axes porte déjà la graduation de l'autre
            bout = pied + longueur_trait * normale
            d.poser(Trait(float(pied[0]), float(pied[1]), float(bout[0]), float(bout[1]), th["grille"], trait))
            d.poser(Texte(float(centre[0]), float(centre[1]), texte, corps, th["grille"]), rect)
            debord = max(debord, 2 * dans_normale)
        # Titre de l'axe, le long de l'arête, au-delà des graduations.
        _, h_titre = mesurer(e.titres[axe], corps_titre)
        milieu = seg.mean(axis=0) + (longueur_trait + ecart + debord + 0.6 * corps + h_titre / 2) * normale
        # Lisible : jamais à l'envers ; un titre (presque) vertical se lit de bas en haut.
        angle = -float(np.degrees(np.arctan2(tangente[1], tangente[0])))
        if angle > 100:
            angle -= 180
        elif angle <= -80:
            angle += 180
        titre = Texte(float(milieu[0]), float(milieu[1]), e.titres[axe], corps_titre, th["texte"], angle=angle)
        d.poser(titre, _rect_tourne(titre))


def _evenements(d: Decor, e: Ensemble3D, th: dict[str, str], u: float) -> None:
    """Un point discret sur le vol, et « nom · instant » à côté, relié par un trait fin.

    L'étiquette s'écarte de la maquette (silhouette à chaque événement), du vol, des
    graduations et des autres étiquettes : la fusée reste visible quand elle y passe.
    """
    if not e.evenements:
        return
    cam = e.camera
    corps, rayon, marge = CORPS_EVENEMENT * u, 3.2 * u, 5.0 * u
    trace = cam(e.trace[::max(1, len(e.trace) // 400)])
    demi = 2.5 * u
    occupe: list[Rect] = [(float(x) - demi, float(y) - demi, float(x) + demi, float(y) + demi)
                          for x, y in trace if np.isfinite(x) and np.isfinite(y)]
    occupe += [*e.silhouettes, *d.occupe]

    def dedans(r: Rect) -> bool:
        return r[0] >= 0 and r[1] >= 0 and r[2] <= cam.largeur and r[3] <= cam.hauteur

    for nom, t, p in e.evenements:
        point = cam(p[None, :])[0]
        texte = f"{nom} · {_secondes(t)}" if np.isfinite(t) else nom
        w, h = mesurer(texte, corps)
        i = int(np.argmin(np.hypot(*(trace - point).T)))
        rect = placer(point, (w + 2 * marge, h + 0.9 * marge), normale_au_vol(trace, i), occupe,
                      ecart=16.0 * u, pas=9.0 * u, dedans=dedans)
        occupe.append(rect)
        bout = attache(rect, point)
        d.poser(Trait(float(point[0]), float(point[1]), float(bout[0]), float(bout[1]), th["evenement"],
                      max(1.0, 1.1 * u)), occuper=False)
        d.poser(Disque(float(point[0]), float(point[1]), rayon, th["evenement"], th["fond"], max(1.0, 0.8 * u)),
                (float(point[0]) - rayon, float(point[1]) - rayon, float(point[0]) + rayon, float(point[1]) + rayon))
        d.poser(Texte((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2, texte, corps, th["texte"], fond=th["fond"],
                      opacite_fond=0.75, marge=marge), rect)


def _note_echelle(d: Decor, cam: CameraEcran, echelle: float, th: dict[str, str], u: float) -> None:
    """« Maquette agrandie × n » dans le premier coin libre, en bas d'abord (hors emprise du contenu)."""
    texte = f"Maquette agrandie ×{_FINE}{_nombre(echelle)}"
    corps = CORPS_NOTE * u
    w, h = mesurer(texte, corps)
    m = 14.0 * u
    droite, gauche, bas, haut = cam.largeur - m - w / 2, m + w / 2, cam.hauteur - m - h / 2, m + h / 2
    coins = [(droite, bas), (gauche, bas), (droite, haut), (gauche, haut), (droite, bas)]
    for cx, cy in coins:
        rect = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
        if d.libre(rect, ecart=2 * u):
            break
    d.poser(Texte(float(cx), float(cy), texte, corps, th["grille"]), rect, compter=False)


def unite(largeur: float, hauteur: float) -> float:
    """Échelle des textes et des traits : 1 pour une image de 1080 lignes **ou** de 1920 colonnes.

    La hauteur seule rendait illisible l'image basse et large d'un vol long.
    """
    return max(hauteur / 1080, largeur / 1920)


def construire_decor(e: Ensemble3D, theme: str, *, echelle: float = 1.0, note: bool = True,
                     u: float | None = None) -> Decor:
    """Toutes les primitives du décor de la vue ``e`` (coordonnées de l'image de la caméra) ;
    ``u`` : échelle des textes (:func:`unite` par défaut)."""
    th = THEMES_ENSEMBLE[theme]
    u = unite(e.camera.largeur, e.camera.hauteur) if u is None else u
    d = Decor()
    b = e.boite
    coins = np.array([_coin(b, (i, j, k)) for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    d.couvrir_points(e.camera(coins))
    _graduations(d, e, th, u)
    _evenements(d, e, th, u)
    if note and echelle > 1:
        _note_echelle(d, e.camera, echelle, th, u)
    return d


def _cote_naturel(scene: Scene, params: ParametresEnsemble, taille: tuple[int, int], u: float, axe: int) -> float:
    """Côté (px) que demande le contenu de la vue le long de ``axe`` (0 largeur, 1 hauteur).

    La caméra est centrée sur la boîte : c'est le double du plus grand débord du contenu de
    part et d'autre du centre, plus une marge — et au moins le côté de la boîte divisé par
    ``cadrage``, pour que le cadrage ne réduise pas la vue.
    """
    e = preparer_ensemble(scene, params, taille)
    d = construire_decor(e, scene.style.ensemble_theme, note=False, u=u)
    centre = taille[axe] / 2
    demi = max(centre - d.emprise[axe], d.emprise[axe + 2] - centre) + MARGE_CONTENU * u
    b = e.boite
    coins = np.array([_coin(b, (i, j, k)) for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    boite_px = float(np.ptp(e.camera(coins)[:, axe])) / params.cadrage
    return max(2 * demi, boite_px, 64.0)


def taille_naturelle(scene: Scene, params: ParametresEnsemble, cadre: tuple[int, int],
                     bande: float = 0.0) -> tuple[int, int]:
    """(largeur, hauteur) paires que demande la vue d'ensemble, au plus ``cadre``.

    Un vol haut prend toute la hauteur et la largeur qu'il lui faut ; un vol long, toute la
    largeur et la hauteur qu'il lui faut (la moitié du cadre au moins). ``bande`` : largeur
    réservée à droite (télémétrie), en part de la hauteur ; comprise dans le résultat.
    """
    l_cadre, h_cadre = cadre
    u = unite(l_cadre, h_cadre)
    # Assez large pour que seule la hauteur contraigne le cadrage.
    largeur = _cote_naturel(scene, params, (6 * h_cadre, h_cadre), u, 0) + bande * h_cadre
    if largeur <= l_cadre:
        return int(np.ceil(largeur / 2) * 2), h_cadre
    hauteur = float(h_cadre)
    for _ in range(4):  # la bande suit la hauteur, qui suit la largeur qu'elle laisse
        vue = max(64, round(l_cadre - bande * hauteur))
        hauteur = min(float(h_cadre), max(_cote_naturel(scene, params, (vue, 6 * l_cadre), u, 1), h_cadre / 2))
    return l_cadre, int(np.ceil(hauteur / 2) * 2)


# -- dessin -------------------------------------------------------------------------------
def _rgba(couleur: str, opacite: float = 1.0) -> tuple[int, int, int, int]:
    from PIL import ImageColor

    r, g, b = ImageColor.getrgb(couleur)[:3]
    return int(r), int(g), int(b), round(255 * opacite)


def _composer(canevas: Any, calque: Any, x: int, y: int) -> None:
    """``alpha_composite`` d'un petit calque en ``(x, y)``, découpé aux bords du canevas."""
    w, h = calque.size
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + w, canevas.size[0]), min(y + h, canevas.size[1])
    if x1 <= x0 or y1 <= y0:
        return
    morceau = calque.crop((x0 - x, y0 - y, x1 - x, y1 - y))
    canevas.alpha_composite(morceau, dest=(x0, y0))


def _dessiner_texte(canevas: Any, t: Texte) -> None:
    from PIL import Image, ImageDraw

    police = _police(max(1, round(t.corps)))
    w, h = mesurer(t.texte, t.corps)
    if t.fond is not None:
        x0, y0, x1, y1 = _rect_texte(t)
        bw, bh = int(np.ceil(x1 - x0)) + 2, int(np.ceil(y1 - y0)) + 2
        # Calque initialisé à la couleur du fond, transparent : pas de liseré sombre au bord.
        cartouche = Image.new("RGBA", (bw, bh), _rgba(t.fond, 0.0))
        epaisseur = max(1, round(t.marge / 5))
        ImageDraw.Draw(cartouche).rounded_rectangle(
            (0, 0, bw - 1, bh - 1), radius=max(1, round(0.3 * bh)), fill=_rgba(t.fond, t.opacite_fond),
            outline=_rgba(t.bord) if t.bord else None, width=epaisseur if t.bord else 0)
        _composer(canevas, cartouche, round(x0) - 1, round(y0) - 1)
    # Le texte sur son propre calque, aux pixels transparents de sa couleur (même raison).
    pad = max(2, round(0.2 * h))
    lw, lh = int(np.ceil(w)) + 2 * pad, int(np.ceil(h)) + 2 * pad
    calque = Image.new("RGBA", (lw, lh), _rgba(t.couleur, 0.0))
    ImageDraw.Draw(calque).text((lw / 2, lh / 2), t.texte, font=police, fill=_rgba(t.couleur), anchor="mm")
    if t.angle:
        calque = calque.rotate(t.angle, resample=Image.Resampling.BICUBIC, expand=True)
    cw, ch = calque.size
    _composer(canevas, calque, round(t.x - cw / 2), round(t.y - ch / 2))


def rasteriser(decor: Decor, largeur: int, hauteur: int) -> Calque | None:
    """Le décor en calque RGBA (alpha non prémultiplié), recadré sur ce qu'il couvre."""
    from PIL import Image, ImageDraw

    canevas = Image.new("RGBA", (largeur, hauteur), (0, 0, 0, 0))
    for el in decor.elements:
        if isinstance(el, Trait):
            ImageDraw.Draw(canevas).line([(el.x0, el.y0), (el.x1, el.y1)], fill=_rgba(el.couleur),
                                         width=max(1, round(el.epaisseur)))
        elif isinstance(el, Disque):
            r = el.rayon
            ImageDraw.Draw(canevas).ellipse((el.x - r, el.y - r, el.x + r, el.y + r), fill=_rgba(el.couleur),
                                            outline=_rgba(el.bord), width=max(1, round(el.epaisseur)))
        else:
            _dessiner_texte(canevas, el)
    rgba = np.asarray(canevas, dtype=np.uint8)
    lignes = np.flatnonzero(rgba[..., 3].any(axis=1))
    colonnes = np.flatnonzero(rgba[..., 3].any(axis=0))
    if len(lignes) == 0:
        return None
    y0, y1, x0, x1 = int(lignes[0]), int(lignes[-1]) + 1, int(colonnes[0]), int(colonnes[-1]) + 1
    return Calque(rgba=np.ascontiguousarray(rgba[y0:y1, x0:x1]), x=x0, y=y0)


# -- suréchantillonnage -------------------------------------------------------------------
#: Plus grand côté d'un rendu suréchantillonné (px) : au-delà, certains pilotes refusent le tampon.
COTE_MAX_RENDU = 8192


def surechantillonnage(taille: tuple[int, int]) -> int:
    """Facteur de suréchantillonnage de la vue d'ensemble : ×2 en 1080p et au-delà, ×3 en 540p,
    ×4 en dessous (des traits d'un pixel sont illisibles en petit), moins si le tampon
    dépasserait :data:`COTE_MAX_RENDU`.

    Toujours actif, quel que soit ``style.antialiasing`` (``aucun`` dans le style ``sobre``) :
    la scène de la vue d'ensemble est légère, et ses traits fins et ses textes sont toute
    sa lisibilité.
    """
    largeur, hauteur = taille
    s = max(2, min(4, round(1620 / max(hauteur, 1))))
    while s > 1 and max(largeur, hauteur) * s > COTE_MAX_RENDU:
        s -= 1
    return s


def reduire(image: NDArray[np.uint8], facteur: int) -> NDArray[np.uint8]:
    """Moyenne par blocs ``facteur × facteur`` : l'image suréchantillonnée ramenée à sa taille."""
    if facteur == 1:
        return image
    h, w = image.shape[0] // facteur, image.shape[1] // facteur
    blocs = image[:h * facteur, :w * facteur].reshape(h, facteur, w, facteur, image.shape[2])
    somme = blocs.astype(np.uint32).sum(axis=(1, 3))
    n = facteur * facteur
    return np.asarray((somme + n // 2) // n, dtype=np.uint8)
