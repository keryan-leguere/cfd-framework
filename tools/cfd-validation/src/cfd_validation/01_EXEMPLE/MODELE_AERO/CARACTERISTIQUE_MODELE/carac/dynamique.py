"""Stabilité dynamique : modes linéarisés autour du vol rectiligne (α = β = 0), inerties déclarées.

Trois modes découplés, angles en radians, gravité négligée (période courte devant
l'évolution de la trajectoire) :

- **oscillation d'incidence** (mode court), état ``(α, q)`` ::

      α̇ = Zα·α + (1 + Zq)·q                  Zα = q∞·S·CZα / (m·V)          (CZα = −CNα)
      q̇ = (Mα + Mα̇·Zα)·α + (Mq + Mα̇·(1 + Zq))·q
                                             Zq = −q∞·S·L·CNq / (2·m·V²)
                                             Mα = q∞·S·L·Cmα / Iyy
                                             Mq = q∞·S·L²·Cmq / (2·V·Iyy), Mα̇ idem avec Cmα̇

- **oscillation de lacet**, état ``(β, r)`` ::

      β̇ = Yβ·β + (Yr − 1)·r                  Yβ = q∞·S·CYβ / (m·V)
      ṙ = (Nβ + Nβ̇·Yβ)·β + (Nr + Nβ̇·(Yr − 1))·r
                                             Yr = q∞·S·L·CYr / (2·m·V²)
                                             Nβ = q∞·S·L·Cnβ / Izz, Nr, Nβ̇ idem

  ``Zq`` et ``Yr`` (les amortissements en force ``CNq`` et ``CYr``) sont en général petits devant 1 :
  un modèle qui ne les a pas les rend à 0 et retrouve les formules classiques.

- **roulis amorti** : ``ṗ = Lp·p``, constante de temps ``τ = −1/Lp``,
  ``Lp = q∞·S·L²·Clp / (2·V·Ixx)``.

Pour un mode à deux états de matrice ``A`` : ``ωn² = det A`` et ``ζ = −tr A / (2·ωn)``
quand ``det A > 0`` ; ``det A ≤ 0`` est une **divergence statique** (marge négative) :
pas de pulsation, et le temps de doublement ``ln 2 / λmax`` le dit.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

G0 = 9.80665


def mode_deux_etats(a11: np.ndarray, a12: np.ndarray | float, a21: np.ndarray, a22: np.ndarray) -> dict[str, np.ndarray]:
    """Pulsation propre, amortissement, pôles d'une matrice 2×2 donnée élément par élément."""
    tr = a11 + a22
    det = a11 * a22 - a12 * a21
    disc = tr**2 - 4.0 * det + 0j
    l1 = (tr + np.sqrt(disc)) / 2.0
    l2 = (tr - np.sqrt(disc)) / 2.0
    with np.errstate(invalid="ignore", divide="ignore"):
        wn = np.where(det > 0.0, np.sqrt(np.abs(det)), np.nan)
        zeta = np.where(det > 0.0, -tr / (2.0 * wn), np.nan)
        wd = np.abs(l1.imag)
        frequence = np.where(wd > 0.0, wd / (2.0 * np.pi), np.nan)
        lmax = np.maximum(l1.real, l2.real)
        doublement = np.where(lmax > 0.0, np.log(2.0) / lmax, np.nan)
        demi_vie = np.where(lmax < 0.0, np.log(2.0) / -lmax, np.nan)
    return {"wn": wn, "zeta": zeta, "frequence": frequence, "pole1": l1, "pole2": l2,
            "t_doublement": doublement, "t_demi": demi_vie}


#: Colonnes de ``poles`` : parties réelle et imaginaire des deux pôles de chaque oscillation.
COLONNES_POLES = tuple(f"{m}_{p}{k}" for m in ("tangage", "lacet") for k in (1, 2) for p in ("re", "im"))


def poles(modes: pd.DataFrame) -> pd.DataFrame:
    """Les pôles d'une table de ``modes``, complexes → colonnes réelles."""
    d = modes[["mach", "altitude"]].copy()
    for mode in ("tangage", "lacet"):
        for k in (1, 2):
            p = modes[f"{mode}_pole{k}"].to_numpy()
            d[f"{mode}_re{k}"], d[f"{mode}_im{k}"] = p.real, p.imag
    return d


def modes(der: pd.DataFrame, q: pd.DataFrame, config: Any, s_ref: float) -> pd.DataFrame:
    """Les trois modes à chaque (Mach, altitude) : ``der`` = dérivées (par degré / par radian réduit)."""
    if der["altitude"].nunique() > 1:  # dérivées qui dépendent de l'altitude : chacune avec la sienne
        d = der.merge(q, on=["mach", "altitude"])
    else:
        d = der.drop(columns="altitude").merge(q, on="mach")
    m, ixx, iyy, izz = (getattr(config, k) for k in ("masse", "ixx", "iyy", "izz"))
    qs, v, lref = d["pdyn"] * s_ref, d["vitesse"], d["lref"]
    deg = np.degrees(1.0)  # dérivée par degré → par radian
    za = qs * (-d["CNa"] * deg) / (m * v)
    ma = qs * lref * d["Cma"] * deg / iyy
    mq = qs * lref**2 * d["Cmq"] / (2.0 * v * iyy)
    mad = qs * lref**2 * d["Cmap"] / (2.0 * v * iyy)
    zq = -qs * lref * d["CNq"] / (2.0 * m * v**2)
    court = mode_deux_etats(za.to_numpy(), (1.0 + zq).to_numpy(), (ma + mad * za).to_numpy(),
                            (mq + mad * (1.0 + zq)).to_numpy())
    yb = qs * d["CYb"] * deg / (m * v)
    yr = qs * lref * d["CYr"] / (2.0 * m * v**2)
    nb = qs * lref * d["Cnb"] * deg / izz
    nr = qs * lref**2 * d["Cnr"] / (2.0 * v * izz)
    nbd = qs * lref**2 * d["Cnbp"] / (2.0 * v * izz)
    lacet = mode_deux_etats(yb.to_numpy(), (yr - 1.0).to_numpy(), (nb + nbd * yb).to_numpy(),
                            (nr + nbd * (yr - 1.0)).to_numpy())
    lp = qs * lref**2 * d["Clp"] / (2.0 * v * ixx)
    out = d[["mach", "altitude", "pdyn", "vitesse", "idomai", "dans_domaine"]].copy()
    for prefixe, mode in (("tangage", court), ("lacet", lacet)):
        for cle in ("wn", "zeta", "frequence", "t_doublement", "t_demi"):
            out[f"{prefixe}_{cle}"] = mode[cle]
        out[f"{prefixe}_pole1"] = mode["pole1"]
        out[f"{prefixe}_pole2"] = mode["pole2"]
        out[f"{prefixe}_periode"] = 1.0 / out[f"{prefixe}_frequence"]
    with np.errstate(divide="ignore"):
        out["roulis_tau"] = np.where(lp < 0.0, -1.0 / lp, np.nan)
    out["configuration"] = config.nom
    return out
