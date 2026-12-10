"""Le site d'analyse : les mêmes tables que les figures, à explorer dans un navigateur.

``Registre`` note chaque famille de courbes ou de cartes au moment où l'atelier la trace
(``Atelier._courbes``, ``Atelier._cartes``) : le site montre donc exactement ce que
montrent les figures, sans liste à tenir à jour. ``ecrire_site`` y ajoute l'identité, la
silhouette et les tables du « point de vol », puis confie la page à
``cfd_validation.ecrire_caracterisation`` — un seul fichier HTML, sans réseau.
"""

from __future__ import annotations

import base64
import io
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import dynamique as dy
from . import equilibre as eqm
from . import habillage as hb
from . import performances as pf
from . import specs as sp
from . import stabilite as st

G0 = 9.80665

#: Titre de chaque famille, par dossier de figures ; une seconde famille du même dossier : ``dossier_2``.
TITRES = {
    "01_INCIDENCE": "Polaires en incidence", "02_DERAPAGE": "Polaires en dérapage", "03_CA0": "CA0 en fonction du Mach",
    "04_CARTES": "Cartes Mach × incidence",
    "C_GOUVERNES/01_TANGAGE": "Braquage en tangage", "02_LACET": "Braquage en lacet",
    "03_POLAIRES_TANGAGE": "Polaires par braquage", "C_GOUVERNES/04_CARTES": "Carte Mach × braquage",
    "D_STABILITE/01_TANGAGE": "Stabilité en tangage", "02_ROUTE": "Stabilité de route",
    "03_CENTRE_DE_POUSSEE": "Centre de poussée", "04_DIAGRAMME": "Foyers et CDG le long du corps",
    "01_EN_INCIDENCE": "Équilibre, par incidence", "02_EN_BRAQUAGE": "Équilibre, par braquage",
    "03_FACTEUR_DE_CHARGE": "Facteur de charge", "04_POLAIRE_EQUILIBREE": "Polaire équilibrée",
    "05_CARTES": "Carte du braquage d'équilibre", "06_GAINS": "Gain d'incidence", "06_GAINS_2": "Gain de facteur de charge",
    "01_CARTES_NZ_MAX": "Carte du nz max", "02_LIMITES": "Limites au nz max", "03_NZ_MAX": "nz max par altitude",
    "04_PALIER": "Vol en palier", "01_MODES": "Modes par altitude", "02_CARTES": "Cartes des modes",
    "03_POLES": "Lieu des pôles", "01_TRAINEE": "Traînée et poussée", "02_EXCES_DE_POUSSEE": "Excès de poussée",
    "03_FINESSE_MAX": "Finesse maximale", "04_BREGUET": "Portée de Breguet", "05_PLANEE": "Distance de planée",
    "01_POLAIRES": "Polaires dispersées",
}


def _axe(cle: str, spec: dict[str, Any]) -> dict[str, Any]:
    return {"col": spec.get("col_name", cle), "nom": spec.get("literal_name", cle), "symbole": spec.get("symbol") or spec["label"],
            "unite": spec.get("unit", "-")}


def _memes(a: dict[str, pd.DataFrame], b: dict[str, pd.DataFrame]) -> bool:
    return a.keys() == b.keys() and all(a[k] is b[k] for k in a)


class Registre:
    """Les familles, dans l'ordre où l'atelier les trace."""

    def __init__(self) -> None:
        self.familles: list[dict[str, Any]] = []

    def oublier(self, section: str) -> None:
        """Une section recalculée repart de zéro."""
        self.familles = [f for f in self.familles if f["section"] != section]

    def ajouter(self, genre: str, section: str, sous: str, sources: dict[str, Any], y: dict[str, Any],
                x: dict[str, Any], fp: dict[str, Any] | None = None, *, ordonnee: tuple[str, dict[str, Any]] | None = None,
                crochets: Sequence[Any] = (), notes: Sequence[tuple[str, str]] = (), tirages: dict[str, pd.DataFrame] | None = None,
                **extra: Any) -> dict[str, Any]:
        """Note une famille : ``sources`` de batch_plot, ``y``/``x``/``fp`` ses dictionnaires, ``crochets`` ses hooks.

        Deux appels du même dossier sur les mêmes tables (une carte par échelle de
        couleurs) n'en font qu'une : leurs grandeurs sont réunies.
        """
        cle_x, spec_x = next(iter(x.items()))
        dims = [{"col": k, "symbole": d["label"], "unite": d["unit"]} for k, d in (fp or {}).items()]
        grandeurs = [self._grandeur(k, s, crochets, dict(notes)) for k, s in y.items()]
        colonnes = dict.fromkeys([_axe(cle_x, spec_x)["col"], *(d["col"] for d in dims),
                                  *([ordonnee[1]["col_name"]] if ordonnee else []), "Equilibre"])
        colonnes.update(dict.fromkeys(q["col"] for q in grandeurs))
        tables = {nom: s["df"] for nom, s in sources.items()}
        base = f"{section}/{sous}"
        for f in self.familles:
            if f["id"].startswith(base) and f["genre"] == genre and _memes(f["_tables"], tables):
                f["grandeurs"] += grandeurs
                for s in f["sources"]:
                    s["col"].update({c: tables[s["conf"]][c] for c in colonnes if c in tables[s["conf"]]})
                return f
        rang = 1 + sum(f["id"].startswith(base) for f in self.familles)
        cle = sous if rang == 1 else f"{sous}_{rang}"
        famille: dict[str, Any] = {
            "id": base if rang == 1 else f"{base}_{rang}", "section": section,
            "titre": TITRES.get(f"{section}/{cle}") or TITRES.get(cle) or sous, "genre": genre,
            "x": _axe(cle_x, spec_x), "grandeurs": grandeurs, "dims": dims, "fichiers": {},
            "sources": [{"conf": n, "col": {c: t[c] for c in colonnes if c in t}} for n, t in tables.items()],
            "_tables": tables, **extra,
        }
        if ordonnee:
            famille["y"] = _axe(*ordonnee)
        if tirages:
            famille["tirages"] = [{"conf": n, "col": {c: t[c] for c in ("tirage", *colonnes) if c in t}} for n, t in tirages.items()]
        for h in crochets:
            if isinstance(h, hb.Domaines):
                famille["domaines"] = True
            elif isinstance(h, hb.IsoFinesse):
                famille["iso_finesse"] = True
            elif isinstance(h, hb.Butees):
                if cle_x in h.x_keys:
                    famille["butee_x"] = h.butee
                famille.setdefault("butees_y", {}).update({k: h.butee for k in h.y_keys if k in y})
        self.familles.append(famille)
        return famille

    @staticmethod
    def _grandeur(cle: str, spec: dict[str, Any], crochets: Sequence[Any], notes: dict[str, str]) -> dict[str, Any]:
        reperes = [list(r) for h in crochets if isinstance(h, hb.Reperes) for k, rs in h.hlignes if k == cle for r in rs]
        isos = [[h.valeur, h.libelle] for h in crochets if isinstance(h, hb.IsoCarte) and h.colonne == spec["col_name"]]
        return {"cle": cle, **_axe(cle, spec), "note": notes.get(cle, ""), "reperes": reperes, "isos": isos,
                "signe": spec.get("CARTO", {}).get("cmap") == sp.SIGNE["cmap"]}

    def figures(self, famille: dict[str, Any], y: dict[str, Any], ecrits: Sequence[Path], racine: Path) -> None:
        """Les SVG du rapport qui montrent chaque grandeur, en chemins relatifs au site."""
        for cle, spec in y.items():
            liens = [p.relative_to(racine).as_posix() for p in ecrits
                     if p.suffix == ".svg" and p.name.startswith(f"{spec['y_save_name']}_vs_")]
            if liens:
                famille["fichiers"].setdefault(cle, []).extend(sorted(liens))

    def exporter(self) -> list[dict[str, Any]]:
        return [{k: v for k, v in f.items() if not k.startswith("_")} for f in self.familles]


# -- silhouette -------------------------------------------------------------------


def image_silhouette(sil: Any, largeur_px: int = 1600) -> dict[str, Any] | None:
    """La CAO de profil, nez à gauche, en PNG transparent cadré exactement sur l'engin."""
    if sil is None:
        return None
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import PolyCollection
    from matplotlib.figure import Figure

    from .silhouette import GRIS_CORPS

    hauteur = max(sil.z_max - sil.z_min, 1e-6)
    with mpl.rc_context({"figure.constrained_layout.use": False, "figure.autolayout": False}):
        fig = Figure(figsize=(largeur_px / 200, largeur_px / 200 * hauteur / sil.longueur), dpi=200)
    FigureCanvasAgg(fig)
    ax = fig.add_axes((0.0, 0.0, 1.0, 1.0))
    couleurs = np.clip(GRIS_CORPS[None, :] * sil.teintes[:, None], 0, 1)
    ax.add_collection(PolyCollection(list(sil.triangles), facecolors=couleurs, edgecolors=couleurs, linewidths=0.15))
    ax.set_xlim(sil.x_max, sil.x_min)
    ax.set_ylim(sil.z_min, sil.z_max)
    ax.set_axis_off()
    tampon = io.BytesIO()
    fig.savefig(tampon, format="png", dpi=200, transparent=True, metadata={"Software": None})
    return {"image": "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode("ascii"),
            "x0": sil.x_min, "x1": sil.x_max, "z0": sil.z_min, "z1": sil.z_max}


# -- point de vol --------------------------------------------------------------------


def _q(table: str, spec: dict[str, Any], groupe: str, famille: str = "", grandeur: str = "", **extra: Any) -> dict[str, Any]:
    return {"table": table, **_axe("", spec), "groupe": groupe, "famille": famille, "grandeur": grandeur, **extra}


def tables_point(at: Any) -> dict[str, Any] | None:
    """Les tables et les grandeurs de la page « Point de vol » : (Mach), (Mach, α) ou (Mach, altitude)."""
    if not at.confs:
        return None
    a, g, v = at.aero, at.g, at.v
    q = at.q(carte=True)
    der, pol, eq, man, pal, modes, tra = ({} for _ in range(7))
    for c in at.confs:
        der[c.nom] = at.derivees(c)
        p = a.calculer(a.plan(a.config(c), mach=g.mach, alpha=g.alpha))
        p["x_cp"] = st.centre_de_poussee(p, c.xg)
        pol[c.nom] = p
        eq[c.nom] = at.equilibre(c)
        man[c.nom] = eqm.manoeuvrabilite(eq[c.nom], c, q, a.s_ref, v.nz_max, v.butee_dm)
        pal[c.nom] = eqm.palier(eq[c.nom], c, q, a.s_ref)
        if c.inerties:
            modes[c.nom] = dy.modes(der[c.nom], q, c, a.s_ref)
        poussee = v.propulsion.poussee if v.propulsion is not None and c.ipropu else None
        tra[c.nom] = pf.trainee(a, c, np.asarray(g.mach), g.altitude_carte, poussee)
    par_poids = {c.nom: a.s_ref / (c.masse * G0) for c in at.confs}
    vol, aero, stab, equil, man_, dyn, perf = ("Conditions", "Coefficients, gouvernes au neutre", "Stabilité", "Équilibre à cette incidence",
                                               "Manœuvre et palier", "Dynamique", "Performances")
    d, e = "D_STABILITE/01_TANGAGE", "E_EQUILIBRE/01_EN_INCIDENCE"
    alpha_pol, i = "B_POLAIRES/01_INCIDENCE", sp.Y
    grandeurs = [
        _q("q", i("pdyn", "Pression dynamique", r"$q_\infty$", "Pa"), vol), _q("q", i("vitesse", "Vitesse", "$V$", "m/s"), vol),
        *(_q("pol", s, aero, alpha_pol, k) for k, s in {"CA": sp.CA, "CN": sp.CN, "Cm": sp.CM, "Cz": sp.CZ_AERO, "Cx": sp.CX_AERO,
                                                        "finesse": sp.FINESSE}.items()),
        _q("pol", sp.XCP, aero, "D_STABILITE/03_CENTRE_DE_POUSSEE"),
        _q("der", sp.CNA, stab, d, "CNa"), _q("der", sp.CMA, stab, d, "Cma"), _q("der", sp.X_FOYER, stab, d, "x_foyer"),
        _q("der", sp.MARGE, stab, d, "marge", positif=True),
        _q("der", sp.MARGE_ROUTE, stab, "D_STABILITE/02_ROUTE", "marge_route", positif=True),
        _q("der", sp.CMQ, stab, d, "Cmq"), _q("der", sp.CMDM, stab, d, "Cmdm"),
        _q("eq", sp.DM_EQ, equil, e, "dm_eq"), _q("eq", sp.CN_EQ, equil, e, "CN_eq"), _q("eq", sp.CX_EQ_Y, equil, e, "Cx_eq"),
        _q("eq", sp.FINESSE_EQ, equil, e, "finesse_eq"),
        _q("eq", {**sp.NZ_EQ, "col_name": "CN_eq"}, equil, "E_EQUILIBRE/03_FACTEUR_DE_CHARGE",
           produit={"table": "q", "col": "pdyn", "echelle": par_poids}),
        _q("man", sp.NZ_EQ_MAX, man_, "F_MANOEUVRABILITE/01_CARTES_NZ_MAX"), _q("man", sp.ALPHA_EQ_MAX, man_, "F_MANOEUVRABILITE/02_LIMITES"),
        _q("pal", sp.ALPHA_PALIER, man_, "F_MANOEUVRABILITE/04_PALIER", "alpha_palier"),
        _q("pal", sp.DM_PALIER, man_, "F_MANOEUVRABILITE/04_PALIER", "dm_palier"),
        *(_q("modes", s, dyn, "G_DYNAMIQUE/01_MODES", k) for k, s in {
            "tangage_wn": sp.WN_T, "tangage_zeta": sp.ZETA_T, "tangage_periode": sp.PERIODE_T, "lacet_wn": sp.WN_L,
            "lacet_zeta": sp.ZETA_L, "roulis_tau": sp.TAU_R}.items()),
        _q("tra", sp.TRAINEE, perf, "H_PERFORMANCES/01_TRAINEE"), _q("tra", sp.EXCES, perf, "H_PERFORMANCES/02_EXCES_DE_POUSSEE"),
    ]
    sources: dict[str, tuple[tuple[str, ...], dict[str, pd.DataFrame]]] = {
        "q": (("mach", "altitude"), {"*": q}), "pol": (("mach", "alpha"), pol), "der": (("mach",), der),
        "eq": (("mach", "alpha"), eq), "man": (("mach", "altitude"), man), "pal": (("mach", "altitude"), pal),
        "modes": (("mach", "altitude"), modes), "tra": (("mach", "altitude"), tra)}
    # une grandeur sans donnée (pas de propulsion, pas d'inerties) n'a pas de ligne
    grandeurs = [x for x in grandeurs if any(x["col"] in t for t in sources[x["table"]][1].values())]
    tables = []
    for nom, (axes, lots) in sources.items():
        utiles = {*axes, *(x["col"] for x in grandeurs if x["table"] == nom), *(("x_foyer",) if nom == "der" else ())}
        tables.append({"nom": nom, "axes": list(axes),
                       "sources": [{"conf": c, "col": {k: t[k] for k in t.columns if k in utiles}} for c, t in lots.items()]})
    return {
        "tables": tables, "grandeurs": grandeurs,
        "curseurs": [{"col": "mach", "symbole": "Mach", "unite": "-", "valeurs": g.mach, "defaut": 0.8},
                     {"col": "altitude", "symbole": "Altitude", "unite": "m", "valeurs": g.altitude_carte, "defaut": 0.0},
                     {"col": "alpha", "symbole": "Incidence", "unite": "°", "valeurs": g.alpha, "defaut": 5.0}],
        "foyer": {"table": "der", "col": "x_foyer"}, "poussee": {"table": "pol", "col": "x_cp"},
        "note": "Le centre de poussée n'est pas défini en dessous de 1° d'incidence.",
    }


# -- la page -----------------------------------------------------------------------------


def ecrire_site(at: Any, chemin: Path, sections: Sequence[tuple[str, str, str]], *, date: str | None = None) -> Path:
    """Écrit le site de l'atelier ``at`` (ses sections déjà calculées) et rend son chemin."""
    from cfd_validation import ecrire_caracterisation

    from .planches import blocs_identite

    modele = at.aero.modele.elementaire
    dom = at.domaines
    donnees: dict[str, Any] = {
        "titre": f"Carte d'identité aérodynamique : {at.v.nom}",
        "sous_titre": f"modèle {modele.NOM} {modele.VERSION}, module {modele.bibliotheque.__name__}",
        "identite": [{"titre": t, "lignes": lignes} for t, lignes in blocs_identite(at)],
        "chiffres": [{"section": s, "libelle": k, "valeur": x} for s, b in at.bilans.items() for k, x in b.chiffres],
        "avertissements": [list(m) for m in at.v.avertissements],
        "configurations": [{"nom": c.nom, "libelle": c.libelle, "xg": c.xg} for c in at.confs],
        "domaines": {"mach": dom.machs, "idomai": dom.idomai, "noms": dict(dom.noms)},
        "silhouette": image_silhouette(at.sil),
        "sections": [{"cle": s, "titre": t, "legende": x} for s, t, x in sections],
        "familles": at.site.exporter(),
        "point": tables_point(at),
    }
    if date is not None:
        donnees["date"] = date
    return ecrire_caracterisation(donnees, chemin)
