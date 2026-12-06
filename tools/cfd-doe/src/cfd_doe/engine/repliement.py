"""Appartenance aux sous-domaines et repliement, vectorisés (des milliers de points à la fois).

Même logique, dans le même ordre, que :meth:`Contexte.placer` / :meth:`Contexte.replier` :
le point, puis ses images par chaque symétrie, puis — en polaire, sur l'axe αt = 0 où φa n'est
qu'une convention — le point et ses images ramenés à φa = 0, braquages tournés (§2.5). Les
tests comparent les deux nœud par nœud.

Utilisé par les figures (fonds de zone) et par le domaine de vol (repli de chaque instant d'un
lot de trajectoires, puis des sommets des cellules visitées).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from cfd_doe.core.domaine_fondamental import Disque, Secteur
from cfd_doe.core.intervalle import TOLERANCE, Intervalle
from cfd_doe.engine.reduction import SousDomaine
from cfd_doe.engine.remplissage import Contexte

__all__ = [
    "calcule",
    "dans_intervalle",
    "dans_sous_domaine",
    "image",
    "replier_tableaux",
    "sur_axe",
    "zones",
]

Tableaux = Mapping[str, np.ndarray]


def dans_intervalle(i: Intervalle, x: np.ndarray) -> np.ndarray:
    bas = x >= i.bas - TOLERANCE if i.bas_inclus else x > i.bas + TOLERANCE
    haut = x <= i.haut + TOLERANCE if i.haut_inclus else x < i.haut - TOLERANCE
    return np.asarray(bas & haut)


def _satisfait(contrainte: Disque | Secteur, valeurs: Tableaux) -> np.ndarray:
    x, y = valeurs[contrainte.x], valeurs[contrainte.y]
    if isinstance(contrainte, Disque):
        return np.asarray(np.hypot(x, y) <= contrainte.rayon + TOLERANCE)
    angle = np.mod(np.degrees(np.arctan2(y, x)), 360.0)
    angle = np.where(angle > 360.0 - 1e-7, 0.0, angle)
    intervalle = Intervalle(
        contrainte.angle_min, contrainte.angle_max, contrainte.min_inclus, contrainte.max_inclus
    )
    return np.asarray(dans_intervalle(intervalle, angle) & (np.hypot(x, y) > TOLERANCE))


def dans_sous_domaine(sd: SousDomaine, valeurs: Tableaux) -> np.ndarray:
    """Les points dans le sous-domaine ; une variable absente de ``valeurs`` est libre (ombre)."""
    n = len(next(iter(valeurs.values())))
    masque = np.ones(n, dtype=bool)
    for v, i in sd.bornes.items():
        if v in valeurs:
            masque &= dans_intervalle(i, valeurs[v])
    for k in sd.contraintes:
        if k.x in valeurs and k.y in valeurs:
            masque &= _satisfait(k, valeurs)
    return masque


def image(symetrie: Mapping[str, Any], valeurs: Tableaux) -> dict[str, np.ndarray]:
    """L'image des points par une symétrie de l'export (``symetries_exportees``)."""
    resultat = {v: (-x if v in symetrie["variables"] else x) for v, x in valeurs.items()}
    action = symetrie.get("phia")
    if action and "phia" in resultat:
        if "rotation" in action:
            resultat["phia"] = np.mod(valeurs["phia"] + action["rotation"], 360.0)
        else:
            resultat["phia"] = np.mod(2.0 * action["miroir"] - valeurs["phia"], 360.0)
    return resultat


def calcule(c: Contexte, valeurs: Tableaux) -> np.ndarray:
    """Les points dans un des sous-domaines."""
    masque = np.zeros(len(next(iter(valeurs.values()))), dtype=bool)
    for sd in c.sous_domaines:
        masque |= dans_sous_domaine(sd, valeurs)
    return masque


def sur_axe(valeurs: Tableaux) -> dict[str, np.ndarray]:
    """Polaire, αt = 0 : φa n'y est qu'une convention ; ramené à 0, braquages tournés (§2.5)."""
    resultat = dict(valeurs)
    if not {"alphat", "phia", "DMB", "DNB"} <= set(resultat):
        return resultat
    axe = np.abs(resultat["alphat"]) <= TOLERANCE
    if axe.any():
        phi = np.radians(resultat["phia"])
        cos, sin = np.cos(phi), np.sin(phi)
        dmb, dnb = resultat["DMB"], resultat["DNB"]
        resultat["DMB"] = np.where(axe, cos * dmb + sin * dnb, dmb)
        resultat["DNB"] = np.where(axe, -sin * dmb + cos * dnb, dnb)
        resultat["phia"] = np.where(axe, 0.0, resultat["phia"])
    return resultat


def _etapes(c: Contexte, polaire: bool) -> list[tuple[int, Mapping[str, Any] | None, bool]]:
    """Ordre de :meth:`Contexte.replier` : images, puis règle de l'axe αt = 0 (point et images)."""
    etapes: list[tuple[int, Mapping[str, Any] | None, bool]] = [
        (k, s, False) for k, s in enumerate(c.symetries)
    ]
    if polaire:
        etapes += [(-1, None, True)] + [(k, s, True) for k, s in enumerate(c.symetries)]
    return etapes


def zones(c: Contexte, valeurs: Tableaux) -> tuple[np.ndarray, np.ndarray]:
    """Zone de chaque point (0 hors domaine, 1 calcul, 2 symétrie) et la symétrie qui l'y ramène.

    ``valeurs`` porte toutes les variables (coupe exacte) ou seulement certaines
    (projection : les autres sont libres).
    """
    zone = np.where(calcule(c, valeurs), 1, 0)
    par = np.full(len(zone), -1)
    for k, s, axe in _etapes(c, "alphat" in valeurs):
        reste = zone == 0
        if not reste.any():
            break
        img = {v: x[reste] for v, x in valeurs.items()}
        if s is not None:
            img = image(s, img)
        if axe:
            img = sur_axe(img)
        indices = np.flatnonzero(reste)[calcule(c, img)]
        zone[indices], par[indices] = 2, k
    return zone, par


def replier_tableaux(c: Contexte, valeurs: Tableaux) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Le représentant de chaque point dans les sous-domaines, et un masque « replié ».

    ``valeurs`` doit porter **toutes** les variables du repère de travail. Un point qu'aucune
    image ne place (hors de l'étude, hors contraintes) garde ses valeurs et sort ``False``.
    """
    manquantes = [v for v in c.variables if v not in valeurs]
    if manquantes:
        raise ValueError(f"replier : variable(s) absente(s) : {', '.join(manquantes)}")
    rep = {v: np.array(x, dtype=float, copy=True) for v, x in valeurs.items()}
    ok = calcule(c, valeurs)
    for _k, s, axe in _etapes(c, "alphat" in valeurs):
        reste = ~ok
        if not reste.any():
            break
        img = {v: x[reste] for v, x in valeurs.items()}
        if s is not None:
            img = image(s, img)
        if axe:
            img = sur_axe(img)
        place = calcule(c, img)
        indices = np.flatnonzero(reste)[place]
        for v in rep:
            rep[v][indices] = img[v][place]
        ok[indices] = True
    return rep, ok
