"""Toutes les familles de figures de la carte d'identité, section par section.

Chaque section calcule ses tables (``carac.equilibre``, ``carac.stabilite``…) puis les
confie à **cfd-plot** : ``batch_plot`` pour les courbes (une source par configuration
de masse, un dossier par point de vol, une planche superposée en plus),
``batch_carto`` pour les cartes (un panneau par configuration, même échelle de
couleurs, cases non équilibrables hachurées). Les crochets de ``carac.habillage``
ajoutent les domaines, les butées, la silhouette… Les deux seules figures dessinées à
la main sont la carte d'identité et le diagramme de stabilité : elles n'ont pas
d'équivalent dans batch_plot.

Une section dont une donnée manque (inerties, propulsion, CAO…) est sautée ou réduite,
avec un avertissement : le script va toujours au bout.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

from . import dynamique as dy
from . import entete as en
from . import equilibre as eqm
from . import habillage as hb
from . import performances as pf
from . import site
from . import specs as sp
from . import stabilite as st

#: Sections, dans l'ordre du rapport : (dossier, titre, légende de la page de garde).
SECTIONS = (
    ("A_IDENTITE", "Identité", "Carte d'identité, domaine du modèle"),
    ("B_POLAIRES", "Coefficients aérodynamiques",
     "Tous les coefficients (statiques, amortissements) en incidence, en dérapage et en Mach ; cartes Mach × α"),
    ("C_GOUVERNES", "Gouvernes", "Efficacité des braquages en tangage et en lacet"),
    ("D_STABILITE", "Stabilité statique", "Gradients, foyer, marges, centre de poussée"),
    ("E_EQUILIBRE", "Équilibrage", "Braquage, incidence, traînée, finesse et facteur de charge à l'équilibre"),
    ("F_MANOEUVRABILITE", "Manœuvrabilité", "Facteur de charge maximal équilibré, vol en palier"),
    ("G_DYNAMIQUE", "Stabilité dynamique", "Oscillations d'incidence et de lacet, roulis, lieu des pôles"),
    ("H_PERFORMANCES", "Performances", "Traînée, excès de poussée, finesse max, Breguet, planée"),
    ("I_DISPERSIONS", "Dispersions", "Polaires dispersées (i_disp = 1)"),
)

#: Notes du sous-titre, par grandeur : ce qu'il faut savoir pour lire la courbe.
NOTES = (
    ("Cm", "moments au CDG de chaque configuration"),
    ("Cn", "moments au CDG de chaque configuration"),
    ("Cl", "moments au CDG de chaque configuration"),
    ("Clp", "par vitesse réduite P·L/2V (rad)"),
    ("CYr", "par vitesse réduite R·L/2V (rad)"),
    ("Cmq", "par vitesse réduite Q·L/2V (rad), au CDG"),
    ("CNq", "par vitesse réduite Q·L/2V (rad)"),
    ("Cnr", "par vitesse réduite R·L/2V (rad), au CDG"),
    ("Cmap", "par (dα/dt)·L/2V (rad), au CDG"),
    ("Cnbp", "par (dβ/dt)·L/2V (rad), au CDG"),
    ("dCm_dm", "ΔCm = Cm(δm) − Cm(0), au CDG"),
    ("Cma", "au CDG"),
    ("Cnb", "au CDG"),
    ("marge", "positive : stable"),
    ("marge_route", "positive : stable"),
    ("x_foyer", "x depuis le nez, vers l'avant"),
    ("x_cp", "x depuis le nez, vers l'avant"),
    ("nz_eq", "nz = q·S·CN_eq / (m·g0)"),
    ("nz_eq_max", "dans la butée en tangage et le domaine du modèle"),
    ("dm_eq", "Cm(α, δm_eq) = 0 au CDG"),
    ("exces", "poussée constante, α = 0"),
    ("portee_breguet_km", "R = V·Isp·f·ln(m0/m1), en palier"),
    ("distance_planee_km", "d = Z·f_max"),
)


@dataclass
class Bilan:
    """Ce qu'une section a produit : fichiers, pages du rapport, chiffres clés."""

    fichiers: list[Path] = field(default_factory=list)
    pages: list[Path] = field(default_factory=list)
    chiffres: list[tuple[str, str]] = field(default_factory=list)

    def chiffre(self, libelle: str, valeur: str) -> None:
        """Un chiffre clé, écrit à la française partout où il sera repris (virgule décimale)."""
        self.chiffres.append((_virgule(libelle), _virgule(valeur)))


def _zeros() -> Any:
    """Le trait à zéro des coefficients statiques signés (pas des amortissements : il écraserait leur échelle)."""
    return hb.Reperes(tuple((k, ((0.0, ""),)) for k in ("CN", "CY", "Cl", "Cm", "Cn")))


def _notes(cles: Sequence[str], texte: str) -> tuple[tuple[str, str], ...]:
    """``NOTES``, avec ``texte`` ajouté à la note de chacune des ``cles`` (après la sienne, s'il y en a une)."""
    notes = dict(NOTES)
    for cle in cles:
        notes[cle] = f"{notes[cle]} ; {texte}" if cle in notes else texte
    return tuple(notes.items())


def _virgule(texte: str) -> str:
    """« 0.56 à 0.58 » → « 0,56 à 0,58 » ; « 1.2e-05 » → « 1,2e−05 »."""
    texte = re.sub(r"(?<=\d)\.(?=\d)", ",", texte)
    return re.sub(r"(?<=\d)e-(?=\d)|(?<!\S)-(?=\d)", lambda m: m.group().replace("-", "−"), texte)


class Atelier:
    """Calcule et trace. ``v`` : le véhicule (``lire_vehicule``), ``aero`` : ``carac.aero.Aero``."""

    def __init__(self, v: Any, aero: Any, silhouette: Any, racine: Path, *, formats: Sequence[str] = ("svg", "png"),
                 n_jobs: int = -1, avertir: Callable[[str, str], None] | None = None, figures: bool = True) -> None:
        self.v, self.aero, self.sil, self.racine = v, aero, silhouette, Path(racine)
        self.g = v.grilles
        self.formats = tuple(dict.fromkeys((*formats, "png")))  # le PNG sert au rapport PDF et au contrôle
        self.n_jobs = (os.cpu_count() or 1) if n_jobs < 0 else max(1, n_jobs)
        self.avertir = avertir or (lambda s, m: None)
        #: ``False`` : tout est calculé et noté pour le site, aucune figure n'est tracée
        self.figures = figures
        self.site = site.Registre()
        self.confs = list(v.configurations.values())
        self.bilans: dict[str, Bilan] = {}
        self._cache: dict[str, Any] = {}
        #: tous les coefficients aéro du modèle (forme standard et ``coefficients_en_plus``)
        self.coefficients = sp.coefficients(aero.source.en_plus)
        machs = np.asarray(self.g.mach, dtype=float)
        self.domaines = hb.Domaines(tuple(machs), tuple(int(i) for i in aero.domaine_mach(machs)),
                                    tuple(sorted({0: "hors domaine", **aero.domaines}.items())))

    # -- outils ------------------------------------------------------------------

    def _dossier(self, section: str) -> Path:
        self.site.oublier(section)
        d = self.racine / section
        if not self.figures:
            return d
        if d.exists():
            if self.racine.resolve() not in d.resolve().parents:
                raise RuntimeError(f"{d} n'est pas sous {self.racine}")
            shutil.rmtree(d)
        d.mkdir(parents=True)
        return d

    def _bilan(self, section: str) -> Bilan:
        return self.bilans.setdefault(section, Bilan())

    def _sources(self, tables: dict[str, pd.DataFrame], confs: Sequence[Any] | None = None) -> dict[str, dict[str, Any]]:
        sources = {}
        for i, c in enumerate(self.confs):
            if c.nom not in tables or (confs is not None and c not in confs):
                continue
            sources[c.nom] = {"label": c.libelle, "df": tables[c.nom], "color": sp.COULEURS[i % 6],
                              "linestyle": sp.TRAITS[i % 6], "marker": "", "masse": f"{c.masse:g}",
                              "CDG": en.nombre(c.xg_mm)}
        return sources

    def _encart(self, y_keys: tuple[str, ...]) -> list[Any]:
        if self.sil is None:
            return []
        der = self.derivees(self.confs[0])
        return [hb.Encart(self.sil, tuple((c.xg, f"CDG {c.nom.lower()}") for c in self.confs),
                          tuple(zip(der["mach"], der["x_foyer"])), y_keys=y_keys)]

    def _courbes(self, section: str, sous: str, sources: dict[str, Any], y: dict[str, Any], x: dict[str, Any],
                 fp: dict[str, Any] | None = None, *, crochets: Sequence[Any] = (), superpose: str | None = None,
                 notes: tuple[tuple[str, str], ...] = NOTES, max_superpose: int = 6,
                 tirages: dict[str, pd.DataFrame] | None = None) -> list[Path]:
        """``batch_plot`` d'une famille ; la planche superposée (``superpose``) va au rapport.

        ``max_superpose`` : courbes par planche superposée au-delà desquelles elle est paginée ;
        ``tirages`` : les tables dispersées, pour le site (les figures les reçoivent par leur crochet).
        """
        if not sources:
            return []
        vides = self._vides(sources, y)
        famille = self.site.ajouter("courbes", section, sous, sources, y, x, fp, crochets=crochets, notes=notes,
                                    tirages=tirages, vides=vides)
        y = self._a_tracer(section, famille, y, vides)
        if not self.figures or not y:
            return []
        from cfd_plot import FoldSpec, batch_plot

        fold = None
        if superpose:
            fold = FoldSpec(kind="context", layout="overlay", over=(superpose,), folder="SUPERPOSITION",
                            max_panels=max_superpose)
        hooks = [*crochets, en.Entete(notes=notes, superpose=(superpose,) if superpose else ())]
        hooks = [h for h in hooks if not isinstance(h, hb.Encart)] + [h for h in hooks if isinstance(h, hb.Encart)]
        ecrits = batch_plot(configuration_dict=sources, y_axis_dict=y, sweep_dict=x,
                            flight_point_dict=fp if fp is not None else {},
                            output_base=self.racine / section / sous, style_profile="paper", formats=self.formats,
                            on_before_save=hooks, report=False, n_jobs=self.n_jobs, fold=fold)
        self.site.figures(famille, y, ecrits, fp, self.racine / section / sous)
        return self._enregistrer(section, ecrits, prefere="SUPERPOSITION" if superpose else None)

    def _cartes(self, section: str, sous: str, sources: dict[str, Any], y: dict[str, Any], x: dict[str, Any],
                paire: tuple[str, str], fp: dict[str, Any] | None = None, *, crochets: Sequence[Any] = (),
                delta: bool = False, manquant: str | None = None, non_equilibre: str | None = None,
                lignes_tous: int = 1, legende: str | None = None) -> list[Path]:
        """batch_carto avec niveaux ronds ; ``lignes_tous`` = une iso-ligne étiquetée toutes les n bandes."""
        if not sources:
            return []
        vides = self._vides(sources, y)
        famille = self.site.ajouter("carte", section, sous, sources, y, {paire[0]: x[paire[0]]}, fp,
                                    ordonnee=(paire[1], x[paire[1]]), crochets=crochets, manquant=manquant,
                                    non_equilibre=non_equilibre, vides=vides)
        y = self._a_tracer(section, famille, y, vides)
        if not self.figures or not y:
            return []
        from cfd_plot import batch_carto

        carto: dict[str, Any] = {"panel_title": "{label}", "max_cols": 2, "clabel_fmt": sp.etiquette,
                                 "suptitle": "{qoi_label} — carte {x} × {y}"}
        y = {cle: self._niveaux(spec, sources, lignes_tous) for cle, spec in y.items()}
        if delta and len(sources) == 2:
            delta = self._delta(y, sources, x, paire)
        legendes = []
        if manquant:
            # une bande étroite ne peut pas porter son nom : il n'y est écrit que si elle est large,
            # et le sous-titre le dit dans tous les cas
            carto["missing"] = {"message": manquant, "min_area": 0.3, "hatch": "..", "color": "0.45"}
            legendes.append(f"pointillés : {manquant}")
        if non_equilibre:
            # « HORS » (hors domaine du modèle) : valeur absente, pas « non équilibrable » — la case
            # reste vide et tombe dans la zone « manquant », sans voler la frontière
            carto["equilibre"] = {"message": non_equilibre, "min_area": 0.15, "ok_values": ("OUI", "HORS")}
            legendes.append(f"croisillons : {non_equilibre}")
        if legende:
            legendes.append(legende)
        if legendes:
            carto["subtitle"] = " · ".join(legendes)
        ecrits = batch_carto(configuration_dict=sources, y_axis_dict=y, sweep_dict=x,
                             flight_point_dict=fp if fp is not None else {}, output_base=self.racine / section / sous,
                             pairs=[paire], carto=carto, delta=delta if len(sources) == 2 else None,
                             style_profile="paper", formats=self.formats,
                             on_before_save=[*crochets, hb.SousTitreCarte()],
                             report=False, n_jobs=self.n_jobs)
        self.site.figures(famille, y, ecrits, fp, self.racine / section / sous)
        return self._enregistrer(section, ecrits)

    @staticmethod
    def _vides(sources: dict[str, Any], y: dict[str, Any]) -> dict[str, str]:
        """Les grandeurs sans rien à montrer : ``{clé: "identiquement nul" | "aucune valeur"}``.

        Un coefficient que le modèle rend à 0 (``CNq`` d'un code sans amortissement en force),
        ou nul par symétrie sur la famille (``CY`` en incidence pure) : sa figure serait une
        droite à zéro. Le site la garde, avec cette mention ; les figures la sautent, et le
        bilan de la section le dit.
        """
        doublons = sp.doublons_de_casse(y)
        if doublons:
            raise ValueError(f"noms de fichiers égaux à la casse près, un seul fichier sur Windows ou macOS : "
                             f"{', '.join(doublons)} — donner un « save » distinct (specs.Y)")
        vides = {}
        for cle, spec in y.items():
            morceaux = [s["df"][spec["col_name"]].to_numpy(dtype=float) for s in sources.values()
                        if spec["col_name"] in s["df"]]
            valeurs = np.concatenate(morceaux) if morceaux else np.array([])
            finies = valeurs[np.isfinite(valeurs)]
            if finies.size == 0:
                vides[cle] = "aucune valeur"
            elif not np.any(finies != 0.0):
                vides[cle] = "identiquement nul"
        return vides

    def _a_tracer(self, section: str, famille: dict[str, Any], y: dict[str, Any], vides: dict[str, str]) -> dict[str, Any]:
        """Les grandeurs de ``y`` qui ont une figure ; les autres sont nommées dans le bilan."""
        if vides:
            par_motif: dict[str, list[str]] = {}
            for cle, motif in vides.items():
                par_motif.setdefault(motif, []).append(cle)
            for motif, cles in par_motif.items():
                self._bilan(section).chiffre(f"{famille['titre']} : {motif}, sans figure", ", ".join(cles))
        return {cle: spec for cle, spec in y.items() if cle not in vides}

    @staticmethod
    def _valeurs(spec: dict[str, Any], sources: dict[str, Any]) -> np.ndarray:
        morceaux = []
        for s in sources.values():
            df = s["df"]
            if "Equilibre" in df:
                df = df[df["Equilibre"].astype(str).str.upper() == "OUI"]
            morceaux.append(df[spec["col_name"]].to_numpy(dtype=float))
        return np.concatenate(morceaux) if morceaux else np.array([])

    def _niveaux(self, spec: dict[str, Any], sources: dict[str, Any], lignes_tous: int = 1) -> dict[str, Any]:
        """Niveaux ronds, communs aux panneaux, calculés sur les cases tracées."""
        carte = dict(spec.get("CARTO", sp.CHAMP))
        valeurs = self._valeurs(spec, sources)
        finies = valeurs[np.isfinite(valeurs)]
        signe = carte.get("cmap") == sp.SIGNE["cmap"]
        if signe and finies.size and (finies.min() >= 0.0 or finies.max() <= 0.0):
            # une grandeur signée qui ne change pas de signe ici : l'échelle symétrique gaspillerait la
            # moitié des couleurs (excès de poussée partout positif) ; échelle de champ ordinaire
            carte["cmap"], signe = sp.CHAMP["cmap"], False
        remplissage, lignes = sp.niveaux(valeurs, symetrique=signe)
        lignes = lignes[::lignes_tous] if lignes_tous > 1 else lignes
        carte.update(levels=remplissage, line_levels=lignes)
        return {**spec, "CARTO": carte}

    def _delta(self, y: dict[str, Any], sources: dict[str, Any], x: dict[str, Any], paire: tuple[str, str]) -> Any:
        """Le panneau d'écart (2ᵉ − 1ʳᵉ configuration), sur une échelle symétrique ronde."""
        from cfd_plot import DeltaSpec

        (premier, second) = list(sources.values())
        ecarts = []
        for spec in y.values():
            cols = [x[paire[0]]["col_name"], x[paire[1]]["col_name"]]
            a = premier["df"].pivot_table(index=cols[1], columns=cols[0], values=spec["col_name"])
            b = second["df"].pivot_table(index=cols[1], columns=cols[0], values=spec["col_name"])
            ecarts.append((b - a).to_numpy(dtype=float).ravel())
        remplissage, lignes = sp.niveaux(np.concatenate(ecarts), symetrique=True)
        return DeltaSpec(levels=remplissage, line_levels=lignes, bound=max(abs(remplissage[0]), remplissage[-1]),
                         clabel_fmt=sp.etiquette, extend="neither")

    def _enregistrer(self, section: str, ecrits: Sequence[Path], prefere: str | None = None) -> list[Path]:
        bilan = self._bilan(section)
        ecrits = [Path(p) for p in ecrits]
        bilan.fichiers.extend(ecrits)
        png = sorted(p for p in ecrits if p.suffix == ".png")
        if prefere and any(prefere in p.parts for p in png):
            png = [p for p in png if prefere in p.parts]
        bilan.pages.extend(png)
        return ecrits

    def _sauver(self, section: str, dessin: Callable[[], Any], nom: str) -> list[Path]:
        """Une planche dessinée à la main : ``dessin()`` rend la figure, appelé seulement si on trace."""
        if not self.figures:
            return []
        import cfd_plot as cp
        import matplotlib.pyplot as plt

        fig = dessin()
        ecrits = cp.save_figure(fig, self.racine / section / nom, formats=self.formats, dpi=300)
        plt.close(fig)
        return self._enregistrer(section, ecrits)

    # -- tables partagées ----------------------------------------------------------

    def derivees(self, c: Any) -> pd.DataFrame:
        cle = f"der_{c.nom}"
        if cle not in self._cache:
            d = st.foyers(st.derivees(self.aero, self.aero.config(c), np.asarray(self.g.mach)), c.xg)
            d["Cmq_tot"] = d["Cmq"] + d["Cmap"]
            d["configuration"] = c.nom
            self._cache[cle] = d
        return cast(pd.DataFrame, self._cache[cle])

    def equilibre(self, c: Any) -> pd.DataFrame:
        cle = f"eq_{c.nom}"
        if cle not in self._cache:
            alphas = self.g.alpha[self.g.alpha >= 0.0]
            self._cache[cle] = eqm.equilibrer(self.aero, c, np.asarray(self.g.mach), alphas, self.g.braquage,
                                              self.v.butee_dm)
        return cast(pd.DataFrame, self._cache[cle])

    def q(self, carte: bool = False) -> pd.DataFrame:
        cle = "q_carte" if carte else "q"
        if cle not in self._cache:
            altitudes = self.g.altitude_carte if carte else np.asarray(self.g.altitudes)
            self._cache[cle] = eqm.pression_dynamique(self.aero, np.asarray(self.g.mach), np.asarray(altitudes))
        return cast(pd.DataFrame, self._cache[cle])

    def polaires_alpha(self) -> dict[str, pd.DataFrame]:
        if "pol_a" not in self._cache:
            tables = {}
            for c in self.confs:
                t = self.aero.calculer(self.aero.plan(self.aero.config(c), mach=self.g.mach_polaires,
                                                      alpha=self.g.alpha))
                t["x_cp"] = st.centre_de_poussee(t, c.xg, self.aero.l_ref)
                tables[c.nom] = t
            self._cache["pol_a"] = tables
        return cast("dict[str, pd.DataFrame]", self._cache["pol_a"])

    # -- A. identité -------------------------------------------------------------------

    def identite(self) -> Bilan:
        from .planches import carte_identite, domaine_modele

        s = "A_IDENTITE"
        self._dossier(s)
        self._sauver(s, lambda: carte_identite(self), "01_carte_identite")
        self._sauver(s, lambda: domaine_modele(self), "02_domaine_modele")
        return self._bilan(s)

    # -- B. polaires --------------------------------------------------------------------

    def polaires(self) -> Bilan:
        s = "B_POLAIRES"
        self._dossier(s)
        a, g = self.aero, self.g
        fp = {"mach": sp.FP_MACH}
        coeffs = self.coefficients
        zeros = _zeros()
        tables = self.polaires_alpha()
        self._courbes(s, "01_INCIDENCE", self._sources(tables), {**coeffs, **sp.AXES_AERO},
                      {"alpha": sp.ALPHA}, fp, superpose="mach", crochets=[zeros, *self._encart(("Cm",))],
                      notes=_notes(("CY", "Cl", "Cn"), "β = 0, braquages nuls"))
        beta = {c.nom: a.calculer(a.plan(a.config(c), mach=g.mach_polaires, alpha=g.alpha_derapage, beta=g.beta))
                for c in self.confs}
        self._courbes(s, "02_DERAPAGE", self._sources(beta), dict(coeffs), {"beta": sp.BETA},
                      {"mach": sp.FP_MACH, "alpha": sp.FP_ALPHA}, superpose="mach", crochets=[zeros])
        from cfd_plot import ZoomSpec

        ca0 = {c.nom: a.calculer(a.plan(a.config(c), mach=g.mach)) for c in self.confs}
        mach_zoom = {**sp.MACH, "zoom": ZoomSpec(xlim=(0.7, 1.3), name="TRANSSONIQUE", label="Zoom transsonique")}
        self._courbes(s, "03_MACH", self._sources(ca0), {"CA0": sp.CA0, **{k: v for k, v in coeffs.items() if k != "CA"}},
                      {"mach": mach_zoom}, crochets=[self.domaines, zeros],
                      notes=_notes(("CA0", *coeffs), "α = β = 0, braquages nuls ; propulsion de chaque configuration"))
        carte = {c.nom: a.calculer(a.plan(a.config(c), mach=g.mach, alpha=g.alpha)) for c in self.confs}
        self._cartes(s, "04_CARTES", self._sources(carte), dict(coeffs), {"mach": sp.MACH, "alpha": sp.ALPHA},
                     ("mach", "alpha"), delta=True)
        b = self._bilan(s)
        for c in self.confs:
            t = ca0[c.nom]
            for m in (0.5, 1.1, 2.0):
                if np.isclose(t["mach"], m).any():
                    b.chiffre(f"CA0 {c.nom} M {en.nombre(m)}", f"{t.loc[np.isclose(t['mach'], m), 'CA'].iloc[0]:.3f}")
        return b

    # -- C. gouvernes ------------------------------------------------------------------------

    def gouvernes(self) -> Bilan:
        s = "C_GOUVERNES"
        self._dossier(s)
        a, g = self.aero, self.g
        butee = self.v.butee_dm
        crochets_dm = [hb.Butees(butee, x_keys=("dm",))] if butee else []
        butee_dn = self.v.butees.get("dn")
        braquages_dm, braquages_dn = self._braquages(butee), self._braquages(butee_dn)
        dm = {}
        for c in self.confs:
            t = a.calculer(a.plan(a.config(c), mach=g.mach_polaires, alpha=[0.0, 5.0, 10.0], dm=braquages_dm))
            t["dCm_dm"] = t["Cm"] - t.groupby(["mach", "alpha"])["Cm"].transform(
                lambda serie, t=t: serie[t.loc[serie.index, "dm"] == 0.0].iloc[0])
            dm[c.nom] = t
        coeffs = self.coefficients
        zeros = _zeros()
        self._courbes(s, "01_TANGAGE", self._sources(dm), {**coeffs, "dCm_dm": sp.DCM_DM},
                      {"dm": sp.DM}, {"mach": sp.FP_MACH, "alpha": sp.FP_ALPHA}, superpose="alpha",
                      crochets=[*crochets_dm, zeros])
        dn = {c.nom: a.calculer(a.plan(a.config(c), mach=g.mach_polaires, alpha=5.0, beta=[0.0, 5.0], dn=braquages_dn))
              for c in self.confs}
        self._courbes(s, "02_LACET", self._sources(dn), dict(coeffs),
                      {"dn": sp.DN}, {"mach": sp.FP_MACH, "beta": sp.PDV(r"$\beta$", "BETA", "°")},
                      superpose="beta", notes=_notes(tuple(coeffs), "α = 5°"),
                      crochets=[*([hb.Butees(butee_dn, x_keys=("dn",))] if butee_dn else []), zeros])
        # polaires en incidence, une courbe par braquage en tangage (planche repliée par δm, une par Mach)
        niveaux = ([float(v) for v in braquages_dm] if g.braquages_extremes
                   else self._niveaux_braquage(g.braquage, butee))
        polaires = {c.nom: a.calculer(a.plan(a.config(c), mach=g.mach_polaires, alpha=g.alpha, dm=niveaux))
                    for c in self.confs}
        # seules les grandeurs que δm fait bouger : sinon les courbes se confondent et la planche trompe
        candidates = {**coeffs, "finesse": sp.FINESSE}
        sans_effet = [cle for cle in candidates if not self._depend_de(polaires, cle, "dm", ("mach", "alpha"))]
        tracees = {cle: spec for cle, spec in candidates.items() if cle not in sans_effet}
        if tracees:
            self._courbes(s, "03_POLAIRES_TANGAGE", self._sources(polaires), tracees, {"alpha": sp.ALPHA},
                          {"mach": sp.FP_MACH, "dm": sp.FP_DM}, superpose="dm", max_superpose=len(niveaux),
                          crochets=[hb.Reperes((("Cm", ((0.0, ""),)), ("CN", ((0.0, ""),)))),
                                    *self._encart(("Cm",))])
        carte = {}
        for c in self.confs:
            t = a.calculer(a.plan(a.config(c), mach=g.mach, dm=braquages_dm))
            t["dCm_dm"] = t["Cm"] - t.groupby("mach")["Cm"].transform(
                lambda serie, t=t: serie[t.loc[serie.index, "dm"] == 0.0].iloc[0])
            carte[c.nom] = t
        self._cartes(s, "04_CARTES", self._sources(carte), {"dCm_dm": sp.DCM_DM}, {"mach": sp.MACH, "dm": sp.DM},
                     ("mach", "dm"))
        # constat fonctionnel : le braquage en lacet agit-il sur le lacet ?
        t = dn[self.confs[0].nom]
        amplitude = float(t.groupby(["mach", "beta"])["Cn"].agg(lambda x: x.max() - x.min()).max())
        b = self._bilan(s)
        if sans_effet:
            b.chiffre("Sans effet de δm (polaires en α non tracées)", ", ".join(sans_effet))
        b.chiffre("Effet de δn sur Cn (max sur les balayages)", ("0 (aucun effet)" if amplitude == 0.0 else f"{amplitude:.2e}"))
        if amplitude < 1e-12:
            self.avertir("gouvernes", "δn n'a aucun effet sur Cn dans ce modèle (seulement sur Cm en incidence "
                                      "combinée) : à vérifier dans les tables")
        return b

    def _braquages(self, butee: float | None) -> np.ndarray:
        """Les braquages balayés en section C : la grille d'étude, ou min, nul et max en ``--rapide``.

        Min et max sont la butée déclarée (bornée à la grille d'étude), à défaut les bords de la grille.
        """
        grille = np.asarray(self.g.braquage, dtype=float)
        if not self.g.braquages_extremes:
            return grille
        bas, haut = float(grille.min()), float(grille.max())
        if butee:
            bas, haut = max(bas, -butee), min(haut, butee)
        return np.unique([bas, 0.0, haut])

    @staticmethod
    def _depend_de(tables: dict[str, Any], colonne: str, variable: str, autres: Sequence[str]) -> bool:
        """``colonne`` varie-t-elle avec ``variable``, les ``autres`` fixées, dans l'une des tables ?

        Seuil relatif 1e-12 de l'amplitude de la colonne : un zéro numérique n'est pas un effet.
        """
        for t in tables.values():
            valeurs = t[colonne].to_numpy(dtype=float)
            fini = valeurs[np.isfinite(valeurs)]
            if fini.size == 0:
                continue
            echelle = max(float(np.abs(fini).max()), 1e-300)
            ecart = t.groupby(list(autres))[colonne].agg(lambda x: np.nanmax(x) - np.nanmin(x)).max()
            if np.isfinite(ecart) and ecart > 1e-12 * echelle:
                return True
        return False

    @staticmethod
    def _niveaux_braquage(grille: np.ndarray, butee: float | None, pas: float = 5.0) -> list[float]:
        """Les braquages d'une planche repliée : les multiples de ``pas`` de la grille, dans la butée.

        Neuf courbes au plus restent lisibles ; la grille d'étude (pas de 1°) en ferait quarante et une.
        Le braquage nul est toujours dedans.
        """
        limite = butee if butee else float(np.max(np.abs(grille)))
        valeurs = [float(v) for v in grille if abs(v) <= limite + 1e-9 and np.isclose(v / pas, round(v / pas))]
        return sorted(set(valeurs) | {0.0})

    # -- D. stabilité statique ---------------------------------------------------------------

    def stabilite(self) -> Bilan:
        from .planches import diagramme_stabilite

        s = "D_STABILITE"
        self._dossier(s)
        der = {c.nom: self.derivees(c) for c in self.confs}
        sources = self._sources(der)
        ref0 = hb.Reperes(tuple((k, ((0.0, ""),)) for k in ("Cma", "marge", "Cnb", "marge_route", "Clb")))
        self._courbes(s, "01_TANGAGE", sources,
                      {"CNa": sp.CNA, "Cma": sp.CMA, "x_foyer": sp.X_FOYER, "marge": sp.MARGE,
                       "Cmdm": sp.CMDM, "CNdm": sp.CNDM, "Cmq": sp.CMQ},
                      {"mach": sp.MACH}, crochets=[self.domaines, ref0, *self._encart(("Cma", "x_foyer", "marge"))])
        self._courbes(s, "02_ROUTE", sources,
                      {"CYb": sp.CYB, "Cnb": sp.CNB, "marge_route": sp.MARGE_ROUTE, "Clb": sp.CLB,
                       "Cndn": sp.CNDN},
                      {"mach": sp.MACH}, crochets=[self.domaines, ref0])
        tables = {k: t[t["alpha"] >= 1.0] for k, t in self.polaires_alpha().items()}
        self._courbes(s, "03_CENTRE_DE_POUSSEE", self._sources(tables), {"x_cp": sp.XCP}, {"alpha": sp.ALPHA},
                      {"mach": sp.FP_MACH}, superpose="mach",
                      crochets=[hb.Reperes(tuple(("x_cp", ((c.xg, f"CDG {c.nom.lower()}"),)) for c in self.confs)),
                                *self._encart(("x_cp",))])
        self._sauver(s, lambda: diagramme_stabilite(self), "04_diagramme_stabilite")
        self.site.ajouter("diagramme", s, "04_DIAGRAMME", sources,
                          {k: sp.Y(k, k, k, "m") for k in ("x_g", "x_foyer", "x_foyer_route", "marge", "marge_route")},
                          {"mach": sp.MACH})
        b = self._bilan(s)
        for c in self.confs:
            d = der[c.nom]
            dom = d[d["idomai"] > 0]
            b.chiffre(f"Marge statique {c.nom} (cal)",
                               f"{dom['marge'].min():.2f} à {dom['marge'].max():.2f}")
            if (dom["marge"] <= 0).any():
                self.avertir("stabilite", f"{c.nom} : marge statique ≤ 0 à M = "
                                          f"{', '.join(en.nombre(m) for m in dom.loc[dom['marge'] <= 0, 'mach'])}")
        d0 = der[self.confs[0].nom]
        b.chiffre("Foyer x_F (m depuis le nez)", f"{d0['x_foyer'].min():.3f} à {d0['x_foyer'].max():.3f}")
        return b

    # -- E. équilibrage ----------------------------------------------------------------------

    def equilibrage(self) -> Bilan:
        s = "E_EQUILIBRE"
        self._dossier(s)
        butee = self.v.butee_dm
        if butee is None:
            self.avertir("gouvernes", "butée en tangage absente : équilibre sans limite de braquage")
        machs = np.asarray(self.g.mach_polaires)
        eq = {c.nom: self.equilibre(c) for c in self.confs}
        vs_alpha = {k: t[np.isin(t["mach"], machs)] for k, t in eq.items()}
        fp = {"mach": sp.FP_MACH}
        crochets_y = [hb.Butees(butee, y_keys=("dm_eq",))] if butee else []
        self._courbes(s, "01_EN_INCIDENCE", self._sources(vs_alpha),
                      {"dm_eq": sp.DM_EQ, "CN_eq": sp.CN_EQ, "Cz_eq": sp.CZ_EQ, "Cx_eq": sp.CX_EQ_Y,
                       "finesse_eq": sp.FINESSE_EQ},
                      {"alpha": sp.ALPHA_EQ_SWEEP}, fp, superpose="mach", crochets=crochets_y)
        ok = {k: t[t["Equilibre"] == "OUI"] for k, t in vs_alpha.items()}
        crochets_x = [hb.Butees(butee, x_keys=("dm_eq",))] if butee else []
        self._courbes(s, "02_EN_BRAQUAGE", self._sources(ok),
                      {"alpha_eq": sp.Y("alpha_eq", "Incidence d'équilibre", r"$\alpha_{eq}$", "°"),
                       "Cx_eq": sp.CX_EQ_Y, "finesse_eq": sp.FINESSE_EQ, "CN_eq": sp.CN_EQ},
                      {"dm_eq": sp.DM_EQ_X}, fp, superpose="mach", crochets=crochets_x)
        nz = {c.nom: eqm.facteur_de_charge(ok[c.nom], c, self.q(), self.aero.s_ref) for c in self.confs}
        fp_nz = {"mach": sp.FP_MACH, "altitude": sp.FP_ALTITUDE}
        reperes_nz = [hb.Reperes((("nz_eq", ((self.v.nz_max, "nz admissible"),)),))] if self.v.nz_max else []
        self._courbes(s, "03_FACTEUR_DE_CHARGE", self._sources(nz), {"nz_eq": sp.NZ_EQ}, {"dm_eq": sp.DM_EQ_X},
                      fp_nz, superpose="altitude", crochets=[*crochets_x, *reperes_nz])
        polaire = {k: t.sort_values("alpha") for k, t in ok.items()}
        self._courbes(s, "04_POLAIRE_EQUILIBREE", self._sources(polaire), {"Cz_eq": sp.CZ_EQ}, {"Cx_eq": sp.CX_EQ},
                      fp, superpose="mach", crochets=[hb.IsoFinesse("Cx_eq")])
        # la carte s'arrête deux pas d'α au-dessus du dernier équilibre : au-delà, rien que des croisillons,
        # qui écrasaient la zone utile au bas de la figure
        a_ok = max((float(t.loc[t["Equilibre"] == "OUI", "alpha"].max()) for t in eq.values()
                    if (t["Equilibre"] == "OUI").any()), default=np.inf)
        grille_a = np.sort(np.unique(np.concatenate([t["alpha"].to_numpy() for t in eq.values()])))
        a_fin = float(grille_a[min(int(np.searchsorted(grille_a, a_ok)) + 2, len(grille_a) - 1)])
        eq_carte = {k: t[t["alpha"] <= a_fin] for k, t in eq.items()}
        braq = np.asarray(self.g.braquage, dtype=float)
        crochets_carte = ([hb.IsoCarte(tuple(eq_carte.items()), "dm_eq", -butee, f"butée −{butee:g}°")]
                          if butee else [])
        self._cartes(s, "05_CARTES", self._sources(eq_carte), {"dm_eq": sp.DM_EQ},
                     {"mach": sp.MACH, "alpha": sp.ALPHA_EQ_SWEEP}, ("mach", "alpha"), crochets=crochets_carte,
                     non_equilibre=f"pas d'équilibre pour δm dans [{sp.etiquette(braq.min())}° ; "
                                   f"{sp.etiquette(braq.max())}°]", lignes_tous=2)
        gains = {c.nom: eqm.gains(eq[c.nom], c, self.q(), self.aero.s_ref) for c in self.confs}
        self._courbes(s, "06_GAINS", self._sources({k: t[t["altitude"] == t["altitude"].min()] for k, t in gains.items()}),
                      {"dalpha_ddm": sp.GAIN_ALPHA}, {"mach": sp.MACH}, crochets=[self.domaines])
        self._courbes(s, "06_GAINS", self._sources(gains), {"dnz_ddm": sp.GAIN_NZ}, {"mach": sp.MACH},
                      {"altitude": sp.FP_ALTITUDE}, superpose="altitude", crochets=[self.domaines])
        b = self._bilan(s)
        for c in self.confs:
            t = eq[c.nom]
            dans = t[t["dans_butee"] & (t["idomai"] > 0) & (t["alpha"] >= 0.0)]
            amax = []
            for _, groupe in dans.groupby("mach"):
                bord = eqm.a_la_butee(t[t["mach"] == groupe["mach"].iloc[0]], butee)
                amax.append(max(float(groupe["alpha"].max()), bord["alpha"] if bord else -np.inf))
            b.chiffre(f"α équilibré max dans la butée {c.nom}",
                      f"{min(amax):.1f}° à {max(amax):.1f}° selon le Mach" if amax else "—")
        return b

    # -- F. manœuvrabilité ---------------------------------------------------------------------

    def manoeuvrabilite(self) -> Bilan:
        s = "F_MANOEUVRABILITE"
        self._dossier(s)
        q_carte = self.q(carte=True)
        man = {c.nom: eqm.manoeuvrabilite(self.equilibre(c), c, q_carte, self.aero.s_ref, self.v.nz_max,
                                       self.v.butee_dm)
               for c in self.confs}
        cartes = man
        crochets = ([hb.IsoCarte(tuple(cartes.items()), "nz_eq_max", self.v.nz_max,
                                 f"nz admissible {en.nombre(self.v.nz_max)} g", sur_ligne=False)]
                    if self.v.nz_max else [])
        self._cartes(s, "01_CARTES_NZ_MAX", self._sources(cartes), {"nz_eq_max": sp.NZ_EQ_MAX},
                     {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"), crochets=crochets,
                     manquant="hors domaine du modèle", non_equilibre="non équilibrable",
                     legende=f"trait blanc : nz admissible {en.nombre(self.v.nz_max)} g" if self.v.nz_max else None)
        sol = {k: t[t["altitude"] == t["altitude"].min()] for k, t in man.items()}
        butee = self.v.butee_dm
        self._courbes(s, "02_LIMITES", self._sources(sol),
                      {"alpha_eq_max": sp.ALPHA_EQ_MAX,
                       "dm_eq_max": sp.Y("dm_eq_max", "Braquage au nz max", r"$\delta_{m,eq}$ au $n_{z,max}$", "°")},
                      {"mach": sp.MACH}, notes=(("alpha_eq_max", "limité par la butée ou le domaine du modèle"),),
                      crochets=[self.domaines, *([hb.Butees(butee, y_keys=("dm_eq_max",))] if butee else [])])
        par_alt = {c.nom: eqm.manoeuvrabilite(self.equilibre(c), c, self.q(), self.aero.s_ref, self.v.nz_max,
                                       self.v.butee_dm)
                   for c in self.confs}
        reperes = [hb.Reperes((("nz_eq_max", ((self.v.nz_max, "nz admissible"),)),))] if self.v.nz_max else []
        self._courbes(s, "03_NZ_MAX", self._sources(par_alt), {"nz_eq_max": sp.NZ_EQ_MAX}, {"mach": sp.MACH},
                      {"altitude": sp.FP_ALTITUDE}, superpose="altitude", crochets=[self.domaines, *reperes])
        pal = {c.nom: eqm.palier(self.equilibre(c), c, q_carte, self.aero.s_ref) for c in self.confs}
        self._cache["palier"] = pal
        pal_cartes = pal
        self._cartes(s, "04_PALIER", self._sources(pal_cartes), {"alpha_palier": sp.ALPHA_PALIER,
                                                                  "dm_palier": sp.DM_PALIER},
                     {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"),
                     manquant="hors domaine du modèle", non_equilibre="palier inatteignable")
        b = self._bilan(s)
        for c in self.confs:
            t = man[c.nom].dropna(subset=["nz_eq_max"])
            if t.empty:
                continue
            r = t.iloc[int(np.argmax(t["nz_eq_max"].to_numpy(dtype=float)))]
            b.chiffre(f"nz équilibré max {c.nom}",
                      f"{r['nz_eq_max']:.2f} g à M {en.nombre(r['mach'])}, Z = {en.nombre(r['altitude'])} m")
        return b

    # -- G. dynamique ------------------------------------------------------------------------

    def dynamique(self) -> Bilan:
        from .planches import lieu_des_poles

        s = "G_DYNAMIQUE"
        self._dossier(s)
        confs = [c for c in self.confs if c.inerties]
        for c in self.confs:
            if not c.inerties:
                self.avertir("dynamique", f"{c.nom} : inerties absentes, pas de stabilité dynamique")
        if not confs:
            return self._bilan(s)
        modes = {c.nom: dy.modes(self.derivees(c), self.q(), c, self.aero.s_ref) for c in confs}
        self._cache["modes"] = modes
        y = {"tangage_wn": sp.WN_T, "tangage_zeta": sp.ZETA_T, "tangage_periode": sp.PERIODE_T,
             "lacet_wn": sp.WN_L, "lacet_zeta": sp.ZETA_L, "roulis_tau": sp.TAU_R}
        self._courbes(s, "01_MODES", self._sources(modes, confs), y, {"mach": sp.MACH}, {"altitude": sp.FP_ALTITUDE},
                      superpose="altitude", crochets=[self.domaines])
        cartes = {c.nom: dy.modes(self.derivees(c), self.q(carte=True), c, self.aero.s_ref) for c in confs}
        self._cartes(s, "02_CARTES", self._sources(cartes, confs), {"tangage_wn": sp.WN_T, "tangage_zeta": sp.ZETA_T},
                     {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"))
        self._sauver(s, lambda: lieu_des_poles(self, modes), "03_lieu_des_poles")
        self.site.ajouter("poles", s, "03_POLES", self._sources({k: dy.poles(t) for k, t in modes.items()}, confs),
                          {c: sp.Y(c, c, c) for c in dy.COLONNES_POLES}, {"mach": sp.MACH}, {"altitude": sp.FP_ALTITUDE})
        b = self._bilan(s)
        for c in confs:
            t = modes[c.nom]
            b.chiffre(f"Oscillation d'incidence {c.nom}",
                               f"{t['tangage_frequence'].min():.2f} à {t['tangage_frequence'].max():.2f} Hz, "
                               f"ζ {t['tangage_zeta'].min():.3f} à {t['tangage_zeta'].max():.3f}")
            if (t["tangage_zeta"] < 0).any() or (t["lacet_zeta"] < 0).any():
                self.avertir("dynamique", f"{c.nom} : amortissement négatif (instabilité dynamique)")
        return b

    # -- H. performances ---------------------------------------------------------------------

    def performances(self) -> Bilan:
        s = "H_PERFORMANCES"
        self._dossier(s)
        b = self._bilan(s)
        prop = self.v.propulsion
        poussee = prop.poussee if prop is not None else None
        if poussee is None:
            self.avertir("propulsion", "poussée absente : pas d'excès de poussée")
        tr = {c.nom: pf.trainee(self.aero, c, np.asarray(self.g.mach), np.asarray(self.g.altitudes),
                                poussee if c.ipropu else None) for c in self.confs}
        reperes = ([hb.Reperes((("trainee", ((poussee, f"poussée {en.nombre(poussee)} N"),)),))]
                   if poussee is not None else [])
        self._courbes(s, "01_TRAINEE", self._sources(tr), {"trainee": sp.TRAINEE}, {"mach": sp.MACH},
                      {"altitude": sp.FP_ALTITUDE}, superpose="altitude", crochets=[self.domaines, *reperes])
        allumees = [c for c in self.confs if c.ipropu]
        if poussee is not None and allumees:
            ex = {c.nom: pf.trainee(self.aero, c, np.asarray(self.g.mach), self.g.altitude_carte, poussee)
                  for c in allumees}
            self._cartes(s, "02_EXCES_DE_POUSSEE", self._sources(ex, allumees), {"exces": sp.EXCES},
                         {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"),
                         crochets=[hb.IsoCarte(tuple(ex.items()), "exces", 0.0, "T = D")])
        fmax = {c.nom: pf.finesse_max(self.equilibre(c), self.v.butee_dm) for c in self.confs}
        self._courbes(s, "03_FINESSE_MAX", self._sources(fmax), {"finesse_max": sp.FMAX,
                                                                  "alpha_finesse_max": sp.ALPHA_FMAX},
                      {"mach": sp.MACH}, crochets=[self.domaines], notes=(("finesse_max", "équilibrée, dans la butée"),))
        lourd = max(self.confs, key=lambda c: c.masse)
        leger = min(self.confs, key=lambda c: c.masse)
        if prop is not None and prop.isp and lourd is not leger:
            dv = pf.delta_v(prop.isp, lourd.masse, leger.masse)
            b.chiffre("Δv idéal (Tsiolkovski)", f"{dv:.0f} m/s")
            pal = self._cache.get("palier", {}).get(lourd.nom)
            if pal is not None:
                br = pf.breguet(pal, prop.isp, lourd.masse, leger.masse)
                self._cartes(s, "04_BREGUET", self._sources({lourd.nom: br}, [lourd]), {"portee_breguet_km": sp.BREGUET},
                             {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"),
                             manquant="hors domaine du modèle", non_equilibre="palier inatteignable")
                if br["portee_breguet_km"].notna().any():
                    r = br.iloc[int(np.nanargmax(br["portee_breguet_km"].to_numpy(dtype=float)))]
                    b.chiffre("Portée de Breguet max", f"{r['portee_breguet_km']:.0f} km à "
                              f"M {en.nombre(r['mach'])}, Z = {en.nombre(r['altitude'])} m")
        elif prop is None or not prop.isp:
            self.avertir("propulsion", "Isp absente : pas de Δv ni de Breguet")
        plane = pf.planee(fmax[leger.nom], tuple(self.g.altitudes))
        self._courbes(s, "05_PLANEE", self._sources({leger.nom: plane}, [leger]), {"distance_planee_km": sp.PLANEE},
                      {"mach": sp.MACH}, {"altitude": sp.FP_ALTITUDE}, superpose="altitude", crochets=[self.domaines])
        return b

    # -- I. dispersions ----------------------------------------------------------------------

    def dispersions(self) -> Bilan:
        s = "I_DISPERSIONS"
        self._dossier(s)
        b = self._bilan(s)
        if self.aero.source.dispersee is None:
            self.avertir("dispersions", "le modèle ne se disperse pas (pas de lois, ou pas d'argument n_tirage) : section sautée")
            return b
        try:
            from cfd_dispersion.batch import hook_dispersion_tableau
        except ImportError:
            self.avertir("dispersions", "cfd-dispersion absent : section sautée")
            return b
        c = self.confs[0]
        a, g = self.aero, self.g
        machs = [m for m in g.mach_polaires if m in (0.8, 1.5)] or list(g.mach_polaires[:2])
        alphas = g.alpha[np.isclose(np.mod(g.alpha, 1.0), 0.0)]
        plan = a.plan(a.config(c), mach=machs, alpha=alphas)
        reference = a.calculer(plan)
        disperse = a.calculer(plan, g.n_tirage, graine=g.graine)
        hook = hook_dispersion_tableau(disperse, serie=c.libelle, absent="ignorer")
        sources = self._sources({c.nom: reference}, [c])
        self._courbes(s, "01_POLAIRES", sources, {"CA": sp.CA, "CN": sp.CN, "Cm": sp.CM}, {"alpha": sp.ALPHA},
                      {"mach": sp.FP_MACH}, crochets=[hook], tirages={c.nom: disperse},
                      notes=(*NOTES, ("CA", f"{g.n_tirage} tirages, graine {g.graine}")))
        b.chiffre("Dispersions", f"{g.n_tirage} tirages × {len(plan)} points, {c.nom}")
        return b
