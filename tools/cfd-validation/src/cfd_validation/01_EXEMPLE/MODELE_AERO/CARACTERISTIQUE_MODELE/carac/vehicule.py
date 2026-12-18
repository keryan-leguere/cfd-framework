"""Les données hors aéro (``vehicule.yaml``), lues sans jamais arrêter le script.

Toute section est facultative. Une section absente, une clé manquante ou une valeur
illisible devient un **avertissement** (``Avertissements``) et la donnée vaut ``None`` :
les figures qui en ont besoin sont sautées, les autres sont faites. Seule une erreur de
syntaxe YAML ou une grille d'étude impossible arrête tout.

**Repère du fichier** : origine au **nez**, axes corps **FRD** (x vers l'avant, y à droite,
z vers le bas), celui de ``calcul_aero`` ; un CDG est donc en ``xg_mm`` négatif.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from .trajectoire import DEFAUT, TRAJECTOIRES, ErreurTrajectoire, Trajectoire, lire_trajectoire

G0 = 9.80665


class ErreurVehicule(ValueError):
    """Le fichier ne peut pas être lu du tout."""


@dataclass
class Avertissements:
    """Ce qui manque, dans l'ordre où on l'a vu : une ligne chacun, rappelés à la fin."""

    messages: list[tuple[str, str]] = field(default_factory=list)

    def ajouter(self, section: str, message: str) -> None:
        if (section, message) not in self.messages:
            self.messages.append((section, message))

    def __bool__(self) -> bool:
        return bool(self.messages)

    def __iter__(self) -> Any:
        return iter(self.messages)


@dataclass(frozen=True)
class PointDeVol:
    """Un point de vol (Mach, altitude en m) d'une configuration ; ``nom`` : ce qui est écrit sur les cartes."""

    nom: str
    mach: float
    altitude: float


@dataclass(frozen=True)
class Configuration:
    """Un état de masse : masse, CDG (mm, axes FRD depuis le nez), inerties."""

    nom: str
    libelle: str
    masse: float
    xg_mm: float
    yg_mm: float
    zg_mm: float
    ipropu: int
    ixx: float | None
    iyy: float | None
    izz: float | None
    pp1: float = 0.0
    pp2: float = 0.0
    pp3: float = 0.0
    #: où cette configuration vole : ses polaires y sont sorties (section J), ses cartes les montrent
    points_de_vol: tuple[PointDeVol, ...] = ()

    @property
    def xg(self) -> float:
        """Position du CDG (m), le long de l'axe, depuis le nez : négative."""
        return self.xg_mm / 1000.0

    @property
    def poids(self) -> float:
        return self.masse * G0

    @property
    def inerties(self) -> bool:
        return None not in (self.ixx, self.iyy, self.izz)


@dataclass(frozen=True)
class Propulsion:
    poussee: float
    duree: float
    isp: float

    @property
    def masse_ergols(self) -> float:
        """Masse consommée à poussée constante : T·t / (Isp·g0)."""
        return self.poussee * self.duree / (self.isp * G0)


@dataclass(frozen=True)
class DeclarationCAO:
    """La CAO et ses conventions de lecture, celles de cfd-trajcast (``DeclarationMaquette``)."""

    fichier: Path
    axe_nez: str
    axe_haut: str
    unite: str | None
    longueur_imposee: float | None
    longueur_attendue: float | None


#: Une grille d'au plus ce nombre de valeurs est gardée telle quelle par ``--rapide``.
PETITE_GRILLE = 9


@dataclass(frozen=True)
class Grilles:
    """Ce que le script balaie."""

    mach: np.ndarray
    mach_polaires: tuple[float, ...]
    altitudes: tuple[float, ...]
    altitude_carte: np.ndarray
    alpha: np.ndarray
    beta: np.ndarray
    braquage: np.ndarray
    n_tirage: int
    graine: int
    #: incidences des polaires en dérapage (facultatif, sans avertissement : (0, 5, 10) par défaut)
    alpha_derapage: tuple[float, ...] = (0.0, 5.0, 10.0)
    #: section C au braquage min, nul et max seulement (``--rapide``) ; l'équilibre garde ``braquage``
    braquages_extremes: bool = False
    #: braquages balayés en lacet et en roulis ; ``None`` : ceux de ``braquage`` (le tangage)
    braquage_dn: np.ndarray | None = None
    braquage_dl: np.ndarray | None = None
    #: une courbe par braquage en tangage, sur les polaires en α ; ``None`` : les multiples de 5° dans la butée
    braquage_polaires: tuple[float, ...] | None = None
    #: incidences des courbes en fonction d'un braquage ; dérapages de celles en δn et en δl
    alpha_braquage: tuple[float, ...] = (0.0, 5.0, 10.0)
    beta_braquage: tuple[float, ...] = (0.0, 5.0)
    alpha_lacet: float = 5.0
    #: incidences équilibrées (section E et suivantes) ; ``None`` : celles de ``alpha`` qui sont ≥ 0
    alpha_equilibre: np.ndarray | None = None
    #: résidu admis sur Cl, Cm, Cn au point équilibré
    tolerance_equilibre: float = 1e-6
    #: altitude de toutes les figures qui ne balaient pas l'altitude (m)
    altitude_reference: float = 0.0
    #: effet d'altitude sur les coefficients : ``auto`` (si le modèle en dépend), ``oui``, ``non``
    effet_altitude: str = "auto"
    #: incidences des courbes en fonction de l'altitude et de PP1, PP2, PP3
    alpha_effets: tuple[float, ...] = (0.0, 5.0, 10.0)
    #: valeurs balayées de PP1, PP2, PP3 ; vide : pas de figure d'effet
    pp: tuple[tuple[str, tuple[float, ...]], ...] = ()
    mach_dispersions: tuple[float, ...] | None = None
    #: ``toutes`` les plages d'incidence équilibrables, ou la ``principale`` seule (celle qui part de α ≈ 0)
    plage_equilibre: str = "toutes"
    #: demi-largeur (°) des différences centrées : dérivées de stabilité, marge statique locale
    pas_derivee: float = 0.5

    def braquages(self, gouverne: str) -> np.ndarray:
        """La grille de braquage de ``dm``, ``dn`` ou ``dl``."""
        propre = {"dn": self.braquage_dn, "dl": self.braquage_dl}.get(gouverne)
        return self.braquage if propre is None else propre

    @property
    def alphas_equilibre(self) -> np.ndarray:
        return self.alpha[self.alpha >= 0.0] if self.alpha_equilibre is None else self.alpha_equilibre

    def reduites(self) -> Grilles:
        """Les mêmes grilles, clairsemées : le mode ``--rapide`` (essais, tests)."""
        def un_sur(t: np.ndarray, k: int) -> np.ndarray:
            if len(t) <= PETITE_GRILLE:  # une liste courte a été choisie : on n'y touche pas
                return t
            garde = np.append(t[::k], t[-1])
            return np.unique(np.append(garde, 0.0) if 0.0 in t else garde)  # le zéro reste

        return replace(
            self, mach=un_sur(self.mach, 4), mach_polaires=self.mach_polaires[::2],
            altitudes=self.altitudes[::2], altitude_carte=un_sur(self.altitude_carte, 5),
            alpha=un_sur(self.alpha, 4), beta=un_sur(self.beta, 4), braquage=un_sur(self.braquage, 5),
            n_tirage=min(self.n_tirage, 12), alpha_derapage=self.alpha_derapage[:2],
            braquages_extremes=True,
            braquage_dn=None if self.braquage_dn is None else un_sur(self.braquage_dn, 5),
            braquage_dl=None if self.braquage_dl is None else un_sur(self.braquage_dl, 5),
            alpha_equilibre=None if self.alpha_equilibre is None else un_sur(self.alpha_equilibre, 4),
        )


PALETTES_DEFAUT: dict[str, str] = {"courbes": "auto", "cartes": "auto"}


@dataclass
class Vehicule:
    """Tout ce que ``vehicule.yaml`` déclare ; ``None`` pour ce qui manque."""

    nom: str
    chemin: Path
    modele: dict[str, Any]  # la section « modele », telle quelle : modele.charger_source la lit
    configurations: dict[str, Configuration]
    butees: dict[str, float | None]
    nz_max: float | None
    propulsion: Propulsion | None
    cao: DeclarationCAO | None
    grilles: Grilles
    avertissements: Avertissements
    trajectoire: Trajectoire = DEFAUT
    #: la section « comparaison », telle quelle : comparaison.lire_declarations la lit
    comparaison: Any = None
    #: la section « figures » : palettes des courbes superposées et des cartes, figures et site
    palettes: Mapping[str, str] = field(default_factory=lambda: dict(PALETTES_DEFAUT))
    #: ``figures.coupes`` : par colonne, ses bornes (``None`` : pas de borne) ; figures et site seulement
    coupes: Mapping[str, tuple[float | None, float | None]] = field(default_factory=dict)
    #: ``figures.isolignes`` : par grandeur de carte, les iso-lignes à ajouter
    isolignes: Mapping[str, tuple[float, ...]] = field(default_factory=dict)
    #: ``figures.echelles`` : par grandeur de carte, les bornes de l'échelle de couleurs
    echelles: Mapping[str, tuple[float, float]] = field(default_factory=dict)

    @property
    def butee_dm(self) -> float | None:
        return self.butees.get("dm")


# --------------------------------------------------------------------------


CLES_CONFIGURATION = {"libelle", "masse", "xg_mm", "yg_mm", "zg_mm", "ipropu", "ixx", "iyy", "izz",
                      "pp1", "pp2", "pp3", "PP1", "PP2", "PP3", "points_de_vol"}
GRILLES_DEFAUT: dict[str, Any] = {
    "mach": {"de": 0.3, "a": 2.0, "pas": 0.05},
    "mach_polaires": [0.5, 0.8, 1.1, 1.5],
    "altitudes": [0.0, 5000.0, 10000.0],
    "altitude_carte": {"de": 0.0, "a": 15000.0, "pas": 500.0},
    "alpha": {"de": -20.0, "a": 20.0, "pas": 0.5},
    "beta": {"de": -10.0, "a": 10.0, "pas": 0.5},
    "braquage": {"de": -20.0, "a": 20.0, "pas": 1.0},
    "n_tirage": 50,
    "graine": 2026,
}
#: Les autres clés de ``etude``, toutes facultatives et sans avertissement quand elles manquent.
ETUDE_FACULTATIVES = ("alpha_derapage", "braquage_dn", "braquage_dl", "braquage_polaires", "alpha_braquage", "beta_braquage",
                      "alpha_lacet", "alpha_equilibre", "tolerance_equilibre", "altitude_reference", "effet_altitude",
                      "alpha_effets", "pp1", "pp2", "pp3", "mach_dispersions", "plage_equilibre", "pas_derivee")


def lire_vehicule(chemin: Path) -> Vehicule:
    """Lit ``vehicule.yaml`` ; ce qui manque devient avertissement, jamais erreur."""
    av = Avertissements()
    if not chemin.is_file():
        raise ErreurVehicule(f"{chemin} introuvable")
    try:
        contenu = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as erreur:
        raise ErreurVehicule(f"{chemin} : YAML illisible — {erreur}") from erreur
    if not isinstance(contenu, Mapping):
        raise ErreurVehicule(f"{chemin} : un dictionnaire de sections est attendu")
    connues = {"nom", "modele", "trajectoire", "configurations", "gouvernes", "structure", "propulsion", "maquette", "etude", "comparaison", "figures"}
    if "repere" in contenu:
        av.ajouter("repere", "section inutile, à retirer : calcul_aero prend le CDG depuis le nez, comme ce fichier")
        contenu = {k: v for k, v in contenu.items() if k != "repere"}
    for cle in sorted(set(contenu) - connues):
        av.ajouter("fichier", f"section « {cle} » inconnue, ignorée (connues : {', '.join(sorted(connues))})")
    nom = str(contenu.get("nom") or chemin.stem)
    configurations = _configurations(contenu.get("configurations"), av)
    return Vehicule(
        nom=nom,
        chemin=chemin,
        modele=_modele(contenu.get("modele"), av),
        configurations=configurations,
        butees=_butees(contenu.get("gouvernes"), av),
        nz_max=_nz_max(contenu.get("structure"), av),
        propulsion=_propulsion(contenu.get("propulsion"), contenu.get("configurations"), av),
        cao=_cao(contenu.get("maquette"), chemin.parent, av),
        grilles=_grilles(contenu.get("etude"), av),
        avertissements=av,
        trajectoire=_trajectoire(contenu.get("trajectoire"), av),
        comparaison=contenu.get("comparaison"),
        palettes=_palettes(contenu.get("figures"), av),
        coupes=_coupes(contenu.get("figures"), av),
        isolignes=_isolignes(contenu.get("figures"), av),
        echelles=_echelles(contenu.get("figures"), av),
    )


def _palettes(bloc: Any, av: Avertissements) -> dict[str, str]:
    """``figures: {courbes: viridis, cartes: plasma}`` ; un nom inconnu est dit et laisse la palette d'origine."""
    from cfd_validation.report.palettes import CARTES, COURBES

    lu = dict(PALETTES_DEFAUT)
    if bloc is None:
        return lu
    if not isinstance(bloc, Mapping):
        av.ajouter("figures", f"section ignorée : un dictionnaire est attendu ({', '.join(lu)})")
        return lu
    for cle, valeur in bloc.items():
        if cle in ("coupes", "isolignes", "echelles"):
            continue  # _coupes, _isolignes, _echelles
        connues = {"courbes": COURBES, "cartes": CARTES}.get(str(cle))
        if connues is None:
            av.ajouter("figures", f"clé « {cle} » inconnue, ignorée (connues : {', '.join(lu)}, coupes, isolignes, echelles)")
        elif valeur is not None and str(valeur) not in connues:
            av.ajouter("figures", f"{cle} : palette « {valeur} » inconnue, ignorée (connues : {', '.join(connues)})")
        elif valeur is not None:
            lu[str(cle)] = str(valeur)
    return lu


def _coupes(bloc: Any, av: Avertissements) -> dict[str, tuple[float | None, float | None]]:
    """``figures.coupes`` : ``{alpha: [0, 10], nz_eq: [null, 8], mach: {de: 0.5}}`` → ``{colonne: (bas, haut)}``.

    Une borne absente (``null``) ne coupe pas de ce côté. Une coupe illisible est dite et ignorée.
    """
    if not isinstance(bloc, Mapping) or bloc.get("coupes") is None:
        return {}
    lues = bloc["coupes"]
    if not isinstance(lues, Mapping):
        av.ajouter("figures", "coupes ignorées : un dictionnaire {colonne: [bas, haut]} est attendu")
        return {}
    coupes: dict[str, tuple[float | None, float | None]] = {}
    for colonne, spec in lues.items():
        if isinstance(spec, Mapping) and set(spec) <= {"de", "a"}:
            bornes: Any = (spec.get("de"), spec.get("a"))
        elif isinstance(spec, (list, tuple)) and len(spec) == 2:
            bornes = tuple(spec)
        else:
            av.ajouter("figures", f"coupes.{colonne} ignorée : [bas, haut] ou {{de, a}} attendu, lu {spec!r}")
            continue
        try:
            bas, haut = (None if b is None else float(b) for b in bornes)
        except (TypeError, ValueError):
            av.ajouter("figures", f"coupes.{colonne} ignorée : des nombres (ou null) attendus, lu {spec!r}")
            continue
        if (bas is None and haut is None) or (bas is not None and haut is not None and bas >= haut):
            av.ajouter("figures", f"coupes.{colonne} ignorée : bornes vides ou dans le désordre ({spec!r})")
            continue
        coupes[str(colonne)] = (bas, haut)
    return coupes


def _par_grandeur(bloc: Any, cle: str, attendu: str, av: Avertissements) -> dict[str, Any]:
    if not isinstance(bloc, Mapping) or bloc.get(cle) is None:
        return {}
    if not isinstance(bloc[cle], Mapping):
        av.ajouter("figures", f"{cle} ignorées : un dictionnaire {{grandeur: {attendu}}} est attendu")
        return {}
    return {str(k): v for k, v in bloc[cle].items() if v is not None}


def _finis(valeurs: Any) -> list[float] | None:
    """Des nombres finis, ou ``None`` si l'un d'eux n'en est pas un."""
    try:
        lus = [float(v) for v in (valeurs if isinstance(valeurs, (list, tuple)) else [valeurs]) if not isinstance(v, bool)]
    except (TypeError, ValueError):
        return None
    return lus if lus and all(math.isfinite(v) for v in lus) else None


def _isolignes(bloc: Any, av: Avertissements) -> dict[str, tuple[float, ...]]:
    """``figures.isolignes: {nz_eq_max: [2, 5], marge_locale: 1}`` → ``{grandeur: (valeurs triées)}``."""
    sortie = {}
    for cle, spec in _par_grandeur(bloc, "isolignes", "[valeurs]", av).items():
        valeurs = _finis(spec)
        if valeurs is None:
            av.ajouter("figures", f"isolignes.{cle} ignorées : une liste de nombres est attendue, lu {spec!r}")
        else:
            sortie[cle] = tuple(sorted(set(valeurs)))
    return sortie


def _echelles(bloc: Any, av: Avertissements) -> dict[str, tuple[float, float]]:
    """``figures.echelles: {nz_eq_max: [0, 10]}`` → ``{grandeur: (bas, haut)}`` : l'échelle de couleurs de ses cartes."""
    sortie = {}
    for cle, spec in _par_grandeur(bloc, "echelles", "[bas, haut]", av).items():
        valeurs = _finis(spec)
        if valeurs is None or len(valeurs) != 2 or valeurs[0] >= valeurs[1]:
            av.ajouter("figures", f"echelles.{cle} ignorée : [bas, haut] attendu, deux nombres croissants, lu {spec!r}")
        else:
            sortie[cle] = (valeurs[0], valeurs[1])
    return sortie


def _points_de_vol(section: str, spec: Any, av: Avertissements) -> tuple[PointDeVol, ...]:
    """``[{nom, mach, altitude}]``, ``[[0.8, 3000]]`` ou un seul point ; un point illisible est dit et laissé de côté."""
    if spec is None:
        return ()
    liste = spec if isinstance(spec, (list, tuple)) else [spec]
    if len(liste) == 2 and all(isinstance(v, (int, float)) for v in liste):
        liste = [liste]  # points_de_vol: [0.8, 3000]
    points: list[PointDeVol] = []
    for k, p in enumerate(liste, 1):
        ou = f"points_de_vol n° {k}"
        if isinstance(p, (list, tuple)) and len(p) == 2:
            p = {"mach": p[0], "altitude": p[1]}
        if not isinstance(p, Mapping):
            av.ajouter(section, f"{ou} : {{mach, altitude, nom}} ou [mach, altitude] attendu, lu {p!r} : ignoré")
            continue
        inconnues = sorted(set(map(str, p)) - {"nom", "mach", "altitude"})
        if inconnues:
            av.ajouter(section, f"{ou} : clé(s) {', '.join(inconnues)} inconnue(s), ignorée(s)")
        mach = _nombre(section, f"{ou} : mach", p.get("mach"), av, positif=True)
        altitude = _nombre(section, f"{ou} : altitude", p.get("altitude"), av)
        if mach is None or altitude is None:
            av.ajouter(section, f"{ou} ignoré : mach et altitude (m) sont indispensables")
            continue
        if any(q.mach == mach and q.altitude == altitude for q in points):
            av.ajouter(section, f"{ou} : même Mach et même altitude qu'un autre, ignoré")
            continue
        points.append(PointDeVol(str(p.get("nom") or f"PV{k}"), mach, altitude))
    return tuple(points)


def _trajectoire(spec: Any, av: Avertissements) -> Trajectoire:
    if spec is None:
        av.ajouter("trajectoire", f"type absent : 6DOF, toutes les figures (types : {', '.join(TRAJECTOIRES)})")
    try:
        return lire_trajectoire(spec)
    except ErreurTrajectoire as erreur:
        raise ErreurVehicule(str(erreur)) from erreur


def _nombre(section: str, nom: str, valeur: Any, av: Avertissements, *, positif: bool = False) -> float | None:
    """Une valeur numérique finie, ou ``None`` et un avertissement."""
    if valeur is None:
        av.ajouter(section, f"{nom} absent")
        return None
    try:
        x = float(valeur)
    except (TypeError, ValueError):
        av.ajouter(section, f"{nom} = {valeur!r} n'est pas un nombre, ignoré")
        return None
    if not math.isfinite(x) or (positif and x <= 0.0):
        av.ajouter(section, f"{nom} = {valeur!r} : {'un nombre > 0' if positif else 'un nombre fini'} est attendu")
        return None
    return x


def _modele(bloc: Any, av: Avertissements) -> dict[str, Any]:
    """La section ``modele`` : d'où vient ``calcul_aero`` et ses références. Absente : le modèle de ce dossier."""
    if bloc is None:
        return {}
    if not isinstance(bloc, Mapping):
        raise ErreurVehicule("modele : un dictionnaire est attendu (source, lref, sref…)")
    connues = {"source", "nom", "version", "lref", "sref", "xref", "domaines", "hors_domaine", "coefficients_en_plus",
               "verbose"}
    for cle in sorted(set(bloc) - connues):
        av.ajouter("modele", f"clé « {cle} » inconnue, ignorée (connues : {', '.join(sorted(connues))})")
    sortie = {k: v for k, v in bloc.items() if k in connues and v is not None}
    for cle in ("lref", "sref"):
        if cle in sortie and _nombre("modele", cle, sortie[cle], av, positif=True) is None:
            raise ErreurVehicule(f"modele.{cle} = {sortie[cle]!r} : un nombre > 0 est attendu")
    if "xref" in sortie and _nombre("modele", "xref", sortie["xref"], av) is None:
        raise ErreurVehicule(f"modele.xref = {sortie['xref']!r} : un nombre est attendu (m depuis le nez, négatif)")
    if "verbose" in sortie:
        sortie["verbose"] = _oui_non("modele.verbose", sortie["verbose"])
    domaines = sortie.get("domaines", {})
    if not isinstance(domaines, Mapping) or not all(_entier(k) for k in domaines):
        raise ErreurVehicule("modele.domaines : {numéro: nom} est attendu, par exemple {1: subsonique}")
    if "hors_domaine" in sortie:
        hors = sortie["hors_domaine"]
        hors = hors if isinstance(hors, list) else [hors]
        if not all(_entier(k) for k in hors):
            raise ErreurVehicule("modele.hors_domaine : un numéro de iDomai, ou une liste (vide : jamais hors domaine)")
        sortie["hors_domaine"] = [int(k) for k in hors]
    return sortie


def _oui_non(cle: str, x: Any) -> bool:
    """``oui`` / ``non`` : du texte pour YAML, qui ne reconnaît que ``yes``, ``no``, ``true``, ``false``."""
    texte = str(x).strip().lower()
    if texte in ("true", "oui", "yes", "1"):
        return True
    if texte in ("false", "non", "no", "0"):
        return False
    raise ErreurVehicule(f"{cle} = {x!r} : oui ou non est attendu")


def _entier(x: Any) -> bool:
    return not isinstance(x, bool) and (isinstance(x, int) or (isinstance(x, str) and x.strip().lstrip("-").isdigit()))


def _configurations(bloc: Any, av: Avertissements) -> dict[str, Configuration]:
    if not isinstance(bloc, Mapping) or not bloc:
        av.ajouter("configurations", "aucune configuration de masse : stabilité au CDG, équilibrage, "
                                     "manœuvrabilité, dynamique et performances sautés")
        return {}
    configs: dict[str, Configuration] = {}
    for nom, c in bloc.items():
        s = f"configurations.{nom}"
        if not isinstance(c, Mapping):
            av.ajouter(s, "un dictionnaire est attendu, configuration ignorée")
            continue
        masse = _nombre(s, "masse", c.get("masse"), av, positif=True)
        xg = _nombre(s, "xg_mm", c.get("xg_mm"), av)
        if masse is None or xg is None:
            av.ajouter(s, "masse et xg_mm sont indispensables : configuration ignorée")
            continue
        if xg > 0.0:
            av.ajouter(s, f"xg_mm = {xg:g} > 0 : le CDG serait devant le nez (origine au nez, x vers l'avant) : "
                          "configuration ignorée")
            continue
        yg = _nombre(s, "yg_mm", c.get("yg_mm", 0.0), av) or 0.0
        zg = _nombre(s, "zg_mm", c.get("zg_mm", 0.0), av) or 0.0
        ipropu = c.get("ipropu", 0)
        if ipropu not in (0, 1):
            av.ajouter(s, f"ipropu = {ipropu!r} : 0 ou 1 attendu, 0 pris")
            ipropu = 0
        pp = {k: _nombre(s, k, next((c[n] for n in (k, k.upper()) if c.get(n) is not None), 0.0), av) or 0.0
              for k in ("pp1", "pp2", "pp3")}
        inconnues = sorted(set(map(str, c)) - CLES_CONFIGURATION)
        if inconnues:
            av.ajouter(s, f"clé(s) {', '.join(inconnues)} inconnue(s), ignorée(s)")
        inerties = {k: c.get(k) for k in ("ixx", "iyy", "izz")}
        manquantes = [k for k, v in inerties.items() if v is None]
        if manquantes:
            av.ajouter(s, f"inertie(s) {', '.join(manquantes)} absente(s) : stabilité dynamique sautée pour elle")
            valeurs: dict[str, float | None] = dict.fromkeys(inerties)
        else:
            valeurs = {k: _nombre(s, k, v, av, positif=True) for k, v in inerties.items()}
        configs[str(nom)] = Configuration(
            nom=str(nom), libelle=str(c.get("libelle") or nom), masse=masse, xg_mm=xg, yg_mm=yg, zg_mm=zg,
            ipropu=int(ipropu), **valeurs, **pp, points_de_vol=_points_de_vol(s, c.get("points_de_vol"), av),
        )
    return configs


def _butees(bloc: Any, av: Avertissements) -> dict[str, float | None]:
    if not isinstance(bloc, Mapping):
        av.ajouter("gouvernes", "butées absentes : braquage d'équilibre non borné, nz max limité par le "
                                "seul domaine du modèle")
        return {"dm": None, "dn": None, "dl": None}
    return {k: _nombre("gouvernes", k, bloc.get(k), av, positif=True) for k in ("dm", "dn", "dl")}


def _nz_max(bloc: Any, av: Avertissements) -> float | None:
    if not isinstance(bloc, Mapping) or bloc.get("nz_max") is None:
        av.ajouter("structure", "nz_max absent : pas de limite structurale sur les cartes")
        return None
    return _nombre("structure", "nz_max", bloc.get("nz_max"), av, positif=True)


def _propulsion(bloc: Any, configs: Any, av: Avertissements) -> Propulsion | None:
    if not isinstance(bloc, Mapping):
        av.ajouter("propulsion", "absente : performances (Δv, Breguet, excès de poussée) sautées")
        return None
    valeurs = {k: _nombre("propulsion", k, bloc.get(k), av, positif=True) for k in ("poussee", "duree", "isp")}
    if None in valeurs.values():
        av.ajouter("propulsion", "incomplète : performances sautées")
        return None
    prop = Propulsion(**valeurs)  # type: ignore[arg-type]
    if isinstance(configs, Mapping) and {"PLEIN", "VIDE"} <= set(configs):
        try:
            ecart = float(configs["PLEIN"]["masse"]) - float(configs["VIDE"]["masse"])
        except (KeyError, TypeError, ValueError):
            return prop
        if abs(ecart - prop.masse_ergols) > 0.02 * prop.masse_ergols:
            av.ajouter("propulsion", f"masse PLEIN − VIDE = {ecart:.2f} kg, mais T·t/(Isp·g0) = "
                                     f"{prop.masse_ergols:.2f} kg : données incohérentes")
    return prop


def _cao(bloc: Any, dossier: Path, av: Avertissements) -> DeclarationCAO | None:
    if not isinstance(bloc, Mapping):
        av.ajouter("maquette", "pas de CAO : figures de stabilité sans silhouette")
        return None
    manquantes = [k for k in ("fichier", "axe_nez", "axe_haut") if not bloc.get(k)]
    if manquantes:
        av.ajouter("maquette", f"{', '.join(manquantes)} absent(s) : pas de silhouette")
        return None
    fichier = Path(bloc["fichier"])
    if not fichier.is_absolute():
        fichier = dossier / fichier
    if not fichier.is_file():
        av.ajouter("maquette", f"{fichier} introuvable : pas de silhouette")
        return None
    for cle in ("origine", "x_modele"):
        if cle in bloc:
            av.ajouter("maquette", f"{cle} ignoré : la pointe avant de la CAO est l'origine, le nez")
    return DeclarationCAO(
        fichier=fichier, axe_nez=str(bloc["axe_nez"]), axe_haut=str(bloc["axe_haut"]),
        unite=bloc.get("unite"),
        longueur_imposee=bloc.get("longueur_imposee"), longueur_attendue=bloc.get("longueur_attendue"),
    )


def plage(nom: str, spec: Any) -> np.ndarray:
    """``[a, b, …]``, ``{de, a, pas}`` (bornes comprises) ou ``{de, a, n}`` → tableau trié sans doublon."""
    if isinstance(spec, Mapping):
        if set(spec) not in ({"de", "a", "pas"}, {"de", "a", "n"}):
            raise ErreurVehicule(f"etude.{nom} : {{de, a, pas}} ou {{de, a, n}} attendu, lu {dict(spec)}")
        de, a = float(spec["de"]), float(spec["a"])
        if "pas" in spec:
            pas = float(spec["pas"])
            if pas <= 0 or a < de:
                raise ErreurVehicule(f"etude.{nom} : pas > 0 et de ≤ a attendus")
            valeurs = de + pas * np.arange(math.floor((a - de) / pas + 1e-9) + 1)
        else:
            valeurs = np.linspace(de, a, int(spec["n"]))
    else:
        valeurs = np.asarray(spec if isinstance(spec, list) else [spec], dtype=float)
    valeurs = np.unique(np.round(valeurs, 9))
    if valeurs.size == 0:
        raise ErreurVehicule(f"etude.{nom} : aucune valeur")
    return valeurs


def _grilles(bloc: Any, av: Avertissements) -> Grilles:
    if not isinstance(bloc, Mapping):
        av.ajouter("etude", "grilles absentes : valeurs par défaut")
        bloc = {}
    lu = {}
    for cle, defaut in GRILLES_DEFAUT.items():
        if cle not in bloc:
            av.ajouter("etude", f"{cle} absent : défaut {defaut}")
        lu[cle] = bloc.get(cle, defaut)
    connues = (*GRILLES_DEFAUT, *ETUDE_FACULTATIVES)
    for cle in bloc:
        if cle not in connues:
            av.ajouter("etude", f"clé « {cle} » inconnue, ignorée (connues : {', '.join(connues)})")
    bloc = {k: v for k, v in bloc.items() if v is not None}

    def avec_zero(cle: str) -> np.ndarray:
        """α, β et braquages passent par 0 : dérivées, écarts au braquage nul et gains s'y réfèrent."""
        valeurs = plage(cle, lu[cle] if cle in lu else bloc[cle])
        if 0.0 in valeurs:
            return valeurs
        av.ajouter("etude", f"{cle} : 0 ajouté à la grille (la valeur nulle sert de référence)")
        return np.unique(np.append(valeurs, 0.0))

    def liste(cle: str, defaut: Any) -> Any:
        """Une grille facultative, en tuple ; ``defaut`` tel quel si elle est absente."""
        return tuple(float(v) for v in plage(cle, bloc[cle])) if cle in bloc else defaut

    def nombre(cle: str, defaut: float, positif: bool = False) -> float:
        x = _nombre("etude", cle, bloc.get(cle, defaut), av, positif=positif)
        return defaut if x is None else x

    effet = bloc.get("effet_altitude", "auto")
    effet = {True: "oui", False: "non"}.get(effet, str(effet))  # YAML lit « oui » en texte, « yes » en booléen
    if effet not in ("auto", "oui", "non"):
        av.ajouter("etude", f"effet_altitude = {effet!r} : auto, oui ou non attendu, auto pris")
        effet = "auto"
    plage_eq = str(bloc.get("plage_equilibre", "toutes"))
    if plage_eq not in ("toutes", "principale"):
        av.ajouter("etude", f"plage_equilibre = {plage_eq!r} : toutes ou principale attendu, toutes pris")
        plage_eq = "toutes"
    return Grilles(
        mach=plage("mach", lu["mach"]),
        mach_polaires=tuple(float(v) for v in plage("mach_polaires", lu["mach_polaires"])),
        altitudes=tuple(float(v) for v in plage("altitudes", lu["altitudes"])),
        altitude_carte=plage("altitude_carte", lu["altitude_carte"]),
        alpha=avec_zero("alpha"),
        beta=avec_zero("beta"),
        braquage=avec_zero("braquage"),
        n_tirage=int(lu["n_tirage"]),
        graine=int(lu["graine"]),
        alpha_derapage=liste("alpha_derapage", (0.0, 5.0, 10.0)),
        braquage_dn=avec_zero("braquage_dn") if "braquage_dn" in bloc else None,
        braquage_dl=avec_zero("braquage_dl") if "braquage_dl" in bloc else None,
        braquage_polaires=liste("braquage_polaires", None),
        alpha_braquage=liste("alpha_braquage", (0.0, 5.0, 10.0)), beta_braquage=liste("beta_braquage", (0.0, 5.0)),
        alpha_lacet=nombre("alpha_lacet", 5.0),
        alpha_equilibre=plage("alpha_equilibre", bloc["alpha_equilibre"]) if "alpha_equilibre" in bloc else None,
        tolerance_equilibre=nombre("tolerance_equilibre", 1e-6, positif=True),
        altitude_reference=nombre("altitude_reference", 0.0), effet_altitude=effet,
        alpha_effets=liste("alpha_effets", (0.0, 5.0, 10.0)),
        pp=tuple((k, liste(k, ())) for k in ("pp1", "pp2", "pp3") if k in bloc),
        mach_dispersions=liste("mach_dispersions", None),
        plage_equilibre=plage_eq, pas_derivee=nombre("pas_derivee", 0.5, positif=True),
    )
