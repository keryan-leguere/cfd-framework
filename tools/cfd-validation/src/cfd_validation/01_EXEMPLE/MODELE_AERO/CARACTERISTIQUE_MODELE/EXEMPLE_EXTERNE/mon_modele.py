"""Exemple : brancher CARACTERISTIQUE_MODELE sur un modèle qui ne doit rien à ce paquet.

    python caracteriser.py --vehicule EXEMPLE_EXTERNE/vehicule.yaml --controler   # les conventions
    python caracteriser.py --vehicule EXEMPLE_EXTERNE/vehicule.yaml --rapide      # les figures

Deux étages, comme dans un vrai cas :

- ``code_maison`` : le modèle tel qu'il est, avec **ses** conventions — ici angles en radians,
  positions en mm comptées depuis le culot, moments rendus au culot (valeurs fictives) ;
- ``calcul_aero`` : l'adaptateur, la seule fonction que CARACTERISTIQUE_MODELE appelle. Il
  reçoit les 19 colonnes standard et rend les sorties standard (INTERFACE.md).

Pour son propre modèle : garder ``calcul_aero``, remplacer ``code_maison`` et les conversions.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

LREF, SREF, LONGUEUR = 0.15, 0.0176715, 3.0  # m, m², m : les mêmes lref et sref dans vehicule.yaml


def code_maison(mach: pd.Series, alpha: pd.Series, beta: pd.Series, dm: pd.Series, dn: pd.Series,
                propulsion: pd.Series) -> tuple[pd.Series, ...]:
    """Le modèle : coefficients corps FRD ``CX, CY, CZ`` et moments **au culot** (angles en rad)."""
    pic = np.exp(-(((mach - 1.05) / 0.25) ** 2))
    cx = -(0.30 + 0.25 * pic - 0.08 * propulsion)
    pente = 9.0 + 4.0 * pic  # corps et ailettes, par radian
    cz = -(pente * alpha + 2.5 * dm)
    cy = -(pente * beta + 2.5 * dn)
    # corps et ailettes à 0,75 m devant le culot, gouvernes à 0,15 m : une force vers le haut
    # (−CZ) devant le point de calcul fait cabrer, une force à droite (CY) y met le nez à droite
    cm = (0.75 * pente * alpha + 0.15 * 2.5 * dm) / LREF
    cn = -(0.75 * pente * beta + 0.15 * 2.5 * dn) / LREF
    return cx, cy, cz, 0.0 * mach, cm, cn


def calcul_aero(df: pd.DataFrame) -> pd.DataFrame:
    """Les 19 colonnes standard → les sorties standard, une ligne par ligne, dans l'ordre."""
    # 1. Les entrées, aux conventions du modèle : degrés → radians.
    cx, cy, cz, cl0, cm0, cn0 = code_maison(
        df["Mach"], np.radians(df["alpha_deg"]), np.radians(df["beta_deg"]),
        np.radians(df["DM"]), np.radians(df["DN"]), df["iPropu"])

    # 2. Les moments, du culot au CDG : M(G) = M(culot) − CG × F, axes FRD.
    x, y, z = (df["xcdg"] + LONGUEUR) / LREF, df["ycdg"] / LREF, df["zcdg"] / LREF  # CDG depuis le culot
    cl = cl0 - (y * cz - z * cy)
    cm = cm0 - (z * cx - x * cz)
    cn = cn0 - (x * cy - y * cx)

    # 3. L'amortissement : dérivées par radian, vitesses réduites par L/2V.
    h = df["Altitude_m"]
    t = np.where(h < 11000.0, 288.15 - 0.0065 * h, 216.65)
    p = np.where(h < 11000.0, 101325.0 * (t / 288.15) ** 5.25588, 22632.06 * np.exp(-(h - 11000.0) / 6341.62))
    v = df["Mach"] * np.sqrt(1.4 * 287.05287 * t)
    # les cinq amortissements, puis les deux temporels ; CNq et CYr : l'empennage, derrière le CDG,
    # voit une incidence locale qui grandit quand le nez monte (q > 0) — force vers le haut
    clp, cyr, cmq, cnq, cnr, cmap, cnbp = -1.5, 250.0, -900.0, 250.0, -900.0, -150.0, 150.0
    k = np.radians(1.0) * LREF / (2.0 * v)
    cn_tot = -cz + cnq * df["Q_deg"] * k
    cy_tot = cy + cyr * df["R_deg"] * k
    cl_tot = cl + clp * df["P_deg"] * k
    cm_tot = cm + (cmq * df["Q_deg"] + cmap * df["alpha_point"]) * k
    cln_tot = cn + (cnr * df["R_deg"] + cnbp * df["beta_point"]) * k

    # 4. Les sorties, aux noms et aux signes standard : CA = −CX, CN = −CZ.
    qs = 0.5 * p / (287.05287 * t) * v**2 * SREF
    dedans = (df["Mach"].between(0.3, 3.0) & (df["alpha_deg"].abs() <= 15.0) & (df["beta_deg"].abs() <= 15.0)
              & (df["DM"].abs() <= 20.0) & (df["DN"].abs() <= 20.0))
    return pd.DataFrame({
        "CA": -cx, "CN": -cz, "CY": cy, "Cl": cl, "Cm": cm, "Cn": cn,
        "Clp": clp, "CYr": cyr, "Cmq": cmq, "CNq": cnq, "Cnr": cnr, "Cmap": cmap, "Cnbp": cnbp,
        "CA_tot": -cx, "CN_tot": cn_tot, "CY_tot": cy_tot, "Cl_tot": cl_tot, "Cm_tot": cm_tot, "Cn_tot": cln_tot,
        "Fx": qs * cx, "Fy": qs * cy_tot, "Fz": -qs * cn_tot,
        "Mx": qs * LREF * cl_tot, "My": qs * LREF * cm_tot, "Mz": qs * LREF * cln_tot,
        "iDomai": np.where(dedans, np.where(df["Mach"] < 1.0, 1, 2), 0),
    }, index=df.index)
