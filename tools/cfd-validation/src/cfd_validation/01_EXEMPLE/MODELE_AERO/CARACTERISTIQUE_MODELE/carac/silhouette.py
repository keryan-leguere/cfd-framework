"""La silhouette de la fusée, vue de côté, à partir de sa CAO — et le CDG et le foyer dessus.

La CAO est lue par **cfd-trajcast** (``Maquette``), avec ses conventions : ``axe_nez``,
``axe_haut``, ``unite``, ``origine``, ``longueur_imposee`` (voir
``tools/cfd-trajcast/00_DOC/02_CONFIGURATION.md``). Elle sort en axes corps FRD, en
mètres, origine au point ``origine`` ; ``x_modele`` place ce point dans le repère du
modèle aéro (x vers le nez). Sans cfd-trajcast, ou sans CAO : un avertissement, et les
figures se font sans silhouette.

Vue de côté, **nez à gauche** (la convention des planches) : l'axe x du modèle est
dessiné inversé (``set_xlim(x_max, x_min)``), haut = −z_FRD. Les facettes sont peintes
de l'arrière vers l'avant (algorithme du peintre, profondeur = y), chacune teintée par
un éclairage de Lambert : un volume, pas un aplat.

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
    """Triangles projetés (n, 3, 2) en m dans le repère du modèle, teintes (n,), dimensions."""

    triangles: np.ndarray
    teintes: np.ndarray
    x_min: float
    x_max: float
    z_min: float
    z_max: float
    diametre: float
    envergure: float
    fichier: str

    @property
    def longueur(self) -> float:
        return self.x_max - self.x_min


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
            origine=tuple(decl.origine) if isinstance(decl.origine, list) else decl.origine,
            longueur_imposee=decl.longueur_imposee, longueur_attendue=decl.longueur_attendue))
    except (ErreurMaquette, ImportError, ValueError) as erreur:
        avertir("maquette", f"CAO illisible ({erreur}) : pas de silhouette")
        return None
    s = maquette.sommets.copy()
    s[:, 0] += decl.x_modele
    tri = s[maquette.faces]  # (n, 3, 3)
    normales = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    norme = np.linalg.norm(normales, axis=1)
    garde = norme > 0
    tri, normales = tri[garde], normales[garde] / norme[garde, None]
    # vue depuis +y, x dessiné vers la gauche, haut = −z ; lumière en haut à gauche, devant (x > 0 : vers le nez)
    lumiere = np.array([0.35, 0.75, -0.55])
    lumiere /= np.linalg.norm(lumiere)
    lambert = np.abs(normales @ lumiere)  # facettes orientées au hasard dans un STL : valeur absolue
    profondeur = tri[:, :, 1].mean(axis=1)
    ordre = np.argsort(profondeur)
    projetes = np.stack([tri[:, :, 0], -tri[:, :, 2]], axis=-1)[ordre]
    teintes = (0.55 + 0.45 * lambert)[ordre]
    rayon = np.hypot(s[:, 1], s[:, 2])
    milieu = (s[:, 0] > np.percentile(s[:, 0], 30)) & (s[:, 0] < np.percentile(s[:, 0], 70))
    diametre = 2.0 * float(np.median(rayon[milieu])) if milieu.any() else float(2 * rayon.max())
    return Silhouette(
        triangles=projetes, teintes=teintes,
        x_min=float(s[:, 0].min()), x_max=float(s[:, 0].max()),
        z_min=float(-s[:, 2].max()), z_max=float(-s[:, 2].min()),
        diametre=diametre, envergure=float(2.0 * rayon.max()), fichier=decl.fichier.name,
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
    for i, (x, texte, couleur) in enumerate(items):
        x_txt = centre + (i - (len(items) - 1) / 2.0) * ecart
        ax.annotate(texte, xy=(x, sens * r), xytext=(x_txt, y_txt), ha="center",
                    va="bottom" if sens > 0 else "top", fontsize=police, color=couleur,
                    arrowprops={"arrowstyle": "-", "color": couleur, "lw": 0.6, "shrinkA": 1, "shrinkB": 0})
