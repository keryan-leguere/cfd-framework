"""Les formules du modèle aéro, déclarées une fois : ce que le code doit calculer.

Le fichier à réécrire pour un autre code (avec ``tables_modele.py``). Familles :

- **reconstruction** — chaque coefficient est la somme des tables lues (les
  sondes ``valid_tab_*``, donc ce que le code a vraiment lu) et des incréments ;
- **transport des moments** — du point de référence au CDG :
  ``M(G) = M(R) + (R − G) × F``, adimensionné par ``LREF`` ;
- **amortissement** — ``clp … cnbp`` : la dérivée lue dans sa table, telle quelle ;
- **efforts** — ``fx … mz``, coefficients (moments amortissement compris) fois
  ``pdyn·sref`` (fois ``lref`` pour les moments) ;
- **domaine** — ``idomai``, le numéro du domaine de vol ;
- **symétrie** — latérale (β, yg, δn changent de signe : CY, Cl, Cn impairs,
  CX, CZ, Cm pairs) et longitudinale (α, zg, à gouvernes nulles : CZ, Cm impairs), et les
  mêmes pour les efforts, les vitesses angulaires changeant aussi de signe.

Une formule reçoit ``d``, le tableau rendu par ``calcul_aero_elementaire`` :
une colonne par argument (init comprise), par sortie et par sonde. Elle s'écrit
d'après la **spécification** (ici les commentaires de ``SOURCES/aero_modele.f``
et ``DOC/``), dans l'ordre des opérations du code quand on veut l'identité bit
pour bit ; sinon on déclare une tolérance et on la justifie.

Pour ajouter une formule : une ``Formule`` de plus dans ``declarer_formules``.
Pour une symétrie : une ``Symetrie`` dans ``declarer_symetries``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import numpy as np
import pandas as pd
from tables_modele import DEFAUTS, ModeleAeroElementaire

from cfd_validation import Formule, Symetrie, tirer_points

__all__ = ["DOMAINE_INIT", "EFFORTS", "GRAINE", "POINTS", "declarer_formules", "declarer_symetries", "points_formules"]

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
    "sref":   ( 0.025, 0.040),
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
_DSP = ModeleAeroElementaire.DISPERSIONS
#: AERDSP : coefficient → (biais | None, facteur, sonde nominale juste avant dispersion, sonde dispersée).
DISPERSIONS: dict[str, tuple[str | None, str, str, str]] = {
    c: (b, f, *_DSP.sondes[c]) for c, (b, f) in _DSP.correspondance.items()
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


#: ``DEG`` de AERCAL : degrés par radian, recopié pour calculer comme lui.
DEG = 57.295779513082321


def _reduite(d: pd.DataFrame) -> Any:
    """LREF / (2 V) : multiplie une vitesse angulaire en rad/s."""
    return d["lref"] / (2.0 * d["vit"])


def _dcl(d: pd.DataFrame) -> Any:
    return d["valid_tab_clp"] * (d["p"] / DEG) * _reduite(d)


def _dcm(d: pd.DataFrame) -> Any:
    return (d["valid_tab_cmq"] * (d["q"] / DEG) * _reduite(d)
            + d["valid_tab_cmap"] * (d["alphap"] / DEG) * _reduite(d))


def _dcn(d: pd.DataFrame) -> Any:
    return (d["valid_tab_cnr"] * (d["r"] / DEG) * _reduite(d)
            + d["valid_tab_cnbp"] * (d["betap"] / DEG) * _reduite(d))


def _qs(d: pd.DataFrame) -> Any:
    return d["pdyn"] * d["sref"]


#: Les efforts au CDG, axes corps FRD (N, N·m) : sortie → ce qu'elle doit valoir, dans l'ordre de AERCAL.
EFFORTS: dict[str, Callable[[pd.DataFrame], Any]] = {
    "fx": lambda d: _qs(d) * d["cx"],
    "fy": lambda d: _qs(d) * d["cy"],
    "fz": lambda d: _qs(d) * d["cz"],
    "mx": lambda d: _qs(d) * d["lref"] * (d["cl"] + _dcl(d)),
    "my": lambda d: _qs(d) * d["lref"] * (d["cm"] + _dcm(d)),
    "mz": lambda d: _qs(d) * d["lref"] * (d["cn"] + _dcn(d)),
}
_AMORTISSEMENT = {
    "mx": "Clp·p", "my": "Cmq·q + Cmα̇·α̇", "mz": "Cnr·r + Cnβ̇·β̇",
}

#: Les dérivées d'amortissement rendues par AERCAL (1/rad) : sortie → ce qu'elle dérive, par quoi.
AMORTISSEMENT: dict[str, str] = {
    "clp": "roulis par la vitesse de roulis", "cmq": "tangage par la vitesse de tangage",
    "cmap": "tangage par la dérivée de l'incidence", "cnr": "lacet par la vitesse de lacet",
    "cnbp": "lacet par la dérivée du dérapage",
}


def _sonde(nom: str) -> Callable[[pd.DataFrame], Any]:
    return lambda d: d[f"valid_tab_{nom}"]


#: Domaine de validité des arguments de AERCAL, bornes comprises (fonction IDOMF) ; en dehors : idomai = 0.
VALIDITE: dict[str, tuple[float, float]] = {
    "mach": (0.3, 2.0), "alpha": (-20.0, 20.0), "beta": (-10.0, 10.0),
    "xg": (1.0, 1.4), "yg": (-0.05, 0.05), "zg": (-0.05, 0.05), "dm": (-20.0, 20.0), "dn": (-20.0, 20.0),
    "p": (-360.0, 360.0), "q": (-360.0, 360.0), "r": (-360.0, 360.0),
    "alphap": (-180.0, 180.0), "betap": (-180.0, 180.0),
}


def _idomai(d: pd.DataFrame) -> Any:
    """1 subsonique (M < 0.8), 2 transsonique (M < 1.2), 3 supersonique ; 0 hors validité ou calcul non nominal."""
    dedans = np.logical_and.reduce([d[c].between(lo, hi) for c, (lo, hi) in VALIDITE.items()])
    numero = np.where(d["mach"] < 0.8, 1, np.where(d["mach"] < 1.2, 2, 3))
    return np.where(dedans & (d["ierr"] == 0), numero, 0)


def _dispersee(coeff: str) -> Any:
    """La valeur dispersée attendue, B + F · nominale (facteur seul : F · nominale), dans l'ordre de AERCAL."""
    biais, facteur, nominale, _ = DISPERSIONS[coeff]

    def attendu(d: pd.DataFrame) -> Any:
        produit = d[facteur] * d[nominale]
        return produit if biais is None else d[biais] + produit

    return attendu


def declarer_formules() -> list[Formule]:
    """Dispersion (AERDSP), reconstruction, transport des moments, amortissement, efforts, domaine."""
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
        *(Formule(nom.upper(), nom, famille="amortissement", attendu=_sonde(nom),
                  expression=f"{nom.upper()} = {nom.upper()}(Mach)",
                  description=f"Amortissement en {sens} réduite : la table, seule (non dispersée).")
          for nom, sens in AMORTISSEMENT.items()),
        *(Formule(nom, nom, famille="efforts", attendu=attendu,
                  expression=(f"{nom} = pdyn·sref·lref·(C{'lmn'['xyz'.index(nom[1])]} + [{_AMORTISSEMENT[nom]}]·lref/2V)"
                              if nom in _AMORTISSEMENT else f"{nom} = pdyn·sref·C{nom[1].upper()}"),
                  description=("Moment au CDG (N·m), amortissement compris ; vitesses angulaires en rad/s."
                               if nom in _AMORTISSEMENT else "Effort, axes corps FRD (N)."))
          for nom, attendu in EFFORTS.items()),
        Formule("idomai", "idomai", famille="domaine",
                expression="1 si M < 0.8, 2 si M < 1.2, 3 sinon ; 0 hors validité ou si ierr ≠ 0",
                attendu=_idomai,
                description="Numéro du domaine de vol ; bornes de validité comprises (VALIDITE)."),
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


#: Les efforts valent les coefficients fois pdyn·sref ≤ 12 000 N (domaine tiré) : l'absolu suit.
ATOL_MIROIR_EFFORTS = 1e-10
JUSTIFICATION_MIROIR_EFFORTS = (
    "Même écart d'interpolation que sur les coefficients (|Δ| ≤ 4.4e-16), multiplié par pdyn·sref, au plus "
    "12 000 N dans le domaine tiré : 1e-14 sur un coefficient devient 1e-10 sur un effort."
)


#: Ce que change chaque plan miroir dans les entrées.
MIROIR_LATERAL: dict[str, float] = {"beta": -1, "yg": -1, "dn": -1}
MIROIR_LONGITUDINAL: dict[str, float] = {"alpha": -1, "zg": -1}


def declarer_symetries() -> list[Symetrie]:
    """Latérale (plan xz) et longitudinale (plan xy, gouvernes au neutre), coefficients puis efforts."""
    coefficients = _symetries_coefficients()
    laterale, longitudinale = coefficients
    efforts = [
        replace(laterale, nom="latérale, efforts",
                transformation={**MIROIR_LATERAL, "p": -1, "r": -1, "betap": -1},
                parites={"fx": 1, "fy": -1, "fz": 1, "mx": -1, "my": 1, "mz": -1, "idomai": 1},
                expression=f"{laterale.expression}, p → −p, r → −r, β̇ → −β̇",
                description="La symétrie latérale des efforts : les vitesses angulaires de roulis et de lacet "
                            "changent aussi de signe, l'amortissement avec elles.",
                atol=ATOL_MIROIR_EFFORTS, justification=JUSTIFICATION_MIROIR_EFFORTS),
        replace(longitudinale, nom="longitudinale, efforts",
                transformation={**MIROIR_LONGITUDINAL, "q": -1, "alphap": -1},
                parites={"fx": 1, "fy": 1, "fz": -1, "my": -1, "idomai": 1},
                expression=f"{longitudinale.expression}, q → −q, α̇ → −α̇",
                description="La symétrie longitudinale des efforts : la vitesse de tangage et la dérivée de "
                            "l'incidence changent aussi de signe.",
                atol=ATOL_MIROIR_EFFORTS, justification=JUSTIFICATION_MIROIR_EFFORTS),
    ]
    return [*coefficients, *efforts]


def _symetries_coefficients() -> tuple[Symetrie, Symetrie]:
    return (
        Symetrie(
            "latérale", transformation=MIROIR_LATERAL,
            parites={"cx": 1, "cy": -1, "cz": 1, "cl": -1, "cm": 1, "cn": -1, "ierr": 1},
            fixes={"yref": 0.0, "bcn": 0.0},
            expression="β → −β, yg → −yg, δn → −δn",
            description="Le véhicule est symétrique par rapport au plan xz : point de référence dans le plan "
                        "(yref = 0), braquage en lacet en miroir. Biais de Cn nul : un biais est une "
                        "dissymétrie (Cn ≠ 0 à β = 0), il n'a pas de miroir ; les facteurs, si.",
            rtol=RTOL_MIROIR, atol=ATOL_MIROIR, justification=JUSTIFICATION_MIROIR,
        ),
        Symetrie(
            "longitudinale", transformation=MIROIR_LONGITUDINAL,
            parites={"cx": 1, "cy": 1, "cz": -1, "cm": -1, "ierr": 1},
            fixes={"dm": 0.0, "dn": 0.0, "zref": 0.0, "bcz": 0.0, "bcm": 0.0},
            expression="α → −α, zg → −zg",
            description="Symétrie par rapport au plan xy, vraie à gouvernes nulles seulement : l'incrément des "
                        "gouvernes couple α et β (angles polaires) et n'a pas de miroir vertical. Cl et Cn ne "
                        "sont pas déclarés : ils dépendent de β, qui ne change pas. Biais de CZ et Cm nuls "
                        "(dissymétries, sans miroir).",
            rtol=RTOL_MIROIR, atol=ATOL_MIROIR, justification=JUSTIFICATION_MIROIR,
        ),
    )


# -- les points ----------------------------------------------------------------------


def points_formules(modele: ModeleAeroElementaire, n: int = POINTS, graine: int = GRAINE) -> tuple[pd.DataFrame, dict[str, tuple[Any, Any]]]:
    """``n`` points (hypercube latin) dans ``BORNES`` et ``DOMAINE_INIT`` ; les autres arguments aux défauts.

    Rend les points, une colonne par argument dans l'ordre du code, et le domaine tiré.
    """
    domaine = {**DOMAINE_INIT, **type(modele).BORNES}
    tires = tirer_points(domaine, n, graine=graine)
    points = pd.DataFrame({c: tires[c] if c in tires else np.full(n, DEFAUTS[c]) for c in modele.colonnes_entree})
    return points, domaine
