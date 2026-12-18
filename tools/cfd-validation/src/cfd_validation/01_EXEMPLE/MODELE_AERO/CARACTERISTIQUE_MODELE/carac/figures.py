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
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

from . import dynamique as dy
from . import entete as en
from . import equilibre as eqm
from . import habillage as hb
from . import parametres as pm
from . import performances as pf
from . import site
from . import specs as sp
from . import stabilite as st
from .aero import NOMS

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
    ("J_POINTS_DE_VOL", "Points de vol", "Polaires, braquages et équilibre de chaque configuration à ses points de vol"),
)

#: Une courbe d'au plus ce nombre de points porte ses marqueurs (le rond blanc de cfd-plot) : on voit ce
#: qui est calculé. Au-delà, ils se touchent et cachent la courbe.
POINTS_MARQUES = 15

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
    ("marge", "pente à α = 0 ; positive : stable"),
    ("marge_locale", "MS(α) = −(∂Cm/∂α)/(∂CN/∂α), braquages maintenus ; positive : stable"),
    ("x_foyer_local", "foyer de la pente locale ; x depuis le nez, vers l'avant"),
    ("marge_eq", "pente au point équilibré, braquages maintenus ; positive : stable"),
    ("x_foyer_eq", "pente au point équilibré ; x depuis le nez, vers l'avant"),
    ("mdx_cp", "−(x_CP − x_G)/L_ref = −Cm/CN ; positif : effort appliqué derrière le CDG"),
    ("marge_route", "positive : stable"),
    ("x_foyer", "pente à α = 0 ; x depuis le nez, vers l'avant"),
    ("x_cp", "x depuis le nez, vers l'avant"),
    ("nz_eq", "nz = q·S·Cz_eq / (m·g0), portance (axes aérodynamiques)"),
    ("nz_eq_max", "nz = q·S·Cz_eq / (m·g0) ; dans la butée en tangage et le domaine du modèle"),
    ("Cz", "axes aérodynamiques : Cz = CN·cosα − CA·sinα"),
    ("Cx", "axes aérodynamiques : Cx = CA·cosα·cosβ − CY·sinβ + CN·sinα·cosβ"),
    ("Cy_aero", "axes aérodynamiques : CA·cosα·sinβ + CY·cosβ + CN·sinα·sinβ"),
    ("exces", "poussée constante, α = 0"),
    ("portee_breguet_km", "R = V·Isp·f·ln(m0/m1), en palier"),
    ("distance_planee_km", "d = Z·f_max"),
)


@dataclass
class Bilan:
    """Ce qu'une section a produit : fichiers, chiffres clés."""

    fichiers: list[Path] = field(default_factory=list)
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
        self.formats = tuple(dict.fromkeys(formats))
        self.n_jobs = (os.cpu_count() or 1) if n_jobs < 0 else max(1, n_jobs)
        self.avertir = avertir or (lambda s, m: None)
        #: ``False`` : tout est calculé et noté pour le site, aucune figure n'est tracée
        self.figures = figures
        self.site = site.Registre()
        #: reçoit ``figures(nombre, secondes)`` après chaque famille tracée (``carac.avancement.Suivi``)
        self.suivi: Any = None
        #: une répétition (``carac.avancement.repeter``) : les figures sont comptées, pas tracées
        self.repetition = False
        #: les arguments de chaque famille tracée : ``carac.comparaison`` réunit celles de plusieurs modèles
        self.traces: list[dict[str, Any]] = []
        #: dit en tête de chaque figure (la configuration d'une planche de comparaison) ; vide : rien
        self.contexte = ""
        self.confs = list(v.configurations.values())
        self.bilans: dict[str, Bilan] = {}
        self._cache: dict[str, Any] = {}
        #: les coupes de ``figures.coupes`` qui ont servi (les autres sont signalées à la fin)
        self._coupes_vues: dict[str, Any] = {}
        #: idem pour ``figures.isolignes`` et ``figures.echelles``
        self.isolignes_vues: set[str] = set()
        self.echelles_vues: set[str] = set()
        # toutes les plages d'un équilibre réduit à sa plage principale, par identité de la table gardée en cache :
        # pas dans ``DataFrame.attrs``, que pandas compare (et dont une table fait échouer ``concat``)
        self._plages_toutes: dict[int, tuple[pd.DataFrame, pd.DataFrame]] = {}
        #: tous les coefficients aéro du modèle (forme standard et ``coefficients_en_plus``)
        self.coefficients = sp.coefficients(aero.source.en_plus)
        self.t = v.trajectoire
        #: l'altitude des figures qui ne la balaient pas
        self.z = float(self.g.altitude_reference)
        self.bases = [self.base(c) for c in self.confs] or [{"altitude": self.z}]
        machs = np.asarray(self.g.mach, dtype=float)
        #: coefficients qui changent avec l'altitude ; vide : un équilibre par Mach sert à toutes les altitudes
        self.selon_z = aero.depend_de_l_altitude(machs, (*self.g.altitudes, float(self.g.altitude_carte[0]), float(self.g.altitude_carte[-1])),
                                                 self.bases)
        numeros = tuple(int(i) for i in aero.domaine_mach(machs, self.bases))
        hors = tuple(sorted({i for i in numeros if not aero.dans_domaine(np.array([i]))[0]} | set(aero.hors_domaine)))
        self.domaines = hb.Domaines(tuple(machs), numeros,
                                    tuple(sorted({**dict.fromkeys(hors, "hors domaine"), **aero.domaines}.items())), hors=hors)

    # -- outils ------------------------------------------------------------------

    def base(self, c: Any) -> dict[str, Any]:
        """Les entrées constantes d'une configuration : CDG, propulsion, PP1 à PP3, altitude de référence."""
        return {**self.aero.config(c), "altitude": self.z}

    def _noter(self, genre: str, section: str, sous: str, sources: dict[str, Any], y: dict[str, Any], x: dict[str, Any],
               fp: dict[str, Any] | None = None, *, crochets: Sequence[Any] = (), paire: tuple[str, str] | None = None,
               tirages: dict[str, pd.DataFrame] | None = None, options: dict[str, Any] | None = None) -> None:
        self.traces.append({"genre": genre, "section": section, "sous": sous, "sources": sources, "y": y, "x": x, "fp": fp,
                            "crochets": list(crochets), "paire": paire, "tirages": tirages, "options": options or {}})

    def _seule(self, genre: str, section: str, sous: str, sources: dict[str, Any], y: dict[str, Any], x: dict[str, Any],
               fp: dict[str, Any] | None = None) -> None:
        """Une famille que seul le site montre (sa planche est dessinée à la main)."""
        self._noter(genre, section, sous, sources, y, x, fp)
        pied = self._pied(section, sources, [next(iter(x.values()))["col_name"], *(fp or {})], y)
        self.site.ajouter(genre, section, sous, sources, y, x, fp, pied=pied)

    def _compter(self, sources: dict[str, Any], y: dict[str, Any], fp: dict[str, Any] | None, superpose: str | None = None) -> int:
        """Les figures qu'une famille demande : une par grandeur et par point de vol, plus les planches superposées."""
        tables = [s["df"] for s in sources.values()]
        tailles = {k: max((t[k].nunique() for t in tables if k in t), default=1) for k in (fp or {})}
        n = int(np.prod(list(tailles.values()) or [1]))
        if superpose:
            n += n // max(tailles.get(superpose, 1), 1)
        return n * len(y) * len(self.formats)

    def _sans_objet(self, section: str, quoi: str) -> None:
        self._bilan(section).chiffre(f"Sans objet en {self.t.nom}", quoi)

    @property
    def _altitude_dite(self) -> float | None:
        """L'altitude à écrire sur les figures : seulement quand elle change quelque chose à lire."""
        return self.z if self.selon_z or self.z != 0.0 else None

    @staticmethod
    def _marquer(sources: dict[str, Any], x: dict[str, Any], fp: dict[str, Any] | None) -> dict[str, Any]:
        """Peu de points par courbe : les marqueurs par défaut de cfd-plot ; sinon une courbe nue."""
        abscisse = next(iter(x.values()))["col_name"]
        n = 0
        for s in sources.values():
            df = s["df"]
            cles = [k for k in (fp or {}) if k in df]
            tailles = df.groupby(cles)[abscisse].nunique() if cles else [df[abscisse].nunique()]
            n = max(n, *map(int, tailles)) if len(tailles) else n
        if n > POINTS_MARQUES:
            return sources
        return {k: {c: v for c, v in s.items() if c != "marker"} for k, s in sources.items()}

    def _dossier(self, section: str) -> Path:
        self.site.oublier(section)
        self.traces = [t for t in self.traces if t["section"] != section]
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

    def _sources(self, tables: dict[str, pd.DataFrame], confs: Sequence[Any] | None = None, *,
                 ordre: bool = False) -> dict[str, dict[str, Any]]:
        """Une source de batch_plot par configuration ; ``ordre`` : courbes tracées dans l'ordre des lignes
        (abscisse calculée : δm_eq, Cx_eq, nz_eq), coupées sur les lignes vides de ``equilibre.rompre``."""
        sources = {}
        for i, c in enumerate(self.confs):
            if c.nom not in tables or (confs is not None and c not in confs):
                continue
            sources[c.nom] = {"label": c.libelle, "df": tables[c.nom], "color": sp.COULEURS[i % 6],
                              "linestyle": sp.TRAITS[i % 6], "marker": "", "masse": f"{c.masse:g}",
                              "CDG": en.nombre(c.xg_mm), "entrees": self.aero.neutre(**self.base(c)),
                              "points_de_vol": tuple((p.nom, p.mach, p.altitude) for p in c.points_de_vol)}
            if ordre:
                sources[c.nom]["keep_order"] = True
        return sources

    def _couper(self, sources: dict[str, Any], colonnes: Sequence[str]) -> dict[str, Any]:
        """``figures.coupes`` appliquées aux ``colonnes`` qui sont des axes de la famille (abscisse, ordonnée de
        carte, conditions). Une ligne vide de coupure (``equilibre.rompre``, valeur NaN) est gardée."""
        coupes = {c: b for c, b in self.v.coupes.items() if c in colonnes}
        if not coupes:
            return sources
        self._coupes_vues.update(coupes)
        coupees = {}
        for nom, src in sources.items():
            df = src["df"]
            garde = np.ones(len(df), dtype=bool)
            for col, (bas, haut) in coupes.items():
                if col not in df:
                    continue
                v = df[col].to_numpy(dtype=float)
                dedans = np.ones(len(df), dtype=bool)
                if bas is not None:
                    dedans &= v >= bas - 1e-9
                if haut is not None:
                    dedans &= v <= haut + 1e-9
                garde &= dedans | np.isnan(v)
            coupees[nom] = {**src, "df": df[garde]} if not garde.all() else src
        return coupees

    def _encart(self, y_keys: tuple[str, ...]) -> list[Any]:
        if self.sil is None:
            return []
        der = self.derivees(self.confs[0])
        return [hb.Encart(self.sil, tuple((c.xg, f"CDG {c.nom.lower()}") for c in self.confs),
                          tuple(zip(der["mach"], der["x_foyer"])), y_keys=y_keys)]

    def _pied(self, section: str, sources: dict[str, Any], axes: Sequence[str], y: dict[str, Any],
              equilibre: bool | None = None) -> dict[str, Any] | None:
        """Point d'application des moments et entrées constantes de la famille (``carac.parametres``)."""
        if equilibre is None:
            equilibre = section in ("E_EQUILIBRE", "F_MANOEUVRABILITE")
        calculees = ("alpha", *(g for _, g in self.t.axes_equilibre)) if equilibre else ()
        return pm.pied(sources, axes, tuple(y), calculees=calculees)

    @staticmethod
    def _crochet_pied(pied: dict[str, Any] | None, y: dict[str, Any]) -> list[Any]:
        return [hb.Pied(tuple((cle, tuple(pm.lignes(pied, cle))) for cle in y))] if pied else []

    def _courbes(self, section: str, sous: str, sources: dict[str, Any], y: dict[str, Any], x: dict[str, Any],
                 fp: dict[str, Any] | None = None, *, crochets: Sequence[Any] = (), superpose: str | None = None,
                 notes: tuple[tuple[str, str], ...] = NOTES, max_superpose: int = 6,
                 tirages: dict[str, pd.DataFrame] | None = None, equilibre: bool | None = None,
                 points: tuple[tuple[str, float, float], ...] = ()) -> list[Path]:
        """``batch_plot`` d'une famille : ce que la trajectoire ne consomme pas est retiré de ``y``.

        ``max_superpose`` : courbes par planche superposée au-delà desquelles elle est paginée ;
        ``tirages`` : les tables dispersées, pour le site (les figures les reçoivent par leur crochet) ;
        ``equilibre`` : incidence et braquages sont calculés (défaut : oui en sections E et F) ;
        ``points`` : les points de vol nommés dont ``mach`` et ``altitude`` sont les conditions (section J).
        """
        y = self.t.garder(y)
        sources = self._couper(sources, [next(iter(x.values()))["col_name"], *(fp or {})])
        sources = {k: s for k, s in sources.items() if len(s["df"])}
        if not sources or not y:
            return []
        self._noter("courbes", section, sous, sources, y, x, fp, crochets=crochets, tirages=tirages,
                    options={"superpose": superpose, "notes": notes, "max_superpose": max_superpose, "equilibre": equilibre,
                             "points": points})
        vides = self._vides(sources, y)
        pied = self._pied(section, sources, [next(iter(x.values()))["col_name"], *(fp or {})], y, equilibre)
        famille = self.site.ajouter("courbes", section, sous, sources, y, x, fp, crochets=crochets, notes=notes,
                                    tirages=tirages, vides=vides, pied=pied, _points=points)
        y = self._a_tracer(section, famille, y, vides)
        if self.repetition:
            self.suivi.figures(self._compter(sources, y, fp, superpose), 0.0)
        if not self.figures or not y:
            return []
        t0 = time.perf_counter()
        from cfd_plot import FoldSpec, batch_plot

        fold = None
        if superpose:
            fold = FoldSpec(kind="context", layout="overlay", over=(superpose,), folder="SUPERPOSITION",
                            max_panels=max_superpose)
        sources = self._marquer(sources, x, fp)
        hooks = [*crochets, en.Entete(notes=notes, superpose=(superpose,) if superpose else (), altitude=self._altitude_dite,
                                        contexte=self.contexte, palette=self.v.palettes["courbes"], points=points)]
        # après l'en-tête : la lecture à nz = 1 (libellés définitifs), puis l'encart (il place la légende)
        tardifs = (hb.ValeurA, hb.Encart)
        hooks = ([h for h in hooks if not isinstance(h, tardifs)] + [h for h in hooks if isinstance(h, hb.ValeurA)]
                 + [h for h in hooks if isinstance(h, hb.Encart)] + self._crochet_pied(pied, y))
        ecrits = batch_plot(configuration_dict=sources, y_axis_dict=y, sweep_dict=x,
                            flight_point_dict=fp if fp is not None else {},
                            output_base=self.racine / section / sous, style_profile="paper", formats=self.formats,
                            on_before_save=hooks, report=False, n_jobs=self.n_jobs, fold=fold)
        if self.suivi is not None:
            self.suivi.figures(self._compter(sources, y, fp, superpose), time.perf_counter() - t0)
        self.site.figures(famille, y, ecrits, fp, self.racine / section / sous)
        return self._enregistrer(section, ecrits)

    def _cartes(self, section: str, sous: str, sources: dict[str, Any], y: dict[str, Any], x: dict[str, Any],
                paire: tuple[str, str], fp: dict[str, Any] | None = None, *, crochets: Sequence[Any] = (),
                delta: bool = False, manquant: str | None = None, non_equilibre: str | None = None,
                lignes_tous: int = 1, legende: str | None = None, equilibre: bool | None = None) -> list[Path]:
        """batch_carto avec niveaux ronds ; ``lignes_tous`` = une iso-ligne étiquetée toutes les n bandes."""
        y = self.t.garder(y)
        sources = self._couper(sources, [x[paire[0]]["col_name"], x[paire[1]]["col_name"], *(fp or {})])
        sources = {k: s for k, s in sources.items() if len(s["df"])}
        if not sources or not y:
            return []
        self._noter("carte", section, sous, sources, y, x, fp, crochets=crochets, paire=paire,
                    options={"manquant": manquant, "non_equilibre": non_equilibre, "lignes_tous": lignes_tous, "legende": legende, "equilibre": equilibre})
        crochets = [*crochets, *self._isolignes(sources, y), *self._points_cartes(sources, paire)]
        vides = self._vides(sources, y)
        pied = self._pied(section, sources, [x[paire[0]]["col_name"], x[paire[1]]["col_name"], *(fp or {})], y, equilibre)
        famille = self.site.ajouter("carte", section, sous, sources, y, {paire[0]: x[paire[0]]}, fp,
                                    ordonnee=(paire[1], x[paire[1]]), crochets=crochets, manquant=manquant,
                                    non_equilibre=non_equilibre, vides=vides, pied=pied)
        for q in famille["grandeurs"]:
            if q["cle"] in y and self._reglage(self.v.echelles, q["cle"], q["col"]):
                q["echelle"] = list(self._reglage(self.v.echelles, q["cle"], q["col"]))
        y = self._a_tracer(section, famille, y, vides)
        if self.repetition:
            self.suivi.figures(self._compter(sources, y, fp), 0.0)
        if not self.figures or not y:
            return []
        t0 = time.perf_counter()
        from cfd_plot import batch_carto

        carto: dict[str, Any] = {"panel_title": "{label}", "max_cols": 2, "clabel_fmt": sp.etiquette,
                                 "suptitle": "{qoi_label} — carte {x} × {y}"}
        y = {cle: self._niveaux(spec, sources, lignes_tous, cle) for cle, spec in y.items()}
        if any("extend" in spec["CARTO"] and spec["CARTO"]["extend"] != "neither" for spec in y.values()):
            legendes_echelle = ["échelle bornée par figures.echelles"]
        else:
            legendes_echelle = []
        if delta and len(sources) == 2:
            delta = self._delta(y, sources, x, paire)
        legendes = [self.contexte] if self.contexte else []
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
        if self._altitude_dite is not None and "altitude" not in paire and "altitude" not in (fp or {}):
            legendes.append(en.conditions({"altitude": self.z}))
        legendes += legendes_echelle
        if any(isinstance(h, hb.PointsDeVol) for h in crochets):
            legendes.append("étoiles : points de vol" if set(paire) == {"mach", "altitude"} else "traits jaunes : Mach des points de vol")
        if legendes:
            carto["subtitle"] = " · ".join(legendes)
        ecrits = batch_carto(configuration_dict=sources, y_axis_dict=y, sweep_dict=x,
                             flight_point_dict=fp if fp is not None else {}, output_base=self.racine / section / sous,
                             pairs=[paire], carto=carto, delta=delta if len(sources) == 2 else None,
                             style_profile="paper", formats=self.formats,
                             on_before_save=[*crochets, hb.SousTitreCarte(), *self._crochet_pied(pied, y)],
                             report=False, n_jobs=self.n_jobs)
        if self.suivi is not None:
            self.suivi.figures(self._compter(sources, y, fp), time.perf_counter() - t0)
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

    @staticmethod
    def _reglage(reglages: Any, cle: str, colonne: str) -> Any:
        """Un réglage de ``figures:`` donné par grandeur : sous son nom (``CA0``) ou celui de sa colonne (``CA``)."""
        return reglages.get(cle, reglages.get(colonne))

    def _isolignes(self, sources: dict[str, Any], y: dict[str, Any]) -> list[Any]:
        """Un crochet par iso-ligne de ``figures.isolignes`` demandée sur une grandeur de cette carte."""
        crochets, tables = [], tuple((n, s["df"]) for n, s in sources.items())
        for cle, spec in y.items():
            valeurs = self._reglage(self.v.isolignes, cle, spec["col_name"])
            if not valeurs:
                continue
            self.isolignes_vues |= {cle, spec["col_name"]}
            unite = "" if spec["unit"] == "-" else spec["unit"] if spec["unit"] == "°" else f" {spec['unit']}"
            crochets += [hb.IsoCarte(tables, spec["col_name"], v, f"{en.nombre(v)}{unite}", y_keys=(cle,)) for v in valeurs]
        return crochets

    def _points_cartes(self, sources: dict[str, Any], paire: tuple[str, str]) -> list[Any]:
        """Les points de vol des configurations, sur les cartes qui ont le Mach en abscisse."""
        points = tuple((nom, s["points_de_vol"]) for nom, s in sources.items() if s.get("points_de_vol"))
        return [hb.PointsDeVol(points)] if points and paire[0] == "mach" else []

    def _niveaux(self, spec: dict[str, Any], sources: dict[str, Any], lignes_tous: int = 1, cle: str = "") -> dict[str, Any]:
        """Niveaux ronds, communs aux panneaux, calculés sur les cases tracées — ou sur ``figures.echelles``."""
        carte = dict(spec.get("CARTO", sp.CHAMP))
        valeurs = self._valeurs(spec, sources)
        finies = valeurs[np.isfinite(valeurs)]
        signe = carte.get("cmap") == sp.SIGNE["cmap"]
        if signe and finies.size and (finies.min() >= 0.0 or finies.max() <= 0.0):
            # une grandeur signée qui ne change pas de signe ici : l'échelle symétrique gaspillerait la
            # moitié des couleurs (excès de poussée partout positif) ; échelle de champ ordinaire
            carte["cmap"], signe = sp.CHAMP["cmap"], False
        carte["cmap"] = self._teintes(signe) or carte["cmap"]
        bornes = self._reglage(self.v.echelles, cle, spec["col_name"])
        if bornes:
            self.echelles_vues |= {cle, spec["col_name"]}
            bas, haut = bornes
            if signe and bas != -haut:  # des teintes opposées n'ont de sens que de part et d'autre de zéro, à égalité
                carte["cmap"] = self._teintes(False) or sp.CHAMP["cmap"]
            remplissage, lignes = sp.niveaux_bornes(bas, haut)
            carte["extend"] = {(False, False): "neither", (True, False): "min", (False, True): "max", (True, True): "both"}[
                bool(finies.size and finies.min() < bas), bool(finies.size and finies.max() > haut)]
            lignes = lignes[::lignes_tous] if lignes_tous > 1 else lignes
            return {**spec, "CARTO": {**carte, "levels": remplissage, "line_levels": lignes}}
        remplissage, lignes = sp.niveaux(valeurs, symetrique=signe)
        lignes = lignes[::lignes_tous] if lignes_tous > 1 else lignes
        carte.update(levels=remplissage, line_levels=lignes)
        return {**spec, "CARTO": carte}

    def _teintes(self, signe: bool) -> str | None:
        """La carte de couleurs choisie (``figures.cartes``) ; ``None`` : celle d'origine."""
        from cfd_validation.report.palettes import CARTES

        nom: str | None = CARTES[self.v.palettes["cartes"]]["matplotlib"][int(signe)]
        return nom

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
        teintes = self._teintes(True)
        return DeltaSpec(**({"cmap": teintes} if teintes else {}), levels=remplissage, line_levels=lignes, bound=max(abs(remplissage[0]), remplissage[-1]),
                         clabel_fmt=sp.etiquette, extend="neither")

    def _enregistrer(self, section: str, ecrits: Sequence[Path]) -> list[Path]:
        ecrits = [Path(p) for p in ecrits]
        self._bilan(section).fichiers.extend(ecrits)
        return ecrits

    def _sauver(self, section: str, dessin: Callable[[], Any], nom: str, pied: Sequence[str] = ()) -> list[Path]:
        """Une planche dessinée à la main : ``dessin()`` rend la figure, appelé seulement si on trace ; ``pied`` dessous."""
        if not self.figures:
            return []
        import cfd_plot as cp
        import matplotlib.pyplot as plt

        fig = dessin()
        hb.poser_pied(fig, pied, taille=7.0)
        ecrits = cp.save_figure(fig, self.racine / section / nom, formats=self.formats, dpi=300)
        plt.close(fig)
        return self._enregistrer(section, ecrits)

    # -- tables partagées ----------------------------------------------------------

    def derivees(self, c: Any, altitudes: Sequence[float] | None = None) -> pd.DataFrame:
        """Dérivées, foyers et marges le long du Mach, à l'altitude de référence.

        ``altitudes`` : à chacune d'elles si les coefficients en dépendent ; sinon la même table sert à toutes.
        """
        zs = tuple(float(z) for z in altitudes) if altitudes is not None and self.selon_z else (self.z,)
        cle = f"der_{c.nom}_{zs}"
        if cle not in self._cache:
            ignorer = tuple(court for court, nom in NOMS.items() if nom in self.aero.source.ignores)
            d = pd.concat([st.derivees(self.aero, self.base(c), np.asarray(self.g.mach), z, ignorer=ignorer,
                                        pas=self.g.pas_derivee) for z in zs],
                          ignore_index=True)
            d = st.foyers(d, c.xg)
            d["Cmq_tot"] = d["Cmq"] + d["Cmap"]
            d["configuration"] = c.nom
            self._cache[cle] = d
        return cast(pd.DataFrame, self._cache[cle])

    def equilibrer(self, c: Any, machs: Any, alphas: Any, *, betas: Any = (0.0,), altitudes: Sequence[float] | None = None) -> pd.DataFrame:
        """``equilibre.equilibrer`` avec ce que dit vehicule.yaml : moments de la trajectoire, grilles, butées, tolérance."""
        eq = eqm.equilibrer(self.aero, self.base(c), machs, alphas, self.t.axes_equilibre,
                            {g: self.g.braquages(g) for g in eqm.GOUVERNES}, self.v.butees, betas=betas,
                            altitudes=(self.z,) if altitudes is None else altitudes,
                            tolerance=self.g.tolerance_equilibre, nom=c.nom)
        # une plage principale n'a de sens que le long de l'incidence : pas sur l'équilibre en dérapage
        if self.g.plage_equilibre == "principale" and len(np.atleast_1d(betas)) == 1:
            toutes = eqm.plages(eq)
            eq = eqm.plage_principale(eq)
            self._plages_toutes[id(eq)] = (eq, toutes)  # le bilan dit les plages écartées
        return eq

    def equilibre(self, c: Any, altitudes: Sequence[float] | None = None) -> pd.DataFrame:
        """Les points équilibrés (Mach × α, β = 0) à l'altitude de référence ; ``altitudes`` : comme ``derivees``."""
        zs = tuple(float(z) for z in altitudes) if altitudes is not None and self.selon_z else None
        cle = f"eq_{c.nom}_{zs}"
        if cle not in self._cache:
            self._cache[cle] = self.equilibrer(c, np.asarray(self.g.mach), self.g.alphas_equilibre, altitudes=zs)
        return cast(pd.DataFrame, self._cache[cle])

    def palier(self, c: Any) -> pd.DataFrame:
        """Le vol en palier sur la carte Mach × altitude."""
        cle = f"palier_{c.nom}"
        if cle not in self._cache:
            self._cache[cle] = eqm.palier(self.equilibre(c, self.g.altitude_carte), c, self.q(carte=True), self.aero.s_ref, self.v.butees)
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
                t = self.aero.calculer(self.aero.plan(self.base(c), mach=self.g.mach_polaires,
                                                      alpha=self.g.alpha))
                t["x_cp"] = st.centre_de_poussee(t, c.xg, self.aero.l_ref)
                t["mdx_cp"] = st.moins_delta_xcp(t)
                tables[c.nom] = t
            self._cache["pol_a"] = tables
        return cast("dict[str, pd.DataFrame]", self._cache["pol_a"])

    def marges(self, t: pd.DataFrame, c: Any, suffixe: str = "locale", foyer: str = "local") -> pd.DataFrame:
        """``t`` (points complets du modèle), avec la marge statique et le foyer de la pente **à chaque incidence**."""
        bornes = (float(min(self.g.alpha.min(), t["alpha"].min())), float(max(self.g.alpha.max(), t["alpha"].max())))
        m = st.marge_locale(self.aero, t, c.xg, pas=self.g.pas_derivee, bornes=bornes)
        return t.assign(**{f"marge_{suffixe}": m["marge_locale"], f"x_foyer_{foyer}": m["x_foyer_local"]})

    def marges_equilibre(self, t: pd.DataFrame, c: Any) -> pd.DataFrame:
        """La même chose au point équilibré, braquages d'équilibre maintenus ; rien là où il n'y a pas d'équilibre."""
        ok = t["Equilibre"] == "OUI"
        if not ok.any():
            return t.assign(marge_eq=np.nan, x_foyer_eq=np.nan)
        m = self.marges(t[ok], c, "eq", "eq")
        return t.assign(marge_eq=m["marge_eq"].reindex(t.index), x_foyer_eq=m["x_foyer_eq"].reindex(t.index))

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
        if self.t.active("alpha"):
            self._courbes(s, "01_INCIDENCE", self._sources(self.polaires_alpha()), {**coeffs, **sp.AXES_AERO},
                          {"alpha": sp.ALPHA}, fp, superpose="mach", crochets=[zeros, *self._encart(("Cm",))],
                          notes=_notes(("CY", "Cl", "Cn"), "β = 0, braquages nuls"))
        else:
            self._sans_objet(s, "polaires et cartes en incidence")
        if self.t.active("beta"):
            beta = {c.nom: a.calculer(a.plan(self.base(c), mach=g.mach_polaires, alpha=g.alpha_derapage, beta=g.beta))
                    for c in self.confs}
            self._courbes(s, "02_DERAPAGE", self._sources(beta), dict(coeffs), {"beta": sp.BETA},
                          {"mach": sp.FP_MACH, "alpha": sp.FP_ALPHA}, superpose="mach", crochets=[zeros])
        else:
            self._sans_objet(s, "polaires en dérapage")
        from cfd_plot import ZoomSpec

        ca0 = {c.nom: a.calculer(a.plan(self.base(c), mach=g.mach)) for c in self.confs}
        mach_zoom = {**sp.MACH, "zoom": ZoomSpec(xlim=(0.7, 1.3), name="TRANSSONIQUE", label="Zoom transsonique")}
        self._courbes(s, "03_MACH", self._sources(ca0), {"CA0": sp.CA0, **{k: v for k, v in coeffs.items() if k != "CA"}},
                      {"mach": mach_zoom}, crochets=[self.domaines, zeros],
                      notes=_notes(("CA0", *coeffs), "α = β = 0, braquages nuls ; propulsion de chaque configuration"))
        if self.t.active("alpha"):
            carte = {c.nom: a.calculer(a.plan(self.base(c), mach=g.mach, alpha=g.alpha)) for c in self.confs}
            self._cartes(s, "04_CARTES", self._sources(carte), dict(coeffs), {"mach": sp.MACH, "alpha": sp.ALPHA},
                         ("mach", "alpha"), delta=True)
        self._effet_altitude(s)
        self._effets_propulsion(s)
        b = self._bilan(s)
        for c in self.confs:
            t = ca0[c.nom]
            for m in (0.5, 1.1, 2.0):
                if np.isclose(t["mach"], m).any():
                    b.chiffre(f"CA0 {c.nom} M {en.nombre(m)}", f"{t.loc[np.isclose(t['mach'], m), 'CA'].iloc[0]:.3f}")
        return b

    def _effet_altitude(self, section: str) -> None:
        """Les coefficients en fonction de l'altitude : ``etude.effet_altitude`` (auto, oui, non)."""
        choix = self.g.effet_altitude
        if choix == "non":
            return
        if not self.selon_z:
            self._bilan(section).chiffre("Effet d'altitude", "aucun coefficient ne dépend de l'altitude, à Mach donné")
            if choix == "auto":
                return
        self._effet(section, "altitude", "05_ALTITUDE_EN_ABSCISSE", "06_ALTITUDE_POLAIRES", sp.ALTITUDE, sp.FP_ALTITUDE,
                    self.g.altitude_carte, self.g.altitudes, tout=choix == "oui", seuil=1e-9)

    def _effets_propulsion(self, section: str) -> None:
        """Les coefficients en fonction de PP1, PP2, PP3 : ``etude.pp1``… ou, à défaut, les valeurs des configurations."""
        declarees = dict(self.g.pp)
        for k in ("pp1", "pp2", "pp3"):
            nom = k.upper()
            valeurs = declarees.get(k) or tuple(sorted({float(getattr(c, k)) for c in self.confs} - {0.0}))
            if not any(valeurs):
                continue  # tout à zéro : ce paramètre ne sert pas
            if nom in self.aero.source.ignores:
                self.avertir("modele", f"{nom} déclaré dans vehicule.yaml, mais ce modèle ne l'utilise pas : sans effet")
                continue
            if len(valeurs) < 2:
                self._bilan(section).chiffre(f"Effet de {nom}", f"une seule valeur ({valeurs[0]:g}) : donner etude.{k} pour le tracer")
                continue
            self._effet(section, k, f"07_{nom}_EN_ABSCISSE", f"08_{nom}_POLAIRES", sp.PP[k], sp.FP_PP[k], valeurs, valeurs)

    def _effet(self, section: str, variable: str, en_abscisse: str, en_polaires: str, x: dict[str, Any], fp: dict[str, Any],
               fines: Sequence[float] | np.ndarray, courbes: Sequence[float], *, tout: bool = False, seuil: float = 1e-12) -> None:
        """L'effet d'un paramètre, sur les seuls coefficients qu'il change (``tout`` : sur tous).

        Deux familles : le paramètre en abscisse (valeurs ``fines``), une courbe par incidence ; les
        polaires en incidence, une courbe par valeur de ``courbes``.
        """
        a, g = self.aero, self.g
        en_incidence = self.t.active("alpha")
        alphas = g.alpha_effets if en_incidence else (0.0,)
        lu = {c.nom: a.calculer(a.plan({k: v for k, v in self.base(c).items() if k != variable},
                                       mach=g.mach_polaires, alpha=alphas, **{variable: fines})) for c in self.confs}
        y = self.t.garder({**self.coefficients, **sp.AXES_AERO})
        changent = {k: s for k, s in y.items() if self._depend_de(lu, s["col_name"], variable, ("mach", "alpha"), seuil)}
        nom = x["symbol"].strip("$")
        self._bilan(section).chiffre(f"Coefficients qui dépendent de {nom}", ", ".join(changent) or "aucun")
        y = y if tout else changent
        if not y:
            return
        self._courbes(section, en_abscisse, self._sources(lu), y, {variable: x}, {"mach": sp.FP_MACH, "alpha": sp.FP_ALPHA},
                      superpose="alpha")
        if en_incidence:
            polaires = {c.nom: a.calculer(a.plan({k: v for k, v in self.base(c).items() if k != variable}, mach=g.mach_polaires,
                                                 alpha=g.alpha, **{variable: list(courbes)})) for c in self.confs}
            self._courbes(section, en_polaires, self._sources(polaires), y, {"alpha": sp.ALPHA}, {"mach": sp.FP_MACH, variable: fp},
                          superpose=variable, max_superpose=max(6, len(courbes)), crochets=[_zeros()])

    # -- C. gouvernes ------------------------------------------------------------------------

    def gouvernes(self) -> Bilan:
        s = "C_GOUVERNES"
        self._dossier(s)
        b = self._bilan(s)
        noms = {"dm": "braquage en tangage", "dn": "braquage en lacet", "dl": "braquage en roulis"}
        inactives = [noms[g] for g in ("dm", "dn", "dl") if not self.t.active(g)]
        if inactives:
            self._sans_objet(s, ", ".join(inactives))
        if self.t.active("dm"):
            self._gouverne_tangage(s)
        if self.t.active("dn"):
            self._gouverne_laterale(s, "dn", "02_LACET", sp.DN)
            # constat fonctionnel : le braquage en lacet agit-il sur le lacet ?
            amplitude = self._amplitude(self._cache["dn"][self.confs[0].nom], "Cn", "dn")
            b.chiffre("Effet de δn sur Cn (max sur les balayages)", "0 (aucun effet)" if amplitude == 0.0 else f"{amplitude:.2e}")
            if amplitude < 1e-12:
                self.avertir("gouvernes", "δn n'a aucun effet sur Cn dans ce modèle : à vérifier dans les tables")
        if self.t.active("dl"):
            if "DL" in self.aero.source.ignores:
                b.chiffre("Braquage en roulis", "DL n'est pas pris en compte par ce modèle : pas de figure")
            else:
                self._gouverne_laterale(s, "dl", "05_ROULIS", sp.DL)
                amplitude = self._amplitude(self._cache["dl"][self.confs[0].nom], "Cl", "dl")
                if amplitude < 1e-12:
                    self.avertir("gouvernes", "δl n'a aucun effet sur Cl dans ce modèle : à vérifier dans les tables")
        return b

    @staticmethod
    def _amplitude(t: pd.DataFrame, colonne: str, gouverne: str) -> float:
        autres = ["mach", "alpha", "beta"]
        ecart = t.groupby(autres)[colonne].agg(lambda x: x.max() - x.min()).max()
        return float(ecart) if np.isfinite(ecart) else 0.0

    def _gouverne_laterale(self, s: str, gouverne: str, dossier: str, x: dict[str, Any]) -> None:
        """Tous les coefficients en δn ou en δl, à α = ``alpha_lacet``, aux dérapages ``beta_braquage``."""
        a, g, butee = self.aero, self.g, self.v.butees.get(gouverne)
        betas = g.beta_braquage if self.t.active("beta") else (0.0,)
        tables = {c.nom: a.calculer(a.plan(self.base(c), mach=g.mach_polaires, alpha=g.alpha_lacet, beta=betas,
                                           **{gouverne: self._braquages(butee, gouverne)})) for c in self.confs}
        self._cache[gouverne] = tables
        self._courbes(s, dossier, self._sources(tables), dict(self.coefficients), {gouverne: x},
                      {"mach": sp.FP_MACH, "beta": sp.FP_BETA}, superpose="beta",
                      notes=_notes(tuple(self.coefficients), f"α = {en.nombre(g.alpha_lacet)}°"),
                      crochets=[*([hb.Butees(butee, x_keys=(gouverne,))] if butee else []), _zeros()])

    def _gouverne_tangage(self, s: str) -> None:
        a, g = self.aero, self.g
        butee = self.v.butee_dm
        crochets_dm = [hb.Butees(butee, x_keys=("dm",))] if butee else []
        braquages_dm = self._braquages(butee)
        dm = {}
        for c in self.confs:
            t = a.calculer(a.plan(self.base(c), mach=g.mach_polaires, alpha=g.alpha_braquage, dm=braquages_dm))
            t["dCm_dm"] = t["Cm"] - t.groupby(["mach", "alpha"])["Cm"].transform(
                lambda serie, t=t: serie[t.loc[serie.index, "dm"] == 0.0].iloc[0])
            dm[c.nom] = t
        coeffs = self.coefficients
        self._courbes(s, "01_TANGAGE", self._sources(dm), {**coeffs, "dCm_dm": sp.DCM_DM},
                      {"dm": sp.DM}, {"mach": sp.FP_MACH, "alpha": sp.FP_ALPHA}, superpose="alpha",
                      crochets=[*crochets_dm, _zeros()])
        # polaires en incidence, une courbe par braquage en tangage (planche repliée par δm, une par Mach) :
        # les braquages de vehicule.yaml, sinon min, nul et max en --rapide, sinon les multiples de 5°
        niveaux = self._niveaux_polaires()
        polaires = {c.nom: self.polaires_braquage(c) for c in self.confs}
        # seules les grandeurs que δm fait bouger : sinon les courbes se confondent et la planche trompe
        candidates = self.t.garder({**coeffs, "finesse": sp.FINESSE})
        sans_effet = [cle for cle in candidates if not self._depend_de(polaires, cle, "dm", ("mach", "alpha"))]
        tracees = {cle: spec for cle, spec in candidates.items() if cle not in sans_effet}
        if tracees:
            self._courbes(s, "03_POLAIRES_TANGAGE", self._sources(polaires), tracees, {"alpha": sp.ALPHA},
                          {"mach": sp.FP_MACH, "dm": sp.FP_DM}, superpose="dm", max_superpose=len(niveaux),
                          crochets=[hb.Reperes((("Cm", ((0.0, ""),)), ("CN", ((0.0, ""),)))),
                                    *self._encart(("Cm",))])
        if sans_effet:
            self._bilan(s).chiffre("Sans effet de δm (polaires en α non tracées)", ", ".join(sans_effet))
        carte = {}
        for c in self.confs:
            t = a.calculer(a.plan(self.base(c), mach=g.mach, dm=braquages_dm))
            t["dCm_dm"] = t["Cm"] - t.groupby("mach")["Cm"].transform(
                lambda serie, t=t: serie[t.loc[serie.index, "dm"] == 0.0].iloc[0])
            carte[c.nom] = t
        self._cartes(s, "04_CARTES", self._sources(carte), {"dCm_dm": sp.DCM_DM}, {"mach": sp.MACH, "dm": sp.DM},
                     ("mach", "dm"))

    def _braquages(self, butee: float | None, gouverne: str = "dm") -> np.ndarray:
        """Les braquages balayés en section C : la grille d'étude, ou min, nul et max en ``--rapide``.

        Min et max sont la butée déclarée (bornée à la grille d'étude), à défaut les bords de la grille.
        """
        grille = np.asarray(self.g.braquages(gouverne), dtype=float)
        if not self.g.braquages_extremes:
            return grille
        bas, haut = float(grille.min()), float(grille.max())
        if butee:
            bas, haut = max(bas, -butee), min(haut, butee)
        return np.unique([bas, 0.0, haut])

    @staticmethod
    def _depend_de(tables: dict[str, Any], colonne: str, variable: str, autres: Sequence[str], seuil: float = 1e-12) -> bool:
        """``colonne`` varie-t-elle avec ``variable``, les ``autres`` fixées, dans l'une des tables ?

        ``seuil`` : relatif à l'amplitude de la colonne : un zéro numérique n'est pas un effet.
        """
        for t in tables.values():
            valeurs = t[colonne].to_numpy(dtype=float)
            fini = valeurs[np.isfinite(valeurs)]
            if fini.size == 0:
                continue
            echelle = max(float(np.abs(fini).max()), 1e-300)
            ecart = t.groupby(list(autres))[colonne].agg(lambda x: np.nanmax(x) - np.nanmin(x)).max()
            if np.isfinite(ecart) and ecart > seuil * echelle:
                return True
        return False

    def _niveaux_polaires(self) -> list[float]:
        """Les braquages en tangage des polaires en α (section C et contrôle de l'équilibrage) : ceux de vehicule.yaml,
        sinon min, nul et max en --rapide, sinon les multiples de 5° dans la butée."""
        g = self.g
        if g.braquage_polaires is not None:
            return list(g.braquage_polaires)
        if g.braquages_extremes:
            return [float(v) for v in self._braquages(self.v.butee_dm)]
        return self._niveaux_braquage(g.braquage, self.v.butee_dm)

    def polaires_braquage(self, c: Any) -> pd.DataFrame:
        """Les polaires en α aux braquages ``_niveaux_polaires``, aux Mach des polaires, à l'altitude de référence."""
        cle = f"polaires_dm_{c.nom}"
        if cle not in self._cache:
            g = self.g
            self._cache[cle] = self.aero.calculer(self.aero.plan(self.base(c), mach=g.mach_polaires, alpha=g.alpha,
                                                                 dm=self._niveaux_polaires()))
        return cast(pd.DataFrame, self._cache[cle])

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
                       "Cndn": sp.CNDN, **({} if "DL" in self.aero.source.ignores else {"Cldl": sp.CLDL})},
                      {"mach": sp.MACH}, crochets=[self.domaines, ref0])
        if not self.t.tangage:
            self._sans_objet(s, "foyer, marge statique et centre de poussée")
            return self._bilan(s)
        tables = {k: t[t["alpha"] >= 1.0] for k, t in self.polaires_alpha().items()}
        self._courbes(s, "03_CENTRE_DE_POUSSEE", self._sources(tables), {"mdx_cp": sp.MDX_CP, "x_cp": sp.XCP}, {"alpha": sp.ALPHA},
                      {"mach": sp.FP_MACH}, superpose="mach",
                      crochets=[hb.Reperes(tuple(("x_cp", ((c.xg, f"CDG {c.nom.lower()}"),)) for c in self.confs)),
                                hb.Reperes((("mdx_cp", ((0.0, ""),)),)), *self._encart(("x_cp", "mdx_cp"))])
        self._sauver(s, lambda: diagramme_stabilite(self), "04_diagramme_stabilite",
                     pm.lignes(self._pied(s, sources, ("mach",), {"marge": sp.MARGE}), "marge"))
        self._seule("diagramme", s, "04_DIAGRAMME", sources,
                          # le foyer de route n'a de sens que si la trajectoire consomme la force latérale et le lacet
                          {k: sp.Y(k, k, k, "m") for k in ("x_g", "x_foyer", "x_foyer_route", "marge", "marge_route")
                           if self.t.montre(k)},
                          {"mach": sp.MACH})
        self._marge_en_incidence(s)
        b = self._bilan(s)
        for c in self.confs:
            d = der[c.nom]
            dom = d[d["dans_domaine"]]
            if dom.empty:
                self.avertir("stabilite", f"{c.nom} : hors du domaine du modèle à tous les Mach")
                continue
            b.chiffre(f"Marge statique {c.nom} à α = 0 (cal)",
                               f"{dom['marge'].min():.2f} à {dom['marge'].max():.2f}")
            if (dom["marge"] <= 0).any():
                self.avertir("stabilite", f"{c.nom} : marge statique ≤ 0 à M = "
                                          f"{', '.join(en.nombre(m) for m in dom.loc[dom['marge'] <= 0, 'mach'])}")
        d0 = der[self.confs[0].nom]
        b.chiffre("Foyer x_F à α = 0 (m depuis le nez)", f"{d0['x_foyer'].min():.3f} à {d0['x_foyer'].max():.3f}")
        return b

    def _marge_en_incidence(self, s: str) -> None:
        """La marge statique et le foyer à chaque incidence : la valeur à α = 0 ne vaut que dans le domaine linéaire."""
        courbes = {c.nom: self.marges(self.polaires_alpha()[c.nom], c) for c in self.confs}
        reperes = [hb.Reperes((("marge_locale", ((0.0, "neutre"),)),)),
                   hb.Reperes(tuple(("x_foyer_local", ((c.xg, f"CDG {c.nom.lower()}"),)) for c in self.confs))]
        self._courbes(s, "05_MARGE_EN_INCIDENCE", self._sources(courbes),
                      {"marge_locale": sp.MARGE_LOCALE, "x_foyer_local": sp.X_FOYER_LOCAL}, {"alpha": sp.ALPHA},
                      {"mach": sp.FP_MACH}, superpose="mach", crochets=reperes)
        cartes = {c.nom: self.marges(self.aero.calculer(self.aero.plan(self.base(c), mach=self.g.mach, alpha=self.g.alpha)), c)
                  for c in self.confs}
        self._cartes(s, "06_CARTES_MARGE", self._sources(cartes), {"marge_locale": sp.MARGE_LOCALE}, {"mach": sp.MACH, "alpha": sp.ALPHA},
                     ("mach", "alpha"), manquant="marge non définie", legende="non définie : hors domaine du modèle, ou ∂CN/∂α ≈ 0",
                     crochets=[hb.IsoCarte(tuple(cartes.items()), "marge_locale", 0.0, "neutre", y_keys=("marge_locale",))])
        b = self._bilan(s)
        for c in self.confs:
            t = cartes[c.nom].dropna(subset=["marge_locale"])
            if t.empty:
                continue
            pire = t.iloc[int(np.argmin(t["marge_locale"].to_numpy(dtype=float)))]
            b.chiffre(f"Marge locale la plus faible {c.nom} (cal)",
                      f"{pire['marge_locale']:.2f} à α = {en.nombre(pire['alpha'])}°, M {en.nombre(pire['mach'])}")
            instable = t[t["marge_locale"] <= 0.0]
            if len(instable):
                i = instable.iloc[int(np.argmin(instable["alpha"].abs().to_numpy(dtype=float)))]
                self.avertir("stabilite", f"{c.nom} : la marge locale s'annule en incidence, dès α = {en.nombre(i['alpha'])}° à M "
                                          f"{en.nombre(i['mach'])} (carte D_STABILITE/06_CARTES_MARGE)")

    # -- E. équilibrage ----------------------------------------------------------------------

    @property
    def _note_equilibre(self) -> str:
        """« Cl = Cm = Cn = 0 au CDG » : les moments que cette trajectoire annule."""
        return " = ".join(m for m, _ in self.t.axes_equilibre) + " = 0 au CDG"

    def _butees_en(self, axe: str, suffixe: str = "_eq") -> list[Any]:
        """Les butées déclarées, sur les figures des braquages (``axe = "y"``) ou en fonction d'eux (``"x"``)."""
        return [hb.Butees(b, **{f"{axe}_keys": (f"{g}{suffixe}",)}) for g, b in self.v.butees.items()
                if b is not None and self.t.active(g)]

    def _braquages_eq(self) -> dict[str, Any]:
        return {f"{g}_eq": sp.BRAQUAGES_EQ[f"{g}_eq"] for _, g in self.t.axes_equilibre}

    def equilibrage(self) -> Bilan:
        s = "E_EQUILIBRE"
        self._dossier(s)
        if not self.t.tangage:
            self._sans_objet(s, "pas de moment de tangage à annuler : section sautée")
            return self._bilan(s)
        butee = self.v.butee_dm
        if butee is None:
            self.avertir("gouvernes", "butée en tangage absente : équilibre sans limite de braquage")
        machs = np.asarray(self.g.mach_polaires)
        eq = {c.nom: self.equilibre(c) for c in self.confs}
        for c in self.confs:
            self._verifier_equilibre(s, c, eq[c.nom])
        # mach_polaires peut ne pas être sur la grille de Mach : ses points sont équilibrés à part
        vs_alpha = {c.nom: self._equilibre_aux(c, machs) for c in self.confs}
        fp = {"mach": sp.FP_MACH}
        braquages = self._braquages_eq()
        note = self._note_equilibre
        y = {**braquages, "CN_eq": sp.CN_EQ, "Cz_eq": sp.CZ_EQ, "Cx_eq": sp.CX_EQ_Y, "finesse_eq": sp.FINESSE_EQ}
        notes = _notes(tuple(y), note)
        self._courbes(s, "01_EN_INCIDENCE", self._sources(vs_alpha), y, {"alpha": sp.ALPHA_EQ_SWEEP}, fp, superpose="mach",
                      crochets=self._butees_en("y"), notes=notes)
        # en fonction d'un résultat (δm_eq, Cx_eq, nz_eq) : dans l'ordre de α, coupé entre deux plages d'équilibre
        ok = {k: eqm.rompre(t[t["Equilibre"] == "OUI"], t[t["Equilibre"] != "OUI"]) for k, t in vs_alpha.items()}
        crochets_x = [hb.Butees(butee, x_keys=("dm_eq",))] if butee else []
        self._courbes(s, "02_EN_BRAQUAGE", self._sources(ok, ordre=True),
                      {"alpha_eq": sp.ALPHA_EQ, "Cx_eq": sp.CX_EQ_Y, "finesse_eq": sp.FINESSE_EQ, "CN_eq": sp.CN_EQ},
                      {"dm_eq": sp.DM_EQ_X}, fp, superpose="mach", crochets=crochets_x, notes=_notes(("alpha_eq", *y), note))
        nz = {}
        for c in self.confs:
            t = self._equilibre_aux(c, machs, self.g.altitudes)
            nz[c.nom] = eqm.facteur_de_charge(eqm.rompre(t[t["Equilibre"] == "OUI"], t[t["Equilibre"] != "OUI"]), c,
                                              self._q_aux(machs), self.aero.s_ref)
        fp_nz = {"mach": sp.FP_MACH, "altitude": sp.FP_ALTITUDE}
        reperes_nz = [hb.Reperes((("nz_eq", ((self.v.nz_max, "nz admissible"),)),))] if self.v.nz_max else []
        self._courbes(s, "03_FACTEUR_DE_CHARGE", self._sources(nz, ordre=True), {"nz_eq": sp.NZ_EQ}, {"dm_eq": sp.DM_EQ_X},
                      fp_nz, superpose="altitude", crochets=[*crochets_x, *reperes_nz])
        self._courbes(s, "04_POLAIRE_EQUILIBREE", self._sources(ok, ordre=True), {"Cz_eq": sp.CZ_EQ}, {"Cx_eq": sp.CX_EQ},
                      fp, superpose="mach", crochets=[hb.IsoFinesse("Cx_eq")], notes=notes)
        # la carte s'arrête deux pas d'α au-dessus du dernier équilibre : au-delà, rien que des croisillons,
        # qui écrasaient la zone utile au bas de la figure
        a_ok = max((float(t.loc[t["Equilibre"] == "OUI", "alpha"].max()) for t in eq.values()
                    if (t["Equilibre"] == "OUI").any()), default=np.inf)
        grille_a = np.sort(np.unique(np.concatenate([t["alpha"].to_numpy() for t in eq.values()])))
        a_fin = float(grille_a[min(int(np.searchsorted(grille_a, a_ok)) + 2, len(grille_a) - 1)])
        eq_carte = {k: t[t["alpha"] <= a_fin] for k, t in eq.items()}
        grilles = " ; ".join(f"{en.CONDITIONS[g][0]} dans [{sp.etiquette(self.g.braquages(g).min())}° ; "
                             f"{sp.etiquette(self.g.braquages(g).max())}°]" for _, g in self.t.axes_equilibre)
        crochets_carte = [hb.IsoCarte(tuple(eq_carte.items()), f"{g}_eq", signe * b, f"butée {'+' if signe > 0 else '−'}{b:g}°",
                                      y_keys=(f"{g}_eq",))
                          for _, g in self.t.axes_equilibre for b in (self.v.butees.get(g),) if b for signe in (-1.0, 1.0)]
        self._cartes(s, "05_CARTES", self._sources(eq_carte), braquages,
                     {"mach": sp.MACH, "alpha": sp.ALPHA_EQ_SWEEP}, ("mach", "alpha"), crochets=crochets_carte,
                     manquant="hors domaine du modèle" if any((t["Equilibre"] == "HORS").any() for t in eq_carte.values()) else None,
                     non_equilibre="pas d'équilibre" + (", ou hors de la plage principale" if self.g.plage_equilibre == "principale" else ""),
                     legende=grilles, lignes_tous=2)
        gains = {c.nom: eqm.gains(self.equilibre(c, self.g.altitudes), c, self.q(), self.aero.s_ref) for c in self.confs}
        self._courbes(s, "06_GAINS", self._sources({k: t[t["altitude"] == t["altitude"].min()] for k, t in gains.items()}),
                      {"dalpha_ddm": sp.GAIN_ALPHA}, {"mach": sp.MACH}, crochets=[self.domaines])
        self._courbes(s, "06_GAINS", self._sources(gains), {"dnz_ddm": sp.GAIN_NZ}, {"mach": sp.MACH},
                      {"altitude": sp.FP_ALTITUDE}, superpose="altitude", crochets=[self.domaines])
        marges = {c.nom: self.marges_equilibre(vs_alpha[c.nom], c) for c in self.confs}
        self._courbes(s, "09_MARGE_A_L_EQUILIBRE", self._sources(marges), {"marge_eq": sp.MARGE_EQ, "x_foyer_eq": sp.X_FOYER_EQ},
                      {"alpha": sp.ALPHA_EQ_SWEEP}, fp, superpose="mach",
                      crochets=[hb.Reperes((("marge_eq", ((0.0, "neutre"),)),)),
                                hb.Reperes(tuple(("x_foyer_eq", ((c.xg, f"CDG {c.nom.lower()}"),)) for c in self.confs))])
        self._equilibre_en_derapage(s)
        self._controle_equilibre(s, vs_alpha)
        b = self._bilan(s)
        for c in self.confs:
            amax = []
            for _, t in eq[c.nom].groupby("mach"):
                dans = t[t["dans_butee"] & t["dans_domaine"] & (t["alpha"] >= 0.0)]
                if dans.empty:
                    continue
                bord = eqm.a_la_butee(t, self.v.butees)
                amax.append(max(float(dans["alpha"].max()), bord["alpha"] if bord else -np.inf))
            b.chiffre(f"α équilibré max dans la butée {c.nom}",
                      f"{min(amax):.1f}° à {max(amax):.1f}° selon le Mach" if amax else "—")
        return b

    def _controle_equilibre(self, s: str, vs_alpha: dict[str, pd.DataFrame]) -> None:
        """La planche de contrôle (``planches.controle_equilibre``) : une par configuration et par Mach des polaires.

        Cm(α) à chaque braquage, ses passages par zéro marqués ; CN(α) avec CN_eq ; δm_eq(α) avec les braquages : les
        passages tombent sur les courbes d'équilibre, ou l'équilibrage se trompe. Le site en fait une vue.
        """
        from .planches import controle_equilibre

        sous, tables, eqs, crois = "08_CONTROLE", {}, {}, {}
        butee = self.v.butee_dm
        b = self._bilan(s)
        for c in self.confs:
            pol = self.polaires_braquage(c)
            pol = pol[np.isin(pol["mach"], vs_alpha[c.nom]["mach"].unique())]
            k = eqm.croisements(pol, "Cm", "dm", ("CN",))
            tables[c.nom], eqs[c.nom], crois[c.nom] = pol, vs_alpha[c.nom], k
            if len(k):
                par_courbe = k.groupby(["mach", "dm"]).size()
                multiples = par_courbe[par_courbe > 1]
                if len(multiples):
                    b.chiffre(f"Courbes Cm(α) à plusieurs zéros {c.nom}",
                              f"{len(multiples)} sur {len(par_courbe)} ("
                              + ", ".join(f"M {en.nombre(m)} δm {en.nombre(d)}°" for m, d in list(multiples.index)[:3])
                              + (", …" if len(multiples) > 3 else "") + ")")
            if self.figures:
                chemin = self.racine / s / f"croisements_Cm_{c.nom}.csv"
                k.to_csv(chemin, index=False)
                b.fichiers.append(chemin)
            for m in sorted(pol["mach"].unique()):
                e = vs_alpha[c.nom][vs_alpha[c.nom]["mach"] == m]
                titre = f"Contrôle de l'équilibrage — {c.libelle} · M = {en.nombre(float(m))}"
                sous_titre = (r"Les passages de $C_m$ par zéro (ronds) tombent sur $C_{N,eq}$ et $\delta_{m,eq}$"
                              + (f" · Z = {en.nombre(self.z)} m" if self._altitude_dite is not None else ""))
                dessin = partial(controle_equilibre, pol[pol["mach"] == m], e, k[k["mach"] == m], titre=titre,
                                 sous_titre=sous_titre, butee=butee, palette=self.v.palettes["courbes"])
                # save_figure couperait « .5 » d'un nom en « 1.5 »
                source = self._sources({c.nom: pol[pol["mach"] == m]})
                self._sauver(s, dessin, f"{sous}/{c.nom}/controle_M_{float(m):g}".replace(".", "p"),
                             pm.lignes(self._pied(s, source, ("mach", "alpha", "dm"), {"Cm": sp.CM}, False), "Cm"))
        colonnes_eq = ["mach", "alpha", "dm_eq", "CN_eq", "Equilibre"]
        self.site.ajouter("controle", s, sous, {n: {"df": t} for n, t in tables.items()}, {"Cm": sp.CM, "CN": sp.CN},
                          {"alpha": sp.ALPHA}, {"mach": sp.FP_MACH, "dm": sp.FP_DM}, butee=butee,
                          pied=self._pied(s, self._sources(tables), ("mach", "alpha", "dm"), {"Cm": sp.CM, "CN": sp.CN}, False),
                          equilibre=[{"conf": n, "col": {col: t[col] for col in colonnes_eq}} for n, t in eqs.items()],
                          croisements=[{"conf": n, "col": {col: t[col] for col in ("mach", "dm", "alpha", "CN", "sens")}}
                                       for n, t in crois.items()])

    def _equilibre_aux(self, c: Any, machs: np.ndarray, altitudes: Sequence[float] | None = None) -> pd.DataFrame:
        """``equilibre`` aux Mach demandés : pris dans la table s'ils sont sur sa grille, équilibrés sinon."""
        t = self.equilibre(c, altitudes)
        if np.isin(machs, self.g.mach).all():
            return t[np.isin(t["mach"], machs)]
        cle = f"eq_{c.nom}_{tuple(machs)}_{altitudes if self.selon_z else None}"
        if cle not in self._cache:
            self._cache[cle] = self.equilibrer(c, machs, self.g.alphas_equilibre, altitudes=altitudes if self.selon_z else None)
        return cast(pd.DataFrame, self._cache[cle])

    def _q_aux(self, machs: np.ndarray) -> pd.DataFrame:
        return eqm.pression_dynamique(self.aero, machs, np.asarray(self.g.altitudes))

    def _verifier_equilibre(self, s: str, c: Any, eq: pd.DataFrame) -> None:
        """Le constat chiffré : combien de points équilibrés, à quel résidu, et ce qui bloque les autres."""
        b, moments = self._bilan(s), [m for m, _ in self.t.axes_equilibre]
        ok = eq[eq["Equilibre"] == "OUI"]
        texte = f"{len(ok)} points sur {len(eq)}"
        if len(ok):
            texte += " ; " + ", ".join(f"max |{m}| = {float(ok[m].abs().max()):.1e}" for m in moments)
        b.chiffre(f"Équilibre {c.nom} : {' = '.join(moments)} = 0", f"{texte} (tolérance {self.g.tolerance_equilibre:g})")
        self._dire_plages(s, c, eq)
        hors = eq[eq["Equilibre"] == "HORS"]
        if len(hors):
            numeros = ", ".join(str(n) for n in sorted({int(i) for i in hors["idomai"]}))
            b.chiffre(f"Hors domaine {c.nom}, exclus de l'équilibrage", f"{len(hors)} points (iDomai = {numeros})")
        if (eq["Equilibre"] == "NON").any():
            compte = eq.loc[eq["Equilibre"] == "NON", "blocage"].value_counts()
            b.chiffre(f"Sans équilibre {c.nom}, moment non annulé", ", ".join(f"{k} ({n} points)" for k, n in compte.items()))
        der = self.derivees(c)
        for moment, g in self.t.axes_equilibre:
            efficacite = der[f"{moment}{g}"].to_numpy(dtype=float)  # Cldl, Cmdm, Cndn
            bloques = eq[eq["blocage"].str.contains(moment)]
            if len(bloques) and not np.any(np.abs(np.nan_to_num(efficacite)) > 1e-12):
                self.avertir("equilibrage", f"{c.nom} : {moment} n'est pas nul (jusqu'à {float(bloques[moment].abs().max()):.2g}) en "
                             f"{len(bloques)} points et {en.CONDITIONS[g][0]} est sans effet sur lui : pas d'équilibre possible. "
                             "Choisir une trajectoire qui ne consomme pas ce moment, ou admettre ce résidu (etude.tolerance_equilibre)")
        if self.figures:
            colonnes = ["mach", "altitude", "alpha", "beta", "dl_eq", "dm_eq", "dn_eq", "Cl", "Cm", "Cn", "CA_eq", "CN_eq", "CY_eq",
                        "Equilibre", "blocage", "dans_butee", "idomai"]
            chemin = self.racine / s / f"points_equilibres_{c.nom}.csv"
            eq[colonnes].to_csv(chemin, index=False)
            b.fichiers.append(chemin)

    def _dire_plages(self, s: str, c: Any, eq: pd.DataFrame) -> None:
        """Les points de vol où les incidences tenues forment plusieurs plages : bilan, avertissement, CSV."""
        tenue = self._plages_toutes.get(id(eq))
        toutes = tenue[1] if tenue is not None and tenue[0] is eq else None  # un id peut resservir
        pl = eqm.plages(eq) if toutes is None else toutes
        plusieurs = pl[pl["plages"] > 1]
        principale = self.g.plage_equilibre == "principale"
        if len(plusieurs):
            cles = [k for k in ("mach", "altitude") if k in plusieurs]
            textes = []
            for valeurs, g in plusieurs.groupby(cles):
                v = valeurs if isinstance(valeurs, tuple) else (valeurs,)
                ou = f"M {en.nombre(v[0])}" + (f", Z {en.nombre(v[1])} m" if len(v) > 1 else "")
                textes.append(ou + " : " + ", ".join(f"{en.nombre(a)} à {en.nombre(b)}°" for a, b in zip(g["alpha_debut"], g["alpha_fin"])))
            n = len(textes)
            self._bilan(s).chiffre(f"Plusieurs plages d'équilibre {c.nom} ({n} point{'s' if n > 1 else ''} de vol)",
                                   " ; ".join(textes[:4]) + (" ; …" if n > 4 else ""))
            self.avertir("equilibrage", f"{c.nom} : Cm s'annule à plusieurs incidences, {n} point(s) de vol ont plusieurs plages "
                         "d'équilibre dans les butées" + (" ; seule la plage principale est gardée (etude.plage_equilibre)" if principale
                                                         else " ; etude.plage_equilibre: principale ne garde que la première"))
        if self.figures:
            chemin = self.racine / s / f"plages_equilibre_{c.nom}.csv"
            pl.to_csv(chemin, index=False)
            self._bilan(s).fichiers.append(chemin)

    def _equilibre_en_derapage(self, s: str) -> None:
        """Les braquages qui annulent les moments quand β ≠ 0 : le lacet et le roulis entrent alors en jeu."""
        if not self.t.lacet:
            return
        g, tables, bloque = self.g, {}, set()
        for c in self.confs:
            t = self.equilibrer(c, g.mach_polaires, g.alpha_derapage, betas=g.beta)
            if ((t["Equilibre"] == "OUI") & (t["beta"] != 0.0)).any():
                tables[c.nom] = t
            else:
                # les moments qui bloquent partout : les autres ne manquent que par endroits (incidence trop forte)
                refus = t.loc[(t["beta"] != 0.0) & (t["Equilibre"] == "NON"), "blocage"]
                bloque |= set.intersection(*(set(b.split(", ")) for b in refus)) if len(refus) else set()
        if bloque:
            self._bilan(s).chiffre("Équilibre en dérapage (β ≠ 0)", f"aucun point : {', '.join(sorted(bloque))} non annulable(s) par les gouvernes")
        y = {**self._braquages_eq(), "CY_eq": sp.CY_EQ, "CN_eq": sp.CN_EQ, "CA_eq": sp.CA_EQ}
        self._courbes(s, "07_EN_DERAPAGE", self._sources(tables), y, {"beta": sp.BETA}, {"mach": sp.FP_MACH, "alpha": sp.FP_ALPHA},
                      superpose="mach", crochets=self._butees_en("y"), notes=_notes(tuple(y), self._note_equilibre))

    # -- F. manœuvrabilité ---------------------------------------------------------------------

    def manoeuvrabilite(self) -> Bilan:
        s = "F_MANOEUVRABILITE"
        self._dossier(s)
        if not self.t.tangage:
            self._sans_objet(s, "pas d'équilibre en tangage : section sautée")
            return self._bilan(s)
        v, s_ref = self.v, self.aero.s_ref

        def nz_max(altitudes: Any, q: pd.DataFrame) -> dict[str, pd.DataFrame]:
            return {c.nom: eqm.manoeuvrabilite(self.equilibre(c, altitudes), c, q, s_ref, v.nz_max, v.butees) for c in self.confs}

        man = nz_max(self.g.altitude_carte, self.q(carte=True))
        iso_q = hb.IsoPression.depuis(self.q(carte=True))
        crochets = ([hb.IsoCarte(tuple(man.items()), "nz_eq_max", v.nz_max,
                                 f"nz admissible {en.nombre(v.nz_max)} g", sur_ligne=False)]
                    if v.nz_max else [])
        # nz max = q∞·S·Cz_max/(m·g0) : les iso-nz suivent les iso-q∞, tracées en tirets pour le montrer
        self._cartes(s, "01_CARTES_NZ_MAX", self._sources(man), {"nz_eq_max": sp.NZ_EQ_MAX},
                     {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"), crochets=[*crochets, iso_q],
                     manquant="hors domaine du modèle", non_equilibre="non équilibrable",
                     legende=" · ".join([*([f"trait blanc : nz admissible {en.nombre(v.nz_max)} g"] if v.nz_max else []),
                                         "tirets : iso-q∞"]))
        par_alt = nz_max(self.g.altitudes, self.q())
        sol = {k: t[t["altitude"] == t["altitude"].min()] for k, t in par_alt.items()}
        braquages = {f"{g}_eq_max": {**sp.BRAQUAGES_EQ[f"{g}_eq"], "col_name": f"{g}_eq_max", "y_save_name": f"{g}_eq_max",
                                     "symbol": rf"$\delta_{{{g[1]},eq}}$ au $n_{{z,max}}$"} for _, g in self.t.axes_equilibre}
        self._courbes(s, "02_LIMITES", self._sources(sol), {"alpha_eq_max": sp.ALPHA_EQ_MAX, **braquages},
                      {"mach": sp.MACH}, notes=(("alpha_eq_max", "limité par la butée ou le domaine du modèle"),),
                      crochets=[self.domaines, *self._butees_en("y", "_eq_max")])
        reperes = [hb.Reperes((("nz_eq_max", ((v.nz_max, "nz admissible"),)),))] if v.nz_max else []
        self._courbes(s, "03_NZ_MAX", self._sources(par_alt), {"nz_eq_max": sp.NZ_EQ_MAX}, {"mach": sp.MACH},
                      {"altitude": sp.FP_ALTITUDE}, superpose="altitude", crochets=[self.domaines, *reperes])
        self._cartes(s, "04_PALIER", self._sources({c.nom: self.palier(c) for c in self.confs}),
                     {"alpha_palier": sp.ALPHA_PALIER, "dm_palier": sp.DM_PALIER},
                     {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"), crochets=[iso_q],
                     manquant="hors domaine du modèle", non_equilibre="palier inatteignable", legende="tirets : iso-q∞")
        self._polaires_en_nz(s)
        b = self._bilan(s)
        for c in self.confs:
            t = man[c.nom].dropna(subset=["nz_eq_max"])
            if t.empty:
                continue
            r = t.iloc[int(np.argmax(t["nz_eq_max"].to_numpy(dtype=float)))]
            b.chiffre(f"nz équilibré max {c.nom}",
                      f"{r['nz_eq_max']:.2f} g à M {en.nombre(r['mach'])}, Z = {en.nombre(r['altitude'])} m (limite : {r['limite']})")
        return b

    def _polaires_en_nz(self, section: str) -> None:
        """Toutes les grandeurs du point équilibré en fonction de ``nz_eq``, par Mach et altitude ; trait à 1 g.

        Les courbes s'arrêtent à la butée : au-delà, ce facteur de charge n'est pas tenu. Les moments
        annulés n'y sont pas : ils sont nuls par définition de l'équilibre.
        """
        machs, tables = np.asarray(self.g.mach_polaires), {}
        for c in self.confs:
            eq = self._equilibre_aux(c, machs, self.g.altitudes)
            tenus = eqm.rompre(eqm.atteignable(eq, self.v.butees), eq[~eqm.tenus(eq)])
            t = eqm.facteur_de_charge(tenus, c, self._q_aux(machs), self.aero.s_ref)
            if not t.empty:
                tables[c.nom] = t
        annules = [m for m, _ in self.t.axes_equilibre]
        y = {"alpha_eq": sp.ALPHA_EQ, **self._braquages_eq(), "CA_eq": sp.CA_EQ, "CN_eq": sp.CN_EQ, "Cz_eq": sp.CZ_EQ,
             "Cx_eq": sp.CX_EQ_Y, "finesse_eq": sp.FINESSE_EQ,
             **{k: spec for k, spec in self.coefficients.items() if k not in ("CA", "CN", *annules)}}
        self._courbes(section, "05_EN_FACTEUR_DE_CHARGE", self._sources(tables, ordre=True), y, {"nz_eq": sp.NZ_EQ_X},
                      {"mach": sp.FP_MACH, "altitude": sp.FP_ALTITUDE}, superpose="altitude",
                      notes=_notes(tuple(y), "au point équilibré" + (", dans la butée" if self.v.butee_dm else "")),
                      crochets=[hb.Reperes(vlignes=(("nz_eq", ((1.0, "nz = 1"),)),)), *self._butees_en("y"), hb.ValeurA("nz_eq")])

    # -- G. dynamique ------------------------------------------------------------------------

    def dynamique(self) -> Bilan:
        from .planches import lieu_des_poles

        s = "G_DYNAMIQUE"
        self._dossier(s)
        y = {**({"tangage_wn": sp.WN_T, "tangage_zeta": sp.ZETA_T, "tangage_periode": sp.PERIODE_T} if self.t.tangage else {}),
             **({"lacet_wn": sp.WN_L, "lacet_zeta": sp.ZETA_L} if self.t.lacet else {}),
             **({"roulis_tau": sp.TAU_R} if self.t.active("dl") else {})}
        absents = [n for n, la in (("oscillation d'incidence", self.t.tangage), ("oscillation de lacet", self.t.lacet),
                                   ("roulis", self.t.active("dl"))) if not la]
        if absents:
            self._sans_objet(s, ", ".join(absents))
        if not y:
            return self._bilan(s)
        oscillations = tuple(n for n, la in (("tangage", self.t.tangage), ("lacet", self.t.lacet)) if la)
        confs = [c for c in self.confs if c.inerties]
        for c in self.confs:
            if not c.inerties:
                self.avertir("dynamique", f"{c.nom} : inerties absentes, pas de stabilité dynamique")
        if not confs:
            return self._bilan(s)
        modes = {c.nom: dy.modes(self.derivees(c, self.g.altitudes), self.q(), c, self.aero.s_ref) for c in confs}
        self._courbes(s, "01_MODES", self._sources(modes, confs), y, {"mach": sp.MACH}, {"altitude": sp.FP_ALTITUDE},
                      superpose="altitude", crochets=[self.domaines])
        b = self._bilan(s)
        if not oscillations:
            return b
        if self.t.tangage:
            cartes = {c.nom: dy.modes(self.derivees(c, self.g.altitude_carte), self.q(carte=True), c, self.aero.s_ref) for c in confs}
            self._cartes(s, "02_CARTES", self._sources(cartes, confs), {"tangage_wn": sp.WN_T, "tangage_zeta": sp.ZETA_T},
                         {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"))
        self._sauver(s, lambda: lieu_des_poles(self, modes, oscillations), "03_lieu_des_poles",
                     pm.lignes(self._pied(s, self._sources(modes, confs), ("mach", "altitude"), {"Cma": sp.CMA}), "Cma"))
        self._seule("poles", s, "03_POLES", self._sources({k: dy.poles(t) for k, t in modes.items()}, confs),
                          {c: sp.Y(c, c, c) for c in dy.COLONNES_POLES if c.split("_")[0] in oscillations},
                          {"mach": sp.MACH}, {"altitude": sp.FP_ALTITUDE})
        for c in confs:
            t = modes[c.nom]
            if self.t.tangage:
                b.chiffre(f"Oscillation d'incidence {c.nom}",
                               f"{t['tangage_frequence'].min():.2f} à {t['tangage_frequence'].max():.2f} Hz, "
                               f"ζ {t['tangage_zeta'].min():.3f} à {t['tangage_zeta'].max():.3f}")
            if any((t[f"{o}_zeta"] < 0).any() for o in oscillations):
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
        if not self.t.tangage:
            self._sans_objet(s, "finesse équilibrée, Breguet et planée")
            return b
        fmax = {c.nom: pf.finesse_max(self.equilibre(c), self.v.butees) for c in self.confs}
        self._courbes(s, "03_FINESSE_MAX", self._sources(fmax), {"finesse_max": sp.FMAX,
                                                                  "alpha_finesse_max": sp.ALPHA_FMAX},
                      {"mach": sp.MACH}, crochets=[self.domaines], notes=(("finesse_max", "équilibrée, dans la butée"),), equilibre=True)
        lourd = max(self.confs, key=lambda c: c.masse)
        leger = min(self.confs, key=lambda c: c.masse)
        if prop is not None and prop.isp and lourd is not leger:
            dv = pf.delta_v(prop.isp, lourd.masse, leger.masse)
            b.chiffre("Δv idéal (Tsiolkovski)", f"{dv:.0f} m/s")
            br = pf.breguet(self.palier(lourd), prop.isp, lourd.masse, leger.masse)
            self._cartes(s, "04_BREGUET", self._sources({lourd.nom: br}, [lourd]), {"portee_breguet_km": sp.BREGUET},
                         {"mach": sp.MACH, "altitude": sp.ALTITUDE}, ("mach", "altitude"),
                         manquant="hors domaine du modèle", non_equilibre="palier inatteignable", equilibre=True)
            if br["portee_breguet_km"].notna().any():
                r = br.iloc[int(np.nanargmax(br["portee_breguet_km"].to_numpy(dtype=float)))]
                b.chiffre("Portée de Breguet max", f"{r['portee_breguet_km']:.0f} km à "
                          f"M {en.nombre(r['mach'])}, Z = {en.nombre(r['altitude'])} m")
        elif prop is None or not prop.isp:
            self.avertir("propulsion", "Isp absente : pas de Δv ni de Breguet")
        plane = pf.planee(pf.finesse_max(self.equilibre(leger, self.g.altitudes), self.v.butees), tuple(self.g.altitudes))
        self._courbes(s, "05_PLANEE", self._sources({leger.nom: plane}, [leger]), {"distance_planee_km": sp.PLANEE},
                      {"mach": sp.MACH}, {"altitude": sp.FP_ALTITUDE}, superpose="altitude", crochets=[self.domaines], equilibre=True)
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
        if not self.t.active("alpha"):
            self._sans_objet(s, "polaires dispersées en incidence")
            return b
        c = self.confs[0]
        a, g = self.aero, self.g
        machs = list(g.mach_dispersions or [m for m in g.mach_polaires if m in (0.8, 1.5)] or g.mach_polaires[:2])
        alphas = g.alpha[np.isclose(np.mod(g.alpha, 1.0), 0.0)]
        plan = a.plan(self.base(c), mach=machs, alpha=alphas)
        reference = a.calculer(plan)
        disperse = a.calculer(plan, g.n_tirage, graine=g.graine)
        hook = hook_dispersion_tableau(disperse, serie=c.libelle, absent="ignorer")
        sources = self._sources({c.nom: reference}, [c])
        self._courbes(s, "01_POLAIRES", sources, {"CA": sp.CA, "CN": sp.CN, "Cm": sp.CM}, {"alpha": sp.ALPHA},
                      {"mach": sp.FP_MACH}, crochets=[hook], tirages={c.nom: disperse},
                      notes=(*NOTES, ("CA", f"{g.n_tirage} tirages, graine {g.graine}")))
        b.chiffre("Dispersions", f"{g.n_tirage} tirages × {len(plan)} points, {c.nom}")
        return b

    # -- J. points de vol --------------------------------------------------------------------

    def points_de_vol(self) -> Bilan:
        """Les polaires de chaque configuration à ses propres points (Mach, altitude), et à eux seuls.

        Les autres sections balaient les mêmes Mach pour toutes les configurations ; ici, une configuration
        n'est calculée que là où elle vole (``configurations.<C>.points_de_vol``).
        """
        s = "J_POINTS_DE_VOL"
        self._dossier(s)
        concernees = [c for c in self.confs if c.points_de_vol]
        if not concernees:
            if self.figures:
                (self.racine / s).rmdir()
            return self._bilan(s)
        for c in concernees:
            self._aux_points_de_vol(s, c)
        return self._bilan(s)

    def _points(self, c: Any, **axes: Any) -> pd.DataFrame:
        """Les ``axes`` rejoués à chaque point de vol de ``c`` : pas un produit Mach × altitude."""
        base = {k: v for k, v in self.base(c).items() if k != "altitude"}
        plans = [self.aero.plan({**base, "altitude": p.altitude}, mach=[p.mach], **axes) for p in c.points_de_vol]
        return cast(pd.DataFrame, self.aero.calculer(pd.concat(plans, ignore_index=True)))

    def _points_mal_places(self, c: Any) -> None:
        """Avertit d'un point où le modèle ne vaut pas (ses polaires seront vides) ou que les cartes ne montrent pas."""
        dedans = self._points(c, alpha=[0.0])["dans_domaine"].to_numpy(dtype=bool)
        cartes = (("Mach", "mach", np.asarray(self.g.mach, dtype=float)), ("altitude", "altitude", np.asarray(self.g.altitude_carte, dtype=float)))
        for p, ok in zip(c.points_de_vol, dedans):
            ou = f"{p.nom} (M {en.nombre(p.mach)}, Z = {en.nombre(p.altitude)} m)"
            if not ok:
                self.avertir("points de vol", f"{c.nom}, {ou} : hors du domaine du modèle à α = 0, polaires vides ou partielles")
            for nom, cle, grille in cartes:
                v = float(getattr(p, cle))
                if len(grille) and not grille.min() <= v <= grille.max():
                    self.avertir("points de vol", f"{c.nom}, {ou} : {nom} hors des cartes ({en.nombre(grille.min())} à "
                                                  f"{en.nombre(grille.max())}), le point n'y paraît pas ; élargir la grille dans « etude »")

    def _aux_points_de_vol(self, s: str, c: Any) -> None:
        g, t = self.g, self.t
        fp = {"mach": sp.FP_MACH, "altitude": sp.FP_ALTITUDE}
        b = self._bilan(s)
        points = tuple((p.nom, p.mach, p.altitude) for p in c.points_de_vol)
        self._points_mal_places(c)
        noms = " ; ".join(f"{p.nom} : M {en.nombre(p.mach)}, Z = {en.nombre(p.altitude)} m" for p in c.points_de_vol)
        b.chiffre(f"Points de vol {c.nom}", noms)
        if t.active("alpha"):
            pol = self._points(c, alpha=g.alpha)
            y: dict[str, Any] = {**self.coefficients, **sp.AXES_AERO}
            if t.tangage:
                pol = self.marges(pol.assign(x_cp=st.centre_de_poussee(pol, c.xg, self.aero.l_ref), mdx_cp=st.moins_delta_xcp(pol)), c)
                y |= {"mdx_cp": sp.MDX_CP, "marge_locale": sp.MARGE_LOCALE}
            self._courbes(s, f"01_INCIDENCE_{c.nom}", self._sources({c.nom: pol}), y, {"alpha": sp.ALPHA}, fp,
                          crochets=[_zeros(), hb.Reperes((("marge_locale", ((0.0, "neutre"),)),))], points=points)
            if t.active("dm"):
                niveaux = self._niveaux_polaires()
                bra = self._points(c, alpha=g.alpha, dm=niveaux)
                candidates = t.garder({**self.coefficients, **sp.AXES_AERO})
                utiles = {k: v for k, v in candidates.items() if self._depend_de({c.nom: bra}, v["col_name"], "dm", ("mach", "altitude", "alpha"))}
                self._courbes(s, f"02_BRAQUAGE_{c.nom}", self._sources({c.nom: bra}), utiles, {"alpha": sp.ALPHA},
                              {**fp, "dm": sp.FP_DM}, superpose="dm", max_superpose=len(niveaux), crochets=[_zeros()], points=points)
        if t.active("beta"):
            lat = self._points(c, alpha=g.alpha_derapage, beta=g.beta)
            self._courbes(s, f"03_DERAPAGE_{c.nom}", self._sources({c.nom: lat}), dict(self.coefficients), {"beta": sp.BETA},
                          {**fp, "alpha": sp.FP_ALPHA}, superpose="alpha", crochets=[_zeros()], points=points)
        if not t.tangage:
            return
        eqs = []
        for p in c.points_de_vol:
            e = self.equilibrer(c, [p.mach], g.alphas_equilibre, altitudes=(p.altitude,))
            q = eqm.pression_dynamique(self.aero, np.array([p.mach]), np.array([p.altitude]))
            e = eqm.facteur_de_charge(self.marges_equilibre(e, c), c, q, self.aero.s_ref)
            eqs.append(e)
            self._chiffres_du_point(b, c, p, e)
        eq = pd.concat(eqs, ignore_index=True)
        y = {**self._braquages_eq(), "nz_eq": sp.NZ_EQ, "CN_eq": sp.CN_EQ, "Cz_eq": sp.CZ_EQ, "Cx_eq": sp.CX_EQ_Y,
             "finesse_eq": sp.FINESSE_EQ, "marge_eq": sp.MARGE_EQ}
        reperes = [hb.Reperes((("nz_eq", ((1.0, "nz = 1"), *(((self.v.nz_max, "nz admissible"),) if self.v.nz_max else ()))),
                               ("marge_eq", ((0.0, "neutre"),))))]
        self._courbes(s, f"04_EQUILIBRE_{c.nom}", self._sources({c.nom: eq}), y, {"alpha": sp.ALPHA_EQ_SWEEP}, fp,
                      crochets=[*self._butees_en("y"), *reperes], notes=_notes(tuple(y), self._note_equilibre), equilibre=True, points=points)

    def _chiffres_du_point(self, b: Bilan, c: Any, p: Any, e: pd.DataFrame) -> None:
        """Marge à α = 0, vol à nz = 1 et nz maximal dans la butée, en une ligne du bilan."""
        bouts = []
        # jusqu'à la butée exacte, comme la carte de nz max : s'arrêter au dernier α de la grille le sous-estimerait
        dedans = eqm.atteignable(e, self.v.butees)
        if len(dedans):
            dedans = dedans.sort_values("alpha").reset_index(drop=True)
            nul = dedans[np.isclose(dedans["alpha"], 0.0)]
            if len(nul) and np.isfinite(nul["marge_eq"].iloc[0]):
                bouts.append(f"marge {nul['marge_eq'].iloc[0]:.2f} cal à α = 0")
            for nom, col in (("α", "alpha"), ("δm", "dm_eq")):
                if col in dedans:
                    v = hb.premier_passage(dedans["nz_eq"], dedans[col], 1.0)
                    if np.isfinite(v):
                        bouts.append(f"{nom} = {v:.2f}° à nz = 1")
            haut = dedans.iloc[int(np.nanargmax(dedans["nz_eq"].to_numpy(dtype=float)))]
            bouts.append(f"nz max {haut['nz_eq']:.2f} g à α = {en.nombre(round(float(haut['alpha']), 2))}°")
        b.chiffre(f"{p.nom} {c.nom} (M {en.nombre(p.mach)}, Z {en.nombre(p.altitude)} m)", " ; ".join(bouts) or "aucun équilibre dans la butée")
