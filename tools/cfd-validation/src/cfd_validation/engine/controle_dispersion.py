"""Le test des dispersions : les bonnes lois, et le code qui y répond.

Six contrôles, du tirage à la grandeur délivrée :

====  ==============================  ===============================================
C1    lois tirées                     les (B, F) du lot suivent les lois
                                      (support, moyenne, écart-type, forme ; Šidák)
C2    lois appliquées                 les (B, F) que le code applique *vraiment*,
                                      identifiés sur ses sondes, suivent les lois
C3    identification = tirage         ces (B, F) identifiés sont ceux qu'on a tirés
C4    réponse, appel par appel        ``dispersée = B + F · nominale`` (au bit près)
C5    loi de la grandeur délivrée     à chaque point de vol, la dispersée suit la loi
                                      combinée de B + F · nominale (exacte, OpenTURNS)
C6    tirage neutre, nominal stable   le tirage neutre ne change aucune sortie ; la
                                      nominale ne dépend pas du tirage
====  ==============================  ===============================================

C1 juge le tirage, C4 le code, C2/C3/C5 la chaîne entière. Ce que chaque faute
fait tomber :

- ``ET`` (demi-étendue) pris pour un écart-type au tirage : C1, C2 et C5 ;
- B appliqué après F, ``F·(B + c)`` : C2, C3 et C4 ;
- un argument branché sur le mauvais coefficient : C2 à C5 ;
- la dispersion appliquée avant la sonde nominale : C2, C3, C4 et C6.

La référence est la sonde **nominale**, juste avant la dispersion, pas la valeur
lue dans la table : un calcul peut s'intercaler entre les deux.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from cfd_validation.core.ecarts import distance_ulp
from cfd_validation.data.dispersion import ErreurDispersion
from cfd_validation.data.polaires import Polaires
from cfd_validation.data.tables import TableReference
from cfd_validation.engine.dispersion import COLONNE_TIRAGE, Dispersions, importer_cfd_dispersion
from cfd_validation.engine.environnement import Environnement, capturer_environnement
from cfd_validation.engine.polaires_dispersion import (
    PolaireDispersee,
    calculer_polaires_dispersees,
    chiffres,
)

__all__ = [
    "COLONNE_PDV",
    "IDENTIFIANT_DEFAUT",
    "JUSTIFICATION_DEFAUT",
    "ControleDispersion",
    "ResultatDispersion",
    "verifier_dispersion",
]

IDENTIFIANT_DEFAUT = "VAL-DSP"
COMPOSANTES = ("Biais", "FE")
#: Colonne du nom du point de vol.
COLONNE_PDV = "pdv"
JUSTIFICATION_DEFAUT = ("même opération B + F·c, même ordre, en double précision : identité bit à bit attendue")
_DESCRIPTION = ("Les biais et facteurs d'échelle tirés suivent les lois déclarées, le code applique ceux qu'on lui "
                "donne, et chaque grandeur dispersée suit la loi qu'on en attend.")


@dataclass(frozen=True)
class ControleDispersion:
    """Un contrôle : ce qu'il vérifie, combien d'évaluations, combien d'échecs, le détail."""

    code: str
    nom: str
    description: str
    points: int
    echecs: int
    detail: pd.DataFrame = field(repr=False)

    @property
    def conforme(self) -> bool:
        return self.points > 0 and self.echecs == 0

    def resume(self) -> dict[str, Any]:
        return {"nom": f"{self.code} {self.nom}", "description": self.description, "points": self.points,
                "echecs": self.echecs, "conforme": self.conforme}


@dataclass(frozen=True)
class ResultatDispersion:
    """Tout ce que le test a calculé : contrôles, lots, appels, faisceaux."""

    identifiant: str
    description: str
    environnement: Environnement
    metadonnees: Mapping[str, str]
    dispersions: Dispersions
    lois: Any
    n_tirages: int
    graine: int
    methode: str
    alpha: float
    #: Seuil par test de C5, corrigé pour leur nombre.
    alpha_delivree: float
    rtol: float
    atol: float
    justification: str
    controles: tuple[ControleDispersion, ...]
    tirages: pd.DataFrame = field(repr=False)
    identifies: pd.DataFrame = field(repr=False)
    appels: pd.DataFrame = field(repr=False)
    neutre: pd.DataFrame = field(repr=False)
    polaires: tuple[PolaireDispersee, ...] = field(default=(), repr=False)
    faisceaux: pd.DataFrame = field(default_factory=pd.DataFrame, repr=False)
    fichiers: tuple[Path, ...] = field(default=())

    @property
    def conforme(self) -> bool:
        return all(c.conforme for c in self.controles)

    @property
    def verdict(self) -> str:
        return "CONFORME" if self.conforme else "NON CONFORME"

    @property
    def n_points_de_vol(self) -> int:
        return len(self.neutre)

    def controle(self, code: str) -> ControleDispersion:
        for c in self.controles:
            if c.code == code:
                return c
        raise KeyError(code)

    @property
    def tableau_plat(self) -> pd.DataFrame:
        """Les appels au format de cfd-dispersion : ``<c>_Biais``, ``<c>_FE``, ``<c>``, ``<c>_nominal``."""
        return self.dispersions.vers_cfd_dispersion(self.appels, sondes=True)

    def resume(self) -> dict[str, Any]:
        env = self.environnement
        return {
            "controle": "dispersion",
            "identifiant": self.identifiant,
            "description": self.description,
            "verdict": self.verdict,
            "conforme": self.conforme,
            "environnement": {
                "date": env.date, "hote": env.hote, "utilisateur": env.utilisateur,
                "systeme": env.systeme, "python": env.python, "versions": dict(env.versions),
            },
            "metadonnees": dict(self.metadonnees),
            "points": len(self.appels),
            "tirages": self.n_tirages,
            "graine": self.graine,
            "methode": self.methode,
            "controles": [c.resume() for c in self.controles],
            "polaires": {
                "tirages": int(self.polaires[0].valeurs.shape[0]) if self.polaires else 0,
                "polaires": len(self.polaires),
                "hors_support": int(self.faisceaux["hors_support"].sum()) if self.polaires else 0,
            },
            "fichiers": [str(f) for f in self.fichiers],
        }


class _LoiDelivree:
    """La loi combinée de cfd-dispersion, avec son support exact (convention linéaire).

    ``valider`` veut un ``support()`` : celui de B + F · c se déduit des supports de B
    et de F, ce que la distribution OpenTURNS (``getRange``, une plage numérique) ne
    dit pas pour une gaussienne.
    """

    def __init__(self, combinee: Any, support: tuple[float, float]) -> None:
        self.combinee = combinee
        self._support = support

    @property
    def distribution(self) -> Any:
        return self.combinee.distribution

    @property
    def M_theorique(self) -> float:
        return float(self.combinee.M_theorique)

    @property
    def ET_theorique(self) -> float:
        return float(self.combinee.ET_theorique)

    @property
    def est_degeneree(self) -> bool:
        return bool(self.combinee.est_degeneree)

    def support(self) -> tuple[float, float]:
        return self._support


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------


def _tableau_pdv(points_de_vol: Mapping[str, Mapping[str, Any]]) -> pd.DataFrame:
    if not points_de_vol:
        raise ErreurDispersion("aucun point de vol")
    return pd.DataFrame([{COLONNE_PDV: nom, **point} for nom, point in points_de_vol.items()])


def _egal(a: pd.Series, b: pd.Series) -> np.ndarray:
    """Égalité valeur à valeur, NaN égal à NaN (une sonde non atteinte des deux côtés)."""
    x, y = a.to_numpy(dtype=float), b.to_numpy(dtype=float)
    return np.asarray((x == y) | (np.isnan(x) & np.isnan(y)), dtype=bool)


def _controle_verdicts(code: str, nom: str, description: str, verdicts: pd.DataFrame) -> ControleDispersion:
    return ControleDispersion(code, nom, description, len(verdicts),
                              int((~verdicts["valide"].astype(bool)).sum()), verdicts)


def _identifier(dispersions: Dispersions, appels: pd.DataFrame) -> pd.DataFrame:
    """(B, F) effectivement appliqués, tirage par tirage : moindres carrés de dsp = B + F·nom sur les points de vol."""
    lignes = []
    for numero, groupe in appels.groupby(COLONNE_TIRAGE, sort=True):
        ligne: dict[str, Any] = {COLONNE_TIRAGE: numero}
        for coeff, (arg_b, _) in dispersions.correspondance.items():
            nominale, dispersee = dispersions.sondes[coeff]
            nom = groupe[nominale].to_numpy(dtype=float)
            dsp = groupe[dispersee].to_numpy(dtype=float)
            if arg_b is None:  # facteur seul : dsp = F · nom
                b, f = 0.0, float(nom @ dsp / (nom @ nom))
            else:
                a = np.column_stack([np.ones_like(nom), nom])
                b, f = (float(v) for v in np.linalg.lstsq(a, dsp, rcond=None)[0])
            ligne[f"{coeff}_Biais"] = b
            ligne[f"{coeff}_FE"] = f
            ligne[f"{coeff}_residu"] = float(np.max(np.abs(dsp - (b + f * nom))))
        lignes.append(ligne)
    return pd.DataFrame(lignes)


def _verifier_points(dispersions: Dispersions, neutre: pd.DataFrame) -> None:
    """Refuse des points de vol où (B, F) ne s'identifient pas : nominale non atteinte, nulle ou constante."""
    problemes = []
    for coeff, (arg_b, _) in dispersions.correspondance.items():
        nominale = dispersions.sondes[coeff][0]
        x = neutre[nominale].to_numpy(dtype=float)
        if np.isnan(x).any():
            problemes.append(f"{coeff} : sonde {nominale} non atteinte en "
                             f"{', '.join(neutre.loc[np.isnan(x), COLONNE_PDV])}")
        elif not np.any(x != 0.0):
            problemes.append(f"{coeff} : valeur nominale nulle à tous les points de vol")
        elif arg_b is not None and np.ptp(x) == 0.0:
            problemes.append(f"{coeff} : même valeur nominale à tous les points de vol (B et F inséparables)")
    if len(neutre) < 2:
        problemes.append("au moins deux points de vol sont nécessaires")
    if problemes:
        raise ErreurDispersion("points de vol mal choisis :\n  " + "\n  ".join(problemes))


# ---------------------------------------------------------------------------
# Les contrôles statistiques et de réponse
# ---------------------------------------------------------------------------


def _identifies_contre_tires(dispersions: Dispersions, neutre: pd.DataFrame, tirages: pd.DataFrame,
                             identifies: pd.DataFrame, rtol: float) -> ControleDispersion:
    lignes = []
    for coeff in dispersions.correspondance:
        echelle = float(np.nanmax(np.abs(neutre[dispersions.sondes[coeff][0]])))
        for comp in COMPOSANTES:
            # un biais se compare à l'échelle du coefficient, un facteur à 1
            ecart = np.abs(identifies[f"{coeff}_{comp}"].to_numpy() - tirages[f"{coeff}_{comp}"].to_numpy())
            ecart = ecart / (echelle if comp == "Biais" else 1.0)
            lignes.append({"coefficient": coeff, "composante": comp, "n": len(ecart),
                           "ecart_relatif_max": float(np.max(ecart)),
                           "echecs": int(np.count_nonzero(~(ecart <= rtol)))})
    d = pd.DataFrame(lignes)
    return ControleDispersion("C3", "identifiés = tirés",
                              f"les (B, F) que le code applique sont ceux tirés (écart relatif ≤ {rtol:g})",
                              int(d["n"].sum()), int(d["echecs"].sum()), d)


def _reponse(dispersions: Dispersions, appels: pd.DataFrame, par_numero: Mapping[int, Any], rtol: float,
             atol: float) -> ControleDispersion:
    lignes = []
    for coeff, (arg_b, _) in dispersions.correspondance.items():
        nominale, dispersee = dispersions.sondes[coeff]
        f = np.array([par_numero[n][coeff]["FE"] for n in appels[COLONNE_TIRAGE]])
        attendu = f * appels[nominale].to_numpy(dtype=float)
        if arg_b is not None:
            attendu = np.array([par_numero[n][coeff]["Biais"] for n in appels[COLONNE_TIRAGE]]) + attendu
        obtenu = appels[dispersee].to_numpy(dtype=float)
        ok = np.abs(obtenu - attendu) <= atol + rtol * np.abs(attendu)
        ulp = distance_ulp(attendu, obtenu)
        lignes.append({"coefficient": coeff, "n": len(obtenu), "identiques": int(np.count_nonzero(obtenu == attendu)),
                       "ulp_max": float(np.nanmax(ulp)) if np.isfinite(ulp).any() else math.nan,
                       "ecart_max": float(np.nanmax(np.abs(obtenu - attendu))), "echecs": int(np.count_nonzero(~ok))})
    d = pd.DataFrame(lignes)
    return ControleDispersion("C4", "réponse au tirage",
                              f"dispersée = B + F·nominale à chaque appel (rtol {rtol:g}, atol {atol:g})",
                              int(d["n"].sum()), int(d["echecs"].sum()), d)


def _loi_delivree(dispersions: Dispersions, lois: Any, neutre: pd.DataFrame, appels: pd.DataFrame,
                  alpha: float) -> ControleDispersion:
    cd = importer_cfd_dispersion()
    lignes = []
    for _, point in neutre.iterrows():
        sous = appels[appels[COLONNE_PDV] == point[COLONNE_PDV]]
        for coeff, loi in lois.items():
            nominale, dispersee = dispersions.sondes[coeff]
            nominal = float(point[nominale])
            b0, b1 = loi.biais.support()
            f0, f1 = loi.fe.support()
            extremes = [f0 * nominal, f1 * nominal]
            combinee = cd.loi_combinee(loi, nominal, convention_=dispersions.convention)
            delivree = _LoiDelivree(combinee, (b0 + min(extremes), b1 + max(extremes)))
            v = cd.valider(sous[dispersee].to_numpy(dtype=float), delivree, coefficient=coeff,
                           composante="délivré", alpha=alpha)
            lignes.append({COLONNE_PDV: point[COLONNE_PDV], "nominal": nominal, "exacte": bool(combinee.exacte),
                           **v.vers_dict()})
    return _controle_verdicts("C5", "loi délivrée",
                              "à chaque point de vol, la dispersée suit la loi combinée de B + F·nominale",
                              pd.DataFrame(lignes))


def _neutre_et_nominal(dispersions: Dispersions, sans: pd.DataFrame, neutre: pd.DataFrame, appels: pd.DataFrame,
                       sorties: Sequence[str]) -> ControleDispersion:
    lignes = [{"verification": f"tirage neutre = sans tirage : {s}", "n": len(neutre),
               "echecs": int(np.count_nonzero(~_egal(neutre[s], sans[s])))} for s in sorties]
    for coeff in dispersions.correspondance:
        nominale = dispersions.sondes[coeff][0]
        attendu = appels[COLONNE_PDV].map(dict(zip(neutre[COLONNE_PDV], neutre[nominale])))
        lignes.append({"verification": f"{nominale} indépendant du tirage", "n": len(appels),
                       "echecs": int(np.count_nonzero(~_egal(appels[nominale], attendu)))})
    d = pd.DataFrame(lignes)
    return ControleDispersion("C6", "neutre, nominal stable",
                              "le tirage neutre ne change aucune sortie ; la nominale ne dépend pas du tirage",
                              int(d["n"].sum()), int(d["echecs"].sum()), d)


def verifier_dispersion(
    dispersions: Dispersions,
    evaluer: Callable[[pd.DataFrame], pd.DataFrame],
    points_de_vol: Mapping[str, Mapping[str, Any]],
    *,
    n_tirages: int = 500,
    graine: int = 2026,
    methode: str = "mc",
    alpha: float = 0.05,
    rtol: float = 0.0,
    atol: float = 0.0,
    justification: str = JUSTIFICATION_DEFAUT,
    identification_rtol: float = 1e-9,
    tables: Sequence[TableReference] = (),
    defauts: Mapping[str, Any] | None = None,
    table_de: Mapping[str, str] | None = None,
    polaires: Mapping[str, Polaires] | None = None,
    n_polaires: int = 0,
    lois_de_tirage: Mapping[str, Mapping[str, float]] | None = None,
    sorties: Sequence[str] | None = None,
    identifiant: str = IDENTIFIANT_DEFAUT,
    description: str | None = None,
    metadonnees: Mapping[str, Any] | None = None,
) -> ResultatDispersion:
    """Les six contrôles et, avec ``n_polaires`` > 0, les polaires dispersées ; aucune écriture.

    Les arguments sont ceux de :func:`cfd_validation.valider_dispersion`.
    """
    if not dispersions:
        raise ErreurDispersion("modèle sans dispersion : rien à valider")
    if n_tirages < 20:
        raise ErreurDispersion(f"{n_tirages} tirages : en deçà de 20, rien ne se juge")
    cd = importer_cfd_dispersion()
    import openturns as ot
    from cfd_dispersion.core.validation import alpha_corrige

    ot.Log.Show(ot.Log.ERROR)  # pas les avertissements de quantiles de queue (loi combinée gaussienne)
    lois = dispersions.lois()
    lois_tirees = lois if lois_de_tirage is None else cd.charger_lois({c: dict(v) for c, v in lois_de_tirage.items()})
    lot = cd.tirer_lot(lois_tirees, n_tirages, graine=graine, convention_=dispersions.convention, methode=methode)
    pdv = _tableau_pdv(points_de_vol)

    # sans : les valeurs par défaut du modèle ; neutre : le tirage neutre posé explicitement dans les
    # arguments ; appels : chaque point × chaque tirage du lot
    sans = evaluer(pdv).reset_index(drop=True)
    dispersions.verifier_sondes(sans)
    colonnes_neutres = dispersions.tirage_neutre()
    neutre = evaluer(pdv.assign(**colonnes_neutres, **{COLONNE_TIRAGE: 0})).reset_index(drop=True)
    _verifier_points(dispersions, neutre)
    appels = evaluer(pd.concat(
        [pdv.assign(**dispersions.colonnes_du_tirage(t), **{COLONNE_TIRAGE: t.numero}) for t in lot],
        ignore_index=True)).reset_index(drop=True)
    if sorties is None:
        sorties = [str(c) for c in sans.columns if c not in pdv.columns and c not in colonnes_neutres
                   and c != COLONNE_TIRAGE and pd.api.types.is_numeric_dtype(sans[c])]
    absentes = [s for s in sorties if s not in sans.columns]
    if absentes:
        raise ErreurDispersion(f"sortie(s) absente(s) du code : {', '.join(absentes)}")

    tirages = cd.tableau_des_tirages(lot)
    tirages.insert(0, COLONNE_TIRAGE, [t.numero for t in lot])
    identifies = _identifier(dispersions, appels)
    alpha_5 = float(alpha_corrige(alpha, len(pdv) * len(lois), "sidak"))
    controles = (
        _controle_verdicts("C1", "lois tirées", "les biais et facteurs du lot suivent les lois",
                           cd.valider_lot(tirages, lois, unique_par=(COLONNE_TIRAGE,), alpha=alpha)),
        _controle_verdicts("C2", "lois appliquées",
                           "les (B, F) identifiés sur les sondes du code suivent les lois",
                           cd.valider_lot(identifies[list(tirages.columns)], lois, unique_par=(COLONNE_TIRAGE,),
                                          alpha=alpha)),
        _identifies_contre_tires(dispersions, neutre, tirages, identifies, identification_rtol),
        _reponse(dispersions, appels, {t.numero: t for t in lot}, rtol, atol),
        _loi_delivree(dispersions, lois, neutre, appels, alpha_5),
        _neutre_et_nominal(dispersions, sans, neutre, appels, sorties),
    )
    dispersees: tuple[PolaireDispersee, ...] = ()
    if n_polaires > 0 and tables:
        dispersees = calculer_polaires_dispersees(dispersions, evaluer, tables, defauts or {}, lot[:n_polaires],
                                                  colonnes_neutres, table_de=table_de, polaires=polaires)
    return ResultatDispersion(
        identifiant=identifiant, description=description or _DESCRIPTION, environnement=capturer_environnement(),
        metadonnees={k: str(v) for k, v in (metadonnees or {}).items()}, dispersions=dispersions, lois=lois,
        n_tirages=n_tirages, graine=graine, methode=methode, alpha=alpha, alpha_delivree=alpha_5, rtol=rtol,
        atol=atol, justification=justification, controles=controles, tirages=tirages, identifies=identifies,
        appels=appels, neutre=neutre, polaires=dispersees,
        faisceaux=pd.DataFrame([chiffres(p, lois[p.coefficient], graine) for p in dispersees]),
    )
