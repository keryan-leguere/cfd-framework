"""Polaires dispersées du test 05 : les polaires du test 03, avec le faisceau des tirages.

Les contrôles C1 à C6 jugent la dispersion en quatre points de vol. Les
polaires la **montrent** sur tout le domaine des tables : pour chaque table
dispersée, les mêmes polaires que le test 03 (``tables_modele.POLAIRES``, une
courbe par nœud des autres axes, prolongée au-delà des bornes), et, sur chacune :

- le **faisceau** : la valeur dispersée que sonde le code (``valid_dsp_<c>``), une
  courbe par tirage du lot ;
- la **loi** : l'enveloppe min–max de ``B + F·c`` le long de la courbe nominale
  et ses repères ±1σ, ±2σ, ±3σ, calculés depuis les lois du modèle
  (cfd-dispersion) — ce qui était **prescrit** ;
- la **courbe nominale** (tirage neutre) et les nœuds de la table, comme au
  test 03.

Un faisceau qui déborde de l'enveloppe, qui ne s'ouvre pas là où la loi
s'ouvre (un facteur seul s'annule avec le coefficient), ou qui n'est pas centré
sur la courbe nominale, se voit au premier coup d'œil. Les chiffres qui vont
avec — valeurs hors du support exact de la loi, ``|z|`` maximal, part dans
±1σ et ±2σ contre la part attendue — sont dans le rapport et dans
``RESULTATS/polaires_faisceaux.csv``. Ils sont **indicatifs**, sans verdict :
les tirages d'une même courbe sont un même (B, F), si bien que l'effectif
statistique est le nombre de tirages, pas le nombre de points.

Les tables que le modèle ne disperse pas (DCZR, DCXB) n'ont pas de polaire ici ;
``dispersion_modele.TABLES`` dit quelle table chaque loi disperse. La courbe
« code » est la nominale (``valid_dsp_<c>_nom``, tirage neutre) : elle tombe sur
les nœuds de la table tant que rien ne s'intercale entre la lecture et la
dispersion — sinon l'écart se voit, et c'est le test 01 qui juge la lecture.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import dispersion_modele as cfg
import numpy as np
import pandas as pd
from tables_modele import DEFAUTS, LIBELLES, POLAIRES, declarer_tables

from cfd_validation.engine.polaires import COLONNE_VALEUR, Polaire, calculer_polaires

#: Colonne du numéro de tirage dans le tableau d'un faisceau.
COLONNE_TIRAGE = "tirage"
#: Les repères tracés sur l'enveloppe de la loi, en multiples de σ.
SIGMAS = (1, 2, 3)
#: Tirages de cfd-dispersion pour la part attendue dans ±kσ (par table et abscisse).
N_ATTENDU = 4000
#: Teinte du faisceau : celle du code (vermillon) éclaircie, sous la courbe nominale.
VERMILLON = "#D55E00"


# --------------------------------------------------------------------------
# Calcul
# --------------------------------------------------------------------------


class _Evaluateur:
    """Chaque point demandé, appelé pour le tirage neutre puis pour chaque tirage du lot.

    Rend à :func:`calculer_polaires` le bloc du tirage neutre (la courbe
    nominale) et garde la sortie entière, tirage par tirage, pour les faisceaux.
    """

    def __init__(self, modele: Any, tirages: Sequence[Mapping[str, float]],
                 alterer: Callable[[pd.DataFrame], pd.DataFrame] | None = None) -> None:
        self.modele = modele
        self.tirages = list(tirages)
        self.alterer = alterer
        self.sorties: list[pd.DataFrame] = []

    def __call__(self, entrees: pd.DataFrame) -> pd.DataFrame:
        plan = pd.concat([entrees.assign(**t) for t in self.tirages], ignore_index=True)  # tirage en boucle externe
        sortie: pd.DataFrame = self.modele.calcul_aero_elementaire(plan)
        if self.alterer is not None:
            sortie = self.alterer(sortie)
        self.sorties.append(sortie)
        return sortie.iloc[: len(entrees)].reset_index(drop=True)


@dataclass(frozen=True)
class PolaireDispersee:
    """Une polaire du test 03 (sonde après dispersion, tirage neutre) et son faisceau."""

    polaire: Polaire
    #: Le coefficient de la loi (clé de ``dispersion_modele.DISPERSION``).
    coefficient: str
    #: Une ligne par (tirage × point) : les axes de la table, ``tirage``, et ``<coefficient>``.
    faisceau: pd.DataFrame
    #: Les valeurs dispersées, forme (tirages, points de la polaire).
    valeurs: np.ndarray


def tables_dispersees(modele: Any) -> list[Any]:
    """Les tables que les lois dispersent (``dispersion_modele.TABLES``), sondées **après** dispersion."""
    tables = {t.nom: t for t in declarer_tables(modele)}
    inconnues = sorted(set(cfg.TABLES.values()) - set(tables))
    if inconnues:
        raise ValueError(f"dispersion_modele.TABLES nomme des tables non déclarées : {', '.join(inconnues)} "
                         f"(déclarées : {', '.join(tables)})")
    return [dataclasses.replace(tables[nom], sonde=cfg.SONDES[coeff][1]) for coeff, nom in cfg.TABLES.items()]


def calculer(modele: Any, lot: Sequence[Any], lois: Any, *, n_tirages: int,
             alterer: Callable[[pd.DataFrame], pd.DataFrame] | None = None) -> list[PolaireDispersee]:
    """Les polaires de chaque table dispersée, le faisceau des ``n_tirages`` premiers tirages du lot.

    ``alterer`` : la même altération des sorties que les contrôles (démonstration ``--defaut``).
    """
    import cfd_dispersion as cd

    choisis = list(lot)[:n_tirages]
    neutre = modele.colonnes_du_tirage(cd.tirage_neutre(lois, convention_=cfg.CONVENTION))
    evaluer = _Evaluateur(modele, [neutre, *(modele.colonnes_du_tirage(t) for t in choisis)], alterer)
    tables = tables_dispersees(modele)
    noms = {t.nom for t in tables}
    polaires = calculer_polaires(tables, evaluer, DEFAUTS, {k: v for k, v in POLAIRES.items() if k in noms})
    coefficient_de = {dsp: c for c, (_, dsp) in cfg.SONDES.items()}

    rendu = []
    for p, sortie in zip(polaires, evaluer.sorties):
        coeff = coefficient_de[p.table.sonde]
        n_points = len(sortie) // len(evaluer.tirages)
        if len(p.code) != n_points:  # une table dispersée lue sous condition perdrait l'alignement
            raise ValueError(f"{p.nom} : {len(p.code)} points tracés pour {n_points} appelés (condition de lecture ?)")
        valeurs = sortie[p.table.sonde].to_numpy(dtype=float).reshape(len(evaluer.tirages), n_points)[1:]
        axes = p.code[list(p.table.noms_axes)]
        faisceau = pd.concat(
            [axes.assign(**{COLONNE_TIRAGE: t.numero, coeff: valeurs[k]}) for k, t in enumerate(choisis)],
            ignore_index=True,
        )
        rendu.append(PolaireDispersee(p, coeff, faisceau, valeurs))
    return rendu


# --------------------------------------------------------------------------
# Chiffres (indicatifs)
# --------------------------------------------------------------------------


def _moments(loi: Any) -> tuple[float, float, float, float]:
    """Moyennes et écarts-types exacts du biais et du facteur (OpenTURNS)."""
    b, f = loi.biais.distribution, loi.fe.distribution
    return (float(b.getMean()[0]), float(b.getStandardDeviation()[0]),
            float(f.getMean()[0]), float(f.getStandardDeviation()[0]))


def _fois(f: float, c: np.ndarray) -> np.ndarray:
    """``f·c`` avec ``±inf·0 = 0`` : un support infini du facteur ne borne rien, sauf là où c est nul."""
    with np.errstate(invalid="ignore"):
        return np.where(c == 0.0, 0.0, f * c)


def hors_support(pd_: PolaireDispersee, loi: Any) -> np.ndarray:
    """``(tirages, points)`` : vrai où la valeur dispersée sort du support exact de ``B + F·c``.

    Aucune ne le peut : B et F restent dans leurs supports, et c est la valeur lue
    au tirage neutre (C6 : la table lue ne dépend pas du tirage).
    """
    c = pd_.polaire.code[COLONNE_VALEUR].to_numpy(dtype=float)
    b0, b1 = loi.biais.support()
    f0, f1 = loi.fe.support()
    bas = b0 + np.minimum(_fois(f0, c), _fois(f1, c))
    haut = b1 + np.maximum(_fois(f0, c), _fois(f1, c))
    marge = 1e-12 * (np.abs(c) + 1.0)  # B + F·c et ses bornes, chacun arrondi une fois
    return np.asarray((pd_.valeurs < bas - marge) | (pd_.valeurs > haut + marge), dtype=bool)


def chiffres(pd_: PolaireDispersee, loi: Any) -> dict[str, Any]:
    """Une ligne du rapport : la polaire, et son faisceau rapporté à la loi (convention linéaire)."""
    import cfd_dispersion as cd
    from cfd_dispersion.core.alea import vers_numpy

    c = pd_.polaire.code[COLONNE_VALEUR].to_numpy(dtype=float)
    v = pd_.valeurs
    mb, sb, mf, sf = _moments(loi)
    mu = mb + mf * c
    sigma = np.sqrt(sb**2 + (c * sf) ** 2)
    hors = int(np.count_nonzero(hors_support(pd_, loi)))
    ouvert = sigma > 0
    z = np.abs(v[:, ouvert] - mu[ouvert]) / sigma[ouvert]

    # Part attendue dans ±kσ : B et F tirés de leurs lois (OpenTURNS), aux mêmes points.
    with cd.graine_temporaire(cfg.GRAINE):
        bt = vers_numpy(loi.biais.distribution.getSample(N_ATTENDU))[:, None]
        ft = vers_numpy(loi.fe.distribution.getSample(N_ATTENDU))[:, None]
    zt = np.abs(bt + ft * c[ouvert] - mu[ouvert]) / sigma[ouvert]

    p = pd_.polaire
    ligne: dict[str, Any] = {
        "table": p.nom, "abscisse": p.axe, "courbes": p.n_courbes, "tirages": v.shape[0],
        "valeurs": int(v.size), "hors_support": hors,
        "z_max": float(z.max()) if z.size else 0.0,
    }
    for k in (1, 2):
        ligne[f"dans_{k}sigma"] = float(np.mean(z <= k)) if z.size else 1.0
        ligne[f"attendu_{k}sigma"] = float(np.mean(zt <= k)) if zt.size else 1.0
    return ligne


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------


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
    mb, sb, mf, sf = _moments(loi)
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
    _, sb, _, sf = _moments(loi)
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


def tracer(polaires: Sequence[PolaireDispersee], lois: Any, dossier: Path, *, n_jobs: int = -1,
           formats: Sequence[str] = ("svg",)) -> list[Path]:
    """Les polaires dispersées sous ``dossier/<TABLE>/`` (SVG), une figure par condition et les planches côte à côte."""
    from cfd_dispersion.batch import hook_dispersion_tableau

    from cfd_validation.report.figures_polaires import tracer_polaires

    fichiers: list[Path] = []
    for pd_ in polaires:
        p = pd_.polaire
        crochet = hook_dispersion_tableau(
            pd_.faisceau, serie="code", coefficients={p.nom: pd_.coefficient}, par=(COLONNE_TIRAGE,),
            colonnes_point_de_vol=tuple(p.conditions), lois=lois, convention_=cfg.CONVENTION,
            sigmas=SIGMAS, boite_parametres=False, legende_=False, chiffres_legende=False, max_tirages=None,
            alpha_tirages=ALPHA_FAISCEAU, fractions_sigma=fractions_sigma(pd_, lois[pd_.coefficient]),
        )
        loi = lois[pd_.coefficient]
        dehors = hors_support(pd_, loi)
        tirages_dehors = np.repeat(dehors.reshape(dehors.shape[0], p.n_courbes, -1).any(axis=2), dehors.shape[1] // p.n_courbes, axis=1)
        hors = pd_.faisceau.loc[tirages_dehors.ravel()].reset_index(drop=True)
        faisceau = Faisceau(crochet, _texte_loi(pd_.coefficient, loi), pd_.valeurs.shape[0],
                            loi.biais.label == "Nulle", etendue(pd_, loi), hors, p.axe, tuple(p.conditions),
                            pd_.coefficient)
        fichiers += tracer_polaires([p], dossier, libelles=LIBELLES, superposer=False, n_jobs=n_jobs, formats=formats,
                                    crochets=(faisceau,))
    return fichiers
