"""Les vues du site retracées avec cfd-plot : mêmes courbes, mêmes couleurs, format des figures de SORTIE/.

Le site **décrit** chaque vue (``80_description.js``) ; ici on la dessine. Aucun modèle n'est appelé, rien
n'est recalculé : la figure du rapport montre exactement ce qu'on a regardé, zoom, épingles et palette compris.

Une vue est une liste de blocs, dans l'ordre de la page ::

    {"genre": "courbes",    "titre", "x", "y", "series", "bandes", "zones", "hlignes", "vlignes", "obliques", "points", "epingles"}
    {"genre": "carte",      "titre", "x", "y", "grille": {x, y, z, etat}, "niveaux", "couleurs", "isos", "curseur", "epingles", "barre",
                            "points_vol": [{nom, x[, y]}], "deborde": [dessous, dessus],
                            "champs": [{grille: {x, y, z}, niveaux, textes}]   iso-lignes d'un autre champ (iso-q∞)}
    {"genre": "mosaique",   "panneaux": [courbes ou cartes]}
    {"genre": "silhouette", "image", "x0", "x1", "z0", "z1", "marques"}
    {"genre": "tableau",    "titre", "entetes", "lignes"}
    {"genre": "texte",      "texte", "style": "titre" | "note" | "corps"}

Les libellés arrivent en HTML d'indices (``C<sub>N</sub>``) et sont rendus en mathtext. ``Planche`` place les
axes elle-même : la même fonction sert à une figure seule et à une page A4 du rapport (``rapport.py``).
"""

from __future__ import annotations

import base64
import html
import io
import re
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from typing import Any

import numpy as np

from .habillage import GRIS_HORS

POLICE_TITRE = "TeX Gyre Heros"
#: Caractères du site que TeX Gyre Termes n'a pas, ou que Matplotlib interprète (« $ »).
ABSENTS = {"$": "", chr(0x202F): chr(0xA0), chr(0x2009): chr(0xA0), "✚ ": "+ ", "✓": "oui", "→": "->", "≥": ">="}
#: Teintes des zones du site (``style.css``), pour les bandes derrière les courbes.
ZONES = {"domaine-1": "#4E9AD1", "domaine-2": "#E69F00", "domaine-3": "#009E73", "domaine-4": "#CC79A7", "sans-equilibre": "0.25"}
#: Largeur d'une figure seule (pouces) : celle des figures de SORTIE/.
LARGEUR = 6.0
RAPPORTS = {"courbes": 0.60, "carte": 0.72}
#: Une courbe d'au plus ce nombre de points porte ses marqueurs (``CFDI.POINTS_MARQUES``).
POINTS_MARQUES = 15
#: Corps du pied de figure (points) : point d'application des moments, entrées constantes.
TAILLE_PIED = 7.0


# -- textes --------------------------------------------------------------------------------


def texte_mpl(source: Any) -> str:
    """``"C<sub>N<sub>α</sub></sub> (1/°)"`` → mathtext droit pour les indices, texte ordinaire pour le reste."""
    s = str("" if source is None else source)
    s = re.sub(r"<(?!/?su[bp]>)[^>]*>", "", s)
    for signe, rendu in ABSENTS.items():
        s = s.replace(signe, rendu)
    sortie, pile = "", 0
    for m in re.split(r"(</?su[bp]>)", s):
        if m in ("<sub>", "<sup>"):
            sortie += ("$" if pile == 0 else "") + ("_{" if m == "<sub>" else "^{")
            pile += 1
        elif m in ("</sub>", "</sup>"):
            if pile:
                pile -= 1
                sortie += "}" + ("$" if pile == 0 else "")
        elif m:
            m = html.unescape(m)
            sortie += r"\mathrm{" + re.sub(r"([\\{}_^%#&])", r"\\\1", m).replace(" ", r"\ ") + "}" if pile else m
    return re.sub(r"\$\$", "", sortie)


def texte_nu(source: Any) -> str:
    return html.unescape(re.sub(r"<[^>]*>", "", str("" if source is None else source))).replace(chr(0x202F), chr(0xA0))


def nombre(v: float) -> str:
    """Étiquette d'iso-ligne ou de graduation : point décimal comme les axes, vrai signe moins."""
    return "0" if abs(v) < 1e-12 else f"{v:.4g}".replace("-", "−")


def _f(valeurs: Sequence[Any]) -> np.ndarray:
    return np.array([np.nan if v is None else float(v) for v in valeurs], dtype=float)


def _trait(tirets: Any, epaisseur: float) -> Any:
    """``stroke-dasharray`` (px, trait de 2) → tirets de Matplotlib (en épaisseurs de trait)."""
    morceaux = [float(x) for x in str(tirets or "").replace(",", " ").split()]
    return (0, tuple(x / 2.0 for x in morceaux)) if morceaux else "-"


@contextmanager
def style() -> Any:
    """Le profil ``paper`` de cfd-plot, sans sa mise en page automatique, et rendu à l'appelant tel quel."""
    import cfd_plot as cp
    import matplotlib as mpl

    with mpl.rc_context():
        cp.use_style("paper")
        with mpl.rc_context({"figure.constrained_layout.use": False, "figure.autolayout": False, "svg.fonttype": "path",
                             "savefig.bbox": "standard"}):
            yield


# -- un graphique ------------------------------------------------------------------------------


def _zones(ax: Any, zones: Sequence[Mapping[str, Any]], petit: bool) -> None:
    for z in zones:
        classe = str(z.get("classe") or "")
        horizontal = z.get("x0") is None
        lim = ax.get_ylim() if horizontal else ax.get_xlim()
        a, b = sorted((float(z["y0" if horizontal else "x0"]), float(z["y1" if horizontal else "x1"])))
        a, b = max(a, min(lim)), min(b, max(lim))
        if b - a <= 1e-3 * abs(lim[1] - lim[0]):
            continue
        bande = ax.axhspan if horizontal else ax.axvspan
        if classe == "butee" or classe == "domaine-hors":
            bande(a, b, facecolor=GRIS_HORS, alpha=0.10, lw=0, zorder=0.4)
            bande(a, b, facecolor="none", edgecolor="0.75", hatch="////", lw=0.0, zorder=0.5)
        else:
            bande(a, b, facecolor=ZONES.get(classe, "0.9"), alpha=0.12, lw=0, zorder=0.4)
        texte = texte_nu(z.get("texte"))
        if texte and not petit and not horizontal:
            # écrit seulement s'il tient dans sa bande
            largeur_pt = (b - a) / abs(lim[1] - lim[0]) * ax.get_position().width * ax.figure.get_figwidth() * 72
            if 3.9 * len(texte) < largeur_pt:
                ax.annotate(texte, ((a + b) / 2, 1.0), xycoords=ax.get_xaxis_transform(), xytext=(0, -3),
                            textcoords="offset points", ha="center", va="top", fontsize=7, color="0.35", zorder=1.1)


def _epingles(ax: Any, epingles: Sequence[Mapping[str, Any]]) -> None:
    (x0, x1), (y0, y1) = sorted(ax.get_xlim()), sorted(ax.get_ylim())
    for p in epingles or ():
        if not (x0 <= p["x"] <= x1 and y0 <= p["y"] <= y1):
            continue
        ax.plot([p["x"]], [p["y"]], "o", ms=2.6, color="#7A5A00", zorder=8, label="_epingle")
        ax.annotate(str(p["n"]), (p["x"], p["y"]), xytext=(9, 11), textcoords="offset points", ha="center", va="center",
                    fontsize=6.5, color="#3D2D00", zorder=9, arrowprops={"arrowstyle": "-", "color": "#7A5A00", "lw": 0.7},
                    bbox={"boxstyle": "circle,pad=0.22", "facecolor": "#FFD54A", "edgecolor": "#7A5A00", "lw": 0.7})


def _limites(b: Mapping[str, Any]) -> tuple[tuple[float, float], tuple[float, float]]:
    """Les étendues que le site a données au graphique (``dx``, ``dy``) : zoom et arrondis compris."""
    (x0, x1), (y0, y1) = b["dx"], b["dy"]
    if b["x"].get("inverse"):
        x0, x1 = max(x0, x1), min(x0, x1)
    return (x0, x1), (y0, y1)


def tracer_courbes(ax: Any, b: Mapping[str, Any], *, petit: bool = False) -> None:
    """Un graphique de courbes du site dans ``ax``."""
    import cfd_plot as cp

    from .entete import grille

    xlim, ylim = _limites(b)
    # plus étroit au bord : une courbe nue touche le cadre, un rond y serait coupé en deux
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    grille(ax)
    _zones(ax, b.get("zones") or (), petit)
    if min(ylim) < 0.0 < max(ylim):
        ax.axhline(0.0, color="0.3", lw=0.6, zorder=1.2)
    for o in b.get("obliques") or ():
        x = np.array([0.0, max(xlim)])
        ax.plot(x, o["pente"] * x, color="0.6", lw=0.6, ls=(0, (3, 2)), zorder=0.8, label="_iso")
        bord = min(max(xlim), max(ylim) / o["pente"])
        ax.text(0.94 * bord, 0.94 * bord * o["pente"], f"{texte_nu(o['texte'])} ", fontsize=6.5, color="0.45", ha="right",
                va="bottom", clip_on=True)
    for bande in b.get("bandes") or ():
        ax.fill_between(_f(bande["x"]), _f(bande["bas"]), _f(bande["haut"]), color=couleur_mpl(bande["couleur"]),
                        alpha=bande.get("opacite") or 0.15, lw=0, zorder=1.8)
    for h in b.get("hlignes") or ():
        if min(ylim) <= h["v"] <= max(ylim):
            ax.axhline(h["v"], color="0.3", lw=0.8, ls=(0, (4, 2)), zorder=1.3)
            if h.get("texte") and not petit:
                ax.annotate(texte_mpl(h["texte"]), (0.995, h["v"]), xycoords=ax.get_yaxis_transform(), xytext=(0, 1.5),
                            textcoords="offset points", ha="right", va="bottom", fontsize=7, color="0.3", zorder=3.5)
    for v in b.get("vlignes") or ():
        if min(xlim) <= v["v"] <= max(xlim):
            couleur = couleur_mpl(v.get("couleur"), "0.3")
            ax.axvline(v["v"], color=couleur, lw=0.8, ls=(0, (4, 2)), zorder=1.3)
            if v.get("texte") and not petit:
                ax.annotate(texte_mpl(v["texte"]), (v["v"], 0.02), xycoords=ax.get_xaxis_transform(), xytext=(-3, 0),
                            textcoords="offset points", rotation=90, ha="right", va="bottom", fontsize=7, color=couleur, zorder=3.5)
    base = 1.0 if petit else 1.4
    for s in b.get("series") or ():
        x, y = _f(s["x"]), _f(s["y"])
        muette = bool(s.get("muette"))
        lw = base * float(s.get("largeur") or 2.0) / 2.0
        marques = not muette and int(np.sum(np.isfinite(x) & np.isfinite(y))) <= POINTS_MARQUES
        nom = texte_mpl(s.get("nom"))
        options: dict[str, Any] = {"color": couleur_mpl(s["couleur"]), "lw": lw, "ls": _trait(s.get("tirets"), lw),
                                   "alpha": s.get("opacite") or 1.0, "zorder": 2.0 if muette else 3.0,
                                   "label": nom if nom and not muette else "_muette"}
        if muette:
            # des dizaines de tirages : en image dans le PDF, sinon le fichier pèse des mégaoctets
            ax.plot(x, y, rasterized=True, **options)
        else:
            cp.plot_line(ax, x, y, marker="o" if marques else "", **({"ms": 3.4 if petit else 4.6, "clip_on": False} if marques else {}), **options)
    for p in b.get("points") or ():
        if p["x"] is not None and p["y"] is not None:
            ax.plot([p["x"]], [p["y"]], "^" if p.get("forme") == "triangle" else "o", ms=4.0 if petit else 5.0, color=couleur_mpl(p["couleur"]),
                    mec="white", mew=0.4, zorder=4, label="_point")
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_xlabel(texte_mpl(b["x"]["titre"]), fontsize=8.5 if petit else 10.5)
    ax.set_ylabel(texte_mpl(b["y"]["titre"]), fontsize=8.5 if petit else 10.5)
    ax.tick_params(labelsize=7 if petit else 9)
    _epingles(ax, b.get("epingles") or ())


def couleur_mpl(couleur: Any, defaut: Any = "0.3") -> Any:
    """Une couleur CSS du site (``rgb(12, 55, 105)``, ``rgba(…)``, ``#07b``, un nom) → une couleur de Matplotlib.

    Matplotlib refuse la notation ``rgb(…)``, que le site écrit pour toute teinte prise dans une palette continue.
    Une couleur absente ou illisible devient ``defaut`` : une teinte ne vaut pas de perdre la figure.
    """
    from matplotlib.colors import is_color_like

    texte = str(couleur or "").strip()
    m = re.fullmatch(r"rgba?\(([^)]*)\)", texte, flags=re.IGNORECASE)
    if m:
        morceaux = [x for x in re.split(r"[\s,/]+", m.group(1).strip()) if x]
        try:
            v = [float(x[:-1]) / 100.0 if x.endswith("%") else float(x) / (255.0 if k < 3 else 1.0) for k, x in enumerate(morceaux)]
        except ValueError:
            return defaut
        return tuple(min(1.0, max(0.0, x)) for x in v) if len(v) in (3, 4) else defaut
    return texte if texte and is_color_like(texte) else defaut


def tracer_carte(ax: Any, b: Mapping[str, Any], *, petit: bool = False) -> None:
    """Une carte : mêmes bandes et mêmes couleurs que le site, iso-lignes, zones sans valeur hachurées."""
    import cfd_plot as cp
    import matplotlib.patheffects as pe
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.patches import Rectangle

    from .habillage import _effets_contour, _sommets, tracer_points_de_vol

    g = b["grille"]
    x, y = _f(g["x"]), _f(g["y"])
    z = np.array([[np.nan if v is None else float(v) for v in ligne] for ligne in g["z"]], dtype=float)
    niveaux = np.asarray(b["niveaux"], dtype=float)
    ax.set_xlim(x[0], x[-1])
    ax.set_ylim(y[0], y[-1])
    ax.add_patch(Rectangle((0, 0), 1, 1, transform=ax.transAxes, facecolor="none", edgecolor="0.72", hatch="..", lw=0, zorder=0.5))
    for j in range(len(y) - 1):
        for i in range(len(x) - 1):
            if "NON" in (g["etat"][j][i], g["etat"][j][i + 1], g["etat"][j + 1][i], g["etat"][j + 1][i + 1]):
                ax.add_patch(Rectangle((x[i], y[j]), x[i + 1] - x[i], y[j + 1] - y[j], facecolor="#F1F2F5", edgecolor="0.65",
                                       hatch="xxxx", lw=0, zorder=0.6))
    if np.isfinite(z).any() and len(x) > 1 and len(y) > 1:
        cmap = ListedColormap([couleur_mpl(c) for c in b["couleurs"]])
        # une échelle bornée par l'utilisateur : ce qui la dépasse prend la couleur du bord
        peints = niveaux.copy()
        peints[0], peints[-1] = min(niveaux[0], np.nanmin(z)), max(niveaux[-1], np.nanmax(z))
        cp.plot_contourf(ax, x, y, np.ma.masked_invalid(z), levels=peints, cmap=cmap, colorbar=False,
                         norm=BoundaryNorm(peints, cmap.N))
        dedans = [v for v in niveaux[1:-1] if np.nanmin(z) < v < np.nanmax(z)]
        if dedans:
            cs = ax.contour(x, y, np.ma.masked_invalid(z), levels=dedans, colors="0.1", linewidths=0.5, linestyles="-", zorder=3)
            for t in ax.clabel(cs, fmt=nombre, fontsize=6 if petit else 7, inline=True):
                t.set_path_effects([pe.withStroke(linewidth=1.6, foreground="white")])
        for iso in b.get("isos") or ():
            if not np.nanmin(z) < iso["v"] < np.nanmax(z):
                continue
            cs = ax.contour(x, y, np.ma.masked_invalid(z), levels=[iso["v"]], colors="white", linewidths=1.4, linestyles="-", zorder=6)
            _effets_contour(cs, [pe.Stroke(linewidth=2.8, foreground="black"), pe.Normal()])
            sommets = _sommets(cs)
            place: Any = False
            if len(sommets):
                place = [tuple(sommets[np.argmin(np.abs(sommets[:, 0] - (x[0] + 0.85 * (x[-1] - x[0]))))])]
            for t in ax.clabel(cs, fmt={iso["v"]: texte_mpl(iso.get("texte") or nombre(iso["v"]))}, fontsize=6.5, inline=True, manual=place):
                t.set_color("black")
                t.set_path_effects([pe.withStroke(linewidth=2.0, foreground="white")])
    for champ in b.get("champs") or ():
        gc = champ["grille"]
        zc = np.array([[np.nan if v is None else float(v) for v in ligne] for ligne in gc["z"]], dtype=float)
        if not np.isfinite(zc).any():
            continue
        niveaux_c = [float(v) for v in champ["niveaux"] if np.nanmin(zc) < float(v) < np.nanmax(zc)]
        if not niveaux_c:
            continue
        textes = dict(zip((float(v) for v in champ["niveaux"]), champ.get("textes") or ()))
        cs = ax.contour(_f(gc["x"]), _f(gc["y"]), np.ma.masked_invalid(zc), levels=niveaux_c, colors="0.2", linewidths=0.7,
                        linestyles=[(0, (5, 3))], zorder=5.5)
        for t in ax.clabel(cs, fmt={v: texte_mpl(textes.get(v) or nombre(v)) for v in niveaux_c}, fontsize=6 if petit else 6.5, inline=True):
            t.set_color("0.2")
            t.set_fontstyle("italic")
            t.set_path_effects([pe.withStroke(linewidth=2.0, foreground="white")])
        ax.set_xlim(x[0], x[-1])
        ax.set_ylim(y[0], y[-1])
    tracer_points_de_vol(ax, b.get("points_vol") or (), petit=petit)
    c = b.get("curseur")
    if c:
        ax.axvline(c["x"], color="0.1", lw=0.6, ls=(0, (1, 2)), zorder=4)
        ax.axhline(c["y"], color="0.1", lw=0.6, ls=(0, (1, 2)), zorder=4)
    ax.set_xlabel(texte_mpl(b["x"]["titre"]), fontsize=8.5 if petit else 10.5)
    ax.set_ylabel(texte_mpl(b["y"]["titre"]), fontsize=8.5 if petit else 10.5)
    ax.tick_params(labelsize=7 if petit else 9)
    ax.set_axisbelow(False)
    ax.set_aspect("auto")  # des grandeurs sans rapport d'échelle : la carte remplit son cadre
    _epingles(ax, b.get("epingles") or ())


def tracer_silhouette(ax: Any, b: Mapping[str, Any]) -> None:
    """L'engin de profil, nez à gauche, et ses repères (CDG, foyers, centre de poussée)."""
    import matplotlib.image as mpimg

    from . import silhouette as sh

    x0, x1, z0, z1 = (float(b[k]) for k in ("x0", "x1", "z0", "z1"))
    if b.get("image"):
        image = mpimg.imread(io.BytesIO(base64.b64decode(str(b["image"]).split(",", 1)[1])), format="png")
        ax.imshow(image, extent=(x1, x0, z0, z1), aspect="equal", zorder=2, interpolation="antialiased")
    demi = max(z1, -z0, 0.04 * (x1 - x0))
    ax.plot([x1, x0], [0, 0], color="0.35", lw=0.6, ls="-.", zorder=3)
    marques = [m for m in b["marques"] if m.get("x") is not None]
    r = 0.014 * (x1 - x0)
    for dessus in (True, False):
        lot = sorted((m for m in marques if (m["genre"] == "cdg") is dessus), key=lambda m: -m["x"])
        pas = max((0.0125 * (x1 - x0) * len(texte_nu(m["texte"])) for m in lot), default=0.0) + 0.02 * (x1 - x0)
        places: list[float] = []
        for m in lot:  # de gauche (nez, x grand) à droite
            places.append(min(m["x"], places[-1] - pas) if places else m["x"])
        if places:
            decale = (sum(m["x"] for m in lot) - sum(places)) / len(places)
            places = [p + decale for p in places]
        for m, p in zip(lot, places):
            haut = (demi + 0.045 * (x1 - x0)) * (1 if dessus else -1)
            couleur = couleur_mpl(m.get("couleur"), "#111111")
            ax.plot([m["x"], p], [0, haut], color=couleur, lw=0.7, zorder=3.5)
            ax.text(p, haut, texte_nu(m["texte"]), ha="center", va="bottom" if dessus else "top", fontsize=8, color="0.1")
    for m in marques:
        couleur = couleur_mpl(m.get("couleur"), "#111111")
        if m["genre"] == "cdg":
            sh.symbole_cdg(ax, m["x"], 0.0, r)
        elif m["genre"] == "foyer":
            sh.symbole_foyer(ax, m["x"], 0.0, r, couleur=couleur)
        else:
            ax.plot([m["x"]], [0.0], "D", ms=6, mfc="white", mec=couleur, mew=1.2, zorder=6)
    ax.set_xlim(x1 + 0.02 * (x1 - x0), x0 - 0.02 * (x1 - x0))
    marge = demi + 0.10 * (x1 - x0)
    ax.set_ylim(-marge, marge)
    ax.set_aspect("equal")
    ax.set_axis_off()


# -- la mise en page ------------------------------------------------------------------------------


class Planche:
    """Place des blocs de haut en bas dans un cadre d'une figure, en pouces ; rend la hauteur qui reste.

    Les marges de chaque graphique sont **mesurées** (graduations et titres d'axes compris) : rien ne
    déborde, rien n'est coupé, quelle que soit la version de Matplotlib.
    """

    def __init__(self, fig: Any, x: float, largeur: float, haut: float) -> None:
        self.fig, self.x, self.largeur, self.y = fig, x, largeur, haut

    def _axes(self, x: float, y: float, w: float, h: float) -> Any:
        W, H = self.fig.get_size_inches()
        return self.fig.add_axes((x / W, y / H, w / W, h / H))

    def texte(self, texte: str, taille: float, *, couleur: str = "black", gras: bool = False, centre: bool = False,
              apres: float = 0.06, titre: bool = True, retrait: float = 0.0) -> None:
        """Un paragraphe replié à la largeur du cadre."""
        W, H = self.fig.get_size_inches()
        for ligne in replier(texte, taille, self.largeur - retrait, gras=gras, titre=titre):
            self.fig.text((self.x + retrait + (self.largeur / 2 if centre else 0.0)) / W, self.y / H, ligne, fontsize=taille, color=couleur,
                          ha="center" if centre else "left", va="top", fontweight="bold" if gras else "normal",
                          **({"fontfamily": POLICE_TITRE} if titre else {}))
            self.y -= 1.32 * taille / 72
        self.y -= apres

    def legende(self, series: Sequence[Mapping[str, Any]], taille: float = 8.0) -> None:
        """Une légende sur toute la largeur, au-dessus des graphiques : jamais sur une courbe."""
        from matplotlib.lines import Line2D

        utiles = [s for s in series if s.get("nom") and not s.get("muette")]
        if not utiles:
            return
        vues: dict[str, Any] = {}
        for s in utiles:
            vues.setdefault(str(s["nom"]), s)
        noms = [texte_mpl(n) for n in vues]
        traits = [Line2D([], [], color=couleur_mpl(s["couleur"]), lw=1.6, ls=_trait(s.get("tirets"), 1.6)) for s in vues.values()]
        W, H = self.fig.get_size_inches()
        colonnes = max(1, min(len(noms), 5, int(self.largeur / (0.60 + 0.066 * taille / 8 * max(len(texte_nu(n)) for n in vues)))))
        leg = self.fig.legend(traits, noms, loc="upper center", ncol=colonnes, fontsize=taille, frameon=False, handlelength=2.6,
                              columnspacing=1.4, borderpad=0.1, labelspacing=0.3, bbox_to_anchor=((self.x + self.largeur / 2) / W, self.y / H))
        self.y -= leg.get_window_extent(self._rendu()).height / self.fig.dpi + 0.08

    def _rendu(self) -> Any:
        return self.fig.canvas.get_renderer()

    def graphiques(self, blocs: Sequence[Mapping[str, Any]], colonnes: int, hauteur: float | None = None) -> None:
        """Des graphiques en grille ; ``hauteur`` : la place à ne pas dépasser (tout est alors réduit ensemble)."""
        import cfd_plot as cp

        petit = len(blocs) > 1
        rangs, l_case, h_case = cases(blocs, colonnes, self.largeur)
        barres = [b for b in blocs if b["genre"] == "carte"]
        cle_barre = [(tuple(b["niveaux"]), tuple(b["couleurs"])) for b in barres]
        commune = bool(barres) and len(set(cle_barre)) == 1
        if hauteur is not None and rangs * h_case + 0.16 * (rangs - 1) + (0.6 if commune else 0.0) > hauteur:
            h_case = (hauteur - (0.6 if commune else 0.0) - 0.16 * (rangs - 1)) / rangs
        haut = self.y
        axes = []
        for k, b in enumerate(blocs):
            i, j = divmod(k, colonnes)
            # la dernière rangée, incomplète, est centrée
            n_rang = min(colonnes, len(blocs) - i * colonnes)
            x = self.x + j * (l_case + 0.18) + (colonnes - n_rang) * (l_case + 0.18) / 2
            y = haut - (i + 1) * h_case - i * 0.16
            ax = self._axes(x + 0.6, y + 0.45, l_case - 0.7, h_case - 0.7)
            (tracer_carte if b["genre"] == "carte" else tracer_courbes)(ax, b, petit=petit)
            if b.get("titre"):
                cp.set_title(ax, texte_mpl(b["titre"]), fontsize=8.5, fontweight="bold", color="0.1", pad=5)
            if b["genre"] == "carte" and not commune:
                self._barre(b, x + 0.6, l_case - 0.7, None, ax)
            axes.append((ax, (x, y, l_case, h_case)))
        self._ajuster(axes)
        self.y = haut - rangs * h_case - (rangs - 1) * 0.16
        if commune:
            large = min(self.largeur, 4.6)
            self.y -= 0.12
            self._barre(barres[0], self.x + (self.largeur - large) / 2, large, self.y - 0.13)
            self.y -= 0.58
        self.y -= 0.10

    def _ajuster(self, axes: Sequence[tuple[Any, tuple[float, float, float, float]]]) -> None:
        """Chaque axe remplit sa case, débordements mesurés ; tous ont les mêmes marges, donc la même taille."""
        W, H = self.fig.get_size_inches()
        for _ in range(2):  # les graduations changent avec la taille : un second passage suffit
            rendu, marges = self._rendu(), np.zeros(4)
            for ax, _ in axes:
                boite, dedans = ax.get_tightbbox(rendu), ax.get_window_extent(rendu)
                marges = np.maximum(marges, np.array([dedans.x0 - boite.x0, dedans.y0 - boite.y0, boite.x1 - dedans.x1,
                                                      boite.y1 - dedans.y1]) / self.fig.dpi)
            g, b, d, h = marges + 0.02
            for ax, (x, y, lw, lh) in axes:
                ax.set_position(((x + g) / W, (y + b) / H, max(0.2, lw - g - d) / W, max(0.2, lh - b - h) / H))

    def _barre(self, b: Mapping[str, Any], x: float, largeur: float, y: float | None, ax: Any = None) -> None:
        """La barre de couleurs : en bande sous les cartes, ou au bord d'une carte qui a sa propre échelle."""
        from matplotlib.cm import ScalarMappable
        from matplotlib.colors import BoundaryNorm, ListedColormap

        niveaux = np.asarray(b["niveaux"], dtype=float)
        cmap = ListedColormap([couleur_mpl(c) for c in b["couleurs"]])
        source = ScalarMappable(norm=BoundaryNorm(niveaux, cmap.N), cmap=cmap)
        source.set_array([])
        pas = -(-len(niveaux) // 12)
        cax = ax.inset_axes((1.03, 0.0, 0.035, 1.0)) if y is None else self._axes(x, y, largeur, 0.12)
        cax._cfd_dans_un_autre = y is None
        cb = self.fig.colorbar(source, cax=cax, orientation="vertical" if y is None else "horizontal", ticks=niveaux[::pas])
        textes = [nombre(v) for v in niveaux[::pas]]
        dessous, dessus = b.get("deborde") or (False, False)
        if dessous:
            textes[0] = f"< {textes[0]}"
        if dessus and (len(niveaux) - 1) % pas == 0:
            textes[-1] = f"> {textes[-1]}"
        cb.ax.set_xticklabels(textes) if y is not None else cb.ax.set_yticklabels(textes)
        cb.ax.minorticks_off()
        cb.ax.tick_params(labelsize=6.5 if y is None else 7.5, length=2)
        if y is not None:
            cb.set_label(texte_mpl(b.get("barre")), fontsize=8.5, labelpad=2)

    def hauteur_silhouette(self, b: Mapping[str, Any]) -> float:
        long = float(b["x1"]) - float(b["x0"])
        demi = max(float(b["z1"]), -float(b["z0"]), 0.04 * long) + 0.10 * long
        return min(2.6, self.largeur * 2 * demi / (1.04 * long))

    def silhouette(self, b: Mapping[str, Any]) -> None:
        h = self.hauteur_silhouette(b)
        tracer_silhouette(self._axes(self.x, self.y - h, self.largeur, h), b)
        self.y -= h + 0.08

    def tableau(self, b: Mapping[str, Any], place: float, debut: int = 0) -> int:
        """Les lignes du tableau à partir de ``debut`` qui tiennent dans ``place`` ; rend la première qui n'y tient pas."""
        entetes, lignes = list(b.get("entetes") or []), [list(x) for x in b["lignes"]]
        n = max([len(entetes), *(len(x) for x in lignes)], default=0)
        if not n:
            return len(lignes)
        taille = 7.5 if n <= 6 else 6.5
        nat = [max([largeur_texte(texte_mpl(x[j]), taille) for x in [entetes, *lignes] if j < len(x)] or [0.0]) + 0.16 for j in range(n)]
        total = sum(nat)
        if total > self.largeur:  # seules les colonnes larges sont repliées
            seuil = self.largeur / n
            fixes = sum(w for w in nat if w <= seuil)
            larges = sum(w for w in nat if w > seuil)
            nat = [w if w <= seuil else w * (self.largeur - fixes) / larges for w in nat]
        elif total < 0.6 * self.largeur:
            nat = [w * 0.6 * self.largeur / total for w in nat]
        W, H = self.fig.get_size_inches()
        pas = 1.35 * taille / 72
        fin = self.y - place

        def poser(cellules: Sequence[Any], gras: bool, fond: str | None) -> bool:
            replies = [replier(str(c), taille, nat[j] - 0.12, gras=gras, titre=False) or [""] for j, c in enumerate(cellules)]
            h = max((len(r) for r in replies), default=1) * pas + 0.05
            if self.y - h < fin:
                return False
            if fond:
                from matplotlib.patches import Rectangle

                self.fig.add_artist(Rectangle((self.x / W, (self.y - h) / H), sum(nat) / W, h / H, facecolor=fond, edgecolor="none", zorder=-1))
            x = self.x
            for j, r in enumerate(replies):
                droite = j > 0 and bool(re.match(r"^[\s+−-]*[\d—]", texte_nu(cellules[j])))
                for k, ligne in enumerate(r):
                    self.fig.text((x + (nat[j] - 0.06 if droite else 0.06)) / W, (self.y - 0.04 - k * pas) / H, ligne, fontsize=taille,
                                  ha="right" if droite else "left", va="top", fontweight="bold" if gras else "normal", color="0.1")
                x += nat[j]
            self.y -= h
            return True

        if entetes and any(texte_nu(e) for e in entetes) and not poser(entetes, True, "#E4EAF2"):
            return debut
        for i in range(debut, len(lignes)):
            if not poser(lignes[i], False, "#F6F7F9" if i % 2 else None):
                return i
        self.y -= 0.12
        return len(lignes)


def cases(blocs: Sequence[Mapping[str, Any]], colonnes: int, largeur: float) -> tuple[int, float, float]:
    """(rangées, largeur, hauteur) des cases d'une grille de graphiques, à leur taille naturelle."""
    l_case = (largeur - 0.18 * (colonnes - 1)) / colonnes
    return (-(-len(blocs) // colonnes), l_case,
            l_case * max(RAPPORTS[b["genre"]] for b in blocs) + (0.22 if any(b.get("titre") for b in blocs) else 0.0))


def hauteur(p: Planche, b: Mapping[str, Any]) -> float:
    """La hauteur naturelle d'un bloc graphique (pouces), légende et barre de couleurs comprises."""
    if b["genre"] == "silhouette":
        return p.hauteur_silhouette(b) + 0.08
    panneaux = b["panneaux"] if b["genre"] == "mosaique" else [b]
    rangs, _, h = cases(panneaux, b.get("colonnes") or colonnes_de(panneaux, p.largeur), p.largeur)
    noms = {s["nom"] for s in legende_de(panneaux) if s.get("nom") and not s.get("muette")}
    return (rangs * h + 0.16 * (rangs - 1) + 0.1 + (0.2 * -(-len(noms) // 4) + 0.1 if noms else 0.0)
            + (0.7 if any(x["genre"] == "carte" for x in panneaux) else 0.0))


_MESURES: dict[tuple[str, float, bool, bool], float] = {}


def largeur_texte(texte: str, taille: float, *, gras: bool = False, titre: bool = False) -> float:
    """Largeur d'une ligne (pouces), dans la police où elle sera écrite."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath

    cle = (texte, taille, gras, titre)
    if cle not in _MESURES:
        if len(_MESURES) > 50_000:
            _MESURES.clear()
        fonte = FontProperties(family=POLICE_TITRE if titre else None, size=taille, weight="bold" if gras else "normal")
        _MESURES[cle] = float(TextPath((0, 0), texte, prop=fonte).get_extents().x1) / 72 if texte.strip() else 0.0
    return _MESURES[cle]


def replier(texte: str, taille: float, largeur: float, *, gras: bool = False, titre: bool = False) -> list[str]:
    """Le texte en lignes d'au plus ``largeur`` pouces ; les retours de l'auteur sont gardés."""
    lignes = []
    for paragraphe in str(texte).split("\n"):
        courante = ""
        for mot in re.split(r"[ \t]+", paragraphe.strip()):
            essai = f"{courante} {mot}" if courante else mot
            if courante and largeur_texte(texte_mpl(essai), taille, gras=gras, titre=titre) > largeur:
                lignes.append(courante)
                courante = mot
            else:
                courante = essai
        lignes.append(courante)
    return [texte_mpl(x) for x in lignes]


def colonnes_de(panneaux: Sequence[Mapping[str, Any]], largeur: float) -> int:
    return 1 if len(panneaux) == 1 else 3 if len(panneaux) > 4 and largeur > 7.5 else 2


def legende_de(blocs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Les séries de tous les panneaux, une fois chacune (elles ont les mêmes noms d'un panneau à l'autre)."""
    return [s for b in blocs if b["genre"] == "courbes" for s in b.get("series") or ()]


class SansFigure(ValueError):
    """Une vue faite de textes et de tableaux seulement."""


# -- une figure seule --------------------------------------------------------------------------------


def figure_vide(largeur: float, haut: float = 60.0) -> Any:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(largeur, haut), dpi=100)
    FigureCanvasAgg(fig)
    return fig


def figure(vue: Mapping[str, Any], largeur: float | None = None) -> Any:
    """La vue entière (sans textes ni tableaux) sur une figure cadrée au plus juste.

    ``largeur`` (pouces) : celle de la page où la figure ira ; sans elle, une mosaïque s'élargit avec ses panneaux.
    """
    blocs = [b for b in vue["blocs"] if b["genre"] not in ("texte", "tableau")]
    if not blocs:
        raise SansFigure("cette vue n'a pas de figure")
    panneaux = max((len(b["panneaux"]) for b in blocs if b["genre"] == "mosaique"), default=1)
    largeur = largeur or (LARGEUR if panneaux == 1 else 1.5 * LARGEUR if panneaux <= 4 else 2.0 * LARGEUR)
    haut = 60.0
    fig = figure_vide(largeur, haut)
    p = Planche(fig, 0.06, largeur - 0.12, haut - 0.08)
    if vue.get("titre"):
        p.texte(vue["titre"], 11, gras=True, centre=True, apres=0.02)
    if vue.get("sous"):
        p.texte(vue["sous"], 9, couleur="0.4", centre=True, apres=0.05)
    for b in blocs:
        poser(p, b)
    pied(p, vue)
    # la figure a la hauteur de son contenu : tout est redescendu d'autant
    utile = haut - p.y + 0.02
    _recadrer(fig, haut, utile)
    return fig


def pied(p: Planche, vue: Mapping[str, Any]) -> None:
    """Le point d'application des moments et les entrées constantes, en petit sous la figure."""
    for ligne in vue.get("pied") or ():
        p.texte(ligne, TAILLE_PIED, couleur="0.4", centre=True, apres=0.0)


def hauteur_pied(p: Planche, vue: Mapping[str, Any]) -> float:
    return sum(len(replier(x, TAILLE_PIED, p.largeur, titre=True)) for x in vue.get("pied") or ()) * 1.32 * TAILLE_PIED / 72


def poser(p: Planche, b: Mapping[str, Any], place: float | None = None) -> None:
    """Un bloc graphique (courbes, carte, mosaïque, silhouette) à la suite dans la planche."""
    if b["genre"] == "silhouette":
        p.silhouette(b)
        return
    panneaux = b["panneaux"] if b["genre"] == "mosaique" else [b]
    avant = p.y
    p.legende(legende_de(panneaux))
    p.graphiques(panneaux, b.get("colonnes") or colonnes_de(panneaux, p.largeur), None if place is None else place - (avant - p.y))


def _recadrer(fig: Any, haut: float, utile: float) -> None:
    from matplotlib.transforms import Bbox

    W, _ = fig.get_size_inches()

    def y(v: float) -> float:
        return (v * haut - (haut - utile)) / utile

    # positions d'abord, taille ensuite : les axes gardent leurs pouces
    for ax in fig.axes:
        if getattr(ax, "_cfd_dans_un_autre", False):  # la barre au bord d'une carte suit sa carte
            continue
        q = ax.get_position()
        ax.set_position(Bbox.from_extents(q.x0, y(q.y0), q.x1, y(q.y1)))
    for t in fig.texts:
        t.set_y(y(t.get_position()[1]))
    for leg in fig.legends:
        ancre = leg.get_bbox_to_anchor().transformed(fig.transFigure.inverted())
        leg.set_bbox_to_anchor((ancre.x0, y(ancre.y0)), transform=fig.transFigure)
    fig.set_size_inches(W, utile)


def octets(vue: Mapping[str, Any], format_: str = "svg", dpi: int = 300, *, largeur: float | None = None) -> bytes:
    """La figure d'une vue, en ``svg``, ``png`` ou ``pdf``."""
    if format_ not in ("svg", "png", "pdf"):
        raise ValueError(f"format {format_!r} inconnu (svg, png, pdf)")
    tampon = io.BytesIO()
    with style():
        fig = figure(vue, largeur)
        metas = {"svg": {"Date": None}, "pdf": {"CreationDate": None}, "png": {"Software": None}}[format_]
        fig.savefig(tampon, format=format_, dpi=dpi, facecolor="white", bbox_inches=None, metadata=metas)
    return tampon.getvalue()
