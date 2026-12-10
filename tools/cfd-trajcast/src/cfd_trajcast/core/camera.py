"""Mathématiques de la caméra : où la placer à chaque image, en NumPy pur.

La scène est rendue en **origine flottante** : à chaque image, la fusée est à
l'origine et tout le reste est translaté de ``-position``. Une caméra se réduit
donc à un *décalage* par rapport à la fusée, ce qui garde la précision du tampon
de profondeur quelle que soit l'altitude.

Trois modes :

* ``poursuite`` — voir ci-dessous ;
* ``sol`` — caméra fixe au sol (position ENU absolue), qui suit la fusée du regard ;
  avec ``champ: auto``, elle zoome pour garder la fusée à ``cadrage`` de l'image ;
* ``embarquee`` — caméra liée au corps (position et visée en repère FRD) : elle
  roule avec la fusée, c'est voulu ;
* ``orbite`` — tourne autour de la fusée à vitesse angulaire constante (azimut
  compté depuis le Nord, repère terrestre : on fait le tour de la fusée, pas de sa route) ;
* ``images_cles`` — comme ``poursuite`` (repérée sur la route), mais azimut,
  élévation, distance et champ sont donnés à des instants de vol clés et
  interpolés en douceur entre eux (Hermite à tangentes nulles : chaque clé est un
  arrêt en douceur) ;
* ``ensemble`` — vue macro du vol entier dans un repère **NED** gradué, caméra fixe
  qui cadre toute la trajectoire ; la fusée y est agrandie pour rester visible.
  Pas d'origine flottante ici : la scène est en coordonnées NED absolues.

Mode ``poursuite`` : la caméra suit la fusée à distance fixe, dans une direction
repérée par rapport à sa **route** (direction horizontale de la vitesse), pas par
rapport à son attitude — sinon le roulis ferait tourner l'image. ``azimut`` = 0°
place la caméra derrière, 90° à droite de la route ; ``elevation`` la lève
au-dessus de l'horizontale. La route est lissée (constante de temps ``lissage``
en temps vidéo) pour que la caméra ne tressaute pas.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Union

import numpy as np
from numpy.typing import ArrayLike, NDArray

from cfd_trajcast.core import rotations as rot

__all__ = [
    "ENU_VERS_NED",
    "REPERES_ENSEMBLE",
    "BoiteEnsemble",
    "Cle",
    "ParametresEmbarquee",
    "ParametresEnsemble",
    "ParametresImagesCles",
    "ParametresOrbite",
    "ParametresPoursuite",
    "ParametresSol",
    "ParametresVue",
    "PisteCamera",
    "azimut_ensemble",
    "boite_ensemble",
    "cadre_ensemble",
    "distance_auto",
    "echelle_ensemble",
    "glisser_sur_plan",
    "graduer",
    "ned_ensemble",
    "origine_ensemble",
    "pas_inferieur",
    "pas_rond",
    "piste",
    "piste_embarquee",
    "piste_images_cles",
    "piste_orbite",
    "piste_poursuite",
    "piste_sol",
    "projeter",
    "route_lissee",
    "titres_axes_ensemble",
    "vers_ned",
]

Tableau = NDArray[np.float64]

_HAUT = np.array([0.0, 0.0, 1.0])
#: En dessous de cette vitesse horizontale (m/s), la route n'est pas définie.
VITESSE_HORIZONTALE_MIN = 0.5


@dataclass(frozen=True)
class ParametresPoursuite:
    """Caméra de poursuite. Angles en degrés, distance en mètres, lissage en secondes."""

    distance: float | None = None
    cadrage: float = 0.35
    azimut: float = 60.0
    elevation: float = 10.0
    lissage: float = 0.8
    champ: float = 30.0

    def __post_init__(self) -> None:
        if self.distance is not None and not self.distance > 0:
            raise ValueError("distance : une longueur positive, ou auto")
        if not 0 < self.cadrage <= 1:
            raise ValueError("cadrage : fraction de la hauteur d'image, dans ]0 ; 1]")
        if not -80 <= self.elevation <= 80:
            raise ValueError("elevation : entre -80° et 80° (la verticale n'a pas de « haut »)")
        if self.lissage < 0:
            raise ValueError("lissage : une durée positive ou nulle")
        if not 1 <= self.champ <= 120:
            raise ValueError("champ : angle de vue vertical entre 1° et 120°")


@dataclass(frozen=True, eq=False)
class PisteCamera:
    """Caméra à chaque image, en origine flottante (fusée à l'origine)."""

    decalage: Tableau
    visee: Tableau
    haut: Tableau
    champ: Tableau

    def __len__(self) -> int:
        return len(self.decalage)


def distance_auto(longueur: float, cadrage: float, champ: float) -> float:
    """Distance à laquelle une fusée de ``longueur`` (vue de flanc) occupe ``cadrage`` de l'image."""
    return float(longueur / (cadrage * 2 * np.tan(np.radians(champ) / 2)))


def route_lissee(vitesse: ArrayLike, t_video: ArrayLike, lissage: float) -> Tableau:
    """Direction horizontale unitaire de la route à chaque image, lissée.

    Là où la vitesse horizontale est trop faible (fusée verticale, à l'arrêt),
    la route est reprise de l'image la plus proche où elle est définie ; si elle
    ne l'est jamais, la caméra regarde vers le Nord.
    """
    v = np.asarray(vitesse, dtype=float)
    t = np.asarray(t_video, dtype=float)
    vh = v.copy()
    vh[:, 2] = 0.0
    norme = np.linalg.norm(vh, axis=1)
    definie = norme > max(VITESSE_HORIZONTALE_MIN, 0.0)
    route = np.full_like(vh, np.nan)
    route[definie] = vh[definie] / norme[definie, None]
    if not definie.any():
        route[:] = [0.0, 1.0, 0.0]
    else:
        indices = np.where(definie, np.arange(len(v)), -1)
        avant = np.maximum.accumulate(indices)
        premier = int(np.argmax(definie))
        avant[avant < 0] = premier
        route = route[avant]
    if lissage <= 0 or len(route) < 2:
        return route
    lisse = np.empty_like(route)
    lisse[0] = route[0]
    alpha = 1 - np.exp(-np.diff(t) / lissage)
    for i in range(1, len(route)):
        s = lisse[i - 1] + alpha[i - 1] * (route[i] - lisse[i - 1])
        n = np.linalg.norm(s)
        lisse[i] = s / n if n > 1e-9 else route[i]
    return lisse


def piste_poursuite(
    t_video: ArrayLike, vitesse: ArrayLike, longueur: float, p: ParametresPoursuite
) -> PisteCamera:
    """Caméra de poursuite pour chaque image."""
    route = route_lissee(vitesse, t_video, p.lissage)
    droite = np.cross(route, _HAUT)
    az, el = np.radians(p.azimut), np.radians(p.elevation)
    d = p.distance if p.distance is not None else distance_auto(longueur, p.cadrage, p.champ)
    direction = np.cos(el) * (-np.cos(az) * route + np.sin(az) * droite) + np.sin(el) * _HAUT
    n = len(route)
    return PisteCamera(
        decalage=d * direction,
        visee=np.zeros((n, 3)),
        haut=np.tile(_HAUT, (n, 1)),
        champ=np.full(n, float(p.champ)),
    )


@dataclass(frozen=True)
class ParametresSol:
    """Caméra fixe. ``position`` en ENU (m, origine à la rampe) ; ``champ`` None = auto."""

    position: tuple[float, float, float]
    champ: float | None = None
    cadrage: float = 0.25
    champ_min: float = 0.1
    champ_max: float = 60.0

    def __post_init__(self) -> None:
        if len(self.position) != 3:
            raise ValueError("position : [x, y, z] en ENU (m)")
        if not 0 < self.cadrage <= 1:
            raise ValueError("cadrage : fraction de la hauteur d'image, dans ]0 ; 1]")
        if not 0.1 <= self.champ_min < self.champ_max <= 120:
            raise ValueError("champ_min < champ_max, entre 0.1° et 120°")
        if self.champ is not None and not 0.1 <= self.champ <= 120:
            raise ValueError("champ : entre 0.1° et 120°, ou auto")


@dataclass(frozen=True)
class ParametresEmbarquee:
    """Caméra liée au corps : position et direction de visée en FRD (m, x vers le nez)."""

    position_corps: tuple[float, float, float] = (-1.0, 0.0, -0.2)
    visee: tuple[float, float, float] = (1.0, 0.0, 0.0)
    champ: float = 60.0

    def __post_init__(self) -> None:
        if len(self.position_corps) != 3 or len(self.visee) != 3:
            raise ValueError("position_corps et visee : trois composantes (FRD)")
        if np.linalg.norm(self.visee) == 0:
            raise ValueError("visee : direction non nulle")
        if not 1 <= self.champ <= 150:
            raise ValueError("champ : angle de vue vertical entre 1° et 150°")


#: Repères de la vue d'ensemble — toujours Nord, Est, Bas (Bas positif vers le sol).
REPERES_ENSEMBLE = ("ned", "ned_local")


@dataclass(frozen=True)
class ParametresEnsemble:
    """Vue d'ensemble NED. ``azimut`` (° depuis le Nord vers l'Est) : d'où l'on regarde ;
    None = auto (de flanc, un peu en arrière de la route moyenne). ``echelle_fusee`` :
    facteur d'agrandissement, None = auto (fusée ≈ ``part_fusee`` de l'étendue du vol).

    ``resolution`` ne sert qu'à la vidéo de la vue d'ensemble **seule** (``cfd-trajcast
    ensemble --video``, :class:`~cfd_trajcast.engine.ensemble.VueEnsemble`) : None = auto
    (la hauteur de ``video.resolution``, la largeur que demande le vol), ``"video"`` =
    ``video.resolution`` telle quelle, ``(largeur, hauteur)`` = imposée. Dans un film à
    plusieurs vues, la case de la disposition décide.

    ``plan`` : où poser le plan horizontal, qui est aussi le **plancher** de la boîte
    graduée. ``"auto"`` : au point le plus bas du vol — en NED local, Bas = 0 pour un vol qui
    ne redescend pas sous son départ ; ``"sol"`` : à l'altitude du sol (``style.sol.altitude``) ;
    un nombre : cette cote sur l'axe Bas du repère affiché. Jamais au-dessus du vol.
    """

    azimut: float | None = None
    elevation: float = 20.0
    cadrage: float = 0.85
    echelle_fusee: float | None = None
    part_fusee: float = 0.15
    champ: float = 30.0
    #: ``ned_local`` (défaut) : NED, origine verticale au point de départ (Bas = 0 au départ,
    #: Nord et Est inchangés) ; ``ned`` : NED classique, origine de la trajectoire.
    repere: str = "ned_local"
    resolution: tuple[int, int] | str | None = None
    plan: float | str = "auto"

    def __post_init__(self) -> None:
        if isinstance(self.resolution, str):
            if self.resolution != "video":
                raise ValueError("resolution : auto, video, ou [largeur, hauteur]")
        elif self.resolution is not None:
            if len(self.resolution) != 2:
                raise ValueError("resolution : auto, video, ou [largeur, hauteur]")
            largeur, hauteur = self.resolution
            if largeur < 16 or hauteur < 16 or largeur % 2 or hauteur % 2:
                raise ValueError(f"resolution {largeur}×{hauteur} : dimensions paires d'au moins 16 px")
        if self.repere not in REPERES_ENSEMBLE:
            raise ValueError(f"repere : {', '.join(REPERES_ENSEMBLE)}")
        if self.plan not in ("auto", "sol") and (isinstance(self.plan, str) or not np.isfinite(self.plan)):
            raise ValueError("plan : auto, sol, ou une cote sur l'axe Bas (m)")
        if not -80 <= self.elevation <= 80:
            raise ValueError("elevation : entre -80° et 80°")
        if not 0 < self.cadrage <= 1.5:
            raise ValueError("cadrage : part du cadre occupée par le vol, dans ]0 ; 1.5]")
        if self.echelle_fusee is not None and not self.echelle_fusee > 0:
            raise ValueError("echelle_fusee : un facteur positif, ou auto")
        if not 0 < self.part_fusee <= 0.5:
            raise ValueError("part_fusee : dans ]0 ; 0.5]")
        if not 1 <= self.champ <= 120:
            raise ValueError("champ : angle de vue vertical entre 1° et 120°")


@dataclass(frozen=True)
class ParametresOrbite:
    """Orbite autour de la fusée. ``vitesse_angulaire`` en °/s de **vidéo**."""

    distance: float | None = None
    cadrage: float = 0.35
    azimut: float = 0.0
    elevation: float = 15.0
    vitesse_angulaire: float = 20.0
    champ: float = 30.0

    def __post_init__(self) -> None:
        if self.distance is not None and not self.distance > 0:
            raise ValueError("distance : une longueur positive, ou auto")
        if not 0 < self.cadrage <= 1:
            raise ValueError("cadrage : fraction de la hauteur d'image, dans ]0 ; 1]")
        if not -80 <= self.elevation <= 80:
            raise ValueError("elevation : entre -80° et 80°")
        if not 1 <= self.champ <= 120:
            raise ValueError("champ : angle de vue vertical entre 1° et 120°")


@dataclass(frozen=True)
class Cle:
    """Une image clé : à l'instant de vol ``t``, la caméra est ainsi placée."""

    t: float
    azimut: float = 60.0
    elevation: float = 10.0
    distance: float | None = None
    champ: float = 30.0

    def __post_init__(self) -> None:
        if not -80 <= self.elevation <= 80:
            raise ValueError("elevation : entre -80° et 80°")
        if self.distance is not None and not self.distance > 0:
            raise ValueError("distance : une longueur positive, ou auto")
        if not 1 <= self.champ <= 120:
            raise ValueError("champ : angle de vue vertical entre 1° et 120°")


@dataclass(frozen=True)
class ParametresImagesCles:
    """Caméra repérée sur la route, réglages interpolés entre des images clés."""

    cles: tuple[Cle, ...]
    cadrage: float = 0.35
    lissage: float = 0.8

    def __post_init__(self) -> None:
        if len(self.cles) < 1:
            raise ValueError("images_cles : au moins une clé")
        if any(b.t <= a.t for a, b in zip(self.cles, self.cles[1:])):
            raise ValueError("images_cles : instants `t` strictement croissants")
        if not 0 < self.cadrage <= 1:
            raise ValueError("cadrage : fraction de la hauteur d'image, dans ]0 ; 1]")


ParametresVue = Union[ParametresPoursuite, ParametresSol, ParametresEmbarquee, ParametresEnsemble,
                      ParametresOrbite, ParametresImagesCles]

#: ENU → NED (symétrique, déterminant +1) : ``p_NED = ENU_VERS_NED @ p_ENU``.
ENU_VERS_NED = np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, -1.0]])


def vers_ned(points_enu: ArrayLike) -> Tableau:
    """Points ou vecteurs ENU ``(..., 3)`` → NED."""
    return np.asarray(np.asarray(points_enu, dtype=float) @ ENU_VERS_NED.T, dtype=float)


def origine_ensemble(positions_enu: ArrayLike, repere: str = "ned") -> Tableau:
    """Origine NED de la vue d'ensemble, à retrancher des coordonnées NED.

    ``ned`` : (0, 0, 0). ``ned_local`` : (0, 0, Bas du **premier** point) — la verticale
    est décalée sur le départ, Nord et Est ne bougent pas. Les axes restent ceux du NED
    classique : seul le zéro de l'axe Bas change.
    """
    if repere not in REPERES_ENSEMBLE:
        raise ValueError(f"repere : {', '.join(REPERES_ENSEMBLE)}")
    if repere == "ned":
        return np.zeros(3)
    depart = vers_ned(np.atleast_2d(np.asarray(positions_enu, dtype=float))[0])
    return np.array([0.0, 0.0, float(depart[2])])


def ned_ensemble(points_enu: ArrayLike, origine: ArrayLike) -> Tableau:
    """Points ENU → NED de la vue d'ensemble (origine retranchée)."""
    return np.asarray(vers_ned(points_enu) - np.asarray(origine, dtype=float), dtype=float)


def titres_axes_ensemble(repere: str = "ned") -> tuple[str, str, str]:
    """Titres des axes Nord, Est, Bas ; « Bas local » en NED local."""
    return ("Nord (m)", "Est (m)", "Bas local (m)" if repere == "ned_local" else "Bas (m)")


def azimut_ensemble(positions_enu: ArrayLike, p: ParametresEnsemble) -> float:
    """Azimut (° depuis le Nord vers l'Est) d'où l'on regarde ; auto : de flanc, un peu en
    arrière de la route moyenne."""
    if p.azimut is not None:
        return float(p.azimut)
    ned = vers_ned(positions_enu)
    depl = ned[-1] - ned[0]
    cap = np.degrees(np.arctan2(depl[1], depl[0])) if np.hypot(depl[0], depl[1]) > 1e-6 else 0.0
    return float(cap + 110.0)


def echelle_ensemble(positions_enu: ArrayLike, longueur: float, p: ParametresEnsemble) -> float:
    """Agrandissement de la fusée dans la vue d'ensemble (jamais en dessous de 1)."""
    if p.echelle_fusee is not None:
        return float(p.echelle_fusee)
    etendue = float(np.max(np.ptp(np.asarray(positions_enu, dtype=float), axis=0)))
    return max(1.0, p.part_fusee * etendue / longueur)


def pas_rond(valeur: float) -> float:
    """Le plus petit pas 1, 2 ou 5 × 10ⁿ supérieur ou égal à ``valeur``."""
    puissance = 10 ** np.floor(np.log10(valeur))
    for k in (1, 2, 5, 10):
        if k * puissance >= valeur:
            return float(k * puissance)
    return float(10 * puissance)


def pas_inferieur(pas: float) -> float:
    """Le pas rond (1, 2 ou 5 × 10ⁿ) juste en dessous de ``pas``, lui-même rond."""
    puissance = 10 ** np.floor(np.log10(pas) + 1e-9)
    return float({1: 0.5, 2: 1.0, 5: 2.0}[round(pas / puissance)] * puissance)


#: Côté minimal de la boîte, en part du plus long : un vol rectiligne ou presque vertical
#: donnerait sinon une lame, sans place pour le plan horizontal ni pour les graduations.
PART_COTE_MIN = 0.15
#: Débord de la boîte autour du vol, en part de sa plus grande étendue.
PART_MARGE = 0.05


@dataclass(frozen=True, eq=False)
class BoiteEnsemble:
    """La boîte graduée de la vue d'ensemble, en **NED** (m).

    ``mini``/``maxi`` : emprise du vol ; ``bas``/``haut`` : les bornes de la boîte, serrée
    sur le vol (débord :data:`PART_MARGE`, côté d'au moins :data:`PART_COTE_MIN` du plus
    long). ``sol`` : la cote « Bas » du plan horizontal, qui est **le plancher de la boîte**
    (``haut[2]``). ``pas`` : le pas « rond » des graduations, commun aux trois axes.
    """

    mini: Tableau
    maxi: Tableau
    pas: float
    bas: Tableau
    haut: Tableau
    sol: float

    def graduations(self, axe: int, pas: float | None = None) -> Tableau:
        """Les multiples de ``pas`` dans la boîte, sur l'axe ``axe`` (0 Nord, 1 Est, 2 Bas)."""
        return graduer(float(self.bas[axe]), float(self.haut[axe]), self.pas if pas is None else pas)


def graduer(bas: float, haut: float, pas: float) -> Tableau:
    """Les multiples de ``pas`` dans ``[bas ; haut]`` (bornes comprises, au jeu d'arrondi près)."""
    jeu = 1e-6
    k = np.arange(np.ceil(bas / pas - jeu), np.floor(haut / pas + jeu) + 1)
    return np.asarray(k * pas + 0.0, dtype=float)


def boite_ensemble(positions_enu: ArrayLike, sol_altitude: float = 0.0,
                   origine: ArrayLike | None = None, plan: float | str = "auto") -> BoiteEnsemble:
    """Boîte graduée de la vue d'ensemble : la même pour toutes les sorties.

    ``origine`` : celle de :func:`origine_ensemble` (NED classique par défaut). ``plan`` :
    voir :class:`ParametresEnsemble` ; le plan horizontal n'est jamais au-dessus du point le
    plus bas du vol, sinon il le couperait.
    """
    o = np.zeros(3) if origine is None else np.asarray(origine, dtype=float)
    ned = ned_ensemble(positions_enu, o)
    mini, maxi = ned.min(axis=0), ned.max(axis=0)
    if isinstance(plan, str):
        voulu = -float(sol_altitude) - float(o[2]) if plan == "sol" else float(maxi[2])
    else:
        voulu = float(plan)
    sol = max(voulu, float(maxi[2]))
    etendue = float(np.max(np.append(maxi[:2] - mini[:2], sol - mini[2])))
    if not etendue > 0:
        raise ValueError("vue d'ensemble : le vol n'a aucune étendue")
    marge = PART_MARGE * etendue
    bas, haut = mini - marge, maxi + marge
    haut[2] = sol
    cote_min = PART_COTE_MIN * float(np.max(haut - bas))
    for axe in (0, 1):
        manque = cote_min - float(haut[axe] - bas[axe])
        if manque > 0:
            bas[axe] -= manque / 2
            haut[axe] += manque / 2
    bas[2] = min(bas[2], sol - cote_min)  # vers le ciel : le plan ne bouge pas
    return BoiteEnsemble(mini=mini, maxi=maxi, pas=pas_rond(etendue / 5), bas=bas, haut=haut, sol=sol)


def glisser_sur_plan(hauteur: float, montee: float, x_culot: float, x_nez: float) -> float:
    """De combien avancer (m, le long de l'axe corps) une maquette **agrandie** pour que ni son
    culot ni son nez ne passe sous le plan horizontal.

    Agrandie 250 fois autour de son centre, une fusée sur sa rampe a la moitié du corps sous
    le plan. On la fait glisser le long de son axe — elle reste sur sa trajectoire, qui est
    dans cet axe — de plus en plus peu à mesure qu'elle s'élève, puis plus du tout.

    ``hauteur`` : du point suivi au-dessus du plan ; ``montee`` : composante vers le haut de
    l'axe corps unitaire ; ``x_culot`` < ``x_nez`` : bouts de la maquette agrandie sur cet
    axe. Presque à plat (avion qui roule), on ne glisse pas : l'axe est au niveau du plan.
    """
    raideur = float(np.clip(abs(montee) / 0.35, 0.0, 1.0))
    if raideur < 1e-6:
        return 0.0
    bout = x_culot if montee > 0 else x_nez
    sous_le_plan = max(0.0, -(hauteur + bout * montee))
    return float(sous_le_plan / montee * raideur**2 * (3 - 2 * raideur))


def projeter(points: ArrayLike, position: ArrayLike, vise: ArrayLike, haut: ArrayLike,
             champ: float, largeur: float, hauteur: float) -> tuple[Tableau, Tableau]:
    """Projection sténopé d'une caméra VTK : points ``(n, 3)`` → pixels ``(n, 2)`` et profondeur.

    Même convention que VTK (``view_angle`` = champ **vertical**, haut ré-orthogonalisé,
    origine des pixels en haut à gauche). Profondeur : distance le long de l'axe de visée
    (négative derrière la caméra).
    """
    pts = np.atleast_2d(np.asarray(points, dtype=float))
    cam = np.asarray(position, dtype=float)
    avant = np.asarray(vise, dtype=float) - cam
    avant /= np.linalg.norm(avant)
    droite = np.cross(avant, np.asarray(haut, dtype=float))
    droite /= np.linalg.norm(droite)
    haut_ecran = np.cross(droite, avant)
    d = pts - cam
    profondeur = d @ avant
    f = (hauteur / 2) / np.tan(np.radians(champ) / 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        x = largeur / 2 + f * (d @ droite) / profondeur
        y = hauteur / 2 - f * (d @ haut_ecran) / profondeur
    return np.stack([x, y], axis=1), np.asarray(profondeur, dtype=float)


def cadre_ensemble(
    positions_enu: ArrayLike, p: ParametresEnsemble, aspect: float,
    boite_ned: tuple[ArrayLike, ArrayLike] | None = None,
) -> tuple[Tableau, Tableau, Tableau]:
    """Caméra fixe (position, point visé, haut) **en NED** qui cadre tout le vol.

    Les 8 coins de la boîte à montrer — celle du vol, sol compris, ou ``boite_ned``
    (mini, maxi) si on dessine une boîte graduée plus grande — tiennent dans le
    cadre réduit à ``cadrage`` ; ``aspect`` = largeur / hauteur de la case.
    """
    ned = vers_ned(positions_enu)
    if boite_ned is None:
        mini, maxi = ned.min(axis=0), ned.max(axis=0)
        maxi[2] = max(maxi[2], 0.0)  # le sol (D = 0) fait partie du cadre
    else:
        mini, maxi = (np.asarray(b, dtype=float) for b in boite_ned)
    centre = (mini + maxi) / 2
    azimut = azimut_ensemble(positions_enu, p)
    az, el = np.radians(azimut), np.radians(p.elevation)
    direction = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), -np.sin(el)])
    # Ajustement exact : chacun des 8 coins de la boîte doit tomber dans le cadre réduit à
    # `cadrage`, horizontalement et verticalement (une sphère englobante gaspille l'image
    # dès que le vol est bien plus haut que large).
    vers_camera = direction
    droite = np.cross(np.array([0.0, 0.0, -1.0]), -vers_camera)
    droite /= np.linalg.norm(droite)
    haut_ecran = np.cross(-vers_camera, droite)
    tan_v = np.tan(np.radians(p.champ) / 2) * p.cadrage
    tan_h = tan_v * aspect
    coins = np.array([[x, y, z] for x in (mini[0], maxi[0]) for y in (mini[1], maxi[1])
                      for z in (mini[2], maxi[2])]) - centre
    profondeur = coins @ vers_camera
    distance = float(np.max(np.concatenate([
        profondeur + np.abs(coins @ droite) / tan_h,
        profondeur + np.abs(coins @ haut_ecran) / tan_v,
    ])))
    distance = max(distance, 1.0)
    return centre + distance * direction, centre, np.array([0.0, 0.0, -1.0])


def piste_sol(positions: ArrayLike, longueur: float, p: ParametresSol) -> PisteCamera:
    """Caméra fixe qui regarde la fusée ; zoom automatique si ``champ`` est None."""
    pos = np.asarray(positions, dtype=float)
    decalage = np.asarray(p.position, dtype=float) - pos
    distance = np.linalg.norm(decalage, axis=1)
    if p.champ is None:
        champ = np.degrees(2 * np.arctan(longueur / (2 * p.cadrage * np.maximum(distance, 1e-6))))
        champ = np.clip(champ, p.champ_min, p.champ_max)
    else:
        champ = np.full(len(pos), float(p.champ))
    # Le « haut » de l'image est la verticale, sauf si l'on vise presque à la verticale.
    vise = -decalage / np.maximum(distance, 1e-9)[:, None]
    haut = np.tile(_HAUT, (len(pos), 1))
    quasi_vertical = np.abs(vise[:, 2]) > np.cos(np.radians(2.0))
    haut[quasi_vertical] = [0.0, 1.0, 0.0]
    return PisteCamera(decalage=decalage, visee=np.zeros_like(decalage), haut=haut, champ=champ)


def piste_embarquee(attitudes: ArrayLike, p: ParametresEmbarquee) -> PisteCamera:
    """Caméra solidaire du corps (``attitudes`` : quaternions corps FRD → ENU)."""
    r = rot.vers_matrice(attitudes)
    position = r @ np.asarray(p.position_corps, dtype=float)
    visee = np.asarray(p.visee, dtype=float) / np.linalg.norm(p.visee)
    n = len(r)
    return PisteCamera(
        decalage=position,
        visee=position + r @ visee,
        haut=r @ np.array([0.0, 0.0, -1.0]),
        champ=np.full(n, float(p.champ)),
    )


def piste_orbite(t_video: ArrayLike, longueur: float, p: ParametresOrbite) -> PisteCamera:
    """Caméra qui tourne autour de la fusée (azimut depuis le Nord, vers l'Est)."""
    t = np.asarray(t_video, dtype=float)
    az = np.radians(p.azimut + p.vitesse_angulaire * t)
    el = np.radians(p.elevation)
    d = p.distance if p.distance is not None else distance_auto(longueur, p.cadrage, p.champ)
    decalage = d * np.stack([np.cos(el) * np.sin(az), np.cos(el) * np.cos(az), np.full_like(az, np.sin(el))], axis=1)
    n = len(t)
    return PisteCamera(decalage=decalage, visee=np.zeros((n, 3)), haut=np.tile(_HAUT, (n, 1)),
                       champ=np.full(n, float(p.champ)))


def _hermite(t: Tableau, cles_t: Tableau, valeurs: Tableau) -> Tableau:
    """Interpolation par morceaux à tangentes nulles (smoothstep), constante hors des clés."""
    if len(cles_t) == 1:
        return np.full_like(t, valeurs[0])
    k = np.clip(np.searchsorted(cles_t, t, side="right") - 1, 0, len(cles_t) - 2)
    u = np.clip((t - cles_t[k]) / (cles_t[k + 1] - cles_t[k]), 0.0, 1.0)
    s = u * u * (3 - 2 * u)
    return np.asarray(valeurs[k] + s * (valeurs[k + 1] - valeurs[k]), dtype=float)


def piste_images_cles(t_video: ArrayLike, t_vol: ArrayLike, vitesse: ArrayLike, longueur: float,
                      p: ParametresImagesCles) -> PisteCamera:
    """Caméra repérée sur la route, réglages interpolés entre les clés (en temps de vol)."""
    tv = np.asarray(t_vol, dtype=float)
    cles_t = np.array([c.t for c in p.cles])
    azimuts = np.unwrap(np.radians([c.azimut for c in p.cles]))
    az = _hermite(tv, cles_t, azimuts)
    el = np.radians(_hermite(tv, cles_t, np.array([c.elevation for c in p.cles])))
    champ = _hermite(tv, cles_t, np.array([c.champ for c in p.cles]))
    distances = np.array([c.distance if c.distance is not None else distance_auto(longueur, p.cadrage, c.champ)
                          for c in p.cles])
    d = _hermite(tv, cles_t, distances)
    route = route_lissee(vitesse, t_video, p.lissage)
    droite = np.cross(route, _HAUT)
    direction = (np.cos(el) * (-np.cos(az)))[:, None] * route + (np.cos(el) * np.sin(az))[:, None] * droite \
        + np.sin(el)[:, None] * _HAUT
    n = len(tv)
    return PisteCamera(decalage=d[:, None] * direction, visee=np.zeros((n, 3)),
                       haut=np.tile(_HAUT, (n, 1)), champ=champ)


def piste(
    p: ParametresVue, *, t_video: ArrayLike, positions: ArrayLike, attitudes: ArrayLike,
    vitesses: ArrayLike, longueur: float, t_vol: ArrayLike | None = None,
) -> PisteCamera:
    """La piste de n'importe quelle vue (sauf ``ensemble``, à caméra fixe)."""
    if isinstance(p, ParametresOrbite):
        return piste_orbite(t_video, longueur, p)
    if isinstance(p, ParametresImagesCles):
        if t_vol is None:
            raise ValueError("images_cles : t_vol requis")
        return piste_images_cles(t_video, t_vol, vitesses, longueur, p)
    if isinstance(p, ParametresPoursuite):
        return piste_poursuite(t_video, vitesses, longueur, p)
    if isinstance(p, ParametresSol):
        return piste_sol(positions, longueur, p)
    if isinstance(p, ParametresEmbarquee):
        return piste_embarquee(attitudes, p)
    raise TypeError("la vue d'ensemble n'a pas de piste : sa caméra est fixe (cadre_ensemble)")
