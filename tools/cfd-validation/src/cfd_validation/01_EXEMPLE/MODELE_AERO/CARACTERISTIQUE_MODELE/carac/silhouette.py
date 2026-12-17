"""La silhouette de la fusée, vue de côté, à partir de sa CAO — et le CDG et le foyer dessus.

La CAO est lue par **cfd-trajcast** (``Maquette``), avec ses conventions : ``axe_nez``,
``axe_haut``, ``unite``, ``longueur_imposee`` (voir
``tools/cfd-trajcast/00_DOC/02_CONFIGURATION.md``). Elle sort en axes corps FRD, en
mètres, et sa pointe avant est posée sur l'origine : le **nez**, comme dans
``vehicule.yaml``. Sans cfd-trajcast, ou sans CAO : un avertissement, et les
figures se font sans silhouette.

Vue de côté, **nez à gauche** (la convention des planches) : l'axe x du modèle est
dessiné inversé (``set_xlim(x_max, x_min)``), haut = −z_FRD. Nez à gauche et haut en haut,
c'est la fusée vue de son côté **gauche** (depuis y < 0) : les facettes sont peintes de la
plus lointaine (y grand) à la plus proche (y petit) — algorithme du peintre —, chacune
teintée par un éclairage de Lambert : un volume, pas un aplat.

L'axe de la fusée est pris au centre de la section du corps (entre 30 et 70 % de la
longueur), pas au centre de la boîte englobante : avec trois ailerons, la boîte n'est pas
centrée sur le corps. Les constats de cfd-trajcast (axe du nez douteux, maillage ouvert,
mise à l'échelle) sont repris en avertissements.

Symboles, ceux des planches de stabilité :

- **CDG** : disque quadrillé noir et blanc ;
- **foyer** (centre de poussée à incidence nulle) : cercle rouge barré d'une croix.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

COULEUR_FOYER = "#C0392B"
COULEUR_FOYER_ROUTE = "#7D3C98"
GRIS_CORPS = np.array([0.80, 0.82, 0.85])


@dataclass(frozen=True)
class Silhouette:
    """Triangles projetés (n, 3, 2) en m depuis le nez, x vers l'avant, teintes (n,), dimensions."""

    triangles: np.ndarray
    teintes: np.ndarray
    x_min: float
    x_max: float
    z_min: float
    z_max: float
    diametre: float
    envergure: float
    fichier: str
    #: les mêmes facettes (n, 3, 3) en axes corps FRD (m, depuis le nez), pour la vue isométrique
    facettes: np.ndarray

    @property
    def longueur(self) -> float:
        return self.x_max - self.x_min


def ordre_peintre(tri: np.ndarray) -> np.ndarray:
    """L'ordre de peinture des facettes ``(n, 3, 3)`` en FRD vues nez à gauche, haut en haut : depuis y < 0.

    La plus lointaine (y moyen le plus grand) d'abord, la plus proche en dernier, par-dessus.
    """
    return np.argsort(-tri[:, :, 1].mean(axis=1), kind="stable")


#: Vue isométrique : direction objet → œil, en FRD. De l'arrière, côté gauche, au-dessus : nez à gauche, montant.
VERS_OEIL = np.array([-1.0, -1.0, -1.0]) / np.sqrt(3.0)


#: Les vues de la mise en plan, (vers l'œil, haut de l'image) en FRD ; le nez à gauche sur le profil et le dessus.
VUES = {
    "profil": (np.array([0.0, -1.0, 0.0]), np.array([0.0, 0.0, -1.0])),   # de la gauche (y < 0), le haut en haut
    "dessus": (np.array([0.0, 0.0, -1.0]), np.array([0.0, 1.0, 0.0])),    # d'au-dessus, le côté droit (y > 0) en haut
    "face": (np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, -1.0])),      # de face, depuis le nez
}


def projeter(facettes: np.ndarray, vers_oeil: np.ndarray, haut: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Projection orthographique de facettes FRD ``(n, 3, 3)`` : triangles ``(n, 3, 2)`` en m, et teintes.

    ``vers_oeil`` : direction objet → œil ; ``haut`` : ce qui monte sur l'image (rendu orthogonal à la visée).
    Les facettes sortent de la plus lointaine à la plus proche (algorithme du peintre).
    """
    vers_oeil = np.asarray(vers_oeil, dtype=float) / np.linalg.norm(vers_oeil)
    haut = np.asarray(haut, dtype=float)
    haut = haut - (haut @ vers_oeil) * vers_oeil
    haut /= np.linalg.norm(haut)
    droite = np.cross(haut, vers_oeil)
    normales = np.cross(facettes[:, 1] - facettes[:, 0], facettes[:, 2] - facettes[:, 0])
    normales /= np.maximum(np.linalg.norm(normales, axis=1), 1e-300)[:, None]
    # le sens des facettes d'un STL n'est pas sûr : les tourner vers l'œil, puis éclairer d'en haut à gauche
    normales *= np.where(normales @ vers_oeil < 0.0, -1.0, 1.0)[:, None]
    lumiere = 0.45 * vers_oeil + 0.75 * haut - 0.45 * droite
    lumiere /= np.linalg.norm(lumiere)
    teintes = 0.38 + 0.62 * np.clip(normales @ lumiere, 0.0, 1.0)
    ordre = np.argsort((facettes @ vers_oeil).mean(axis=1), kind="stable")
    return np.stack([facettes @ droite, facettes @ haut], axis=-1)[ordre], teintes[ordre]


def isometrie(facettes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Projection isométrique de facettes FRD ``(n, 3, 3)`` : triangles ``(n, 3, 2)`` à l'échelle, et teintes.

    Isométrie vraie : les trois axes corps sont raccourcis du même facteur √(2/3) et se
    projettent à 120° l'un de l'autre. Les facettes sortent de la plus lointaine à la plus proche.
    """
    return projeter(facettes, VERS_OEIL, np.array([0.0, 0.0, -1.0]))


def charger(decl: Any, avertir: Any) -> Silhouette | None:
    """Lit la CAO déclarée ; ``None`` (et un avertissement) si c'est impossible."""
    if decl is None:
        return None
    try:
        from cfd_trajcast.data.maquette import DeclarationMaquette, ErreurMaquette, Maquette
    except ImportError:
        avertir("maquette", "cfd-trajcast absent (pip install -e tools/cfd-trajcast, + trimesh ; "
                            "cascadio pour un STEP) : pas de silhouette")
        return None
    try:
        maquette = Maquette.depuis_declaration(DeclarationMaquette(
            fichier=decl.fichier, axe_nez=decl.axe_nez, axe_haut=decl.axe_haut, unite=decl.unite,
            longueur_imposee=decl.longueur_imposee, longueur_attendue=decl.longueur_attendue))
    except ErreurMaquette as erreur:
        avertir("maquette", f"CAO refusée ({erreur}) : pas de silhouette")
        return None
    except ImportError as erreur:
        avertir("maquette", f"lecteur de CAO absent ({erreur} ; un STEP demande cascadio) : pas de silhouette")
        return None
    except Exception as erreur:
        avertir("maquette", f"CAO illisible ({type(erreur).__name__} : {erreur}) : pas de silhouette")
        return None
    for constat in getattr(maquette, "constats", ()):
        if constat.niveau != "info":
            avertir("maquette", constat.message + (f" ({constat.indice})" if constat.indice else ""))
    s = np.asarray(maquette.sommets, dtype=float).copy()
    faces = np.asarray(maquette.faces)
    if s.size == 0 or faces.size == 0 or not np.isfinite(s).all():
        avertir("maquette", f"{decl.fichier.name} : maillage vide ou non fini : pas de silhouette")
        return None
    s[:, 0] -= s[:, 0].max()  # la pointe avant, x = 0
    longueur = float(-s[:, 0].min())
    milieu = (s[:, 0] < -0.3 * longueur) & (s[:, 0] > -0.7 * longueur)
    if milieu.any():  # l'axe au centre de la section du corps, pas de la boîte englobante
        corps = s[milieu]
        s[:, 1:] -= (corps[:, 1:].min(axis=0) + corps[:, 1:].max(axis=0)) / 2.0
    tri = s[faces]  # (n, 3, 3)
    normales = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    norme = np.linalg.norm(normales, axis=1)
    garde = norme > 0
    tri, normales = tri[garde], normales[garde] / norme[garde, None]
    # nez à gauche, haut = −z : vue depuis y < 0 ; lumière en haut, devant (vers le nez), côté observateur
    lumiere = np.array([0.35, -0.75, -0.55])
    lumiere /= np.linalg.norm(lumiere)
    lambert = np.abs(normales @ lumiere)  # facettes orientées au hasard dans un STL : valeur absolue
    ordre = ordre_peintre(tri)
    projetes = np.stack([tri[:, :, 0], -tri[:, :, 2]], axis=-1)[ordre]
    teintes = (0.55 + 0.45 * lambert)[ordre]
    rayon = np.hypot(s[:, 1], s[:, 2])
    diametre = 2.0 * float(np.median(rayon[milieu])) if milieu.any() else float(2 * rayon.max())
    return Silhouette(
        triangles=projetes, teintes=teintes,
        x_min=float(s[:, 0].min()), x_max=float(s[:, 0].max()),
        z_min=float(-s[:, 2].max()), z_max=float(-s[:, 2].min()),
        diametre=diametre, envergure=float(2.0 * rayon.max()), fichier=decl.fichier.name, facettes=tri,
    )


def symbole_cdg(ax: Any, x: float, y: float, r: float, *, zorder: float = 5.0, transform: Any = None) -> None:
    """Le disque quadrillé noir et blanc du centre de gravité, de rayon ``r`` (unités des données)."""
    from matplotlib.patches import Circle, Wedge

    t = transform if transform is not None else ax.transData
    for i, couleur in enumerate(("black", "white", "black", "white")):
        ax.add_patch(Wedge((x, y), r, 90 * i, 90 * (i + 1), facecolor=couleur, edgecolor="none",
                           zorder=zorder, transform=t))
    ax.add_patch(Circle((x, y), r, facecolor="none", edgecolor="black", linewidth=0.8, zorder=zorder + 0.1,
                        transform=t))


def symbole_foyer(ax: Any, x: float, y: float, r: float, *, couleur: str = COULEUR_FOYER,
                  zorder: float = 5.0) -> None:
    """Le cercle barré du foyer."""
    from matplotlib.patches import Circle

    ax.add_patch(Circle((x, y), r, facecolor="white", edgecolor=couleur, linewidth=1.2, zorder=zorder))
    ax.plot([x - r, x + r], [y, y], color=couleur, lw=1.0, zorder=zorder + 0.1, solid_capstyle="butt")
    ax.plot([x, x], [y - r, y + r], color=couleur, lw=1.0, zorder=zorder + 0.1, solid_capstyle="butt")


def dessiner(ax: Any, sil: Silhouette, *, cdg: Sequence[tuple[float, str]] = (),
             foyers: Sequence[tuple[float, str, str]] = (),
             etiquettes: bool = True, taille_symbole: float | None = None, fond: str | None = None,
             police: float = 7.0, ecart: float | None = None) -> None:
    """La silhouette sur ``ax`` (repère égal, axes masqués), CDG et foyers posés sur l'axe.

    ``cdg`` : (x, étiquette) ; ``foyers`` : (x, étiquette, couleur). Les étiquettes sont
    écrites au-dessus (CDG) et au-dessous (foyers) de l'axe, décalées si elles se touchent.
    """
    from matplotlib.collections import PolyCollection

    couleurs = np.clip(GRIS_CORPS[None, :] * sil.teintes[:, None], 0, 1)
    ax.add_collection(PolyCollection(list(sil.triangles), facecolors=couleurs, edgecolors=couleurs,
                                     linewidths=0.15, zorder=2))
    ax.plot([sil.x_min, sil.x_max], [0, 0], color="0.35", lw=0.5, ls=(0, (6, 2, 1, 2)), zorder=3)  # axe
    r = taille_symbole if taille_symbole is not None else 0.55 * sil.diametre
    for x, _ in cdg:
        symbole_cdg(ax, x, 0.0, r, zorder=6)
    for x, _, couleur in foyers:
        symbole_foyer(ax, x, 0.0, r, couleur=couleur, zorder=6)
    hauteur = max(abs(sil.z_min), abs(sil.z_max))
    if etiquettes:
        if ecart is None:
            ecart = 0.16 * sil.longueur * police / 7.0
        _etiqueter(ax, [(x, t, "black") for x, t in cdg], +1, hauteur, r, police, ecart)
        _etiqueter(ax, [(x, t, c) for x, t, c in foyers], -1, hauteur, r, police, ecart)
    marge = 0.04 * sil.longueur
    ax.set_xlim(sil.x_max + marge, sil.x_min - marge)  # nez à gauche
    ax.set_ylim(-hauteur * 1.9 - r, hauteur * 1.9 + r)
    ax.set_aspect("equal", adjustable="box")
    ax.set_axis_off()
    if fond:
        ax.set_facecolor(fond)


def _etiqueter(ax: Any, items: list[tuple[float, str, str]], sens: int, hauteur: float, r: float,
               police: float, ecart: float) -> None:
    """Étiquettes au-dessus (+1) ou au-dessous (−1) de la silhouette, reliées au symbole.

    Les symboles sont souvent à quelques centimètres les uns des autres : les textes
    sont répartis en éventail, ``ecart`` (m) entre deux, centrés sur leurs symboles.
    """
    items = sorted((it for it in items if it[1]), key=lambda it: it[0])
    if not items:
        return
    y_txt = sens * (hauteur * 1.25 + r)
    centre = float(np.mean([x for x, _, _ in items]))
    # deux longs textes (« CDG V2 ») se toucheraient, centrés : chacun part alors de son côté
    longs = len(items) == 2 and max(len(t) for _, t, _ in items) > 12
    if longs:
        police *= 0.8
    for i, (x, texte, couleur) in enumerate(items):
        x_txt = centre + (i - (len(items) - 1) / 2.0) * (0.2 * ecart if longs else ecart)
        ax.annotate(texte, xy=(x, sens * r), xytext=(x_txt, y_txt), ha=("left", "right")[i] if longs else "center",
                    va="bottom" if sens > 0 else "top", fontsize=police, color=couleur,
                    arrowprops={"arrowstyle": "-", "color": couleur, "lw": 0.6, "shrinkA": 1, "shrinkB": 0})
