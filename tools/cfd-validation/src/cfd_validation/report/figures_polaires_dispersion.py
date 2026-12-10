"""Le faisceau des tirages sur les polaires des tables (``cfd_plot.batch_plot``, cfd-dispersion).

Les polaires sont celles du test d'interpolation
(:func:`~cfd_validation.report.figures_polaires.tracer_polaires`), avec un crochet
de plus, :class:`Faisceau`, qui pose par-dessus l'habillage le faisceau des
tirages, l'enveloppe min – max de la loi et ses repères ±1σ, ±2σ, ±3σ. Une courbe
hors du support de la loi est en rouge : aucune ne le peut.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from cfd_validation.engine.dispersion import COLONNE_TIRAGE
from cfd_validation.engine.polaires import COLONNE_VALEUR
from cfd_validation.engine.polaires_dispersion import PolaireDispersee, hors_support, moments
from cfd_validation.report.figures import VERMILLON
from cfd_validation.report.figures_polaires import Libelles, tracer_polaires

__all__ = ["Faisceau", "etendue", "fractions_sigma", "tracer_polaires_dispersees"]

#: Les repères tracés sur l'enveloppe de la loi, en multiples de σ.
SIGMAS = (1, 2, 3)


def _texte_loi(coefficient: str, loi: Any) -> str:
    """« B : Gaussienne ±3σ, ET 0.01 · F : Gaussienne ±2σ, ET 0.08 » — ET en demi-étendue, comme le YAML."""
    morceaux = []
    for nom, comp in (("B", loi.biais), ("F", loi.fe)):
        if comp.label == "Nulle":
            continue
        morceaux.append(f"{nom} : {comp.label.lower()}, M {comp.M:g}, ET {comp.ET:g}")
    relation = f"B + F·{coefficient}" if loi.biais.label != "Nulle" else f"F·{coefficient}"
    return f"{coefficient}' = {relation} — " + " ; ".join(morceaux)


#: Les courbes de tirages qui sortent du support de la loi (aucune ne le peut).
ROUGE_HORS = "#B2182B"
#: Opacité d'une courbe du faisceau : cinquante s'empilent sans saturer, une seule se voit sur l'enveloppe.
ALPHA_FAISCEAU = 0.5
#: Au-delà d'un support infini (gaussienne), l'enveloppe min–max de 20 000 tirages s'arrête vers ±4σ.
SIGMAS_ETENDUE = 4.5


def etendue(pd_: PolaireDispersee, loi: Any) -> tuple[float, float]:
    """L'étendue verticale commune d'une polaire : code, nœuds, faisceau et enveloppe de la loi, toutes conditions."""
    c = pd_.polaire.code[COLONNE_VALEUR].to_numpy(dtype=float)
    mb, sb, mf, sf = moments(loi)
    bornes = []
    for (lo, hi), m, s in ((loi.biais.support(), mb, sb), (loi.fe.support(), mf, sf)):
        bornes.append((lo if np.isfinite(lo) else m - SIGMAS_ETENDUE * s,
                       hi if np.isfinite(hi) else m + SIGMAS_ETENDUE * s))
    (b0, b1), (f0, f1) = bornes
    valeurs = [c, pd_.valeurs.ravel(), pd_.polaire.noeuds[COLONNE_VALEUR].to_numpy(dtype=float),
               b0 + np.minimum(f0 * c, f1 * c), b1 + np.maximum(f0 * c, f1 * c)]
    tout = np.concatenate([v[np.isfinite(v)] for v in valeurs])
    lo, hi = float(tout.min()), float(tout.max())
    marge = 0.04 * (hi - lo) if hi > lo else max(abs(hi), 1.0) * 0.05
    return lo - marge, hi + marge


#: Écart minimal entre deux étiquettes ±kσ, en fraction de la courbe ; décalage de la branche basse.
ECART_ETIQUETTES = 0.14
_DECALAGE_BRANCHE_BASSE = 0.07  # celui de cfd-dispersion (_ECART_BRANCHES)


def fractions_sigma(pd_: PolaireDispersee, loi: Any) -> tuple[float, ...]:
    """Où poser les étiquettes ±1σ, ±2σ, ±3σ : là où la bande est la plus large.

    Par défaut, cfd-dispersion les pose aux mêmes fractions de la courbe sur
    toutes les figures ; une bande qui se referme (facteur seul sur un
    coefficient qui passe par 0, ΔCm à δm = 0) les entasserait alors dans son
    pincement. On prend σ moyen sur les conditions de la polaire, et trois
    positions où il est grand, écartées d'au moins ``ECART_ETIQUETTES``.
    """
    p = pd_.polaire
    c = p.code[COLONNE_VALEUR].to_numpy(dtype=float)
    n_x = len(p.code) // max(p.n_courbes, 1)
    _, sb, _, sf = moments(loi)
    sigma = np.sqrt(sb**2 + (c * sf) ** 2).reshape(-1, n_x).mean(axis=0)

    def indice(f: Any) -> Any:
        return np.clip(np.round(np.asarray(f) * (n_x - 1)).astype(int), 0, n_x - 1)

    # Dans les bornes de la table, loin d'elles : au-delà, la zone grisée porte déjà sa consigne en texte.
    x = p.code[p.axe].to_numpy(dtype=float)[:n_x]
    b0, b1 = p.bornes
    retrait = 0.06 * (b1 - b0)
    candidates = np.linspace(_DECALAGE_BRANCHE_BASSE, 1.0, 94)
    dedans = [(b0 + retrait <= x[indice(f)] <= b1 - retrait)
              and (b0 + retrait <= x[indice(f - _DECALAGE_BRANCHE_BASSE)] <= b1 - retrait) for f in candidates]
    if sum(dedans) >= len(SIGMAS):
        candidates = candidates[np.asarray(dedans)]
    score = np.minimum(sigma[indice(candidates)], sigma[indice(candidates - _DECALAGE_BRANCHE_BASSE)])
    retenues: list[float] = []
    for k in np.argsort(-score, kind="stable"):
        f = float(candidates[k])
        if all(abs(f - r) >= ECART_ETIQUETTES for r in retenues):
            retenues.append(f)
        if len(retenues) == len(SIGMAS):
            break
    return tuple(sorted(retenues))


@dataclass(frozen=True)
class Faisceau:
    """``on_before_save`` après l'habillage du test 03 : faisceau, loi, légende complétée.

    Une dataclass de module, gelée, qui ne porte que des données : elle se
    sérialise, et ``batch_plot`` garde ses processus parallèles.
    """

    crochet: Any  # cfd_dispersion.batch.HookDispersionTableau
    texte_loi: str
    n_tirages: int
    #: Loi à facteur seul : la bande s'annule avec la valeur nominale.
    facteur_seul: bool
    #: L'étendue verticale commune aux cases d'une planche (``batch_plot`` les cale avant les crochets).
    ylim: tuple[float, float]
    #: Les courbes des tirages qui sortent du support de la loi (axes, ``tirage``, valeur), tracées en rouge.
    hors: pd.DataFrame
    #: Ce que ces tableaux appellent abscisse, conditions et valeur.
    abscisse: str
    conditions: tuple[str, ...]
    colonne: str

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        layout = getattr(context, "fold_layout", None)
        if layout == "overlay":
            return  # une famille entière sur les mêmes axes : un faisceau par courbe ne se lirait pas
        if layout == "subplot":
            # Les cases partagent leur échelle : celle de tout ce qui va y être tracé, posée avant
            # le faisceau (ses étiquettes ±kσ lisent la transformation des axes).
            for case in fig.axes:
                if case.get_visible():
                    case.set_ylim(*self.ylim)
        legende = ax.get_legend()
        textes = len(ax.texts)
        self.crochet(fig, ax, context)
        self._hors_support(ax, context)
        if self.facteur_seul and self._nominal_nul(ax):
            # Bande de largeur nulle : ses six étiquettes ±kσ s'empileraient sur la courbe.
            for texte in ax.texts[textes:]:
                if "σ" in texte.get_text():
                    texte.remove()
            ax.text(0.5, 0.42, "Valeur nulle : un facteur seul n'y disperse rien", transform=ax.transAxes,
                    ha="center", va="top", fontsize=6.5, color="0.35", style="italic", zorder=6)
        if legende is not None:
            self._legende(fig, ax, legende, planche=layout == "subplot")
        if layout == "subplot":
            self._legende_sous_la_planche(fig, context)

    def _hors_support(self, ax: Any, context: Any) -> None:
        """Les tirages de cette condition qui sortent du support : en rouge, par-dessus le faisceau."""
        if self.hors.empty:
            return
        valeurs = {**context.flight_point, **getattr(context, "fixed_sweeps", {})}
        masque = np.ones(len(self.hors), dtype=bool)
        for col in self.conditions:
            if col in valeurs:
                masque &= self.hors[col].to_numpy() == valeurs[col]
        for _, courbe in self.hors.loc[masque].groupby(COLONNE_TIRAGE):
            courbe = courbe.sort_values(self.abscisse)
            ax.plot(courbe[self.abscisse], courbe[self.colonne], color=ROUGE_HORS, lw=0.8, alpha=0.9,
                    zorder=1.9, label="_nolegend_")

    @staticmethod
    def _nominal_nul(ax: Any) -> bool:
        """La courbe nominale (``code``) est-elle nulle partout ?"""
        for ligne in ax.get_lines():
            if str(ligne.get_label()).startswith("code"):
                y = np.asarray(ligne.get_ydata(), dtype=float)
                return bool(y.size) and not np.any(y[np.isfinite(y)] != 0.0)
        return False

    def _legende(self, fig: Any, ax: Any, ancienne: Any, *, planche: bool) -> None:
        """La légende du test 03, plus le faisceau et la loi ; la loi en titre de légende.

        Sous les axes pour une figure seule ; sur une planche, dans une case vide
        s'il en reste une, sinon sous la case du milieu de la dernière rangée.
        """
        import cfd_plot as cp
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch

        poignees = list(getattr(ancienne, "legend_handles", None) or ancienne.legendHandles)
        libelles = [t.get_text() for t in ancienne.get_texts()]
        ancienne.remove()
        libelles = ["Code (tirage neutre)" if lib == "Code" else lib for lib in libelles]
        poignees[1:1] = [
            Line2D([], [], color=VERMILLON, lw=0.8, alpha=ALPHA_FAISCEAU * 0.8),
            Patch(facecolor=VERMILLON, alpha=0.12, edgecolor="none"),
            Line2D([], [], color="0.25", lw=0.7, ls="--"),
        ]
        libelles[1:1] = [f"Code, {self.n_tirages} tirages", "Loi : min – max", "Loi : ±1σ, ±2σ, ±3σ"]
        if not self.hors.empty:  # le nombre vaut pour toute la polaire, toutes conditions
            n_hors = self.hors.groupby([*self.conditions, COLONNE_TIRAGE]).ngroups if self.conditions \
                else self.hors[COLONNE_TIRAGE].nunique()
            poignees.insert(2, Line2D([], [], color=ROUGE_HORS, lw=0.8))
            libelles.insert(2, f"Hors du support de la loi ({n_hors} courbes)")
        for poignee, libelle in zip(poignees, libelles):
            poignee.set_label(libelle)
        options = {"handles": poignees, "fontsize": 6.5, "title": self.texte_loi, "title_fontsize": 6.0}
        if not planche:
            cp.make_legend(ax, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3, **options)
            return
        vides = [a for a in fig.axes if not a.get_visible()]
        if vides:  # une case libre : la légende y tient en entier, en plus grand
            case = vides[-1]
            case.set_visible(True)
            case.set_axis_off()
            cp.make_legend(case, loc="center", ncol=1, **{**options, "fontsize": 8.0, "title_fontsize": 7.0})
        else:  # posée au passage de la dernière case : l'habillage d'une case retire toute légende qu'il y trouve
            fig._legende_faisceau = options

    @staticmethod
    def _legende_sous_la_planche(fig: Any, context: Any) -> None:
        """La légende en attente, sous la case du milieu de la dernière rangée, une fois toutes les cases habillées."""
        import cfd_plot as cp

        options = getattr(fig, "_legende_faisceau", None)
        cases = [a for a in fig.axes if a.get_visible()]
        if options is None or context.panel_index != len(cases) - 1:
            return
        derniere = max(a.get_subplotspec().rowspan.start for a in cases)
        bas = [a for a in cases if a.get_subplotspec().rowspan.start == derniere]
        cp.make_legend(bas[len(bas) // 2], loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3, **options)
        del fig._legende_faisceau


def tracer_polaires_dispersees(
    polaires: Sequence[PolaireDispersee],
    lois: Any,
    convention: str,
    dossier: Path,
    *,
    libelles: Libelles | None = None,
    n_jobs: int = -1,
    formats: Sequence[str] = ("svg",),
) -> list[Path]:
    """Sous ``dossier/<TABLE>/`` : une figure par condition, et les planches côte à côte."""
    from cfd_dispersion.batch import hook_dispersion_tableau

    fichiers: list[Path] = []
    for pd_ in polaires:
        p = pd_.polaire
        crochet = hook_dispersion_tableau(
            pd_.faisceau, serie="code", coefficients={p.nom: pd_.coefficient}, par=(COLONNE_TIRAGE,),
            colonnes_point_de_vol=tuple(p.conditions), lois=lois, convention_=convention,
            sigmas=SIGMAS, boite_parametres=False, legende_=False, chiffres_legende=False, max_tirages=None,
            alpha_tirages=ALPHA_FAISCEAU, fractions_sigma=fractions_sigma(pd_, lois[pd_.coefficient]),
        )
        loi = lois[pd_.coefficient]
        dehors = hors_support(pd_, loi)
        par_courbe = dehors.reshape(dehors.shape[0], p.n_courbes, -1).any(axis=2)
        tirages_dehors = np.repeat(par_courbe, dehors.shape[1] // p.n_courbes, axis=1)
        hors = pd_.faisceau.loc[tirages_dehors.ravel()].reset_index(drop=True)
        faisceau = Faisceau(crochet, _texte_loi(pd_.coefficient, loi), pd_.valeurs.shape[0],
                            loi.biais.label == "Nulle", etendue(pd_, loi), hors, p.axe, tuple(p.conditions),
                            pd_.coefficient)
        fichiers += tracer_polaires([p], dossier, libelles=libelles, superposer=False, n_jobs=n_jobs, formats=formats,
                                    crochets=(faisceau,))
    return fichiers
