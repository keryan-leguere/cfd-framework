"""Le pied des figures : où les moments sont pris, et toutes les entrées du modèle qui ne bougent pas.

Une courbe de moment sans son point d'application ne veut rien dire, et une polaire sans ses braquages,
son altitude ou son régime propulsif ne se refait pas. Chaque famille de figures porte donc, en petit
sous le cadre ::

    Moments réduits au CDG — Décollage (plein) : (x ; y ; z) = (−3 650 ; 0 ; 0) mm depuis le nez, axes FRD · …
    Entrées constantes — β = δl = δm = δn = 0° · Z = 0 m · P = Q = R = 0 °/s · … · Décollage (plein) : iPropu = 1 · …

Rien n'est recopié à la main : les valeurs sont **lues dans les tables tracées**. Une table qui ne sort pas
directement du modèle (dérivées, équilibre) n'a pas toutes les entrées ; celles qui manquent sont prises
au point de la configuration (``Atelier.base``), et celles que l'équilibrage calcule sont dites « à l'équilibre ».
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd

from .entete import nombre

#: Entrée (nom court) → (symbole, unité), dans l'ordre d'écriture ; le CDG a sa propre ligne.
SYMBOLES = {
    "mach": ("M", ""), "altitude": ("Z", " m"), "alpha": ("α", "°"), "beta": ("β", "°"),
    "dl": ("δl", "°"), "dm": ("δm", "°"), "dn": ("δn", "°"),
    "p": ("P", " °/s"), "q": ("Q", " °/s"), "r": ("R", " °/s"),
    "alpha_point": ("dα/dt", " °/s"), "beta_point": ("dβ/dt", " °/s"),
    "ipropu": ("iPropu", ""), "pp1": ("PP1", ""), "pp2": ("PP2", ""), "pp3": ("PP3", ""),
}
CDG = ("xcdg", "ycdg", "zcdg")
#: Grandeurs dont la valeur change avec le point où les moments sont pris.
MOMENTS = ("Cl", "Cm", "Cn", "Clp", "Cmq", "Cnr", "Cmap", "Cnbp", "dCm_dm", "Cma", "Cnb", "Clb", "Cmdm", "Cndn", "Cldl", "Cmq_tot")
#: Grandeurs mesurées depuis le CDG.
DEPUIS_CDG = ("marge", "marge_route", "mdx_cp", "marge_locale", "marge_eq")


def role(cle: str, equilibre: bool) -> str:
    """Ce que le CDG est pour la grandeur ``cle`` : le début de la première ligne du pied."""
    if cle in MOMENTS:
        return "Moments réduits au CDG"
    if cle in DEPUIS_CDG:
        return "Marges comptées depuis le CDG"
    return "Moments annulés au CDG" if equilibre else "CDG"


def _position(entrees: Mapping[str, float]) -> str:
    return "(x ; y ; z) = (" + " ; ".join(nombre(round(1000.0 * float(entrees[k]), 3) + 0.0) for k in CDG) + ") mm"


def _ecrire(valeurs: Mapping[str, float], separateur: str = " · ") -> str:
    """« β = δl = δm = 0° · Z = 0 m » : les entrées voisines de même valeur et de même unité sont réunies."""
    groupes: list[tuple[list[str], str, str]] = []
    for cle, (symbole, unite) in SYMBOLES.items():
        if cle not in valeurs:
            continue
        texte = nombre(valeurs[cle]) + unite
        if groupes and groupes[-1][1:] == (texte, unite):
            groupes[-1][0].append(symbole)
        else:
            groupes.append(([symbole], texte, unite))
    return separateur.join(f"{' = '.join(symboles)} = {texte}" for symboles, texte, _ in groupes)


def entrees_constantes(df: pd.DataFrame, base: Mapping[str, Any], exclues: Sequence[str]) -> dict[str, float]:
    """Les entrées du modèle constantes dans ``df``, hors ``exclues`` ; ``base`` complète celles que la table n'a pas."""
    constantes: dict[str, float] = {}
    for cle in (*SYMBOLES, *CDG):
        if cle in exclues:
            continue
        if cle in df:
            valeurs = df[cle].dropna().unique()
            if len(valeurs) == 1:
                constantes[cle] = float(valeurs[0])
        elif cle in base:
            constantes[cle] = float(base[cle])
    return constantes


def pied(sources: Mapping[str, Mapping[str, Any]], axes: Sequence[str], y: Sequence[str], *,
         calculees: Sequence[str] = ()) -> dict[str, Any] | None:
    """Le pied d'une famille. ``axes`` : abscisse, ordonnée de carte et conditions (écrites ailleurs).

    ``calculees`` : les entrées que l'équilibrage calcule (α, δl, δm, δn), jamais constantes.
    Rend ``{"communes", "equilibre", "sources": [{"conf", "nom", "cdg", "propres"}], "roles": {y: texte}}``,
    ou ``None`` si aucune table ne dit ses entrées. Les ``sources`` de ``Atelier._sources`` portent
    ``entrees``, le point complet de la configuration.
    """
    exclues = {*axes, *calculees}
    lues = {nom: entrees_constantes(s["df"], s.get("entrees") or {}, tuple(exclues)) for nom, s in sources.items()}
    if not any(lues.values()):
        return None
    premiere = next(iter(lues.values()))
    communes = {k: v for k, v in premiere.items() if k not in CDG and all(x.get(k) == v for x in lues.values())}
    a_calculer = [SYMBOLES[k][0] for k in SYMBOLES if k in calculees and k not in axes]
    return {
        "communes": _ecrire(communes),
        "equilibre": ", ".join(a_calculer),
        "sources": [{"conf": nom, "nom": str(sources[nom].get("label") or nom),
                     "cdg": _position(x) if all(k in x for k in CDG) else "",
                     "propres": _ecrire({k: v for k, v in x.items() if k not in CDG and k not in communes}, ", ")}
                    for nom, x in lues.items()],
        "roles": {cle: role(cle, bool(calculees)) for cle in y},
    }


def lignes(p: Mapping[str, Any] | None, cle: str) -> list[str]:
    """Les lignes du pied pour la grandeur ``cle``. Le site compose les mêmes (``CFDI.pied``, 25_pied.js)."""
    if not p:
        return []
    seule = len(p["sources"]) == 1
    places = [s for s in p["sources"] if s["cdg"]]
    sorties = []
    if places:
        if len({s["cdg"] for s in places}) == 1:
            texte = places[0]["cdg"]
        else:
            texte = " · ".join(f"{s['nom']} : {s['cdg']}" for s in places)
        sorties.append(f"{p['roles'].get(cle, 'CDG')} — {texte}, depuis le nez, axes FRD")
    morceaux = [p["communes"], *((s["propres"] if seule else f"{s['nom']} : {s['propres']}") for s in p["sources"] if s["propres"])]
    texte = " · ".join(m for m in morceaux if m)
    if texte:
        sorties.append(f"Entrées constantes — {texte}")
    if p["equilibre"]:
        sorties.append(f"À l'équilibre (calculés) — {p['equilibre']}")
    return sorties
