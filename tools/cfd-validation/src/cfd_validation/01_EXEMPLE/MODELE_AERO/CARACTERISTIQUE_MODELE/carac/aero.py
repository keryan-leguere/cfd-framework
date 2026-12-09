"""Le modèle aéro vu de l'extérieur : ``calcul_aero`` et ses paramètres standard, rien d'autre.

Aucun argument Fortran, aucune sonde, aucun import de ``VALIDATION/`` : la carte
d'identité juge ce que le modèle **rend** à son utilisateur, pas comment il le calcule.

Conventions (celles des sorties de ``calcul_aero``, axes corps FRD) et grandeurs
dérivées ajoutées ici, toutes sans dimension :

- ``CA = −cx`` (axial, positif vers l'arrière), ``CN = −cz`` (normal, positif vers le haut),
  ``CY = cy`` ; ``Cl``, ``Cm``, ``Cn`` = ``cl_tot``, ``cm_tot``, ``cn_tot`` (au CDG du point) ;
- axes aérodynamiques (dans le plan d'incidence, β = 0) : portance
  ``Cz = CN·cos α − CA·sin α``, traînée ``Cx = CA·cos α + CN·sin α``, finesse ``Cz / Cx``.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

#: Le dossier PYTHON/ du modèle, d'où l'on importe ``modele_aero`` comme le ferait un utilisateur.
DOSSIER_PYTHON = Path(__file__).resolve().parents[2] / "PYTHON"


def charger_modele() -> Any:
    """``ModeleAero()`` : le module compilé de PYTHON/ et sa surcouche."""
    if str(DOSSIER_PYTHON) not in sys.path:
        sys.path.insert(0, str(DOSSIER_PYTHON))
    from modele_aero import ModeleAero

    return ModeleAero()


class Aero:
    """Appels du modèle en paramètres standard, avec un point neutre et les grandeurs dérivées."""

    def __init__(self, modele: Any) -> None:
        self.modele = modele
        defauts = modele.defauts_init()
        #: point de référence des moments des tables (m, depuis l'origine du modèle) et longueur de référence
        self.x_ref = float(defauts["xref"])
        self.l_ref = float(defauts["lref"])
        self.s_ref = float(modele.SREF)
        self.parametres = tuple(modele.PARAMETRES)
        self.bornes = dict(modele.BORNES_PARAMETRES)
        self.domaines = {int(k): v[0] for k, v in modele.DOMAINES.items()}
        self.appels = 0

    # -- points ---------------------------------------------------------------

    def neutre(self, **valeurs: Any) -> dict[str, Any]:
        """Un point complet : tout à zéro (gouvernes au neutre, sans rotation, propulsion éteinte),
        CDG au point de référence des moments, altitude 0 — puis ``valeurs`` par-dessus."""
        point: dict[str, Any] = {p: 0.0 for p in self.parametres}
        point.update(ipropu=0, xg_mm=1000.0 * self.x_ref)
        inconnus = sorted(set(valeurs) - set(point))
        if inconnus:
            raise KeyError(f"paramètre(s) inconnu(s) de calcul_aero : {', '.join(inconnus)}")
        point.update(valeurs)
        return point

    def config(self, c: Any) -> dict[str, Any]:
        """Les paramètres standard d'une configuration de masse : CDG et propulsion."""
        return {"xg_mm": c.xg_mm, "yg_mm": c.yg_mm, "zg_mm": c.zg_mm, "ipropu": c.ipropu}

    @staticmethod
    def produit(**axes: Any) -> pd.DataFrame:
        """Produit croisé de colonnes (le dernier axe varie le plus vite)."""
        noms = list(axes)
        valeurs = [np.atleast_1d(np.asarray(axes[n], dtype=float)) for n in noms]
        grille = np.meshgrid(*valeurs, indexing="ij")
        return pd.DataFrame({n: g.ravel() for n, g in zip(noms, grille)})

    def plan(self, base: dict[str, Any], **axes: Any) -> pd.DataFrame:
        """Le produit des ``axes`` sur le point ``base`` (complété par ``neutre``)."""
        return self.completer(self.produit(**axes), base)

    def completer(self, df: pd.DataFrame, base: dict[str, Any]) -> pd.DataFrame:
        """Les lignes de ``df`` telles quelles, les paramètres absents pris dans ``base`` puis ``neutre``."""
        df = df.copy()
        point = self.neutre(**{k: v for k, v in base.items() if k not in df.columns})
        for k, v in point.items():
            if k not in df.columns:
                df[k] = v
        return df

    # -- appels ---------------------------------------------------------------

    def calculer(self, entrees: pd.DataFrame, n_tirage: int | None = None, *, graine: int | None = None,
                 ) -> pd.DataFrame:
        """``calcul_aero`` puis les grandeurs dérivées. Les colonnes en plus de ``entrees`` suivent."""
        self.appels += len(entrees) * (n_tirage or 1)
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # un paramètre ignoré non nul serait une faute du script
            sortie = self.modele.calcul_aero(entrees, n_tirage, i_disp=0 if n_tirage is None else 1,
                                             graine=graine)
        return self.deriver(sortie)

    @staticmethod
    def deriver(s: pd.DataFrame) -> pd.DataFrame:
        """Coefficients au sens de l'utilisateur (CA, CN…), axes aérodynamiques, finesse."""
        s = s.copy()
        a = np.radians(s["alpha"].to_numpy(dtype=float))
        s["CA"] = -s["cx"]
        s["CN"] = -s["cz"]
        s["CY"] = s["cy"]
        s["Cl"] = s["cl_tot"]
        s["Cm"] = s["cm_tot"]
        s["Cn"] = s["cn_tot"]
        s["Cz"] = s["CN"] * np.cos(a) - s["CA"] * np.sin(a)
        s["Cx"] = s["CA"] * np.cos(a) + s["CN"] * np.sin(a)
        with np.errstate(divide="ignore", invalid="ignore"):
            s["finesse"] = np.where(s["Cx"] != 0.0, s["Cz"] / s["Cx"], np.nan)
        return s

    def domaine_mach(self, mach: np.ndarray) -> np.ndarray:
        """``idomai`` le long d'un balayage de Mach, au point neutre (ce que montrent les bandes)."""
        s = self.calculer(self.plan({}, mach=mach))
        return s["idomai"].to_numpy()

    def depend_de_l_altitude(self, machs: np.ndarray, altitudes: tuple[float, ...]) -> float:
        """Écart max des coefficients entre les altitudes extrêmes : 0 si le modèle n'en dépend pas.

        Les cartes Mach × altitude calculent l'équilibre une fois par Mach et passent
        à l'altitude par la pression dynamique : c'est exact si et seulement si ce nombre est nul.
        """
        lignes = [self.plan({}, mach=machs, alpha=[0.0, 8.0], dm=[0.0, 10.0]).assign(altitude=h)
                  for h in (min(altitudes), max(altitudes))]
        bas, haut = (self.calculer(d) for d in lignes)
        colonnes = ["CA", "CN", "CY", "Cl", "Cm", "Cn"]
        return float(np.nanmax(np.abs(bas[colonnes].to_numpy() - haut[colonnes].to_numpy())))
