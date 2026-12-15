"""Surcouche du modèle aéro : la forme standard, des paramètres de vol aux coefficients et aux efforts.

    sys.path.insert(0, "PYTHON/2_SURCOUCHE")
    from modele_aero import ModeleAero

    modele = ModeleAero()
    modele.calcul_aero(df)                             # nominal
    modele.calcul_aero(df, n_tirage=300, graine=1)     # dispersé
    modele.calcul_aero(df, verbose=False)              # sans affichage

**Repère** : axes corps FRD (x vers l'avant, y à droite, z vers le bas), origine au **nez** ;
``xcdg, ycdg, zcdg`` en mètres, donc ``xcdg`` < 0. Les moments sont rendus **au CDG**.

Colonnes rendues, dans l'ordre : celles de ``df`` (les ``PARAMETRES`` et celles qu'on a
ajoutées), ``tirage`` et ``i_disp``, les ``SORTIES``, puis le Fortran préfixé ``elem_`` :
ses arguments (``elem_xg``, ``elem_vit``…), ses sorties et ses sondes.

Rien n'est modélisé ici : convertir (``vers_elementaire``) et renommer (``vers_sorties``).
L'aérodynamique est calculée par le Fortran, l'atmosphère par cfd-atm. C'est cette classe
que ``CARACTERISTIQUE_MODELE/`` utilise ; OUTILS/generer_surcouche.py écrit ce fichier.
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

from cfd_validation import SuiviCalcul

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
    """Masse volumique (kg/m³) et vitesse du son (m/s) à l'altitude (m), par cfd-atm."""
    h = altitude.to_numpy(dtype=float)
    if not np.all((h >= 0.0) & (h <= H_TOP)):
        raise ErreurModele(f"Altitude_m hors de [0, {H_TOP:g}] m (cfd-atm)")
    t, p = ATMOSPHERE.temperature(h), ATMOSPHERE.pressure_geopotential(h)
    return {"rho": p / (R_AIR * t), "son": np.sqrt(GAMMA * R_AIR * t)}


class ModeleAero:
    """``calcul_aero`` : ``PARAMETRES`` → ``SORTIES``, à travers ``ModeleAeroElementaire``."""

    #: Abscisse du nez dans le repère du Fortran (m, x vers l'avant) : la seule donnée qui les relie.
    X_NEZ: ClassVar[float] = 4.9
    #: Les paramètres, tous obligatoires : (référence, min, max, sens). Ni la référence ni les bornes
    #: ne servent à calculer (exemples, affichage du domaine) : c'est le Fortran qui juge (iDomai).
    PARAMETRES: ClassVar[dict[str, tuple[Any, Any, Any, str]]] = {
        "Mach":        (0.8,  0.3,    2.0,     "nombre de Mach"),
        "Altitude_m":  (0.0,  0.0,    20000.0, "altitude pression, géopotentielle en atmosphère standard (m)"),
        "alpha_deg":   (0.0,  -20.0,  20.0,    "incidence (deg)"),
        "beta_deg":    (0.0,  -10.0,  10.0,    "dérapage (deg)"),
        "DL":          (0.0,  -20.0,  20.0,    "braquage en roulis (deg)"),
        "DM":          (0.0,  -20.0,  20.0,    "braquage en tangage (deg)"),
        "DN":          (0.0,  -20.0,  20.0,    "braquage en lacet (deg)"),
        "P_deg":       (0.0,  -360.0, 360.0,   "vitesse de roulis (deg/s)"),
        "Q_deg":       (0.0,  -360.0, 360.0,   "vitesse de tangage (deg/s)"),
        "R_deg":       (0.0,  -360.0, 360.0,   "vitesse de lacet (deg/s)"),
        "alpha_point": (0.0,  -180.0, 180.0,   "dérivée de l'incidence (deg/s)"),
        "beta_point":  (0.0,  -180.0, 180.0,   "dérivée du dérapage (deg/s)"),
        "xcdg":        (-3.7, -3.9,   -3.5,    "CDG depuis le nez, x vers l'avant (m) : négatif"),
        "ycdg":        (0.0,  -0.05,  0.05,    "CDG depuis le nez, y à droite (m)"),
        "zcdg":        (0.0,  -0.05,  0.05,    "CDG depuis le nez, z vers le bas (m)"),
        "iPropu":      (0,    0,      1,       "propulsion : 0 éteinte, 1 allumée"),
        "PP1":         (0.0,  None,   None,    "paramètre propulsif 1"),
        "PP2":         (0.0,  None,   None,    "paramètre propulsif 2"),
        "PP3":         (0.0,  None,   None,    "paramètre propulsif 3"),
    }
    #: Paramètres que ce code n'utilise pas : une valeur non nulle donne un avertissement.
    PARAMETRES_IGNORES: ClassVar[tuple[str, ...]] = ("DL", "PP1", "PP2", "PP3")

    #: Les sorties, dans l'ordre des colonnes.
    SORTIES: ClassVar[dict[str, str]] = {
        "CA":     "coefficient axial, statique, positif vers l'arrière (CA = −CX)",
        "CN":     "coefficient normal, statique, positif vers le haut (CN = −CZ)",
        "CY":     "coefficient latéral, statique, positif à droite",
        "Cl":     "moment de roulis au CDG, statique",
        "Cm":     "moment de tangage au CDG, statique, positif à cabrer",
        "Cn":     "moment de lacet au CDG, statique, positif nez à droite",
        "Clp":    "amortissement : roulis dû à P, par P·L/2V (1/rad)",
        "CYr":    "amortissement : force latérale due à R, par R·L/2V (1/rad)",
        "Cmq":    "amortissement : tangage dû à Q, par Q·L/2V (1/rad)",
        "CNq":    "amortissement : force normale due à Q, par Q·L/2V (1/rad)",
        "Cnr":    "amortissement : lacet dû à R, par R·L/2V (1/rad)",
        "Cmap":   "amortissement temporel : tangage dû à alpha_point, par alpha_point·L/2V (1/rad)",
        "Cnbp":   "amortissement temporel : lacet dû à beta_point, par beta_point·L/2V (1/rad)",
        "CA_tot": "coefficient axial total",
        "CN_tot": "coefficient normal total, amortissement compris",
        "CY_tot": "coefficient latéral total, amortissement compris",
        "Cl_tot": "moment de roulis au CDG, amortissement compris",
        "Cm_tot": "moment de tangage au CDG, amortissement compris",
        "Cn_tot": "moment de lacet au CDG, amortissement compris",
        "Fx":     "effort axial, axes corps FRD (N)",
        "Fy":     "effort latéral, axes corps FRD (N)",
        "Fz":     "effort normal, axes corps FRD (N)",
        "Mx":     "moment de roulis au CDG, amortissement compris (N·m)",
        "My":     "moment de tangage au CDG, amortissement compris (N·m)",
        "Mz":     "moment de lacet au CDG, amortissement compris (N·m)",
        "iDomai": "domaine de vol, numéro ; 0 : hors domaine",
    }
    #: Sorties que ce code ne modélise pas : rendues à 0, la valeur que ses moments supposent.
    SORTIES_NULLES: ClassVar[tuple[str, ...]] = ("CYr", "CNq")

    #: ``iDomai`` (0 : hors domaine) et le code d'erreur ``elem_ierr``, en clair.
    DOMAINES: ClassVar[dict[int, str]] = {
        0: "hors domaine", 1: "subsonique", 2: "transsonique", 3: "supersonique",
    }
    ETATS: ClassVar[dict[int, str]] = {
        0: "nominal", 1: "modèle non initialisé", 2: "hors grille (saturé ou extrapolé)", 3: "propulsion inconnue", 4:
        "vitesse nulle",
    }

    def __init__(self, bibliotheque: ModuleType | str | None = None, dossier: str | Path | None = None, *,
                 sondes: bool | None = None, verbose: bool = True) -> None:
        self.elementaire = ModeleAeroElementaire(bibliotheque, dossier, sondes=sondes, verbose=verbose)

    # -- propre à ce code ----------------------------------------------------------

    def vers_elementaire(self, entrees: pd.DataFrame) -> pd.DataFrame:
        """``PARAMETRES`` → arguments de AERCAL : CDG du nez à l'origine du Fortran, vitesse, pression dynamique."""
        atm = atmosphere(entrees["Altitude_m"])
        vitesse = entrees["Mach"] * atm["son"]
        return pd.DataFrame({
            "mach":   entrees["Mach"],
            "alpha":  entrees["alpha_deg"],
            "beta":   entrees["beta_deg"],
            "xg":     (entrees["xcdg"] + self.X_NEZ).round(9),
            "yg":     entrees["ycdg"],
            "zg":     entrees["zcdg"],
            "ipropu": entrees["iPropu"],
            "dm":     entrees["DM"],
            "dn":     entrees["DN"],
            "p":      entrees["P_deg"],
            "q":      entrees["Q_deg"],
            "r":      entrees["R_deg"],
            "alphap": entrees["alpha_point"],
            "betap":  entrees["beta_point"],
            "vit":    vitesse,
            "pdyn":   0.5 * atm["rho"] * vitesse**2,
        })

    def vers_sorties(self, entrees: pd.DataFrame, elem: pd.DataFrame) -> pd.DataFrame:
        """``SORTIES`` : les sorties du Fortran (``elem``), renommées et au signe standard."""
        qs = elem["pdyn"] * elem["sref"]
        qsl = qs * elem["lref"]
        return pd.DataFrame({
            "CA":     0.0 - elem["cx"],
            "CN":     0.0 - elem["cz"],
            "CY":     elem["cy"],
            "Cl":     elem["cl"],
            "Cm":     elem["cm"],
            "Cn":     elem["cn"],
            "Clp":    elem["clp"],
            "CYr":    0.0,
            "Cmq":    elem["cmq"],
            "CNq":    0.0,
            "Cnr":    elem["cnr"],
            "Cmap":   elem["cmap"],
            "Cnbp":   elem["cnbp"],
            "CA_tot": 0.0 - elem["fx"] / qs,
            "CN_tot": 0.0 - elem["fz"] / qs,
            "CY_tot": elem["fy"] / qs,
            "Cl_tot": elem["mx"] / qsl,
            "Cm_tot": elem["my"] / qsl,
            "Cn_tot": elem["mz"] / qsl,
            "Fx":     elem["fx"],
            "Fy":     elem["fy"],
            "Fz":     elem["fz"],
            "Mx":     elem["mx"],
            "My":     elem["my"],
            "Mz":     elem["mz"],
            "iDomai": elem["idomai"],
        })

    # -- commun à tous les codes -------------------------------------------------

    def verifier(self, entrees: pd.DataFrame) -> None:
        """Refuse un paramètre absent, un argument Fortran ou une sortie en entrée ; avertit d'un paramètre ignoré."""
        absents = [p for p in self.PARAMETRES if p not in entrees.columns]
        if absents:
            proches = [str(c) for c in entrees.columns if str(c).lower() in {a.lower() for a in absents}]
            raise ErreurModele(f"paramètre(s) absent(s) : {', '.join(absents)}"
                               + (f" — la casse compte, lu : {', '.join(proches)}" if proches else ""))
        fortran = [a for a in self.elementaire.arguments_calcul if a in entrees.columns and a not in self.PARAMETRES]
        if fortran:
            raise ErreurModele(f"{', '.join(fortran)} : argument(s) du Fortran, calculés par vers_elementaire — "
                               "les retirer, ou appeler calcul_aero_elementaire")
        sorties = [c for c in entrees.columns if c in (*self.SORTIES, "i_disp") or str(c).startswith(PREFIXE)]
        if sorties:
            raise ErreurModele(f"colonne(s) de sortie déjà présente(s) en entrée : {', '.join(sorties)}")
        if (entrees["xcdg"] > 0.0).any():
            warnings.warn("xcdg > 0 : CDG devant le nez (xcdg en m depuis le nez, négatif vers l'arrière)", stacklevel=3)
        for nom in self.PARAMETRES_IGNORES:
            if (entrees[nom] != 0).any():
                warnings.warn(f"{nom} ({self.PARAMETRES[nom][-1]}) n'est pas pris en compte par ce code : le résultat "
                              f"est celui de {nom} = 0", stacklevel=3)

    def calcul_aero(self, entrees: pd.DataFrame, n_tirage: int | None = None, *, i_disp: int | None = None,
                    graine: int | None = None, methode: str = "mc", csv: str | Path | None = None,
                    verbose: bool | None = None) -> pd.DataFrame:
        """``PARAMETRES`` (arguments d'init facultatifs) → entrées, ``SORTIES``, puis le Fortran préfixé ``elem_``.

        ``i_disp`` : 0 nominal, 1 dispersé (déduit de ``n_tirage`` s'il est absent) ;
        ``n_tirage`` : chaque ligne rejouée pour ``n_tirage`` tirages des lois (``graine``,
        ``methode`` : mc | lhs | sobol). ``csv`` : aussi en fichier. ``verbose`` : affiche plan,
        avancement et bilan (absent : celui de l'objet, vrai par défaut).
        """
        disperse = int(n_tirage is not None)
        if i_disp is not None and i_disp != disperse:
            raise ErreurModele(f"i_disp = {i_disp!r} et n_tirage = {n_tirage!r} : écrire 0 (nominal) sans n_tirage, "
                               "ou 1 (dispersé) avec")
        self.verifier(entrees)
        modele = self.elementaire
        df = modele.DISPERSIONS.croiser(entrees, n_tirage, graine=graine, methode=methode)
        transmis = [c for c in df.columns if c in modele.arguments_init]  # dont les tirages
        with SuiviCalcul(modele.NOM, modele.VERSION, "calcul_aero", entrees, len(df), n_tirage=n_tirage,
                         module=modele.bibliotheque.__file__, actif=modele.verbose if verbose is None else verbose,
                         note=f"non modélisé, rendu à 0 : {', '.join(self.SORTIES_NULLES)}" if self.SORTIES_NULLES else "") as suivi:
            elem = modele.calcul_aero_elementaire(self.vers_elementaire(df).assign(**df[transmis]), progres=suivi.avancer)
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
            suivi.bilan(sortie, {"iDomai": self.DOMAINES, "elem_ierr": self.ETATS}, resultats=list(self.SORTIES), csv=csv)
        return sortie

    def vers_cfd_dispersion(self, sortie: pd.DataFrame, *, sondes: bool | None = None) -> pd.DataFrame:
        """Une sortie de ``calcul_aero`` au format de cfd-dispersion (``valider_lot``, figures) :
        les paramètres, puis les colonnes ``elem_`` sans leur préfixe, tirages nommés ``CX_Biais``, ``CX_FE``…"""
        elem = sortie.loc[:, sortie.columns.str.startswith(PREFIXE)]
        elem = elem.rename(columns=lambda c: c[len(PREFIXE):])
        autres = [c for c in (*self.PARAMETRES, "tirage") if c in sortie.columns and c not in elem.columns]
        return self.elementaire.DISPERSIONS.vers_cfd_dispersion(pd.concat([sortie[autres], elem], axis=1), sondes=sondes)
