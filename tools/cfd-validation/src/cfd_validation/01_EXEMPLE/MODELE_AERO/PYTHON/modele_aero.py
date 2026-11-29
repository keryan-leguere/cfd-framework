"""Le modèle aéro vu de Python : la surcouche propre à ce code.

    from modele_aero import ModeleAero

    modele = ModeleAero()                          # charge aerolib, rien d'autre
    sortie = modele.calcul_aero(df)                # paramètres standard → sorties + colonnes en plus
    modele.calcul_aero(df, csv="resultats.csv")    # idem, et écrit en CSV
    brut = modele.calcul_aero_elementaire(df_f)    # arguments Fortran tels quels → sorties + sondes
    modele.lire("aertab.tcx")                      # une table, telle que le code la voit
    lot = modele.tirer(100, graine=1)              # 100 tirages des lois DICT_LAW (cfd-dispersion)
    modele.calcul_aero(df, tirage=lot[0])          # un tirage pour tous les points
    modele.calcul_aero(modele.plan_disperse(df, lot))   # chaque point × chaque tirage

Deux niveaux :

- ``calcul_aero_elementaire(df)`` : une colonne par argument de AERINI, AERCFG,
  AERDSP et AERCAL, dans les unités et conventions du Fortran (CDG en m en axes corps
  FRD, ``ipropu`` 0/1, ``xref`` … ``lref``, ``biaicx``). Rien entre le code et l'appelant :
  c'est par là que passe la validation. Les arguments des phases d'init
  (``xref`` … ``lref``, ``biaicx``, les douze de AERDSP) sont facultatifs : absents, ou vides sur une
  ligne, ils prennent ``DEFAUTS`` ; ceux de AERCAL restent obligatoires.
- ``calcul_aero(df)`` : les paramètres tels qu'on les donne d'habitude
  (``PARAMETRES``), convertis en arguments élémentaires par
  ``vers_elementaire``, puis les sorties complétées par ``completer_sorties``
  (nom et version du modèle, état lisible de IERR…). C'est là qu'on ajoute
  toute grandeur à retrouver dans le vecteur de sortie.

**Dispersions** (AERDSP) : biais et facteurs d'échelle tirés **hors du
modèle**, par cfd-dispersion, dans les lois ``DICT_LAW``, avec la convention
du code, ``c' = B + F · c`` (``"lineaire"``), appliquée à chaque valeur lue
dans une table, juste après sa sonde (``valid_tab_*`` avant, ``valid_dsp_*``
après) et avant les incréments et le transport des moments. CX, CZ, CM, CN ont
biais et facteur ; CY, CL, ΔCX propulsion et ΔCm gouvernes un facteur seul.
Sans tirage, ``DEFAUTS`` est le tirage neutre (B = 0, F = 1) : le modèle ne
disperse rien. ``tirage=`` sur les deux calculs : un tirage pour toutes les
lignes, ou une liste, un par ligne.

Pour un autre code : garder la forme, réécrire ``vers_elementaire`` et
``completer_sorties``.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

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


class ModeleAero(ModeleF2py):
    """AERINI, AERCFG, AERDSP puis AERCAL, et la surcouche ``calcul_aero``."""

    BIBLIOTHEQUE: ClassVar[str] = "aerolib"
    DOSSIER: ClassVar[str | Path | None] = Path(__file__).resolve().parent
    PHASES_INIT: ClassVar[tuple[str, ...]] = ("aerini", "aercfg", "aerdsp")  # constantes, configuration, dispersions
    PHASE_CALCUL: ClassVar[str] = "aercal"
    # COMMON /PROBE/ (SOURCES/aero_probe.inc) : valid_tab_cx … valid_tab_dcxb, lus dans les tables ;
    # COMMON /PRBDSP/ : valid_dsp_cx … valid_dsp_dcmg, les mêmes après dispersion
    SONDES: ClassVar[tuple[str, ...]] = ("probe", "prbdsp")

    NOM: ClassVar[str] = "MODELE_AERO"
    VERSION: ClassVar[str] = "1.0"

    #: Paramètres de ``calcul_aero`` et leur sens.
    PARAMETRES: ClassVar[dict[str, str]] = {
        "mach": "nombre de Mach",
        "alpha": "incidence (deg)",
        "beta": "dérapage (deg)",
        "xg_mm": "CDG, axes corps FLU : x vers l'avant (mm)",
        "yg_mm": "CDG, axes corps FLU : y vers la gauche (mm)",
        "zg_mm": "CDG, axes corps FLU : z vers le haut (mm)",
        "propulsion": "propulsion allumée (booléen)",
        "dm": "braquage de profondeur (deg)",
        "dn": "braquage de direction (deg)",
    }
    #: Les ``PARAMETRES`` au point de ``DEFAUTS_CALCUL`` (``vers_elementaire`` les y
    #: ramène, OUTILS/generer_yaml_calcul_aero.py le vérifie) : **jamais utilisées pour
    #: calculer**, c'est le point de référence du YAML de ``calcul_aero`` (exemple_pdv.yaml).
    DEFAUTS_PARAMETRES: ClassVar[dict[str, Any]] = {
        "mach": 0.8, "alpha": 0.0, "beta": 0.0,
        "xg_mm": 1200.0, "yg_mm": 0.0, "zg_mm": 0.0,
        "propulsion": False, "dm": 0.0, "dn": 0.0,
    }
    #: Phases d'init (AERINI, AERCFG, AERDSP) : valeurs prises par les deux calculs quand la
    #: colonne est absente — le point de référence des moments des tables (m, FRD),
    #: leur longueur de référence (m), le biais de configuration sur CX, et le **tirage
    #: neutre** des dispersions (biais 0, facteurs 1 : ``tirage_neutre()``, test à l'appui).
    DEFAUTS: ClassVar[dict[str, Any]] = {
        "xref": 1.2, "yref": 0.0, "zref": 0.0, "lref": 0.2, "biaicx": 0.0,
        "bcx": 0.0, "fcx": 1.0, "fcy": 1.0, "bcz": 0.0, "fcz": 1.0, "fcl": 1.0,
        "bcm": 0.0, "fcm": 1.0, "bcn": 0.0, "fcn": 1.0, "fdcxp": 1.0, "fdcmg": 1.0,
    }
    #: Phase de calcul (AERCAL) : **jamais utilisées pour calculer** (un point de vol
    #: s'écrit en entier). C'est le point où une table ne pilote pas l'argument, repris
    #: tel quel par la validation (VALIDATION/tables_modele.py) : CDG au point de
    #: référence, donc rien à transporter ; propulsion éteinte, gouvernes au neutre.
    DEFAUTS_CALCUL: ClassVar[dict[str, Any]] = {
        "mach": 0.8, "alpha": 0.0, "beta": 0.0,
        "xg": 1.2, "yg": 0.0, "zg": 0.0,
        "ipropu": 0, "dm": 0.0, "dn": 0.0,
    }
    #: Domaine de chaque argument de AERCAL, (min, max), dans les conventions du Fortran :
    #: les grilles des tables pour les angles et le Mach, une plage de centrage pour le
    #: CDG (m, FRD). Bornes entières = argument entier (``ipropu``). C'est ce que
    #: ``--combinaisons N`` discrétise (``combinaisons(N)``) : alpha en 3 → -20, 0, 20.
    BORNES: ClassVar[dict[str, tuple[Any, Any]]] = {
        "mach": (0.3, 2.0), "alpha": (-20.0, 20.0), "beta": (-10.0, 10.0),
        "xg": (1.0, 1.4), "yg": (-0.05, 0.05), "zg": (-0.05, 0.05),
        "ipropu": (0, 1), "dm": (-20.0, 20.0), "dn": (-20.0, 20.0),
    }
    #: Combinaisons par défaut de la validation (``--combinaisons`` sans nombre) : chaque
    #: nœud de chaque table rejoué pour le produit de ces valeurs, sur les entrées que la
    #: table ne pilote pas. Valeurs dans ``BORNES``, en nombre libre par argument.
    COMBINAISONS: ClassVar[dict[str, list[Any]]] = {
        "alpha": [-5.0, 0.0, 5.0],
        "beta": [-5.0, 0.0, 5.0],
        "xg": [1.0, 1.4],
        "ipropu": [0, 1],
        "dm": [-10.0, 0.0, 10.0],
    }

    #: AERDSP : coefficient dispersé → (argument biais, argument facteur) ; None : facteur seul.
    #: Les noms de coefficient sont ceux des lois (``DICT_LAW``) et des tirages.
    DISPERSION: ClassVar[dict[str, tuple[str | None, str]]] = {
        "CX": ("bcx", "fcx"), "CZ": ("bcz", "fcz"), "CM": ("bcm", "fcm"), "CN": ("bcn", "fcn"),
        "CY": (None, "fcy"), "CL": (None, "fcl"), "DCXP": (None, "fdcxp"), "DCMG": (None, "fdcmg"),
    }
    #: La relation que AERCAL applique : c' = B + F · c (CONVENTIONS de cfd-dispersion).
    CONVENTION: ClassVar[str] = "lineaire"
    #: Lois de dispersion, au format de cfd-dispersion. **ET est une demi-étendue**, pas un
    #: écart-type : σ = ET/2 pour les gaussiennes. Types : 1 nulle, 2 constante, 3 uniforme
    #: [M ± ET], 4 gaussienne, 5 gaussienne tronquée à ±3σ, 6 tronquée à ±2σ. Un coefficient à
    #: facteur seul a un biais de type 1. Valeurs d'exemple (projet fusée), pas une étude.
    #: Ne servent que si l'on tire (``tirer``) : un calcul sans tirage reste neutre.
    DICT_LAW: ClassVar[dict[str, dict[str, float]]] = {
        "CX": {"Biais_Type": 5, "Biais_M": 0.0, "Biais_ET": 0.010, "FE_Type": 6, "FE_M": 1.0, "FE_ET": 0.08},
        "CZ": {"Biais_Type": 3, "Biais_M": 0.0, "Biais_ET": 0.020, "FE_Type": 5, "FE_M": 1.0, "FE_ET": 0.10},
        "CM": {"Biais_Type": 4, "Biais_M": 0.0, "Biais_ET": 0.010, "FE_Type": 3, "FE_M": 1.0, "FE_ET": 0.12},
        "CN": {"Biais_Type": 6, "Biais_M": 0.0, "Biais_ET": 0.005, "FE_Type": 6, "FE_M": 1.0, "FE_ET": 0.10},
        "CY": {"Biais_Type": 1, "Biais_M": 0.0, "Biais_ET": 0.0, "FE_Type": 5, "FE_M": 1.0, "FE_ET": 0.10},
        "CL": {"Biais_Type": 1, "Biais_M": 0.0, "Biais_ET": 0.0, "FE_Type": 3, "FE_M": 1.0, "FE_ET": 0.20},
        "DCXP": {"Biais_Type": 1, "Biais_M": 0.0, "Biais_ET": 0.0, "FE_Type": 6, "FE_M": 1.0, "FE_ET": 0.15},
        "DCMG": {"Biais_Type": 1, "Biais_M": 0.0, "Biais_ET": 0.0, "FE_Type": 4, "FE_M": 1.0, "FE_ET": 0.10},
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
        # sondes : None = COMMON /PROBE/ s'il existe, True = exigé, False = ignoré (ModeleF2py).
        super().__init__(bibliotheque, dossier, sondes=sondes)

    # -- niveau élémentaire : le Fortran tel quel ----------------------------

    def calcul_aero_elementaire(self, entrees: pd.DataFrame, *, csv: str | Path | None = None,
                                tirage: Any = None) -> pd.DataFrame:
        """Colonnes mach … dn (init : ``DEFAUTS`` si absentes) → l'entrée + cx … cn, ierr, sondes.

        ``tirage`` : biais et facteurs déjà tirés (``avec_tirage`` : un tirage, ou
        une liste, un par ligne) ; sans, les colonnes bcx … fdcmg si présentes,
        sinon le tirage neutre. ``csv`` : aussi en fichier.
        """
        return self.calcul_elementaire(self.completer_init(self.avec_tirage(entrees, tirage)), csv=csv)

    # -- niveau standard : conversions, puis sorties en plus -----------------

    def vers_elementaire(self, entrees: pd.DataFrame) -> pd.DataFrame:
        """Paramètres standard → arguments de AERINI / AERCAL (les autres colonnes suivent)."""
        melange = sorted({"xg", "yg", "zg", "ipropu"} & set(entrees.columns))
        if melange:
            raise ErreurModele(
                f"{', '.join(melange)} : argument(s) Fortran dans les paramètres standard — "
                f"donner {', '.join(self.PARAMETRES)} ou passer par calcul_aero_elementaire"
            )
        manquants = [p for p in self.PARAMETRES if p not in entrees.columns]
        if manquants:
            raise ErreurModele(f"paramètre(s) absent(s) : {', '.join(manquants)}")
        df = self.completer_init(entrees)  # xref … lref, biaicx : le défaut s'ils manquent
        # FLU (mm) → FRD (m) : y et z changent de signe
        df["xg"] = df["xg_mm"] / 1000.0
        df["yg"] = 0.0 - df["yg_mm"] / 1000.0  # 0.0 − x et non −x : pas de −0 dans le CSV
        df["zg"] = 0.0 - df["zg_mm"] / 1000.0
        df["ipropu"] = df["propulsion"].astype(bool).astype("int64")
        return df

    def completer_sorties(self, sortie: pd.DataFrame) -> pd.DataFrame:
        """Ce qu'on veut retrouver en plus des sorties du code et des sondes."""
        sortie = sortie.copy()
        sortie["etat"] = sortie["ierr"].map(ETATS).fillna("code inconnu")
        sortie["modele"] = self.NOM
        sortie["version"] = self.VERSION
        sortie["bibliotheque"] = self.bibliotheque.__name__
        return sortie

    def calcul_aero(self, entrees: pd.DataFrame, *, csv: str | Path | None = None,
                    tirage: Any = None) -> pd.DataFrame:
        """Paramètres standard (``PARAMETRES``, ``DEFAUTS`` facultatifs) → sorties complètes.

        ``tirage`` : comme ``calcul_aero_elementaire``. ``csv`` : aussi en fichier.
        """
        sortie = self.completer_sorties(
            self.calcul_aero_elementaire(self.vers_elementaire(self.avec_tirage(entrees, tirage))))
        if csv is not None:
            ecrire_csv(sortie, csv)
        return sortie
