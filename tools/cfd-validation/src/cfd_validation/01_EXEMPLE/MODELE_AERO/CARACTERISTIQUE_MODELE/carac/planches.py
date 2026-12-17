"""Les planches dessinées à la main : ce que batch_plot ne sait pas faire.

- ``carte_identite`` : la fusée de côté (CDG, foyer) et ses chiffres clés ;
- ``domaine_modele`` : où le modèle répond, par configuration, et les bornes de ses paramètres ;
- ``diagramme_stabilite`` : foyer et CDG le long du corps, en fonction du Mach, sous la silhouette ;
- ``lieu_des_poles`` : pôles des oscillations d'incidence et de lacet, colorés par le Mach.

Toutes passent par cfd-plot (style ``paper``, ``new_figure``, ``set_title``…), comme
les figures en lot.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from . import entete as en
from . import silhouette as sh
from . import specs as sp
from .aero import NOMS
from .modele import ENTREES

BLEU_TITRE = "#1F3A5F"


def _style() -> None:
    import cfd_plot as cp

    cp.use_style("paper")


def _sans_moteur(fig: Any) -> None:
    """Le style ``paper`` active une mise en page automatique : ces planches placent tout elles-mêmes."""
    from cfd_plot._compat import figure_disable_layout

    figure_disable_layout(fig)


def _entete(fig: Any, titre: str, sous_titre: str) -> None:
    fig.text(0.5, 0.985, titre, ha="center", va="top", fontsize=13, fontweight="bold", color="black",
             fontfamily="TeX Gyre Heros")
    fig.text(0.5, 0.952, sous_titre, ha="center", va="top", fontsize=9.5, color="0.45", fontfamily="TeX Gyre Heros")


# -- carte d'identité ---------------------------------------------------------------


def _bloc(ax: Any, titre: str, lignes: list[tuple[str, str]], *, taille: float = 8.5) -> None:
    """Un bloc « libellé ……… valeur » dans ``ax`` (axes masqués)."""
    from matplotlib.patches import Rectangle

    ax.set_axis_off()
    ax.text(0.0, 1.0, titre, transform=ax.transAxes, ha="left", va="top", fontsize=10.5, color=BLEU_TITRE,
            fontfamily="TeX Gyre Heros")
    ax.plot([0.0, 1.0], [0.935, 0.935], transform=ax.transAxes, color=BLEU_TITRE, lw=0.8, clip_on=False)
    pas = min(0.105, 0.88 / max(len(lignes), 1))
    for i, (libelle, valeur) in enumerate(lignes):
        y = 0.88 - i * pas
        if i % 2 == 0:
            ax.add_patch(Rectangle((0.0, y - pas * 0.78), 1.0, pas * 0.95, transform=ax.transAxes,
                                   facecolor="#F2F4F7", edgecolor="none", zorder=0))
        ax.text(0.015, y - pas * 0.3, libelle, transform=ax.transAxes, ha="left", va="center", fontsize=taille,
                color="0.15")
        ax.text(0.985, y - pas * 0.3, valeur, transform=ax.transAxes, ha="right", va="center", fontsize=taille,
                color="black")


def _chiffre(at: Any, section: str, debut: str) -> list[tuple[str, str]]:
    bilan = at.bilans.get(section)
    if bilan is None:
        return []
    return [(k, v) for k, v in bilan.chiffres if k.startswith(debut)]


def _regrouper_ca0(chiffres: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """« CA0 PLEIN M 0,50 » × 3 → une ligne par configuration : « CA0 PLEIN (M 0,50 · 1,10 · 2) »."""
    import re

    groupes: dict[str, tuple[list[str], list[str]]] = {}
    for cle, valeur in chiffres:
        m = re.fullmatch(r"CA0 (.+) M (\S+)", cle)
        if m is None:
            return chiffres
        machs, valeurs = groupes.setdefault(m.group(1), ([], []))
        machs.append(m.group(2))
        valeurs.append(valeur)
    return [(f"CA0 {nom} (M {' · '.join(machs)})", " · ".join(valeurs)) for nom, (machs, valeurs) in groupes.items()]


def blocs_identite(at: Any) -> list[tuple[str, list[tuple[str, str]]]]:
    """Les trois blocs de la carte d'identité, (titre, lignes) : la planche et le site les partagent."""
    v, aero = at.v, at.aero
    # géométrie et références
    geo = [("Longueur de référence L", f"{en.nombre(aero.l_ref)} m"),
           ("Surface de référence S", f"{aero.s_ref * 1e4:.1f} cm²".replace(".", ",")),
           *([] if aero.x_ref is None else [("Point de référence des moments", f"x = {en.nombre(aero.x_ref)} m")]),
           ("Origine du repère", "nez, axes FRD")]
    if at.sil is not None:
        geo[:0] = [("Longueur hors tout (CAO)", f"{en.nombre(at.sil.longueur)} m"),
                   ("Diamètre du corps (CAO)", f"{en.nombre(at.sil.diametre)} m"),
                   ("Envergure (CAO)", f"{en.nombre(at.sil.envergure)} m")]
    plages = aero.plages_mach(at.bases)
    geo.append(("Trajectoire", f"{at.t.nom} : {at.t.coefficients}"))
    geo += [(f"Domaine {n}", _texte_domaine(aero, n, plages)) for n in sorted(aero.domaines)]

    masses = []
    for c in at.confs:
        masses.append((f"{c.libelle}", f"{en.nombre(c.masse)} kg"))
        masses.append(("    CDG", f"x = {en.nombre(c.xg)} m"))
        if c.inerties:
            masses.append(("    Ixx · Iyy · Izz", f"{en.nombre(c.ixx)} · {en.nombre(c.iyy)} · {en.nombre(c.izz)} kg·m²"))
        pp = [f"PP{k} = {en.nombre(getattr(c, f'pp{k}'))}" for k in (1, 2, 3) if getattr(c, f"pp{k}")]
        masses.append(("    Propulsion", " · ".join(["allumée" if c.ipropu else "éteinte", *pp])))
    plans = {"dm": "tangage", "dn": "lacet", "dl": "roulis"}
    butees = [f"{plans.get(k, k)} ±{en.nombre(b)}°" for k, b in v.butees.items() if b is not None]
    masses.append(("Butées des gouvernes", ", ".join(butees) or "non déclarées"))
    masses.append(("Facteur de charge admissible", f"{en.nombre(v.nz_max)} g" if v.nz_max else "non déclaré"))
    if v.propulsion is not None:
        p = v.propulsion
        masses.append(("Poussée · durée · Isp", f"{en.nombre(p.poussee)} N · {en.nombre(p.duree)} s · "
                                               f"{en.nombre(p.isp)} s"))

    aeroc = []
    d = at.derivees(at.confs[0])  # CNα ne dépend pas du CDG
    machs_cna = [m for m in (0.5, 1.5) if d["mach"].min() <= m <= d["mach"].max()]
    if machs_cna:
        valeurs = " · ".join(f"{float(np.interp(m, d['mach'], d['CNa_rad'])):.2f}" for m in machs_cna)
        aeroc.append((f"CNα (M {' · '.join(en.nombre(m) for m in machs_cna)})", f"{valeurs} /rad"))
    for section, debut in (("D_STABILITE", "Marge"), ("D_STABILITE", "Foyer"), ("B_POLAIRES", "CA0"),
                           ("E_EQUILIBRE", "α équilibré"), ("F_MANOEUVRABILITE", "nz"),
                           ("G_DYNAMIQUE", "Oscillation"), ("H_PERFORMANCES", "Δv"), ("H_PERFORMANCES", "Portée")):
        trouves = _chiffre(at, section, debut)
        aeroc += _regrouper_ca0(trouves) if debut == "CA0" else trouves
    aeroc = [(k, v.replace(".", ",") if any(ch.isdigit() for ch in v) else v) for k, v in aeroc]
    return [("Géométrie et modèle", geo), ("Masses, gouvernes, propulsion", masses), ("Chiffres clés", aeroc[:16])]


def carte_identite(at: Any) -> Any:
    import matplotlib.pyplot as plt

    _style()
    v, aero = at.v, at.aero
    fig = plt.figure(figsize=(11.69, 8.27))
    _sans_moteur(fig)
    _entete(fig, f"Carte d'identité aérodynamique — {v.nom}",
            f"Modèle {aero.source.titre} · {aero.source.origine}"
            f" · {len(v.configurations)} configuration(s) de masse")
    grille = fig.add_gridspec(2, 3, height_ratios=[1.05, 1.6], left=0.04, right=0.96, top=0.87, bottom=0.04,
                              hspace=0.12, wspace=0.10)
    ax = fig.add_subplot(grille[0, :])
    if at.sil is not None:
        der = at.derivees(at.confs[0])
        foyers: list[tuple[float, str, str]] = []
        for m, couleur in ((0.5, sh.COULEUR_FOYER), (1.5, "#7B241C")):
            if der["mach"].min() <= m <= der["mach"].max():
                x = float(np.interp(m, der["mach"], der["x_foyer"]))
                if foyers and abs(x - foyers[0][0]) < 0.01 * at.sil.longueur:
                    # deux foyers confondus à l'échelle de la fusée : un symbole, deux Mach
                    foyers[0] = (foyers[0][0], f"{foyers[0][1]} et {en.nombre(m)}", foyers[0][2])
                else:
                    foyers.append((x, f"Foyer M {en.nombre(m)}", couleur))
        cdg = [(c.xg, f"CDG {c.nom.lower()}") for c in at.confs]
        sh.dessiner(ax, at.sil, cdg=cdg, foyers=foyers, police=8.0, taille_symbole=0.5 * at.sil.diametre)
        _cotation(ax, at.sil)
    else:
        ax.set_axis_off()
        ax.text(0.5, 0.5, "Pas de silhouette : CAO absente ou non lue (vehicule.yaml, section maquette)", ha="center", va="center",
                transform=ax.transAxes, color="0.5", fontsize=10)

    for colonne, (titre, lignes) in enumerate(blocs_identite(at)):
        _bloc(fig.add_subplot(grille[1, colonne]), titre, lignes, taille=7.8 if colonne == 2 else 8.5)
    return fig


def _texte_domaine(aero: Any, numero: int, plages: dict[int, tuple[float, float]]) -> str:
    """``subsonique : 0,3 ≤ M < 0,8`` : les limites observées sur le modèle (``Aero.plages_mach``)."""
    if numero not in plages:
        return f"{aero.domaines[numero]} : non rencontré"
    bas, haut = plages[numero]
    signe = "≤" if haut >= aero.bornes["mach"][1] else "<"
    return f"{aero.domaines[numero]} : {en.nombre(bas)} ≤ M {signe} {en.nombre(haut)}"


def _cotation(ax: Any, sil: Any) -> None:
    """La cote de longueur sous la silhouette."""
    y = -max(abs(sil.z_min), abs(sil.z_max)) * 1.65
    ax.annotate("", xy=(sil.x_min, y), xytext=(sil.x_max, y),
                arrowprops={"arrowstyle": "<->", "color": "0.35", "lw": 0.7, "shrinkA": 0, "shrinkB": 0})
    ax.text((sil.x_min + sil.x_max) / 2, y, f" {en.nombre(sil.longueur)} m ", ha="center", va="center",
            fontsize=7.5, color="0.35", bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.5})
    # nez à gauche : x_max est le bord gauche
    ax.text(sil.x_max, y, "nez  ", ha="right", va="center", fontsize=7, color="0.45")
    ax.text(sil.x_min, y, "  culot", ha="left", va="center", fontsize=7, color="0.45")


# -- domaine du modèle --------------------------------------------------------------


def domaine_modele(at: Any) -> Any:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    _style()
    aero = at.aero
    machs = np.asarray(at.g.mach, dtype=float)
    fig = plt.figure(figsize=(9.0, 6.4))
    _sans_moteur(fig)
    grille = fig.add_gridspec(2, 1, height_ratios=[1.0, 1.9], hspace=0.32, left=0.08, right=0.97, top=0.86,
                              bottom=0.04)
    ax = fig.add_subplot(grille[0])

    # les couleurs des bandes de domaine (plot_domains) : la valeur n prend la n-ième couleur
    teinte = at.domaines.teintes()
    gris = "#D5D8DC"
    bords = np.concatenate([[machs[0]], (machs[1:] + machs[:-1]) / 2, [machs[-1]]])
    for j, c in enumerate(at.confs):
        lu = at.aero.calculer(aero.plan(at.base(c), mach=machs))
        for k, (i, dans) in enumerate(zip(lu["idomai"], lu["dans_domaine"])):
            ax.broken_barh([(bords[k], bords[k + 1] - bords[k])], (j - 0.32, 0.64), facecolors=teinte.get(int(i), "0.6") if dans else gris,
                           edgecolors="none", alpha=0.85 if dans else 1.0, hatch=None if dans else "////")
    ax.set_yticks(range(len(at.confs)), [c.libelle for c in at.confs])
    ax.set_ylim(-0.6, len(at.confs) - 0.4)
    ax.invert_yaxis()
    ax.set_xlim(bords[0], bords[-1])
    ax.set_xlabel(r"Nombre de Mach, $M$ (-)")
    for m in at.g.mach_polaires:
        ax.axvline(m, color="0.25", lw=0.5, ls=(0, (2, 2)), zorder=3)
    poignees = [Patch(facecolor=teinte[n], label=aero.domaines[n]) for n in sorted(aero.domaines)]
    if aero.hors_domaine:
        poignees.append(Patch(facecolor=gris, hatch="////",
                              label=f"hors domaine (idomai = {', '.join(map(str, aero.hors_domaine))})"))
    ax.legend(handles=poignees, loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=len(poignees), fontsize=7.5,
              frameon=False)
    ax.minorticks_on()
    ax.tick_params(axis="y", which="minor", left=False)
    fig.text(0.5, 0.985, "Domaine du modèle — idomai le long du Mach", ha="center", va="top", fontsize=11,
             fontweight="bold", fontfamily="TeX Gyre Heros")
    fig.text(0.5, 0.95, "α = β = 0, braquages nuls, CDG et propulsion de chaque configuration · "
             "pointillés : Mach des polaires", ha="center", va="top", fontsize=8.5, color="0.45",
             fontfamily="TeX Gyre Heros")
    # les bornes des paramètres standard
    bas = fig.add_subplot(grille[1])
    bas.set_axis_off()
    lignes = []
    for court, nom in NOMS.items():
        lo, hi = aero.bornes[court]
        lignes.append((nom, "—" if lo is None else en.nombre(lo), "—" if hi is None else en.nombre(hi),
                       "ignoré par ce code" if nom in aero.source.ignores else "", ENTREES[nom]))
    entetes = ("Paramètre", "min", "max", "", "Sens")
    colonnes = (0.0, 0.17, 0.27, 0.37, 0.52)
    n = len(lignes) + 1
    pas = 1.0 / n
    for k, x in enumerate(colonnes):
        bas.text(x, 1.0, entetes[k], transform=bas.transAxes, fontsize=8.5, color=BLEU_TITRE, va="top",
                 fontfamily="TeX Gyre Heros")
    for i, ligne in enumerate(lignes):
        y = 1.0 - (i + 1) * pas
        if i % 2 == 0:
            from matplotlib.patches import Rectangle

            bas.add_patch(Rectangle((-0.01, y - pas * 0.85), 1.02, pas, transform=bas.transAxes,
                                    facecolor="#F2F4F7", edgecolor="none", zorder=0))
        for k, x in enumerate(colonnes):
            texte = ligne[k] if k < 4 else _court(ligne[4])
            bas.text(x, y, texte, transform=bas.transAxes, fontsize=7.6, va="top",
                     color="0.55" if ligne[3] else "black", family="monospace" if k == 0 else None)
    return fig


def _court(texte: str, n: int = 70) -> str:
    return texte if len(texte) <= n else texte[: n - 1] + "…"


# -- diagramme de stabilité -------------------------------------------------------------


def diagramme_stabilite(at: Any) -> Any:
    import cfd_plot as cp
    import matplotlib.pyplot as plt
    from matplotlib.patches import ConnectionPatch, Rectangle

    _style()
    der = {c.nom: at.derivees(c) for c in at.confs}
    d0 = der[at.confs[0].nom]
    route = at.t.montre("x_foyer_route")  # sans force latérale ni lacet (3DOF…), pas de foyer de route
    x_f = d0["x_foyer"].to_numpy()
    x_fb = d0["x_foyer_route"].to_numpy() if route else np.array([])
    xs = np.concatenate([x_f[np.isfinite(x_f)], x_fb[np.isfinite(x_fb)], [c.xg for c in at.confs]])
    lo, hi = float(xs.min()), float(xs.max())
    marge = 0.25 * (hi - lo) + 0.05
    lo, hi = lo - marge, hi + marge
    avec_sil = at.sil is not None
    fig = plt.figure(figsize=(9.0, 7.2 if avec_sil else 5.6))
    _sans_moteur(fig)
    if avec_sil:
        grille = fig.add_gridspec(2, 1, height_ratios=[1.0, 2.4], hspace=0.12, left=0.10, right=0.80, top=0.90,
                                  bottom=0.09)
        haut = fig.add_subplot(grille[0])
        sh.dessiner(haut, at.sil, etiquettes=False, taille_symbole=0.4 * at.sil.diametre,
                    cdg=[(c.xg, "") for c in at.confs], foyers=[(float(np.nanmedian(x_f)), "", sh.COULEUR_FOYER)])
        h = max(abs(at.sil.z_min), abs(at.sil.z_max))
        cadre = Rectangle((lo, -h * 1.2), hi - lo, 2.4 * h, facecolor="none", edgecolor="0.3", lw=0.8,
                          ls=(0, (3, 2)), zorder=7)
        haut.add_patch(cadre)
        ax = fig.add_subplot(grille[1])
    else:
        # sans CAO : même raison, la grille porte les marges (subplots_adjust est sans effet ici)
        ax = fig.add_subplot(fig.add_gridspec(1, 1, left=0.10, right=0.80, top=0.86, bottom=0.11)[0])
    machs = d0["mach"].to_numpy()
    ax.plot(x_f, machs, color=sh.COULEUR_FOYER, lw=1.6, label=r"Foyer en tangage $x_F$", zorder=4)
    if route:
        ax.plot(x_fb, machs, color=sh.COULEUR_FOYER_ROUTE, lw=1.2, ls=(0, (5, 2)),
                label=r"Foyer de route $x_{F\beta}$", zorder=4)
    for i, c in enumerate(at.confs):
        couleur = sp.COULEURS[i % 6]
        ax.axvline(c.xg, color=couleur, lw=1.3, ls=sp.TRAITS[i % 6], zorder=3, label=f"CDG {c.libelle.lower()}")
        ax.fill_betweenx(machs, x_f, c.xg, where=c.xg > x_f, color=couleur, alpha=0.08, lw=0, zorder=1)
        # la marge, cotée au Mach le plus bas du domaine
        d = der[c.nom]
        dom = d[d["dans_domaine"]]
        if not dom.empty:
            # une configuration par hauteur : les flèches ne se recouvrent pas
            m = float(dom["mach"].iloc[min(len(dom) - 1, (len(dom) * (1 + 3 * i)) // (3 * len(at.confs) + 1))])
            xf = float(np.interp(m, d["mach"], d["x_foyer"]))
            ax.annotate("", xy=(xf, m), xytext=(c.xg, m),
                        arrowprops={"arrowstyle": "<->", "color": couleur, "lw": 0.8, "shrinkA": 0, "shrinkB": 0})
            mg = float(np.interp(m, d["mach"], d["marge"]))
            ax.text((xf + c.xg) / 2, m, f"{en.nombre(mg)} cal", ha="center", va="bottom", fontsize=7.5,
                    color=couleur, bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.6, "alpha": 0.85})
    ax.set_xlim(hi, lo)  # nez à gauche, comme la silhouette
    ax.set_ylim(machs.min(), machs.max())
    ax.set_xlabel(r"Position depuis le nez, $x$ (m)")
    ax.set_ylabel(r"Nombre de Mach, $M$ (-)")
    ax.minorticks_on()
    ax.grid(True, which="major", color="0.85", lw=0.5)
    ax.grid(True, which="minor", color="0.93", lw=0.4, ls=(0, (1, 2)))
    cp.make_legend(ax, loc="upper left", bbox_to_anchor=(1.02, 1.0), fontsize=8)
    if avec_sil:
        for x in (lo, hi):
            fig.add_artist(ConnectionPatch(xyA=(x, -h * 1.2), coordsA=haut.transData, xyB=(x, 1.0),
                                           coordsB=ax.get_xaxis_transform(), color="0.4", lw=0.6, ls=(0, (3, 2))))
    fig.text(0.5, 0.985, "Diagramme de stabilité — foyer et CDG le long du corps", ha="center", va="top",
             fontsize=11, fontweight="bold", fontfamily="TeX Gyre Heros")
    fig.text(0.5, 0.95, "Stable tant que le CDG est devant le foyer (vers le nez, à gauche) · zone teintée : marge "
             "statique", ha="center", va="top", fontsize=8.5, color="0.45", fontfamily="TeX Gyre Heros")
    return fig


# -- lieu des pôles ------------------------------------------------------------------------


def lieu_des_poles(at: Any, modes: dict[str, Any], oscillations: tuple[str, ...] = ("tangage", "lacet")) -> Any:
    import cfd_plot as cp
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from matplotlib.lines import Line2D

    _style()
    noms = list(modes)
    # marges dans la grille : le moteur de mise en page neutralisé (``_sans_moteur``) laisse une
    # PlaceHolderLayoutEngine qui rend ``subplots_adjust`` sans effet
    fig, axes = plt.subplots(1, len(noms), figsize=(5.2 * len(noms) + 0.8, 5.0), squeeze=False,
                             gridspec_kw={"top": 0.84, "bottom": 0.2, "left": 0.08, "right": 0.88, "wspace": 0.28})
    _sans_moteur(fig)
    axes = axes[0]
    tous = np.concatenate([np.concatenate([t[f"{m}_pole{k}"].to_numpy() for m in oscillations for k in (1, 2)])
                           for t in modes.values()])
    tous = tous[np.isfinite(tous)]
    re_min, im_max = float(min(tous.real.min(), 0.0)), float(np.abs(tous.imag).max())
    norme = Normalize(float(at.g.mach.min()), float(at.g.mach.max()))
    cmap = plt.get_cmap("viridis")
    altitudes = sorted({float(a) for t in modes.values() for a in t["altitude"]})
    extremes = [altitudes[0], altitudes[-1]] if len(altitudes) > 1 else altitudes
    for ax, nom in zip(axes, noms):
        t = modes[nom]
        for mode, marqueur in (("tangage", "o"), ("lacet", "^")):
            if mode not in oscillations:
                continue
            for alt in extremes:
                s = t[t["altitude"] == alt].sort_values("mach")
                plein = alt == extremes[0]
                for k in (1, 2):
                    p = s[f"{mode}_pole{k}"].to_numpy()
                    ax.plot(p.real, p.imag, color="0.75", lw=0.6, zorder=1)
                    if plein:
                        ax.scatter(p.real, p.imag, c=s["mach"], cmap=cmap, norm=norme, marker=marqueur, s=16,
                                   linewidths=0.8, edgecolors="face", zorder=3)
                    else:
                        ax.scatter(p.real, p.imag, marker=marqueur, s=16, linewidths=0.8, facecolors="none",
                                   edgecolors=cmap(norme(s["mach"].to_numpy())), zorder=3)
        ax.axvspan(0, abs(re_min) * 0.15 + 0.1, color="#F5B7B1", alpha=0.35, lw=0, zorder=0)
        ax.axvline(0, color="0.3", lw=0.7)
        ax.axhline(0, color="0.3", lw=0.5)
        r = max(abs(re_min), im_max) * 1.08
        for zeta in (0.05, 0.1, 0.2, 0.4):
            angle = np.arccos(zeta)
            ax.plot([0, -r * np.cos(angle)], [0, r * np.sin(angle)], color="0.65", lw=0.5, ls=(0, (2, 2)), zorder=0.5)
            ax.plot([0, -r * np.cos(angle)], [0, -r * np.sin(angle)], color="0.65", lw=0.5, ls=(0, (2, 2)), zorder=0.5)
            # étiquette sur le rayon, juste avant qu'il sorte du cadre (bord gauche ou haut)
            sortie = min(abs(re_min * 1.08) / np.cos(angle), im_max * 1.08 / np.sin(angle))
            ax.text(-0.86 * sortie * np.cos(angle), 0.86 * sortie * np.sin(angle), f"ζ = {en.nombre(zeta)}",
                    fontsize=6.5, color="0.4", ha="center", va="center", clip_on=True, zorder=2,
                    bbox={"boxstyle": "round,pad=0.15", "facecolor": "white", "edgecolor": "none", "alpha": 0.85})
        ax.set_xlim(re_min * 1.08, abs(re_min) * 0.15 + 0.1)
        ax.set_ylim(-im_max * 1.08, im_max * 1.08)
        ax.set_xlabel(r"Partie réelle (1/s)")
        ax.set_ylabel(r"Partie imaginaire (rad/s)")
        ax.text(0.98, 0.02, "instable", transform=ax.transAxes, ha="right", va="bottom", fontsize=7,
                color="#922B21", rotation=90)
        c = at.v.configurations[nom]
        cp.set_title(ax, c.libelle, fontsize=9, color="0.3")
        ax.minorticks_on()
    barre = fig.colorbar(plt.cm.ScalarMappable(norm=norme, cmap=cmap), ax=list(axes), fraction=0.035, pad=0.02)
    barre.set_label(r"Nombre de Mach, $M$ (-)")
    poignees = [Line2D([], [], marker="o", ls="", color="0.3", label="oscillation d'incidence"),
                Line2D([], [], marker="^", ls="", color="0.3", label="oscillation de lacet"),
                Line2D([], [], marker="o", ls="", color="0.3", label=f"Z = {en.nombre(extremes[0])} m (marqueur plein)")]
    if len(extremes) > 1:
        poignees.append(Line2D([], [], marker="o", ls="", markerfacecolor="none", color="0.3",
                               label=f"Z = {en.nombre(extremes[-1])} m (marqueur creux)"))
    fig.legend(handles=poignees, loc="lower center", ncol=len(poignees), fontsize=7.5, frameon=False,
               bbox_to_anchor=(0.45, 0.0))
    fig.text(0.47, 0.975, "Lieu des pôles — oscillations d'incidence et de lacet", ha="center", va="top",
             fontsize=11, fontweight="bold", fontfamily="TeX Gyre Heros")
    fig.text(0.47, 0.93, "Couleur : Mach · rayons : amortissement réduit ζ constant · rotation de roulis découplée",
             ha="center", va="top", fontsize=8.5, color="0.45", fontfamily="TeX Gyre Heros")
    return fig


# -- contrôle de l'équilibrage -------------------------------------------------------------


def _couleurs_braquage(niveaux: list[float], palette: str) -> list[Any]:
    """Une teinte par braquage : la palette des courbes de vehicule.yaml, sinon un dégradé divergent (0 au milieu)."""
    from matplotlib import colormaps

    from cfd_validation.report.palettes import couleurs_courbes

    couleurs = couleurs_courbes(palette, niveaux)
    if couleurs is not None:
        return list(couleurs)
    m = max((abs(v) for v in niveaux), default=1.0) or 1.0
    carte = colormaps["coolwarm"]
    return [carte(0.5 + 0.45 * v / m) if v else "0.15" for v in niveaux]


def controle_equilibre(polaires: Any, eq: Any, croisements: Any, *, titre: str, sous_titre: str, butee: float | None,
                       palette: str = "auto") -> Any:
    """Trois panneaux sur le même axe d'incidence, pour **voir** que l'équilibrage a raison.

    1. Cm(α) à chaque braquage δm : chaque passage par Cm = 0 est marqué (un rond) ; plusieurs passages d'une même
       courbe = plusieurs incidences d'équilibre à ce braquage.
    2. CN(α) aux mêmes braquages, et CN_eq(α) (trait noir épais) : les ronds, CN au passage, tombent sur lui.
    3. δm_eq(α) (trait noir épais), les braquages tracés en traits fins de leur couleur, les butées hachurées : les
       ronds, (α du passage, δm de la courbe), tombent sur lui.

    Un trait vertical fin par passage, sur les trois panneaux (``cfd_plot.add_reference_lines``) : il relie le zéro
    de Cm, CN au même α et le braquage lu. Les incidences où l'équilibrage n'a rien trouvé sont grisées.
    ``polaires`` : alpha, dm, Cm, CN à un Mach ; ``eq`` : alpha, dm_eq, CN_eq, Equilibre au même Mach ;
    ``croisements`` : ``equilibre.croisements`` de ces polaires.
    """
    import cfd_plot as cp
    import matplotlib.pyplot as plt

    _style()
    # l'axe des incidences est celui de l'équilibrage : un passage hors de sa grille n'aurait rien à rejoindre
    a0, a1 = float(eq["alpha"].min()), float(eq["alpha"].max())
    polaires = polaires[(polaires["alpha"] >= a0 - 1e-9) & (polaires["alpha"] <= a1 + 1e-9)]
    croisements = croisements[(croisements["alpha"] >= a0 - 1e-9) & (croisements["alpha"] <= a1 + 1e-9)]
    niveaux = sorted(float(v) for v in polaires["dm"].unique())
    couleurs = dict(zip(niveaux, _couleurs_braquage(niveaux, palette)))
    fig = plt.figure(figsize=(8.0, 9.6))
    _sans_moteur(fig)
    grille = fig.add_gridspec(3, 1, left=0.11, right=0.80, top=0.90, bottom=0.07, hspace=0.10, height_ratios=[1.0, 1.0, 1.1])
    axes = [fig.add_subplot(grille[0])]
    axes += [fig.add_subplot(grille[k], sharex=axes[0]) for k in (1, 2)]
    ax_cm, ax_cn, ax_dm = axes
    for v in niveaux:
        t = polaires[polaires["dm"] == v].sort_values("alpha")
        nom = rf"$\delta_m$ = {en.nombre(v)}°"
        ax_cm.plot(t["alpha"], t["Cm"], color=couleurs[v], lw=1.1, label=nom, zorder=3)
        ax_cn.plot(t["alpha"], t["CN"], color=couleurs[v], lw=1.1, zorder=3)
        ax_dm.axhline(v, color=couleurs[v], lw=0.6, ls=(0, (4, 2)), zorder=1.5)
    ax_cm.axhline(0.0, color="0.2", lw=0.8, zorder=2)
    e = eq.sort_values("alpha")
    tenu = e["Equilibre"] == "OUI"
    cn_eq = e["CN_eq"].where(tenu)
    dm_eq = e["dm_eq"].where(tenu)
    ax_cn.plot(e["alpha"], cn_eq, color="black", lw=2.4, label=r"$C_{N,eq}$", zorder=4)
    ax_dm.plot(e["alpha"], dm_eq, color="black", lw=2.4, label=r"$\delta_{m,eq}$", zorder=4)
    # les incidences sans équilibre, grisées sur les trois panneaux
    a = e["alpha"].to_numpy(dtype=float)
    refus = ~tenu.to_numpy()
    for i in range(len(a)):
        if refus[i]:
            g0 = (a[i - 1] + a[i]) / 2 if i > 0 else a[i]
            g1 = (a[i] + a[i + 1]) / 2 if i + 1 < len(a) else a[i]
            for ax in axes:
                ax.axvspan(g0, g1, color="0.88", lw=0, zorder=0.5)
    for _, k in croisements.iterrows():
        c = couleurs.get(float(k["dm"]), "0.3")
        cp.add_reference_lines(ax_cm, vlines=[k["alpha"]], color=c, linewidth=0.5, linestyle=(0, (1, 2)), zorder=1)
        cp.add_reference_lines(ax_cn, vlines=[k["alpha"]], color=c, linewidth=0.5, linestyle=(0, (1, 2)), zorder=1)
        cp.add_reference_lines(ax_dm, vlines=[k["alpha"]], color=c, linewidth=0.5, linestyle=(0, (1, 2)), zorder=1)
        rond = {"marker": "o", "ms": 5.5, "mfc": c, "mec": "white", "mew": 0.8, "ls": "none", "zorder": 6}
        ax_cm.plot([k["alpha"]], [0.0], **rond)
        if np.isfinite(k.get("CN", np.nan)):
            ax_cn.plot([k["alpha"]], [k["CN"]], **rond)
        ax_dm.plot([k["alpha"]], [k["dm"]], **rond)
    if butee:
        bas, haut = ax_dm.get_ylim()
        lim = max(abs(bas), abs(haut), 1.15 * butee)
        ax_dm.set_ylim(-lim, lim)
        for signe in (-1.0, 1.0):
            ax_dm.axhspan(signe * butee, signe * lim, facecolor="none", edgecolor="0.6", hatch="////", lw=0, zorder=0.6)
            ax_dm.axhline(signe * butee, color="0.3", lw=0.8, zorder=2)
        ax_dm.text(0.995, (butee + lim) / 2, "au-delà de la butée", transform=ax_dm.get_yaxis_transform(), ha="right",
                   va="center", fontsize=7, color="0.35", bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.8})
    for ax, etiquette in ((ax_cm, r"Moment de tangage, $C_m$ (-)"), (ax_cn, r"Force normale, $C_N$ (-)"),
                          (ax_dm, r"Braquage d'équilibre, $\delta_{m,eq}$ (°)")):
        en.grille(ax)
        ax.set_ylabel(etiquette, fontsize=9)
    for ax in axes[:2]:
        ax.tick_params(labelbottom=False)
    ax_dm.set_xlabel(r"Incidence, $\alpha$ (°)")
    ax_cm.set_xlim(a0, a1)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    poignees: list[Any] = [Line2D([], [], color=couleurs[v], lw=1.4) for v in niveaux]
    textes = [rf"$\delta_m$ = {en.nombre(v)}°" for v in niveaux]
    poignees += [Line2D([], [], color="black", lw=2.4), Line2D([], [], ls="none", marker="o", ms=5.5, mfc="0.4", mec="white"),
                 Patch(facecolor="0.88", edgecolor="none")]
    textes += ["équilibre calculé", r"passage par $C_m$ = 0", "sans équilibre"]
    fig.legend(poignees, textes, loc="upper left", bbox_to_anchor=(0.815, 0.90), fontsize=7.5, frameon=False)
    _entete(fig, titre, sous_titre)
    return fig
