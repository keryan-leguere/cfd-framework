"""Équilibre, manœuvrabilité et vol en palier.

**Définition.** Un point de vol est donné : configuration (masse, CDG, propulsion, PP1 à PP3), Mach,
altitude, incidence α, dérapage β, sans rotation (P = Q = R = 0). L'équilibrer, c'est trouver
les braquages (δl, δm, δn) tels que les moments **au CDG** soient nuls :

    Cl(δl, δm, δn) = 0      Cm(δl, δm, δn) = 0      Cn(δl, δm, δn) = 0

**Chacun** des trois, pas leur somme : Cl = +0,1 et Cn = −0,1 feraient une somme nulle et une fusée
qui tourne. Les moments à annuler, et la gouverne de chacun, sont ceux que le type de trajectoire
consomme (``trajectoire.axes_equilibre``) : Cm seul par δm en 3DOF_TANGAGE, les trois en 6DOF.
Une gouverne dont le moment n'est pas consommé reste à 0.

**Résolution** (``resoudre_braquages``), le modèle restant une boîte noire :

1. à partir des braquages nuls, gouverne après gouverne : balayage de sa grille d'étude, repérage
   des changements de signe de son moment, choix de la racine **la plus proche du braquage nul**,
   puis resserrement de l'encadrement (regula falsi, variante Illinois) ;
2. les gouvernes agissent aussi sur les moments des autres : Newton sur les trois à la fois, la
   matrice des efficacités mesurée au point courant, jusqu'à annuler les trois ensemble ;
3. les points qui n'y sont pas refont 1 et 2, quelques tours au plus ;
4. le point équilibré est **recalculé** par le modèle à ces braquages. Il n'est déclaré équilibré
   (``Equilibre = OUI``) que si chaque moment relu est sous la tolérance (``tolerance_equilibre``,
   1e-6). Toutes les grandeurs « _eq » sont ces sorties du modèle, pas des interpolations.

Sinon ``Equilibre = NON``, et ``blocage`` nomme les moments restés non nuls : gouverne sans effet, ou
racine au-delà de la grille de braquage.

**Butées** : ``dans_butee`` demande ``|δ| ≤ butée`` à chaque gouverne. Le point limite est interpolé à
la butée **exacte** (``a_la_butee``) : avec le palier, la seule interpolation de ce module.

**Altitude** : si les coefficients n'en dépendent pas (``Aero.depend_de_l_altitude``, mesuré), un
équilibre par Mach suffit et l'altitude n'entre que par la pression dynamique. Sinon l'équilibre
est refait à chaque altitude ; ``_par_altitude`` fait le lien entre les deux cas.

**Facteur de charge** ``nz = Fz_a / (m·g0) = q·S·Cz_eq / (m·g0)`` : la **portance** équilibrée — l'effort
aérodynamique selon z du repère aérodynamique (``aero.axes_aerodynamiques``) — rapportée au poids. Pas la force
normale : ``Cz = CN·cosα − CA·sinα`` diffère de ``CN`` dès qu'il y a de l'incidence. La poussée n'y entre pas
(facteur de charge aérodynamique).

**nz max équilibré** : le plus grand ``nz_eq`` sur les α ≥ 0 équilibrés, dans les butées et dans le
domaine du modèle. ``limite`` dit ce qui l'arrête.

**Plages d'équilibre** : à un Mach donné, Cm(α) peut recouper zéro plusieurs fois (``croisements``) et les
incidences tenues former plusieurs plages, 0 à 10° puis 20 à 30° (``plages``). ``plage_principale`` ne garde
que celle qui contient l'α tenu le plus proche de 0 : la seule qu'on rejoint sans traverser une zone non
équilibrable. ``rompre`` coupe les courbes tracées en fonction d'un résultat (δm_eq, nz_eq…) entre deux plages.

**Palier** : ``nz = 1``, soit ``Cz_eq = m·g0 / (q·S)`` ; α et braquages interpolés sur la courbe équilibrée,
point à la butée compris. Inatteignable : ``Equilibre = NON``, la colonne que ``batch_carto`` hachure.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

import numpy as np
import pandas as pd

G0 = 9.80665
GOUVERNES = ("dl", "dm", "dn")
MOMENTS = ("Cl", "Cm", "Cn")
#: Résidu visé par la résolution ; celui qui est admis est ``tolerance``, bien au-dessus.
CIBLE = 1e-12
#: Pas (°) des différences finies de Newton, et tours balayage + Newton au plus.
PAS_NEWTON, TOURS, ITERATIONS_NEWTON, ITERATIONS_RACINE = 0.05, 4, 25, 80

#: ``moments(points, braquages)`` : indices (N,) des points de vol, braquages (N, k) → moments (N, k).
Moments = Callable[[np.ndarray, np.ndarray], np.ndarray]


def _racine(f: Callable[[np.ndarray, np.ndarray], np.ndarray], a: np.ndarray, b: np.ndarray, fa: np.ndarray,
            fb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """La racine de ``f(rang, x)`` dans chaque ``[a, b]`` où ``fa·fb < 0`` : regula falsi, variante Illinois.

    Exacte au premier pas quand ``f`` est linéaire dans l'encadrement (table multilinéaire, nœuds de
    braquage sur la grille). Rend (x, f(x)) ; un saut sans racine garde un grand résidu, à l'appelant de juger.
    """
    a, b, fa, fb = a.copy(), b.copy(), fa.copy(), fb.copy()
    x, fx = np.where(np.abs(fa) <= np.abs(fb), a, b), np.where(np.abs(fa) <= np.abs(fb), fa, fb)
    poids_a, poids_b = fa.copy(), fb.copy()  # les ordonnées d'Illinois, divisées par deux du côté deux fois immobile
    dernier = np.zeros(len(a), dtype=int)  # le côté déplacé au tour d'avant : −1 pour a, +1 pour b
    actifs = (np.abs(fx) > CIBLE) & (a != b)
    for tour in range(ITERATIONS_RACINE):
        i = np.flatnonzero(actifs)
        if not i.size:
            break
        with np.errstate(divide="ignore", invalid="ignore"):
            c = b[i] - poids_b[i] * (b[i] - a[i]) / (poids_b[i] - poids_a[i])
        milieu = 0.5 * (a[i] + b[i])
        dedans = np.isfinite(c) & (c > np.minimum(a[i], b[i])) & (c < np.maximum(a[i], b[i]))
        c = np.where(dedans & (tour % 8 != 7), c, milieu)  # une bissection de temps en temps : convergence garantie
        fc = f(i, c)
        mieux = np.abs(fc) < np.abs(fx[i])
        x[i[mieux]], fx[i[mieux]] = c[mieux], fc[mieux]
        cote_a = np.sign(fc) == np.sign(fa[i])
        ia, ib = i[cote_a], i[~cote_a]
        poids_b[ia] *= np.where(dernier[ia] == -1, 0.5, 1.0)
        poids_a[ib] *= np.where(dernier[ib] == 1, 0.5, 1.0)
        a[ia], fa[ia], poids_a[ia], dernier[ia] = c[cote_a], fc[cote_a], fc[cote_a], -1
        b[ib], fb[ib], poids_b[ib], dernier[ib] = c[~cote_a], fc[~cote_a], fc[~cote_a], 1
        etroit = np.abs(b[i] - a[i]) <= 1e-13 * np.maximum(1.0, np.abs(x[i]))
        actifs[i] = (np.abs(fx[i]) > CIBLE) & ~etroit & np.isfinite(fc)
    return x, fx


def _balayer(f: Callable[[np.ndarray, np.ndarray], np.ndarray], n: int, grille: np.ndarray,
             tolerance: float) -> tuple[np.ndarray, np.ndarray]:
    """La racine de ``f(point, x)`` la plus proche de 0 sur ``grille``, pour ``n`` points ; NaN s'il n'y en a pas."""
    m = len(grille)
    v = f(np.repeat(np.arange(n), m), np.tile(grille, n)).reshape(n, m)
    x, fx = np.full(n, np.nan), np.full(n, np.nan)
    # candidats : les nœuds où le moment est déjà nul, puis les intervalles où il change de signe
    estime = np.full((n, 2 * m - 1), np.inf)
    nul = np.abs(v) <= CIBLE
    estime[:, :m][nul] = np.broadcast_to(np.abs(grille), v.shape)[nul]
    with np.errstate(divide="ignore", invalid="ignore"):
        change = (v[:, :-1] * v[:, 1:] < 0.0) & ~nul[:, :-1] & ~nul[:, 1:]
        r = grille[:-1] - v[:, :-1] * np.diff(grille) / np.diff(v, axis=1)
    estime[:, m:][change] = np.abs(r)[change]
    restants = np.arange(n)
    while restants.size:
        k = np.argmin(estime[restants], axis=1)
        possible = np.isfinite(estime[restants, k])
        restants, k = restants[possible], k[possible]
        if not restants.size:
            break
        noeud = k < m
        x[restants[noeud]], fx[restants[noeud]] = grille[k[noeud]], v[restants[noeud], k[noeud]]
        p, j = restants[~noeud], k[~noeud] - m
        if p.size:
            x[p], fx[p] = _racine(lambda i, c, p=p: f(p[i], c), grille[j], grille[j + 1], v[p, j], v[p, j + 1])  # type: ignore[misc]
        estime[restants, k] = np.inf
        saut = ~(np.abs(fx[restants]) <= tolerance)  # changement de signe sans racine (discontinuité) : le suivant
        x[restants[saut]], fx[restants[saut]] = np.nan, np.nan
        restants = restants[saut]
    return x, fx


def _newton(moments: Moments, points: np.ndarray, d: np.ndarray, r: np.ndarray, bas: np.ndarray,
            haut: np.ndarray, vise: float) -> tuple[np.ndarray, np.ndarray]:
    """Newton amorti sur les ``k`` gouvernes à la fois, dans les bornes de leurs grilles, jusqu'au résidu ``vise``."""
    k = d.shape[1]
    d, r = d.copy(), r.copy()
    actifs = np.isfinite(r).all(axis=1) & (np.abs(r).max(axis=1) > vise)
    for _ in range(ITERATIONS_NEWTON):
        i = np.flatnonzero(actifs)
        if not i.size:
            break
        pas = np.where(d[i] + PAS_NEWTON > haut, -PAS_NEWTON, PAS_NEWTON)
        voisins = np.repeat(d[i][None], k, axis=0)
        for j in range(k):
            voisins[j, :, j] += pas[:, j]
        rv = moments(np.tile(points[i], k), voisins.reshape(-1, k)).reshape(k, len(i), k)
        efficacite = np.transpose((rv - r[i][None]) / pas.T[:, :, None], (1, 2, 0))  # ∂moment/∂gouverne
        # pseudo-inverse : une gouverne sans effet (moins de 1e-4 de la plus efficace, l'arrondi) ne bouge pas
        delta = -np.einsum("nij,nj->ni", np.linalg.pinv(np.nan_to_num(efficacite), rcond=1e-4), r[i])
        essais = np.clip(d[i][None] + np.array([1.0, 0.5, 0.25, 0.125])[:, None, None] * delta[None], bas, haut)
        re = moments(np.tile(points[i], 4), essais.reshape(-1, k)).reshape(4, len(i), k)
        norme = np.where(np.isfinite(re).all(axis=2), np.abs(re).max(axis=2), np.inf)
        choix, rang = np.argmin(norme, axis=0), np.arange(len(i))
        baisse = norme[choix, rang] < np.abs(r[i]).max(axis=1)
        d[i[baisse]], r[i[baisse]] = essais[choix[baisse], rang[baisse]], re[choix[baisse], rang[baisse]]
        actifs[i] = baisse & (np.abs(r[i]).max(axis=1) > vise)
    return d, r


def resoudre_braquages(moments: Moments, n: int, grilles: Sequence[np.ndarray],
                       tolerance: float = 1e-6) -> tuple[np.ndarray, np.ndarray]:
    """Les braquages qui annulent les ``k`` moments à la fois, pour ``n`` points de vol.

    ``moments(points, braquages)`` : le moment n° j est celui que la gouverne n° j pilote ;
    ``grilles`` : les braquages balayés par gouverne, qui bornent aussi la recherche.
    Rend ``(braquages, moments)`` en (n, k), au meilleur point trouvé : équilibré si tous les moments
    sont sous ``tolerance``.
    """
    k, tous = len(grilles), np.arange(n)
    d = np.zeros((n, k))
    if not k or not n:
        return d, np.zeros((n, k))
    bas, haut = np.array([g.min() for g in grilles]), np.array([g.max() for g in grilles])
    r = np.array(moments(tous, d), dtype=float)
    meilleur_d, meilleur_r = d.copy(), r.copy()

    def garder() -> np.ndarray:
        a, b = np.abs(r).max(axis=1), np.abs(meilleur_r).max(axis=1)
        mieux = np.isfinite(a) & ~(a >= b)
        meilleur_d[mieux], meilleur_r[mieux] = d[mieux], r[mieux]
        return np.flatnonzero(~(np.abs(meilleur_r).max(axis=1) <= tolerance))

    # un moment déjà sous la tolérance est nul : chercher mieux ferait bouger une gouverne pour de l'arrondi
    reste = garder()
    for _ in range(TOURS):
        if not reste.size:
            break
        avant = np.abs(meilleur_r[reste]).max(axis=1)
        for j, grille in enumerate(grilles):
            p = reste[~(np.abs(r[reste, j]) <= tolerance)]
            if not p.size:
                continue

            def un_seul(i: np.ndarray, x: np.ndarray, p: np.ndarray = p, j: int = j) -> np.ndarray:
                essai = d[p[i]].copy()
                essai[:, j] = x
                return moments(p[i], essai)[:, j]

            x, _ = _balayer(un_seul, len(p), grille, tolerance)
            trouve = np.isfinite(x)
            d[p[trouve], j] = x[trouve]
            if trouve.any():
                r[p[trouve]] = moments(p[trouve], d[p[trouve]])
        if k > 1:
            d[reste], r[reste] = _newton(moments, reste, d[reste], r[reste], bas, haut, 1e-3 * tolerance)
        encore = garder()
        # un résidu qui n'a pas baissé de moitié en un tour n'ira pas à zéro : inutile d'y revenir
        progresse = reste[~(np.abs(meilleur_r[reste]).max(axis=1) > 0.5 * avant)]
        reste = np.intersect1d(encore, progresse)
        if k == 1:
            break  # une seule gouverne : le balayage a tout dit
    return meilleur_d, meilleur_r


def equilibrer(aero: Any, base: Mapping[str, Any], machs: Sequence[float] | np.ndarray, alphas: Sequence[float] | np.ndarray,
               axes: Sequence[tuple[str, str]], grilles: Mapping[str, np.ndarray], butees: Mapping[str, float | None] | None = None,
               *, betas: Sequence[float] = (0.0,), altitudes: Sequence[float] = (0.0,), tolerance: float = 1e-6,
               nom: str = "") -> pd.DataFrame:
    """Une ligne par point de vol (altitude, Mach, α, β) : les braquages d'équilibre et toutes les sorties à ce point.

    ``axes`` : ``((moment, gouverne), …)`` à annuler (``trajectoire.axes_equilibre``) ; ``grilles`` : les
    braquages balayés, par gouverne. Colonnes en plus : ``dl_eq``, ``dm_eq``, ``dn_eq``, ``alpha_eq``, ``residu``
    (le plus grand des moments à annuler, relu au point équilibré), ``blocage``, ``dans_butee``,
    ``Equilibre`` (OUI / NON / HORS), et les coefficients suffixés ``_eq``. Un point hors domaine
    (``modele.hors_domaine``) n'est jamais un équilibre, même si le modèle y rend des moments nuls.
    """
    blocs = []
    for z in altitudes:  # une altitude à la fois : la mémoire reste bornée
        points = aero.plan({**base, "altitude": z}, mach=machs, alpha=alphas, beta=betas)
        colonnes = [m for m, _ in axes]

        def moments(i: np.ndarray, d: np.ndarray, points: pd.DataFrame = points, colonnes: list[str] = colonnes) -> np.ndarray:
            essai = points.iloc[i].reset_index(drop=True)
            return cast(np.ndarray, aero.calculer(essai.assign(**{g: d[:, j] for j, (_, g) in enumerate(axes)}))[colonnes].to_numpy(dtype=float))

        d, _ = resoudre_braquages(moments, len(points), [np.asarray(grilles[g], dtype=float) for _, g in axes], tolerance)
        eq = aero.calculer(points.assign(**{g: d[:, j] for j, (_, g) in enumerate(axes)}))
        relus = np.abs(eq[colonnes].to_numpy(dtype=float)) if axes else np.zeros((len(eq), 0))
        nuls = relus <= tolerance  # NaN : faux
        dedans = eq["dans_domaine"].to_numpy(dtype=bool)
        ok = nuls.all(axis=1) & dedans
        eq["residu"] = relus.max(axis=1) if axes else 0.0
        eq["blocage"] = ["hors domaine" if not d else ", ".join(c for c, v in zip(colonnes, ligne) if not v)
                         for d, ligne in zip(dedans, nuls)]
        for g in GOUVERNES:
            eq[f"{g}_eq"] = np.where(ok, eq[g], np.nan)
        eq["alpha_eq"] = eq["alpha"]
        eq["Equilibre"] = np.where(ok, "OUI", np.where(dedans, "NON", "HORS"))
        eq["dans_butee"] = ok & (charge_des_gouvernes(eq, butees) <= 1.0 + 1e-9)
        for c in ("CN", "CA", "CY", "Cz", "Cx", "Cy_aero", "finesse", *MOMENTS):
            eq[f"{c}_eq"] = eq[c].where(ok)
        blocs.append(eq)
    sortie = pd.concat(blocs, ignore_index=True)
    sortie["configuration"] = nom
    return sortie


def charge_des_gouvernes(eq: pd.DataFrame, butees: Mapping[str, float | None] | float | None) -> np.ndarray:
    """``max |δ| / butée`` sur les gouvernes : 1 quand la première arrive en butée, 0 sans butée déclarée.

    Un nombre seul : la butée en tangage."""
    if not isinstance(butees, Mapping):
        butees = {"dm": butees}
    charge = np.zeros(len(eq))
    for g, b in butees.items():
        if b is not None and f"{g}_eq" in eq:
            charge = np.maximum(charge, np.abs(eq[f"{g}_eq"].to_numpy(dtype=float)) / b)
    return charge


def _par_altitude(eq: pd.DataFrame, q: pd.DataFrame) -> pd.DataFrame:
    """Chaque point équilibré aux altitudes de ``q``, avec la pression dynamique de chacune.

    ``eq`` calculé à plusieurs altitudes : le modèle en dépend, chaque altitude garde son équilibre.
    À une seule : il n'en dépend pas, le même équilibre sert à toutes.
    """
    d = eq.drop(columns=[c for c in ("pdyn", "vitesse") if c in eq])
    if eq["altitude"].nunique() > 1:
        return d.merge(q, on=["mach", "altitude"])
    return d.drop(columns="altitude").merge(q, on="mach")


def pression_dynamique(aero: Any, machs: np.ndarray, altitudes: np.ndarray) -> pd.DataFrame:
    """``pdyn`` et ``vitesse`` sur le produit Mach × altitude, lus dans ``calcul_aero``."""
    s = aero.calculer(aero.plan({}, mach=machs, altitude=altitudes))
    return cast(pd.DataFrame, s[["mach", "altitude", "pdyn", "vitesse"]].reset_index(drop=True))


def facteur_de_charge(eq: pd.DataFrame, config: Any, q: pd.DataFrame, s_ref: float) -> pd.DataFrame:
    """``nz_eq = q·S·Cz_eq/(m·g0)`` aux altitudes de ``q`` : une ligne par (Mach, α, altitude), dans l'ordre de ``eq``."""
    d = _par_altitude(eq, q)
    d["nz_eq"] = d["pdyn"] * s_ref * d["Cz_eq"] / (config.masse * G0)
    return d


def _groupes(eq: pd.DataFrame) -> tuple[list[str], Any]:
    """Les clés d'une courbe équilibrée en α (Mach, et l'altitude ou β si ``eq`` en a plusieurs), et ses groupes."""
    cles = ["mach", "altitude"] if eq["altitude"].nunique() > 1 else ["mach"]
    if "beta" in eq and eq["beta"].nunique() > 1:
        cles.append("beta")
    return cles, eq.groupby(cles, sort=True)


def manoeuvrabilite(eq: pd.DataFrame, config: Any, q: pd.DataFrame, s_ref: float, nz_admissible: float | None,
                    butees: Mapping[str, float | None] | float | None = None) -> pd.DataFrame:
    """nz max équilibré (la plus grande portance équilibrée ``Cz_eq``), son α et ses braquages, et ce qui le limite,
    par (Mach, altitude).

    Limité par une butée, le point est pris à la butée exacte (``a_la_butee``) : sinon nz max
    avancerait par marches d'un pas d'α et les iso-lignes des cartes seraient en escalier.
    """
    lignes = []
    cles, groupes = _groupes(eq)
    for valeurs, groupe in groupes:
        ici = dict(zip(cles, valeurs if isinstance(valeurs, tuple) else (valeurs,)))
        groupe = groupe[groupe["alpha"] >= 0.0].sort_values("alpha").reset_index(drop=True)
        bon = (groupe["dans_butee"] & groupe["dans_domaine"] & np.isfinite(groupe["Cz_eq"])).to_numpy()
        if not bon.any():
            # tout le Mach hors domaine du modèle (une table non couverte) n'est pas « non équilibrable »
            limite = "hors domaine" if not groupe["dans_domaine"].any() else "aucun équilibre"
            lignes.append({**ici, "Cz_eq_max": np.nan, "CN_eq_max": np.nan, "alpha_eq_max": np.nan, "limite": limite,
                           **{f"{g}_eq_max": np.nan for g in GOUVERNES}})
            continue
        i = int(np.argmax(np.where(bon, groupe["Cz_eq"].to_numpy(dtype=float), -np.inf)))
        point: Mapping[str, Any] = groupe.iloc[i]
        bord = a_la_butee(groupe, butees)
        if bord is not None and bord["Cz_eq"] > point["Cz_eq"]:
            point, limite = bord, "butée"
        elif i + 1 == len(groupe):
            limite = "incidence max de l'étude"
        elif bon[i + 1]:
            limite = "portance max"
        else:
            suivant = groupe.iloc[i + 1]
            limite = ("domaine" if not suivant["dans_domaine"] else "butée" if suivant["Equilibre"] == "OUI"
                      else "aucun équilibre au-delà")
        lignes.append({**ici, "Cz_eq_max": float(point["Cz_eq"]), "CN_eq_max": float(point["CN_eq"]),
                       "alpha_eq_max": float(point["alpha"]), "limite": limite,
                       **{f"{g}_eq_max": float(point[f"{g}_eq"]) if f"{g}_eq" in groupe else np.nan for g in GOUVERNES}})
    d = pd.DataFrame(lignes).merge(q, on=cles)
    d["nz_eq_max"] = d["pdyn"] * s_ref * d["Cz_eq_max"] / (config.masse * G0)
    # « NON » = non équilibrable (hachuré par batch_carto) ; « HORS » = hors domaine, case « non calculée »
    d["Equilibre"] = np.where(np.isfinite(d["Cz_eq_max"]), "OUI",
                              np.where(d["limite"] == "hors domaine", "HORS", "NON"))
    d["configuration"] = config.nom
    if nz_admissible is not None:
        d["nz_utile"] = np.minimum(d["nz_eq_max"], nz_admissible)
    return d


def a_la_butee(groupe: pd.DataFrame, butees: Mapping[str, float | None] | float | None, signe: int = 1) -> dict[str, float] | None:
    """Le point d'équilibre **à la butée exacte**, interpolé entre deux α voisins de la grille.

    Le dernier α dont les braquages tiennent dans leurs butées et le premier où l'un la dépasse
    encadrent la butée : chaque colonne numérique y est interpolée linéairement en ``max |δ|/butée``,
    et la finesse recalculée de Cz et Cx (un rapport ne s'interpole pas). Sans lui, toute grandeur
    « max dans la butée » avance par marches d'un pas d'α.
    ``butees`` : par gouverne, ou un nombre seul pour le tangage ;
    ``signe = -1`` : le même point du côté des incidences négatives.
    ``None`` quand la butée n'est pas encadrée (pas de butée, ou jamais atteinte).
    """
    if not isinstance(butees, Mapping):
        butees = {"dm": butees}
    g = groupe[(signe * groupe["alpha"] >= 0.0) & groupe["dans_domaine"]].sort_values("alpha", ascending=signe > 0)
    charge = charge_des_gouvernes(g, butees)  # NaN sans équilibre : jamais encadré
    for k in range(len(g) - 1):
        if charge[k] <= 1.0 < charge[k + 1]:
            f = (1.0 - charge[k]) / (charge[k + 1] - charge[k])
            a, b = g.iloc[k], g.iloc[k + 1]
            point = {c: float(a[c]) + f * (float(b[c]) - float(a[c]))
                     for c in g.columns if pd.api.types.is_numeric_dtype(g[c]) and not pd.api.types.is_bool_dtype(g[c])}
            for gouverne, butee in butees.items():  # celle qui arrête : sa butée, sans arrondi
                if butee is not None and f"{gouverne}_eq" in g and abs(float(b[f"{gouverne}_eq"])) / butee == charge[k + 1]:
                    point[f"{gouverne}_eq"] = float(np.sign(b[f"{gouverne}_eq"])) * butee
            if {"Cz_eq", "Cx_eq", "finesse_eq"} <= set(point) and point["Cx_eq"] != 0.0:
                point["finesse_eq"] = point["Cz_eq"] / point["Cx_eq"]
            return point
    return None


def atteignable(eq: pd.DataFrame, butees: Mapping[str, float | None] | float | None) -> pd.DataFrame:
    """Les points équilibrés que la fusée peut tenir : dans les butées et le domaine du modèle, par Mach.

    Chaque courbe finit **à la butée exacte** des deux côtés (``a_la_butee``), pas au dernier
    nœud de la grille d'α qui la précède.
    """
    morceaux = []
    for _, groupe in _groupes(eq)[1]:
        g = groupe[groupe["dans_butee"] & groupe["dans_domaine"]]
        bords = [b for b in (a_la_butee(groupe, butees, s) for s in (-1, 1)) if b is not None]
        if bords:
            ajout = pd.DataFrame(bords).assign(dans_butee=True, dans_domaine=True)
            if "Equilibre" in g:
                ajout["Equilibre"] = "OUI"
            g = pd.concat([g, ajout], ignore_index=True)
        morceaux.append(g.sort_values("alpha").drop_duplicates("alpha"))
    return pd.concat(morceaux, ignore_index=True) if morceaux else eq.iloc[:0]


def palier(eq: pd.DataFrame, config: Any, q: pd.DataFrame, s_ref: float,
           butees: Mapping[str, float | None] | float | None = None) -> pd.DataFrame:
    """Vol en palier (nz = 1) : α, braquages, Cx, finesse, traînée à chaque (Mach, altitude).

    La plus petite incidence qui donne la portance requise ``Cz_requis = m·g0/(q·S)``, entre deux points atteignables voisins (le point
    à la butée exacte compris).
    """
    tenus = atteignable(eq, butees)
    cles, _ = _groupes(eq)
    par_point = {k if isinstance(k, tuple) else (k,): g.sort_values("alpha") for k, g in tenus.groupby(cles)}
    # les incidences qu'on ne peut pas tenir : deux points tenus de part et d'autre ne sont pas voisins
    refusees = {k if isinstance(k, tuple) else (k,): g.loc[~(g["dans_butee"] & g["dans_domaine"]), "alpha"].to_numpy()
                for k, g in eq.groupby(cles)}
    dedans = {k if isinstance(k, tuple) else (k,) for k, g in eq.groupby(cles) if g["dans_domaine"].any()}
    colonnes = {"alpha": "alpha_palier", "dl_eq": "dl_palier", "dm_eq": "dm_palier", "dn_eq": "dn_palier", "Cx_eq": "Cx_palier",
                "Cz_eq": "Cz_palier"}
    lignes = []
    for p in q.sort_values(["mach", "altitude"]).itertuples():
        requis = config.masse * G0 / (p.pdyn * s_ref) if p.pdyn > 0.0 else np.inf
        ligne = {"mach": p.mach, "altitude": p.altitude, "pdyn": p.pdyn, "vitesse": p.vitesse, "Cz_requis": requis,
                 **dict.fromkeys((*colonnes.values(), "finesse_palier", "trainee_palier"), np.nan)}
        cle = (p.mach, p.altitude)[: len(cles)]
        g = par_point.get(cle)
        cz = g["Cz_eq"].to_numpy(dtype=float) if g is not None else np.array([])
        a = g["alpha"].to_numpy(dtype=float) if g is not None else np.array([])
        encadre = [i for i in range(len(cz) - 1) if cz[i] <= requis <= cz[i + 1] and cz[i] < cz[i + 1]
                   and not np.any((refusees[cle] > a[i]) & (refusees[cle] < a[i + 1]))]
        if encadre and g is not None:
            i = min(encadre, key=lambda i, a=a: abs(a[i]))  # type: ignore[misc]
            f = (requis - cz[i]) / (cz[i + 1] - cz[i])
            for col, sortie in colonnes.items():
                v0, v1 = float(g[col].iloc[i]), float(g[col].iloc[i + 1])
                ligne[sortie] = v0 + f * (v1 - v0)
            ligne["finesse_palier"] = ligne["Cz_palier"] / ligne["Cx_palier"] if ligne["Cx_palier"] else np.nan
            ligne["trainee_palier"] = p.pdyn * s_ref * ligne["Cx_palier"]
            ligne["Equilibre"] = "OUI"
        else:
            ligne["Equilibre"] = "NON" if cle in dedans else "HORS"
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
    cles, groupes = _groupes(eq)
    for valeurs, g in groupes:
        ici = dict(zip(cles, valeurs if isinstance(valeurs, tuple) else (valeurs,)))
        g = g.set_index("alpha")
        bas = min(g.index, key=abs)
        haut = min((a for a in g.index if a > bas), key=lambda a: abs(a - alpha_lin), default=bas)
        d_dm = float(g["dm_eq"][haut]) - float(g["dm_eq"][bas])
        d_cz = float(g["Cz_eq"][haut]) - float(g["Cz_eq"][bas])
        lignes.append({**ici, "dalpha_ddm": (haut - bas) / d_dm if d_dm else np.nan,
                       "dCz_ddm": d_cz / d_dm if d_dm else np.nan})
    d = pd.DataFrame(lignes).merge(q, on=cles)
    d["dnz_ddm"] = d["pdyn"] * s_ref * d["dCz_ddm"] / (config.masse * G0)
    d["configuration"] = config.nom
    return d


# -- plusieurs plages d'équilibre --------------------------------------------------------


def tenus(eq: pd.DataFrame) -> np.ndarray:
    """Les points équilibrés que la fusée peut tenir : dans les butées et dans le domaine du modèle."""
    return cast(np.ndarray, (eq["dans_butee"].astype(bool) & eq["dans_domaine"].astype(bool)).to_numpy())


def _cle(valeurs: Any) -> tuple[Any, ...]:
    return valeurs if isinstance(valeurs, tuple) else (valeurs,)


def _series(rangs: np.ndarray) -> list[tuple[int, int]]:
    """Les séries de ``True`` consécutifs d'un masque : ``[(début, fin inclusive), …]``."""
    series, debut = [], None
    for i, v in enumerate(rangs):
        if v and debut is None:
            debut = i
        elif not v and debut is not None:
            series.append((debut, i - 1))
            debut = None
    if debut is not None:
        series.append((debut, len(rangs) - 1))
    return series


def plages(eq: pd.DataFrame) -> pd.DataFrame:
    """Les plages d'incidences tenues (``tenus``), par (Mach[, altitude]) : une ligne par plage.

    Colonnes : les clés, ``plage`` (1, 2… par α croissant), ``alpha_debut``, ``alpha_fin`` (nœuds de la grille
    d'α, sans interpolation à la butée), ``points``, et ``plages`` (leur nombre à ce point de vol).
    """
    cles, groupes = _groupes(eq)
    lignes = []
    for valeurs, g in groupes:
        g = g.sort_values("alpha")
        a = g["alpha"].to_numpy(dtype=float)
        runs = _series(tenus(g))
        for k, (i, j) in enumerate(runs, start=1):
            lignes.append({**dict(zip(cles, _cle(valeurs))), "plage": k, "alpha_debut": a[i], "alpha_fin": a[j],
                           "points": j - i + 1, "plages": len(runs)})
    return pd.DataFrame(lignes, columns=[*cles, "plage", "alpha_debut", "alpha_fin", "points", "plages"])


def plage_principale(eq: pd.DataFrame) -> pd.DataFrame:
    """``eq`` réduit à la **plage principale** de chaque point de vol : celle qui contient l'α tenu le plus proche de 0.

    C'est la seule plage qu'une fusée rejoint depuis le vol à incidence nulle sans traverser d'incidence
    qu'elle ne peut pas équilibrer. Ailleurs, un point équilibré devient ``Equilibre = NON`` (blocage « hors de
    la plage principale ») et perd ses grandeurs « _eq » — sauf le premier nœud au-delà de chaque bout de la
    plage quand il est équilibré hors butée : c'est lui qui situe la butée exacte (``a_la_butee``).
    """
    sortie = eq.copy()
    colonnes_eq = [c for c in sortie.columns if c.endswith("_eq") and c != "alpha_eq"]
    _, groupes = _groupes(sortie)
    for _, g in groupes:
        g = g.sort_values("alpha")
        t = tenus(g)
        if not t.any():
            continue
        a = g["alpha"].to_numpy(dtype=float)
        runs = _series(t)
        i, j = min(runs, key=lambda r: float(np.min(np.abs(a[r[0]:r[1] + 1]))))
        garde = np.zeros(len(g), dtype=bool)
        garde[i:j + 1] = True
        ok = (g["Equilibre"] == "OUI").to_numpy()
        for bord in (i - 1, j + 1):  # le nœud voisin, équilibré au-delà de la butée : il encadre la butée
            if 0 <= bord < len(g) and ok[bord] and not t[bord]:
                garde[bord] = True
        coupes = g.index[ok & ~garde]
        if len(coupes):
            sortie.loc[coupes, colonnes_eq] = np.nan
            sortie.loc[coupes, "Equilibre"] = "NON"
            sortie.loc[coupes, "blocage"] = "hors de la plage principale"
            sortie.loc[coupes, "dans_butee"] = False
    return sortie


def rompre(t: pd.DataFrame, refus: pd.DataFrame) -> pd.DataFrame:
    """``t`` trié par α dans chaque point de vol, et **coupé** là où ``refus`` a un α entre deux de ses lignes.

    La coupure est une ligne vide (NaN, sauf les clés du point de vol, la configuration et les entrées du modèle
    constantes sur la courbe — la recette d'un recalcul depuis le site les lit) : une courbe tracée dans l'ordre
    (``keep_order``) s'y interrompt au lieu de relier deux plages d'équilibre par-dessus une zone sans équilibre.
    ``refus`` : les points du même calcul qui ne sont pas dans ``t`` (clés et ``alpha``).
    """
    from .aero import NOMS

    gardees = {*NOMS} - {"alpha"}
    if t.empty:
        return t
    cles = [c for c in ("mach", "altitude", "beta") if c in t.columns and c in refus.columns]
    refuses = {_cle(k): g["alpha"].to_numpy(dtype=float) for k, g in refus.groupby(cles)} if len(refus) else {}
    morceaux = []
    for valeurs, g in t.groupby(cles, sort=False):
        g = g.sort_values("alpha", kind="stable")
        a, r = g["alpha"].to_numpy(dtype=float), refuses.get(_cle(valeurs), np.array([]))
        coupe = [k for k in range(len(a) - 1) if np.any((r > a[k]) & (r < a[k + 1]))]
        if not coupe:
            morceaux.append(g)
            continue
        vide = {c: (g[c].iloc[0] if c in (*cles, "configuration") or (c in gardees and g[c].nunique(dropna=False) == 1)
                    else np.nan) for c in g.columns}
        debut = 0
        for k in coupe:
            morceaux += [g.iloc[debut:k + 1], pd.DataFrame([vide])]
            debut = k + 1
        morceaux.append(g.iloc[debut:])
    return pd.concat(morceaux, ignore_index=True)


def croisements(polaires: pd.DataFrame, moment: str = "Cm", gouverne: str = "dm",
                colonnes: Sequence[str] = ("CN",)) -> pd.DataFrame:
    """Les incidences où ``moment`` s'annule, braquage ``gouverne`` fixé : **chaque** passage par zéro.

    ``polaires`` : (Mach[, altitude], braquage, α) → moment. Une ligne par passage : les clés, le braquage,
    ``alpha`` (interpolé linéairement dans l'intervalle où le moment change de signe, ou le nœud où il est nul),
    ``sens`` (+1 : le moment croît avec α, équilibre instable ; −1 : stable) et ``colonnes`` interpolées au même
    point. Ce sont les incidences d'équilibre à ce braquage : elles tombent sur la courbe δm_eq(α).
    """
    cles = [c for c in ("mach", "altitude") if c in polaires.columns and polaires[c].nunique() > 1] or ["mach"]
    lignes = []
    for valeurs, g in polaires.groupby([*cles, gouverne], sort=True):
        g = g.sort_values("alpha")
        a, m = g["alpha"].to_numpy(dtype=float), g[moment].to_numpy(dtype=float)
        autres = {c: g[c].to_numpy(dtype=float) for c in colonnes}
        ici = dict(zip([*cles, gouverne], _cle(valeurs)))
        for k in range(len(a)):
            if m[k] == 0.0:
                pente = (m[min(k + 1, len(a) - 1)] - m[max(k - 1, 0)])
                lignes.append({**ici, "alpha": a[k], "sens": float(np.sign(pente)), **{c: v[k] for c, v in autres.items()}})
            elif k + 1 < len(a) and np.isfinite(m[k]) and np.isfinite(m[k + 1]) and m[k] * m[k + 1] < 0.0:
                f = m[k] / (m[k] - m[k + 1])
                lignes.append({**ici, "alpha": a[k] + f * (a[k + 1] - a[k]), "sens": float(np.sign(m[k + 1] - m[k])),
                               **{c: v[k] + f * (v[k + 1] - v[k]) for c, v in autres.items()}})
    return pd.DataFrame(lignes, columns=[*cles, gouverne, "alpha", "sens", *colonnes])
