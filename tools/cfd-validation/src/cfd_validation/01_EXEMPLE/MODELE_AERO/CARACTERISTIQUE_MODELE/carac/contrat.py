"""Le modèle respecte-t-il la forme standard ? Contrôlé sur ses propres réponses, avant tout calcul.

Une convention mal comprise (moments au nez et non au CDG, ``xcdg`` en mm, vitesses en
rad/s, CN vers le bas…) ne plante pas : elle donne une fusée plausible et fausse. Chacune
viole une relation de mécanique que la forme standard impose. On appelle donc le modèle sur
quelques points, on déplace une entrée à la fois, et on compare ce qui change à ce qui
doit changer. ``rapport`` = obtenu / attendu ; sa valeur nomme en général l'erreur
(−1 : signe ; 0 : non pris en compte ; 1000 : mm ; 57,3 : degrés).

Deux niveaux : une **faute** (une relation exacte n'est pas tenue) arrête le script ; un
point **à regarder** (un signe inhabituel, une relation non vérifiable) est signalé.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any

import numpy as np
import pandas as pd

from .aero import NOMS, Aero
from .modele import ErreurModele

TENU, A_REGARDER, FAUTE = "tenu", "à regarder", "faute"
#: Écart admis, relatif à la plus grande valeur attendue : large devant l'arrondi d'un fichier à
#: 6 chiffres, petit devant toute erreur de convention.
TOLERANCE = 1e-4
#: Déplacement du CDG (m) pour vérifier le transport des moments : petit, pour rester dans le domaine du modèle.
DELTA = 0.01


@dataclass(frozen=True)
class Controle:
    """Une relation : ce qu'elle dit, si elle est tenue, et sinon l'explication probable."""

    nom: str
    relation: str
    etat: str
    detail: str = ""


def _explication(rapport: float, cas: dict[float, str]) -> str:
    """L'erreur que le rapport obtenu/attendu désigne, à 2 % près."""
    for valeur, texte in cas.items():
        if abs(rapport - valeur) <= 0.02 * max(abs(valeur), 1e-2):
            return texte
    return ""


def _comparer(nom: str, relation: str, obtenu: Any, attendu: Any, cas: dict[float, str] | None = None,
              tolerance: float = TOLERANCE) -> Controle:
    """``obtenu`` = ``attendu`` partout, à ``tolerance`` près (relative à la plus grande valeur attendue) ?
    Sinon, le rapport s'il est constant, et ce qu'il désigne."""
    o, a = np.asarray(obtenu, dtype=float), np.asarray(attendu, dtype=float)
    if np.isnan(o).all():
        return Controle(nom, relation, A_REGARDER, "non vérifiable : colonne absente ou vide")
    if not np.isfinite(o).all() or not np.isfinite(a).all():
        quoi = "obtenue" if not np.isfinite(o).all() else "attendue"
        return Controle(nom, relation, FAUTE, f"valeur {quoi} non finie (NaN ou infini) en un point du domaine du modèle")
    echelle = float(np.abs(a).max())
    if echelle < 1e-12:
        if float(np.abs(o).max()) < 1e-9:
            return Controle(nom, relation, TENU, "0 = 0 aux points d'essai")
        return Controle(nom, relation, FAUTE, f"0 attendu, jusqu'à {np.abs(o).max():.4g} obtenu")
    if float(np.abs(o - a).max()) <= tolerance * echelle:
        return Controle(nom, relation, TENU)
    utiles = np.abs(a) > 1e-3 * echelle
    rapports = o[utiles] / a[utiles]
    mediane = float(np.median(rapports))
    if float(np.abs(rapports - mediane).max()) <= 0.02 * max(abs(mediane), 0.02):
        pourquoi = _explication(mediane, cas or {})
        return Controle(nom, relation, FAUTE, f"obtenu = {mediane:.4g} × attendu" + (f" : {pourquoi}" if pourquoi else ""))
    i = int(np.argmax(np.abs(o - a)))
    return Controle(nom, relation, FAUTE, f"écart sans rapport constant ; au pire {o.flat[i]:.5g} obtenu, {a.flat[i]:.5g} attendu")


SIGNE = "signe inversé"
CAS_EFFORT = {-1.0: SIGNE, 0.0: "effort nul"}
CAS_TRANSPORT = {-1.0: "signe inversé : axe compté dans l'autre sens, ou effort de signe contraire",
                 0.0: "les moments ne sont pas transportés au CDG", 1e-3: "position lue en mm au lieu de m",
                 1e3: "position lue en m au lieu de mm"}
CAS_AMORTISSEMENT = {-1.0: SIGNE, 0.0: "cette rotation n'entre pas dans le total", 2.0: "vitesse réduite par L/V au lieu de L/2V",
                     0.5: "vitesse réduite deux fois trop petite", 57.29578: "vitesse angulaire prise en deg/s sans passer en rad/s",
                     114.59156: "deg/s au lieu de rad/s, et L/V au lieu de L/2V", 1 / 57.29578: "vitesse angulaire convertie deux fois"}


def _points(aero: Aero, machs: Sequence[float], base: dict[str, Any]) -> pd.DataFrame:
    """Des points où rien n'est nul, à deux altitudes : toute erreur de signe s'y voit."""
    lignes = [{**base, "mach": m, "altitude": z, "alpha": a, "beta": b, "dm": dm, "dn": dn}
              for m in machs for z, a, b, dm, dn in ((0.0, 4.0, 2.0, 3.0, -2.0), (4000.0, -5.0, 3.0, -4.0, 4.0),
                                                     (2000.0, 6.0, -2.5, 2.0, 3.0))]
    return pd.DataFrame([aero.neutre(**ligne) for ligne in lignes])


def verifier(aero: Aero, machs: Sequence[float], base: dict[str, Any], *, tolerance: float = TOLERANCE) -> list[Controle]:
    """Les contrôles de la forme standard. ``base`` : CDG et propulsion d'une configuration (noms courts).

    ``tolerance`` : écart relatif admis sur les relations exactes (``--tolerance``) — à n'élargir
    qu'après avoir compris l'écart : un rapport constant désigne une constante (``sref``,
    ``lref``, atmosphère), pas un arrondi.
    """
    comparer = partial(_comparer, tolerance=tolerance)

    points = _points(aero, machs, base)
    reperes = [points]

    def variante(**ecarts: float) -> None:
        d = points.copy()
        for nom, e in ecarts.items():
            d[nom] = d[nom] + e
        reperes.append(d)

    for axe in ("xcdg", "ycdg", "zcdg"):
        variante(**{axe: DELTA})
    for angle in ("alpha", "beta", "dm", "dn"):
        variante(**{angle: 1.0})
    rotations = ("p", "q", "r", "alpha_point", "beta_point")
    for rotation in rotations:
        variante(**{rotation: 20.0})
    n = len(points)
    tout = pd.concat(reperes, ignore_index=True)
    s = aero.calculer(tout)
    for c in ("CA_tot", "CN_tot", "CY_tot", "Cl_tot", "Cm_tot", "Cn_tot", "Fx", "Fy", "Fz", "Mx", "My", "Mz"):
        if c not in s:
            s[c] = np.nan
    blocs = [s.iloc[i * n:(i + 1) * n].reset_index(drop=True) for i in range(len(reperes))]
    dedans = np.logical_and.reduce([b["dans_domaine"].to_numpy() for b in blocs])
    if not dedans.any():
        numeros = ", ".join(str(n) for n in sorted({int(i) for i in s["idomai"]}))
        raise ErreurModele(f"contrôle du contrat : hors domaine à tous les points d'essai (iDomai rendu : {numeros}) "
                           f"(Mach {', '.join(f'{m:g}' for m in machs)}, |alpha| ≤ 6, |beta| ≤ 3, |DM|, |DN| ≤ 4) — "
                           "revoir etude.mach, ou dire ce que valent vos iDomai : modele.domaines {0: subsonique, …} "
                           "fait de 0 un domaine comme un autre, modele.hors_domaine donne les numéros hors domaine")
    blocs = [b[dedans].reset_index(drop=True) for b in blocs]
    ref, dx, dy, dz, *inclines = blocs
    inclines, tournes = inclines[:4], inclines[4:]
    controles = []

    # -- une ligne = un point : l'ordre, et pas d'effet d'un point sur l'autre
    melange = np.random.default_rng(0).permutation(len(tout))
    autre = aero.calculer(tout.iloc[melange].reset_index(drop=True))
    colonnes = ["CA", "CN", "CY", "Cl", "Cm", "Cn"]
    ecart = np.nan_to_num(np.abs(autre[colonnes].to_numpy() - s[colonnes].to_numpy()[melange]))
    controles.append(Controle(
        "Une ligne, un point", "mêmes points dans un autre ordre → mêmes résultats", TENU if ecart.max() <= 1e-9 else FAUTE,
        "" if ecart.max() <= 1e-9 else f"écart {ecart.max():.3g} : lignes triées en sortie, ou état gardé d'un point au suivant"))

    # -- statique et total
    for c in colonnes:
        controles.append(comparer(f"{c}_tot sans rotation", f"{c}_tot = {c} quand P = Q = R = 0 et dérivées nulles",
                                   ref[f"{c}_tot"], ref[c], {-1.0: SIGNE}))

    # -- efforts
    qs = ref["pdyn"] * aero.s_ref
    for effort, signe, c in (("Fx", -1.0, "CA"), ("Fy", 1.0, "CY"), ("Fz", -1.0, "CN")):
        controles.append(comparer(effort, f"{effort} = {'−' if signe < 0 else ''}q·S·{c}_tot (S = sref)", ref[effort],
                                   signe * qs * ref[f"{c}_tot"], CAS_EFFORT))
    for moment, c in (("Mx", "Cl"), ("My", "Cm"), ("Mz", "Cn")):
        controles.append(comparer(moment, f"{moment} = q·S·L·{c}_tot (L = lref)", ref[moment],
                                   qs * aero.l_ref * ref[f"{c}_tot"], CAS_EFFORT))

    # -- transport : avancer le CDG de δ
    k = DELTA / aero.l_ref
    for axe, bloc, effets in (("xcdg", dx, (("Cm", -k, "CN"), ("Cn", -k, "CY"))),
                              ("ycdg", dy, (("Cl", k, "CN"), ("Cn", -k, "CA"))),
                              ("zcdg", dz, (("Cm", k, "CA"), ("Cl", k, "CY")))):
        for moment, facteur, effort in effets:
            plus_ou_moins = "−" if facteur < 0 else "+"
            controles.append(comparer(f"{moment} au CDG, {axe}", f"{axe} + δ → Δ{moment} = {plus_ou_moins}(δ/L)·{effort}",
                                       bloc[moment] - ref[moment], facteur * ref[effort], CAS_TRANSPORT))
        controles.append(comparer(f"Forces, {axe}", f"CA, CN, CY ne dépendent pas de {axe}",
                                   bloc[["CA", "CN", "CY"]].to_numpy() - ref[["CA", "CN", "CY"]].to_numpy() + 1.0,
                                   np.ones((len(ref), 3))))

    # -- amortissement : 20 deg/s sur une rotation à la fois
    reduite = np.radians(20.0) * aero.l_ref / (2.0 * ref["vitesse"])
    # les cinq amortissements (Clp, CYr, Cmq, CNq, Cnr) et les deux temporels (Cmap, Cnbp)
    for rotation, bloc, derivees in zip(rotations, tournes, ((("Cl", "Clp"),), (("Cm", "Cmq"), ("CN", "CNq")),
                                                          (("Cn", "Cnr"), ("CY", "CYr")), (("Cm", "Cmap"),), (("Cn", "Cnbp"),))):
        for moment, derivee in derivees:
            if np.isnan(bloc[derivee]).all():
                controles.append(Controle(derivee, f"{derivee} en sortie", A_REGARDER, "non vérifiable : colonne absente"))
                continue
            controles.append(comparer(derivee, f"Δ{moment}_tot = {derivee}·{NOMS[rotation]}·L/(2V), en rad",
                                       bloc[f"{moment}_tot"] - ref[f"{moment}_tot"], bloc[derivee] * reduite, CAS_AMORTISSEMENT))

    # -- signes attendus d'une fusée : indicatifs
    a = ref["alpha"] - ref["alpha"].mean()
    b = ref["beta"] - ref["beta"].mean()
    for nom, valeur, positif, sens in (
            ("CA > 0", float(ref["CA"].min()), True, "CA positif vers l'arrière"),
            ("CNα > 0", float((ref["CN"] * a).sum()), True, "CN positif vers le haut quand alpha > 0"),
            ("CYβ < 0", float((ref["CY"] * b).sum()), False, "CY positif à droite, beta > 0 : vent venant de la droite"),
            ("Clp < 0", float(ref["Clp"].max()), False, "le roulis s'amortit"),
            ("Cmq < 0", float(ref["Cmq"].max()), False, "le tangage s'amortit"),
            ("Cnr < 0", float(ref["Cnr"].max()), False, "le lacet s'amortit")):
        bon = valeur > 0.0 if positif else valeur < 0.0
        controles.append(Controle(f"Signe : {nom}", sens, TENU if bon else A_REGARDER,
                                  "" if bon else ("nul" if valeur == 0.0 else "signe contraire à une fusée usuelle : convention ?")))

    # -- où s'appliquent les efforts : aucune relation ne dit si c'est juste, l'utilisateur si
    for nom, bloc, moment, effort in (("Foyer en tangage (alpha)", inclines[0], "Cm", "CN"), ("Foyer en lacet (beta)", inclines[1], "Cn", "CY"),
                                      ("Gouvernes en tangage (DM)", inclines[2], "Cm", "CN"), ("Gouvernes en lacet (DN)", inclines[3], "Cn", "CY")):
        relation = f"x = xcdg + L·Δ{moment}/Δ{effort} : est-ce sur la fusée, au bon endroit ?"
        force, cabre = bloc[effort] - ref[effort], bloc[moment] - ref[moment]
        if float(force.abs().min()) < 1e-9:
            controles.append(Controle(nom, relation, TENU, f"{effort} n'en dépend pas : sans objet"))
            continue
        x = ref["xcdg"] + aero.l_ref * cabre / force
        bornes = sorted({f"{x.min():.2f}", f"{x.max():.2f}"}, key=float)
        ou = f"x = {' à '.join(bornes)} m du nez".replace(".", ",").replace("-", "−")
        controles.append(Controle(nom, relation, TENU if float(x.max()) <= 0.0 else A_REGARDER,
                                  ou + ("" if float(x.max()) <= 0.0 else " : devant le nez — signe du moment ?")))
    return controles


def fautes(controles: Sequence[Controle]) -> list[Controle]:
    return [c for c in controles if c.etat == FAUTE]
