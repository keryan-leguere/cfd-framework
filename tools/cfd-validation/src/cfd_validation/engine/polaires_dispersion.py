"""Les polaires dispersées : celles du test d'interpolation, avec le faisceau des tirages.

Les contrôles C1 à C6 (:mod:`~cfd_validation.engine.controle_dispersion`) jugent
la dispersion en quelques points de vol. Les polaires la **montrent** sur tout le
domaine des tables : pour chaque table dispersée, les polaires du test
d'interpolation (sonde prise *après* la dispersion), appelées pour le tirage
neutre — la courbe nominale — puis pour chaque tirage du lot — le faisceau.

Les chiffres qui vont avec sont **indicatifs**, sans verdict : valeurs hors du
support exact de ``B + F·c`` (aucune ne le peut), ``|z|`` maximal, part dans ±1σ
et ±2σ contre la part attendue. Les points d'une même courbe partagent leur
tirage : l'effectif statistique est le nombre de tirages, pas de points.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from cfd_validation.data.dispersion import ErreurDispersion
from cfd_validation.data.polaires import Polaires
from cfd_validation.data.tables import TableReference
from cfd_validation.engine.dispersion import COLONNE_TIRAGE, Dispersions, importer_cfd_dispersion
from cfd_validation.engine.polaires import COLONNE_VALEUR, Polaire, calculer_polaires

__all__ = ["PolaireDispersee", "calculer_polaires_dispersees", "chiffres", "hors_support", "moments"]

#: Tirages de cfd-dispersion pour la part attendue dans ±kσ (par table et abscisse).
N_ATTENDU = 4000


class _Evaluateur:
    """Chaque point demandé, appelé pour le tirage neutre puis pour chaque tirage du lot.

    Rend à :func:`calculer_polaires` le bloc du tirage neutre et garde la sortie
    entière, tirage par tirage, pour les faisceaux.
    """

    def __init__(self, evaluer: Callable[[pd.DataFrame], pd.DataFrame],
                 tirages: Sequence[Mapping[str, float]]) -> None:
        self.evaluer = evaluer
        self.tirages = list(tirages)
        self.sorties: list[pd.DataFrame] = []

    def __call__(self, entrees: pd.DataFrame) -> pd.DataFrame:
        plan = pd.concat([entrees.assign(**t) for t in self.tirages], ignore_index=True)  # tirage en boucle externe
        sortie = self.evaluer(plan)
        self.sorties.append(sortie)
        return sortie.iloc[: len(entrees)].reset_index(drop=True)


@dataclass(frozen=True)
class PolaireDispersee:
    """Une polaire (sonde après dispersion, tirage neutre) et son faisceau."""

    polaire: Polaire
    #: Le coefficient de la loi.
    coefficient: str
    #: Une ligne par (tirage × point) : les axes de la table, ``tirage``, et ``<coefficient>``.
    faisceau: pd.DataFrame
    #: Les valeurs dispersées, forme (tirages, points de la polaire).
    valeurs: np.ndarray


def calculer_polaires_dispersees(
    dispersions: Dispersions,
    evaluer: Callable[[pd.DataFrame], pd.DataFrame],
    tables: Sequence[TableReference],
    defauts: Mapping[str, Any],
    lot: Sequence[Any],
    neutre: Mapping[str, float],
    *,
    table_de: Mapping[str, str] | None = None,
    polaires: Mapping[str, Polaires] | None = None,
) -> tuple[PolaireDispersee, ...]:
    """Les polaires de chaque table dispersée, avec le faisceau des tirages de ``lot``.

    ``table_de`` : coefficient → nom de la table que sa loi disperse (défaut : la
    table du même nom, quand elle est déclarée).
    """
    declarees = {t.nom: t for t in tables}
    if table_de is None:
        table_de = {c: c for c in dispersions.correspondance if c in declarees}
    inconnues = sorted(set(table_de.values()) - set(declarees))
    if inconnues:
        raise ErreurDispersion(f"table_de nomme des tables non déclarées : {', '.join(inconnues)} "
                               f"(déclarées : {', '.join(declarees)})")
    sondes = dispersions.sondes
    dispersees = [dataclasses.replace(declarees[nom], sonde=sondes[c][1]) for c, nom in table_de.items()]
    coefficient_de = {sondes[c][1]: c for c in table_de}
    appel = _Evaluateur(evaluer, [neutre, *(dispersions.colonnes_du_tirage(t) for t in lot)])
    calculees = calculer_polaires(dispersees, appel, defauts,
                                  {k: v for k, v in (polaires or {}).items() if k in set(table_de.values())})
    rendu = []
    for p, sortie in zip(calculees, appel.sorties):
        sonde = str(p.table.sonde)
        coeff = coefficient_de[sonde]
        n_points = len(sortie) // len(appel.tirages)
        if len(p.code) != n_points:  # une table dispersée lue sous condition perdrait l'alignement
            raise ErreurDispersion(f"{p.nom} : {len(p.code)} points tracés pour {n_points} appelés "
                                   "(condition de lecture ?)")
        valeurs = sortie[sonde].to_numpy(dtype=float).reshape(len(appel.tirages), n_points)[1:]
        axes = p.code[list(p.table.noms_axes)]
        faisceau = pd.concat(
            [axes.assign(**{COLONNE_TIRAGE: t.numero, coeff: valeurs[k]}) for k, t in enumerate(lot)],
            ignore_index=True)
        rendu.append(PolaireDispersee(p, coeff, faisceau, valeurs))
    return tuple(rendu)


# ---------------------------------------------------------------------------
# Chiffres (indicatifs)
# ---------------------------------------------------------------------------


def moments(loi: Any) -> tuple[float, float, float, float]:
    """Moyennes et écarts-types exacts du biais et du facteur (OpenTURNS)."""
    b, f = loi.biais.distribution, loi.fe.distribution
    return (float(b.getMean()[0]), float(b.getStandardDeviation()[0]),
            float(f.getMean()[0]), float(f.getStandardDeviation()[0]))


def _fois(f: float, c: np.ndarray) -> np.ndarray:
    """``f·c`` avec ``±inf·0 = 0`` : un support infini du facteur ne borne rien, sauf là où c est nul."""
    with np.errstate(invalid="ignore"):
        return np.where(c == 0.0, 0.0, f * c)


def hors_support(p: PolaireDispersee, loi: Any) -> np.ndarray:
    """``(tirages, points)`` : vrai où la valeur dispersée sort du support exact de ``B + F·c``."""
    c = p.polaire.code[COLONNE_VALEUR].to_numpy(dtype=float)
    b0, b1 = loi.biais.support()
    f0, f1 = loi.fe.support()
    bas = b0 + np.minimum(_fois(f0, c), _fois(f1, c))
    haut = b1 + np.maximum(_fois(f0, c), _fois(f1, c))
    marge = 1e-12 * (np.abs(c) + 1.0)  # B + F·c et ses bornes, chacun arrondi une fois
    return np.asarray((p.valeurs < bas - marge) | (p.valeurs > haut + marge), dtype=bool)


def chiffres(p: PolaireDispersee, loi: Any, graine: int) -> dict[str, Any]:
    """La polaire et son faisceau rapportés à la loi : une ligne du rapport (convention linéaire)."""
    cd = importer_cfd_dispersion()
    from cfd_dispersion.core.alea import vers_numpy

    c = p.polaire.code[COLONNE_VALEUR].to_numpy(dtype=float)
    v = p.valeurs
    mb, sb, mf, sf = moments(loi)
    mu = mb + mf * c
    sigma = np.sqrt(sb**2 + (c * sf) ** 2)
    ouvert = sigma > 0
    z = np.abs(v[:, ouvert] - mu[ouvert]) / sigma[ouvert]
    # Part attendue dans ±kσ : B et F tirés de leurs lois (OpenTURNS), aux mêmes points.
    with cd.graine_temporaire(graine):
        bt = vers_numpy(loi.biais.distribution.getSample(N_ATTENDU))[:, None]
        ft = vers_numpy(loi.fe.distribution.getSample(N_ATTENDU))[:, None]
    zt = np.abs(bt + ft * c[ouvert] - mu[ouvert]) / sigma[ouvert]
    ligne: dict[str, Any] = {
        "table": p.polaire.nom, "abscisse": p.polaire.axe, "courbes": p.polaire.n_courbes, "tirages": v.shape[0],
        "valeurs": int(v.size), "hors_support": int(np.count_nonzero(hors_support(p, loi))),
        "z_max": float(z.max()) if z.size else 0.0,
    }
    for k in (1, 2):
        ligne[f"dans_{k}sigma"] = float(np.mean(z <= k)) if z.size else 1.0
        ligne[f"attendu_{k}sigma"] = float(np.mean(zt <= k)) if zt.size else 1.0
    return ligne
