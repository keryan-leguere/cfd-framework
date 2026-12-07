"""Partie 3 : le domaine à calculer quand on connaît les trajectoires (``00_DOC/03`` §3–4).

Chaque instant du lot tombe dans une cellule de la grille de la future table ; le domaine est
l'ensemble des sommets des cellules visitées, élargi d'une marge par axe. Le rapport le compare
aux descriptions plus grossières (pavé global de la partie 1, pavés par bande de Mach)
et aux régions de plus haute densité (HDR, pondérées par le temps ou par q̄·dt),
puis mesure la couverture de tirs non vus.

Avec une étude (``etude:`` dans ``VOL.yaml``), le lot est d'abord replié dans les sous-domaines
de la partie 1 (:mod:`cfd_doe.engine.lot_replie`) et les sommets retenus deviennent le
**masque** de la partie 2 (``masque.csv`` + ``REMPLISSAGE_VOL.yaml`` prêt à ``cfd-doe remplir``).
Sans étude, les nœuds sont comptés dans le domaine complet, sans symétrie.

Les paramètres croisés (``parametres`` : NPR…) ne viennent pas de la trajectoire : chaque nœud
de vol est calculé à chacun de leurs niveaux. Tous les comptes de nœuds les incluent.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np
import yaml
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
from cfd_doe.data.vol import ErreurVol, Vol
from cfd_doe.engine.cout import LigneCout, libelle_maillage, stabilisateurs, tableau_cout
from cfd_doe.engine.couverture import (
    ChoixMarge,
    Couverture,
    LigneScenario,
    PointCouverture,
    comparer_marges,
    couverture_par_scenario,
    couvrir,
    hors_domaine,
    points_du_lot,
    validation_croisee,
)
from cfd_doe.engine.lot_replie import (
    NOM_REMPLISSAGE,
    LotReplie,
    chemin_relatif,
    niveaux_axe,
    pas_de_grille,
    replier_lot,
)
from cfd_doe.engine.repliement import calcule, dans_sous_domaine, replier_tableaux

__all__ = [
    "DomaineVol",
    "LigneComparaison",
    "construire_domaine",
    "ecrire_domaine",
    "instants_hors_domaine",
    "poids_du_lot",
    "resoudre_grille",
]

Entiers = NDArray[np.int64]
#: Au-delà, les nœuds de la grille complète ne sont pas énumérés pour compter les sous-domaines.
NOEUDS_ENUMERABLES = 20_000_000


def resoudre_grille(vol: Vol, lot: LotVol) -> Grille:
    """Les niveaux de chaque axe, ceux donnés ou ceux d'un pas qui encadrent le lot."""
    absents = [a.nom for a in vol.grille if a.nom not in lot.valeurs]
    if absents:
        raise ErreurVol(
            f"grille : axe(s) {', '.join(absents)} absent(s) du lot ; grandeurs du lot : "
            f"{', '.join(sorted(lot.valeurs))}"
        )
    return Grille(vol.axes, tuple(niveaux_axe(a, lot[a.nom]) for a in vol.grille))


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
    #: Avec une étude : le lot replié, le contexte de la partie 2, la grille de référence.
    repli: LotReplie | None = None
    #: Nœuds du masque (repliés, paramètres croisés compris), par colonne du DOE.
    masque: dict[str, NDArray[np.float64]] | None = None
    #: Sous-domaine de chaque nœud du masque.
    masque_sous_domaine: NDArray[np.int64] | None = None
    notes: tuple[str, ...] = ()
    #: Le lot tel que lu, avant repli (``None`` sans étude : c'est ``lot``).
    brut: LotVol | None = None
    #: Niveau de fidélité (le plus étroit) de chaque nœud du masque, ou de ``noeuds`` sans étude.
    niveau: NDArray[np.str_] | None = None
    #: Taille du stabilisateur de chaque nœud du masque (1 : maillage complet, 2 : demi…).
    stabilisateur: NDArray[np.int64] | None = None
    #: Coût du masque par niveau, en équivalents configuration complète.
    cout: tuple[LigneCout, ...] = ()
    #: Marges candidates comparées sur la couverture de tirs non vus.
    marges: tuple[ChoixMarge, ...] = ()
    #: Chaque scénario tenu à l'écart (s'il y en a au moins deux).
    scenarios: tuple[LigneScenario, ...] = ()

    @property
    def lot_brut(self) -> LotVol:
        """Le lot tel que lu (avant repli)."""
        return self.lot if self.brut is None else self.brut

    @property
    def n_croises(self) -> int:
        return int(np.prod([len(v) for v in self.vol.parametres.values()], dtype=np.int64))

    @property
    def marges_index(self) -> dict[int, int]:
        return {self.grille.index(a): m for a, m in self.vol.marge.items()}


def construire_domaine(vol: Vol, lot: LotVol, *, avec_validation: bool = True) -> DomaineVol:
    """Grille, occupation, marge, comparaison des descriptions, couverture (et repli, masque)."""
    brut = lot
    repli: LotReplie | None = None
    notes: list[str] = []
    if vol.etude is not None:
        repli = replier_lot(vol, lot)
        lot, grille = repli.lot, repli.grille
        notes += repli.notes
        absentes = [a for a in vol.marge if a not in grille.axes]
        if absentes:
            raise ErreurVol(
                f"marge : {', '.join(absentes)} n'est pas un axe de la grille de travail "
                f"({', '.join(grille.axes)})"
            )
        if vol.bandes_axe is not None and vol.bandes_axe not in grille.axes:
            raise ErreurVol(
                f"bandes.axe : {vol.bandes_axe} n'est pas un axe de la grille de travail"
            )
    else:
        grille = resoudre_grille(vol, lot)
    croise = int(np.prod([len(v) for v in vol.parametres.values()], dtype=np.int64))
    points = points_du_lot(lot, grille)
    poids = poids_du_lot(lot)
    occ = occuper(grille, points, poids)
    marges = {grille.index(a): m for a, m in vol.marge.items()}
    tout = dilater(occ.cellules, grille, marges, diagonales=vol.diagonales)
    ordre = [nom for nom, _ in vol.fidelite]
    par_niveau: dict[str, NDArray[np.int64]] = {}
    for nom, part in vol.fidelite:
        base = occ.cellules if part is None else occ.cellules[hdr(occ.poids[vol.poids], part)]
        par_niveau[nom] = dilater(base, grille, marges, diagonales=vol.diagonales)
    cellules = par_niveau[ordre[-1]] if ordre else tout
    noeuds = sommets(cellules)

    pave = grille.n_noeuds * croise

    def ligne(methode: str, n: int, note: str = "") -> LigneComparaison:
        return LigneComparaison(methode, n * croise, n * croise / pave, note)

    lignes = []
    if repli is not None:
        naif = _pave_cartesien(repli, vol)
        if naif is not None:
            lignes.append(ligne(PAVE_CARTESIEN, naif[0], naif[1]))
    lignes.append(LigneComparaison(PAVE_GRILLE, pave, 1.0, "toute la grille"))
    if repli is not None:
        n_sd = _noeuds_sous_domaines(repli)
        if n_sd is not None:
            lignes.append(
                ligne(
                    "sous-domaines de la partie 1",
                    n_sd,
                    f"{len(repli.contexte.sous_domaines)} sous-domaines, groupe d'ordre "
                    f"{repli.contexte.ordre_groupe}",
                )
            )
    if vol.bandes_axe is not None:
        n = noeuds_par_bandes(grille, points, grille.index(vol.bandes_axe), vol.bandes_bornes)
        lignes.append(
            ligne(
                f"pavés par bande de {vol.bandes_axe}",
                n,
                f"{len(vol.bandes_bornes) - 1} bandes, un pavé par bande",
            )
        )
    visites = sommets(occ.cellules)
    lignes.append(ligne("cellules visitées", len(visites), f"{len(occ.cellules)} cellules"))
    if marges and any(marges.values()):
        quoi = ", ".join(f"{a} ±{m}" for a, m in vol.marge.items() if m)
        lignes.append(
            ligne(
                "cellules visitées + marge",
                len(sommets(tout)),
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

    for nom, part in vol.fidelite:
        quoi = "cellules visitées" if part is None else f"{_pc(part)} du poids (HDR)"
        lignes.append(
            ligne(
                f"niveau « {nom} »",
                len(sommets(par_niveau[nom])),
                quoi + (" + marge" if marges and any(marges.values()) else ""),
            )
        )

    masque, sd_masque, niveau, stab = None, None, None, None
    cout: list[LigneCout] = []
    if repli is not None:
        masque, sd_masque, notes_masque = _masque(repli, grille.coordonnees(noeuds))
        notes += notes_masque
        lignes.append(
            ligne(
                "masque (sommets repliés)",
                len(sd_masque) // croise,
                "ce que cfd-doe remplir calculera",
            )
        )
        if ordre:
            colonnes = list(masque)
            cles = [_cles_lignes(masque, colonnes)]
            ensembles = {
                nom: set(
                    _cles_lignes(
                        _masque(repli, grille.coordonnees(sommets(par_niveau[nom])))[0], colonnes
                    )
                )
                for nom in ordre[:-1]
            }
            niveau = np.array(
                [next((n for n in ordre[:-1] if k in ensembles[n]), ordre[-1]) for k in cles[0]]
            )
        c = repli.contexte
        stab = stabilisateurs(c, {v: masque[v] for v in c.libres if v in masque})
        cout = tableau_cout(stab, niveau, ordre)
    elif ordre:
        ensembles_i = {
            nom: {tuple(x) for x in sommets(par_niveau[nom]).tolist()} for nom in ordre[:-1]
        }
        niveau = np.array(
            [
                next((n for n in ordre[:-1] if tuple(x) in ensembles_i[n]), ordre[-1])
                for x in noeuds.tolist()
            ]
        )

    choix_marges: list[ChoixMarge] = []

    generalisation: list[PointCouverture] = []
    test_c: Couverture | None = None
    test_lot: LotVol | None = None
    if avec_validation:
        generalisation, test_c, test_lot = validation_croisee(
            lot, grille, marges, vol.diagonales, vol.validation
        )
        choix_marges = comparer_marges(
            lot, grille, occ.cellules, vol.marge, vol.diagonales, vol.validation, croise
        )
    scenarios = couverture_par_scenario(lot, grille, marges, vol.diagonales, croise)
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
        repli=repli,
        masque=masque,
        masque_sous_domaine=sd_masque,
        notes=tuple(dict.fromkeys(notes)),
        brut=brut if repli is not None else None,
        niveau=niveau,
        stabilisateur=stab,
        cout=tuple(cout),
        marges=tuple(choix_marges),
        scenarios=tuple(scenarios),
    )


#: Libellés des deux premières lignes de la comparaison (la synthèse de l'E2E les cherche).
PAVE_CARTESIEN = "pavé cartésien, sans symétrie"
PAVE_GRILLE = "pavé global (grille complète)"

_SYMBOLES_CART = {"alpha": "α", "beta": "β", "DM": "δm", "DN": "δn", "DL": "δl"}


def _pave_cartesien(r: LotReplie, vol: Vol) -> tuple[int, str] | None:
    """Le factoriel complet « naïf » : (α, β, δm, δn, δl) sur les plages du lot, sans symétrie.

    C'est le point de départ d'un plan qui ignore tout : chaque variable active de l'étude sur
    toute sa plage (tirée du lot et symétrisée, ou donnée par l'étude), au pas de la grille
    (pas de αt pour α et β en polaire, de δmB pour δm…), croisée avec le Mach et les axes lus.
    ``None`` si une variable n'a pas de pas (niveaux donnés en liste).
    """
    n = 1
    morceaux = []
    for v in r.etude.trajectoire.actives:
        plage = r.etude.plages.get(v)
        pas = pas_de_grille(vol, v)
        if plage is None or pas is None:
            return None
        k = round((plage.haut - plage.bas) / pas) + 1
        n *= k
        morceaux.append(f"{_SYMBOLES_CART.get(v, v)} {k}")
    autres = int(np.prod(r.grille.forme_noeuds[: 1 + len(r.observes)], dtype=np.int64))
    return n * autres, "niveaux : " + " × ".join(morceaux) + ", × Mach et paramètres"


def _cles_lignes(
    table: Mapping[str, NDArray[np.float64]], colonnes: Sequence[str]
) -> list[tuple[float, ...]]:
    """Une clé arrondie par ligne d'une table de colonnes."""
    tab = np.stack([np.round(table[c], 9) + 0.0 for c in colonnes], axis=1)
    return [tuple(x) for x in tab.tolist()]


def _noeuds_sous_domaines(r: LotReplie) -> int | None:
    """Nœuds de la grille complète (Mach et axes lus compris) dans les sous-domaines."""
    c = r.contexte
    niveaux = [np.asarray(c.niveaux[v], dtype=float) for v in c.libres]
    n = int(np.prod([len(x) for x in niveaux], dtype=np.int64)) if niveaux else 1
    if n > NOEUDS_ENUMERABLES:
        return None
    autres = int(np.prod(r.grille.forme_noeuds[: 1 + len(r.observes)], dtype=np.int64))
    if not niveaux:
        return autres
    total = 0
    grilles = np.meshgrid(*niveaux, indexing="ij")
    plats = [g.ravel() for g in grilles]
    for debut in range(0, n, 1_000_000):
        valeurs = {v: plats[k][debut : debut + 1_000_000] for k, v in enumerate(c.libres)}
        m = len(next(iter(valeurs.values())))
        for v in c.variables:
            if v not in valeurs:
                valeurs[v] = np.full(m, c.reference[v])
        total += int(calcule(c, valeurs).sum())
    return total * autres


def _masque(
    r: LotReplie, coords: NDArray[np.float64]
) -> tuple[dict[str, NDArray[np.float64]], NDArray[np.int64], list[str]]:
    """Les sommets retenus, repliés à leur tour, croisés avec les paramètres croisés.

    Un sommet d'une cellule visitée peut sortir des sous-domaines (la cellule chevauche un plan
    de symétrie, le bord d'un secteur) : on calcule alors son image, qui est un nœud de la
    grille puisque ses niveaux sont symétriques. Un sommet sans image (hors du disque des
    braquages, hors des plages) est abandonné : les instants de sa cellule seront extrapolés
    sur ce bord, et c'est dit.
    """
    c, g = r.contexte, r.grille
    notes: list[str] = []
    n = len(coords)
    valeurs = {a: coords[:, k] for k, a in enumerate(g.axes)}
    variables = {v: valeurs.get(v, np.full(n, c.reference[v])) for v in c.variables}
    rep, ok = replier_tableaux(c, variables)
    if not ok.all():
        notes.append(
            f"{int((~ok).sum())} sommet(s) sans image dans les sous-domaines (contraintes, "
            "bords de plage) : abandonnés"
        )
    colonnes = ["mach", *r.observes, *c.libres]
    table = np.stack([rep[a] if a in rep else valeurs[a] for a in colonnes], axis=1)[ok]
    hors = _hors_grille(table, [g.niveaux[g.index(a)] for a in colonnes])
    if hors.any():
        # Sur l'axe αt = 0, le repli ramène φa à 0 en tournant les braquages : le nœud tombe
        # entre deux niveaux de δmB, δnB. La table s'y déduit par interpolation ; on retient
        # donc les nœuds de grille qui l'encadrent (eux-mêmes repliés).
        encadrants = _encadrer(table[hors], [g.niveaux[g.index(a)] for a in colonnes])
        valeurs_e = {a: encadrants[:, k] for k, a in enumerate(colonnes)}
        vars_e = {
            v: valeurs_e.get(v, np.full(len(encadrants), c.reference[v])) for v in c.variables
        }
        rep_e, ok_e = replier_tableaux(c, vars_e)
        tab_e = np.stack([rep_e[a] if a in rep_e else valeurs_e[a] for a in colonnes], axis=1)[ok_e]
        tab_e = tab_e[~_hors_grille(tab_e, [g.niveaux[g.index(a)] for a in colonnes])]
        notes.append(
            f"{int(hors.sum())} sommet(s) replié(s) entre les niveaux (axe αt = 0, où φa n'est "
            f"qu'une convention) : remplacés par les {len(np.unique(tab_e, axis=0))} nœuds qui "
            "les encadrent"
        )
        table = np.vstack([table[~hors], tab_e])
    table = np.unique(np.round(table, 9) + 0.0, axis=0)
    # sous-domaine de chaque nœud de vol
    vals = {a: table[:, k] for k, a in enumerate(colonnes) if a in c.variables}
    for v in c.variables:
        vals.setdefault(v, np.full(len(table), c.reference[v]))
    numero = np.zeros(len(table), dtype=np.int64)
    for sd in reversed(c.sous_domaines):
        numero[dans_sous_domaine(sd, vals)] = sd.numero
    # croisement avec les paramètres croisés
    croises = list(r.croises.items())
    combinaisons = list(product(*(niv for _, niv in croises))) or [()]
    lignes = np.repeat(table, len(combinaisons), axis=0)
    numeros = np.repeat(numero, len(combinaisons))
    masque: dict[str, NDArray[np.float64]] = {}
    noms = ["mach", *r.observes, *(nom for nom, _ in croises), *c.libres]
    for nom in noms:
        if nom in colonnes:
            masque[nom] = lignes[:, colonnes.index(nom)]
        else:
            k = [n_ for n_, _ in croises].index(nom)
            masque[nom] = np.tile(
                np.array([comb[k] for comb in combinaisons], dtype=float), len(table)
            )
    return masque, numeros, notes


def _hors_grille(
    table: NDArray[np.float64], niveaux: Sequence[NDArray[np.float64]]
) -> NDArray[np.bool_]:
    """Lignes dont une coordonnée n'est pas un niveau de sa colonne."""
    hors = np.zeros(len(table), dtype=bool)
    for k, niv in enumerate(niveaux):
        if len(table):
            proche = np.abs(table[:, k][:, None] - niv[None, :]).min(axis=1)
            hors |= proche > 1e-7
    return hors


def _encadrer(
    table: NDArray[np.float64], niveaux: Sequence[NDArray[np.float64]]
) -> NDArray[np.float64]:
    """Les nœuds de grille aux sommets de la cellule de chaque ligne (niveaux exacts gardés)."""
    lignes: list[tuple[float, ...]] = []
    for ligne in table:
        choix: list[tuple[float, ...]] = []
        for x, niv in zip(ligne, niveaux):
            i = int(np.argmin(np.abs(niv - x)))
            if abs(niv[i] - x) <= 1e-7:
                choix.append((float(niv[i]),))
            else:
                j = int(np.clip(np.searchsorted(niv, x) - 1, 0, len(niv) - 2))
                choix.append((float(niv[j]), float(niv[j + 1])))
        lignes += list(product(*choix))
    return np.unique(np.array(lignes, dtype=float), axis=0)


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

    if d.masque is not None and d.repli is not None and d.masque_sous_domaine is not None:
        chemin = dossier / "masque.csv"
        noms = list(d.masque)
        n = len(d.masque_sous_domaine)
        info = ["sous_domaine"]
        if d.niveau is not None:
            info.append("niveau")
        if d.stabilisateur is not None:
            info.append("maillage")
        _ecrire(
            chemin,
            [*noms, *info],
            [
                [
                    *(nombre_csv(d.masque[k][i]) for k in noms),
                    int(d.masque_sous_domaine[i]),
                    *([str(d.niveau[i])] if d.niveau is not None else []),
                    *(
                        [libelle_maillage(int(d.stabilisateur[i]))]
                        if d.stabilisateur is not None
                        else []
                    ),
                ]
                for i in range(n)
            ],
        )
        ecrits.append((chemin, f"{n} nœuds admis pour la partie 2 (repliés)"))
        if d.cout:
            chemin = dossier / "cout.csv"
            ks = sorted({k for c in d.cout for k in c.par_maillage})
            _ecrire(
                chemin,
                ["niveau", "noeuds", *(libelle_maillage(k) for k in ks), "equivalents"],
                [
                    [
                        c.niveau,
                        c.noeuds,
                        *(c.par_maillage.get(k, 0) for k in ks),
                        nombre_csv(round(c.equivalents, 3)),
                    ]
                    for c in d.cout
                ],
            )
            ecrits.append((chemin, "coût en équivalents configuration complète, par niveau"))
        chemin = dossier / NOM_REMPLISSAGE
        chemin.write_text(_yaml_remplissage(d, dossier), encoding="utf-8")
        ecrits.append((chemin, "remplissage prêt : cfd-doe remplir " + chemin.name))
    else:
        chemin = dossier / "noeuds.csv"
        coords = g.coordonnees(d.noeuds)
        croises = list(d.vol.parametres.items())
        combinaisons = list(product(*(niv for _, niv in croises))) or [()]
        _ecrire(
            chemin,
            [*g.axes, *(nom for nom, _ in croises), *(["niveau"] if d.niveau is not None else [])],
            [
                [
                    *(nombre_csv(x) for x in ligne),
                    *(nombre_csv(x) for x in comb),
                    *([str(d.niveau[i])] if d.niveau is not None else []),
                ]
                for i, ligne in enumerate(coords)
                for comb in combinaisons
            ],
        )
        ecrits.append(
            (chemin, f"{len(d.noeuds) * len(combinaisons)} nœuds à calculer (sommets + marge)")
        )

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

    if d.marges:
        chemin = dossier / "marges.csv"
        _ecrire(
            chemin,
            ["marge", "noeuds", "tirs_appris", "instants", "instants_min", "impulsion", "retenue"],
            [
                [
                    m.nom,
                    m.noeuds,
                    *(
                        [
                            m.point.n_appris,
                            nombre_csv(m.point.instants),
                            nombre_csv(m.point.instants_min),
                            nombre_csv(m.point.impulsion),
                        ]
                        if m.point
                        else ["", "", "", ""]
                    ),
                    "oui" if m.retenue else "",
                ]
                for m in d.marges
            ],
        )
        ecrits.append((chemin, "marges candidates : nœuds et couverture de tirs non vus"))

    if d.scenarios:
        chemin = dossier / "scenarios.csv"
        _ecrire(
            chemin,
            [
                "scenario",
                "tirs",
                "instants",
                "part_impulsion",
                "couverture_instants",
                "couverture_temps",
                "couverture_impulsion",
                "noeuds_propres",
            ],
            [
                [
                    sc.nom,
                    sc.tirs,
                    sc.instants,
                    nombre_csv(sc.part_impulsion),
                    *(
                        [
                            nombre_csv(sc.couverture.instants),
                            nombre_csv(sc.couverture.temps),
                            nombre_csv(sc.couverture.impulsion),
                        ]
                        if sc.couverture
                        else ["", "", ""]
                    ),
                    sc.noeuds_propres,
                ]
                for sc in d.scenarios
            ],
        )
        ecrits.append(
            (chemin, "chaque scénario tenu à l'écart : couvert par le domaine des autres ?")
        )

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

    manques = instants_hors_domaine(d)
    if manques:
        chemin = dossier / "hors_domaine.csv"
        entete = list(dict.fromkeys(k for m in manques for k in m))
        _ecrire(chemin, entete, [[_valeur(m.get(k, "")) for k in entete] for m in manques])
        ecrits.append((chemin, f"{len(manques)} instants non couverts, nommés"))
    return ecrits


def instants_hors_domaine(d: DomaineVol) -> list[dict[str, object]]:
    """Chaque instant non couvert, nommé : du lot, hors de l'étude, ou d'un tir tenu à l'écart."""
    manques = hors_domaine(d.lot, d.grille, d.couverture_lot.couvert)
    if d.repli is not None and d.repli.hors_etude is not None:
        he = d.repli.hors_etude
        for i in range(he.n_instants):
            ligne: dict[str, object] = {"tir": he.noms_tirs[int(he.tir[i])]}
            if he.phase is not None:
                ligne["phase"] = he.noms_phases[int(he.phase[i])]
            if "t" in he.valeurs:
                ligne["t"] = float(he["t"][i])
            for axe in d.grille.axes:
                if axe in he.valeurs:
                    ligne[axe] = float(he[axe][i])
            ligne["qbar"] = float(he["qbar"][i])
            ligne["cause"] = "hors de l'étude (partie 1)"
            manques.append(ligne)
    if d.couverture_test is not None and d.lot_test is not None:
        manques_test = hors_domaine(d.lot_test, d.grille, d.couverture_test.couvert)
        for m in manques_test:
            m["source"] = "tir tenu à l'écart"
        manques += manques_test
    return manques


def _plans_defaut(d: DomaineVol) -> dict[str, Any]:
    """Un factoriel sur le masque ; avec des niveaux, un par niveau (cumulés)."""
    ordre = [nom for nom, _ in d.vol.fidelite]
    if not ordre:
        return {"masque": {"type": "factoriel"}}
    return {
        nom: {
            "type": "factoriel",
            "niveaux_masque": ordre[: k + 1],
            "description": f"nœuds du niveau « {nom} »",
        }
        for k, nom in enumerate(ordre)
    }


def _yaml_remplissage(d: DomaineVol, dossier: Path) -> str:
    """Le fichier de remplissage de la partie 2, masque compris, à éditer (plans) si besoin."""
    assert d.repli is not None
    r, c = d.repli, d.repli.contexte
    etude: Any
    if r.plages_du_lot:
        contenu = yaml.safe_load(Path(str(d.vol.etude)).read_text(encoding="utf-8"))
        variables = dict(contenu.get("variables") or {})
        for v, i in r.plages_du_lot.items():
            variables[v] = [i.bas, i.haut]
        contenu["variables"] = variables
        etude = contenu
    else:
        etude = chemin_relatif(Path(str(d.vol.etude)), dossier)
    parametres = {
        p.nom: {"niveaux": list(p.niveaux), **({"discret": True} if p.nom in r.observes else {})}
        for p in c.parametres
    }
    donnees = {
        "nom": c.remplissage.nom,
        "etude": etude,
        "repere": c.reduction.repere,
        "mach": list(c.machs),
        "parametres": parametres,
        "niveaux": {v: list(c.niveaux[v]) for v in c.libres},
        "masque": "masque.csv",
        # Les plans de VOL.yaml s'ajoutent aux factoriels par niveau, qui restent la référence
        # (le compte « tout calculer ») de la comparaison.
        "plans": {**_plans_defaut(d), **dict(d.vol.plans)},
        "sortie": {"dossier": "DOE"},
    }
    if d.vol.retenu is not None:
        donnees["retenu"] = d.vol.retenu
    elif d.vol.fidelite:
        # Le DOE écrit couvre tout le masque : le niveau le plus large. Les niveaux plus
        # étroits sont des sous-ensembles à calculer en plus haute fidélité
        # (cfd-doe remplir --retenu <niveau>).
        donnees["retenu"] = d.vol.fidelite[-1][0]
    entete = (
        "# Écrit par cfd-doe vol (partie 3) : la partie 2 restreinte aux nœuds du domaine de vol.\n"
        "#   cfd-doe remplir " + NOM_REMPLISSAGE + "\n"
        "# Les plans se choisissent dans VOL.yaml (clé plans) ou ici, à la main.\n\n"
    )
    return entete + yaml.safe_dump(
        donnees, allow_unicode=True, sort_keys=False, default_flow_style=None
    )
