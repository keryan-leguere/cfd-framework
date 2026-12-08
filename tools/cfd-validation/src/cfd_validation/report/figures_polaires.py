"""Polaires des tables, tracées par ``cfd_plot.batch_plot`` (profil « paper », SVG).

Une figure par table, par abscisse et par condition (les autres axes sur un de
leurs nœuds) :

- **trait vermillon** : le code, appelé finement de ``ecart × étendue`` avant
  la première borne à autant après la dernière ;
- **points bleus** : les nœuds de la table, par-dessus ;
- **zones grisées** : au-delà des bornes, avec la consigne déclarée du côté
  (« Saturé », « Extrapolé ») ; pointillés aux bornes ; grille fine sous les courbes ;
- **abscisse en valeur absolue** (``absolus``) : la polaire va de ``−max`` à
  ``+max`` ; la moitié négative, teintée et marquée « Miroir », est l'image de
  la table (le code y lit ``|x|``), ses nœuds en **points creux**, l'axe de
  symétrie en tiret-point à 0 ; la courbe du code doit y être le reflet exact
  de l'autre moitié ;
- **zones hachurées** : hors de la condition de lecture de la table, quand
  l'abscisse est l'entrée conditionnée (« Hors condition », ``mach > 0.8``) —
  le code n'y lit pas la table, la courbe s'y interrompt.

Ce que les trois tests vérifient s'y lit d'un coup d'œil : la courbe passe par
les points (lecture), elle est droite entre eux (interpolation), elle est plate
ou prolonge la dernière maille dans la zone grisée (bornes).

Deux regroupements en option, sur un axe de condition (``Polaires.superposer``, sinon le
premier qui varie) :

- ``superposer`` (``fold`` « overlay » de ``batch_plot``) : toutes ses valeurs sur
  les mêmes axes, sous ``SUPERPOSITION/`` — une couleur par valeur, le trait
  pour le code, les points pour la table ;
- ``cote_a_cote`` (``fold`` « subplot ») : les mêmes figures, une case chacune
  sur une seule planche, échelles communes, sous ``COTE_A_COTE/``.

Chaque courbe du code porte aussi son nom **à droite des axes**, hors du tracé,
en face de son bout et relié à lui par un trait fin (« Code », ou la valeur de
la condition sur une figure superposée), dans sa couleur : elle se lit sans la
légende, en noir et blanc comme pour un lecteur qui confond les couleurs, et
rien ne masque la courbe ni les nœuds. La légende reste (sur une figure
superposée, plus à droite encore, au-delà des étiquettes).

Arborescence, sous le dossier donné ::

    <TABLE>/POLAIRE_<AXE>/<COND>_<v>/…/<TABLE>_vs_<axe>.svg
    <TABLE>/POLAIRE_<AXE>/SUPERPOSITION/…/<TABLE>_vs_<axe>_by_<COND>.svg
    <TABLE>/POLAIRE_<AXE>/COTE_A_COTE/…/<TABLE>_vs_<axe>_by_<COND>.svg
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cfd_validation.engine.polaires import COLONNE_MIROIR, COLONNE_VALEUR, Polaire
from cfd_validation.report.figures import BLEU, VERMILLON, _cfd_plot, _fichier
from cfd_validation.report.figures_tables import FORMATS_TABLES

__all__ = ["DOSSIER_COTE_A_COTE", "DOSSIER_SUPERPOSITION", "HabillagePolaire", "Libelles", "tracer_polaires"]

#: Sous-dossier des figures superposées, dans chaque ``POLAIRE_<AXE>``.
DOSSIER_SUPERPOSITION = "SUPERPOSITION"
#: Sous-dossier des planches côte à côte (une case par valeur de la condition).
DOSSIER_COTE_A_COTE = "COTE_A_COTE"
#: Cases par planche côte à côte, au plus (3 × 3) ; au-delà, plusieurs planches numérotées.
CASES_MAX = 9
#: Libellé affiché d'un axe ou d'une table : ``"α"`` ou ``("α", "°")``.
Libelles = Mapping[str, "str | tuple[str, str]"]
#: Condition fictive des tables 1D : ``batch_plot`` veut au moins un point de vol.
_SEULE = "_seule"
ZONE = "#EDEDED"
#: Teinte de la moitié miroir d'une abscisse en valeur absolue (bleu très pâle).
ZONE_MIROIR = "#E3EDF6"
#: Consigne hors bornes telle qu'affichée dans la zone grisée.
CONSIGNES_AFFICHEES = {"sature": "Saturé", "extrapole": "Extrapolé"}
SOURCE_CODE = "code"
SOURCE_TABLE = "table"
#: Les nœuds de la table reportés en −x (abscisse en valeur absolue) : points creux.
SOURCE_MIROIR = "miroir"


def _libelle(libelles: Libelles, nom: str) -> tuple[str, str | None]:
    v = libelles.get(nom)
    if v is None:
        return nom, None
    if isinstance(v, str):
        return v, None
    return str(v[0]), (str(v[1]) if v[1] else None)


def _texte_valeur(v: float) -> str:
    return f"{v:g}".replace("-", "−")


def _unite(unite: str | None) -> str:
    if not unite:
        return ""
    return unite if unite.startswith("°") or unite == "%" else f" {unite}"


def _condition(texte: str) -> str:
    """``δm=-20°`` (étiquette de ``batch_plot``) → ``δm = −20°`` : espaces, vrai signe moins."""
    nom, egal, valeur = texte.rpartition("=")
    if not egal:
        return texte
    return f"{nom.strip()} = {valeur.strip().replace('-', '−')}"


def _entete(cp: Any, fig: Any, ax: Any, titre: str, sous_titre: str | None) -> None:
    """Titre en gras noir, conditions en dessous en gris, sans gras (à la place de ceux de batch_plot)."""
    if getattr(fig, "_suptitle", None) is not None:
        fig._suptitle.set_text("")
    cp.set_title(ax, titre, fontsize=10, fontweight="bold", color="black")
    if sous_titre:
        cp.set_subtitle(ax, sous_titre, fontsize=8.5, fontweight="normal", color="0.45")


def _grille(ax: Any) -> None:
    """Grille fine sous les courbes : principale grise continue, secondaire pointillée plus claire."""
    ax.set_axisbelow(True)
    ax.grid(True, which="major", color="0.82", lw=0.5, ls="-")
    ax.grid(True, which="minor", color="0.90", lw=0.4, ls=(0, (1, 2)))


#: Écart entre le cadre des axes et les étiquettes de droite, et entre deux étiquettes (points).
DECALAGE_ETIQUETTE = 6.0
TAILLE_ETIQUETTE = 6.5


def _etiqueter(ax: Any, courbes: Sequence[tuple[Any, str]]) -> tuple[list[Any], float]:
    """Chaque courbe porte son texte **à droite des axes**, hors du tracé, en face de son bout.

    Le texte est dans la couleur de la courbe, à la hauteur de son dernier
    point visible ; un trait fin l'y relie. Des étiquettes trop proches sont
    écartées verticalement (au moins une hauteur de texte), le trait gardant le
    lien avec la courbe. Tout est donné en coordonnées d'axes / données plus un
    décalage en points : si la mise en page change la taille des axes après
    coup, l'étiquette reste en face de sa courbe et à la même distance du cadre.

    Renvoie les annotations et leur largeur totale en points (texte + décalage),
    pour placer ce qui viendrait encore à droite (la légende superposée).
    """
    import numpy as np
    from matplotlib.text import Text
    from matplotlib.transforms import ScaledTranslation, blended_transform_factory

    x0, x1 = sorted(ax.get_xlim())  # l'autoscale est paresseux : on fige les limites avant de mesurer
    y0, y1 = sorted(ax.get_ylim())
    pt = ax.figure.dpi / 72.0
    bouts: list[tuple[Any, str, float, float]] = []
    for ligne, texte in courbes:
        x = np.asarray(ligne.get_xdata(), float)
        y = np.asarray(ligne.get_ydata(), float)
        ok = np.flatnonzero(np.isfinite(x) & np.isfinite(y) & (x >= x0) & (x <= x1))
        if ok.size == 0:
            continue
        i = int(ok[np.argmax(x[ok])])
        bouts.append((ligne, texte, float(x[i]), float(np.clip(y[i], y0, y1))))
    if not bouts:
        return [], 0.0

    # Étalement vertical, en points : ordre des bouts conservé, écart minimal d'une ligne de texte.
    ecran = np.array([ax.transData.transform((xb, yb))[1] for _, _, xb, yb in bouts]) / pt
    ordre = np.argsort(ecran)
    voulu = ecran[ordre]
    place = voulu.copy()
    pas = 1.25 * TAILLE_ETIQUETTE
    cadre = ax.get_window_extent()
    bas, haut = cadre.y0 / pt + 0.5 * pas, cadre.y1 / pt - 0.5 * pas
    for k in range(1, len(place)):
        place[k] = max(place[k], place[k - 1] + pas)
    if len(place) and place[-1] > haut:  # débordement en haut : on redescend tout le paquet
        place[-1] = haut
        for k in range(len(place) - 2, -1, -1):
            place[k] = min(place[k], place[k + 1] - pas)
    if len(place) and place[0] < bas:  # puis on remonte si le bas déborde (trop d'étiquettes : elles débordent en haut)
        place[0] = bas
        for k in range(1, len(place)):
            place[k] = max(place[k], place[k - 1] + pas)
    decalage = np.empty(len(bouts))
    decalage[ordre] = place - voulu

    fig = ax.figure
    bord = blended_transform_factory(ax.transAxes, ax.transData)
    textes = []
    for (ligne, texte, xb, yb), dy in zip(bouts, decalage):
        couleur = ligne.get_color()
        position = bord + ScaledTranslation(DECALAGE_ETIQUETTE / 72.0, float(dy) / 72.0, fig.dpi_scale_trans)
        textes.append(ax.annotate(
            texte, xy=(xb, yb), xycoords="data", xytext=(1.0, yb), textcoords=position,
            color=couleur, fontsize=TAILLE_ETIQUETTE, ha="left", va="center",
            annotation_clip=False, clip_on=False, zorder=ligne.get_zorder() + 0.6,
            arrowprops={"arrowstyle": "-", "color": couleur, "lw": 0.5, "alpha": 0.7,
                        "shrinkA": 1.0, "shrinkB": 1.5},
        ))
    rendu = fig.canvas.get_renderer()
    largeur = max(Text.get_window_extent(t, rendu).width for t in textes) / pt  # le texte seul, sans son trait
    return textes, DECALAGE_ETIQUETTE + largeur


@dataclass(frozen=True)
class HabillagePolaire:
    """Le crochet ``on_before_save`` : zones hors bornes, consignes, légende, titres.

    Une dataclass de module, gelée : elle se sérialise, et ``batch_plot`` garde
    ses processus parallèles.
    """

    nom: str
    abscisse: str
    bornes: tuple[float, float]
    consignes: tuple[str | None, str | None]
    prolongements: tuple[float, float]
    superpose: str | None
    unidim: bool
    #: ``(colonne, libellé, unité)`` de chaque axe de condition.
    conditions: tuple[tuple[str, str, str | None], ...] = ()
    #: ``(min, max)`` que la condition de lecture laisse à l'abscisse ; ``None`` sans condition sur elle.
    domaine_condition: tuple[float, float] | None = None
    #: Abscisse en valeur absolue : tracée des deux côtés de 0, moitié négative en miroir.
    miroir: bool = False

    def _limites(self) -> tuple[float, float]:
        b0, b1 = self.bornes
        e = b1 - b0
        lo, hi = b0 - self.prolongements[0] * e, b1 + self.prolongements[1] * e
        if self.miroir:
            lo = -hi
        marge = 0.015 * (hi - lo)
        return lo - marge, hi + marge

    def _intervalles_hors_bornes(self, lo: float, hi: float) -> list[tuple[float, float, int]]:
        """``(début, fin, côté)`` de chaque zone hors des bornes (côté 0 : min, 1 : max)."""
        b0, b1 = self.bornes
        zones = []
        if self.prolongements[1] > 0:
            zones.append((b1, hi, 1))
            if self.miroir:
                zones.append((lo, -b1, 1))
        if self.prolongements[0] > 0:
            # En miroir, sous le premier nœud |x| < b0 : la bande centrale ]−b0, b0[.
            zones.append((-b0, b0, 0) if self.miroir else (lo, b0, 0))
        return zones

    def _zones(self, ax: Any) -> None:
        from matplotlib.transforms import blended_transform_factory

        lo, hi = self._limites()
        trans = blended_transform_factory(ax.transData, ax.transAxes)
        bornes = list(self.bornes)
        if self.miroir:
            bornes += [-b for b in self.bornes if b > 0]
            self._moitie_miroir(ax, lo, trans)
        for b in bornes:
            ax.axvline(b, color="0.45", lw=0.6, ls=(0, (1.5, 1.5)), zorder=1)
        for debut, fin, k in self._intervalles_hors_bornes(lo, hi):
            if fin <= debut:
                continue
            ax.axvspan(debut, fin, facecolor=ZONE, edgecolor="none", zorder=0.2)
            consigne = self.consignes[k]
            if consigne and self._hors_condition_entiere(debut, fin):
                consigne = None  # la table n'y est pas lue : pas de consigne à afficher
            if consigne:  # sous les courbes (zorder 1.5) : le texte ne les coupe pas
                ax.text((debut + fin) / 2, 0.97, CONSIGNES_AFFICHEES.get(consigne, consigne.capitalize()),
                        transform=trans, rotation=90, ha="center", va="top",
                        fontsize=6.5, color="0.35", style="italic", zorder=1.5)
        ax.set_xlim(lo, hi)
        self._hors_condition(ax, lo, hi)

    def _moitie_miroir(self, ax: Any, lo: float, trans: Any) -> None:
        """La moitié négative teintée (image de la table en |x|), l'axe de symétrie en 0, son nom en haut."""
        b0, b1 = self.bornes
        ax.axvspan(lo, 0.0, facecolor=ZONE_MIROIR, edgecolor="none", zorder=0)
        ax.axvline(0.0, color="0.30", lw=0.7, ls=(0, (6, 2, 1, 2)), zorder=1)
        centre = -(b0 + b1) / 2
        ax.text(centre, 0.97, f"Miroir : lue en |{self.abscisse}|", transform=trans, ha="center", va="top",
                fontsize=6.5, color="0.30", style="italic", zorder=1.5,
                bbox={"boxstyle": "round,pad=0.15", "facecolor": ZONE_MIROIR, "edgecolor": "none", "alpha": 0.9})

    def _hors_condition_entiere(self, debut: float, fin: float) -> bool:
        """``[debut, fin]`` est-il entièrement hors de la condition de lecture ?"""
        if self.domaine_condition is None:
            return False
        c_lo, c_hi = self.domaine_condition
        return fin <= c_lo or debut >= c_hi

    def _hors_condition(self, ax: Any, lo: float, hi: float) -> None:
        """Hachures là où le code ne lit pas la table (condition de lecture), sous les courbes."""
        if self.domaine_condition is None:
            return
        from matplotlib.transforms import blended_transform_factory

        trans = blended_transform_factory(ax.transData, ax.transAxes)
        c_lo, c_hi = self.domaine_condition
        for debut, fin in ((lo, min(c_lo, hi)), (max(c_hi, lo), hi)):
            if fin <= debut:
                continue
            ax.axvspan(debut, fin, facecolor="none", edgecolor="0.6", hatch="////", lw=0.0, zorder=0.5)
            ax.axvline(fin if debut == lo else debut, color="0.35", lw=0.6, ls=(0, (4, 2)), zorder=1)
            ax.text((debut + fin) / 2, 0.03, "Hors condition", transform=trans, ha="center", va="bottom",
                    fontsize=6.5, color="0.35", style="italic", zorder=1.5,
                    bbox={"boxstyle": "round,pad=0.15", "facecolor": "white", "edgecolor": "none", "alpha": 0.9})

    def _legende_simple(self, cp: Any, ax: Any) -> None:
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch

        poignees: list[Any] = [
            Line2D([], [], color=VERMILLON, lw=1.2, label="Code"),
            Line2D([], [], color=BLEU, marker="o", ls="", ms=4, label="Table (nœuds)"),
        ]
        if self.miroir:
            poignees.append(Line2D([], [], color=BLEU, marker="o", ls="", ms=4, markerfacecolor="white",
                                   label="Table (image miroir)"))
        if any(p > 0 for p in self.prolongements):
            poignees.append(Patch(facecolor=ZONE, edgecolor="none", label="Hors des bornes"))
        if self.miroir:
            poignees.append(Patch(facecolor=ZONE_MIROIR, edgecolor="none", label=f"Miroir ({self.abscisse} < 0)"))
        if self.domaine_condition is not None:
            poignees.append(Patch(facecolor="none", edgecolor="0.6", hatch="////", lw=0.0, label="Hors condition"))
        cp.make_legend(ax, handles=poignees, fontsize=7)

    def _legende_superposee(self, cp: Any, ax: Any, largeur_etiquettes: float) -> None:
        """À droite des axes, au-delà des étiquettes des courbes (``largeur_etiquettes``, en points)."""
        from matplotlib.lines import Line2D
        from matplotlib.transforms import ScaledTranslation

        prefixe = f"{SOURCE_TABLE} · "
        poignees = []
        for ligne in ax.get_lines():
            etiquette = str(ligne.get_label())
            if etiquette.startswith(prefixe):
                poignees.append(Line2D([], [], color=ligne.get_color(), marker="o", ms=3.5, lw=1.0,
                                       label=_condition(etiquette[len(prefixe):])))
        titre = "Trait : code — Points : table" + (" (creux : miroir)" if self.miroir else "")
        cp.make_legend(ax, handles=poignees, fontsize=6.5, title=titre,
                       title_fontsize=6.5, loc="center left", bbox_to_anchor=(1.0, 0.5),
                       bbox_transform=ax.transAxes + ScaledTranslation(
                           (largeur_etiquettes + 2 * DECALAGE_ETIQUETTE) / 72.0, 0.0, ax.figure.dpi_scale_trans),
                       ncol=2 if len(poignees) > 12 else 1)

    def _etiquettes(self, ax: Any) -> float:
        """« Code » au bout de la courbe du code ; sur une figure superposée, la valeur de la condition."""
        prefixe = f"{SOURCE_CODE} · "
        courbes = []
        for ligne in ax.get_lines():
            etiquette = str(ligne.get_label())
            if etiquette == SOURCE_CODE:
                courbes.append((ligne, "Code"))
            elif etiquette.startswith(prefixe):
                courbes.append((ligne, _condition(etiquette[len(prefixe):])))
        return _etiqueter(ax, courbes)[1]

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        cp = _cfd_plot()
        _grille(ax)
        self._zones(ax)
        for ligne in ax.get_lines():  # les nœuds de la table : des points pleins ; leurs images : creux
            etiquette = str(ligne.get_label())
            if etiquette.startswith(SOURCE_TABLE):
                ligne.set_markerfacecolor(ligne.get_color())
            elif etiquette.startswith(SOURCE_MIROIR):
                ligne.set_markerfacecolor("white")
                ligne.set_markeredgecolor(ligne.get_color())
        largeur = self._etiquettes(ax)
        if context.fold_layout == "subplot":
            # Une case par valeur de la condition : le titre de la planche une fois, en
            # gras noir ; dans chaque case, ses conditions en gris (même règle qu'ailleurs).
            valeurs = {**context.flight_point, **context.fixed_sweeps}
            conditions = [f"{libelle} = {_texte_valeur(valeurs[col])}{_unite(unite)}"
                          for col, libelle, unite in self.conditions if col in valeurs]
            if fig._suptitle is None:  # batch_plot en pose un ; sinon, on le crée
                cp.set_suptitle(fig, "")
            fig._suptitle.set_text(f"{self.nom} vs. {self.abscisse}")
            fig._suptitle.set_fontweight("bold")
            fig._suptitle.set_color("black")
            cp.set_title(ax, ", ".join(conditions), fontsize=8.5, fontweight="normal", color="0.45")
            if context.panel_index == 0:
                self._legende_simple(cp, ax)
            elif ax.get_legend() is not None:
                ax.get_legend().remove()
        elif context.fold_layout == "overlay":
            valeurs = {**context.flight_point, **context.fixed_sweeps}
            superpose = ""
            restant = []
            for col, libelle, unite in self.conditions:
                if col == self.superpose:
                    superpose = libelle
                elif col in valeurs:
                    restant.append(f"{libelle} = {_texte_valeur(valeurs[col])}{_unite(unite)}")
            n = len(str(context.fold_label or "").split(" / "))
            ligne2 = f"{n} valeurs de {superpose} superposées" + (f" — {', '.join(restant)}" if restant else "")
            _entete(cp, fig, ax, f"{self.nom} vs. {self.abscisse}", ligne2)
            self._legende_superposee(cp, ax, largeur)
        else:
            valeurs = {**context.flight_point, **context.fixed_sweeps}
            conditions = [f"{libelle} = {_texte_valeur(valeurs[col])}{_unite(unite)}"
                          for col, libelle, unite in self.conditions if col in valeurs]
            _entete(cp, fig, ax, f"{self.nom} vs. {self.abscisse}", ", ".join(conditions))
            self._legende_simple(cp, ax)


def _dictionnaires(p: Polaire, libelles: Libelles) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """``configuration_dict``, ``y_axis_dict``, ``sweep_dict``, ``flight_point_dict`` de ``batch_plot``."""
    code, noeuds = p.code.copy(), p.noeuds.copy()
    conditions = list(p.conditions)
    if not conditions:
        code[_SEULE] = 0.0
        noeuds[_SEULE] = 0.0
        conditions = [_SEULE]
    images = noeuds.pop(COLONNE_MIROIR).to_numpy(dtype=bool)
    configuration = {
        SOURCE_CODE: {"df": code, "label": SOURCE_CODE, "color": VERMILLON, "marker": "", "linewidth": 1.2},
        SOURCE_TABLE: {"df": noeuds.loc[~images], "label": SOURCE_TABLE, "color": BLEU, "marker": "o",
                       "linestyle": "none", "markersize": 3.5, "markeredgewidth": 0.0},
    }
    if p.miroir and images.any():
        configuration[SOURCE_MIROIR] = {"df": noeuds.loc[images], "label": SOURCE_MIROIR, "color": BLEU,
                                        "marker": "o", "linestyle": "none", "markersize": 3.5,
                                        "markeredgewidth": 0.7, "markerfacecolor": "white"}
    nom_y, unite_y = _libelle(libelles, p.nom)
    y = {p.nom: {"col_name": COLONNE_VALEUR, "literal_name": nom_y, "y_save_name": _fichier(p.nom),
                 **({"unit": unite_y} if unite_y else {})}}
    nom_x, unite_x = _libelle(libelles, p.axe)
    balayage = {p.axe: {"col_name": p.axe, "literal_name": nom_x, "label": nom_x, "x_save_name": _fichier(p.axe),
                        "polar_prefix": f"POLAIRE_{_fichier(p.axe).upper()}",
                        **({"unit": unite_x} if unite_x else {})}}
    points = {}
    for c in conditions:
        nom_c, unite_c = _libelle(libelles, c) if c != _SEULE else ("", None)
        points[c] = {"label": nom_c, "save_name": _fichier(c).upper(), **({"unit": unite_c} if unite_c else {})}
    return configuration, y, balayage, points


def tracer_polaires(
    polaires: Sequence[Polaire],
    dossier: str | Path,
    *,
    libelles: Libelles | None = None,
    superposer: bool = True,
    cote_a_cote: bool = True,
    formats: Sequence[str] = FORMATS_TABLES,
    n_jobs: int = -1,
    crochets: Sequence[Any] = (),
) -> list[Path]:
    """Les polaires sous ``dossier/<TABLE>/`` ; lève ``FiguresIndisponibles`` sans cfd-plot.

    ``superposer`` / ``cote_a_cote`` : les deux regroupements sur l'axe
    ``Polaires.superposer`` (sinon le premier qui varie ; rien pour une table 1D).

    ``crochets`` : d'autres ``on_before_save(fig, ax, context)`` de ``batch_plot``,
    appelés **après** l'habillage (zones, légende, titres posés), dans l'ordre —
    ce qu'un appelant ajoute à toutes ces polaires (un faisceau de dispersion).
    Picklables pour garder ``n_jobs``.
    """
    import matplotlib as mpl

    cp = _cfd_plot()
    libelles = dict(libelles or {})
    racine = Path(dossier)
    fichiers: list[Path] = []
    for p in polaires:
        configuration, y, balayage, points = _dictionnaires(p, libelles)
        nom_x, _ = _libelle(libelles, p.axe)
        habillage = HabillagePolaire(
            nom=_libelle(libelles, p.nom)[0], abscisse=nom_x, bornes=p.bornes, consignes=p.consignes,
            prolongements=p.prolongements, superpose=p.superpose, unidim=not p.conditions,
            conditions=tuple((c, *_libelle(libelles, c)) for c in p.conditions),
            domaine_condition=p.domaine_condition, miroir=p.miroir,
        )
        fold = []
        if p.superpose is not None:
            n = int(p.noeuds[p.superpose].nunique())
            if superposer:
                fold.append(cp.FoldSpec(kind="context", layout="overlay", over=(p.superpose,),
                                        max_panels=max(2, n), folder=DOSSIER_SUPERPOSITION))
            if cote_a_cote:
                fold.append(cp.FoldSpec(kind="context", layout="subplot", over=(p.superpose,),
                                        max_panels=min(max(2, n), CASES_MAX), max_cols=3,
                                        folder=DOSSIER_COTE_A_COTE))
        with mpl.rc_context():  # batch_plot applique son profil globalement : on le rend en sortant
            fichiers += cp.batch_plot(
                configuration_dict=configuration, y_axis_dict=y, sweep_dict=balayage, flight_point_dict=points,
                output_base=racine / _fichier(p.nom), style_profile="paper", formats=tuple(formats),
                on_before_save=[habillage, *crochets] if crochets else habillage, report=False, verbose=False, n_jobs=n_jobs, fold=fold or None,
            )
    return [Path(f) for f in fichiers]
