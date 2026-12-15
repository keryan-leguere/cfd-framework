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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import yaml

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

    def reduites(self) -> Grilles:
        """Les mêmes grilles, clairsemées : le mode ``--rapide`` (essais, tests)."""
        def un_sur(t: np.ndarray, k: int) -> np.ndarray:
            garde = np.append(t[::k], t[-1])
            return np.unique(np.append(garde, 0.0) if 0.0 in t else garde)  # le zéro reste

        return Grilles(
            mach=un_sur(self.mach, 4), mach_polaires=self.mach_polaires[::2],
            altitudes=self.altitudes[::2], altitude_carte=un_sur(self.altitude_carte, 5),
            alpha=un_sur(self.alpha, 4), beta=un_sur(self.beta, 4), braquage=un_sur(self.braquage, 5),
            n_tirage=min(self.n_tirage, 12), graine=self.graine, alpha_derapage=self.alpha_derapage[:2],
            braquages_extremes=True,
        )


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

    @property
    def butee_dm(self) -> float | None:
        return self.butees.get("dm")


# --------------------------------------------------------------------------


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
    connues = {"nom", "modele", "configurations", "gouvernes", "structure", "propulsion", "maquette", "etude"}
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
    )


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
    connues = {"source", "nom", "version", "lref", "sref", "xref", "domaines", "coefficients_en_plus"}
    for cle in sorted(set(bloc) - connues):
        av.ajouter("modele", f"clé « {cle} » inconnue, ignorée (connues : {', '.join(sorted(connues))})")
    sortie = {k: v for k, v in bloc.items() if k in connues and v is not None}
    for cle in ("lref", "sref"):
        if cle in sortie and _nombre("modele", cle, sortie[cle], av, positif=True) is None:
            raise ErreurVehicule(f"modele.{cle} = {sortie[cle]!r} : un nombre > 0 est attendu")
    if "xref" in sortie and _nombre("modele", "xref", sortie["xref"], av) is None:
        raise ErreurVehicule(f"modele.xref = {sortie['xref']!r} : un nombre est attendu (m depuis le nez, négatif)")
    domaines = sortie.get("domaines", {})
    if not isinstance(domaines, Mapping) or not all(isinstance(k, int) for k in domaines):
        raise ErreurVehicule("modele.domaines : {numéro: nom} est attendu, par exemple {1: subsonique}")
    return sortie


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
        inerties = {k: c.get(k) for k in ("ixx", "iyy", "izz")}
        manquantes = [k for k, v in inerties.items() if v is None]
        if manquantes:
            av.ajouter(s, f"inertie(s) {', '.join(manquantes)} absente(s) : stabilité dynamique sautée pour elle")
            valeurs: dict[str, float | None] = dict.fromkeys(inerties)
        else:
            valeurs = {k: _nombre(s, k, v, av, positif=True) for k, v in inerties.items()}
        configs[str(nom)] = Configuration(
            nom=str(nom), libelle=str(c.get("libelle") or nom), masse=masse, xg_mm=xg, yg_mm=yg, zg_mm=zg,
            ipropu=int(ipropu), **valeurs,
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

    def avec_zero(cle: str) -> np.ndarray:
        """α, β et braquages passent par 0 : dérivées, écarts au braquage nul et gains s'y réfèrent."""
        valeurs = plage(cle, lu[cle])
        if 0.0 in valeurs:
            return valeurs
        av.ajouter("etude", f"{cle} : 0 ajouté à la grille (la valeur nulle sert de référence)")
        return np.unique(np.append(valeurs, 0.0))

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
        alpha_derapage=tuple(float(v) for v in plage("alpha_derapage", bloc.get("alpha_derapage", [0.0, 5.0, 10.0]))),
    )
