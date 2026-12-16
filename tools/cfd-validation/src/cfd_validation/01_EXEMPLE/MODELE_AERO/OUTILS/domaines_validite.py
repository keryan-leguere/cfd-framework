#!/usr/bin/env python3
"""Domaines de validité du modèle, vus dans ses paramètres élémentaires (arguments de AERCAL).

    python OUTILS/domaines_validite.py                       # VALIDATION/tables_modele.py, module aerolib
    python OUTILS/domaines_validite.py --tables VALIDATION_PRODUCTION/tables_modele.py
    python OUTILS/domaines_validite.py --module aerolib_o3 --sortie /tmp/DOMAINES --formats svg png

Tout vient de ce qui est déjà déclaré : les tables de ``declarer_tables(modele)``
(grilles lues dans le COMMON, consignes hors bornes, ``fixes``, relation inverse
``vers_entrees``), les bornes de ``defauts_calcul.yaml`` et les ``LIBELLES``. Chaque axe
de table est ramené aux arguments du calcul :

- **direct** : l'axe porte le nom d'un argument (``mach``, ``alpha``, ``dm``…) ;
  un axe en valeur absolue (``absolus=("beta",)`` : DCXB, tabulée en ``|beta|``)
  couvre l'argument des deux côtés, ``[−max, max]``, la consigne du côté max
  valant aux deux bouts ;
- **via un axe** : ``vers_entrees`` donne l'argument à partir d'un seul axe
  (``alpha_rad`` → ``alpha`` en degrés) ; nœuds et consignes
  suivent, côtés inversés si la relation décroît ;
- **couplé** : l'argument dépend de plusieurs axes (``alphat``, ``phia`` →
  ``alpha``, ``beta``) ; on en donne l'étendue, et le plan des deux arguments ;
- **fixé** : ``fixes`` (DCXP n'est lue que propulsion allumée).

Une table lue **sous condition** (``conditions={"mach": "> 0.8"}`` : DCXB) ne
couvre l'argument que là où la condition tient, et le côté que la condition
coupe n'est **pas une limite** du domaine commun : en dessous, le code ne lit
pas la table, il ne sature ni n'extrapole. Ce côté est marqué « hors condition ».

Les dépendances sont **mesurées** sur le produit des nœuds, pas supposées. Deux
déclarations d'une même sonde (une table lue de deux façons) sont réunies avant
d'intersecter : le **domaine commun** d'un argument est
là où *toutes* les tables qui le lisent sont dans leur grille — au-delà, au moins
une sature ou extrapole selon sa consigne.

Pièces, dans ``--sortie`` (défaut ``MODELE_AERO/SORTIE/DOMAINES``, effacé par ``nettoyer``) :

- ``01_synthese.svg`` : un bandeau par argument — ``BORNES`` de la classe, domaine
  commun, étendue d'au moins une table ;
- ``02_remplissage_<arg>.svg`` : une ligne par table (barre = grille, points = nœuds,
  zones hachurées = consigne au-delà), et dessous l'histogramme des nœuds ;
- ``03_plan_<a>_<b>.svg`` : pour un couple d'arguments lus ensemble par une table
  couplée, sa grille projetée dans le plan, avec ``BORNES`` et domaine commun ;
- ``domaines.csv`` : une ligne par (table, argument).

Code de sortie 0, ou 1 si le modèle ne se charge pas.
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent  # MODELE_AERO/
TABLES = RACINE / "VALIDATION" / "tables_modele.py"
SORTIE = RACINE / "SORTIE" / "DOMAINES"

#: Okabe-Ito, comme les figures de la validation.
BLEU, VERMILLON, VERT, GRIS = "#0072B2", "#D55E00", "#009E73", "0.55"
#: Consigne affichée, et son habillage au-delà de la grille.
CONSIGNES = {
    "sature": ("saturé", "---", "0.45"),
    "extrapole": ("extrapolé", "///", VERMILLON),
    "inatteignable": ("inatteignable", None, None),
    "condition": ("hors condition (table non lue)", "xxx", "0.6"),
    None: ("non déclarée", "...", "0.6"),
}
#: Points par maille pour décrire une relation (couplée ou non) entre deux nœuds.
FINESSE = 12


# -- calcul : chaque table ramenée aux arguments ---------------------------------


@dataclass
class Couverture:
    """Ce qu'une déclaration de table couvre d'un argument du calcul."""

    table: str
    sonde: str
    argument: str
    mode: str  # direct, via, couple, fixe
    axes: tuple[str, ...]  # axes de la table dont l'argument dépend
    lo: float
    hi: float
    noeuds: np.ndarray = field(default_factory=lambda: np.empty(0))
    consignes: tuple[str | None, str | None] = (None, None)  # côté min, côté max de l'argument
    condition: str = ""  # la condition de lecture qui coupe l'argument (« mach > 0.8 »)

    @property
    def via(self) -> str:
        return ", ".join(self.axes)


def _echantillon(grille: np.ndarray, finesse: int = FINESSE) -> np.ndarray:
    """Les nœuds et ``finesse − 1`` points dans chaque maille."""
    g = np.asarray(grille, float)
    if g.size < 2:
        return g
    t = np.linspace(0.0, 1.0, finesse, endpoint=False)
    return np.append((g[:-1, None] + t[None, :] * np.diff(g)[:, None]).ravel(), g[-1])


def _produit(axes: Mapping[str, np.ndarray]) -> pd.DataFrame:
    noms = list(axes)
    return pd.DataFrame(list(itertools.product(*(axes[n] for n in noms))), columns=noms, dtype=float)


def _appliquer(table: Any, df: pd.DataFrame) -> dict[str, np.ndarray]:
    """``vers_entrees`` sur ``df``, chaque sortie ramenée à un tableau de len(df)."""
    sortie = table.vers_entrees(df.copy()) if table.vers_entrees is not None else {}
    return {k: np.broadcast_to(np.asarray(v, float), (len(df),)).copy() for k, v in dict(sortie).items()}


def _dependances(table: Any, valeurs: np.ndarray, noeuds: pd.DataFrame) -> tuple[str, ...]:
    """Les axes dont ``valeurs`` (calculées sur le produit des nœuds) dépend vraiment."""
    dep = []
    for axe in table.axes:
        autres = [a for a in table.axes if a != axe]
        groupes = noeuds.assign(_v=valeurs).groupby(autres)["_v"] if autres else [(None, pd.Series(valeurs))]
        if any(np.ptp(g.to_numpy()) > 1e-12 * max(1.0, np.abs(g.to_numpy()).max()) for _, g in groupes):
            dep.append(axe)
    return tuple(dep)


def couvertures(tables: Sequence[Any], arguments: Sequence[str]) -> list[Couverture]:
    """Chaque (déclaration, argument du calcul) qu'elle pilote ou fixe."""
    resultat: list[Couverture] = []
    for t in tables:
        sonde = str(t.sonde)
        noeuds = _produit({a: np.asarray(g, float) for a, g in t.axes.items()})
        inverses = _appliquer(t, noeuds)
        for arg in arguments:
            if arg in t.fixes:
                v = float(t.fixes[arg])
                resultat.append(Couverture(t.nom, sonde, arg, "fixe", (), v, v, np.array([v])))
            elif arg in t.axes:
                g = np.asarray(t.axes[arg], float)
                consignes = t.bornes.get(arg, (None, None))
                if arg in getattr(t, "absolus", ()):  # table en |arg| : lue de −max à max
                    g = np.union1d(0.0 - g[g > 0], g)
                    consignes = (consignes[1], consignes[1])
                resultat.append(Couverture(t.nom, sonde, arg, "direct", (arg,), float(g.min()), float(g.max()),
                                           g, consignes))
            elif arg in inverses:
                dep = _dependances(t, inverses[arg], noeuds)
                if not dep:
                    v = float(inverses[arg][0])
                    resultat.append(Couverture(t.nom, sonde, arg, "fixe", (), v, v, np.array([v])))
                elif len(dep) == 1:
                    resultat.append(_via_un_axe(t, arg, dep[0]))
                else:
                    resultat.append(_couple(t, arg, dep))
            else:
                continue
            _conditionner(t, resultat[-1])
    return resultat


def _conditionner(t: Any, c: Couverture) -> None:
    """Restreint une couverture à la condition de lecture de sa table sur cet argument.

    Le côté coupé prend la consigne ``condition`` : il ne limite pas le domaine commun.
    """
    if c.mode == "fixe":
        return
    for cond in getattr(t, "liste_conditions", ()):
        intervalle = cond.intervalle() if cond.entree == c.argument else None
        if intervalle is None:
            continue
        lo, _, hi, _ = intervalle
        c_min, c_max = c.consignes
        if lo > c.lo:
            c.lo, c_min = min(lo, c.hi), "condition"
        if hi < c.hi:
            c.hi, c_max = max(hi, c.lo), "condition"
        c.consignes = (c_min, c_max)
        c.noeuds = c.noeuds[cond.evaluer(c.noeuds)]
        c.condition = " et ".join(x for x in (c.condition, cond.decrire()) if x)


def _base(t: Any) -> dict[str, float]:
    """Un nœud de chaque axe, pour les axes dont un argument ne dépend pas."""
    return {a: float(np.asarray(g, float)[0]) for a, g in t.axes.items()}


def _via_un_axe(t: Any, arg: str, axe: str) -> Couverture:
    """Argument fonction d'un seul axe : nœuds transportés, consignes réorientées."""
    grille = np.asarray(t.axes[axe], float)
    df = pd.DataFrame({**{a: v for a, v in _base(t).items() if a != axe}, axe: grille})[list(t.axes)]
    v = _appliquer(t, df)[arg]
    c_min, c_max = t.bornes.get(axe, (None, None))
    if v[-1] < v[0]:  # relation décroissante : le côté max de l'axe est le côté min de l'argument
        c_min, c_max = c_max, c_min
    return Couverture(t.nom, str(t.sonde), arg, "via", (axe,), float(v.min()), float(v.max()), np.sort(v),
                      (c_min, c_max))


def _couple(t: Any, arg: str, dep: tuple[str, ...]) -> Couverture:
    """Argument de plusieurs axes : étendue sur un échantillon fin des axes dont il dépend."""
    fins = _produit({a: (_echantillon(np.asarray(g, float)) if a in dep else np.array([_base(t)[a]]))
                     for a, g in t.axes.items()})
    v = _appliquer(t, fins)[arg]
    noeuds = _produit({a: (np.asarray(g, float) if a in dep else np.array([_base(t)[a]])) for a, g in t.axes.items()})
    vn = _appliquer(t, noeuds)[arg]
    return Couverture(t.nom, str(t.sonde), arg, "couple", dep, float(np.nanmin(v)), float(np.nanmax(v)),
                      np.unique(np.round(vn, 9)))


@dataclass
class Domaine:
    """Un argument du calcul : ses BORNES, ce que les tables en couvrent."""

    argument: str
    bornes: tuple[float, float] | None
    couvertures: list[Couverture]

    @property
    def lues(self) -> list[Couverture]:
        return [c for c in self.couvertures if c.mode != "fixe"]

    def par_sonde(self, limites: bool = False) -> dict[str, tuple[float, float]]:
        """Étendue de chaque table lue (sonde), réunion de ses déclarations.

        ``limites`` : un côté coupé par une condition de lecture devient infini — il
        ne limite pas le domaine commun.
        """
        sondes: dict[str, tuple[float, float]] = {}
        for c in self.lues:
            c_lo = -np.inf if limites and c.consignes[0] == "condition" else c.lo
            c_hi = np.inf if limites and c.consignes[1] == "condition" else c.hi
            lo, hi = sondes.get(c.sonde, (c_lo, c_hi))
            sondes[c.sonde] = (min(lo, c_lo), max(hi, c_hi))
        return sondes

    @property
    def conditionnelles(self) -> list[Couverture]:
        """Les déclarations dont la condition de lecture coupe cet argument."""
        return [c for c in self.lues if "condition" in c.consignes]

    @property
    def commun(self) -> tuple[float, float] | None:
        """Là où toutes les tables lues sont dans leur grille ; ``None`` sans table ou si vide.

        Un côté coupé par une condition de lecture n'y compte pas.
        """
        etendues = [e for e in self.par_sonde(limites=True).values() if np.isfinite(e).any()]
        if not etendues:
            return None
        lo, hi = max(e[0] for e in etendues), min(e[1] for e in etendues)
        return (lo, hi) if lo <= hi else None

    @property
    def union(self) -> tuple[float, float] | None:
        etendues = list(self.par_sonde().values())
        return (min(e[0] for e in etendues), max(e[1] for e in etendues)) if etendues else None

    def limitantes(self) -> tuple[list[str], list[str]]:
        """Tables qui fixent le bas, puis le haut, du domaine commun."""
        commun = self.commun
        if commun is None:
            return [], []
        noms: dict[str, list[str]] = {}
        for c in self.lues:
            noms.setdefault(c.sonde, []).append(c.table)
        sondes = self.par_sonde(limites=True)
        bas = [" + ".join(noms[s]) for s, e in sondes.items() if e[0] == commun[0]]
        haut = [" + ".join(noms[s]) for s, e in sondes.items() if e[1] == commun[1]]
        return bas, haut


def domaines(tables: Sequence[Any], arguments: Sequence[str], bornes: Mapping[str, Any]) -> list[Domaine]:
    tout = couvertures(tables, arguments)
    return [
        Domaine(a, (float(bornes[a][0]), float(bornes[a][1])) if a in bornes else None,
                [c for c in tout if c.argument == a])
        for a in arguments
    ]


def tableau(doms: Sequence[Domaine]) -> pd.DataFrame:
    lignes = [
        {"argument": c.argument, "table": c.table, "sonde": c.sonde, "mode": c.mode, "via": c.via,
         "min": c.lo, "max": c.hi, "noeuds": len(c.noeuds),
         "consigne_min": c.consignes[0] or "", "consigne_max": c.consignes[1] or ""}
        for d in doms for c in d.couvertures
    ]
    return pd.DataFrame(lignes, columns=["argument", "table", "sonde", "mode", "via", "min", "max", "noeuds",
                                         "consigne_min", "consigne_max"])


# -- terminal ----------------------------------------------------------------------


def _n(v: float) -> str:
    return f"{v:.4g}".replace("-", "−")


def _intervalle(e: tuple[float, float] | None) -> str:
    return "—" if e is None else f"[{_n(e[0])}, {_n(e[1])}]"


def rapport(doms: Sequence[Domaine]) -> str:
    lignes = [f"{'argument':<9} {'BORNES':<16} {'domaine commun':<16} {'au moins une table':<22} limité par",
              "-" * 88]
    for d in doms:
        bas, haut = d.limitantes()
        if not d.couvertures:
            note = "aucune table"
        elif not d.lues:
            note = "fixé par " + ", ".join(f"{c.table} ({_n(c.lo)})" for c in d.couvertures)
        else:
            note = f"bas : {', '.join(bas)} ; haut : {', '.join(haut)}" if d.commun else "tables disjointes"
        lignes.append(f"{d.argument:<9} {_intervalle(d.bornes):<16} {_intervalle(d.commun):<16} "
                      f"{_intervalle(d.union):<22} {note}")
        for c in d.conditionnelles:
            lignes.append(f"{'':<9} ↳ {c.table} lue seulement si {c.condition} : ce côté ne limite pas "
                          "le domaine commun")
        if d.bornes and d.commun and (d.bornes[0] < d.commun[0] or d.bornes[1] > d.commun[1]):
            lignes.append(f"{'':<9} ↳ BORNES plus larges que le domaine commun : hors de "
                          f"{_intervalle(d.commun)}, au moins une table sature ou extrapole")
    return "\n".join(lignes)


# -- figures -----------------------------------------------------------------------


def _libelle(libelles: Mapping[str, Any], nom: str, avec_unite: bool = True) -> str:
    v = libelles.get(nom, nom)
    if isinstance(v, tuple):
        return f"{v[0]} ({v[1]})" if avec_unite and v[1] else str(v[0])
    return str(v)


def _style() -> Any:
    """``cfd_plot`` (profil « paper ») s'il est installé, sinon Matplotlib tel quel."""
    try:
        import cfd_plot

        cfd_plot.use_style("paper")
        return cfd_plot
    except ImportError:
        return None


def _entete(cp: Any, ax: Any, titre: str, sous_titre: str | None = None) -> None:
    """Titre en gras noir, conditions en gris dessous (même règle que les autres figures)."""
    if cp is not None:
        cp.set_title(ax, titre, fontsize=10, fontweight="bold", color="black")
        if sous_titre:
            cp.set_subtitle(ax, sous_titre, fontsize=8.5, fontweight="normal", color="0.45")
    else:
        ax.set_title(titre + (f"\n{sous_titre}" if sous_titre else ""), fontsize=10)


def _limites(d: Domaine) -> tuple[float, float]:
    valeurs = [v for c in d.couvertures for v in (c.lo, c.hi)] + list(d.bornes or ())
    lo, hi = min(valeurs), max(valeurs)
    marge = 0.12 * (hi - lo) if hi > lo else 1.0
    return lo - marge, hi + marge


def _mise_en_page(fig: Any, **kw: Any) -> None:
    """``tight_layout`` seulement sans moteur de mise en page (cfd_plot en pose un)."""
    if hasattr(fig, "get_layout_engine"):
        libre = fig.get_layout_engine() is None
    else:  # Matplotlib < 3.6
        libre = not fig.get_constrained_layout()
    if libre:
        fig.tight_layout(**kw)


def _enregistrer(fig: Any, chemin: Path, formats: Sequence[str]) -> list[Path]:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    sorties = []
    for f in formats:
        p = chemin.parent / f"{chemin.name}.{f}"  # pas with_suffix : « mach_0.8 » perdrait « .8 »
        fig.savefig(p, bbox_inches="tight")
        sorties.append(p)
    return sorties


def _fond_bornes(ax: Any, d: Domaine, xlim: tuple[float, float]) -> None:
    """Hors des BORNES de la classe : grisé ; aux BORNES : pointillés."""
    if d.bornes is None:
        return
    for x in d.bornes:
        ax.axvline(x, color="0.35", lw=0.8, ls=(0, (2, 2)), zorder=1)
    ax.axvspan(xlim[0], d.bornes[0], color="0.93", zorder=0, lw=0)
    ax.axvspan(d.bornes[1], xlim[1], color="0.93", zorder=0, lw=0)


def figure_synthese(doms: Sequence[Domaine], libelles: Mapping[str, Any], dossier: Path,
                    formats: Sequence[str]) -> list[Path]:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    cp = _style()
    n = len(doms)
    fig, axes = plt.subplots(n, 1, figsize=(6.5, 0.95 * n + 0.9), squeeze=False)
    for ax, d in zip(axes[:, 0], doms):
        xlim = _limites(d) if d.couvertures or d.bornes else (0.0, 1.0)
        _fond_bornes(ax, d, xlim)
        lignes = [("Au moins une table", d.union, "0.75"), ("Toutes les tables", d.commun, BLEU)]
        for k, (_, e, couleur) in enumerate(lignes):
            if e is not None:
                ax.barh(k, e[1] - e[0] if e[1] > e[0] else 0.0, left=e[0], height=0.55, color=couleur, zorder=2)
                if e[1] == e[0]:
                    ax.plot([e[0]], [k], "D", color=couleur, ms=5, zorder=3)
        for c in d.couvertures:
            if c.mode == "fixe":
                ax.plot([c.lo], [0.5], "D", color=VERT, ms=5, zorder=3)
                ax.annotate(f"{c.table} : fixé à {_n(c.lo)}", (c.lo, 0.5), xytext=(-7, 0),
                            textcoords="offset points", ha="right", va="center", fontsize=6.5, color=VERT)
        if not d.couvertures:
            ax.text(0.5, 0.5, "aucune table ne lit cet argument — BORNES seules",
                    transform=ax.transAxes, ha="center", va="center", fontsize=7, color="0.4", style="italic")
        ax.set_yticks(range(len(lignes)), [nom for nom, _, _ in lignes], fontsize=7)
        ax.set_ylim(-0.6, len(lignes) - 0.4)
        ax.set_xlim(*xlim)
        ax.set_ylabel(_libelle(libelles, d.argument), rotation=0, ha="right", va="center", fontsize=9)
        ax.tick_params(axis="x", labelsize=7)
        ax.grid(True, axis="x", color="0.85", lw=0.4)
    fig.legend(handles=[Patch(color=BLEU, label="Domaine commun (toutes les tables dans leur grille)"),
                        Patch(color="0.75", label="Au moins une table dans sa grille"),
                        Patch(color="0.93", label="Hors des BORNES de la classe")],
               loc="lower center", ncol=3, fontsize=7, frameon=False, bbox_to_anchor=(0.5, -0.01))
    _entete(cp, axes[0, 0], "Domaines de validité du modèle",
            "Arguments de la phase de calcul ; pointillés : BORNES de la classe")
    _mise_en_page(fig, rect=(0, 0.04, 1, 1))
    sorties = _enregistrer(fig, dossier / "01_synthese", formats)
    plt.close(fig)
    return sorties


def figure_remplissage(d: Domaine, libelles: Mapping[str, Any], dossier: Path,
                       formats: Sequence[str]) -> list[Path]:
    """Une ligne par déclaration (grille, nœuds, consignes au-delà), l'histogramme des nœuds dessous."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    cp = _style()
    rangs = list(reversed(d.couvertures))
    hauteur = 0.38 * (len(rangs) + 1) + 2.0
    fig, (ax, ah) = plt.subplots(2, 1, figsize=(6.5, hauteur), sharex=True,
                                 gridspec_kw={"height_ratios": [max(len(rangs) + 1, 2), 1.6]})
    xlim = _limites(d)
    _fond_bornes(ax, d, xlim)
    _fond_bornes(ah, d, xlim)
    vues: set[str | None] = set()
    for k, c in enumerate(rangs):
        if c.mode == "fixe":
            ax.plot([c.lo], [k], "D", color=VERT, ms=5, zorder=3)
            ax.annotate(f"fixé à {_n(c.lo)}", (c.lo, k), xytext=(-7, 0), textcoords="offset points",
                        ha="right", va="center", fontsize=6.5, color=VERT)
            continue
        couleur = BLEU if c.mode != "couple" else "#56B4E9"
        ax.barh(k, c.hi - c.lo, left=c.lo, height=0.5, color=couleur, alpha=0.85, zorder=2)
        if c.mode != "couple":
            ax.plot(c.noeuds, np.full(c.noeuds.shape, k), "|", color="white", ms=7, mew=1.2, zorder=3)
        for cote, (debut, fin) in enumerate(((xlim[0], c.lo), (c.hi, xlim[1]))):
            consigne = c.consignes[cote] if c.mode != "couple" else "couple"
            if consigne == "couple":
                continue
            texte, hachure, teinte = CONSIGNES.get(consigne, CONSIGNES[None])
            vues.add(consigne)
            if hachure is not None:
                ax.barh(k, fin - debut, left=debut, height=0.5, facecolor="none", edgecolor=teinte,
                        hatch=hachure, lw=0, zorder=1.5)
        if c.mode == "via":
            ax.annotate(f"via {c.via}", (c.hi, k), xytext=(4, 0), textcoords="offset points", va="center",
                        fontsize=6, color="0.3", zorder=4,
                        bbox={"boxstyle": "round,pad=0.1", "facecolor": "white", "edgecolor": "none"})
        elif c.mode == "couple":
            ax.annotate(f"couplé : {c.via}", (c.hi, k), xytext=(4, 0), textcoords="offset points", va="center",
                        fontsize=6, color="0.3", zorder=4,
                        bbox={"boxstyle": "round,pad=0.1", "facecolor": "white", "edgecolor": "none"})
    commun = d.commun
    k_commun = len(rangs)
    if commun is not None:
        ax.barh(k_commun, max(commun[1] - commun[0], 0.0), left=commun[0], height=0.5, color="0.2", zorder=2)
    ax.set_yticks([*range(len(rangs)), k_commun],
                  [_libelle(libelles, c.table, avec_unite=False) for c in rangs] + ["Domaine commun"], fontsize=7)
    ax.set_ylim(-0.7, k_commun + 0.7)
    ax.set_xlim(*xlim)
    ax.grid(True, axis="x", color="0.85", lw=0.4)

    tous = np.concatenate([c.noeuds for c in d.lues if c.mode != "couple"] or [np.empty(0)])
    if tous.size:  # une barre par valeur de nœud : combien de déclarations ont un nœud là
        valeurs, nombres = np.unique(np.round(tous, 9), return_counts=True)
        ah.bar(valeurs, nombres, width=0.008 * (xlim[1] - xlim[0]), color=BLEU, zorder=2)
        ah.set_ylim(0, nombres.max() + 0.8)
        ah.yaxis.get_major_locator().set_params(integer=True)
    ah.set_ylabel("tables avec\nun nœud", fontsize=7)
    ah.set_xlabel(_libelle(libelles, d.argument), fontsize=9)
    ah.grid(True, axis="y", color="0.85", lw=0.4)
    ah.tick_params(labelsize=7)

    poignees = [Patch(color=BLEU, label="Grille (traits blancs : nœuds)")]
    if any(c.mode == "couple" for c in rangs):
        poignees.append(Patch(color="#56B4E9", label="Étendue via des axes couplés"))
    for consigne in ("sature", "extrapole", "condition", None):
        if consigne in vues:
            texte, hachure, teinte = CONSIGNES[consigne]
            libelle = "Hors condition : table non lue" if consigne == "condition" else f"Au-delà : {texte}"
            poignees.append(Patch(facecolor="white", edgecolor=teinte, hatch=hachure, label=libelle))
    if d.bornes:
        poignees.append(Patch(color="0.93", label="Hors des BORNES de la classe"))
    ax.legend(handles=poignees, fontsize=6.5, loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False)
    sous = f"BORNES {_intervalle(d.bornes)} — domaine commun {_intervalle(commun)}"
    _entete(cp, ax, f"Remplissage de {_libelle(libelles, d.argument, avec_unite=False)}", sous)
    _mise_en_page(fig)
    sorties = _enregistrer(fig, dossier / f"02_remplissage_{d.argument}", formats)
    plt.close(fig)
    return sorties


def _paires_couplees(doms: Sequence[Domaine]) -> dict[tuple[str, str], list[Couverture]]:
    """(a, b) → les déclarations qui lisent a et b par les mêmes axes couplés."""
    par_table: dict[tuple[str, tuple[str, ...]], list[Couverture]] = {}
    for d in doms:
        for c in d.couvertures:
            if c.mode == "couple":
                par_table.setdefault((c.table, c.axes), []).append(c)
    paires: dict[tuple[str, str], list[Couverture]] = {}
    for liste in par_table.values():
        for c1, c2 in itertools.combinations(liste, 2):
            paires.setdefault((c1.argument, c2.argument), []).append(c1)
    return paires


def contour_couple(t: Any, c: Couverture, a: str, b: str, n: int = 180) -> np.ndarray | None:
    """Bord de la grille d'une table à deux axes couplés, projeté dans le plan (a, b).

    Les quatre côtés du pavé des deux axes, parcourus dans l'ordre et passés par
    ``vers_entrees`` : un polygone (un côté peut s'écraser en un point, l'axe
    alphaT = 0). ``None`` si l'argument dépend de plus de deux axes.
    """
    if len(c.axes) != 2:
        return None
    u, v = c.axes
    gu, gv = (np.asarray(t.axes[x], float) for x in (u, v))
    su, sv = np.linspace(gu[0], gu[-1], n), np.linspace(gv[0], gv[-1], n)
    tour_u = np.concatenate([su, np.full(n, gu[-1]), su[::-1], np.full(n, gu[0])])
    tour_v = np.concatenate([np.full(n, gv[0]), sv, np.full(n, gv[-1]), sv[::-1]])
    base = _base(t)
    df = pd.DataFrame({x: (tour_u if x == u else tour_v if x == v else np.full(tour_u.size, base[x]))
                       for x in t.axes})
    inv = _appliquer(t, df)
    return np.column_stack([inv[a], inv[b]])


def hors_grille_couplee(contour: np.ndarray, ea: tuple[float, float], eb: tuple[float, float],
                        n: int = 400) -> float:
    """Part du rectangle ``ea × eb`` hors du contour (centres d'une grille régulière de n × n cellules).

    Des centres, pas des nœuds : les nœuds du bord, presque tous hors d'une grille
    couplée, pèseraient une erreur en 4/n.
    """
    from matplotlib.path import Path as Chemin

    def centres(e: tuple[float, float]) -> np.ndarray:
        return e[0] + (np.arange(n) + 0.5) * (e[1] - e[0]) / n

    xa, xb = np.meshgrid(centres(ea), centres(eb))
    points = np.column_stack([xa.ravel(), xb.ravel()])
    dedans = Chemin(contour).contains_points(points, radius=1e-9 * max(ea[1] - ea[0], eb[1] - eb[0]))
    return float(1.0 - dedans.mean())


def plans(tables: Sequence[Any], doms: Sequence[Domaine]) -> list[tuple[str, str, Couverture, float | None]]:
    """(a, b, table couplée, part du domaine commun a × b hors de sa grille)."""
    par_nom = {t.nom: t for t in tables}
    par_arg = {d.argument: d for d in doms}
    sortie = []
    for (a, b), couplees in _paires_couplees(doms).items():
        ea, eb = par_arg[a].commun, par_arg[b].commun
        for c in couplees:
            contour = contour_couple(par_nom[c.table], c, a, b)
            part = hors_grille_couplee(contour, ea, eb) if contour is not None and ea and eb else None
            sortie.append((a, b, c, part))
    return sortie


def figure_plan(a: str, b: str, tables: Sequence[Any], doms: Mapping[str, Domaine], couplees: list[Couverture],
                libelles: Mapping[str, Any], dossier: Path, formats: Sequence[str]) -> list[Path]:
    """La grille d'une table couplée, projetée dans le plan (a, b) : iso-lignes de chaque axe."""
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch, Rectangle

    cp = _style()
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    par_nom = {t.nom: t for t in tables}
    poignees: list[Any] = []
    for couleur, c in zip((BLEU, VERMILLON, VERT), couplees):
        t = par_nom[c.table]
        base = _base(t)
        for axe in c.axes:  # une iso-ligne par nœud de cet axe, les autres axes couplés parcourus finement
            for v in np.asarray(t.axes[axe], float):
                grilles = {x: (np.array([v]) if x == axe else
                               _echantillon(np.asarray(g, float), 24) if x in c.axes else np.array([base[x]]))
                           for x, g in t.axes.items()}
                df = _produit(grilles)
                inv = _appliquer(t, df)
                ax.plot(inv[a], inv[b], color=couleur, lw=0.6, alpha=0.7, zorder=2)
        noeuds = _produit({x: (np.asarray(g, float) if x in c.axes else np.array([base[x]])) for x, g in t.axes.items()})
        inv = _appliquer(t, noeuds)
        ax.plot(inv[a], inv[b], "o", color=couleur, ms=2.5, zorder=3)
        poignees.append(Line2D([], [], color=couleur, marker="o", ms=3, lw=0.8,
                               label=f"{_libelle(libelles, c.table, False)} (grille en {c.via})"))
        contour = contour_couple(t, c, a, b)
        ea, eb = doms[a].commun, doms[b].commun
        if contour is not None and ea and eb:  # le domaine commun 1D, moins ce que cette grille couvre
            from matplotlib.patches import PathPatch
            from matplotlib.path import Path as Chemin

            rect = np.array([[ea[0], eb[0]], [ea[1], eb[0]], [ea[1], eb[1]], [ea[0], eb[1]], [ea[0], eb[0]]])
            trou = Chemin.make_compound_path(Chemin(rect), Chemin(contour[::-1]))
            hachure = ax.add_patch(PathPatch(trou, facecolor="none", edgecolor=couleur, hatch="xxx", lw=0, zorder=1))
            # rectangle et contour se remplissent en « ou exclusif » : on ne garde que l'intérieur du rectangle
            cadre = ax.add_patch(Rectangle((ea[0], eb[0]), ea[1] - ea[0], eb[1] - eb[0], fill=False, lw=0))
            hachure.set_clip_path(cadre)
            part = hors_grille_couplee(contour, ea, eb)
            poignees.append(Patch(facecolor="white", edgecolor=couleur, hatch="xxx",
                                  label=f"Domaine commun hors de cette grille ({100 * part:.1f} %)"))
    for nom, couleur, style, dom in (("BORNES de la classe", "0.3", (0, (3, 2)), "bornes"),
                                     ("Domaine commun", "black", "-", "commun")):
        ea, eb = getattr(doms[a], dom), getattr(doms[b], dom)
        if ea and eb:
            ax.add_patch(Rectangle((ea[0], eb[0]), ea[1] - ea[0], eb[1] - eb[0], fill=False, edgecolor=couleur,
                                   ls=style, lw=1.2, zorder=4))
            poignees.append(Patch(facecolor="none", edgecolor=couleur, ls=style, label=nom))
    ax.set_xlabel(_libelle(libelles, a))
    ax.set_ylabel(_libelle(libelles, b))
    ax.set_aspect("equal", adjustable="datalim")
    ax.grid(True, color="0.88", lw=0.4)
    ax.legend(handles=poignees, fontsize=6.5, loc="upper left", bbox_to_anchor=(1.02, 1.0), frameon=False)
    _entete(cp, ax, f"Plan {_libelle(libelles, a, False)} × {_libelle(libelles, b, False)}",
            "Grille des tables couplées projetée sur les arguments du calcul")
    _mise_en_page(fig)
    sorties = _enregistrer(fig, dossier / f"03_plan_{a}_{b}", formats)
    plt.close(fig)
    return sorties


# -- programme ----------------------------------------------------------------------


def charger_tables(chemin: Path) -> ModuleType:
    """``tables_modele.py`` importé depuis son chemin (il importe lui-même la classe du modèle)."""
    spec = importlib.util.spec_from_file_location(f"_tables_{abs(hash(str(chemin)))}", chemin)
    if spec is None or spec.loader is None:
        raise SystemExit(f"erreur : {chemin} n'est pas importable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tables", type=Path, default=TABLES, help="tables_modele.py à lire (défaut VALIDATION/)")
    p.add_argument("--module", default=None, help="module f2py (défaut : celui de la classe)")
    p.add_argument("--dossier", type=Path, default=None, help="où chercher le module (défaut PYTHON/)")
    p.add_argument("--sortie", type=Path, default=SORTIE, help="dossier des pièces (défaut MODELE_AERO/SORTIE/DOMAINES)")
    p.add_argument("--formats", nargs="+", default=["svg"], help="formats des figures (défaut svg)")
    p.add_argument("--sans-figures", action="store_true", help="tableau et CSV seulement")
    args = p.parse_args(argv)

    tm = charger_tables(args.tables.resolve())
    modele = tm.charger_modele(args.module, args.dossier or tm.PYTHON)
    if modele is None:
        return 1
    tables = tm.declarer_tables(modele)
    arguments = list(modele.arguments_calcul)
    doms = domaines(tables, arguments, type(modele).BORNES)
    libelles = dict(getattr(tm, "LIBELLES", {}))

    print(f"Domaines de validité — {len(tables)} déclarations, {len(arguments)} arguments de "
          f"{modele.PHASE_CALCUL.upper()} ({args.tables})\n")
    print(rapport(doms))
    for a, b, c, part in plans(tables, doms):
        if part:
            print(f"\n{a} × {b} : {100 * part:.1f} % du domaine commun est hors de la grille de {c.table} "
                  f"({c.via}) — chaque intervalle y est dans la grille, pas leur produit "
                  f"(voir 03_plan_{a}_{b}).")
    args.sortie.mkdir(parents=True, exist_ok=True)
    csv = args.sortie / "domaines.csv"
    tableau(doms).to_csv(csv, index=False)
    pieces = [csv]
    if not args.sans_figures:
        import matplotlib as mpl

        with mpl.rc_context():  # le style « paper » de cfd_plot est global : rendu en sortant
            pieces += figure_synthese(doms, libelles, args.sortie, args.formats)
            for d in doms:
                if d.lues:
                    pieces += figure_remplissage(d, libelles, args.sortie, args.formats)
            par_arg = {d.argument: d for d in doms}
            for (a, b), couplees in _paires_couplees(doms).items():
                pieces += figure_plan(a, b, tables, par_arg, couplees, libelles, args.sortie, args.formats)
    print(f"\n{len(pieces)} pièce(s) dans {args.sortie}")
    for piece in pieces:
        print(f"  {piece.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
