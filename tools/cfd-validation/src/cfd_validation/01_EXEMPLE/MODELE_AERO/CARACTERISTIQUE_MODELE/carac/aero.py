"""Le modèle aéro vu de l'extérieur : ``calcul_aero`` et ses paramètres standard, rien d'autre.

Aucun argument Fortran, aucune sonde, aucun import de ``VALIDATION/`` : la carte
d'identité juge ce que le modèle **rend** à son utilisateur, pas comment il le calcule.

Les grandeurs sont les ``SORTIES`` de la surcouche, lues telles quelles :

- ``CA`` (axial, positif vers l'arrière), ``CN`` (normal, positif vers le haut), ``CY`` ;
  ``Cl``, ``Cm``, ``Cn`` statiques au CDG du point, ``Cl_tot``, ``Cm_tot``, ``Cn_tot`` avec
  l'amortissement ; ``Clp``, ``Cmq``, ``Cmap``, ``Cnr``, ``Cnbp``, les dérivées d'amortissement ;
- axes aérodynamiques (dans le plan d'incidence) : portance ``Cz``, traînée ``Cx``, ``finesse``.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

#: Le dossier de la surcouche, d'où l'on importe ``modele_aero`` comme le ferait un utilisateur.
DOSSIER_SURCOUCHE = Path(__file__).resolve().parents[2] / "PYTHON" / "2_SURCOUCHE"


def charger_modele() -> Any:
    """``ModeleAero()`` : le module compilé de PYTHON/ et sa surcouche."""
    if str(DOSSIER_SURCOUCHE) not in sys.path:
        sys.path.insert(0, str(DOSSIER_SURCOUCHE))
    from modele_aero import ModeleAero

    return ModeleAero()


class Aero:
    """Appels du modèle en paramètres standard, avec un point neutre et des plans croisés."""

    def __init__(self, modele: Any, nez_modele_mm: float = 0.0) -> None:
        self.modele = modele
        #: abscisse du nez dans le repère du modèle (mm) : tout le reste de ``carac/`` compte depuis le nez
        self.nez_modele_mm = float(nez_modele_mm)
        defauts = modele.elementaire.defauts_init()
        #: point de référence des moments des tables (m, depuis le nez), longueur et surface
        self.x_ref = float(defauts["xref"]) - self.nez_modele_mm / 1000.0
        self.l_ref = float(defauts["lref"])
        self.s_ref = float(defauts["sref"])
        self.parametres = tuple(modele.PARAMETRES)
        self.bornes = {nom: (bas, haut) for nom, (_, bas, haut, _) in modele.PARAMETRES.items()}
        self.domaines = {numero: nom for numero, nom in modele.DOMAINES.items() if numero}  # 0 : hors domaine
        self.appels = 0

    # -- points ---------------------------------------------------------------

    def neutre(self, **valeurs: Any) -> dict[str, Any]:
        """Un point complet : tout à zéro (gouvernes au neutre, sans rotation, propulsion éteinte),
        CDG au point de référence des moments, altitude 0 — puis ``valeurs`` par-dessus."""
        point: dict[str, Any] = {p: 0.0 for p in self.parametres}
        point.update(ipropu=0, xg_mm=1000.0 * self.x_ref + self.nez_modele_mm)
        inconnus = sorted(set(valeurs) - set(point))
        if inconnus:
            raise KeyError(f"paramètre(s) inconnu(s) de calcul_aero : {', '.join(inconnus)}")
        point.update(valeurs)
        return point

    def config(self, c: Any) -> dict[str, Any]:
        """Les paramètres standard d'une configuration de masse : CDG et propulsion.

        Le CDG passe du repère de ``vehicule.yaml`` (nez, FRD) à celui de ``calcul_aero`` (FLU,
        origine du modèle) : x décalé de la position du nez, y et z changés de signe.
        """
        return {"xg_mm": c.xg_mm + self.nez_modele_mm, "yg_mm": 0.0 - c.yg_mm, "zg_mm": 0.0 - c.zg_mm,
                "ipropu": c.ipropu}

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
        """``calcul_aero`` ; les colonnes en plus de ``entrees`` suivent."""
        self.appels += len(entrees) * (n_tirage or 1)
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # un paramètre ignoré non nul serait une faute du script
            sortie: pd.DataFrame = self.modele.calcul_aero(entrees, n_tirage, graine=graine,
                                                           i_disp=0 if n_tirage is None else 1)
        return sortie

    def domaine_mach(self, mach: np.ndarray) -> np.ndarray:
        """``idomai`` le long d'un balayage de Mach, au point neutre (ce que montrent les bandes)."""
        s = self.calculer(self.plan({}, mach=mach))
        return s["idomai"].to_numpy()

    def plages_mach(self) -> dict[int, tuple[float, float]]:
        """``{idomai: (premier Mach, premier Mach au-delà)}`` au point neutre, lu sur un balayage au centième.

        Les limites des domaines sont dans le Fortran : on les observe, on ne les recopie pas.
        """
        bas, haut = self.bornes["mach"]
        mach = np.round(np.linspace(bas, haut, round(100 * (haut - bas)) + 1), 2)
        idomai = self.domaine_mach(mach)
        plages = {}
        for numero in self.domaines:
            rangs = np.flatnonzero(idomai == numero)
            if rangs.size:
                plages[numero] = (float(mach[rangs[0]]), float(mach[min(rangs[-1] + 1, mach.size - 1)]))
        return plages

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
