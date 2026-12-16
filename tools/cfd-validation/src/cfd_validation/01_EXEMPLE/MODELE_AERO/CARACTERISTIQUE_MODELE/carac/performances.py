"""Performances simples : traînée contre poussée, finesse, Δv, Breguet, planée.

Ordres de grandeur, pas une trajectoire : poussée constante, masse fixée par la
configuration, atmosphère standard, vol rectiligne.

- **Excès de poussée** ``(T − D) / (m·g0)`` : l'accélération longitudinale disponible, en g.
- **Δv idéal** (Tsiolkovsky) : ``Isp·g0·ln(m_plein / m_vide)``.
- **Portée de Breguet** (croisière propulsée à Mach et altitude constants, finesse de
  palier ``f``) : ``R = V·Isp·f·ln(m_plein / m_vide)`` — une borne théorique : elle
  suppose la poussée réglée sur la traînée, ce qu'un propulseur à poudre ne fait pas.
- **Distance de planée** depuis l'altitude ``h`` à la finesse max équilibrée :
  ``d = h·f_max``.
"""

from __future__ import annotations

import math
from typing import Any, cast

import numpy as np
import pandas as pd

G0 = 9.80665


def trainee(aero: Any, config: Any, machs: np.ndarray, altitudes: np.ndarray, poussee: float | None) -> pd.DataFrame:
    """Traînée à incidence nulle, braquages nuls, état propulsif de la configuration."""
    s = aero.calculer(aero.plan(aero.config(config), mach=machs, altitude=altitudes))
    d = s[["mach", "altitude", "pdyn", "vitesse", "CA", "idomai", "dans_domaine"]].copy()
    d["trainee"] = d["pdyn"] * aero.s_ref * d["CA"]
    if poussee is not None:
        d["poussee"] = poussee
        d["exces"] = (poussee - d["trainee"]) / (config.masse * G0)
    d["configuration"] = config.nom
    return cast(pd.DataFrame, d)


def finesse_max(eq: pd.DataFrame, butees: Any = None) -> pd.DataFrame:
    """Finesse max équilibrée (dans les butées et le domaine du modèle, α > 0) et son incidence, par Mach.

    Le point à la butée exacte (``equilibre.a_la_butee``) est candidat aussi : quand la
    finesse croît encore à la butée, c'est lui le maximum, pas le dernier α de la grille.
    """
    from .equilibre import a_la_butee

    lignes = []
    cles = ["mach", "altitude"] if eq["altitude"].nunique() > 1 else ["mach"]
    for valeurs, groupe in eq.groupby(cles, sort=True):
        ici = dict(zip(cles, valeurs if isinstance(valeurs, tuple) else (valeurs,)))
        g = groupe[(groupe["alpha"] > 0.0) & groupe["dans_butee"] & groupe["dans_domaine"] & np.isfinite(groupe["finesse_eq"])]
        candidats = [{c: float(g.loc[i, c]) for c in ("finesse_eq", "alpha", "Cz_eq", "Cx_eq")} for i in g.index]
        bord = a_la_butee(groupe, butees)
        if bord is not None and bord["alpha"] > 0.0 and np.isfinite(bord.get("finesse_eq", np.nan)):
            candidats.append(bord)
        if not candidats:
            lignes.append({**ici, "finesse_max": np.nan, "alpha_finesse_max": np.nan})
            continue
        m = max(candidats, key=lambda c: c["finesse_eq"])
        lignes.append({**ici, "finesse_max": m["finesse_eq"], "alpha_finesse_max": m["alpha"],
                       "Cz_finesse_max": m["Cz_eq"], "Cx_finesse_max": m["Cx_eq"]})
    return pd.DataFrame(lignes).assign(configuration=eq["configuration"].iloc[0])


def delta_v(isp: float, m_plein: float, m_vide: float) -> float:
    return isp * G0 * math.log(m_plein / m_vide)


def breguet(palier: pd.DataFrame, isp: float, m_plein: float, m_vide: float) -> pd.DataFrame:
    """Portée de Breguet (km) sur la carte de palier : NaN où le palier est inatteignable."""
    d = palier.copy()
    d["portee_breguet_km"] = d["vitesse"] * isp * d["finesse_palier"] * math.log(m_plein / m_vide) / 1000.0
    return d


def planee(fmax: pd.DataFrame, altitudes: tuple[float, ...]) -> pd.DataFrame:
    """Distance de planée (km) depuis chaque altitude, à la finesse max de chaque Mach."""
    hautes = pd.DataFrame({"altitude": [a for a in altitudes if a > 0]})
    d = fmax.merge(hautes, on="altitude") if "altitude" in fmax else fmax.merge(hautes, how="cross")
    d["distance_planee_km"] = d["altitude"] * d["finesse_max"] / 1000.0
    return d
