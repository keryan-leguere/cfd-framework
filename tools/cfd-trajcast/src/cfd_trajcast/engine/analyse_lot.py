"""Analyse d'un lot de trajectoires : ce qu'une trajectoire temporelle apprend de plus que ses bornes.

Repris de ``cfd-doe/00_DOC/03_DOMAINE_TRAJECTOIRES.md`` §2. Pour chaque instant on connaît
le temps qu'il pèse (``dt``) et la pression dynamique qui y règne (``q̄``). D'où :

* les **plages** de chaque grandeur (min, quantiles 0,1 % / 99,9 %, max) ;
* le **temps** et l'**impulsion aérodynamique** q̄·dt par phase et par tranche d'αt :
  les fortes incidences arrivent là où la fusée va lentement, et ne pèsent presque rien ;
* les **corrélations de trim** (δm ~ α, δn ~ β) d'un engin piloté ;
* la **dimension intrinsèque** du nuage (ACP pondérée par le temps) : 2 ou 3 composantes
  qui portent 95 % de la variance disent que le lot est un tube, pas un volume ;
* un résumé **par tir** (maxima, et à quel Mach l'incidence est maximale) et **par scénario**
  (un fichier = un scénario) : ce que chaque scénario ajoute au lot.

Pas de Matplotlib ici : les figures sont dans ``engine/figures_lot.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from cfd_trajcast.data.lot import ROLES, Lot

__all__ = ["BORNES_ALPHAT", "COUPLES_TRIM", "AjustementTrim", "AnalyseLot", "analyser"]

Tableau = NDArray[np.float64]

#: Tranches d'incidence totale (deg) du bilan temps / impulsion.
BORNES_ALPHAT = (0.0, 2.5, 5.0, 10.0, 15.0, 20.0, np.inf)
#: (incidence, braquage) dont on cherche la droite de trim.
COUPLES_TRIM = (("alpha", "DM"), ("beta", "DN"))
_SYMBOLES = {"alpha": "α", "beta": "β", "DL": "δl", "DM": "δm", "DN": "δn"}
#: Part de variance que les composantes retenues doivent porter.
PART_ACP = 0.95


@dataclass(frozen=True)
class AjustementTrim:
    """Droite des moindres carrés ``y = pente·x + ordonnee`` et ce qu'elle laisse."""

    x: str
    y: str
    pente: float
    ordonnee: float
    residu_rms: float
    residu_max: float
    r2: float

    def equation(self) -> str:
        """``δm = −0.996·α − 0.01°`` (symboles, vrai signe moins)."""
        x, y = _SYMBOLES.get(self.x, self.x), _SYMBOLES.get(self.y, self.y)
        signe = "+" if self.ordonnee >= 0 else "−"
        pente = f"{self.pente:.3f}".replace("-", "−")
        return f"{y} = {pente}·{x} {signe} {abs(self.ordonnee):.2f}°"


@dataclass(frozen=True, eq=False)
class AnalyseLot:
    """Résultats d'analyse, en tableaux prêts à imprimer ou à écrire en CSV."""

    lot: Lot
    plages: pd.DataFrame
    par_phase: pd.DataFrame
    par_tir: pd.DataFrame
    tranches_alphat: pd.DataFrame
    trim: tuple[AjustementTrim, ...]
    variables_acp: tuple[str, ...]
    variance_acp: Tableau
    dimension_acp: int
    #: Une ligne par scénario (fichier) ; vide si le lot n'en a qu'un.
    par_scenario: pd.DataFrame = field(default_factory=pd.DataFrame)

    @property
    def impulsion_totale(self) -> float:
        """∫ q̄ dt sur tout le lot (Pa·s)."""
        return float((self.lot["qbar"] * self.lot["dt"]).sum())


def _quantiles(v: Tableau) -> tuple[float, float, float, float]:
    q = np.quantile(v, [0.001, 0.999])
    return float(v.min()), float(q[0]), float(q[1]), float(v.max())


def _plages(lot: Lot) -> pd.DataFrame:
    noms = [*[r for r in ROLES if r in lot.valeurs and r != "t"], "alphat", "qbar", *lot.roles_autres]
    lignes = [(n, *_quantiles(lot[n])) for n in noms]
    return pd.DataFrame(lignes, columns=["grandeur", "min", "q0.1%", "q99.9%", "max"])


def _par_phase(lot: Lot) -> pd.DataFrame:
    dt, imp = lot["dt"], lot["qbar"] * lot["dt"]
    lignes = []
    for i, nom in enumerate(lot.noms_phases):
        m = lot.phase == i
        if not m.any():
            continue
        lignes.append({
            "phase": nom,
            "temps_s": float(dt[m].sum()),
            "part_temps": float(dt[m].sum() / dt.sum()),
            "part_impulsion": float(imp[m].sum() / imp.sum()),
            "mach_min": float(lot["mach"][m].min()),
            "mach_max": float(lot["mach"][m].max()),
            "altitude_max": float(lot["altitude"][m].max()),
            "alphat_max": float(lot["alphat"][m].max()),
            "qbar_max": float(lot["qbar"][m].max()),
        })
    return pd.DataFrame(lignes)


def _par_tir(lot: Lot) -> pd.DataFrame:
    lignes = []
    for i, nom in enumerate(lot.noms_tirs):
        m = lot.tir == i
        at = lot["alphat"][m]
        k = int(np.argmax(at))
        ligne: dict[str, object] = {
            "tir": nom,
            **({"scenario": lot.scenarios[i]} if len(lot.noms_scenarios) > 1 else {}),
            "duree_s": float(lot["dt"][m].sum()),
            "mach_max": float(lot["mach"][m].max()),
            "altitude_max": float(lot["altitude"][m].max()),
            "qbar_max": float(lot["qbar"][m].max()),
            "alphat_max": float(at[k]),
            "t_alphat_max": float(lot["t"][m][k]),
            "mach_alphat_max": float(lot["mach"][m][k]),
            "phase_alphat_max": lot.noms_phases[int(lot.phase[m][k])],
        }
        for e in lot.evenements[nom]:
            ligne[f"t_{e.nom}"] = e.t
        lignes.append(ligne)
    return pd.DataFrame(lignes)


def _par_scenario(lot: Lot) -> pd.DataFrame:
    """Tirs, durée, maxima et part de l'impulsion du lot, par scénario."""
    if len(lot.noms_scenarios) < 2:
        return pd.DataFrame()
    scen = lot.scenario_des_instants()
    impulsion = lot["qbar"] * lot["dt"]
    lignes = []
    for k, nom in enumerate(lot.noms_scenarios):
        m = scen == k
        lignes.append({
            "scenario": nom,
            "tirs": len(np.unique(lot.tir[m])),
            "instants": int(m.sum()),
            "duree_moyenne_s": float(lot["dt"][m].sum() / max(1, len(np.unique(lot.tir[m])))),
            "mach_max": float(lot["mach"][m].max()),
            "altitude_max": float(lot["altitude"][m].max()),
            "alphat_max": float(lot["alphat"][m].max()),
            "alphat_q99": float(np.quantile(lot["alphat"][m], 0.99)),
            "part_temps": float(lot["dt"][m].sum() / lot["dt"].sum()),
            "part_impulsion": float(impulsion[m].sum() / impulsion.sum()),
        })
    return pd.DataFrame(lignes)


def _tranches(lot: Lot, bornes: Sequence[float]) -> pd.DataFrame:
    dt, imp, at = lot["dt"], lot["qbar"] * lot["dt"], lot["alphat"]
    lignes = []
    for bas, haut in zip(bornes[:-1], bornes[1:]):
        m = (at >= bas) & (at < haut)
        au_dessus = at >= bas
        lignes.append({
            "alphat_bas": bas,
            "alphat_haut": haut,
            "part_temps": float(dt[m].sum() / dt.sum()),
            "part_impulsion": float(imp[m].sum() / imp.sum()),
            "part_temps_au_dessus": float(dt[au_dessus].sum() / dt.sum()),
            "part_impulsion_au_dessus": float(imp[au_dessus].sum() / imp.sum()),
        })
    return pd.DataFrame(lignes)


def _trim(lot: Lot) -> tuple[AjustementTrim, ...]:
    resultats = []
    for x_nom, y_nom in COUPLES_TRIM:
        if y_nom not in lot.valeurs:
            continue
        x, y = lot[x_nom], lot[y_nom]
        if np.ptp(x) == 0:
            continue
        pente, ordonnee = np.polyfit(x, y, 1)
        residu = y - (pente * x + ordonnee)
        var = float(np.var(y))
        resultats.append(AjustementTrim(
            x=x_nom, y=y_nom, pente=float(pente), ordonnee=float(ordonnee),
            residu_rms=float(np.sqrt(np.mean(residu**2))), residu_max=float(np.abs(residu).max()),
            r2=1.0 - float(np.var(residu)) / var if var > 0 else 1.0,
        ))
    return tuple(resultats)


def _acp(lot: Lot) -> tuple[tuple[str, ...], Tableau, int]:
    """ACP pondérée par le temps des grandeurs du domaine, centrées réduites."""
    noms = tuple(n for n in ("mach", "altitude", "alpha", "beta", *lot.braquages, *lot.axes_libres)
                 if np.ptp(lot[n]) > 0)
    w = lot["dt"] / lot["dt"].sum()
    x = np.stack([lot[n] for n in noms], axis=1)
    moyenne = w @ x
    ecart = np.sqrt(w @ (x - moyenne) ** 2)
    z = (x - moyenne) / ecart
    covariance = (z * w[:, None]).T @ z
    valeurs = np.sort(np.linalg.eigvalsh(covariance))[::-1].clip(min=0.0)
    parts = valeurs / valeurs.sum()
    dimension = int(np.searchsorted(np.cumsum(parts), PART_ACP - 1e-12) + 1)
    return noms, parts, dimension


def analyser(lot: Lot, *, bornes_alphat: Sequence[float] = BORNES_ALPHAT) -> AnalyseLot:
    """Toute l'analyse d'un lot ; aucune écriture."""
    if list(bornes_alphat) != sorted(bornes_alphat) or len(bornes_alphat) < 2:
        raise ValueError("bornes_alphat : au moins deux bornes croissantes")
    noms, parts, dimension = _acp(lot)
    return AnalyseLot(
        lot=lot,
        plages=_plages(lot),
        par_phase=_par_phase(lot),
        par_tir=_par_tir(lot),
        tranches_alphat=_tranches(lot, bornes_alphat),
        trim=_trim(lot),
        variables_acp=noms,
        variance_acp=parts,
        dimension_acp=dimension,
        par_scenario=_par_scenario(lot),
    )
