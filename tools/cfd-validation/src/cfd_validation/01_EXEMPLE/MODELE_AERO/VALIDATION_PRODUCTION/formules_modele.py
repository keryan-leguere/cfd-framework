"""Les formules du modèle aéro, déclarées une fois : ce que le code doit calculer.

Le fichier à réécrire pour un autre code (avec ``tables_modele.py``). Trois familles :

- **reconstruction** — chaque coefficient est la somme des tables lues (les
  sondes ``valid_tab_*``, donc ce que le code a vraiment lu) et des incréments ;
- **transport des moments** — du point de référence au CDG :
  ``M(G) = M(R) + (R − G) × F``, adimensionné par ``LREF`` ;
- **symétrie** — latérale (β, yg, δn changent de signe : CY, Cl, Cn impairs,
  CX, CZ, Cm pairs) et longitudinale (α, zg, à gouvernes nulles : CZ, Cm impairs).

Une formule reçoit ``d``, le tableau rendu par ``calcul_aero_elementaire`` :
une colonne par argument (init comprise), par sortie et par sonde. Elle s'écrit
d'après la **spécification** (ici les commentaires de ``SOURCES/aero_modele.f``
et ``DOC/``), dans l'ordre des opérations du code quand on veut l'identité bit
pour bit ; sinon on déclare une tolérance et on la justifie.

Pour ajouter une formule : une ``Formule`` de plus dans ``declarer_formules``.
Pour une symétrie : une ``Symetrie`` dans ``declarer_symetries``.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from tables_modele import DEFAUTS, ModeleAero

from cfd_validation import Formule, Symetrie, tirer_points

__all__ = ["DOMAINE_INIT", "GRAINE", "POINTS", "declarer_formules", "declarer_symetries", "points_formules"]

#: Points tirés (hypercube latin) et graine : deux exécutions appellent le code aux mêmes points.
POINTS = 2000
GRAINE = 2026
#: Les arguments des phases d'init varient aussi : un point de référence et un biais
#: fixes laisseraient passer une formule de transport qui les ignore.
#: Les dispersions (AERDSP) aussi : biais et facteurs tirés partout, pour que chaque
#: formule soit vérifiée avec la valeur dispersée, pas seulement au tirage neutre.
DOMAINE_INIT: dict[str, tuple[Any, Any]] = {
    # aerini, aercfg
    "xref":   ( 1.10, 1.30),
    "yref":   (-0.02, 0.02),
    "zref":   (-0.02, 0.02),
    "lref":   ( 0.15, 0.25),
    "biaicx": (-0.01, 0.01),
    # aerdsp : biais
    "bcx":    (-0.02, 0.02),
    "bcz":    (-0.02, 0.02),
    "bcm":    (-0.02, 0.02),
    "bcn":    (-0.02, 0.02),
    # aerdsp : facteurs
    "fcx":    ( 0.80, 1.20),
    "fcy":    ( 0.80, 1.20),
    "fcz":    ( 0.80, 1.20),
    "fcl":    ( 0.80, 1.20),
    "fcm":    ( 0.80, 1.20),
    "fcn":    ( 0.80, 1.20),
    "fdcxp":  ( 0.80, 1.20),
    "fdcmg":  ( 0.80, 1.20),
}
#: AERDSP : coefficient → (biais | None, facteur, sonde nominale juste avant dispersion, sonde dispersée),
#: les sondes nommées par ModeleAero (SONDE_NOMINALE, SONDE_DISPERSEE).
DISPERSIONS: dict[str, tuple[str | None, str, str, str]] = {
    c: (b, f, *ModeleAero.sondes_dispersion()[c]) for c, (b, f) in ModeleAero.correspondance().items()
}

# -- les formules ----------------------------------------------------------------------


def _propulsion(d: pd.DataFrame) -> Any:
    """ΔCX_prop dispersé, lu seulement propulsion allumée (sinon la sonde reste NaN et rien n'est ajouté)."""
    return np.where(d["ipropu"] == 1, d["valid_dsp_dcxp"], 0.0)


#: DCXB n'est lue qu'au-dessus de ce Mach (MDCXB de SOURCES/aero_dim.inc).
MACH_DCXB = 0.8


def _derapage(d: pd.DataFrame) -> Any:
    """ΔCX_β, lu seulement pour Mach > 0.8 (sinon la sonde reste NaN et rien n'est ajouté)."""
    return np.where(d["mach"] > MACH_DCXB, d["valid_tab_dcxb"], 0.0)


def _bras(d: pd.DataFrame) -> tuple[Any, Any, Any]:
    """(R − G) / LREF ; le code range 1/LREF une fois pour toutes à l'init (ULREF) et multiplie."""
    inverse = 1.0 / d["lref"]
    return (d["xref"] - d["xg"]) * inverse, (d["yref"] - d["yg"]) * inverse, (d["zref"] - d["zg"]) * inverse


def _cl(d: pd.DataFrame) -> Any:
    _, ry, rz = _bras(d)
    return d["valid_dsp_cl"] + ry * d["cz"] - rz * d["cy"]


def _cm(d: pd.DataFrame) -> Any:
    rx, _, rz = _bras(d)
    return (d["valid_dsp_cm"] + d["valid_dsp_dcmg"]) + rz * d["cx"] - rx * d["cz"]


def _cn(d: pd.DataFrame) -> Any:
    rx, ry, _ = _bras(d)
    return d["valid_dsp_cn"] + rx * d["cy"] - ry * d["cx"]


def _dispersee(coeff: str) -> Any:
    """La valeur dispersée attendue, B + F · nominale (facteur seul : F · nominale), dans l'ordre de AERCAL."""
    biais, facteur, nominale, _ = DISPERSIONS[coeff]

    def attendu(d: pd.DataFrame) -> Any:
        produit = d[facteur] * d[nominale]
        return produit if biais is None else d[biais] + produit

    return attendu


def declarer_formules() -> list[Formule]:
    """Dispersion de chaque valeur lue (AERDSP), reconstruction des coefficients, transport des moments."""
    reconstruction, transport, dispersion = "reconstruction", "transport des moments", "dispersion (AERDSP)"
    formules = [
        Formule(f"{coeff} dispersé", dsp, famille=dispersion,
                expression=(f"{coeff}' = {f.upper()}·{coeff}_nom" if b is None
                            else f"{coeff}' = {b.upper()} + {f.upper()}·{coeff}_nom"),
                attendu=_dispersee(coeff),
                description=f"Convention linéaire de cfd-dispersion, appliquée à la valeur nominale juste "
                            f"avant la dispersion ({nom} → {dsp})" + (" ; facteur seul." if b is None else "."))
        for coeff, (b, f, nom, dsp) in DISPERSIONS.items()
    ]
    return [
        *formules,
        Formule("CX", "cx", famille=reconstruction,
                expression="CX = CX' + [M > 0.8]·ΔCX_β + ipropu·ΔCX_prop' + biais",
                attendu=lambda d: ((d["valid_dsp_cx"] + _derapage(d)) + _propulsion(d)) + d["biaicx"],
                description="Force axiale : table (Mach, α) dispersée, incrément en dérapage au-dessus de "
                            "Mach 0.8, propulsion dispersée si allumée, biais de configuration (AERCFG) "
                            "ajouté après les sondes."),
        Formule("CY", "cy", famille=reconstruction, expression="CY = CY'",
                attendu=lambda d: d["valid_dsp_cy"],
                description="Force latérale : la table (Mach, β) dispersée, seule."),
        Formule("CZ", "cz", famille=reconstruction, expression="CZ = CZ' + ΔCZ_voil",
                attendu=lambda d: d["valid_dsp_cz"] + d["valid_tab_dczr"],
                description="Force normale : table (Mach, α) dispersée et incrément de voilure (table en radians)."),
        Formule("Cl", "cl", famille=transport, expression="Cl = Cl' + (yref − yg)/lref·CZ − (zref − zg)/lref·CY",
                attendu=_cl,
                description="Roulis transporté au CDG : M(G) = M(R) + (R − G) × F, composante x."),
        Formule("Cm", "cm", famille=transport,
                expression="Cm = Cm' + ΔCm_gouv' + (zref − zg)/lref·CX − (xref − xg)/lref·CZ",
                attendu=_cm,
                description="Tangage : table et incrément des gouvernes (5D), dispersés, puis transport au CDG, composante y."),
        Formule("Cn", "cn", famille=transport, expression="Cn = Cn' + (xref − xg)/lref·CY − (yref − yg)/lref·CX",
                attendu=_cn,
                description="Lacet transporté au CDG, composante z."),
    ]


#: Les deux symétries ne sont pas exactes au bit près : au point miroir, l'interpolation
#: tombe dans la maille symétrique, où le poids t devient 1 − t calculé autrement.
RTOL_MIROIR, ATOL_MIROIR = 1e-12, 1e-14
JUSTIFICATION_MIROIR = (
    "Au point miroir, chaque table est interpolée dans la maille symétrique : le poids t "
    "y devient 1 − t, calculé autrement, d'où quelques ULP par table (mesuré : |Δ| ≤ 4.4e-16 "
    "sur 4000 points, jusqu'à 16 000 ULP sur un moment proche de zéro). 1e-14 en absolu "
    "laisse un facteur 20, et rien de plus : une table non symétrique décalerait de 1e-4."
)


def declarer_symetries() -> list[Symetrie]:
    """Latérale (plan xz) et longitudinale (plan xy, gouvernes au neutre)."""
    return [
        Symetrie(
            "latérale", transformation={"beta": -1, "yg": -1, "dn": -1},
            parites={"cx": 1, "cy": -1, "cz": 1, "cl": -1, "cm": 1, "cn": -1, "ierr": 1},
            fixes={"yref": 0.0, "bcn": 0.0},
            expression="β → −β, yg → −yg, δn → −δn",
            description="Le véhicule est symétrique par rapport au plan xz : point de référence dans le plan "
                        "(yref = 0), gouverne de direction en miroir. Biais de Cn nul : un biais est une "
                        "dissymétrie (Cn ≠ 0 à β = 0), il n'a pas de miroir ; les facteurs, si.",
            rtol=RTOL_MIROIR, atol=ATOL_MIROIR, justification=JUSTIFICATION_MIROIR,
        ),
        Symetrie(
            "longitudinale", transformation={"alpha": -1, "zg": -1},
            parites={"cx": 1, "cy": 1, "cz": -1, "cm": -1, "ierr": 1},
            fixes={"dm": 0.0, "dn": 0.0, "zref": 0.0, "bcz": 0.0, "bcm": 0.0},
            expression="α → −α, zg → −zg",
            description="Symétrie par rapport au plan xy, vraie à gouvernes nulles seulement : l'incrément des "
                        "gouvernes couple α et β (angles polaires) et n'a pas de miroir vertical. Cl et Cn ne "
                        "sont pas déclarés : ils dépendent de β, qui ne change pas. Biais de CZ et Cm nuls "
                        "(dissymétries, sans miroir).",
            rtol=RTOL_MIROIR, atol=ATOL_MIROIR, justification=JUSTIFICATION_MIROIR,
        ),
    ]


# -- les points ----------------------------------------------------------------------


def points_formules(modele: ModeleAero, n: int = POINTS, graine: int = GRAINE) -> tuple[pd.DataFrame, dict[str, tuple[Any, Any]]]:
    """``n`` points (hypercube latin) dans ``BORNES`` et ``DOMAINE_INIT`` ; les autres arguments aux défauts.

    Rend les points, une colonne par argument dans l'ordre du code, et le domaine tiré.
    """
    domaine = {**DOMAINE_INIT, **type(modele).BORNES}
    tires = tirer_points(domaine, n, graine=graine)
    points = pd.DataFrame({c: tires[c] if c in tires else np.full(n, DEFAUTS[c]) for c in modele.colonnes_entree})
    return points, domaine
