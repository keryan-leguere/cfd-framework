"""Les dictionnaires de batch_plot : grandeurs, abscisses, points de vol — déclarés une fois.

Une grandeur = ``Y(colonne, nom, symbole, unité)`` ; ``CARTE`` donne aux cartes leur palette :
``Spectral_r`` pour un champ (clair au milieu : les iso-lignes noires restent lisibles),
``coolwarm`` pour un champ signé autour de zéro.
"""

from __future__ import annotations

from typing import Any

#: Palette des configurations (Okabe-Ito, lisible par les daltoniens et en niveaux de gris).
COULEURS = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9")
MARQUEURS = ("", "", "", "", "", "")
TRAITS = ("-", (0, (6, 2)), (0, (2, 1.5)), "-.", (0, (8, 2, 2, 2)), ":")


def Y(colonne: str, nom: str, symbole: str, unite: str = "-", *, carte: dict[str, Any] | None = None,
      save: str | None = None) -> dict[str, Any]:
    spec: dict[str, Any] = {"col_name": colonne, "literal_name": nom, "symbol": symbole, "unit": unite,
            "y_save_name": save or colonne}
    if carte:
        spec["CARTO"] = carte
    return spec


def X(colonne: str, nom: str, symbole: str, unite: str, prefixe: str, save: str, **extra: Any) -> dict[str, Any]:
    return {"col_name": colonne, "literal_name": nom, "symbol": symbole, "unit": unite, "x_save_name": colonne,
            "polar_prefix": prefixe, "label": symbole, "save_name": save, **extra}


def PDV(label: str, save: str, unite: str, valeurs: Any = ()) -> dict[str, Any]:
    return {"values": list(valeurs), "label": label, "save_name": save, "unit": unite}


def etiquette(x: float) -> str:
    """Étiquette d'iso-ligne : 0.25 ; −1.5 ; 0 (jamais « 2.22e-16 »).

    Point décimal, comme les graduations et la barre de couleurs juste à côté ;
    vrai signe moins.
    """
    if abs(x) < 1e-12:
        return "0"
    return f"{x:.4g}".replace("-", "\u2212")


def niveaux(valeurs: Any, *, symetrique: bool = False, n: int = 10) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """(niveaux de remplissage, niveaux d'iso-lignes) « ronds » couvrant ``valeurs``.

    Les iso-lignes tombent sur des valeurs rondes (pas 1, 2, 2,5 ou 5 × 10ⁿ), le
    remplissage a deux bandes par intervalle ; ``symetrique`` : échelle centrée sur 0,
    zéro étant une iso-ligne.
    """
    import numpy as np
    from matplotlib.ticker import MaxNLocator

    v = np.asarray(valeurs, dtype=float)
    v = v[np.isfinite(v)]
    if v.size == 0:
        return (0.0, 1.0), (0.0, 1.0)
    lo, hi = float(v.min()), float(v.max())
    if symetrique:
        m = max(abs(lo), abs(hi)) or 1.0
        lo, hi = -m, m
    if hi - lo < 1e-12 * max(1.0, abs(hi)):
        lo, hi = lo - 0.5, hi + 0.5
    lignes = np.round(np.asarray(MaxNLocator(nbins=n, steps=[1, 2, 2.5, 5, 10], symmetric=symetrique)
                                 .tick_values(lo, hi), dtype=float), 12)
    # le locator déborde parfois de plus d'un pas : on garde le plus petit encadrement de [lo, hi]
    bas = lignes[lignes <= lo + 1e-12]
    haut = lignes[lignes >= hi - 1e-12]
    lignes = lignes[(lignes >= (bas.max() if bas.size else lignes[0])) & (lignes <= (haut.min() if haut.size else lignes[-1]))]
    remplissage = np.round(np.linspace(lignes[0], lignes[-1], 2 * (len(lignes) - 1) + 1), 12)
    return tuple(float(x) for x in remplissage), tuple(float(x) for x in lignes)


def niveaux_bornes(bas: float, haut: float, n: int = 10) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Comme ``niveaux``, pour une échelle imposée : elle commence et finit exactement à ``bas`` et ``haut``."""
    import numpy as np

    _, lignes = niveaux(np.array([bas, haut]), n=n)
    dedans = [v for v in lignes if bas + 1e-9 * (haut - bas) < v < haut - 1e-9 * (haut - bas)]
    lignes = tuple([bas, *dedans, haut])
    milieux = [round((a + b) / 2, 12) for a, b in zip(lignes, lignes[1:])]
    return tuple(sorted({*lignes, *milieux})), lignes


CHAMP = {"cmap": "Spectral_r", "levels": 21, "line_levels": 11, "clabel_fontsize": 7,
         "panel_size": (4.4, 3.6), "extend": "neither"}
SIGNE = {**CHAMP, "cmap": "coolwarm"}

# -- abscisses ----------------------------------------------------------------
ALPHA = X("alpha", "Incidence", r"$\alpha$", "°", "ALPHA", "ALPHA")
BETA = X("beta", "Dérapage", r"$\beta$", "°", "BETA", "BETA")
MACH = X("mach", "Nombre de Mach", r"$M$", "-", "MACH", "M")
ALTITUDE = X("altitude", "Altitude", r"$Z$", "m", "ALTITUDE", "Z")
DM = X("dm", "Braquage en tangage", r"$\delta_m$", "°", "DM", "DM")
DL = X("dl", "Braquage en roulis", r"$\delta_l$", "°", "DL", "DL")
PP = {f"pp{k}": X(f"pp{k}", f"Paramètre propulsif {k}", f"PP{k}", "-", f"PP{k}", f"PP{k}") for k in (1, 2, 3)}
DN = X("dn", "Braquage en lacet", r"$\delta_n$", "°", "DN", "DN")
ALPHA_EQ_SWEEP = X("alpha", "Incidence d'équilibre", r"$\alpha_{eq}$", "°", "ALPHA_EQ", "ALPHA_EQ")
DM_EQ_X = X("dm_eq", "Braquage en tangage à l'équilibre", r"$\delta_{m,eq}$", "°", "DM_EQ", "DM_EQ")
NZ_EQ_X = X("nz_eq", "Facteur de charge équilibré", r"$n_{z,eq}$", "g", "NZ_EQ", "NZ_EQ")
CX_EQ = X("Cx_eq", "Coefficient de traînée équilibré", r"$C_{x,eq}$", "-", "POLAIRE_EQ", "CX_EQ")

# -- points de vol ------------------------------------------------------------
FP_MACH = PDV("M", "M", "-")
FP_ALTITUDE = PDV("Z", "Z", "m")
FP_ALPHA = PDV(r"$\alpha$", "ALPHA", "°")
FP_DM = PDV(r"$\delta_m$", "DM", "°")
FP_BETA = PDV(r"$\beta$", "BETA", "°")
FP_PP = {f"pp{k}": PDV(f"PP{k}", f"PP{k}", "-") for k in (1, 2, 3)}

# -- grandeurs ----------------------------------------------------------------
CA = Y("CA", "Coefficient de force axiale", r"$C_A$", carte=CHAMP)
CA0 = Y("CA", "Coefficient de force axiale à incidence nulle", r"$C_{A0}$", save="CA0")
CN = Y("CN", "Coefficient de force normale", r"$C_N$", carte=SIGNE)
CY = Y("CY", "Coefficient de force latérale", r"$C_Y$", carte=SIGNE)
CM = Y("Cm", "Coefficient de moment de tangage", r"$C_m$", carte=SIGNE)
# « Cn » et « CN » dans un même dossier ne font qu'un fichier sur un disque insensible à la casse
# (Windows, macOS) : le moment de lacet est enregistré sous un autre nom
CNL = Y("Cn", "Coefficient de moment de lacet", r"$C_n$", carte=SIGNE, save="Cn_lacet")
CL_ROULIS = Y("Cl", "Coefficient de moment de roulis", r"$C_l$", carte=SIGNE)
# les cinq amortissements, par vitesse réduite (P, Q, R)·L/2V en rad, et les deux temporels
CLP = Y("Clp", "Amortissement en roulis", r"$C_{l_p}$", "1/rad", carte=SIGNE)
CYR = Y("CYr", "Force latérale due au lacet", r"$C_{Y_r}$", "1/rad", carte=SIGNE)
CMQ_SEUL = Y("Cmq", "Amortissement en tangage", r"$C_{m_q}$", "1/rad", carte=SIGNE)
CNQ = Y("CNq", "Force normale due au tangage", r"$C_{N_q}$", "1/rad", carte=SIGNE)
CNR = Y("Cnr", "Amortissement en lacet", r"$C_{n_r}$", "1/rad", carte=SIGNE)
CMAP = Y("Cmap", "Amortissement temporel en tangage", r"$C_{m_{\dot\alpha}}$", "1/rad", carte=SIGNE)
CNBP = Y("Cnbp", "Amortissement temporel en lacet", r"$C_{n_{\dot\beta}}$", "1/rad", carte=SIGNE)
CZ_AERO = Y("Cz", "Coefficient de portance (axes aérodynamiques)", r"$C_z$")
CX_AERO = Y("Cx", "Coefficient de traînée (axes aérodynamiques)", r"$C_x$")
CY_AERO = Y("Cy_aero", "Force latérale (axes aérodynamiques)", r"$C_{y,a}$")
FINESSE = Y("finesse", "Finesse", r"$f = C_z / C_x$")
DCM_DM = Y("dCm_dm", "Incrément de moment de tangage du braquage", r"$\Delta C_m$", carte=SIGNE)
XCP = Y("x_cp", "Position du centre de poussée", r"$x_{CP}$", "m")
MDX_CP = Y("mdx_cp", "Centre de poussée derrière le CDG", r"$-\Delta X_{CP}$", "cal")

#: Tous les coefficients de la forme standard, dans l'ordre du modèle, puis ceux des axes aérodynamiques.
COEFFICIENTS = {"CA": CA, "CN": CN, "CY": CY, "Cl": CL_ROULIS, "Cm": CM, "Cn": CNL,
                "Clp": CLP, "CYr": CYR, "Cmq": CMQ_SEUL, "CNq": CNQ, "Cnr": CNR, "Cmap": CMAP, "Cnbp": CNBP}
AXES_AERO = {"Cz": CZ_AERO, "Cx": CX_AERO, "Cy_aero": CY_AERO, "finesse": FINESSE}
#: Le groupe de chaque grandeur, pour ranger les boutons du site.
GROUPES = {**dict.fromkeys(("CA", "CA0", "CN", "CY", "Cl", "Cm", "Cn"), "Coefficients statiques"),
           **dict.fromkeys(("Clp", "CYr", "Cmq", "CNq", "Cnr"), "Amortissements"),
           **dict.fromkeys(("Cmap", "Cnbp"), "Amortissements temporels"),
           **dict.fromkeys(("Cz", "Cx", "Cy_aero", "finesse"), "Axes aérodynamiques"),
           **dict.fromkeys(("alpha_eq", "dl_eq", "dm_eq", "dn_eq", "CY_eq", "CA_eq", "CN_eq", "Cz_eq", "Cx_eq", "finesse_eq"), "Équilibre"),
           **dict.fromkeys(("mdx_cp", "x_cp", "marge_locale", "x_foyer_local", "marge_eq", "x_foyer_eq"), "Stabilité"),
           "dCm_dm": "Effet du braquage"}
#: Le groupe des coefficients que ``modele.coefficients_en_plus`` ajoute.
GROUPE_EN_PLUS = "Coefficients déclarés en plus"


def coefficients(en_plus: tuple[str, ...] = ()) -> dict[str, dict[str, Any]]:
    """Les coefficients de la forme standard, puis ceux que ``modele.coefficients_en_plus`` ajoute."""
    tous = dict(COEFFICIENTS)
    for nom in en_plus:
        tous[nom] = Y(nom, f"Coefficient {nom}", nom, carte=SIGNE, save=f"{nom}_en_plus")
    return tous


def doublons_de_casse(y: dict[str, dict[str, Any]]) -> list[str]:
    """Les noms de fichiers d'un même dossier qui ne diffèrent que par la casse (« CN » et « Cn »)."""
    vus: dict[str, str] = {}
    doublons = []
    for spec in y.values():
        nom = spec.get("y_save_name", spec["col_name"])
        if nom.lower() in vus and vus[nom.lower()] != nom:
            doublons.append(f"{vus[nom.lower()]} / {nom}")
        vus[nom.lower()] = nom
    return doublons

# dérivées (par degré, sauf mention)
CNA = Y("CNa", "Gradient de force normale", r"$C_{N_\alpha}$", "1/°")
CMA = Y("Cma", "Gradient de moment de tangage au CDG", r"$C_{m_\alpha}$", "1/°")
CYB = Y("CYb", "Gradient de force latérale", r"$C_{Y_\beta}$", "1/°")
CNB = Y("Cnb", "Gradient de moment de lacet au CDG", r"$C_{n_\beta}$", "1/°")
CLB = Y("Clb", "Effet dièdre", r"$C_{l_\beta}$", "1/°")
CMDM = Y("Cmdm", "Efficacité en tangage", r"$C_{m_{\delta m}}$", "1/°")
CNDN = Y("Cndn", "Efficacité en lacet", r"$C_{n_{\delta n}}$", "1/°")
CLDL = Y("Cldl", "Efficacité en roulis", r"$C_{l_{\delta l}}$", "1/°")
CNDM = Y("CNdm", "Force normale du braquage en tangage", r"$C_{N_{\delta m}}$", "1/°")
X_FOYER = Y("x_foyer", "Position du foyer à α = 0", r"$x_F$", "m")
MARGE = Y("marge", "Marge statique à α = 0", r"$(x_G - x_F)/L_{ref}$", "cal")
MARGE_LOCALE = Y("marge_locale", "Marge statique locale", r"$MS(\alpha)$", "cal", carte=SIGNE)
X_FOYER_LOCAL = Y("x_foyer_local", "Position locale du foyer", r"$x_F(\alpha)$", "m")
MARGE_EQ = Y("marge_eq", "Marge statique au point équilibré", r"$MS_{eq}$", "cal")
X_FOYER_EQ = Y("x_foyer_eq", "Position du foyer au point équilibré", r"$x_{F,eq}$", "m")
MARGE_ROUTE = Y("marge_route", "Marge de stabilité de route", r"$(x_G - x_{F\beta})/L_{ref}$", "cal")
CMQ = Y("Cmq_tot", "Amortissement total en tangage", r"$C_{m_q} + C_{m_{\dot\alpha}}$", "1/rad")

# équilibre
DM_EQ = Y("dm_eq", "Braquage en tangage à l'équilibre", r"$\delta_{m,eq}$", "°", carte=SIGNE)
DN_EQ = Y("dn_eq", "Braquage en lacet à l'équilibre", r"$\delta_{n,eq}$", "°", carte=SIGNE)
DL_EQ = Y("dl_eq", "Braquage en roulis à l'équilibre", r"$\delta_{l,eq}$", "°", carte=SIGNE)
BRAQUAGES_EQ = {"dl_eq": DL_EQ, "dm_eq": DM_EQ, "dn_eq": DN_EQ}
CY_EQ = Y("CY_eq", "Force latérale équilibrée", r"$C_{Y,eq}$")
ALPHA_EQ = Y("alpha_eq", "Incidence d'équilibre", r"$\alpha_{eq}$", "°")
CA_EQ = Y("CA_eq", "Force axiale équilibrée", r"$C_{A,eq}$")
CN_EQ = Y("CN_eq", "Force normale équilibrée", r"$C_{N,eq}$")
CZ_EQ = Y("Cz_eq", "Portance équilibrée", r"$C_{z,eq}$")
CX_EQ_Y = Y("Cx_eq", "Traînée équilibrée", r"$C_{x,eq}$")
FINESSE_EQ = Y("finesse_eq", "Finesse équilibrée", r"$f_{eq}$")
NZ_EQ = Y("nz_eq", "Facteur de charge équilibré", r"$n_{z,eq}$", "g")
NZ_EQ_MAX = Y("nz_eq_max", "Facteur de charge équilibré maximal", r"$n_{z,eq,max}$", "g", carte=CHAMP)
ALPHA_EQ_MAX = Y("alpha_eq_max", "Incidence d'équilibre maximale", r"$\alpha_{eq,max}$", "°")
GAIN_ALPHA = Y("dalpha_ddm", "Gain d'incidence", r"$\partial\alpha_{eq}/\partial\delta_m$", "-")
GAIN_NZ = Y("dnz_ddm", "Gain de facteur de charge", r"$\partial n_z/\partial\delta_m$", "g/°")
ALPHA_PALIER = Y("alpha_palier", "Incidence de vol en palier", r"$\alpha_{palier}$", "°", carte=CHAMP)
DM_PALIER = Y("dm_palier", "Braquage de vol en palier", r"$\delta_{m,palier}$", "°", carte=CHAMP)

# dynamique
WN_T = Y("tangage_wn", "Pulsation propre, oscillation d'incidence", r"$\omega_{n,\alpha}$", "rad/s", carte=CHAMP)
ZETA_T = Y("tangage_zeta", "Amortissement réduit, oscillation d'incidence", r"$\zeta_\alpha$", "-", carte=CHAMP)
PERIODE_T = Y("tangage_periode", "Période, oscillation d'incidence", r"$T_\alpha$", "s")
WN_L = Y("lacet_wn", "Pulsation propre, oscillation de lacet", r"$\omega_{n,\beta}$", "rad/s")
ZETA_L = Y("lacet_zeta", "Amortissement réduit, oscillation de lacet", r"$\zeta_\beta$", "-")
TAU_R = Y("roulis_tau", "Constante de temps de roulis", r"$\tau_p$", "s")

# performances
TRAINEE = Y("trainee", "Traînée à incidence nulle", r"$D_0$", "N")
EXCES = Y("exces", "Excès de poussée", r"$(T - D_0)/(m\,g_0)$", "g", carte=SIGNE)
FMAX = Y("finesse_max", "Finesse maximale équilibrée", r"$f_{max}$")
ALPHA_FMAX = Y("alpha_finesse_max", "Incidence de finesse maximale", r"$\alpha_{f_{max}}$", "°")
BREGUET = Y("portee_breguet_km", "Portée de Breguet", r"$R_{Breguet}$", "km", carte=CHAMP)
PLANEE = Y("distance_planee_km", "Distance de planée", r"$d_{planée}$", "km")
