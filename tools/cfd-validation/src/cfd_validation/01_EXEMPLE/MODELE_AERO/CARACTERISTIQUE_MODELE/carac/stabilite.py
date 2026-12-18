"""Dérivées de stabilité par différences finies sur ``calcul_aero`` : le modèle en boîte noire.

Chaque dérivée est une différence centrée autour du point (α = β = 0, braquages
nuls, sans rotation) : ``(C(x + h) − C(x − h)) / 2h``. Les tables étant
multilinéaires, la différence centrée sur un nœud est la moyenne des pentes des deux
mailles voisines ; ``h`` est pris petit devant la maille (0,5°).

Ces dérivées sont celles de **l'incidence nulle** : la marge statique et le foyer qu'on en tire valent dans le
domaine linéaire, une valeur par Mach, sans moyenne. Dès que Cm(CN) se courbe (portance du fuselage, décrochage
des ailettes, transsonique), la marge dépend de l'incidence : ``marge_locale`` la donne à chaque α, sur la **pente
tangente** ``−(∂Cm/∂α)/(∂CN/∂α)``, braquages maintenus (point neutre manche bloqué). À ne pas confondre avec la
**sécante** ``−Cm/CN = −(x_CP − x_G)/L`` (``mdx_cp``), le bras de levier de l'effort total : les deux se rejoignent
à α → 0 pour un engin symétrique, et c'est la tangente qui dit si une rafale est contrée.

Foyer et marges, avec ``L = Lref`` et les moments au CDG ``G`` (transport des moments
du code : ``Cm(P) = Cm(G) + (x_P − x_G)/L · CZ``) :

- foyer en tangage ``x_F = x_G + L·Cmα / CNα`` ; marge statique ``(x_G − x_F)/L = −Cmα/CNα``
  (en calibres quand ``Lref`` est le diamètre) — positive : stable ;
- foyer de route ``x_Fβ = x_G + L·Cnβ / CYβ`` ; marge de route ``−Cnβ / CYβ`` ;
- centre de poussée ``x_CP(α) = x_G + L·Cm / CN`` (là où le moment s'annule).

Dérivées d'amortissement, par rapport à la vitesse réduite ``q* = q·L/(2V)`` (rad) :
les cinq amortissements ``Clp``, ``CYr``, ``Cmq``, ``CNq``, ``Cnr`` et les deux temporels
``Cmap``, ``Cnbp``, des sorties du modèle, lues telles quelles.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

H_ANGLE = 0.5  # °, pas des différences centrées sur α, β, δ

#: (nom, paramètre perturbé, coefficient dérivé, pas) : dérivées « statiques », par degré
DERIVEES_ANGLES = (
    ("CNa", "alpha", "CN", H_ANGLE), ("Cma", "alpha", "Cm", H_ANGLE), ("CAa", "alpha", "CA", H_ANGLE),
    ("CYb", "beta", "CY", H_ANGLE), ("Cnb", "beta", "Cn", H_ANGLE), ("Clb", "beta", "Cl", H_ANGLE),
    ("Cmdm", "dm", "Cm", H_ANGLE), ("CNdm", "dm", "CN", H_ANGLE), ("Cndn", "dn", "Cn", H_ANGLE),
    ("CYdn", "dn", "CY", H_ANGLE), ("Cldl", "dl", "Cl", H_ANGLE),
)
#: Dérivées d'amortissement rendues par le modèle, par radian réduit.
AMORTISSEMENT = ("Clp", "CYr", "Cmq", "CNq", "Cnr", "Cmap", "Cnbp")


def derivees(aero: Any, base: dict[str, Any], machs: np.ndarray, altitude: float = 0.0,
             *, ignorer: tuple[str, ...] = (), pas: float = H_ANGLE) -> pd.DataFrame:
    """Les dérivées de stabilité le long d'un balayage de Mach, au point ``base``.

    Une ligne par Mach. Dérivées d'angles par **degré**, d'amortissement par **radian
    réduit**. ``ignorer`` : paramètres que le modèle n'utilise pas (le perturber
    déclencherait l'avertissement « non pris en compte ») — leur dérivée vaut NaN. ``pas`` : demi-largeur (°)
    de la différence centrée (``etude.pas_derivee``).
    """
    blocs = []
    for nom, param, _, _ in DERIVEES_ANGLES:
        if param in ignorer:
            continue
        for signe in (-1.0, 1.0):
            d = aero.plan({**base, "altitude": altitude}, mach=machs)
            d[param] = d[param] + signe * pas
            blocs.append(d.assign(_derivee=nom, _signe=signe))
    s = aero.calculer(pd.concat(blocs, ignore_index=True))
    out = pd.DataFrame({"mach": machs, "altitude": altitude})
    coeff_de = {n: c for n, _, c, _ in DERIVEES_ANGLES}
    for nom in coeff_de:
        sel = s[s["_derivee"] == nom]
        if sel.empty:
            out[nom] = np.nan
            continue
        plus = sel[sel["_signe"] > 0].set_index("mach")
        moins = sel[sel["_signe"] < 0].set_index("mach")
        diff = (plus[coeff_de[nom]] - moins[coeff_de[nom]]).reindex(machs).to_numpy()
        out[nom] = diff / (2.0 * pas)
    centre = aero.calculer(aero.plan({**base, "altitude": altitude}, mach=machs))
    for nom in (*AMORTISSEMENT, "idomai", "dans_domaine"):
        out[nom] = centre[nom].to_numpy()
    out["lref"] = aero.l_ref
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


def centre_de_poussee(s: pd.DataFrame, x_g: float, l_ref: float, *, alpha_min: float = 1.0) -> pd.Series:
    """``x_CP(α) = x_G + L·Cm/CN`` ; NaN pour |α| < ``alpha_min`` (0/0 à α = 0)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        x = x_g + l_ref * s["Cm"] / s["CN"]
    return x.where(s["alpha"].abs() >= alpha_min)


def moins_delta_xcp(s: pd.DataFrame, *, alpha_min: float = 1.0) -> pd.Series:
    """``−ΔX_CP = −(x_CP − x_G)/L = −Cm/CN`` (calibres) : positif quand l'effort s'applique derrière le CDG."""
    with np.errstate(divide="ignore", invalid="ignore"):
        x = -s["Cm"] / s["CN"]
    return x.where(s["alpha"].abs() >= alpha_min).replace([np.inf, -np.inf], np.nan)


#: Sous cette part du gradient ∂CN/∂α le plus fort du même point de vol, le rapport des pentes ne veut plus rien dire.
PENTE_MIN = 0.05


def marge_locale(aero: Any, points: pd.DataFrame, x_g: float, *, pas: float = H_ANGLE,
                 bornes: tuple[float, float] | None = None, par: tuple[str, ...] = ("mach", "altitude")) -> pd.DataFrame:
    """La marge statique et le foyer **à l'incidence de chaque ligne**, tout le reste maintenu (braquages compris).

    ``points`` : des points complets du modèle (les 19 entrées). Pentes par différence centrée à ``± pas``, ramenée
    dans ``bornes`` (les incidences extrêmes de l'étude) pour ne pas lire le modèle au-delà de son domaine. Rend les
    colonnes ``CNa_local``, ``Cma_local`` (par degré), ``marge_locale`` (calibres), ``x_foyer_local`` (m), alignées sur
    ``points``. NaN hors domaine, et là où ∂CN/∂α s'annule presque (< 5 % de son maximum au même point de vol, ``par``) :
    le foyer part à l'infini, sans que l'engin change de nature.
    """
    from .aero import NOMS

    base = points[list(NOMS)].reset_index(drop=True)
    bas, haut = bornes if bornes is not None else (-np.inf, np.inf)
    lus = [aero.calculer(base.assign(alpha=np.clip(base["alpha"] + signe * pas, bas, haut))) for signe in (-1.0, 1.0)]
    ecart = (lus[1]["alpha"] - lus[0]["alpha"]).to_numpy(dtype=float)
    dedans = lus[0]["dans_domaine"].to_numpy(dtype=bool) & lus[1]["dans_domaine"].to_numpy(dtype=bool) & (ecart > 0)
    ecart = np.where(dedans, ecart, np.nan)
    cna = pd.Series((lus[1]["CN"] - lus[0]["CN"]).to_numpy(dtype=float) / ecart)
    cma = pd.Series((lus[1]["Cm"] - lus[0]["Cm"]).to_numpy(dtype=float) / ecart)
    cles = [base[c] for c in par]
    utile = cna.abs() >= PENTE_MIN * cna.abs().groupby(cles).transform("max")
    with np.errstate(divide="ignore", invalid="ignore"):
        marge = (-cma / cna).where(utile & (cna != 0.0))
    sortie = pd.DataFrame({"CNa_local": cna, "Cma_local": cma, "marge_locale": marge, "x_foyer_local": x_g - aero.l_ref * marge})
    sortie.index = points.index
    return sortie
