"""Le site d'analyse : les mêmes tables que les figures, à explorer dans un navigateur.

``Registre`` note chaque famille de courbes ou de cartes au moment où l'atelier la trace
(``Atelier._courbes``, ``Atelier._cartes``) : le site montre donc exactement ce que
montrent les figures, sans liste à tenir à jour. ``ecrire_site`` y ajoute l'identité, la
silhouette et les tables du « point de vol », puis confie la page à
``cfd_validation.ecrire_caracterisation`` — un seul fichier HTML, sans réseau.
"""

from __future__ import annotations

import base64
import contextlib
import io
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import dynamique as dy
from . import entete as en
from . import equilibre as eqm
from . import habillage as hb
from . import performances as pf
from . import specs as sp
from . import stabilite as st

G0 = 9.80665

#: Titre de chaque famille, par dossier de figures ; une seconde famille du même dossier : ``dossier_2``.
TITRES = {
    "01_INCIDENCE": "Polaires en incidence", "02_DERAPAGE": "Polaires en dérapage", "03_MACH": "Coefficients en fonction du Mach",
    "04_CARTES": "Cartes Mach × incidence",
    "05_ALTITUDE_EN_ABSCISSE": "Effet d'altitude", "06_ALTITUDE_POLAIRES": "Polaires par altitude",
    **{f"07_PP{k}_EN_ABSCISSE": f"Effet de PP{k}" for k in (1, 2, 3)},
    **{f"08_PP{k}_POLAIRES": f"Polaires par PP{k}" for k in (1, 2, 3)},
    "05_ROULIS": "Braquage en roulis", "07_EN_DERAPAGE": "Équilibre en dérapage",
    "C_GOUVERNES/01_TANGAGE": "Braquage en tangage", "02_LACET": "Braquage en lacet",
    "03_POLAIRES_TANGAGE": "Polaires par braquage", "C_GOUVERNES/04_CARTES": "Carte Mach × braquage",
    "D_STABILITE/01_TANGAGE": "Stabilité en tangage", "02_ROUTE": "Stabilité de route",
    "03_CENTRE_DE_POUSSEE": "Centre de poussée", "04_DIAGRAMME": "Foyers et CDG le long du corps",
    "01_EN_INCIDENCE": "Équilibre, par incidence", "02_EN_BRAQUAGE": "Équilibre, par braquage",
    "03_FACTEUR_DE_CHARGE": "Facteur de charge", "04_POLAIRE_EQUILIBREE": "Polaire équilibrée",
    "05_CARTES": "Cartes des braquages d'équilibre", "06_GAINS": "Gain d'incidence", "06_GAINS_2": "Gain de facteur de charge",
    "08_CONTROLE": "Contrôle de l'équilibrage",
    "01_CARTES_NZ_MAX": "Carte du nz max", "02_LIMITES": "Limites au nz max", "03_NZ_MAX": "nz max par altitude",
    "04_PALIER": "Vol en palier", "05_EN_FACTEUR_DE_CHARGE": "Polaires en facteur de charge", "01_MODES": "Modes par altitude", "02_CARTES": "Cartes des modes",
    "03_POLES": "Lieu des pôles", "01_TRAINEE": "Traînée et poussée", "02_EXCES_DE_POUSSEE": "Excès de poussée",
    "03_FINESSE_MAX": "Finesse maximale", "04_BREGUET": "Portée de Breguet", "05_PLANEE": "Distance de planée",
    "01_POLAIRES": "Polaires dispersées",
    "05_MARGE_EN_INCIDENCE": "Marge et foyer en incidence", "06_CARTES_MARGE": "Carte de la marge locale",
    "09_MARGE_A_L_EQUILIBRE": "Marge à l'équilibre",
}
#: Familles propres à une configuration, section J : ``01_INCIDENCE_PLEIN`` → « Polaires en incidence — PLEIN ».
TITRES_POINTS = {"01_INCIDENCE_": "Polaires en incidence", "02_BRAQUAGE_": "Polaires par braquage",
                 "03_DERAPAGE_": "Polaires en dérapage", "04_EQUILIBRE_": "Équilibre en incidence"}


def titre_famille(section: str, cle: str) -> str:
    if section == "J_POINTS_DE_VOL":
        for debut, titre in TITRES_POINTS.items():
            if cle.startswith(debut):
                return f"{titre} — {cle[len(debut):]}"
    return TITRES.get(f"{section}/{cle}") or TITRES.get(cle) or cle


def _axe(cle: str, spec: dict[str, Any]) -> dict[str, Any]:
    return {"col": spec.get("col_name", cle), "nom": spec.get("literal_name", cle), "symbole": spec.get("symbol") or spec["label"],
            "unite": spec.get("unit", "-")}


def _recette(tables: dict[str, pd.DataFrame]) -> dict[str, dict[str, float]] | None:
    """Les entrées constantes de chaque table, si toutes sortent directement du modèle (les 19 entrées présentes).

    C'est ce qu'il faut pour recalculer la famille à une autre valeur : le site envoie ces
    entrées, plus l'abscisse et les conditions. Une famille calculée d'autre chose (équilibre,
    dérivées) n'en a pas : le site ne propose pas de la recalculer.
    """
    from .aero import NOMS

    recette = {}
    for nom, t in tables.items():
        if not set(NOMS) <= set(t.columns) or "idomai" not in t.columns or t.empty:
            return None
        recette[nom] = {k: float(t[k].iloc[0]) for k in NOMS if t[k].nunique(dropna=False) == 1}
    return recette


def _par_point(f: dict[str, Any], nommes: Sequence[tuple[str, float, float]]) -> dict[str, Any]:
    """Une famille de points de vol : une seule condition, ``point``, à la place du Mach **et** de l'altitude.

    Les points ne sont pas un produit Mach × altitude : deux conditions séparées offriraient des couples
    jamais calculés. Les points d'une autre source (comparaison) que la liste ne nomme pas viennent à la fin.
    """
    points = list(nommes)

    def rang(mach: float, altitude: float) -> int:
        for i, (_, m, z) in enumerate(points):
            if (m, z) == (mach, altitude):
                return i
        points.append(("", mach, altitude))
        return len(points) - 1

    def table(s: dict[str, Any]) -> dict[str, Any]:
        col = dict(s["col"])
        col["point"] = [rang(m, z) for m, z in zip(col.pop("mach"), col.pop("altitude"))]
        return {**{k: v for k, v in s.items() if k != "recette"}, "col": col}

    def fichier(x: dict[str, Any]) -> dict[str, Any]:
        cond = dict(x["cond"])
        dits = {k: cond.pop(k) for k in ("mach", "altitude") if k in cond}
        # les dossiers arrondissent au centième, et taisent une condition qui ne varie pas
        tenus = [i for i, (_, m, z) in enumerate(points)
                 if dits and all(round({"mach": m, "altitude": z}[k], 2) == round(v, 2) for k, v in dits.items())]
        if len(tenus) == 1:
            cond["point"] = tenus[0]
        return {**x, "cond": cond}

    g = dict(f)
    for k in ("sources", "tirages"):
        if k in f:
            g[k] = [table(s) for s in f[k]]
    g.pop("recette", None)
    if "fichiers" in f:
        g["fichiers"] = {cle: [fichier(x) for x in liste] for cle, liste in f["fichiers"].items()}
    noms = [f"{nom} : " * bool(nom) + en.conditions({"mach": m, "altitude": z}) for nom, m, z in points]
    g["dims"] = [{"col": "point", "symbole": "Point de vol", "unite": "-", "noms": noms},
                 *(d for d in f["dims"] if d["col"] not in ("mach", "altitude"))]
    return g


def _memes(a: dict[str, pd.DataFrame], b: dict[str, pd.DataFrame]) -> bool:
    return a.keys() == b.keys() and all(a[k] is b[k] for k in a)


class Registre:
    """Les familles, dans l'ordre où l'atelier les trace."""

    def __init__(self) -> None:
        self.familles: list[dict[str, Any]] = []
        #: la dernière famille notée, nouvelle ou complétée
        self.derniere: dict[str, Any] | None = None

    def oublier(self, section: str) -> None:
        """Une section recalculée repart de zéro."""
        self.familles = [f for f in self.familles if f["section"] != section]

    def ajouter(self, genre: str, section: str, sous: str, sources: dict[str, Any], y: dict[str, Any],
                x: dict[str, Any], fp: dict[str, Any] | None = None, *, ordonnee: tuple[str, dict[str, Any]] | None = None,
                crochets: Sequence[Any] = (), notes: Sequence[tuple[str, str]] = (), tirages: dict[str, pd.DataFrame] | None = None,
                vides: dict[str, str] | None = None, **extra: Any) -> dict[str, Any]:
        """Note une famille : ``sources`` de batch_plot, ``y``/``x``/``fp`` ses dictionnaires, ``crochets`` ses hooks.

        Deux appels du même dossier sur les mêmes tables (une carte par échelle de
        couleurs) n'en font qu'une : leurs grandeurs sont réunies.
        """
        cle_x, spec_x = next(iter(x.items()))
        dims = [{"col": k, "symbole": d["label"], "unite": d["unit"]} for k, d in (fp or {}).items()]
        grandeurs = [self._grandeur(k, s, crochets, dict(notes), (vides or {}).get(k, "")) for k, s in y.items()]
        colonnes = dict.fromkeys([_axe(cle_x, spec_x)["col"], *(d["col"] for d in dims),
                                  *([ordonnee[1]["col_name"]] if ordonnee else []), "Equilibre"])
        colonnes.update(dict.fromkeys(q["col"] for q in grandeurs))
        tables = {nom: s["df"] for nom, s in sources.items()}
        base = f"{section}/{sous}"
        for f in self.familles:
            if f["id"].startswith(base) and f["genre"] == genre and _memes(f["_tables"], tables):
                f["grandeurs"] += grandeurs
                if f.get("pied") and extra.get("pied"):
                    f["pied"]["roles"].update(extra["pied"]["roles"])
                for s in f["sources"]:
                    s["col"].update({c: tables[s["conf"]][c] for c in colonnes if c in tables[s["conf"]]})
                self.derniere = f
                return f
        rang = 1 + sum(f["id"].startswith(base) for f in self.familles)
        cle = sous if rang == 1 else f"{sous}_{rang}"
        famille: dict[str, Any] = {
            "id": base if rang == 1 else f"{base}_{rang}", "section": section,
            "titre": titre_famille(section, cle), "genre": genre,
            "x": _axe(cle_x, spec_x), "grandeurs": grandeurs, "dims": dims, "fichiers": {}, "_fichiers": {},
            "sources": [{"conf": n, "col": {c: t[c] for c in colonnes if c in t}} for n, t in tables.items()],
            "_tables": tables, **extra,
        }
        recette = _recette(tables)
        if recette is not None:
            for s in famille["sources"]:
                s["recette"] = recette[s["conf"]]
            famille["recette"] = True
        if ordonnee:
            famille["y"] = _axe(*ordonnee)
        if tirages:
            famille["tirages"] = [{"conf": n, "col": {c: t[c] for c in ("tirage", *colonnes) if c in t}} for n, t in tirages.items()]
        for h in crochets:
            if isinstance(h, hb.Domaines):
                famille["domaines"] = True
            elif isinstance(h, hb.IsoFinesse):
                famille["iso_finesse"] = True
            elif isinstance(h, hb.ValeurA) and h.x_key == cle_x:
                famille["valeur_x"] = [h.x0, h.nom]
            elif isinstance(h, hb.IsoPression):
                niveaux = hb.niveaux_pression(h.pdyn)
                famille["iso_q"] = {"x": list(h.machs), "y": list(h.altitudes), "z": [list(r) for r in h.pdyn],
                                    "niveaux": niveaux, "textes": [hb.texte_pression(n) for n in niveaux],
                                    "grandeurs": list(h.y_keys)}
            elif isinstance(h, hb.Reperes):
                reperes_x = [list(r) for k, rs in h.vlignes if k == cle_x for r in rs]
                if reperes_x:
                    famille["reperes_x"] = reperes_x
            elif isinstance(h, hb.Butees):
                if cle_x in h.x_keys:
                    famille["butee_x"] = h.butee
                famille.setdefault("butees_y", {}).update({k: h.butee for k in h.y_keys if k in y})
        self.familles.append(famille)
        self.derniere = famille
        return famille

    @staticmethod
    def _grandeur(cle: str, spec: dict[str, Any], crochets: Sequence[Any], notes: dict[str, str], vide: str) -> dict[str, Any]:
        reperes = [list(r) for h in crochets if isinstance(h, hb.Reperes) for k, rs in h.hlignes if k == cle for r in rs]
        isos = [[h.valeur, h.libelle] for h in crochets if isinstance(h, hb.IsoCarte) and h.colonne == spec["col_name"]
                and (not h.y_keys or cle in h.y_keys)]
        return {"cle": cle, **_axe(cle, spec), "note": notes.get(cle, ""), "reperes": reperes, "isos": isos,
                "signe": spec.get("CARTO", {}).get("cmap") == sp.SIGNE["cmap"], "groupe": sp.GROUPES.get(cle) or (sp.GROUPE_EN_PLUS if str(spec.get("y_save_name", "")).endswith("_en_plus") else ""),
                "vide": vide}

    def figures(self, famille: dict[str, Any], y: dict[str, Any], ecrits: Sequence[Path],
                fp: dict[str, Any] | None, base: Path) -> None:
        """Les SVG du rapport qui montrent chaque grandeur, chacun avec les conditions qu'il montre.

        Un fichier de batch_plot est rangé par point de vol : ``…/M_0.8/ALPHA_5/CN_vs_dm.svg`` ;
        une planche superposée sous ``SUPERPOSITION/`` (``…_by_M.svg``), sans la condition
        superposée. Les dossiers ``<save_name>_<valeur>`` sous ``base`` (le dossier de la famille)
        donnent donc les conditions ; le site ne montre que les figures des conditions affichées.
        """
        dossiers = {spec.get("save_name", cle.upper()): cle for cle, spec in (fp or {}).items()}
        for cle, spec in y.items():
            nom = spec.get("y_save_name", spec["col_name"])
            for p in sorted(Path(e) for e in ecrits):
                if p.suffix != ".svg" or not p.name.startswith(f"{nom}_vs_"):
                    continue
                cond: dict[str, float] = {}
                for morceau in p.parent.resolve().relative_to(base.resolve()).parts:
                    prefixe, _, valeur = morceau.rpartition("_")
                    if prefixe in dossiers:
                        with contextlib.suppress(ValueError):  # un dossier qui ne porte pas de valeur
                            cond[dossiers[prefixe]] = float(valeur)
                famille["_fichiers"].setdefault(cle, []).append({
                    "chemin": p.resolve(), "cond": cond, "superpose": "SUPERPOSITION" in p.parts,
                    "zoom": "_ZOOM_" in p.stem})

    def exporter(self, dossier_site: Path | None = None) -> list[dict[str, Any]]:
        """Les familles pour le site ; les chemins des figures, relatifs au dossier du site."""
        sorties = []
        for f in self.familles:
            g = {k: v for k, v in f.items() if not k.startswith("_")}
            if dossier_site is not None:
                g["fichiers"] = {cle: [{**x, "chemin": Path(os.path.relpath(x["chemin"], dossier_site.resolve())).as_posix()}
                                       for x in liste] for cle, liste in f["_fichiers"].items()}
            if f.get("_points"):
                g = _par_point(g, f["_points"])
            sorties.append(g)
        return sorties


# -- silhouette -------------------------------------------------------------------


def _png(triangles: np.ndarray, teintes: np.ndarray, xlim: tuple[float, float], ylim: tuple[float, float], largeur_px: int) -> str:
    """Des facettes peintes dans l'ordre, en PNG transparent cadré exactement sur ``xlim`` × ``ylim`` (URL data:)."""
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import PolyCollection
    from matplotlib.figure import Figure

    from .silhouette import GRIS_CORPS

    rapport = max(abs(ylim[1] - ylim[0]), 1e-6) / abs(xlim[1] - xlim[0])
    with mpl.rc_context({"figure.constrained_layout.use": False, "figure.autolayout": False}):
        fig = Figure(figsize=(largeur_px / 200, largeur_px / 200 * rapport), dpi=200)
    FigureCanvasAgg(fig)
    ax = fig.add_axes((0.0, 0.0, 1.0, 1.0))
    couleurs = np.clip(GRIS_CORPS[None, :] * teintes[:, None], 0, 1)
    ax.add_collection(PolyCollection(list(triangles), facecolors=couleurs, edgecolors=couleurs, linewidths=0.15))
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_axis_off()
    tampon = io.BytesIO()
    fig.savefig(tampon, format="png", dpi=200, transparent=True, metadata={"Software": None})
    return "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode("ascii")


def image_silhouette(sil: Any, largeur_px: int = 1600) -> dict[str, Any] | None:
    """La CAO de profil, nez à gauche, et sa place en mètres depuis le nez."""
    if sil is None:
        return None
    return {"image": _png(sil.triangles, sil.teintes, (sil.x_max, sil.x_min), (sil.z_min, sil.z_max), largeur_px),
            "x0": sil.x_min, "x1": sil.x_max, "z0": sil.z_min, "z1": sil.z_max}


def image_isometrique(sil: Any, largeur_px: int = 1800) -> str | None:
    """La CAO en vue isométrique (``silhouette.isometrie``), pour la page de garde du rapport."""
    if sil is None:
        return None
    from .silhouette import isometrie

    triangles, teintes = isometrie(sil.facettes)
    bas, haut = triangles.min(axis=(0, 1)), triangles.max(axis=(0, 1))
    return _png(triangles, teintes, (bas[0], haut[0]), (bas[1], haut[1]), largeur_px)


def image_plans(sil: Any, cdg: Sequence[tuple[str, float]] = (), references: tuple[float, float] | None = None,
                largeur_px: int = 2400) -> str | None:
    """La mise en plan de la maquette, pour la page de garde : profil, face, dessus, cotés, à la même échelle.

    Profil (nez à gauche) en haut à gauche, vue de face (depuis le nez) à sa droite, vue de dessus sous le profil :
    les vues alignées partagent leur échelle, comme sur un plan. Cotes : longueur L, diamètre D, envergure, CDG de
    chaque configuration (``cdg`` : (libellé, x depuis le nez en m, FRD donc < 0)) ; la case restante en donne la
    table, avec les références du modèle (``references`` : l_ref en m, S_ref en m²). PNG en URL data:.
    """
    if sil is None:
        return None
    import cfd_plot as cp
    from cfd_plot._compat import figure_disable_layout
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import PolyCollection
    from matplotlib.figure import Figure

    from . import entete as en
    from .silhouette import GRIS_CORPS, VUES, projeter, symbole_cdg

    vues = {n: projeter(sil.facettes, *VUES[n]) for n in VUES}
    ext = {n: (float(t[..., 0].min()), float(t[..., 0].max()), float(t[..., 1].min()), float(t[..., 1].max()))
           for n, (t, _) in vues.items()}
    L = ext["profil"][1] - ext["profil"][0]
    largeur_face = ext["face"][1] - ext["face"][0]
    h_profil = ext["profil"][3] - ext["profil"][2]
    h_dessus = ext["dessus"][3] - ext["dessus"][2]
    marge = 0.07 * L  # autour de chaque vue, en m : la place des cotes
    larg_m = (L + 2 * marge) + max(largeur_face + 2 * marge, 0.36 * L)
    pouces = 7.4
    k = pouces / larg_m  # pouces par mètre, commun aux trois vues
    rangs = [h_profil + 2 * marge, h_dessus + 2 * marge]
    haut_in = k * sum(rangs)
    with cp.style_context("paper"):
        fig = Figure(figsize=(pouces, haut_in), dpi=largeur_px / pouces)
        FigureCanvasAgg(fig)
        figure_disable_layout(fig)  # tout est placé à la main, à l'échelle
        police = 7.0

        def axe(gauche_m: float, bas_m: float, larg: float, haut: float, vue: str) -> Any:
            ax = fig.add_axes((k * gauche_m / pouces, k * bas_m / haut_in, k * larg / pouces, k * haut / haut_in))
            x0, x1, y0, y1 = ext[vue]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            ax.set_xlim(cx - larg / 2, cx + larg / 2)
            ax.set_ylim(cy - haut / 2, cy + haut / 2)
            t, teintes = vues[vue]
            couleurs = np.clip(GRIS_CORPS[None, :] * teintes[:, None], 0, 1)
            ax.add_collection(PolyCollection(list(t), facecolors=couleurs, edgecolors=couleurs, linewidths=0.15, zorder=2))
            ax.set_axis_off()
            return ax

        def cote(ax: Any, a: tuple[float, float], b: tuple[float, float], texte: str, *, vertical: bool = False) -> None:
            ax.annotate("", xy=a, xytext=b, arrowprops={"arrowstyle": "<|-|>", "color": "0.3", "lw": 0.6, "shrinkA": 0,
                                                       "shrinkB": 0, "mutation_scale": 6}, zorder=4)
            if not texte:
                return
            ax.text((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, f" {texte} ", ha="center", va="center", fontsize=police,
                    color="0.2", rotation=90 if vertical else 0, zorder=5,
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.4})

        bas_dessus, bas_profil = 0.0, rangs[1]
        x_droite = L + 2 * marge
        # profil
        ax = axe(0.0, bas_profil, L + 2 * marge, rangs[0], "profil")
        x0, x1, y0, y1 = ext["profil"]
        ax.plot([x0 - 0.3 * marge, x1 + 0.3 * marge], [0, 0], color="0.35", lw=0.4, ls=(0, (8, 2, 1, 2)), zorder=3)
        yc = y0 - 0.55 * marge
        cote(ax, (x0, yc), (x1, yc), f"L = {en.nombre(L)} m")
        r = 0.32 * sil.diametre
        # des CDG à quelques centimètres : les étiquettes partent en éventail, la première vers le nez
        ordre = sorted(range(len(cdg)), key=lambda i: -cdg[i][1])
        centre = float(np.mean([-x for _, x in cdg])) if cdg else 0.0
        for rang, i in enumerate(ordre):
            nom, x = cdg[i]
            decale = (rang - (len(cdg) - 1) / 2) * 0.16 * L
            symbole_cdg(ax, -x, 0.0, r, zorder=6)
            ax.annotate(f"CDG {nom}", xy=(-x, r), xytext=(centre + decale, y1 + 0.45 * marge), fontsize=police - 0.5, va="center",
                        ha="center" if len(cdg) == 1 else "right" if decale < 0 else "left" if decale > 0 else "center",
                        arrowprops={"arrowstyle": "-", "color": "0.3", "lw": 0.5}, zorder=7)
        if sil.diametre > 0:  # le diamètre du corps, coté sur le corps entre l'avant et le milieu
            xd = x0 + 0.42 * L
            cote(ax, (xd, -sil.diametre / 2), (xd, sil.diametre / 2), "")
            ax.text(xd, sil.diametre / 2 + 0.12 * marge, f"D = {en.nombre(sil.diametre)} m", ha="center", va="bottom",
                    fontsize=police, color="0.2")
        ax.text(x0, y1 + 0.85 * marge, "Profil", fontsize=police + 1, color="#124A78", va="top")
        # dessus : même échelle et même x que le profil, l'envergure cotée au culot
        ax = axe(0.0, bas_dessus, L + 2 * marge, rangs[1], "dessus")
        x0, x1, y0, y1 = ext["dessus"]
        ax.plot([x0 - 0.3 * marge, x1 + 0.3 * marge], [0, 0], color="0.35", lw=0.4, ls=(0, (8, 2, 1, 2)), zorder=3)
        if y1 - y0 > 1e-9:
            cote(ax, (x1 + 0.45 * marge, y0), (x1 + 0.45 * marge, y1), f"{en.nombre(y1 - y0)} m", vertical=True)
        ax.text(x0, y1 + 0.85 * marge, "Dessus", fontsize=police + 1, color="#124A78", va="top")
        # face : même échelle et même hauteur que le profil
        lf = max(largeur_face + 2 * marge, 0.36 * L)
        ax = axe(x_droite, bas_profil, lf, rangs[0], "face")
        x0, x1, y0, y1 = ext["face"]
        if x1 - x0 > 1e-9:
            cote(ax, (x0, y0 - 0.55 * marge), (x1, y0 - 0.55 * marge), f"{en.nombre(x1 - x0)} m")
        ax.text(x0 - 0.5 * marge, y1 + 0.85 * marge, "Face", fontsize=police + 1, color="#124A78", va="top")
        # la table des dimensions dans la case libre
        lignes = [("Longueur L", f"{en.nombre(L)} m"), ("Diamètre D", f"{en.nombre(sil.diametre)} m"),
                  ("Diamètre hors tout", f"{en.nombre(sil.envergure)} m"), ("Finesse L/D", en.nombre(L / sil.diametre) if sil.diametre else "—")]
        lignes += [(f"CDG {nom}", f"x = {en.nombre(x)} m ({en.nombre(100 * (sil.x_max - x) / L)} % L)") for nom, x in cdg]
        if references:
            def sig(v: float) -> str:
                return f"{v:.3g}".replace(".", ",")

            lignes += [("Longueur de réf.", f"{sig(references[0])} m"), ("Surface de réf.", f"{sig(references[1])} m²")]
        t = fig.add_axes((k * (x_droite + 0.2 * marge) / pouces, 0.02, k * (lf - 0.2 * marge) / pouces, k * rangs[1] / haut_in - 0.02))
        t.set_axis_off()
        pas = min(0.15, 0.95 / max(len(lignes), 1))
        for i, (nom, valeur) in enumerate(lignes):
            t.text(0.0, 0.97 - i * pas, nom, fontsize=police - 0.5, color="0.35", va="top", transform=t.transAxes)
            t.text(1.0, 0.97 - i * pas, valeur, fontsize=police - 0.5, color="0.1", va="top", ha="right", transform=t.transAxes)
        tampon = io.BytesIO()
        fig.savefig(tampon, format="png", dpi=largeur_px / pouces, transparent=True, metadata={"Software": None})
    return "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode("ascii")


# -- point de vol --------------------------------------------------------------------


def _q(table: str, spec: dict[str, Any], groupe: str, famille: str = "", grandeur: str = "", **extra: Any) -> dict[str, Any]:
    return {"table": table, **_axe("", spec), "groupe": groupe, "famille": famille, "grandeur": grandeur, **extra}


def tables_point(at: Any) -> dict[str, Any] | None:
    """Les tables et les grandeurs de la page « Point de vol » : (Mach), (Mach, α) ou (Mach, altitude)."""
    if not at.confs:
        return None
    a, g, v, t = at.aero, at.g, at.v, at.t
    q = at.q(carte=True)
    # coefficients qui dépendent de l'altitude : une table par altitude d'étude, interpolée au curseur
    zs = tuple(g.altitudes) if at.selon_z else (at.z,)
    der, pol, eq, man, pal, modes, tra = ({} for _ in range(7))
    for c in at.confs:
        der[c.nom] = at.derivees(c, zs)
        p = a.calculer(a.plan({k: x for k, x in at.base(c).items() if k != "altitude"}, mach=g.mach, alpha=g.alpha, altitude=zs))
        p["x_cp"] = st.centre_de_poussee(p, c.xg, at.aero.l_ref)
        p["mdx_cp"] = st.moins_delta_xcp(p)
        if t.tangage:
            p = at.marges(p, c)
        pol[c.nom] = p
        if t.tangage:
            eq[c.nom] = at.equilibre(c, zs)
            man[c.nom] = eqm.manoeuvrabilite(at.equilibre(c, g.altitude_carte), c, q, a.s_ref, v.nz_max, v.butees)
            pal[c.nom] = at.palier(c)
        if c.inerties:
            modes[c.nom] = dy.modes(at.derivees(c, g.altitude_carte), q, c, a.s_ref)
        poussee = v.propulsion.poussee if v.propulsion is not None and c.ipropu else None
        tra[c.nom] = pf.trainee(a, c, np.asarray(g.mach), g.altitude_carte, poussee)
    par_poids = {c.nom: a.s_ref / (c.masse * G0) for c in at.confs}
    vol, aero, stab, equil, man_, dyn, perf = ("Conditions", "Coefficients, braquages nuls", "Stabilité", "Équilibre à cette incidence",
                                               "Manœuvre et palier", "Dynamique", "Performances")
    amort = "Amortissements, braquages nuls"
    d, e = "D_STABILITE/01_TANGAGE", "E_EQUILIBRE/01_EN_INCIDENCE"
    alpha_pol, i = "B_POLAIRES/01_INCIDENCE", sp.Y
    grandeurs = [
        _q("q", i("pdyn", "Pression dynamique", r"$q_\infty$", "Pa"), vol), _q("q", i("vitesse", "Vitesse", "$V$", "m/s"), vol),
        *(_q("pol", s, amort if sp.GROUPES.get(k, "").startswith("Amortissements") else aero, alpha_pol, k)
          for k, s in t.garder({**at.coefficients, **sp.AXES_AERO}).items()),
        _q("pol", sp.MDX_CP, stab, "D_STABILITE/03_CENTRE_DE_POUSSEE", "mdx_cp", positif=True),
        _q("pol", sp.XCP, stab, "D_STABILITE/03_CENTRE_DE_POUSSEE", "x_cp"),
        _q("pol", sp.MARGE_LOCALE, stab, "D_STABILITE/05_MARGE_EN_INCIDENCE", "marge_locale", positif=True),
        _q("pol", sp.X_FOYER_LOCAL, stab, "D_STABILITE/05_MARGE_EN_INCIDENCE", "x_foyer_local"),
        _q("der", sp.CNA, stab, d, "CNa"), _q("der", sp.CMA, stab, d, "Cma"), _q("der", sp.X_FOYER, stab, d, "x_foyer"),
        _q("der", sp.MARGE, stab, d, "marge", positif=True),
        *([_q("der", sp.MARGE_ROUTE, stab, "D_STABILITE/02_ROUTE", "marge_route", positif=True)] if t.montre("marge_route") else []),
        _q("der", sp.CMQ, stab, d, "Cmq"), _q("der", sp.CMDM, stab, d, "Cmdm"),
        *(_q("eq", sp.BRAQUAGES_EQ[f"{axe}_eq"], equil, e, f"{axe}_eq") for _, axe in t.axes_equilibre), _q("eq", sp.CN_EQ, equil, e, "CN_eq"), _q("eq", sp.CZ_EQ, equil, e, "Cz_eq"),
        _q("eq", sp.CX_EQ_Y, equil, e, "Cx_eq"),
        _q("eq", sp.FINESSE_EQ, equil, e, "finesse_eq"),
        _q("eq", {**sp.NZ_EQ, "col_name": "Cz_eq"}, equil, "E_EQUILIBRE/03_FACTEUR_DE_CHARGE",
           produit={"table": "q", "col": "pdyn", "echelle": par_poids}),
        _q("man", sp.NZ_EQ_MAX, man_, "F_MANOEUVRABILITE/01_CARTES_NZ_MAX"), _q("man", sp.ALPHA_EQ_MAX, man_, "F_MANOEUVRABILITE/02_LIMITES"),
        _q("pal", sp.ALPHA_PALIER, man_, "F_MANOEUVRABILITE/04_PALIER", "alpha_palier"),
        _q("pal", sp.DM_PALIER, man_, "F_MANOEUVRABILITE/04_PALIER", "dm_palier"),
        *(_q("modes", s, dyn, "G_DYNAMIQUE/01_MODES", k) for k, s in {
            "tangage_wn": sp.WN_T, "tangage_zeta": sp.ZETA_T, "tangage_periode": sp.PERIODE_T, "lacet_wn": sp.WN_L,
            "lacet_zeta": sp.ZETA_L, "roulis_tau": sp.TAU_R}.items()),
        _q("tra", sp.TRAINEE, perf, "H_PERFORMANCES/01_TRAINEE"), _q("tra", sp.EXCES, perf, "H_PERFORMANCES/02_EXCES_DE_POUSSEE"),
    ]
    z = ("altitude",) if len(zs) > 1 else ()
    sources: dict[str, tuple[tuple[str, ...], dict[str, pd.DataFrame]]] = {
        "q": (("mach", "altitude"), {"*": q}), "pol": (("mach", "alpha", *z), pol), "der": (("mach", *z), der),
        "eq": (("mach", "alpha", *z), eq), "man": (("mach", "altitude"), man), "pal": (("mach", "altitude"), pal),
        "modes": (("mach", "altitude"), modes), "tra": (("mach", "altitude"), tra)}
    # une grandeur sans donnée (pas de propulsion, pas d'inerties) n'a pas de ligne
    grandeurs = [x for x in grandeurs if any(x["col"] in lot for lot in sources[x["table"]][1].values())]
    # ni celles que la trajectoire ne consomme pas
    modes_de = {"tangage": t.tangage, "lacet": t.lacet, "roulis": t.active("dl")}
    grandeurs = [x for x in grandeurs if (modes_de[x["col"].split("_")[0]] if x["table"] == "modes"
                                          else t.montre(x["col"]) if x["table"] in ("der", "pol") else True)]
    tables = []
    for nom, (axes, lots) in sources.items():
        utiles = {*axes, *(x["col"] for x in grandeurs if x["table"] == nom), *(("x_foyer",) if nom == "der" else ())}
        tables.append({"nom": nom, "axes": list(axes),
                       "sources": [{"conf": c, "col": {k: lot[k] for k in lot.columns if k in utiles}} for c, lot in lots.items()]})
    reperes = ({"foyer": {"table": "der", "col": "x_foyer"}, "poussee": {"table": "pol", "col": "x_cp"}} if t.tangage else {})
    return {
        "tables": tables, "grandeurs": grandeurs,
        "curseurs": [{"col": "mach", "symbole": "Mach", "unite": "-", "valeurs": g.mach, "defaut": 0.8},
                     {"col": "altitude", "symbole": "Altitude", "unite": "m", "valeurs": g.altitude_carte, "defaut": 0.0},
                     {"col": "alpha", "symbole": "Incidence", "unite": "°", "valeurs": g.alpha, "defaut": 5.0}],
        **reperes,
        "note": "Le centre de poussée n'est pas défini en dessous de 1° d'incidence.",
    }


# -- la page -----------------------------------------------------------------------------


def ecrire_site(at: Any, chemin: Path, sections: Sequence[tuple[str, str, str]], *, date: str | None = None,
                liens: Sequence[tuple[str, str]] = ()) -> Path:
    """Écrit le site de l'atelier ``at`` (ses sections déjà calculées) et rend son chemin.

    ``liens`` : (texte, adresse) ajoutés en tête du menu, par exemple vers la comparaison de modèles.
    """
    from cfd_validation import ecrire_caracterisation

    from .planches import blocs_identite

    modele = at.aero.source
    dom = at.domaines
    donnees: dict[str, Any] = {
        "titre": f"Carte d'identité aérodynamique : {at.v.nom}",
        "sous_titre": f"modèle {modele.titre}, {modele.origine}",
        "identite": [{"titre": t, "lignes": lignes} for t, lignes in blocs_identite(at)],
        "chiffres": [{"section": s, "libelle": k, "valeur": x} for s, b in at.bilans.items() for k, x in b.chiffres],
        "avertissements": [list(m) for m in at.v.avertissements],
        "configurations": [{"nom": c.nom, "libelle": c.libelle, "xg": c.xg,
                            "points": [{"nom": p.nom, "mach": p.mach, "altitude": p.altitude} for p in c.points_de_vol]} for c in at.confs],
        "domaines": {"mach": dom.machs, "idomai": dom.idomai, "noms": dict(dom.noms), "hors": dom.hors},
        "palettes": {"defaut": dict(at.v.palettes)},
        "plage_principale": at.g.plage_equilibre == "principale",
        "silhouette": image_silhouette(at.sil),
        "isometrie": image_isometrique(at.sil),
        "plans": image_plans(at.sil, [(c.nom.lower(), c.xg) for c in at.confs], (at.aero.l_ref, at.aero.s_ref)),
        "sections": [{"cle": s, "titre": t, "legende": x} for s, t, x in sections],
        "familles": at.site.exporter(chemin.parent),
        "point": tables_point(at),
    }
    if liens:
        donnees["liens"] = [{"texte": t, "href": h} for t, h in liens]
    if date is not None:
        donnees["date"] = date
    return ecrire_caracterisation(donnees, chemin)
