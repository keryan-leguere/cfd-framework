"""Polaires des tables, tracées par ``cfd_plot.batch_plot`` (profil « paper », SVG).

Une figure par table, par abscisse et par condition (les autres axes sur un de
leurs nœuds) :

- **trait vermillon** : le code, appelé finement de ``ecart × étendue`` avant
  la première borne à autant après la dernière ;
- **points bleus** : les nœuds de la table, par-dessus ;
- **zones grisées** : au-delà des bornes, avec la consigne déclarée du côté
  (« Saturé », « Extrapolé ») ; pointillés aux bornes ; grille fine sous les courbes.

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

Chaque courbe du code porte aussi son nom **sur elle-même** (« Code », ou la
valeur de la condition sur une figure superposée), dans sa couleur et le long
de sa pente : elle se lit sans la légende, en noir et blanc comme pour un
lecteur qui confond les couleurs. La légende reste.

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

from cfd_validation.engine.polaires import COLONNE_VALEUR, Polaire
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
#: Consigne hors bornes telle qu'affichée dans la zone grisée.
CONSIGNES_AFFICHEES = {"sature": "Saturé", "extrapole": "Extrapolé"}
SOURCE_CODE = "code"
SOURCE_TABLE = "table"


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


def _etiqueter(ax: Any, courbes: Sequence[tuple[Any, str]], bornes: tuple[float, float]) -> list[Any]:
    """Chaque courbe porte son texte sur elle-même : dans sa couleur, le long de sa pente.

    Placé entre les bornes (pas dans les zones grisées), loin des étiquettes
    déjà posées, des autres courbes et des points de la table — donc au milieu
    d'une maille plutôt que sur un nœud. L'angle est donné en coordonnées de
    données (``transform_rotates_text``) : il reste juste si la mise en page
    change la taille des axes après coup.
    """
    import numpy as np

    lo, hi = min(bornes), max(bornes)
    ax.get_xlim(), ax.get_ylim()  # l'autoscale est paresseux : sans cela, transData mesure de vieilles limites
    lignes = [ligne for ligne in ax.get_lines() if not str(ligne.get_label()).startswith("_")]
    obstacles = [ax.transData.transform(np.column_stack([np.asarray(ligne.get_xdata(), float),
                                                         np.asarray(ligne.get_ydata(), float)]))
                 for ligne in lignes]
    cadre = ax.get_window_extent()
    taille = 6.5  # points
    pt = ax.figure.dpi / 72.0
    posees: list[Any] = []
    textes = []
    for k, (ligne, texte) in enumerate(courbes):
        x = np.asarray(ligne.get_xdata(), float)
        y = np.asarray(ligne.get_ydata(), float)
        ok = np.flatnonzero(np.isfinite(x) & np.isfinite(y) & (x >= lo) & (x <= hi))
        if ok.size < 3:
            continue
        candidats = ok[1:-1]
        ecran = ax.transData.transform(np.column_stack([x[candidats], y[candidats]]))
        dedans = ((ecran[:, 0] > cadre.x0 + 0.06 * cadre.width) & (ecran[:, 0] < cadre.x1 - 0.06 * cadre.width)
                  & (ecran[:, 1] > cadre.y0 + 0.08 * cadre.height) & (ecran[:, 1] < cadre.y1 - 0.08 * cadre.height))
        if not dedans.any():
            dedans[:] = True
        # Demi-longueur du texte à l'écran : un nœud plus proche serait caché par l'étiquette.
        demi = (0.3 * taille * len(texte) + 3.0) * pt
        score = np.full(len(candidats), 4 * demi)
        if posees:
            ecart = np.linalg.norm(ecran[:, None, :] - np.asarray(posees)[None, :, :], axis=2).min(axis=1)
            score = np.minimum(ecart, 4 * demi)
        proches = np.full(len(candidats), 2 * demi)
        for autre, points in zip(lignes, obstacles):
            fini = points[np.all(np.isfinite(points), axis=1)]
            sans_marqueur = str(autre.get_marker()) in ("None", "none", "")
            if autre is ligne and sans_marqueur:  # la courbe elle-même ne gêne que par ses marqueurs
                continue
            if fini.size:
                d = np.linalg.norm(ecran[:, None, :] - fini[None, :, :], axis=2).min(axis=1)
                proches = np.minimum(proches, d)
        proches = np.where(proches < demi, proches - 10 * demi, proches)  # recouvrir un point : exclu
        cible = lo + (hi - lo) * (k + 1) / (len(courbes) + 1)  # étalées le long de l'axe
        score = score + proches - demi * np.abs(x[candidats] - cible) / (hi - lo)
        score[~dedans] = -np.inf
        j = int(np.argmax(score))
        i = int(candidats[j])
        angle = float(np.degrees(np.arctan2(y[i + 1] - y[i - 1], x[i + 1] - x[i - 1])))
        posees.append(ecran[j])
        textes.append(ax.text(
            x[i], y[i], texte, color=ligne.get_color(), fontsize=taille, ha="center", va="center",
            rotation=angle, rotation_mode="anchor", transform_rotates_text=True, clip_on=True,
            zorder=ligne.get_zorder() + 0.6,
            bbox={"boxstyle": "round,pad=0.12", "facecolor": "white", "edgecolor": "none", "alpha": 0.85},
        ))
    return textes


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

    def _limites(self) -> tuple[float, float]:
        b0, b1 = self.bornes
        e = b1 - b0
        lo, hi = b0 - self.prolongements[0] * e, b1 + self.prolongements[1] * e
        marge = 0.015 * (hi - lo)
        return lo - marge, hi + marge

    def _zones(self, ax: Any) -> None:
        from matplotlib.transforms import blended_transform_factory

        lo, hi = self._limites()
        trans = blended_transform_factory(ax.transData, ax.transAxes)
        for k, (debut, fin) in enumerate(((lo, self.bornes[0]), (self.bornes[1], hi))):
            ax.axvline(self.bornes[k], color="0.45", lw=0.6, ls=(0, (1.5, 1.5)), zorder=1)
            if self.prolongements[k] <= 0:
                continue
            ax.axvspan(debut, fin, facecolor=ZONE, edgecolor="none", zorder=0)
            consigne = self.consignes[k]
            if consigne:  # sous les courbes (zorder 1.5) : le texte ne les coupe pas
                ax.text((debut + fin) / 2, 0.97, CONSIGNES_AFFICHEES.get(consigne, consigne.capitalize()),
                        transform=trans, rotation=90, ha="center", va="top",
                        fontsize=6.5, color="0.35", style="italic", zorder=1.5)
        ax.set_xlim(lo, hi)

    def _legende_simple(self, cp: Any, ax: Any) -> None:
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch

        poignees: list[Any] = [
            Line2D([], [], color=VERMILLON, lw=1.2, label="Code"),
            Line2D([], [], color=BLEU, marker="o", ls="", ms=4, label="Table (nœuds)"),
        ]
        if any(p > 0 for p in self.prolongements):
            poignees.append(Patch(facecolor=ZONE, edgecolor="none", label="Hors des bornes"))
        cp.make_legend(ax, handles=poignees, fontsize=7)

    def _legende_superposee(self, cp: Any, ax: Any) -> None:
        from matplotlib.lines import Line2D

        prefixe = f"{SOURCE_TABLE} · "
        poignees = []
        for ligne in ax.get_lines():
            etiquette = str(ligne.get_label())
            if etiquette.startswith(prefixe):
                poignees.append(Line2D([], [], color=ligne.get_color(), marker="o", ms=3.5, lw=1.0,
                                       label=_condition(etiquette[len(prefixe):])))
        cp.make_legend(ax, handles=poignees, fontsize=6.5, title="Trait : code — Points : table",
                       title_fontsize=6.5, loc="center left", bbox_to_anchor=(1.02, 0.5),
                       ncol=2 if len(poignees) > 12 else 1)

    def _etiquettes(self, ax: Any) -> None:
        """« Code » sur la courbe du code ; sur une figure superposée, la valeur de la condition."""
        prefixe = f"{SOURCE_CODE} · "
        courbes = []
        for ligne in ax.get_lines():
            etiquette = str(ligne.get_label())
            if etiquette == SOURCE_CODE:
                courbes.append((ligne, "Code"))
            elif etiquette.startswith(prefixe):
                courbes.append((ligne, _condition(etiquette[len(prefixe):])))
        _etiqueter(ax, courbes, self.bornes)

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        cp = _cfd_plot()
        _grille(ax)
        self._zones(ax)
        for ligne in ax.get_lines():  # les nœuds de la table : des points pleins
            if str(ligne.get_label()).startswith(SOURCE_TABLE):
                ligne.set_markerfacecolor(ligne.get_color())
        self._etiquettes(ax)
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
            self._legende_superposee(cp, ax)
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
    configuration = {
        SOURCE_CODE: {"df": code, "label": SOURCE_CODE, "color": VERMILLON, "marker": "", "linewidth": 1.2},
        SOURCE_TABLE: {"df": noeuds, "label": SOURCE_TABLE, "color": BLEU, "marker": "o", "linestyle": "none",
                       "markersize": 3.5, "markeredgewidth": 0.0},
    }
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
    n_jobs: int = 1,
) -> list[Path]:
    """Les polaires sous ``dossier/<TABLE>/`` ; lève ``FiguresIndisponibles`` sans cfd-plot.

    ``superposer`` / ``cote_a_cote`` : les deux regroupements sur l'axe
    ``Polaires.superposer`` (sinon le premier qui varie ; rien pour une table 1D).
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
                on_before_save=habillage, report=False, verbose=False, n_jobs=n_jobs, fold=fold or None,
            )
    return [Path(f) for f in fichiers]
