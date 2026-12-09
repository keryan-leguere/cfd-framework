"""Le modèle aéro vu de Python : la surcouche propre à ce code.

    from modele_aero import ModeleAero

    modele = ModeleAero()                              # charge aerolib, rien d'autre
    sortie = modele.calcul_aero(df)                    # paramètres standard → sorties (tirage neutre)
    sortie = modele.calcul_aero(df, n_tirage=300)      # 300 tirages × chaque ligne de df
    sortie = modele.calcul_aero(df, 300, i_disp=1)     # idem, la dispersion demandée explicitement
    modele.calcul_aero(df, csv="resultats.csv")        # idem, et écrit en CSV
    brut = modele.calcul_aero_elementaire(df_f)        # arguments Fortran tels quels → sorties + sondes
    plat = modele.vers_cfd_dispersion(sortie)          # la sortie au format de cfd-dispersion
    modele.lire("aertab.tcx")                          # une table, telle que le code la voit

Deux niveaux :

- ``calcul_aero_elementaire(df)`` : une colonne par argument de AERINI, AERCFG,
  AERDSP et AERCAL, dans les unités et conventions du Fortran (CDG en m en axes
  corps FRD, ``ipropu`` 0/1, ``xref`` … ``lref``, ``biaicx``). Rien entre le code
  et l'appelant : c'est par là que passe la validation. Les arguments des phases
  d'init sont facultatifs : absents, ou vides sur une ligne, ils prennent
  ``defauts_init()`` ; ceux de AERCAL restent obligatoires.
- ``calcul_aero(df)`` : les paramètres tels qu'on les donne d'habitude
  (``PARAMETRES`` : Mach, altitude, incidence, dérapage, braquages, propulsion,
  paramètres propulsifs, vitesses angulaires, CDG), convertis en arguments
  élémentaires par ``vers_elementaire``, puis les sorties complétées par
  ``completer_sorties`` : atmosphère standard, vitesse et pression dynamique,
  amortissement, coefficients totaux, **efforts** (forces et moments, N et N·m),
  domaine ``idomai``, nom et version du modèle, état lisible de IERR. C'est là
  qu'on ajoute toute grandeur à retrouver dans le vecteur de sortie.

**Ce que la surcouche ajoute au Fortran**, et qui est donc à elle :

- l'atmosphère standard (``atmosphere_isa``), pour passer du Mach et de
  l'altitude à la vitesse et à la pression dynamique ;
- l'amortissement (``amortissement.yaml``, ``FICHIER_AMORTISSEMENT``) : le
  Fortran n'a pas de dérivées dynamiques, la surcouche ajoute
  ``clp·p* ; cmq·q* + cmap·α̇* ; cnr·r* + cnbp·β̇*`` à ses moments ;
- les efforts dimensionnels, avec ``SREF`` et la longueur de référence ``lref`` ;
- le **domaine** du point (``DOMAINES``, ``BORNES_PARAMETRES``) : ``idomai`` = 1
  subsonique, 2 transsonique, 3 supersonique, 0 hors domaine de validité.

``dl``, ``pp1``, ``pp2``, ``pp3`` sont acceptés (l'interface standard les a)
mais ce code ne les utilise pas : une valeur non nulle donne un avertissement
(``PARAMETRES_IGNORES``).

**Valeurs par défaut** : celles de AERINI et AERCFG sont dans
``defauts_init.yaml`` (``FICHIER_DEFAUTS``, une section par phase) ; celles de
AERDSP n'y sont pas : c'est le **tirage neutre** que cfd-dispersion calcule
depuis les lois et leur convention (biais 0 et facteur 1 en ``lineaire``).

**Dispersions** (AERDSP) — propres à ce code, ``ModeleF2py`` n'en sait rien.
Les lois sont dans ``lois_dispersion.yaml`` (``FICHIER_LOIS``) : une par
coefficient, au format de cfd-dispersion, avec les arguments Fortran qui en
reçoivent le biais (``arg_biais``, ``null`` : facteur seul) et le facteur
(``arg_fe``). Le code applique ``c' = B + F · c`` à chaque valeur lue dans une
table, juste après sa sonde de table (``valid_tab_*``). Deux sondes encadrent la
dispersion : ``valid_dsp_<c>_nom``, la valeur **juste avant** (la nominale), puis
``valid_dsp_<c>``, la valeur dispersée. Ici la nominale est la valeur lue ; dans
un autre code un calcul peut s'intercaler entre la table et la dispersion, et
c'est la nominale qui sert de référence. Leurs noms : ``SONDE_NOMINALE`` et
``SONDE_DISPERSEE`` (``{c}`` = le coefficient en minuscules),
``sondes_dispersion()`` les donne coefficient par coefficient.

``calcul_aero(df, n_tirage)`` tire ``n_tirage`` jeux de biais et facteurs **hors
du modèle** (cfd-dispersion, ``graine``, ``methode``) et rejoue **chaque** ligne
de ``df`` pour chacun : 6 points de vol × 300 tirages = 1 800 lignes, le même
tirage à tous les points (ce que cfd-dispersion appelle un plan croisé). Le
tirage n'est écrit qu'une fois, dans les arguments ``bcx`` … ``fdcmg`` qu'il
remplit, plus son numéro, colonne ``tirage`` (0 … n−1). Sans ``n_tirage``, un
seul tirage, neutre, numéro 0. ``vers_cfd_dispersion(sortie)`` renomme ces
arguments en ``<COEFF>_Biais`` / ``<COEFF>_FE``, la forme que lisent
``valider_lot`` et les figures de cfd-dispersion.

Rien n'y est obligatoire : sans ``FICHIER_LOIS`` (``None``), pas de
dispersion du tout ; le COMMON /PRBDSP/ est une sonde comme les autres, son
absence n'est qu'un avertissement.

Pour un autre code : garder la forme, réécrire ``vers_elementaire`` et
``completer_sorties``, les deux YAML (OUTILS/generer_yaml_defauts.py,
OUTILS/generer_yaml_lois.py).
"""

from __future__ import annotations

import importlib
import math
import warnings
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar, NamedTuple

import numpy as np
import pandas as pd
from modele_f2py import ErreurModele, ModeleF2py, ecrire_csv

# Codes IERR de AERCAL (SOURCES/aero_modele.f)
IERR_NOMINAL = 0
IERR_NON_INITIALISE = 1
IERR_HORS_DOMAINE = 2
IERR_IPROPU = 3
ETATS = {
    IERR_NOMINAL: "nominal",
    IERR_NON_INITIALISE: "non initialisé (AERINI absente ou refusée)",
    IERR_HORS_DOMAINE: "hors grille (saturé ou extrapolé)",
    IERR_IPROPU: "ipropu invalide",
}

#: Domaine d'un point hors de ``BORNES_PARAMETRES``, ou que le code n'a pas calculé nominalement.
IDOMAI_HORS = 0
NOM_HORS_DOMAINE = "hors domaine"

# Atmosphère standard (ISA 1976, altitude géopotentielle) : constantes et couches jusqu'à 47 km
G0 = 9.80665  # m/s²
R_AIR = 287.05287  # J/(kg·K)
GAMMA = 1.4
#: (base de la couche (m), gradient de température (K/m)), de bas en haut
COUCHES_ISA = ((0.0, -0.0065), (11000.0, 0.0), (20000.0, 0.001), (32000.0, 0.0028), (47000.0, 0.0))
T_SOL, P_SOL = 288.15, 101325.0


def _bases_isa() -> tuple[tuple[float, float, float, float], ...]:
    """(base, gradient, température, pression) de chaque couche, en remontant depuis le sol."""
    bases = []
    t, p = T_SOL, P_SOL
    for i, (h0, a) in enumerate(COUCHES_ISA):
        bases.append((h0, a, t, p))
        if i + 1 < len(COUCHES_ISA):
            h1 = COUCHES_ISA[i + 1][0]
            t1 = t + a * (h1 - h0)
            p = p * (t1 / t) ** (-G0 / (a * R_AIR)) if a != 0.0 else p * math.exp(-G0 * (h1 - h0) / (R_AIR * t))
            t = t1
    return tuple(bases)


BASES_ISA = _bases_isa()


def atmosphere_isa(altitude: Any) -> dict[str, np.ndarray]:
    """Atmosphère standard à l'altitude géopotentielle ``altitude`` (m, de 0 à 51 km).

    Rend ``temperature`` (K), ``pression`` (Pa), ``rho`` (kg/m³) et ``son`` (vitesse du
    son, m/s), en tableaux. Hors de [0, 51 000 m] : erreur, jamais une extrapolation.
    """
    h = np.atleast_1d(np.asarray(altitude, dtype=float))
    if not np.all(np.isfinite(h)) or h.min() < 0.0 or h.max() > 51000.0:
        raise ErreurModele(f"altitude hors de [0, 51 000] m (atmosphère standard) : {h.min():g} … {h.max():g}")
    bases = np.array([b[0] for b in BASES_ISA])
    i = np.clip(np.searchsorted(bases, h, side="right") - 1, 0, len(BASES_ISA) - 1)
    h0, a, t0, p0 = (np.array([b[k] for b in BASES_ISA])[i] for k in range(4))
    t = t0 + a * (h - h0)
    with np.errstate(divide="ignore", invalid="ignore"):
        gradient = p0 * (t / t0) ** (-G0 / (np.where(a == 0.0, 1.0, a) * R_AIR))
    isotherme = p0 * np.exp(-G0 * (h - h0) / (R_AIR * t0))
    p = np.where(a == 0.0, isotherme, gradient)
    return {"temperature": t, "pression": p, "rho": p / (R_AIR * t), "son": np.sqrt(GAMMA * R_AIR * t)}


#: Colonne du numéro de tirage, celle qu'attend cfd-dispersion (``COLONNE_NUMERO``).
COLONNE_TIRAGE = "tirage"
#: Clés propres au modèle dans une loi du YAML, ôtées avant cfd-dispersion.
CLES_ARGUMENTS = ("arg_biais", "arg_fe")


class Lois(NamedTuple):
    """Le YAML des lois, lu : convention, lois au format cfd-dispersion, correspondance, corrélation."""

    convention: str
    table: dict[str, dict[str, float]]
    #: coefficient → (argument biais | None, argument facteur)
    correspondance: dict[str, tuple[str | None, str]]
    correlation: Any = None


class ModeleAero(ModeleF2py):
    """AERINI, AERCFG, AERDSP puis AERCAL, et la surcouche ``calcul_aero``."""

    BIBLIOTHEQUE: ClassVar[str] = "aerolib"
    DOSSIER: ClassVar[str | Path | None] = Path(__file__).resolve().parent
    PHASES_INIT: ClassVar[tuple[str, ...]] = ("aerini", "aercfg", "aerdsp")  # constantes, configuration, dispersions
    PHASE_CALCUL: ClassVar[str] = "aercal"
    # COMMON /PROBE/ (SOURCES/aero_probe.inc) : valid_tab_cx … valid_tab_dcxb, lus dans les tables ;
    # COMMON /PRBDSP/ : valid_dsp_cx_nom, valid_dsp_cx … valid_dsp_dcmg, avant puis après dispersion
    SONDES: ClassVar[tuple[str, ...]] = ("probe", "prbdsp")
    #: Les sondes qui encadrent la dispersion d'un coefficient (``{c}`` : son nom en minuscules) :
    #: la valeur nominale juste avant, puis la valeur dispersée. À adapter aux noms de votre code.
    SONDE_NOMINALE: ClassVar[str] = "valid_dsp_{c}_nom"
    SONDE_DISPERSEE: ClassVar[str] = "valid_dsp_{c}"

    NOM: ClassVar[str] = "MODELE_AERO"
    VERSION: ClassVar[str] = "1.0"

    #: Paramètres de ``calcul_aero`` et leur sens : l'interface standard, toutes obligatoires.
    PARAMETRES: ClassVar[dict[str, str]] = {
        "mach":        "nombre de Mach",
        "alpha":       "incidence (deg)",
        "beta":        "dérapage (deg)",
        "altitude":    "altitude géopotentielle, atmosphère standard (m)",
        "dl":          "braquage en roulis (deg)",
        "dm":          "braquage en tangage (deg)",
        "dn":          "braquage en lacet (deg)",
        "ipropu":      "propulsion : 0 éteinte, 1 allumée",
        "pp1":         "paramètre propulsif 1",
        "pp2":         "paramètre propulsif 2",
        "pp3":         "paramètre propulsif 3",
        "p":           "vitesse de roulis, axes corps FRD (deg/s)",
        "q":           "vitesse de tangage, axes corps FRD (deg/s)",
        "r":           "vitesse de lacet, axes corps FRD (deg/s)",
        "alpha_point": "dérivée de l'incidence (deg/s)",
        "beta_point":  "dérivée du dérapage (deg/s)",
        "xg_mm":       "CDG, axes corps FLU : x vers l'avant (mm)",
        "yg_mm":       "CDG, axes corps FLU : y vers la gauche (mm)",
        "zg_mm":       "CDG, axes corps FLU : z vers le haut (mm)",
    }
    #: Paramètres de l'interface standard que ce code n'utilise pas : acceptés, et une valeur
    #: non nulle donne un avertissement (le résultat ne dépend pas d'eux).
    PARAMETRES_IGNORES: ClassVar[tuple[str, ...]] = ("dl", "pp1", "pp2", "pp3")
    #: Les ``PARAMETRES`` au point de ``DEFAUTS_CALCUL`` (``vers_elementaire`` les y
    #: ramène, OUTILS/generer_yaml_calcul_aero.py le vérifie) : **jamais utilisées pour
    #: calculer**, c'est le point de référence du YAML de ``calcul_aero`` (exemple_pdv.yaml).
    DEFAUTS_PARAMETRES: ClassVar[dict[str, Any]] = {
        "mach":        0.8,
        "alpha":       0.0,
        "beta":        0.0,
        "altitude":    0.0,
        "dl":          0.0,
        "dm":          0.0,
        "dn":          0.0,
        "ipropu":      0,
        "pp1":         0.0,
        "pp2":         0.0,
        "pp3":         0.0,
        "p":           0.0,
        "q":           0.0,
        "r":           0.0,
        "alpha_point": 0.0,
        "beta_point":  0.0,
        "xg_mm":       1200.0,
        "yg_mm":       0.0,
        "zg_mm":       0.0,
    }
    #: Domaine de validité de chaque paramètre standard, (min, max) bornes comprises, ``None`` :
    #: pas de borne. Un point hors de ces bornes a ``idomai`` = 0 (``IDOMAI_HORS``).
    BORNES_PARAMETRES: ClassVar[dict[str, tuple[float | None, float | None]]] = {
        "mach":        (   0.3,     2.0),
        "alpha":       ( -20.0,    20.0),
        "beta":        ( -10.0,    10.0),
        "altitude":    (   0.0, 20000.0),
        "dl":          ( -20.0,    20.0),
        "dm":          ( -20.0,    20.0),
        "dn":          ( -20.0,    20.0),
        "ipropu":      (     0,       1),
        "pp1":         (  None,    None),
        "pp2":         (  None,    None),
        "pp3":         (  None,    None),
        "p":           (-360.0,   360.0),
        "q":           (-360.0,   360.0),
        "r":           (-360.0,   360.0),
        "alpha_point": (-180.0,   180.0),
        "beta_point":  (-180.0,   180.0),
        "xg_mm":       (1000.0,  1400.0),
        "yg_mm":       ( -50.0,    50.0),
        "zg_mm":       ( -50.0,    50.0),
    }
    #: Les domaines du modèle, ``idomai → (nom, {paramètre: (min, max)})`` : un point est dans
    #: un domaine si chaque paramètre nommé vérifie min ≤ x < max (``None`` : pas de borne). Un
    #: point dans aucun, ou hors de ``BORNES_PARAMETRES``, ou que le code n'a pas calculé
    #: nominalement (``ierr`` ≠ 0) : ``idomai`` = 0. Deux domaines qui se recouvrent : erreur.
    DOMAINES: ClassVar[dict[int, tuple[str, dict[str, tuple[float | None, float | None]]]]] = {
        1: ("subsonique",   {"mach": (None, 0.8)}),
        2: ("transsonique", {"mach": (0.8,  1.2)}),
        3: ("supersonique", {"mach": (1.2,  None)}),
    }
    #: Section de référence des coefficients (m²) : le maître-couple d'un diamètre de 0,2 m, la
    #: longueur de référence ``lref`` de AERINI (``defauts_init.yaml``).
    SREF: ClassVar[float] = math.pi * 0.2**2 / 4.0
    #: Dérivées d'amortissement, par radian, en fonction du Mach ; ``None`` : pas d'amortissement
    #: (des vitesses angulaires non nulles sont alors refusées).
    FICHIER_AMORTISSEMENT: ClassVar[str | Path | None] = "amortissement.yaml"
    #: Les dérivées d'amortissement, dans l'ordre du YAML : (nom, moment, vitesse réduite).
    DERIVEES_AMORTISSEMENT: ClassVar[tuple[tuple[str, str, str], ...]] = (
        ("clp", "cl", "p"), ("cmq", "cm", "q"), ("cmap", "cm", "alpha_point"),
        ("cnr", "cn", "r"), ("cnbp", "cn", "beta_point"),
    )
    #: Valeurs par défaut des phases d'init AERINI et AERCFG (une section par phase) : le
    #: point de référence des moments des tables (m, FRD), leur longueur de référence (m),
    #: le biais de configuration sur CX. AERDSP n'y est pas : tirage neutre (voir FICHIER_LOIS).
    FICHIER_DEFAUTS: ClassVar[str | Path | None] = "defauts_init.yaml"
    #: Lois de dispersion (format cfd-dispersion) et arguments de AERDSP qu'elles remplissent ;
    #: ``None`` : pas de dispersion.
    FICHIER_LOIS: ClassVar[str | Path | None] = "lois_dispersion.yaml"
    #: Phase de calcul (AERCAL) : **jamais utilisées pour calculer** (un point de vol
    #: s'écrit en entier). C'est le point où une table ne pilote pas l'argument, repris
    #: tel quel par la validation (VALIDATION/tables_modele.py) : CDG au point de
    #: référence, donc rien à transporter ; propulsion éteinte, gouvernes au neutre.
    DEFAUTS_CALCUL: ClassVar[dict[str, Any]] = {
        "mach":   0.8,
        "alpha":  0.0,
        "beta":   0.0,
        "xg":     1.2,
        "yg":     0.0,
        "zg":     0.0,
        "ipropu": 0,
        "dm":     0.0,
        "dn":     0.0,
    }
    #: Domaine de chaque argument de AERCAL, (min, max), dans les conventions du Fortran :
    #: les grilles des tables pour les angles et le Mach, une plage de centrage pour le
    #: CDG (m, FRD). Bornes entières = argument entier (``ipropu``). C'est ce que
    #: ``--combinaisons N`` discrétise (``combinaisons(N)``) : alpha en 3 → -20, 0, 20.
    BORNES: ClassVar[dict[str, tuple[Any, Any]]] = {
        "mach":   (  0.3,   2.0),
        "alpha":  (-20.0,  20.0),
        "beta":   (-10.0,  10.0),
        "xg":     (  1.0,   1.4),
        "yg":     (-0.05,  0.05),
        "zg":     (-0.05,  0.05),
        "ipropu": (    0,     1),
        "dm":     (-20.0,  20.0),
        "dn":     (-20.0,  20.0),
    }
    #: Combinaisons par défaut de la validation (``--combinaisons`` sans nombre) : chaque
    #: nœud de chaque table rejoué pour le produit de ces valeurs, sur les entrées que la
    #: table ne pilote pas. Valeurs dans ``BORNES``, en nombre libre par argument.
    COMBINAISONS: ClassVar[dict[str, list[Any]]] = {
        "alpha":  [-5.0, 0.0, 5.0],
        "beta":   [-5.0, 0.0, 5.0],
        "xg":     [1.0, 1.4],
        "ipropu": [0, 1],
        "dm":     [-10.0, 0.0, 10.0],
    }

    def __init__(
        self,
        bibliotheque: ModuleType | str | None = None,
        dossier: str | Path | None = None,
        *,
        sondes: bool | None = None,
    ) -> None:
        # Sans argument : aerolib, à côté de ce fichier. Les deux premiers ne servent
        # qu'à charger une autre compilation (aerolib_o3…) ; l'init Fortran est faite par le calcul.
        # sondes : None = les COMMON de SONDES présents (un absent : avertissement), True = tous
        # exigés, False = aucun lu (ModeleF2py). /PRBDSP/ absent ne gêne donc aucun calcul.
        super().__init__(bibliotheque, dossier, sondes=sondes)
        self._verifier_dispersion()
        self.verifier_surcouche()

    def _verifier_dispersion(self) -> None:
        """Les arguments des lois contre ceux des phases d'init du module."""
        lois = self.lire_lois()
        if lois is None:
            return
        intrus = sorted(set(self.arguments_dispersion) - set(self.arguments_init))
        if intrus:
            raise ErreurModele(f"{self.FICHIER_LOIS} : {', '.join(intrus)} n'est pas un argument des phases "
                               f"d'init ({', '.join(self.arguments_init) or 'aucun'})")

    # -- dispersions : tout ce qui touche aux tirages, ici seulement -----------

    @classmethod
    def lire_lois(cls) -> Lois | None:
        """Le YAML ``FICHIER_LOIS`` lu et vérifié, sans cfd-dispersion ; ``None`` sans fichier.

        Vérifié : convention, une section ``lois``, ``arg_fe`` et ``arg_biais`` sur chaque
        loi, aucun argument deux fois, ``arg_biais: null`` seulement avec un biais nul.
        Le format des lois lui-même est celui de cfd-dispersion, qui le vérifie au tirage.
        """
        if not cls.FICHIER_LOIS:
            return None
        chemin = cls.chemin_fichier(cls.FICHIER_LOIS)
        if not chemin.is_file():
            raise ErreurModele(f"{cls.__name__}.FICHIER_LOIS : {chemin} introuvable "
                               "(OUTILS/generer_yaml_lois.py l'écrit ; None : pas de dispersion)")
        texte = chemin.read_text(encoding="utf-8")
        cle = (cls.__qualname__, str(chemin), texte)
        if cle not in _LOIS_LUES:
            _LOIS_LUES[cle] = _lire_lois(texte, chemin)
        return _LOIS_LUES[cle]

    @classmethod
    def correspondance(cls) -> dict[str, tuple[str | None, str]]:
        """Coefficient → (argument biais | None, argument facteur), lu dans les lois ; vide sans lois."""
        lois = cls.lire_lois()
        return dict(lois.correspondance) if lois else {}

    @classmethod
    def sondes_dispersion(cls) -> dict[str, tuple[str, str]]:
        """Coefficient → (sonde de la valeur nominale juste avant dispersion, sonde de la valeur dispersée)."""
        return {c: (cls.SONDE_NOMINALE.format(c=c.lower()), cls.SONDE_DISPERSEE.format(c=c.lower()))
                for c in cls.correspondance()}

    @property
    def arguments_dispersion(self) -> tuple[str, ...]:
        """Les arguments d'init que les lois remplissent, biais puis facteur, coefficient après coefficient."""
        return tuple(n for b, f in self.correspondance().values() for n in (b, f) if n is not None)

    @classmethod
    def lois(cls) -> Any:
        """Les lois lues par cfd-dispersion (``charger_lois``) : un ``JeuDeLois``."""
        lois = cls.lire_lois()
        if lois is None:
            raise ErreurModele(f"{cls.__name__} n'a pas de lois de dispersion (FICHIER_LOIS = None)")
        return _dispersion().charger_lois(lois.table, correlation=lois.correlation)

    @classmethod
    def convention(cls) -> str:
        """La relation que le code applique, lue dans les lois (``lineaire`` : c' = B + F · c)."""
        lois = cls.lire_lois()
        if lois is None:
            raise ErreurModele(f"{cls.__name__} n'a pas de lois de dispersion (FICHIER_LOIS = None)")
        return lois.convention

    @classmethod
    def colonnes_du_tirage(cls, tirage: Mapping[str, Mapping[str, float]]) -> dict[str, float]:
        """Un tirage ``{coeff: {"Biais": b, "FE": f}}`` (complet) → ``{argument: valeur}`` de AERDSP.

        Refusés : un coefficient hors des lois, un coefficient des lois absent du
        tirage, un biais non nul là où le code n'a qu'un facteur, un tirage fait dans
        une autre convention que celle des lois.
        """
        correspondance = cls.correspondance()
        conv = getattr(tirage, "convention", None)
        nom_conv = getattr(conv, "nom", conv)
        if nom_conv is not None and nom_conv != cls.convention():
            raise ErreurModele(f"tirage en convention {nom_conv!r}, le code applique {cls.convention()!r}")
        inconnus = sorted(set(tirage) - set(correspondance))
        manquants = sorted(set(correspondance) - set(tirage))
        if inconnus or manquants:
            raise ErreurModele("tirage : " + " ; ".join(
                m for m in (f"{', '.join(inconnus)} hors des lois" if inconnus else "",
                            f"{', '.join(manquants)} manquant(s)" if manquants else "") if m))
        args: dict[str, float] = {}
        for coeff, (arg_biais, arg_fe) in correspondance.items():
            biais = float(tirage[coeff].get("Biais", 0.0))
            if arg_biais is None:
                if biais != 0.0:
                    raise ErreurModele(f"tirage[{coeff!r}] : biais {biais!r}, le code n'a qu'un facteur "
                                       "d'échelle pour ce coefficient")
            else:
                args[arg_biais] = biais
            args[arg_fe] = float(tirage[coeff]["FE"])
        return args

    @classmethod
    def defauts_init(cls) -> dict[str, Any]:
        """Les valeurs d'init du YAML (AERINI, AERCFG), plus celles de AERDSP : le **tirage neutre**.

        Le tirage neutre est celui que cfd-dispersion résout depuis les lois et leur
        convention (biais 0, facteur 1 en ``lineaire``) : rien à écrire à la main.
        Calculé une fois par contenu des deux fichiers.
        """
        defauts = super().defauts_init()
        lois = cls.lire_lois()
        if lois is None:
            return defauts
        deja = sorted(set(defauts) & {n for b, f in lois.correspondance.values() for n in (b, f) if n})
        if deja:
            raise ErreurModele(f"{', '.join(deja)} : valeur écrite dans les défauts d'init et tirée des lois — "
                               "les retirer de FICHIER_DEFAUTS (le tirage neutre les remplit)")
        cle = (cls.__qualname__, repr(lois))
        if cle not in _NEUTRES:
            cd = _dispersion()
            neutre = cd.tirage_neutre(cd.charger_lois(lois.table), convention_=lois.convention)
            _NEUTRES[cle] = cls.colonnes_du_tirage(neutre)
        return {**defauts, **_NEUTRES[cle]}

    def _avec_tirages(self, entrees: pd.DataFrame, n_tirage: int | None, graine: int | None,
                      methode: str) -> pd.DataFrame:
        """Les lignes de ``entrees`` × les tirages, colonnes de AERDSP et ``tirage`` posées.

        ``n_tirage=None`` : un seul tirage, neutre (les arguments absents prendront
        ``defauts_init()``), numéro 0. Sinon ``n_tirage`` tirages des lois, chaque
        ligne rejouée pour chacun, tirage en boucle externe (les phases d'init ne
        sont rappelées qu'au changement de tirage).
        """
        if self.lire_lois() is None:
            if n_tirage is not None:
                raise ErreurModele(f"{type(self).__name__} n'a pas de dispersion (FICHIER_LOIS = None) : "
                                   "n_tirage impossible")
            return entrees
        if n_tirage is None:
            if COLONNE_TIRAGE in entrees.columns:
                return entrees
            return entrees.assign(**{COLONNE_TIRAGE: 0})
        if isinstance(n_tirage, bool) or not isinstance(n_tirage, int) or n_tirage < 1:
            raise ErreurModele(f"n_tirage = {n_tirage!r} : un entier ≥ 1 est attendu (None : tirage neutre)")
        deja = [n for n in (*self.arguments_dispersion, COLONNE_TIRAGE) if n in entrees.columns]
        if deja:
            raise ErreurModele(f"colonne(s) {', '.join(deja)} déjà présente(s) : le tirage se donne par "
                               "n_tirage ou par les colonnes, pas les deux")
        lot = _dispersion().tirer_lot(self.lois(), n_tirage, graine=graine, convention_=self.convention(),
                                      methode=methode)
        base = entrees.reset_index(drop=True)
        blocs = [base.assign(**self.colonnes_du_tirage(t), **{COLONNE_TIRAGE: t.numero}) for t in lot]
        return pd.concat(blocs, ignore_index=True)

    def vers_cfd_dispersion(self, sortie: pd.DataFrame, *, sondes: bool | None = None) -> pd.DataFrame:
        """La sortie au format de cfd-dispersion (``valider_lot``, ``lire_sortie_modele``, figures).

        Les arguments de AERDSP sont **renommés** ``<COEFF>_Biais`` / ``<COEFF>_FE``
        (``<COEFF>_Biais`` vaut 0 pour un coefficient à facteur seul) ; ``tirage``
        reste. Avec les sondes (``sondes_dispersion()``), ``<COEFF>`` = la valeur
        dispersée et ``<COEFF>_nominal`` = la valeur nominale juste avant la
        dispersion. ``sondes`` : ``None`` (défaut) les ajoute pour chaque coefficient
        dont la sortie a les deux sondes ; ``True`` les exige toutes (erreur qui
        nomme celles qui manquent) ; ``False`` ne les ajoute pas. Les lois ne sont
        pas recopiées : ``lois()`` les donne.
        """
        correspondance = self.correspondance()
        if not correspondance:
            raise ErreurModele(f"{type(self).__name__} n'a pas de dispersion (FICHIER_LOIS = None)")
        manquantes = [n for n in (*self.arguments_dispersion, COLONNE_TIRAGE) if n not in sortie.columns]
        if manquantes:
            raise ErreurModele(f"colonne(s) absente(s) de la sortie : {', '.join(manquantes)} "
                               "(une sortie de calcul_aero / calcul_aero_elementaire est attendue)")
        paires = self.sondes_dispersion()
        if sondes:
            absentes = [n for paire in paires.values() for n in paire if n not in sortie.columns]
            if absentes:
                presentes = sorted(c for c in sortie.columns if c.startswith("valid_"))
                raise ErreurModele(
                    f"sonde(s) de dispersion absente(s) de la sortie : {', '.join(absentes)} "
                    f"(noms attendus : SONDE_NOMINALE = {self.SONDE_NOMINALE!r}, SONDE_DISPERSEE = "
                    f"{self.SONDE_DISPERSEE!r} ; sondes présentes : {', '.join(presentes) or 'aucune'})")
        renommer: dict[str, str] = {}
        plat = sortie.copy()
        for coeff, (arg_biais, arg_fe) in correspondance.items():
            if arg_biais is None:
                plat[f"{coeff}_Biais"] = 0.0
            else:
                renommer[arg_biais] = f"{coeff}_Biais"
            renommer[arg_fe] = f"{coeff}_FE"
            nom, dsp = paires[coeff]
            if sondes is not False and nom in sortie.columns and dsp in sortie.columns:
                plat[coeff] = sortie[dsp]
                plat[f"{coeff}_nominal"] = sortie[nom]
        return plat.rename(columns=renommer)

    # -- niveau élémentaire : le Fortran tel quel ----------------------------

    def calcul_aero_elementaire(self, entrees: pd.DataFrame, n_tirage: int | None = None, *,
                                graine: int | None = None, methode: str = "mc",
                                csv: str | Path | None = None) -> pd.DataFrame:
        """Colonnes mach … dn (init : ``defauts_init()`` si absentes) → l'entrée + cx … cn, ierr, sondes.

        ``n_tirage`` : nombre de tirages des lois, chaque ligne rejouée pour chacun
        (``graine``, ``methode`` : mc | lhs | sobol) ; sans, un tirage neutre — ou
        les colonnes bcx … fdcmg si l'entrée les a. Colonne ``tirage`` : le numéro.
        ``csv`` : aussi en fichier.
        """
        df = self._avec_tirages(entrees, n_tirage, graine, methode)
        return self.calcul_elementaire(self.completer_init(df), csv=csv)

    # -- niveau standard : conversions, puis sorties en plus -----------------

    @classmethod
    def verifier_surcouche(cls) -> None:
        """Les déclarations de la surcouche, entre elles : bornes, domaines, amortissement.

        Appelée à la construction : une faute de frappe dans ``DOMAINES`` ou
        ``BORNES_PARAMETRES`` arrête tout de suite plutôt que de classer tous les
        points « hors domaine ».

        Sans ``PARAMETRES`` (classe générée pour un code neuf, pas encore de surcouche),
        rien à vérifier : bornes, domaines et amortissement n'ont pas de sens.
        """
        if not cls.PARAMETRES:
            return
        inconnus = sorted(set(cls.BORNES_PARAMETRES) - set(cls.PARAMETRES))
        sans = sorted(set(cls.PARAMETRES) - set(cls.BORNES_PARAMETRES))
        if inconnus or sans:
            raise ErreurModele(f"{cls.__name__}.BORNES_PARAMETRES : " + " ; ".join(
                m for m in (f"{', '.join(inconnus)} hors de PARAMETRES" if inconnus else "",
                            f"pas de bornes pour {', '.join(sans)} ((None, None) : aucune)" if sans else "") if m))
        for nom, (lo, hi) in cls.BORNES_PARAMETRES.items():
            if lo is not None and hi is not None and lo > hi:
                raise ErreurModele(f"{cls.__name__}.BORNES_PARAMETRES[{nom!r}] : min {lo} > max {hi}")
        for numero, (nom, conditions) in cls.DOMAINES.items():
            if isinstance(numero, bool) or not isinstance(numero, int) or numero == IDOMAI_HORS:
                raise ErreurModele(f"{cls.__name__}.DOMAINES : {numero!r} — un entier ≠ {IDOMAI_HORS} est attendu "
                                   f"({IDOMAI_HORS} est réservé au point hors domaine)")
            hors = sorted(set(conditions) - set(cls.PARAMETRES))
            if hors:
                raise ErreurModele(f"{cls.__name__}.DOMAINES[{numero}] ({nom}) : {', '.join(hors)} hors de PARAMETRES")
        # deux domaines se recouvrent si, sur chaque paramètre que l'un ou l'autre borne, leurs
        # intervalles [min, max[ se coupent (un paramètre non borné couvre tout) — vérifié sur la
        # déclaration, sans attendre qu'un point tombe dans l'intersection
        domaines = list(cls.DOMAINES.values())
        for i, (nom_a, cond_a) in enumerate(domaines):
            for nom_b, cond_b in domaines[i + 1:]:
                coupe = True
                for param in set(cond_a) | set(cond_b):
                    lo_a, hi_a = cond_a.get(param, (None, None))
                    lo_b, hi_b = cond_b.get(param, (None, None))
                    lo = max((v for v in (lo_a, lo_b) if v is not None), default=-math.inf)
                    hi = min((v for v in (hi_a, hi_b) if v is not None), default=math.inf)
                    coupe &= lo < hi
                if coupe:
                    raise ErreurModele(f"{cls.__name__}.DOMAINES : {nom_a} et {nom_b} se recouvrent")
        cls.lire_amortissement()

    @classmethod
    def lire_amortissement(cls) -> dict[str, np.ndarray] | None:
        """Le YAML ``FICHIER_AMORTISSEMENT`` : ``{mach: grille, clp: valeurs, …}`` ; ``None`` sans fichier."""
        if not cls.FICHIER_AMORTISSEMENT:
            return None
        chemin = cls.chemin_fichier(cls.FICHIER_AMORTISSEMENT)
        if not chemin.is_file():
            raise ErreurModele(f"{cls.__name__}.FICHIER_AMORTISSEMENT : {chemin} introuvable "
                               "(None : pas d'amortissement)")
        texte = chemin.read_text(encoding="utf-8")
        cle = (cls.__qualname__, str(chemin), texte)
        if cle not in _AMORTISSEMENTS:
            _AMORTISSEMENTS[cle] = _lire_amortissement(texte, chemin, [d[0] for d in cls.DERIVEES_AMORTISSEMENT])
        return _AMORTISSEMENTS[cle]

    def vers_elementaire(self, entrees: pd.DataFrame) -> pd.DataFrame:
        """Paramètres standard → arguments de AERINI / AERCAL (les autres colonnes suivent).

        CDG : mm en axes FLU → m en axes FRD (y et z changent de signe) ; ``ipropu``
        passe tel quel (0 ou 1, entier). ``xg``, ``yg``, ``zg`` sont refusés : ce sont
        les arguments Fortran, en m et en FRD — les mêler aux paramètres standard
        donnerait un CDG faux sans erreur.
        """
        self.verifier_parametres(entrees)
        df = self.completer_init(entrees)  # arguments d'init : le défaut s'ils manquent
        # FLU (mm) → FRD (m) : y et z changent de signe
        df["xg"] = df["xg_mm"] / 1000.0
        df["yg"] = 0.0 - df["yg_mm"] / 1000.0  # 0.0 − x et non −x : pas de −0 dans le CSV
        df["zg"] = 0.0 - df["zg_mm"] / 1000.0
        ipropu = pd.to_numeric(df["ipropu"], errors="coerce")
        if ipropu.isna().any() or (ipropu != ipropu.round()).any():
            mauvais = sorted({repr(v) for v, e in zip(df["ipropu"], ipropu) if pd.isna(e) or e != round(e)})
            raise ErreurModele(f"ipropu : un entier est attendu (0 éteinte, 1 allumée), reçu {', '.join(mauvais)}")
        df["ipropu"] = ipropu.astype("int64")
        return df

    def verifier_parametres(self, entrees: pd.DataFrame) -> None:
        """Les colonnes d'un DataFrame de paramètres standard : anciens noms, arguments Fortran, manquants."""
        anciens = {"propulsion": "ipropu (0 ou 1)"}
        renommes = [f"{a} → {n}" for a, n in anciens.items() if a in entrees.columns]
        if renommes:
            raise ErreurModele(f"paramètre(s) renommé(s) : {', '.join(renommes)}")
        melange = sorted({"xg", "yg", "zg"} & set(entrees.columns))
        if melange:
            raise ErreurModele(
                f"{', '.join(melange)} : argument(s) Fortran dans les paramètres standard — "
                f"donner {', '.join(self.PARAMETRES)} ou passer par calcul_aero_elementaire"
            )
        manquants = [p for p in self.PARAMETRES if p not in entrees.columns]
        if manquants:
            raise ErreurModele(f"paramètre(s) absent(s) : {', '.join(manquants)}")

    def _avertir_ignores(self, entrees: pd.DataFrame) -> None:
        """Un avertissement par paramètre ignoré qui vaut autre chose que 0 sur au moins une ligne."""
        for nom in self.PARAMETRES_IGNORES:
            valeurs = pd.to_numeric(entrees[nom], errors="coerce")
            if (valeurs.fillna(1.0) != 0.0).any():
                warnings.warn(f"{self.NOM} : {nom} ({self.PARAMETRES[nom]}) n'est pas pris en compte par ce "
                              f"code — le résultat est celui de {nom} = 0", stacklevel=3)

    def domaines(self, entrees: pd.DataFrame, ierr: pd.Series | None = None) -> pd.Series:
        """``idomai`` de chaque ligne (paramètres standard), d'après ``BORNES_PARAMETRES`` et ``DOMAINES``."""
        dans_bornes = pd.Series(True, index=entrees.index)
        for nom, (lo, hi) in self.BORNES_PARAMETRES.items():
            x = pd.to_numeric(entrees[nom], errors="coerce")
            if lo is not None:
                dans_bornes &= x >= lo
            if hi is not None:
                dans_bornes &= x <= hi
        if ierr is not None:
            dans_bornes &= ierr == IERR_NOMINAL
        idomai = pd.Series(IDOMAI_HORS, index=entrees.index, dtype="int64")
        pris = pd.Series(False, index=entrees.index)
        for numero, (nom_domaine, conditions) in self.DOMAINES.items():
            dedans = dans_bornes.copy()
            for nom, (lo, hi) in conditions.items():
                x = pd.to_numeric(entrees[nom], errors="coerce")
                if lo is not None:
                    dedans &= x >= lo
                if hi is not None:
                    dedans &= x < hi
            doubles = dedans & pris
            if doubles.any():
                ligne = entrees.loc[doubles].iloc[0]
                autre = self.DOMAINES[int(idomai[doubles].iloc[0])][0]
                raise ErreurModele(f"DOMAINES : {autre} et {nom_domaine} se recouvrent (ligne "
                                   f"{', '.join(f'{c} = {ligne[c]}' for c in conditions)})")
            idomai[dedans] = numero
            pris |= dedans
        return idomai

    def nom_domaine(self, idomai: int) -> str:
        """Le nom d'un domaine ; ``hors domaine`` pour 0."""
        return NOM_HORS_DOMAINE if idomai == IDOMAI_HORS else self.DOMAINES[idomai][0]

    def completer_sorties(self, sortie: pd.DataFrame) -> pd.DataFrame:
        """Ce qu'on veut retrouver en plus des sorties du code et des sondes.

        Atmosphère, vitesse et pression dynamique ; amortissement et coefficients
        totaux (``cl_tot``, ``cm_tot``, ``cn_tot``) ; efforts au CDG en axes corps
        FRD (``fx`` … ``fz`` en N, ``mx`` … ``mz`` en N·m, depuis ``cx`` … ``cz`` et
        les moments totaux) ; ``idomai`` et ``domaine`` ; état lisible de ``ierr``.
        """
        sortie = sortie.copy()
        atm = atmosphere_isa(sortie["altitude"].to_numpy(dtype=float))
        for nom, valeurs in atm.items():
            sortie[nom] = valeurs
        sortie["vitesse"] = sortie["mach"] * sortie["son"]
        sortie["pdyn"] = 0.5 * sortie["rho"] * sortie["vitesse"] ** 2
        # Amortissement : vitesses angulaires en rad/s, réduites par Lref / (2 V)
        amortissement = self.lire_amortissement()
        increments = {"cl": 0.0, "cm": 0.0, "cn": 0.0}
        vitesses = sorted({v for _, _, v in self.DERIVEES_AMORTISSEMENT})
        if amortissement is None:
            actives = [v for v in vitesses if (sortie[v] != 0.0).any()]
            if actives:
                raise ErreurModele(f"{', '.join(actives)} non nul(s), mais {type(self).__name__} n'a pas "
                                   "d'amortissement (FICHIER_AMORTISSEMENT = None)")
        else:
            mach = sortie["mach"].to_numpy(dtype=float)
            demi_l_sur_v = sortie["lref"].to_numpy(dtype=float) / (2.0 * sortie["vitesse"].to_numpy(dtype=float))
            for derivee, moment, vitesse in self.DERIVEES_AMORTISSEMENT:
                coeff = np.interp(mach, amortissement["mach"], amortissement[derivee])
                sortie[derivee] = coeff
                increments[moment] = increments[moment] + coeff * np.radians(sortie[vitesse]) * demi_l_sur_v
        for moment, increment in increments.items():
            sortie[f"d{moment}_amort"] = increment
            sortie[f"{moment}_tot"] = sortie[moment] + sortie[f"d{moment}_amort"]
        # Efforts au CDG, axes corps FRD
        q_s = sortie["pdyn"] * self.SREF
        for axe, force, moment in (("x", "cx", "cl"), ("y", "cy", "cm"), ("z", "cz", "cn")):
            sortie[f"f{axe}"] = q_s * sortie[force]
            sortie[f"m{axe}"] = q_s * sortie["lref"] * sortie[f"{moment}_tot"]
        sortie["idomai"] = self.domaines(sortie, sortie["ierr"])
        sortie["domaine"] = sortie["idomai"].map(self.nom_domaine)
        sortie["etat"] = sortie["ierr"].map(ETATS).fillna("code inconnu")
        sortie["modele"] = self.NOM
        sortie["version"] = self.VERSION
        sortie["bibliotheque"] = self.bibliotheque.__name__
        return sortie

    @staticmethod
    def nombre_de_tirages(i_disp: int | None, n_tirage: int | None) -> int | None:
        """``i_disp`` et ``n_tirage`` → le nombre de tirages à faire (``None`` : tirage neutre).

        ``i_disp`` = 0 : nominal (``n_tirage`` refusé, il serait sans effet) ; 1 : dispersé
        (``n_tirage`` obligatoire) ; ``None`` : dispersé si et seulement si ``n_tirage`` est donné.
        """
        if i_disp is None:
            return n_tirage
        if isinstance(i_disp, bool) or i_disp not in (0, 1):
            raise ErreurModele(f"i_disp = {i_disp!r} : 0 (nominal) ou 1 (dispersé) est attendu")
        if i_disp == 0 and n_tirage is not None:
            raise ErreurModele(f"i_disp = 0 (nominal) et n_tirage = {n_tirage!r} : contradictoires")
        if i_disp == 1 and n_tirage is None:
            raise ErreurModele("i_disp = 1 (dispersé) : n_tirage, le nombre de tirages, est obligatoire")
        return n_tirage

    def calcul_aero(self, entrees: pd.DataFrame, n_tirage: int | None = None, *, i_disp: int | None = None,
                    graine: int | None = None, methode: str = "mc",
                    csv: str | Path | None = None) -> pd.DataFrame:
        """Paramètres standard (``PARAMETRES``, init facultatifs) → sorties complètes.

        ``i_disp`` : 0 nominal, 1 dispersé ; ``n_tirage`` : le nombre de tirages
        (6 lignes × 300 tirages = 1 800 lignes) ; ``graine``, ``methode`` : comme
        ``calcul_aero_elementaire``. Colonne ``i_disp`` en sortie. ``csv`` : aussi en fichier.
        """
        n = self.nombre_de_tirages(i_disp, n_tirage)
        self.verifier_parametres(entrees)
        self._avertir_ignores(entrees)
        df = self._avec_tirages(entrees, n, graine, methode)
        sortie = self.completer_sorties(self.calcul_aero_elementaire(self.vers_elementaire(df)))
        sortie["i_disp"] = 0 if n is None else 1
        if csv is not None:
            ecrire_csv(sortie, csv)
        return sortie


# Fichiers d'amortissement déjà lus.
_AMORTISSEMENTS: dict[tuple[str, str, str], dict[str, np.ndarray]] = {}


def _lire_amortissement(texte: str, chemin: Path, derivees: list[str]) -> dict[str, np.ndarray]:
    """``mach`` (strictement croissante) et une liste de même longueur par dérivée, rien d'autre."""
    import yaml

    try:
        contenu = yaml.safe_load(texte) or {}
    except yaml.YAMLError as erreur:
        raise ErreurModele(f"{chemin} : YAML illisible — {erreur}") from erreur
    attendues = ["mach", *derivees]
    if not isinstance(contenu, Mapping) or set(contenu) != set(attendues):
        cles = sorted(contenu) if isinstance(contenu, Mapping) else []
        raise ErreurModele(f"{chemin} : clés attendues {', '.join(attendues)} ; lues : {', '.join(cles) or 'aucune'}")
    tables: dict[str, np.ndarray] = {}
    for nom in attendues:
        try:
            tables[nom] = np.asarray(contenu[nom], dtype=float)
        except (TypeError, ValueError) as erreur:
            raise ErreurModele(f"{chemin} : {nom} n'est pas une liste de nombres") from erreur
        if tables[nom].ndim != 1 or len(tables[nom]) != len(contenu["mach"]) or not np.all(np.isfinite(tables[nom])):
            raise ErreurModele(f"{chemin} : {nom} — {len(contenu['mach'])} nombres finis attendus, comme mach")
    if len(tables["mach"]) < 2 or not np.all(np.diff(tables["mach"]) > 0):
        raise ErreurModele(f"{chemin} : mach doit être strictement croissante, deux valeurs au moins")
    return tables


# Fichiers de lois déjà lus, et tirages neutres déjà calculés (cfd-dispersion n'est pas gratuit).
_LOIS_LUES: dict[tuple[str, str, str], Lois] = {}
_NEUTRES: dict[tuple[str, str], dict[str, float]] = {}


def _lire_lois(texte: str, chemin: Path) -> Lois:
    """Le YAML des lois : ``convention``, ``lois: {COEFF: {arg_biais, arg_fe, Biais_*, FE_*}}``,
    ``correlation`` facultative (même forme que ``charger_lois_yaml`` de cfd-dispersion)."""
    import yaml

    try:
        contenu = yaml.safe_load(texte) or {}
    except yaml.YAMLError as erreur:
        raise ErreurModele(f"{chemin} : YAML illisible — {erreur}") from erreur
    if not isinstance(contenu, Mapping) or not isinstance(contenu.get("lois"), Mapping) or not contenu["lois"]:
        raise ErreurModele(f"{chemin} : une section « lois » est attendue (une loi par coefficient)")
    inconnues = sorted(set(contenu) - {"convention", "lois", "correlation"})
    if inconnues:
        raise ErreurModele(f"{chemin} : clé(s) inconnue(s) {', '.join(inconnues)} "
                           "(attendues : convention, lois, correlation)")
    convention = contenu.get("convention", "lineaire")
    if not isinstance(convention, str):
        raise ErreurModele(f"{chemin} : convention = {convention!r}, un nom est attendu (lineaire…)")
    table: dict[str, dict[str, float]] = {}
    correspondance: dict[str, tuple[str | None, str]] = {}
    vus: dict[str, str] = {}
    for coeff, loi in contenu["lois"].items():
        if not isinstance(loi, Mapping) or "arg_fe" not in loi or "arg_biais" not in loi:
            raise ErreurModele(f"{chemin} : lois.{coeff} doit donner arg_biais (ou null) et arg_fe")
        arg_biais, arg_fe = loi["arg_biais"], loi["arg_fe"]
        for nom in (arg_biais, arg_fe):
            if nom is None:
                continue
            if not isinstance(nom, str):
                raise ErreurModele(f"{chemin} : lois.{coeff} : argument {nom!r}, un nom est attendu")
            if nom in vus:
                raise ErreurModele(f"{chemin} : {nom} reçoit lois.{vus[nom]} et lois.{coeff}")
            vus[nom] = str(coeff)
        if arg_fe is None:
            raise ErreurModele(f"{chemin} : lois.{coeff}.arg_fe ne peut pas être null")
        composantes = {k: v for k, v in loi.items() if k not in CLES_ARGUMENTS}
        if arg_biais is None and not _biais_nul(composantes):
            raise ErreurModele(f"{chemin} : lois.{coeff} : un biais est demandé, le code n'en a pas pour ce "
                               "coefficient (arg_biais: null) — Biais_Type 1, ou M = ET = 0")
        table[str(coeff)] = composantes
        correspondance[str(coeff)] = (arg_biais, str(arg_fe))
    correlation = contenu.get("correlation")
    if isinstance(correlation, Mapping):  # « CN, Cm » : 0.6 → (CN, Cm) : 0.6, comme charger_lois_yaml
        correlation = {tuple(s.strip() for s in str(k).split(",")) if "," in str(k) else k: v
                       for k, v in correlation.items()}
    return Lois(convention, table, correspondance, correlation)


def _biais_nul(loi: Mapping[str, Any]) -> bool:
    """Une loi de biais qui ne rend que zéro : type 1 (nulle), ou M = 0 et ET = 0."""
    return int(loi.get("Biais_Type", 1)) == 1 or (float(loi.get("Biais_M", 0.0)) == 0.0
                                                  and float(loi.get("Biais_ET", 0.0)) == 0.0)


def _dispersion() -> ModuleType:
    """cfd-dispersion, importé seulement pour les lois : tirer, et le tirage neutre."""
    try:
        return importlib.import_module("cfd_dispersion")
    except ImportError as erreur:
        raise ErreurModele("cfd-dispersion n'est pas installé (pip install -e tools/cfd-dispersion) : il "
                           "faut pour les lois de dispersion — tirages et tirage neutre (valeurs par défaut "
                           "de AERDSP) ; sans dispersion, FICHIER_LOIS = None") from erreur
