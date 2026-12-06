"""Classeur de revue du domaine de vol (``revue.xlsx``) : ce qu'on relit avant de lancer les calculs.

Une feuille par question qu'un relecteur pose :

* **Synthèse** — le lot, l'étude, le domaine retenu, son coût ;
* **Lot** — un tir par ligne : instants, durée, Mach et αt maximaux, impulsion ;
* **Domaine** — les nœuds de chaque description, du pavé au masque ;
* **Par Mach** — nœuds du masque par niveau de Mach (et de fidélité), part de l'impulsion ;
* **Couverture** — tirs non vus couverts selon le nombre de tirs appris ;
* **Scénarios** — chaque scénario tenu à l'écart : ce que le domaine des autres en couvre ;
* **Marges** — les marges candidates, ce qu'elles coûtent, ce qu'elles couvrent ;
* **Coût** — équivalents configuration complète par niveau et par maillage ;
* **Hors domaine** — chaque instant non couvert, nommé (tir, instant, valeurs, cause).

Demande openpyxl (extra ``[revue]``).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from cfd_doe.engine.cout import libelle_maillage
from cfd_doe.engine.domaine_vol import DomaineVol, instants_hors_domaine

__all__ = ["RevueIndisponible", "ecrire_revue"]

_ENTETE = "1F3B57"


class RevueIndisponible(RuntimeError):
    """openpyxl absent."""


def _classeur() -> Any:
    try:
        import openpyxl
    except ImportError:
        raise RevueIndisponible(
            'classeur de revue : openpyxl manquant (pip install -e ".[revue]")'
        ) from None
    return openpyxl


def _feuille(
    classeur: Any, titre: str, entete: Sequence[str], lignes: Iterable[Sequence[Any]]
) -> None:
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    f = classeur.create_sheet(titre)
    f.append(list(entete))
    for cellule in f[1]:
        cellule.font = Font(color="FFFFFF")
        cellule.fill = PatternFill("solid", fgColor=_ENTETE)
    for ligne in lignes:
        f.append([_valeur(x) for x in ligne])
    f.freeze_panes = "A2"
    for k, nom in enumerate(entete, start=1):
        largeur = max(
            [len(str(nom))]
            + [len(str(c.value)) for c in f[get_column_letter(k)][1:200] if c.value is not None]
        )
        f.column_dimensions[get_column_letter(k)].width = min(48, largeur + 2)


def _valeur(x: Any) -> Any:
    if isinstance(x, np.generic):
        return x.item()
    return x


def _synthese(d: DomaineVol) -> list[tuple[str, Any]]:
    lot = d.lot_brut
    lignes: list[tuple[str, Any]] = [
        ("étude (VOL.yaml)", d.vol.nom or d.vol.source),
        ("lot", lot.source),
        ("tirs", lot.n_tirs),
        ("instants", lot.n_instants),
        ("poids", d.vol.poids),
        ("marge", ", ".join(f"{a} ±{m}" for a, m in d.vol.marge.items() if m) or "aucune"),
    ]
    if d.repli is not None:
        ctx = d.repli.contexte
        lignes += [
            ("étude (partie 1)", d.repli.etude.nom),
            ("repère", ctx.reduction.repere),
            ("ordre du groupe", ctx.ordre_groupe),
            ("sous-domaines", len(ctx.sous_domaines)),
        ]
    for nom, niveaux in d.vol.parametres.items():
        lignes.append((f"paramètre croisé {nom}", ", ".join(f"{x:g}" for x in niveaux)))
    for ligne in d.comparaison:
        lignes.append((f"nœuds — {ligne.methode}", ligne.noeuds))
    for c in d.cout:
        lignes.append((f"équivalents configuration complète — {c.niveau}", round(c.equivalents, 1)))
    lignes.append(("instants du lot couverts", d.couverture_lot.instants))
    if d.generalisation:
        p = d.generalisation[-1]
        lignes.append((f"tirs non vus couverts ({p.n_appris} appris) — instants", p.instants))
        lignes.append((f"tirs non vus couverts ({p.n_appris} appris) — impulsion", p.impulsion))
    return lignes


def _lot(d: DomaineVol) -> list[list[Any]]:
    lot = d.lot_brut
    lignes = []
    for k, nom in enumerate(lot.noms_tirs):
        m = lot.tir == k
        if not m.any():
            continue
        t = lot["t"][m] if "t" in lot.valeurs else np.array([0.0])
        lignes.append(
            [
                nom,
                int(m.sum()),
                float(t.max() - t.min()),
                float(lot["mach"][m].max()),
                float(lot["alphat"][m].max()),
                float(np.sum(lot["qbar"][m] * lot["dt"][m])),
            ]
        )
    return lignes


def _par_mach(d: DomaineVol) -> tuple[list[str], list[list[Any]]]:
    occ = d.occupation
    imax = d.grille.index("mach")
    niv_mach = d.grille.niveaux[imax]
    w = occ.poids["impulsion"]
    part = np.bincount(occ.cellules[:, imax], weights=w, minlength=len(niv_mach)) / max(
        w.sum(), 1e-300
    )
    ordre = [nom for nom, _ in d.vol.fidelite]
    entete = ["mach", "part de l'impulsion (cellule au-dessus)"]
    if d.masque is not None:
        entete += (
            [f"nœuds {n}" for n in ordre] if ordre and d.niveau is not None else ["nœuds du masque"]
        )
    lignes = []
    for i, mach in enumerate(niv_mach):
        ligne: list[Any] = [float(mach), float(part[i])]
        if d.masque is not None:
            sur = np.isclose(d.masque["mach"], mach)
            if ordre and d.niveau is not None:
                ligne += [
                    int((sur & np.isin(d.niveau, ordre[: k + 1])).sum()) for k in range(len(ordre))
                ]
            else:
                ligne.append(int(sur.sum()))
        lignes.append(ligne)
    return entete, lignes


def ecrire_revue(d: DomaineVol, chemin: str | Path) -> Path:
    """Écrit le classeur ; renvoie son chemin."""
    openpyxl = _classeur()
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    classeur = openpyxl.Workbook()
    classeur.remove(classeur.active)

    _feuille(classeur, "Synthèse", ["grandeur", "valeur"], _synthese(d))
    _feuille(
        classeur,
        "Lot",
        ["tir", "instants", "durée (s)", "Mach max", "αt max (°)", "impulsion q̄·dt (Pa·s)"],
        _lot(d),
    )
    _feuille(
        classeur,
        "Domaine",
        ["description", "nœuds", "part du pavé", "note"],
        [[c.methode, c.noeuds, c.part_pave, c.note] for c in d.comparaison],
    )
    entete, lignes = _par_mach(d)
    _feuille(classeur, "Par Mach", entete, lignes)
    if d.generalisation:
        _feuille(
            classeur,
            "Couverture",
            ["tirs appris", "tirs test", "nœuds", "instants", "pire tirage", "temps", "impulsion"],
            [
                [p.n_appris, p.n_test, p.noeuds, p.instants, p.instants_min, p.temps, p.impulsion]
                for p in d.generalisation
            ],
        )
    if d.scenarios:
        _feuille(
            classeur,
            "Scénarios",
            [
                "scénario",
                "tirs",
                "instants",
                "part de l'impulsion",
                "instants couverts",
                "temps couvert",
                "impulsion couverte",
                "nœuds en propre",
            ],
            [
                [
                    sc.nom,
                    sc.tirs,
                    sc.instants,
                    sc.part_impulsion,
                    sc.couverture.instants if sc.couverture else None,
                    sc.couverture.temps if sc.couverture else None,
                    sc.couverture.impulsion if sc.couverture else None,
                    sc.noeuds_propres,
                ]
                for sc in d.scenarios
            ],
        )
    if d.marges:
        _feuille(
            classeur,
            "Marges",
            ["marge", "nœuds", "instants", "pire tirage", "impulsion", "retenue"],
            [
                [
                    m.nom,
                    m.noeuds,
                    m.point.instants if m.point else None,
                    m.point.instants_min if m.point else None,
                    m.point.impulsion if m.point else None,
                    "oui" if m.retenue else "",
                ]
                for m in d.marges
            ],
        )
    if d.cout:
        ks = sorted({k for c in d.cout for k in c.par_maillage})
        _feuille(
            classeur,
            "Coût",
            ["niveau", "nœuds", *(libelle_maillage(k) for k in ks), "équivalents"],
            [
                [c.niveau, c.noeuds, *(c.par_maillage.get(k, 0) for k in ks), c.equivalents]
                for c in d.cout
            ],
        )
    manques = instants_hors_domaine(d)
    colonnes = list(dict.fromkeys(k for ligne in manques for k in ligne)) or ["tir", "cause"]
    _feuille(
        classeur, "Hors domaine", colonnes, [[ligne.get(c) for c in colonnes] for ligne in manques]
    )
    classeur.save(chemin)
    return chemin
