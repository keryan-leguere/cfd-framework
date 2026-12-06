"""Partie 3 : le domaine à calculer quand on connaît les trajectoires (``00_DOC/03`` §3–4).

Chaque instant du lot tombe dans une cellule de la grille de la future table ; le domaine est
l'ensemble des sommets des cellules visitées, élargi d'une marge par axe. Le rapport le compare
aux descriptions plus grossières (pavé global de la partie 1, pavés par bande de Mach de
cfd-traj) et aux régions de plus haute densité (HDR, pondérées par le temps ou par q̄·dt),
puis mesure la couverture de tirs non vus.

Pas encore de symétrie ici (jalon P4) : les nœuds sont comptés dans le domaine complet.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cfd_doe.core.occupation import (
    Grille,
    Occupation,
    dilater,
    hdr,
    noeuds_par_bandes,
    occuper,
    sommets,
)
from cfd_doe.data.format import nombre_csv
from cfd_doe.data.lot import LotVol
from cfd_doe.data.vol import AxeGrille, ErreurVol, Vol
from cfd_doe.engine.couverture import (
    Couverture,
    PointCouverture,
    couvrir,
    hors_domaine,
    points_du_lot,
    validation_croisee,
)

__all__ = [
    "DomaineVol",
    "LigneComparaison",
    "construire_domaine",
    "ecrire_domaine",
    "poids_du_lot",
    "resoudre_grille",
]

Entiers = NDArray[np.int64]
#: Décimales des niveaux générés par un pas (évite 2.5000000000000004).
DECIMALES = 9


def _niveaux(axe: AxeGrille, valeurs: NDArray[np.float64]) -> NDArray[np.float64]:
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
    return np.round(bas + pas * np.arange(n), DECIMALES)


def resoudre_grille(vol: Vol, lot: LotVol) -> Grille:
    """Les niveaux de chaque axe, ceux donnés ou ceux d'un pas qui encadrent le lot."""
    absents = [a.nom for a in vol.grille if a.nom not in lot.valeurs]
    if absents:
        raise ErreurVol(
            f"grille : axe(s) {', '.join(absents)} absent(s) du lot ; grandeurs du lot : "
            f"{', '.join(sorted(lot.valeurs))}"
        )
    return Grille(vol.axes, tuple(_niveaux(a, lot[a.nom]) for a in vol.grille))


def poids_du_lot(lot: LotVol) -> dict[str, NDArray[np.float64]]:
    """Les trois pondérations d'un instant : temps, impulsion aérodynamique, uniforme."""
    return {
        "temps": lot["dt"],
        "impulsion": lot["qbar"] * lot["dt"],
        "uniforme": np.ones(lot.n_instants),
    }


@dataclass(frozen=True)
class LigneComparaison:
    """Une description du domaine et ce qu'elle coûte en nœuds de table."""

    methode: str
    noeuds: int
    part_pave: float
    note: str = ""


@dataclass(frozen=True, eq=False)
class DomaineVol:
    """Le domaine construit sur un lot, et de quoi le juger."""

    vol: Vol
    lot: LotVol
    grille: Grille
    occupation: Occupation
    cellules: Entiers  # cellules retenues (visitées + marge)
    noeuds: Entiers  # leurs sommets : le domaine à calculer
    comparaison: tuple[LigneComparaison, ...]
    couverture_lot: Couverture  # le lot lui-même (100 % hors points hors grille)
    generalisation: tuple[PointCouverture, ...]
    couverture_test: Couverture | None
    lot_test: LotVol | None

    @property
    def marges_index(self) -> dict[int, int]:
        return {self.grille.index(a): m for a, m in self.vol.marge.items()}


def construire_domaine(vol: Vol, lot: LotVol, *, avec_validation: bool = True) -> DomaineVol:
    """Grille, occupation, marge, comparaison des descriptions, couverture."""
    grille = resoudre_grille(vol, lot)
    points = points_du_lot(lot, grille)
    poids = poids_du_lot(lot)
    occ = occuper(grille, points, poids)
    marges = {grille.index(a): m for a, m in vol.marge.items()}
    cellules = dilater(occ.cellules, grille, marges, diagonales=vol.diagonales)
    noeuds = sommets(cellules)

    pave = grille.n_noeuds

    def ligne(methode: str, n: int, note: str = "") -> LigneComparaison:
        return LigneComparaison(methode, n, n / pave, note)

    lignes = [ligne("pavé global (partie 1)", pave, "toute la grille")]
    if vol.bandes_axe is not None:
        n = noeuds_par_bandes(grille, points, grille.index(vol.bandes_axe), vol.bandes_bornes)
        lignes.append(
            ligne(
                f"pavés par bande de {vol.bandes_axe}",
                n,
                f"{len(vol.bandes_bornes) - 1} bandes (méthode cfd-traj)",
            )
        )
    visites = sommets(occ.cellules)
    lignes.append(ligne("cellules visitées", len(visites), f"{len(occ.cellules)} cellules"))
    if marges and any(marges.values()):
        quoi = ", ".join(f"{a} ±{m}" for a, m in vol.marge.items() if m)
        lignes.append(
            ligne(
                "cellules visitées + marge",
                len(noeuds),
                f"{quoi}{', diagonales' if vol.diagonales else ''}",
            )
        )
    for f in vol.hdr:
        garde = hdr(occ.poids[vol.poids], f)
        lignes.append(
            ligne(
                f"{_pc(f)} du poids « {vol.poids} »",
                len(sommets(occ.cellules[garde])),
                f"{len(garde)} cellules (HDR)",
            )
        )

    generalisation: list[PointCouverture] = []
    test_c: Couverture | None = None
    test_lot: LotVol | None = None
    if avec_validation:
        generalisation, test_c, test_lot = validation_croisee(
            lot, grille, marges, vol.diagonales, vol.validation
        )
    return DomaineVol(
        vol=vol,
        lot=lot,
        grille=grille,
        occupation=occ,
        cellules=cellules,
        noeuds=noeuds,
        comparaison=tuple(lignes),
        couverture_lot=couvrir(lot, grille, noeuds),
        generalisation=tuple(generalisation),
        couverture_test=test_c,
        lot_test=test_lot,
    )


def _pc(f: float) -> str:
    return f"{100 * f:g} %".replace(".", ",")


def _ecrire(chemin: Path, entete: Sequence[str], lignes: Sequence[Sequence[object]]) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(entete)
        w.writerows(lignes)


def _valeur(x: object) -> object:
    return nombre_csv(float(x)) if isinstance(x, (float, np.floating)) else x


def ecrire_domaine(d: DomaineVol, dossier: str | Path) -> list[tuple[Path, str]]:
    """Les tableaux du domaine, séparés par des tabulations ; renvoie (fichier, description)."""
    dossier = Path(dossier)
    g = d.grille
    ecrits: list[tuple[Path, str]] = []

    chemin = dossier / "noeuds.csv"
    coords = g.coordonnees(d.noeuds)
    _ecrire(chemin, g.axes, [[nombre_csv(x) for x in ligne] for ligne in coords])
    ecrits.append((chemin, f"{len(d.noeuds)} nœuds à calculer (sommets des cellules + marge)"))

    chemin = dossier / "cellules.csv"
    occ = d.occupation
    instants = np.bincount(occ.inverse, minlength=len(occ.cellules))
    bas = g.coordonnees(occ.cellules)
    lignes = [
        [
            *(nombre_csv(x) for x in bas[i]),
            int(instants[i]),
            nombre_csv(occ.poids["temps"][i]),
            nombre_csv(occ.poids["impulsion"][i]),
        ]
        for i in range(len(occ.cellules))
    ]
    _ecrire(
        chemin, [*(f"{a}_bas" for a in g.axes), "instants", "temps_s", "impulsion_Pa_s"], lignes
    )
    ecrits.append((chemin, f"{len(occ.cellules)} cellules visitées et leurs poids"))

    chemin = dossier / "comparaison.csv"
    _ecrire(
        chemin,
        ["methode", "noeuds", "part_pave", "note"],
        [[c.methode, c.noeuds, nombre_csv(c.part_pave), c.note] for c in d.comparaison],
    )
    ecrits.append((chemin, "nœuds de chaque description du domaine"))

    if d.generalisation:
        chemin = dossier / "couverture.csv"
        _ecrire(
            chemin,
            [
                "tirs_appris",
                "tirs_test",
                "noeuds",
                "instants",
                "instants_min",
                "temps",
                "impulsion",
            ],
            [
                [
                    p.n_appris,
                    p.n_test,
                    nombre_csv(p.noeuds),
                    nombre_csv(p.instants),
                    nombre_csv(p.instants_min),
                    nombre_csv(p.temps),
                    nombre_csv(p.impulsion),
                ]
                for p in d.generalisation
            ],
        )
        ecrits.append((chemin, "couverture de tirs tenus à l'écart"))

    manques = hors_domaine(d.lot, g, d.couverture_lot.couvert)
    if d.couverture_test is not None and d.lot_test is not None:
        manques_test = hors_domaine(d.lot_test, g, d.couverture_test.couvert)
        for m in manques_test:
            m["source"] = "tir tenu à l'écart"
        manques += manques_test
    if manques:
        chemin = dossier / "hors_domaine.csv"
        entete = list(dict.fromkeys(k for m in manques for k in m))
        _ecrire(chemin, entete, [[_valeur(m.get(k, "")) for k in entete] for m in manques])
        ecrits.append((chemin, f"{len(manques)} instants non couverts, nommés"))
    return ecrits
