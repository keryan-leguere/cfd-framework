"""Équilibre en tangage, manœuvrabilité et vol en palier.

**Équilibre** à (configuration, Mach, α) : le braquage ``δm_eq`` qui annule le moment
de tangage au CDG, ``Cm(α, δm) = 0``. Le modèle est appelé sur une grille de braquages ;
entre deux braquages voisins de signes opposés, la racine est interpolée linéairement —
exacte pour des tables multilinéaires dont les nœuds en δm sont sur la grille (ceux de
ce modèle sont des multiples de 5° ; la grille par défaut va de degré en degré). Plusieurs
racines : la plus proche du braquage nul. Aucune : pas d'équilibre à cet α (``NaN``). Le point
équilibré est ensuite **recalculé** à ``δm_eq`` : toutes les grandeurs « _eq » sont des
sorties du modèle, pas des interpolations.

**Facteur de charge** ``nz = q·S·CN_eq / (m·g0)`` : la force normale équilibrée rapportée
au poids. Les coefficients ne dépendant que du Mach (vérifié par
``Aero.depend_de_l_altitude``), l'équilibre est calculé une fois par Mach et l'altitude
n'intervient que par la pression dynamique ``q`` — lue elle aussi dans ``calcul_aero``.

**nz max équilibré** à (Mach, altitude) : le plus grand ``nz_eq`` sur les α équilibrés
dont le braquage reste dans la butée (``|δm_eq| ≤ butée``) et qui sont dans le domaine
du modèle. Ce qui le limite est noté : la ``butee`` des gouvernes, ou le ``domaine`` (le
plus grand α du modèle atteint avant la butée).

**Palier** : ``nz = 1``, soit ``CN_eq = m·g0 / (q·S)`` ; α et δm de palier interpolés
sur la courbe équilibrée. Inatteignable (``CN`` requis au-delà du ``CN`` max équilibré) :
``Equilibre = NON``, la colonne que ``batch_carto`` hachure.
"""

from __future__ import annotations

from typing import Any, cast

import numpy as np
import pandas as pd

G0 = 9.80665


def racines_braquage(cm: np.ndarray, braquages: np.ndarray) -> float:
    """Le braquage qui annule ``cm`` (valeurs sur ``braquages`` croissants), le plus proche de 0 ; NaN sinon."""
    racines = []
    for i in range(len(braquages) - 1):
        a, b = cm[i], cm[i + 1]
        if not (np.isfinite(a) and np.isfinite(b)):
            continue
        if a == 0.0:
            racines.append(braquages[i])
        elif a * b < 0.0:
            racines.append(braquages[i] - a * (braquages[i + 1] - braquages[i]) / (b - a))
    if np.isfinite(cm[-1]) and cm[-1] == 0.0:
        racines.append(braquages[-1])
    return float(min(racines, key=abs)) if racines else float("nan")


def equilibrer(aero: Any, config: Any, machs: np.ndarray, alphas: np.ndarray, braquages: np.ndarray,
               butee: float | None) -> pd.DataFrame:
    """Une ligne par (Mach, α) : ``dm_eq`` et toutes les sorties au point équilibré.

    Colonnes en plus : ``alpha_eq`` (= α), ``dm_eq``, ``dans_butee``, ``Equilibre``
    (OUI / NON), et les coefficients suffixés ``_eq``.
    """
    base = aero.config(config)
    grille = aero.calculer(aero.plan(base, mach=machs, alpha=alphas, dm=braquages))
    cm = grille["Cm"].to_numpy().reshape(len(machs), len(alphas), len(braquages))
    dm_eq = np.array([[racines_braquage(cm[i, j], braquages) for j in range(len(alphas))]
                      for i in range(len(machs))]).ravel()
    points = aero.produit(mach=machs, alpha=alphas)
    points["dm"] = np.where(np.isfinite(dm_eq), dm_eq, 0.0)
    eq = aero.calculer(aero.completer(points, base))
    eq["dm_eq"] = dm_eq
    eq["alpha_eq"] = eq["alpha"]
    eq["Equilibre"] = np.where(np.isfinite(dm_eq), "OUI", "NON")
    limite = np.inf if butee is None else butee
    eq["dans_butee"] = np.isfinite(dm_eq) & (np.abs(np.nan_to_num(dm_eq, nan=np.inf)) <= limite + 1e-9)
    for c in ("CN", "CA", "Cz", "Cx", "finesse", "Cm"):
        eq[f"{c}_eq"] = eq[c].where(np.isfinite(dm_eq))
    eq["configuration"] = config.nom
    return cast(pd.DataFrame, eq)


def pression_dynamique(aero: Any, machs: np.ndarray, altitudes: np.ndarray) -> pd.DataFrame:
    """``pdyn`` et ``vitesse`` sur le produit Mach × altitude, lus dans ``calcul_aero``."""
    s = aero.calculer(aero.plan({}, mach=machs, altitude=altitudes))
    return cast(pd.DataFrame, s[["mach", "altitude", "pdyn", "vitesse"]].reset_index(drop=True))


def facteur_de_charge(eq: pd.DataFrame, config: Any, q: pd.DataFrame, s_ref: float) -> pd.DataFrame:
    """``nz_eq`` aux altitudes de ``q`` : une ligne par (Mach, α, altitude)."""
    d = eq.drop(columns=["altitude", "pdyn", "vitesse"]).merge(q, on="mach")
    d["nz_eq"] = d["pdyn"] * s_ref * d["CN_eq"] / (config.masse * G0)
    return d


def manoeuvrabilite(eq: pd.DataFrame, config: Any, q: pd.DataFrame, s_ref: float,
                    nz_admissible: float | None, butee: float | None = None) -> pd.DataFrame:
    """nz max équilibré, son α et son braquage, et ce qui le limite, par (Mach, altitude).

    Limité par la butée, le point est **interpolé à la butée exacte** entre le dernier α
    de la grille qui l'atteint et le premier qui la dépasse (δm_eq, CN_eq linéaires
    entre deux α voisins) : sinon nz max avancerait par marches d'un pas d'α et les
    iso-lignes des cartes seraient en escalier.
    """
    lignes = []
    for mach, groupe in eq.groupby("mach", sort=True):
        g = groupe[(groupe["alpha"] >= 0.0) & groupe["dans_butee"] & (groupe["idomai"] > 0)]
        g = g.sort_values("alpha")
        if g.empty or not np.isfinite(g["CN_eq"]).any():
            # tout le Mach hors domaine du modèle (une table non couverte) n'est pas « non équilibrable »
            limite = "hors domaine" if not (groupe["idomai"] > 0).any() else "aucun équilibre"
            lignes.append({"mach": mach, "CN_eq_max": np.nan, "alpha_eq_max": np.nan, "dm_eq_max": np.nan,
                           "limite": limite})
            continue
        meilleur = g.iloc[int(np.nanargmax(g["CN_eq"].to_numpy(dtype=float)))]
        a_max = float(groupe["alpha"].max())
        limite = "domaine" if float(meilleur["alpha"]) >= a_max else "butée"
        alpha_m, cn_m, dm_m = (float(meilleur[c]) for c in ("alpha", "CN_eq", "dm_eq"))
        bord = a_la_butee(groupe, butee) if limite == "butée" else None
        if bord is not None and bord["CN_eq"] > cn_m:
            alpha_m, cn_m, dm_m = bord["alpha"], bord["CN_eq"], bord["dm_eq"]
        lignes.append({"mach": mach, "CN_eq_max": cn_m, "alpha_eq_max": alpha_m, "dm_eq_max": dm_m,
                       "limite": limite})
    par_mach = pd.DataFrame(lignes)
    d = par_mach.merge(q, on="mach")
    d["nz_eq_max"] = d["pdyn"] * s_ref * d["CN_eq_max"] / (config.masse * G0)
    # « NON » = non équilibrable (hachuré par batch_carto) ; hors domaine : ni OUI ni NON, la ligne est
    # retirée des cartes par l'appelant (case « non calculée »)
    d["Equilibre"] = np.where(np.isfinite(d["CN_eq_max"]), "OUI",
                              np.where(d["limite"] == "hors domaine", "HORS", "NON"))
    d["configuration"] = config.nom
    if nz_admissible is not None:
        d["nz_utile"] = np.minimum(d["nz_eq_max"], nz_admissible)
    return d


def a_la_butee(groupe: pd.DataFrame, butee: float | None) -> dict[str, float] | None:
    """Le point d'équilibre **à la butée exacte**, interpolé entre deux α voisins de la grille.

    Le dernier α dont le braquage tient dans la butée et le premier qui la dépasse
    encadrent la butée : chaque colonne numérique y est interpolée linéairement en
    |δm|, et la finesse recalculée de Cz et Cx (un rapport ne s'interpole pas). Sans
    lui, toute grandeur « max dans la butée » avance par marches d'un pas d'α.
    ``None`` quand la butée n'est pas encadrée (pas de butée, ou jamais atteinte).
    """
    if butee is None:
        return None
    g = groupe[(groupe["alpha"] >= 0.0) & (groupe["idomai"] > 0) & np.isfinite(groupe["dm_eq"])]
    g = g.sort_values("alpha")
    dm = g["dm_eq"].abs().to_numpy()
    for k in range(len(g) - 1):
        if dm[k] <= butee < dm[k + 1]:
            f = (butee - dm[k]) / (dm[k + 1] - dm[k])
            a, b = g.iloc[k], g.iloc[k + 1]
            point = {c: float(a[c]) + f * (float(b[c]) - float(a[c]))
                     for c in g.columns if pd.api.types.is_numeric_dtype(g[c])}
            point["dm_eq"] = float(np.sign(b["dm_eq"])) * butee
            if {"Cz_eq", "Cx_eq", "finesse_eq"} <= set(point) and point["Cx_eq"] != 0.0:
                point["finesse_eq"] = point["Cz_eq"] / point["Cx_eq"]
            return point
    return None


def palier(eq: pd.DataFrame, config: Any, q: pd.DataFrame, s_ref: float) -> pd.DataFrame:
    """Vol en palier (nz = 1) : α, δm, Cx, finesse, traînée à chaque (Mach, altitude)."""
    lignes = []
    for (mach, alt), gq in q.groupby(["mach", "altitude"], sort=True):
        pdyn = float(gq["pdyn"].iloc[0])
        cn_requis = config.masse * G0 / (pdyn * s_ref)
        g = eq[(eq["mach"] == mach) & (eq["alpha"] >= 0.0) & eq["dans_butee"] & (eq["idomai"] > 0)]
        g = g.sort_values("alpha")
        ligne = {"mach": mach, "altitude": alt, "pdyn": pdyn, "vitesse": float(gq["vitesse"].iloc[0]),
                 "CN_requis": cn_requis}
        cn = g["CN_eq"].to_numpy()
        ok = len(cn) >= 2 and np.all(np.diff(cn) > 0) and cn[0] <= cn_requis <= cn[-1]
        if ok:
            for col in ("alpha", "dm_eq", "Cx_eq", "Cz_eq", "finesse_eq"):
                ligne[col if col != "alpha" else "alpha_palier"] = float(np.interp(cn_requis, cn, g[col].to_numpy()))
            ligne["dm_palier"] = ligne.pop("dm_eq")
            ligne["finesse_palier"] = ligne.pop("finesse_eq")
            ligne["Cx_palier"] = ligne.pop("Cx_eq")
            ligne.pop("Cz_eq")
            ligne["trainee_palier"] = pdyn * s_ref * ligne["Cx_palier"]
            ligne["Equilibre"] = "OUI"
        else:
            hors = not (eq.loc[eq["mach"] == mach, "idomai"] > 0).any()
            ligne.update(alpha_palier=np.nan, dm_palier=np.nan, Cx_palier=np.nan, finesse_palier=np.nan,
                         trainee_palier=np.nan, Equilibre="HORS" if hors else "NON")
        lignes.append(ligne)
    d = pd.DataFrame(lignes)
    d["configuration"] = config.nom
    return d


def gains(eq: pd.DataFrame, config: Any, q: pd.DataFrame, s_ref: float, *, alpha_lin: float = 2.0) -> pd.DataFrame:
    """Gains de pilotage autour du braquage nul : dα_eq/dδm et dnz/dδm (par degré), par (Mach, altitude).

    Pente de la courbe équilibrée entre α = 0 et ``alpha_lin`` (zone linéaire) — à défaut, entre
    les valeurs de la grille les plus proches.
    """
    lignes = []
    for mach, g in eq.groupby("mach", sort=True):
        g = g.set_index("alpha")
        bas = min(g.index, key=abs)
        haut = min((a for a in g.index if a > bas), key=lambda a: abs(a - alpha_lin), default=bas)
        d_dm = float(g["dm_eq"][haut]) - float(g["dm_eq"][bas])
        d_cn = float(g["CN_eq"][haut]) - float(g["CN_eq"][bas])
        lignes.append({"mach": mach, "dalpha_ddm": (haut - bas) / d_dm if d_dm else np.nan,
                       "dCN_ddm": d_cn / d_dm if d_dm else np.nan})
    d = pd.DataFrame(lignes).merge(q, on="mach")
    d["dnz_ddm"] = d["pdyn"] * s_ref * d["dCN_ddm"] / (config.masse * G0)
    d["configuration"] = config.nom
    return d
