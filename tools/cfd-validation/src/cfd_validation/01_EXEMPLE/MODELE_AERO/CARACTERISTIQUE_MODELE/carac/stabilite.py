"""Dérivées de stabilité par différences finies sur ``calcul_aero`` : le modèle en boîte noire.

Chaque dérivée est une différence centrée autour du point (α = β = 0, gouvernes au
neutre, sans rotation) : ``(C(x + h) − C(x − h)) / 2h``. Les tables étant
multilinéaires, la différence centrée sur un nœud est la moyenne des pentes des deux
mailles voisines ; ``h`` est pris petit devant la maille (0,5°).

Foyer et marges, avec ``L = Lref`` et les moments au CDG ``G`` (transport des moments
du code : ``Cm(P) = Cm(G) + (x_P − x_G)/L · CZ``) :

- foyer en tangage ``x_F = x_G + L·Cmα / CNα`` ; marge statique ``(x_G − x_F)/L = −Cmα/CNα``
  (en calibres quand ``Lref`` est le diamètre) — positive : stable ;
- foyer de route ``x_Fβ = x_G + L·Cnβ / CYβ`` ; marge de route ``−Cnβ / CYβ`` ;
- centre de poussée ``x_CP(α) = x_G + L·Cm / CN`` (là où le moment s'annule).

Dérivées d'amortissement : par rapport à la vitesse réduite ``q* = q·L/(2V)`` (rad),
mesurées elles aussi par différence centrée sur ``q``, ``α̇``, ``r``, ``β̇``, ``p``.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

H_ANGLE = 0.5  # °, pas des différences centrées sur α, β, δ
H_VITESSE = 1.0  # °/s, pas des différences centrées sur p, q, r, α̇, β̇

#: (nom, paramètre perturbé, coefficient dérivé, pas) : dérivées « statiques », par degré
DERIVEES_ANGLES = (
    ("CNa", "alpha", "CN", H_ANGLE), ("Cma", "alpha", "Cm", H_ANGLE), ("CAa", "alpha", "CA", H_ANGLE),
    ("CYb", "beta", "CY", H_ANGLE), ("Cnb", "beta", "Cn", H_ANGLE), ("Clb", "beta", "Cl", H_ANGLE),
    ("Cmdm", "dm", "Cm", H_ANGLE), ("CNdm", "dm", "CN", H_ANGLE), ("Cndn", "dn", "Cn", H_ANGLE),
    ("CYdn", "dn", "CY", H_ANGLE), ("Cldl", "dl", "Cl", H_ANGLE),
)
#: (nom, vitesse perturbée, coefficient dérivé) : dérivées d'amortissement, par radian réduit
DERIVEES_VITESSES = (
    ("Clp", "p", "Cl"), ("Cmq", "q", "Cm"), ("Cmap", "alpha_point", "Cm"),
    ("Cnr", "r", "Cn"), ("Cnbp", "beta_point", "Cn"),
)


def derivees(aero: Any, base: dict[str, Any], machs: np.ndarray, altitude: float = 0.0,
             *, ignorer: tuple[str, ...] = ("dl",)) -> pd.DataFrame:
    """Les dérivées de stabilité le long d'un balayage de Mach, au point ``base``.

    Une ligne par Mach. Dérivées d'angles par **degré**, d'amortissement par **radian
    réduit**. ``ignorer`` : paramètres que le modèle n'utilise pas (le perturber
    déclencherait l'avertissement « non pris en compte ») — leur dérivée vaut NaN.
    """
    blocs = []
    for nom, param, _, h in DERIVEES_ANGLES:
        if param in ignorer:
            continue
        for signe in (-1.0, 1.0):
            d = aero.plan({**base, "altitude": altitude}, mach=machs)
            d[param] = d[param] + signe * h
            blocs.append(d.assign(_derivee=nom, _signe=signe))
    for nom, param, _ in DERIVEES_VITESSES:
        for signe in (-1.0, 1.0):
            d = aero.plan({**base, "altitude": altitude}, mach=machs)
            d[param] = d[param] + signe * H_VITESSE
            blocs.append(d.assign(_derivee=nom, _signe=signe))
    s = aero.calculer(pd.concat(blocs, ignore_index=True))
    out = pd.DataFrame({"mach": machs, "altitude": altitude})
    coeff_de = {n: c for n, _, c, _ in DERIVEES_ANGLES} | {n: c for n, _, c in DERIVEES_VITESSES}
    pas_de = {n: 2.0 * h for n, _, _, h in DERIVEES_ANGLES}
    for nom in coeff_de:
        sel = s[s["_derivee"] == nom]
        if sel.empty:
            out[nom] = np.nan
            continue
        plus = sel[sel["_signe"] > 0].set_index("mach")
        moins = sel[sel["_signe"] < 0].set_index("mach")
        diff = (plus[coeff_de[nom]] - moins[coeff_de[nom]]).reindex(machs).to_numpy()
        if nom in pas_de:
            out[nom] = diff / pas_de[nom]
        else:  # vitesse réduite : 2·rad(h)·L/(2V)
            reduite = 2.0 * np.radians(H_VITESSE) * plus["lref"] / (2.0 * plus["vitesse"])
            out[nom] = diff / reduite.reindex(machs).to_numpy()
    centre = s[(s["_derivee"] == "CNa") & (s["_signe"] > 0)].set_index("mach").reindex(machs)
    out["idomai"] = aero.calculer(aero.plan({**base, "altitude": altitude}, mach=machs))["idomai"].to_numpy()
    out["lref"] = centre["lref"].to_numpy()
    return out


def foyers(d: pd.DataFrame, x_g: float) -> pd.DataFrame:
    """Foyer, foyer de route et marges, à partir des dérivées (par degré) et du CDG ``x_g`` (m)."""
    d = d.copy()
    l_ref = d["lref"]
    with np.errstate(divide="ignore", invalid="ignore"):
        d["x_foyer"] = x_g + l_ref * d["Cma"] / d["CNa"]
        d["marge"] = -d["Cma"] / d["CNa"]
        d["x_foyer_route"] = x_g + l_ref * d["Cnb"] / d["CYb"]
        d["marge_route"] = -d["Cnb"] / d["CYb"]
    d["x_g"] = x_g
    for nom in ("CNa", "Cma", "CYb", "Cnb", "Clb", "Cmdm", "CNdm", "Cndn", "CYdn", "Cldl", "CAa"):
        if nom in d:
            d[f"{nom}_rad"] = np.degrees(1.0) * d[nom]  # par radian : ×180/π
    return d


def centre_de_poussee(s: pd.DataFrame, x_g: float, *, alpha_min: float = 1.0) -> pd.Series:
    """``x_CP(α) = x_G + L·Cm/CN`` ; NaN pour |α| < ``alpha_min`` (0/0 à α = 0)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        x = x_g + s["lref"] * s["Cm"] / s["CN"]
    return x.where(s["alpha"].abs() >= alpha_min)
