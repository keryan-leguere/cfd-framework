"""Surcouche du modèle aéro : des paramètres d'usage en entrée, des grandeurs d'usage en sortie.

    sys.path.insert(0, "PYTHON/2_SURCOUCHE")
    from modele_aero import ModeleAero

    modele = ModeleAero()
    modele.calcul_aero(df)                             # nominal
    modele.calcul_aero(df, n_tirage=300, graine=1)     # dispersé

Colonnes rendues, dans l'ordre :

1. les colonnes de ``df`` : les ``PARAMETRES``, et celles qu'on a ajoutées (nom de cas…) ;
2. les ``SORTIES`` : CA, CN, CY, Cl, Cm, Cn, efforts, domaine… ;
3. les arguments du Fortran, préfixés ``elem_`` (``elem_xg``, ``elem_vit``…) ;
4. ses sorties et ses sondes, préfixées ``elem_`` (``elem_cx``, ``elem_valid_tab_cx``…).

Rien n'est modélisé ici : convertir (``vers_elementaire``), renommer et enrichir
(``vers_sorties``). L'aérodynamique, l'amortissement, les efforts et le domaine
sont calculés par le Fortran ; l'atmosphère par cfd-atm. C'est cette classe que
``CARACTERISTIQUE_MODELE/`` utilise.

Pour un autre code, quatre choses à réécrire : ``PARAMETRES``, ``SORTIES``,
``vers_elementaire`` et ``vers_sorties`` (OUTILS/generer_surcouche.py en écrit le squelette).
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from cfd_atm import AtmosphereModel
from cfd_atm.core.constants import GAMMA, H_TOP, R_AIR

PYTHON = Path(__file__).resolve().parents[1]
for dossier in (PYTHON, PYTHON / "1_ELEMENTAIRE"):
    if str(dossier) not in sys.path:
        sys.path.insert(0, str(dossier))

from modele_aero_elementaire import ModeleAeroElementaire  # noqa: E402
from modele_f2py import ErreurModele, ecrire_csv  # noqa: E402

#: Préfixe des colonnes du Fortran dans la sortie.
PREFIXE = "elem_"
#: L'atmosphère standard ; ISA + 10 °C : ``AtmosphereModel.isa_offset(10.0)``.
ATMOSPHERE = AtmosphereModel.isa()


def atmosphere(altitude: pd.Series) -> dict[str, Any]:
    """Température (K), pression (Pa), masse volumique (kg/m³) et vitesse du son (m/s), par cfd-atm."""
    h = altitude.to_numpy(dtype=float)
    if not np.all((h >= 0.0) & (h <= H_TOP)):
        raise ErreurModele(f"altitude hors de [0, {H_TOP:g}] m (cfd-atm)")
    t, p = ATMOSPHERE.temperature(h), ATMOSPHERE.pressure_geopotential(h)
    return {"temperature": t, "pression": p, "rho": p / (R_AIR * t), "son": np.sqrt(GAMMA * R_AIR * t)}


class ModeleAero:
    """``calcul_aero`` : ``PARAMETRES`` → ``SORTIES``, à travers ``ModeleAeroElementaire``."""

    #: Les paramètres de ``calcul_aero``, tous obligatoires : (référence, min, max, sens).
    #: Ni la référence ni les bornes ne servent à calculer : la première est le point des
    #: exemples, les secondes l'affichage du domaine. C'est le Fortran qui juge (``idomai``).
    PARAMETRES: ClassVar[dict[str, tuple[Any, Any, Any, str]]] = {
        "mach":        (0.8,       0.3,     2.0, "nombre de Mach"),
        "alpha":       (0.0,     -20.0,    20.0, "incidence (deg)"),
        "beta":        (0.0,     -10.0,    10.0, "dérapage (deg)"),
        "altitude":    (0.0,       0.0, 20000.0, "altitude géopotentielle, atmosphère standard (m)"),
        "dl":          (0.0,     -20.0,    20.0, "braquage en roulis (deg)"),
        "dm":          (0.0,     -20.0,    20.0, "braquage en tangage (deg)"),
        "dn":          (0.0,     -20.0,    20.0, "braquage en lacet (deg)"),
        "ipropu":      (0,           0,       1, "propulsion : 0 éteinte, 1 allumée"),
        "pp1":         (0.0,      None,    None, "paramètre propulsif 1"),
        "pp2":         (0.0,      None,    None, "paramètre propulsif 2"),
        "pp3":         (0.0,      None,    None, "paramètre propulsif 3"),
        "p":           (0.0,    -360.0,   360.0, "vitesse de roulis, axes corps FRD (deg/s)"),
        "q":           (0.0,    -360.0,   360.0, "vitesse de tangage, axes corps FRD (deg/s)"),
        "r":           (0.0,    -360.0,   360.0, "vitesse de lacet, axes corps FRD (deg/s)"),
        "alpha_point": (0.0,    -180.0,   180.0, "dérivée de l'incidence (deg/s)"),
        "beta_point":  (0.0,    -180.0,   180.0, "dérivée du dérapage (deg/s)"),
        "xg_mm":       (1200.0, 1000.0,  1400.0, "CDG, axes corps FLU : x vers l'avant (mm)"),
        "yg_mm":       (0.0,     -50.0,    50.0, "CDG, axes corps FLU : y vers la gauche (mm)"),
        "zg_mm":       (0.0,     -50.0,    50.0, "CDG, axes corps FLU : z vers le haut (mm)"),
    }
    #: Paramètres que ce code n'utilise pas : une valeur non nulle donne un avertissement.
    PARAMETRES_IGNORES: ClassVar[tuple[str, ...]] = ("dl", "pp1", "pp2", "pp3")

    #: Les sorties de ``calcul_aero``, dans l'ordre des colonnes.
    SORTIES: ClassVar[dict[str, str]] = {
        "CA":           "coefficient axial, positif vers l'arrière",
        "CN":           "coefficient normal, positif vers le haut",
        "CY":           "coefficient latéral, positif vers la droite",
        "Cl":           "moment de roulis au CDG, statique",
        "Cm":           "moment de tangage au CDG, statique",
        "Cn":           "moment de lacet au CDG, statique",
        "Cx":           "traînée, axes aérodynamiques (plan d'incidence)",
        "Cz":           "portance, axes aérodynamiques (plan d'incidence)",
        "finesse":      "Cz / Cx",
        "Clp":          "amortissement en roulis, dérivée par p réduite (1/rad)",
        "Cmq":          "amortissement en tangage, dérivée par q réduite (1/rad)",
        "Cmap":         "amortissement en tangage, dérivée par alpha_point réduite (1/rad)",
        "Cnr":          "amortissement en lacet, dérivée par r réduite (1/rad)",
        "Cnbp":         "amortissement en lacet, dérivée par beta_point réduite (1/rad)",
        "Cl_tot":       "moment de roulis au CDG, amortissement compris",
        "Cm_tot":       "moment de tangage au CDG, amortissement compris",
        "Cn_tot":       "moment de lacet au CDG, amortissement compris",
        "fx":           "effort axial, axes corps FRD (N)",
        "fy":           "effort latéral, axes corps FRD (N)",
        "fz":           "effort normal, axes corps FRD (N)",
        "mx":           "moment de roulis au CDG, amortissement compris (N·m)",
        "my":           "moment de tangage au CDG, amortissement compris (N·m)",
        "mz":           "moment de lacet au CDG, amortissement compris (N·m)",
        "temperature":  "température de l'air (K)",
        "pression":     "pression statique (Pa)",
        "rho":          "masse volumique de l'air (kg/m³)",
        "son":          "vitesse du son (m/s)",
        "vitesse":      "vitesse par rapport à l'air (m/s)",
        "pdyn":         "pression dynamique (Pa)",
        "idomai":       "domaine de vol, numéro rendu par le Fortran",
        "domaine":      "domaine de vol, en clair",
        "etat":         "état du calcul, en clair",
        "modele":       "nom du modèle",
        "version":      "version du modèle",
        "bibliotheque": "module f2py appelé",
    }
    #: ``idomai`` (rendu par AERCAL) et ``ierr``, en clair.
    DOMAINES: ClassVar[dict[int, str]] = {
        0: "hors domaine", 1: "subsonique", 2: "transsonique", 3: "supersonique"}
    ETATS: ClassVar[dict[int, str]] = {
        0: "nominal", 1: "modèle non initialisé",
        2: "hors grille (saturé ou extrapolé)", 3: "propulsion inconnue", 4: "vitesse nulle"}

    def __init__(self, bibliotheque: ModuleType | str | None = None, dossier: str | Path | None = None, *,
                 sondes: bool | None = None) -> None:
        self.elementaire = ModeleAeroElementaire(bibliotheque, dossier, sondes=sondes)

    # -- à réécrire pour un autre code -----------------------------------------

    def vers_elementaire(self, entrees: pd.DataFrame) -> pd.DataFrame:
        """``PARAMETRES`` → arguments de AERCAL : CDG en m et axes FRD, vitesse et pression dynamique."""
        atm = atmosphere(entrees["altitude"])
        vitesse = entrees["mach"] * atm["son"]
        return pd.DataFrame({
            "mach":   entrees["mach"],
            "alpha":  entrees["alpha"],
            "beta":   entrees["beta"],
            "xg":     entrees["xg_mm"] / 1000.0,
            "yg":     0.0 - entrees["yg_mm"] / 1000.0,  # FLU → FRD ; 0.0 − y : pas de −0
            "zg":     0.0 - entrees["zg_mm"] / 1000.0,
            "ipropu": entrees["ipropu"],
            "dm":     entrees["dm"],
            "dn":     entrees["dn"],
            "p":      entrees["p"],
            "q":      entrees["q"],
            "r":      entrees["r"],
            "alphap": entrees["alpha_point"],
            "betap":  entrees["beta_point"],
            "vit":    vitesse,
            "pdyn":   0.5 * atm["rho"] * vitesse**2,
        })

    def vers_sorties(self, entrees: pd.DataFrame, elem: pd.DataFrame) -> pd.DataFrame:
        """``SORTIES`` : sorties du Fortran (``elem``) renommées et changées d'axes, atmosphère, libellés."""
        ca, cn = 0.0 - elem["cx"], 0.0 - elem["cz"]
        alpha = np.radians(entrees["alpha"])
        cx = ca * np.cos(alpha) + cn * np.sin(alpha)
        cz = cn * np.cos(alpha) - ca * np.sin(alpha)
        qsl = elem["pdyn"] * elem["sref"] * elem["lref"]
        return pd.DataFrame({
            "CA": ca, "CN": cn, "CY": elem["cy"],
            "Cl": elem["cl"], "Cm": elem["cm"], "Cn": elem["cn"],
            "Cx": cx, "Cz": cz, "finesse": cz / cx.where(cx != 0.0),
            "Clp": elem["clp"], "Cmq": elem["cmq"], "Cmap": elem["cmap"], "Cnr": elem["cnr"], "Cnbp": elem["cnbp"],
            "Cl_tot": elem["mx"] / qsl, "Cm_tot": elem["my"] / qsl, "Cn_tot": elem["mz"] / qsl,
            **{c: elem[c] for c in ("fx", "fy", "fz", "mx", "my", "mz")},
            **atmosphere(entrees["altitude"]),
            "vitesse": elem["vit"], "pdyn": elem["pdyn"],
            "idomai": elem["idomai"], "domaine": elem["idomai"].map(self.DOMAINES),
            "etat": elem["ierr"].map(self.ETATS),
            "modele": self.elementaire.NOM, "version": self.elementaire.VERSION,
            "bibliotheque": self.elementaire.bibliotheque.__name__,
        })

    # -- commun à tous les codes -------------------------------------------------

    def verifier(self, entrees: pd.DataFrame) -> None:
        """Refuse un paramètre absent, un argument Fortran ou une sortie en entrée ; avertit d'un paramètre ignoré."""
        absents = [p for p in self.PARAMETRES if p not in entrees.columns]
        if absents:
            raise ErreurModele(f"paramètre(s) absent(s) : {', '.join(absents)}")
        fortran = [a for a in self.elementaire.arguments_calcul if a in entrees.columns and a not in self.PARAMETRES]
        if fortran:
            raise ErreurModele(f"{', '.join(fortran)} : argument(s) du Fortran, calculés par vers_elementaire — "
                               "les retirer, ou appeler calcul_aero_elementaire")
        sorties = [c for c in entrees.columns if c in (*self.SORTIES, "i_disp") or str(c).startswith(PREFIXE)]
        if sorties:
            raise ErreurModele(f"colonne(s) de sortie déjà présente(s) en entrée : {', '.join(sorties)}")
        for nom in self.PARAMETRES_IGNORES:
            if (entrees[nom] != 0).any():
                warnings.warn(f"{nom} ({self.PARAMETRES[nom][-1]}) n'est pas pris en compte par ce code : le résultat "
                              f"est celui de {nom} = 0", stacklevel=3)

    def calcul_aero(self, entrees: pd.DataFrame, n_tirage: int | None = None, *, i_disp: int | None = None,
                    graine: int | None = None, methode: str = "mc", csv: str | Path | None = None) -> pd.DataFrame:
        """``PARAMETRES`` (arguments d'init facultatifs) → entrées, ``SORTIES``, puis le Fortran préfixé ``elem_``.

        ``i_disp`` : 0 nominal, 1 dispersé (déduit de ``n_tirage`` s'il est absent) ;
        ``n_tirage`` : chaque ligne rejouée pour ``n_tirage`` tirages des lois (``graine``,
        ``methode`` : mc | lhs | sobol). ``csv`` : aussi en fichier.
        """
        disperse = int(n_tirage is not None)
        if i_disp is not None and i_disp != disperse:
            raise ErreurModele(f"i_disp = {i_disp!r} et n_tirage = {n_tirage!r} : écrire 0 (nominal) sans n_tirage, "
                               "ou 1 (dispersé) avec")
        self.verifier(entrees)
        modele = self.elementaire
        df = modele.DISPERSIONS.croiser(entrees, n_tirage, graine=graine, methode=methode)
        transmis = [c for c in df.columns if c in modele.arguments_init]  # dont les tirages
        elem = modele.calcul_aero_elementaire(self.vers_elementaire(df).assign(**df[transmis]))
        elem = elem.drop(columns="tirage", errors="ignore")  # déjà dans df
        arguments = [c for c in modele.colonnes_entree if c in elem.columns]
        resultats = [c for c in elem.columns if c not in arguments]
        tirage = {} if "tirage" in entrees.columns or "tirage" not in df.columns else {"tirage": df["tirage"]}
        sortie = pd.concat([
            df[list(entrees.columns)],
            pd.DataFrame(tirage, index=df.index).assign(i_disp=disperse),
            self.vers_sorties(df, elem),
            elem[arguments + resultats].add_prefix(PREFIXE),
        ], axis=1)
        if csv is not None:
            ecrire_csv(sortie, csv)
        return sortie

    def vers_cfd_dispersion(self, sortie: pd.DataFrame, *, sondes: bool | None = None) -> pd.DataFrame:
        """Une sortie de ``calcul_aero`` au format de cfd-dispersion (``valider_lot``, figures) :
        les paramètres, puis les colonnes ``elem_`` sans leur préfixe, tirages nommés ``CX_Biais``, ``CX_FE``…"""
        elem = sortie.loc[:, sortie.columns.str.startswith(PREFIXE)]
        elem = elem.rename(columns=lambda c: c[len(PREFIXE):])
        autres = [c for c in (*self.PARAMETRES, "tirage") if c in sortie.columns and c not in elem.columns]
        return self.elementaire.DISPERSIONS.vers_cfd_dispersion(pd.concat([sortie[autres], elem], axis=1), sondes=sondes)
