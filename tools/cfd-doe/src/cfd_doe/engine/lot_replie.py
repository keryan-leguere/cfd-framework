"""Le lot de trajectoires ramené dans les sous-domaines de la partie 1 (jalon P4).

Chaque instant est exprimé dans le repère de travail de l'étude (cartésien ou polaire), puis
replié par les symétries de l'engin sur son représentant — le même calcul CFD, au signe de
quelques coefficients près. Le domaine se construit ensuite sur le lot replié : deux instants
symétriques l'un de l'autre visitent la même cellule, et le compte des nœuds tient compte du
groupe de symétrie sans rien supposer de la trajectoire.

Trois sortes de grandeurs donnent les axes de la grille :

* ``mach`` et les **variables** du repère de travail (α, β… ou αt, φa…) : lues sur le lot,
  repliées ;
* les autres axes de ``grille`` (altitude…) : lus sur le lot, invariants par symétrie, ils
  deviennent des paramètres de la partie 2 ;
* les **paramètres croisés** (``parametres`` : NPR…) : ils ne viennent pas de la trajectoire.
  Tout instant peut être calculé à tous leurs niveaux ; ils ne comptent donc pas dans
  l'occupation et multiplient le domaine.

L'étude peut omettre les plages des variables actives : elles sont alors tirées du lot (le
plus grand |x| arrondi au pas de grille, symétrisé).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cfd_doe.core.intervalle import Intervalle
from cfd_doe.core.occupation import Grille
from cfd_doe.data.etude import ANGLE_MAX, Etude, charger_etude
from cfd_doe.data.format import formater_intervalle
from cfd_doe.data.lot import LotVol
from cfd_doe.data.remplissage import ErreurRemplissage, remplissage_depuis_dict
from cfd_doe.data.variables import VARIABLES, VARIABLES_CARTESIENNES, VARIABLES_POLAIRES
from cfd_doe.data.vol import AxeGrille, ErreurVol, Vol
from cfd_doe.engine.remplissage import Contexte, preparer
from cfd_doe.engine.repliement import replier_tableaux

__all__ = ["NOM_REMPLISSAGE", "LotReplie", "niveaux_axe", "replier_lot", "spec_remplissage"]

#: Fichier de remplissage écrit à côté du masque.
NOM_REMPLISSAGE = "REMPLISSAGE_VOL.yaml"
#: Décimales des niveaux générés par un pas (évite 2.5000000000000004).
DECIMALES = 9
_VARIABLES = frozenset(VARIABLES_CARTESIENNES) | frozenset(VARIABLES_POLAIRES)

Reels = NDArray[np.float64]


def niveaux_axe(axe: AxeGrille, valeurs: Reels) -> Reels:
    """Les niveaux donnés, ou les multiples du pas qui encadrent ``valeurs`` (ou ``de``/``a``)."""
    if axe.valeurs is not None:
        return np.asarray(axe.valeurs, dtype=float)
    assert axe.pas is not None
    pas = axe.pas
    if axe.de is not None and axe.a is not None:
        bas, haut = axe.de, axe.a
    else:
        bas = math.floor(float(valeurs.min()) / pas + 1e-9) * pas
        haut = math.ceil(float(valeurs.max()) / pas - 1e-9) * pas
    n = max(2, round((haut - bas) / pas) + 1)
    return np.asarray(np.round(bas + pas * np.arange(n), DECIMALES) + 0.0, dtype=float)


def spec_remplissage(axe: AxeGrille) -> Any:
    """La spécification de niveaux d'une variable, au format du fichier de remplissage."""
    if axe.valeurs is not None:
        return list(axe.valeurs)
    if axe.de is None:
        return {"pas": axe.pas}
    return [float(x) for x in niveaux_axe(axe, np.zeros(1))]


@dataclass(frozen=True, eq=False)
class LotReplie:
    """Le lot dans le repère de travail, replié ; la grille et le contexte de la partie 2."""

    contexte: Contexte
    etude: Etude
    lot: LotVol  # instants repliés (variables du repère remplacées par leur représentant)
    hors_etude: LotVol | None  # instants qu'aucune image ne place dans les sous-domaines
    grille: Grille  # mach, axes lus sur le lot, variables libres du repère de travail
    observes: tuple[str, ...]  # axes lus sur le lot autres que mach et les variables
    croises: dict[str, tuple[float, ...]]  # paramètres croisés et leurs niveaux
    plages_du_lot: dict[str, Intervalle]  # plages de la partie 1 tirées du lot
    notes: tuple[str, ...]

    @property
    def n_croises(self) -> int:
        return int(np.prod([len(v) for v in self.croises.values()], dtype=np.int64))


#: Variable de l'étude → variable de grille de l'autre repère qui en porte le pas.
_HOMOLOGUES = {"DM": "DMB", "DN": "DNB", "alpha": "alphat", "beta": "alphat"}


def pas_de_grille(vol: Vol, nom: str) -> float | None:
    """Le pas de grille de ``nom``, ou de son homologue polaire (δm → δmB…).

    Sans lui, une plage tirée du lot en repère engin (δm, δn) serait arrondie au degré, et la
    grille polaire, multiple de son propre pas, s'arrêterait avant le bord du lot.
    """
    for cible in (nom, _HOMOLOGUES.get(nom)):
        for a in vol.grille:
            if a.nom == cible and a.pas is not None:
                return a.pas
    return None


def _completer_plages(etude: Etude, vol: Vol, lot: LotVol) -> tuple[Etude, dict[str, Intervalle]]:
    """Plages des variables actives que l'étude ne donne pas : tirées du lot, symétrisées."""
    tirees: dict[str, Intervalle] = {}
    for v in etude.trajectoire.actives:
        if v in etude.plages:
            continue
        if v not in lot.valeurs:
            raise ErreurVol(
                f"etude : pas de plage pour {v} (active en {etude.trajectoire.nom}), "
                f"et le lot ne fournit pas {v} pour la déduire"
            )
        m = float(np.max(np.abs(lot[v]))) if lot.n_instants else 0.0
        if (
            v in ("DM", "DN")
            and etude.limite_braquage == "disque"
            and {"DM", "DN"} <= set(lot.valeurs)
        ):
            # le disque des braquages a pour rayon la plage de δm (et de δn) : il doit
            # contenir tout le lot, pas seulement ses extrêmes axe par axe
            m = float(np.max(np.hypot(lot["DM"], lot["DN"]))) if lot.n_instants else 0.0
        pas = pas_de_grille(vol, v) or 1.0
        m = max(pas, math.ceil(m / pas - 1e-9) * pas)
        if v in ("alpha", "beta"):
            m = min(m, ANGLE_MAX - 1.0)
        tirees[v] = Intervalle.ferme(-m, m)
    if not tirees:
        return etude, {}
    return etude.avec(plages={**etude.plages, **tirees}), tirees


def _remplissage(
    vol: Vol, etude: Etude, mach: Reels, observes: Mapping[str, Reels]
) -> dict[str, Any]:
    parametres: dict[str, Any] = {
        nom: {"niveaux": [float(x) for x in niv]} for nom, niv in observes.items()
    }
    for nom, niv in vol.parametres.items():
        parametres[nom] = {"niveaux": list(niv)}
    return {
        "nom": vol.nom or etude.nom,
        "mach": [float(x) for x in mach],
        "parametres": parametres,
        "niveaux": {a.nom: spec_remplissage(a) for a in vol.grille if a.nom in _VARIABLES},
        "plans": dict(vol.plans) or {"masque": {"type": "factoriel"}},
    }


def _repere_de_travail(c: Contexte, lot: LotVol, notes: list[str]) -> dict[str, Reels]:
    """Chaque variable du repère de travail, à chaque instant (les fixées à leur référence)."""
    polaire = c.reduction.repere == "polaire"
    n = lot.n_instants
    valeurs: dict[str, Reels] = {}
    if polaire and ("DMB" in c.libres or "DNB" in c.libres):
        for v in ("DM", "DN"):
            if v not in lot.valeurs:
                raise ErreurVol(f"repère polaire : {v} absent du lot, δmB et δnB incalculables")
        phi = np.radians(lot["phia"])
        cos, sin = np.cos(phi), np.sin(phi)
        valeurs["DMB"] = cos * lot["DM"] - sin * lot["DN"]
        valeurs["DNB"] = sin * lot["DM"] + cos * lot["DN"]
    for v in c.variables:
        if v in c.libres:
            if v not in valeurs:
                if v not in lot.valeurs:
                    raise ErreurVol(f"{v} est libre dans l'étude mais absent du lot")
                valeurs[v] = np.asarray(lot[v], dtype=float)
        else:
            valeurs[v] = np.full(n, c.reference[v])
    for v in VARIABLES:
        if v not in c.libres and v in lot.valeurs and v in c.variables:
            ecart = float(np.max(np.abs(lot[v] - c.reference[v]))) if n else 0.0
            if ecart > 0.5:
                notes.append(
                    f"{v} varie dans le lot (jusqu'à {ecart:.1f}°) mais l'étude le fixe à "
                    f"{c.reference[v]:g} : ignoré"
                )
    return valeurs


def replier_lot(vol: Vol, lot: LotVol) -> LotReplie:
    """Partie 1 sur l'étude, partie 2 préparée sur la grille, lot replié."""
    assert vol.etude is not None
    notes: list[str] = []
    etude, tirees = _completer_plages(charger_etude(vol.etude), vol, lot)
    if tirees:
        notes.append(
            "plages de la partie 1 tirées du lot : "
            + ", ".join(f"{v} {formater_intervalle(i)}" for v, i in tirees.items())
        )
    noms = [a.nom for a in vol.grille]
    if "mach" not in noms:
        raise ErreurVol("grille : mach est obligatoire avec une étude (les plans se font par Mach)")
    axe_mach = next(a for a in vol.grille if a.nom == "mach")
    mach = niveaux_axe(axe_mach, lot["mach"])
    observes: dict[str, Reels] = {}
    for a in vol.grille:
        if a.nom == "mach" or a.nom in _VARIABLES:
            continue
        if a.nom not in lot.valeurs:
            raise ErreurVol(
                f"grille : {a.nom} n'est ni une variable de l'étude ni une grandeur du lot"
            )
        observes[a.nom] = niveaux_axe(a, lot[a.nom])
    try:
        remplissage = remplissage_depuis_dict(
            _remplissage(vol, etude, mach, observes), vol.base / NOM_REMPLISSAGE, etude=etude
        )
    except ErreurRemplissage as exc:
        raise ErreurVol(f"grille → partie 2 : {exc}") from None
    c = preparer(remplissage)
    notes += c.notes

    valeurs = _repere_de_travail(c, lot, notes)
    rep, ok = replier_tableaux(c, valeurs)
    replie = {k: np.asarray(v, dtype=float) for k, v in lot.valeurs.items()}
    for v in c.libres:
        replie[v] = rep[v]
    complet = LotVol(
        valeurs=replie,
        tir=lot.tir,
        noms_tirs=lot.noms_tirs,
        phase=lot.phase,
        noms_phases=lot.noms_phases,
        roles_autres=lot.roles_autres,
        remarques=lot.remarques,
        source=lot.source,
        scenarios=lot.scenarios,
    )
    hors = None
    if not ok.all():
        hors = _restreindre(complet, ~ok)
        notes.append(
            f"{int((~ok).sum())} instant(s) hors de l'étude : aucune image dans les "
            "sous-domaines (plages ou contraintes de la partie 1)"
        )
    axes = ("mach", *observes, *c.libres)
    niveaux = (mach, *observes.values(), *(np.asarray(c.niveaux[v], dtype=float) for v in c.libres))
    return LotReplie(
        contexte=c,
        etude=etude,
        lot=_restreindre(complet, ok) if hors is not None else complet,
        hors_etude=hors,
        grille=Grille(axes, tuple(niveaux)),
        observes=tuple(observes),
        croises=dict(vol.parametres),
        plages_du_lot=tirees,
        notes=tuple(dict.fromkeys(notes)),
    )


def _restreindre(lot: LotVol, garde: NDArray[np.bool_]) -> LotVol:
    """Les instants retenus, tirs gardés tels quels (même numérotation)."""
    return LotVol(
        valeurs={k: v[garde] for k, v in lot.valeurs.items()},
        tir=lot.tir[garde],
        noms_tirs=lot.noms_tirs,
        phase=None if lot.phase is None else lot.phase[garde],
        noms_phases=lot.noms_phases,
        roles_autres=lot.roles_autres,
        remarques=lot.remarques,
        source=lot.source,
        scenarios=lot.scenarios,
    )


def chemin_relatif(cible: Path, depuis: Path) -> str:
    """Chemin de ``cible`` vu du dossier ``depuis`` (absolu si aucun chemin commun)."""
    import os

    try:
        return os.path.relpath(cible, depuis)
    except ValueError:
        return str(cible)
