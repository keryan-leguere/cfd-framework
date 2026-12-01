"""Domaine de calcul N-D : figures des points calculés / manquants, et complétion multilinéaire.

Une étude CFD se lit comme une **grille produit** : chaque point de vol (PDV —
Mach, α, β, braquages…) prend un nombre fini de niveaux, et le domaine est le
produit de ces niveaux. La table de résultats n'en remplit qu'une partie : des
calculs n'ont pas convergé, d'autres n'ont jamais été lancés, une QOI manque sur
une ligne. Ce script répond à deux questions, en 2D comme en 5D ou 6D :

1. **Qu'est-ce qui a été calculé, qu'est-ce qui manque ?** — ``figures_domaine``
   écrit trois familles de figures *paper-ready* (SVG, via cfd-plot) :

   * ``01_synthese_pdv`` : par PDV et par niveau, la part de nœuds calculés,
     partiels (certaines QOIs seulement) et manquants ;
   * ``02_matrice_paires`` : pour chaque paire de PDV, le pourcentage de nœuds
     calculés dans chaque case (les autres PDV parcourus), les cases vides
     hachurées et la frontière du calculé tracée en trait épais ;
   * ``03_coupes_<x>_<y>_NN`` : des coupes 2D, une vignette par combinaison des
     autres PDV, chaque nœud marqué (disque = calculé, demi-disque = partiel,
     croix = manquant), le cadre du domaine et la zone où l'on peut interpoler
     (mailles dont les quatre coins sont calculés). Par défaut, seules les
     coupes incomplètes sont dessinées : en 6D, les coupes pleines se comptent
     par milliers et n'apprennent rien.

2. **Comment boucher les trous ?** — ``completer_domaine`` rend la grille
   complète, par interpolation / extrapolation **multilinéaire** :

   * une *passe* parcourt chaque axe ; le long de chaque ligne 1-D de la grille,
     un nœud manquant **encadré** par deux nœuds connus reçoit leur
     interpolation linéaire (en coordonnée physique, niveaux non uniformes
     compris). Sa valeur est la moyenne des estimations des axes qui
     l'encadrent, toutes mises à jour en fin de passe : le résultat ne dépend
     pas de l'ordre des PDV ;
   * quand plus rien n'est encadré, une passe d'**extrapolation** linéaire
     prolonge chaque ligne depuis ses deux nœuds connus les plus proches (un
     seul → constante), puis l'interpolation reprend ;
   * si les nœuds calculés forment un sous-produit (des niveaux entiers
     manquent, ou des blocs), le résultat est **exactement** l'interpolation
     multilinéaire de ce sous-produit ; un champ multilinéaire est reproduit
     exactement quel que soit le motif des trous. Hors de ces cas (trous
     épars), c'est une moyenne d'interpolations 1-D, à lire comme telle ;
   * colonnes ``origine`` (``calcul`` / ``interpole`` / ``extrapole``, la pire
     sur les QOIs) et ``passe`` (0 = calculé ; plus c'est grand, plus la valeur
     est loin des données). Si les QOIs n'ont pas toutes les mêmes trous :
     ``origine_<QOI>`` et ``passe_<QOI>`` en plus.

Usage
-----
Depuis Python ::

    from domaine_calcul import figures_domaine, completer_domaine

    PDV = ["Mach", "alpha", "beta", "DM", "DN"]
    QOIS = ["CA", "CN", "Cm"]
    figures_domaine(df, PDV, QOIS, sortie="FIGURES_DOMAINE",
                    coupe=("alpha", "Mach"),
                    libelles={"alpha": ("$\\\\alpha$", "°"), "beta": ("$\\\\beta$", "°")})
    complet = completer_domaine(df, PDV, QOIS)
    complet.to_csv("TABLE_COMPLETE.csv", index=False)

En ligne de commande ::

    python domaine_calcul.py RESULTATS.csv --pdv Mach alpha beta DM DN --qoi CA CN Cm \\
        --figures FIGURES_DOMAINE --coupe alpha Mach --completer TABLE_COMPLETE.csv
    python domaine_calcul.py --demo SORTIE_DEMO      # un cas 5D factice à trous

Options communes
----------------
``niveaux={"Mach": [...]}``
    Les niveaux d'un PDV, quand le domaine voulu dépasse ce que la table
    contient (un Mach jamais calculé doit apparaître comme manquant). Par
    défaut : les valeurs distinctes de la table. Une ligne hors de ces niveaux
    est écartée et signalée.
``groupes=["configuration"]``
    Colonnes *catégorielles* (configuration, propulsion ON/OFF…) : un domaine
    par valeur, mêmes niveaux pour tous, figures et complétion séparées. On
    n'interpole jamais à travers un groupe.
``decimales=9``
    Arrondi qui identifie un nœud (0,30000000000000004 et 0,3 sont le même).

Deux lignes sur un même nœud sont refusées : le message nomme les colonnes qui
les distinguent (souvent un PDV oublié, ou un groupe à déclarer).

Les autres colonnes (métadonnées) sont recopiées depuis la ligne calculée ; sur
un nœud créé, une colonne constante du groupe garde sa valeur, les autres
restent vides.

Dépendances : numpy, pandas, matplotlib ; ``cfd_plot`` s'il est installé (style
``paper``), sinon Matplotlib seul avec un style approchant. Ce fichier n'importe
pas ``cfd_doe`` : il se recopie tel quel à côté de ses données.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import warnings
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path
from typing import Any, Union

import numpy as np
import pandas as pd

try:  # cfd-plot est optionnel : le script doit tourner sans lui.
    import cfd_plot as _cp
except ImportError:  # pragma: no cover - dépend de l'environnement
    _cp = None

Libelle = Union[str, tuple[str, ...]]

#: Arrondi qui identifie un nœud (même règle que cfd-doe ``DECIMALES_NOEUD``).
DECIMALES = 9

# Okabe-Ito : lisible par les daltoniens, et chaque statut a aussi sa forme.
BLEU = "#0072B2"
ORANGE = "#E69F00"
VERMILLON = "#D55E00"
GRIS = "#7F7F7F"
BLEU_CLAIR = "#CFE3F2"

CALCUL, INTERPOLE, EXTRAPOLE = "calcul", "interpole", "extrapole"
_RANG_ORIGINE = {CALCUL: 0, INTERPOLE: 1, EXTRAPOLE: 2}

MANQUANT, PARTIEL, CALCULE = 0, 1, 2

# Style de repli sans cfd-plot (approche le profil « paper »).
_STYLE_REPLI: dict[str, Any] = {
    "font.family": "serif",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.labelsize": 10,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "legend.fontsize": 8.5,
    "legend.fancybox": False,
    "legend.edgecolor": "0.0",
    "figure.constrained_layout.use": True,
    "mathtext.fontset": "stix",
    "svg.fonttype": "path",
}


# ---------------------------------------------------------------------------
# Domaine : la grille produit et ce que la table y a mis
# ---------------------------------------------------------------------------


@dataclass
class Domaine:
    """La grille produit des PDV et les valeurs que la table y place.

    Tous les tableaux N-D sont indexés ``[i_pdv0, i_pdv1, …]`` dans l'ordre de
    ``pdv``.
    """

    pdv: tuple[str, ...]
    qois: tuple[str, ...]
    niveaux: dict[str, np.ndarray]
    valeurs: dict[str, np.ndarray]  # QOI -> tableau N-D, NaN = manquant
    lignes: np.ndarray  # indice de ligne dans le df (positionnel), -1 = aucun
    groupe: dict[str, Any] = field(default_factory=dict)
    n_hors_niveaux: int = 0
    n_pdv_vides: int = 0

    @property
    def forme(self) -> tuple[int, ...]:
        return tuple(len(self.niveaux[p]) for p in self.pdv)

    @property
    def n_noeuds(self) -> int:
        return int(np.prod(self.forme))

    @property
    def n_finis(self) -> np.ndarray:
        """Nombre de QOIs finies par nœud."""
        return sum(np.isfinite(v).astype(int) for v in self.valeurs.values())  # type: ignore[return-value]

    @property
    def statut(self) -> np.ndarray:
        """``CALCULE`` (toutes les QOIs), ``PARTIEL`` (certaines) ou ``MANQUANT``."""
        n = self.n_finis
        s = np.full(self.forme, PARTIEL, dtype=np.int8)
        s[n == 0] = MANQUANT
        s[n == len(self.qois)] = CALCULE
        return s

    def compte(self) -> dict[str, int]:
        s = self.statut
        return {
            "noeuds": self.n_noeuds,
            "calcules": int((s == CALCULE).sum()),
            "partiels": int((s == PARTIEL).sum()),
            "manquants": int((s == MANQUANT).sum()),
        }

    def nom(self) -> str:
        """Le groupe en clair (vide sans groupe)."""
        return ", ".join(f"{k} = {v}" for k, v in self.groupe.items())

    def resume(self) -> str:
        c = self.compte()
        pct = 100.0 * c["calcules"] / max(c["noeuds"], 1)
        dims = " × ".join(f"{p} ({len(self.niveaux[p])})" for p in self.pdv)
        tete = f"[{self.nom()}] " if self.groupe else ""
        texte = (
            f"{tete}{len(self.pdv)}D : {dims} = {c['noeuds']} nœuds — "
            f"{c['calcules']} calculés ({pct:.1f} %), {c['partiels']} partiels, "
            f"{c['manquants']} manquants"
        )
        if self.n_hors_niveaux:
            texte += f" ; {self.n_hors_niveaux} ligne(s) hors niveaux écartée(s)"
        if self.n_pdv_vides:
            texte += f" ; {self.n_pdv_vides} ligne(s) à PDV vide écartée(s)"
        return texte


def _arrondir(x: np.ndarray, decimales: int) -> np.ndarray:
    r = np.round(np.asarray(x, dtype=float), decimales)
    return r + 0.0  # −0 → +0 : un seul nœud


def _niveaux(
    df: pd.DataFrame,
    pdv: Sequence[str],
    niveaux: Mapping[str, Sequence[float]] | None,
    decimales: int,
) -> dict[str, np.ndarray]:
    inconnus = set(niveaux or {}) - set(pdv)
    if inconnus:
        raise ValueError(f"niveaux= nomme {sorted(inconnus)}, qui ne sont pas des PDV {list(pdv)}.")
    sortie: dict[str, np.ndarray] = {}
    for p in pdv:
        if niveaux and p in niveaux:
            v = _arrondir(np.asarray(list(niveaux[p]), dtype=float), decimales)
        else:
            v = _arrondir(pd.to_numeric(df[p], errors="coerce").dropna().to_numpy(), decimales)
        v = np.unique(v[np.isfinite(v)])
        if v.size == 0:
            raise ValueError(f"Le PDV {p!r} n'a aucun niveau numérique.")
        sortie[p] = v
    return sortie


def _verifier_colonnes(
    df: pd.DataFrame, pdv: Sequence[str], qois: Sequence[str], groupes: Sequence[str]
) -> None:
    if not pdv:
        raise ValueError("Il faut au moins un PDV.")
    if not qois:
        raise ValueError("Il faut au moins une QOI.")
    tout = [*pdv, *qois, *groupes]
    doublons = sorted({c for c in tout if tout.count(c) > 1})
    if doublons:
        raise ValueError(f"Colonnes déclarées deux fois (PDV / QOI / groupe) : {doublons}.")
    absentes = [c for c in tout if c not in df.columns]
    if absentes:
        raise ValueError(
            f"Colonnes absentes du DataFrame : {absentes}. Colonnes présentes : {list(df.columns)}."
        )
    for c in [*pdv, *qois]:
        if not pd.api.types.is_numeric_dtype(df[c]):
            conv = pd.to_numeric(df[c], errors="coerce")
            if conv.isna().sum() > df[c].isna().sum():
                raise ValueError(
                    f"La colonne {c!r} n'est pas numérique (exemple : {df[c].dropna().iloc[0]!r})."
                )


def _colonnes_qui_separent(df: pd.DataFrame, positions: np.ndarray, exclues: set[str]) -> list[str]:
    sous = df.iloc[positions]
    return [c for c in df.columns if c not in exclues and sous[c].astype(str).nunique() > 1]


def _domaine_d_un_bloc(
    df: pd.DataFrame,
    positions: np.ndarray,
    pdv: Sequence[str],
    qois: Sequence[str],
    niveaux: dict[str, np.ndarray],
    groupe: dict[str, Any],
    decimales: int,
) -> Domaine:
    """Place les lignes ``positions`` du df sur la grille."""
    forme = tuple(len(niveaux[p]) for p in pdv)
    coord = (
        np.column_stack(
            [
                _arrondir(
                    pd.to_numeric(df[p].iloc[positions], errors="coerce").to_numpy(), decimales
                )
                for p in pdv
            ]
        )
        if len(positions)
        else np.zeros((0, len(pdv)))
    )
    vides = ~np.isfinite(coord).all(axis=1)
    idx = np.zeros(coord.shape, dtype=int)
    sur_grille = ~vides
    for k, p in enumerate(pdv):
        lv = niveaux[p]
        i = np.clip(np.searchsorted(lv, coord[:, k]), 0, len(lv) - 1)
        egal = np.isfinite(coord[:, k]) & (lv[i] == coord[:, k])
        idx[:, k] = i
        sur_grille &= egal
    n_hors = int((~vides & ~sur_grille).sum())
    pos = positions[sur_grille]
    plat = (
        np.ravel_multi_index(tuple(idx[sur_grille].T), forme)
        if pos.size
        else np.zeros(0, dtype=int)
    )

    uniques, inverse, nombre = np.unique(plat, return_inverse=True, return_counts=True)
    if (nombre > 1).any():
        k = int(np.argmax(nombre > 1))
        fautives = pos[inverse == k]
        noeud = np.unravel_index(uniques[k], forme)
        coord_txt = ", ".join(f"{p} = {niveaux[p][i]:g}" for p, i in zip(pdv, noeud))
        separent = _colonnes_qui_separent(df, fautives, set(qois))
        aide = (
            f" Elles diffèrent par {separent} : un PDV ou un groupe (groupes=) à déclarer ?"
            if separent
            else " Elles sont identiques : supprimer les doublons (df.drop_duplicates())."
        )
        raise ValueError(
            f"{int((nombre > 1).sum())} nœud(s) portent plusieurs lignes, dont {coord_txt} "
            f"(lignes {list(df.index[fautives])}).{aide}"
        )

    lignes = np.full(forme, -1, dtype=np.int64)
    lignes.ravel()[plat] = pos
    valeurs: dict[str, np.ndarray] = {}
    for q in qois:
        v = np.full(int(np.prod(forme)), np.nan)
        v[plat] = pd.to_numeric(df[q].iloc[pos], errors="coerce").to_numpy(dtype=float)
        v[~np.isfinite(v)] = np.nan  # ±inf = pas un résultat
        valeurs[q] = v.reshape(forme)
    return Domaine(
        pdv=tuple(pdv),
        qois=tuple(qois),
        niveaux=niveaux,
        valeurs=valeurs,
        lignes=lignes,
        groupe=groupe,
        n_hors_niveaux=n_hors,
        n_pdv_vides=int(vides.sum()),
    )


def construire_domaines(
    df: pd.DataFrame,
    pdv: Sequence[str],
    qois: Sequence[str],
    *,
    niveaux: Mapping[str, Sequence[float]] | None = None,
    groupes: Sequence[str] | None = None,
    decimales: int = DECIMALES,
) -> list[Domaine]:
    """Un ``Domaine`` par groupe (un seul sans ``groupes``), mêmes niveaux pour tous."""
    groupes = list(groupes or [])
    pdv, qois = list(pdv), list(qois)
    _verifier_colonnes(df, pdv, qois, groupes)
    lv = _niveaux(df, pdv, niveaux, decimales)
    toutes = np.arange(len(df))
    if not groupes:
        blocs: list[tuple[dict[str, Any], np.ndarray]] = [({}, toutes)]
    else:
        cles = df[groupes].astype(object).where(df[groupes].notna(), None)
        blocs = []
        for valeur, sous in pd.DataFrame(
            {"_pos": toutes, **{g: cles[g].to_numpy() for g in groupes}}
        ).groupby(groupes, sort=True, dropna=False):
            valeur = valeur if isinstance(valeur, tuple) else (valeur,)
            blocs.append((dict(zip(groupes, valeur)), sous["_pos"].to_numpy()))
    domaines = [_domaine_d_un_bloc(df, pos, pdv, qois, lv, g, decimales) for g, pos in blocs]
    for d in domaines:
        if d.n_hors_niveaux:
            warnings.warn(
                f"{d.n_hors_niveaux} ligne(s) {('[' + d.nom() + '] ') if d.groupe else ''}"
                "ont un PDV hors des niveaux déclarés : écartées.",
                stacklevel=2,
            )
    return domaines


def construire_domaine(
    df: pd.DataFrame,
    pdv: Sequence[str],
    qois: Sequence[str],
    *,
    niveaux: Mapping[str, Sequence[float]] | None = None,
    decimales: int = DECIMALES,
) -> Domaine:
    """Le domaine d'une table sans groupe."""
    return construire_domaines(df, pdv, qois, niveaux=niveaux, decimales=decimales)[0]


# ---------------------------------------------------------------------------
# Complétion multilinéaire : balayage 1-D par axe
# ---------------------------------------------------------------------------


def _voisins_connus(connu: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Par ligne, l'indice du dernier connu ≤ j (−1 sinon) et du premier connu ≥ j (n sinon)."""
    n = connu.shape[1]
    j = np.arange(n)
    prec = np.maximum.accumulate(np.where(connu, j, -1), axis=1)
    suiv = np.minimum.accumulate(np.where(connu, j, n)[:, ::-1], axis=1)[:, ::-1]
    return prec, suiv


def _prendre(v: np.ndarray, i: np.ndarray) -> np.ndarray:
    return np.take_along_axis(v, np.clip(i, 0, v.shape[1] - 1), axis=1)


def _estimer_lignes(v: np.ndarray, x: np.ndarray, mode: str) -> np.ndarray:
    """Estimation 1-D des inconnues de chaque ligne de ``v`` (L × n) ; NaN où impossible.

    ``mode`` : ``"interpolation"`` (inconnue encadrée par deux connues),
    ``"lineaire"`` (inconnue d'un seul côté, droite par les deux connues les
    plus proches) ou ``"constante"`` (ligne n'ayant qu'une connue).
    """
    connu = np.isfinite(v)
    n = v.shape[1]
    est = np.full(v.shape, np.nan)
    prec, suiv = _voisins_connus(connu)
    xj = np.broadcast_to(x, v.shape)

    def _lineaire(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        """Droite passant par les nœuds a et b de chaque ligne, évaluée en x."""
        va, vb = _prendre(v, a), _prendre(v, b)
        xa, xb = x[np.clip(a, 0, n - 1)], x[np.clip(b, 0, n - 1)]
        with np.errstate(invalid="ignore", divide="ignore"):
            droite: np.ndarray = va + (xj - xa) * (vb - va) / (xb - xa)
            return droite

    if mode == "interpolation":
        ok = ~connu & (prec >= 0) & (suiv < n)
        est[ok] = _lineaire(prec, suiv)[ok]
        return est

    # Côté bas : aucun connu avant ; a = premier connu, b = le connu suivant.
    bas = ~connu & (prec < 0) & (suiv < n)
    b_bas = np.where(suiv + 1 < n, _prendre(suiv, suiv + 1), n)
    # Côté haut : aucun connu après ; a = dernier connu, b = le connu précédent.
    haut = ~connu & (suiv >= n) & (prec >= 0)
    b_haut = np.where(prec - 1 >= 0, _prendre(prec, prec - 1), -1)
    for masque, a, b, deux in ((bas, suiv, b_bas, b_bas < n), (haut, prec, b_haut, b_haut >= 0)):
        if masque.any():
            garde = masque & (deux if mode == "lineaire" else ~deux)
            val = _lineaire(a, b) if mode == "lineaire" else _prendre(v, a)
            est[garde] = val[garde]
    return est


def _passe(
    valeurs: np.ndarray, coords: Sequence[np.ndarray], mode: str
) -> tuple[np.ndarray, np.ndarray]:
    """Une passe sur tous les axes : (somme des estimations, nombre d'estimations) par nœud."""
    somme = np.zeros(valeurs.shape)
    nombre = np.zeros(valeurs.shape, dtype=int)
    for k, x in enumerate(coords):
        if valeurs.shape[k] < 2:
            continue  # un seul niveau : rien à estimer le long de cet axe
        vk = np.moveaxis(valeurs, k, -1)
        forme = vk.shape
        est = _estimer_lignes(vk.reshape(-1, forme[-1]), x, mode).reshape(forme)
        est = np.moveaxis(est, -1, k)
        ok = np.isfinite(est)
        somme[ok] += est[ok]
        nombre[ok] += 1
    return somme, nombre


def completer_tableau(
    valeurs: np.ndarray,
    coords: Sequence[np.ndarray],
    *,
    extrapoler: bool = True,
    max_passes: int | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Complète un tableau N-D (NaN = manquant) sur la grille ``coords``.

    Renvoie (valeurs complétées, origine 0/1/2 = calcul/interpolé/extrapolé,
    numéro de passe). Les trous qu'aucune passe n'atteint restent NaN
    (``extrapoler=False``, ou un tableau entièrement vide).
    """
    v = np.array(valeurs, dtype=float, copy=True)
    if v.ndim != len(coords):
        raise ValueError(f"{v.ndim} axes pour {len(coords)} grilles.")
    origine = np.zeros(v.shape, dtype=np.int8)
    passe = np.zeros(v.shape, dtype=np.int32)
    if not np.isfinite(v).any():
        return v, origine, passe
    p = 0
    while not np.isfinite(v).all():
        if max_passes is not None and p >= max_passes:
            break
        p += 1
        # Priorité : interpoler ; sinon extrapoler par une droite ; une
        # constante seulement quand plus aucune ligne n'a deux nœuds connus
        # (moyennée avec une droite exacte, elle fausserait le résultat).
        modes = ("interpolation", "lineaire", "constante") if extrapoler else ("interpolation",)
        trouve = None
        for mode in modes:
            somme, nombre = _passe(v, coords, mode)
            if (nombre > 0).any():
                trouve = mode
                break
        if trouve is None:
            break
        code = 1 if trouve == "interpolation" else 2
        nouveau = (nombre > 0) & ~np.isfinite(v)
        v[nouveau] = somme[nouveau] / nombre[nouveau]
        origine[nouveau] = code
        passe[nouveau] = p
    return v, origine, passe


def completer_domaine(
    df: pd.DataFrame,
    pdv: Sequence[str],
    qois: Sequence[str],
    *,
    niveaux: Mapping[str, Sequence[float]] | None = None,
    groupes: Sequence[str] | None = None,
    extrapoler: bool = True,
    max_passes: int | None = None,
    decimales: int = DECIMALES,
    verbeux: bool = True,
) -> pd.DataFrame:
    """La grille produit complète, QOIs interpolées / extrapolées en multilinéaire.

    Une ligne par nœud (et par groupe), PDV aux niveaux arrondis, colonnes
    ``origine`` / ``passe`` (+ ``origine_<QOI>`` / ``passe_<QOI>`` si les QOIs
    n'ont pas les mêmes trous), métadonnées recopiées.
    """
    groupes = list(groupes or [])
    domaines = construire_domaines(
        df, pdv, qois, niveaux=niveaux, groupes=groupes, decimales=decimales
    )
    autres = [c for c in df.columns if c not in {*pdv, *qois, *groupes}]
    morceaux = []
    for d in domaines:
        coords = [d.niveaux[p] for p in d.pdv]
        grille = np.meshgrid(*coords, indexing="ij")
        sortie = pd.DataFrame({p: g.ravel() for p, g in zip(d.pdv, grille)})
        for g, val in d.groupe.items():
            sortie.insert(0, g, val)
        origines, passes = {}, {}
        for q in d.qois:
            v, o, ps = completer_tableau(
                d.valeurs[q], coords, extrapoler=extrapoler, max_passes=max_passes
            )
            sortie[q] = v.ravel()
            origines[q], passes[q] = o.ravel(), ps.ravel()
        pire = np.max(np.vstack(list(origines.values())), axis=0)
        noms = np.array([CALCUL, INTERPOLE, EXTRAPOLE], dtype=object)
        sortie["origine"] = noms[pire]
        sortie.loc[sortie[list(d.qois)].isna().any(axis=1), "origine"] = "trou"
        sortie["passe"] = np.max(np.vstack(list(passes.values())), axis=0)
        if any(not np.array_equal(origines[q], pire) for q in d.qois):
            for q in d.qois:
                sortie[f"origine_{q}"] = noms[origines[q]]
                sortie.loc[sortie[q].isna(), f"origine_{q}"] = "trou"
                sortie[f"passe_{q}"] = passes[q]
        # Métadonnées : ligne source si elle existe, sinon constante du groupe.
        lignes = d.lignes.ravel()
        existe = lignes >= 0
        sous = df.iloc[d.lignes[d.lignes >= 0]]
        for c in autres:
            col = pd.Series(df[c].to_numpy()[np.where(existe, lignes, 0)], dtype=df[c].dtype)
            if pd.api.types.is_integer_dtype(col) and not existe.all():
                col = col.astype("Int64")  # un entier reste entier malgré les trous
            constante: Any = sous[c].dropna().unique() if len(sous) else []
            if len(constante) == 1 and sous[c].notna().all():
                remplissage = constante[0]
                col = col.where(existe, remplissage)
            else:
                col = col.where(existe)
            sortie[c] = col.array
        morceaux.append(sortie)
        if verbeux:
            n = sortie["origine"].value_counts()
            print(
                f"{d.resume()}\n  → complété : {n.get(CALCUL, 0)} calculés, {n.get(INTERPOLE, 0)} interpolés, "
                f"{n.get(EXTRAPOLE, 0)} extrapolés, {n.get('trou', 0)} trous ; "
                f"{int(sortie['passe'].max())} passe(s)"
            )
    return pd.concat(morceaux, ignore_index=True)


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------


@contextmanager
def _style(profil: str) -> Iterator[None]:
    import matplotlib as mpl

    if _cp is not None:
        with _cp.style_context(profil), mpl.rc_context({"svg.fonttype": "path"}):
            yield
    else:
        with mpl.rc_context(_STYLE_REPLI):  # type: ignore[arg-type]
            yield


def _titre(ax: Any, texte: str, sous_titre: str | None = None, **kw: Any) -> None:
    if _cp is not None:
        _cp.set_title(ax, texte, **kw)
        if sous_titre:
            _cp.set_subtitle(ax, sous_titre, fontsize=kw.get("fontsize", 10) - 1)
    else:
        ax.set_title(texte if not sous_titre else f"{texte}\n{sous_titre}", **kw)


def _super_titre(fig: Any, texte: str, sous_titre: str | None) -> None:
    complet = texte if not sous_titre else f"{texte}\n{sous_titre}"
    if _cp is not None:
        _cp.set_suptitle(fig, complet, fontsize=12)
    else:
        fig.suptitle(complet, fontsize=12)


def _enregistrer(fig: Any, base: Path, formats: Sequence[str]) -> list[Path]:
    import matplotlib.pyplot as plt

    base.parent.mkdir(parents=True, exist_ok=True)
    try:
        if _cp is not None:
            # save_figure compose avec Path.with_suffix : le nom de base est
            # déjà débarrassé de ses points par _nom_fichier.
            return list(_cp.save_figure(fig, base, formats=formats))
        fichiers = []
        for f in formats:
            chemin = base.parent / f"{base.name}.{f}"
            fig.savefig(chemin, format=f, bbox_inches="tight")
            fichiers.append(chemin)
        return fichiers
    finally:
        plt.close(fig)


def _nom_fichier(texte: str) -> str:
    """Un nom sans point ni espace (``save_figure`` couperait au dernier point)."""
    t = re.sub(r"[^0-9A-Za-z_-]+", "_", texte.replace("-", "m").replace(".", "p"))
    return t.strip("_") or "x"


def _nombre(x: float) -> str:
    """Virgule décimale, moins typographique, zéros inutiles ôtés."""
    t = f"{x:.6g}"
    if "e" not in t and "." in t:
        t = t.rstrip("0").rstrip(".")
    if t in ("-0", ""):
        t = "0"
    return t.replace("-", "−").replace(".", ",")


def _libelle(p: str, libelles: Mapping[str, Libelle] | None) -> tuple[str, str]:
    """(nom, unité) d'un PDV."""
    lib = (libelles or {}).get(p, p)
    if isinstance(lib, tuple):
        return str(lib[0]), str(lib[1]) if len(lib) > 1 else ""
    return str(lib), ""


def _etiquette_axe(p: str, libelles: Mapping[str, Libelle] | None) -> str:
    nom, unite = _libelle(p, libelles)
    return f"{nom} ({unite})" if unite else nom


def _valeur_pdv(p: str, v: float, libelles: Mapping[str, Libelle] | None) -> str:
    nom, unite = _libelle(p, libelles)
    sep = "" if unite in ("°", "%") else " "
    return f"{nom} = {_nombre(v)}{sep + unite if unite else ''}"


def _pct(x: float) -> str:
    return f"{_nombre(round(x, 1))} %"


def _ticks_categoriels(ax: Any, axe: str, valeurs: np.ndarray, montrer: bool = True) -> None:
    n = len(valeurs)
    pas = max(1, math.ceil(n / 12))
    pos = np.arange(0, n, pas)
    etiquettes = [_nombre(valeurs[i]) for i in pos] if montrer else []
    if axe == "x":
        ax.set_xticks(pos)
        ax.set_xticks(np.arange(n), minor=True)
        ax.set_xticklabels(
            etiquettes, rotation=90 if n > 6 or max(map(len, etiquettes or [""])) > 4 else 0
        )
        if not montrer:
            ax.tick_params(axis="x", labelbottom=False)
    else:
        ax.set_yticks(pos)
        ax.set_yticks(np.arange(n), minor=True)
        ax.set_yticklabels(etiquettes)
        if not montrer:
            ax.tick_params(axis="y", labelleft=False)
    ax.tick_params(which="minor", length=0)


def _segments_frontiere(
    masque: np.ndarray, xb: np.ndarray, yb: np.ndarray
) -> list[list[tuple[float, float]]]:
    """Arêtes séparant les cellules ``masque[ix, iy]`` vraies des fausses (ou du bord).

    ``xb``/``yb`` sont les bords des cellules (n + 1 valeurs).
    """
    m = np.pad(masque.astype(bool), 1, constant_values=False)
    segs: list[list[tuple[float, float]]] = []
    verticales = m[:-1, 1:-1] != m[1:, 1:-1]  # (nx + 1, ny)
    for i, j in zip(*np.nonzero(verticales)):
        segs.append([(xb[i], yb[j]), (xb[i], yb[j + 1])])
    horizontales = m[1:-1, :-1] != m[1:-1, 1:]  # (nx, ny + 1)
    for i, j in zip(*np.nonzero(horizontales)):
        segs.append([(xb[i], yb[j]), (xb[i + 1], yb[j])])
    return segs


def _legende_figure(fig: Any, poignees: list[Any], ncol: int) -> None:
    try:
        fig.legend(handles=poignees, loc="outside lower center", ncol=ncol, frameon=False)
    except (ValueError, TypeError):  # Matplotlib < 3.7
        fig.legend(
            handles=poignees,
            loc="upper center",
            ncol=ncol,
            frameon=False,
            bbox_to_anchor=(0.5, 0.0),
        )


def _poignees(
    partiels: bool, zone: bool = False, cadre: bool = False, barres: bool = False
) -> list[Any]:
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    h: list[Any]

    if barres:
        h = [Patch(facecolor=BLEU, edgecolor="black", linewidth=0.5, label="Calculé")]
        if partiels:
            h.append(
                Patch(
                    facecolor=ORANGE,
                    edgecolor="black",
                    linewidth=0.5,
                    label="Partiel (QOIs incomplètes)",
                )
            )
        h.append(
            Patch(
                facecolor="white",
                edgecolor=VERMILLON,
                hatch="////",
                linewidth=0.5,
                label="Manquant",
            )
        )
        return h
    h = [Line2D([], [], ls="", marker="o", ms=5, mfc=BLEU, mec=BLEU, label="Calculé")]
    if partiels:
        h.append(
            Line2D(
                [],
                [],
                ls="",
                marker="o",
                ms=5,
                mfc=ORANGE,
                mec=ORANGE,
                fillstyle="left",
                markerfacecoloralt="white",
                label="Partiel",
            )
        )
    h.append(Line2D([], [], ls="", marker="x", ms=5, mew=1.2, color=VERMILLON, label="Manquant"))
    if zone:
        h.append(
            Patch(
                facecolor=BLEU_CLAIR,
                edgecolor=BLEU,
                linewidth=1.4,
                label="Interpolable (maille complète)",
            )
        )
    if cadre:
        h.append(Line2D([], [], color="black", ls="--", lw=1.0, label="Domaine"))
    return h


def _sous_titre_compte(d: Domaine) -> str:
    c = d.compte()
    txt = f"{c['noeuds']} nœuds — {c['calcules']} calculés ({_pct(100 * c['calcules'] / max(c['noeuds'], 1))})"
    if c["partiels"]:
        txt += f", {c['partiels']} partiels"
    txt += f", {c['manquants']} manquants"
    return txt


def _figure_synthese(d: Domaine, libelles: Mapping[str, Libelle] | None, titre: str) -> Any:
    import matplotlib.pyplot as plt

    s = d.statut
    n = len(d.pdv)
    ncol = min(3, n)
    nlig = math.ceil(n / ncol)
    fig, axes = plt.subplots(nlig, ncol, figsize=(2.9 * ncol, 2.5 * nlig + 0.6), squeeze=False)
    partiels = bool((s == PARTIEL).any())
    for k, p in enumerate(d.pdv):
        ax = axes.flat[k]
        autres = tuple(i for i in range(n) if i != k)
        par_niveau = d.n_noeuds / len(d.niveaux[p])
        calc = 100 * (s == CALCULE).sum(axis=autres) / par_niveau
        part = 100 * (s == PARTIEL).sum(axis=autres) / par_niveau
        manq = 100 - calc - part
        x = np.arange(len(d.niveaux[p]))
        ax.bar(x, calc, width=0.8, color=BLEU, edgecolor="black", linewidth=0.4)
        ax.bar(x, part, bottom=calc, width=0.8, color=ORANGE, edgecolor="black", linewidth=0.4)
        ax.bar(
            x,
            manq,
            bottom=calc + part,
            width=0.8,
            color="white",
            edgecolor=VERMILLON,
            hatch="////",
            linewidth=0.4,
        )
        ax.bar(
            x, np.full_like(calc, 100.0), width=0.8, fill=False, edgecolor="black", linewidth=0.6
        )
        ax.set_ylim(0, 100)
        ax.set_xlim(-0.6, len(x) - 0.4)
        _ticks_categoriels(ax, "x", d.niveaux[p])
        ax.set_xlabel(_etiquette_axe(p, libelles))
        if k % ncol == 0:
            ax.set_ylabel("Nœuds (%)")
        else:
            ax.tick_params(axis="y", labelleft=False)
        ax.tick_params(axis="x", which="minor", bottom=False, top=False)
        nom, _ = _libelle(p, libelles)
        _titre(ax, nom, f"{len(x)} niveaux, {int(par_niveau)} nœuds chacun", fontsize=10)
    for ax in list(axes.flat)[n:]:
        ax.set_visible(False)
    _super_titre(fig, titre, _sous_titre_compte(d))
    _legende_figure(fig, _poignees(partiels, barres=True), ncol=3)
    return fig


def _figure_matrice(
    d: Domaine, libelles: Mapping[str, Libelle] | None, titre: str, cmap: str
) -> Any:
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection, PatchCollection
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch, Rectangle

    s = d.statut
    n = len(d.pdv)
    cote = 1.55 if n <= 4 else 1.3
    fig, axes = plt.subplots(n, n, figsize=(cote * n + 1.0, cote * n + 0.9), squeeze=False)
    calc = (s == CALCULE).astype(float)
    part = (s == PARTIEL).astype(float)
    image = None
    for i in range(n):
        for j in range(n):
            ax = axes[i, j]
            if j > i:
                ax.set_axis_off()
                continue
            pj, pi = d.pdv[j], d.pdv[i]
            nj, ni = len(d.niveaux[pj]), len(d.niveaux[pi])
            if i == j:
                autres = tuple(k for k in range(n) if k != i)
                c = 100 * calc.mean(axis=autres) if autres else 100 * calc
                p = 100 * part.mean(axis=autres) if autres else 100 * part
                x = np.arange(nj)
                ax.bar(x, c, width=0.8, color=BLEU, linewidth=0)
                ax.bar(x, p, bottom=c, width=0.8, color=ORANGE, linewidth=0)
                ax.bar(
                    x,
                    100 - c - p,
                    bottom=c + p,
                    width=0.8,
                    color="white",
                    edgecolor=VERMILLON,
                    hatch="////",
                    linewidth=0,
                )
                ax.bar(
                    x, np.full(nj, 100.0), width=0.8, fill=False, edgecolor="black", linewidth=0.4
                )
                ax.set_ylim(0, 100)
                ax.set_xlim(-0.5, nj - 0.5)
                ax.set_yticks([0, 50, 100])
                ax.tick_params(
                    axis="y",
                    which="both",
                    left=False,
                    right=True,
                    labelleft=False,
                    labelright=(i == 0),
                )
                ax.tick_params(axis="y", which="minor", right=False)
                nom, _ = _libelle(pi, libelles)
                _titre(ax, nom, fontsize=9.5)
            else:
                autres = tuple(k for k in range(n) if k not in (i, j))
                # j < i : les axes restants sont dans l'ordre (j, i) → frac[ix sur pj, iy sur pi]
                frac = 100 * calc.mean(axis=autres) if autres else 100 * calc
                xb, yb = np.arange(nj + 1) - 0.5, np.arange(ni + 1) - 0.5
                image = ax.pcolormesh(
                    xb,
                    yb,
                    frac.T,
                    cmap=cmap,
                    vmin=0,
                    vmax=100,
                    edgecolors="white",
                    linewidth=0.3,
                    rasterized=False,
                )
                vides = [
                    Rectangle((a - 0.5, b - 0.5), 1, 1) for a, b in zip(*np.nonzero(frac == 0))
                ]
                if vides:
                    ax.add_collection(
                        PatchCollection(
                            vides,
                            facecolor="white",
                            edgecolor=VERMILLON,
                            hatch="xxxx",
                            linewidth=0,
                            zorder=2,
                        )
                    )
                segs = _segments_frontiere(frac > 0, xb, yb)
                if segs:
                    ax.add_collection(
                        LineCollection(
                            segs, colors="black", linewidths=1.4, zorder=3, capstyle="projecting"
                        )
                    )
                pleins = _segments_frontiere(frac >= 100 - 1e-9, xb, yb)
                if pleins and (frac < 100 - 1e-9).any():
                    ax.add_collection(
                        LineCollection(
                            pleins, colors=BLEU, linewidths=0.9, linestyles=(0, (2, 1)), zorder=3
                        )
                    )
                ax.set_xlim(-0.5, nj - 0.5)
                ax.set_ylim(-0.5, ni - 0.5)
                _ticks_categoriels(ax, "y", d.niveaux[pi], montrer=(j == 0))
                if j == 0:
                    ax.set_ylabel(_etiquette_axe(pi, libelles))
            _ticks_categoriels(ax, "x", d.niveaux[pj], montrer=(i == n - 1))
            if i == n - 1:
                ax.set_xlabel(_etiquette_axe(pj, libelles))
    # Légende et barre de couleur dans le triangle supérieur vide.
    coin = axes[0, n - 1]
    if image is not None:
        cax = coin.inset_axes([0.05, 0.62, 0.9, 0.13])
        barre = fig.colorbar(image, cax=cax, orientation="horizontal", ticks=[0, 25, 50, 75, 100])
        barre.set_label("Nœuds calculés (%)", fontsize=9)
        barre.ax.xaxis.set_label_position("top")
        barre.ax.tick_params(labelsize=8)
        barre.outline.set_linewidth(0.6)
    poignees = [
        Patch(
            facecolor="white",
            edgecolor=VERMILLON,
            hatch="xxxx",
            linewidth=0.5,
            label="Aucun nœud calculé",
        ),
        Line2D([], [], color="black", lw=1.4, label="Frontière du calculé"),
        Line2D([], [], color=BLEU, lw=0.9, ls=(0, (2, 1)), label="Frontière du 100 %"),
        Patch(facecolor=BLEU, label="Diagonale : calculé"),
    ]
    if (s == PARTIEL).any():
        poignees.append(Patch(facecolor=ORANGE, label="Diagonale : partiel"))
    coin.legend(
        handles=poignees,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.5),
        fontsize=7.5,
        frameon=False,
        borderaxespad=0,
    )
    _super_titre(fig, titre, _sous_titre_compte(d))
    return fig


def _figures_coupes(
    d: Domaine,
    coupe: tuple[str, str],
    libelles: Mapping[str, Libelle] | None,
    titre: str,
    *,
    max_vignettes: int,
    seulement_incompletes: bool,
    filtre: Mapping[str, Any] | None,
    max_pages: int,
) -> Iterator[tuple[int, Any]]:
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Rectangle
    from matplotlib.ticker import FuncFormatter

    px, py = coupe
    for p in coupe:
        if p not in d.pdv:
            raise ValueError(f"coupe= nomme {p!r}, qui n'est pas un PDV {list(d.pdv)}.")
    if px == py:
        raise ValueError("coupe= doit nommer deux PDV différents.")
    ix, iy = d.pdv.index(px), d.pdv.index(py)
    autres = [k for k in range(len(d.pdv)) if k not in (ix, iy)]
    s = np.moveaxis(d.statut, (ix, iy), (0, 1))  # s[ix, iy, autres…]
    x, y = d.niveaux[px], d.niveaux[py]

    # Filtre : restreindre les PDV figés à certaines valeurs.
    choix: list[np.ndarray] = []
    for k in autres:
        p = d.pdv[k]
        tous = np.arange(len(d.niveaux[p]))
        if filtre and p in filtre:
            voulu = np.atleast_1d(np.asarray(filtre[p], dtype=float))
            garde = np.isin(np.round(d.niveaux[p], DECIMALES), np.round(voulu, DECIMALES))
            if not garde.any():
                raise ValueError(
                    f"filtre[{p!r}] = {filtre[p]!r} ne tombe sur aucun niveau {list(d.niveaux[p])}."
                )
            tous = tous[garde]
        choix.append(tous)
    if filtre:
        inconnus = set(filtre) - {d.pdv[k] for k in autres}
        if inconnus:
            raise ValueError(
                f"filtre= nomme {sorted(inconnus)} : seuls les PDV hors coupe se filtrent."
            )

    vignettes, completes = [], 0
    for combi in product(*choix):
        tranche = s[(slice(None), slice(None), *combi)]
        if seulement_incompletes and (tranche == CALCULE).all():
            completes += 1
            continue
        vignettes.append((combi, tranche))
    total = len(vignettes) + completes
    if not vignettes:
        print(f"  coupes {px} × {py} : les {total} coupes sont complètes, aucune planche.")
        return
    pages = math.ceil(len(vignettes) / max_vignettes)
    if pages > max_pages:
        warnings.warn(
            f"coupes {px} × {py} : {len(vignettes)} coupes incomplètes = {pages} planches ; seules les "
            f"{max_pages} premières sont écrites. Restreindre avec filtre={{pdv: valeurs}} ou max_pages=.",
            stacklevel=3,
        )
        pages = max_pages
    partiels = bool((d.statut == PARTIEL).any())
    dx = (x[-1] - x[0]) if len(x) > 1 else 1.0
    dy = (y[-1] - y[0]) if len(y) > 1 else 1.0
    for page in range(pages):
        lot = vignettes[page * max_vignettes : (page + 1) * max_vignettes]
        ncol = min(len(lot), 4 if max_vignettes > 9 else 3)
        nlig = math.ceil(len(lot) / ncol)
        fig, axes = plt.subplots(
            nlig,
            ncol,
            figsize=(2.55 * ncol + 0.4, 2.35 * nlig + 1.0),
            squeeze=False,
            sharex=True,
            sharey=True,
        )
        for a, (combi, tranche) in enumerate(lot):
            ax = axes.flat[a]
            # Zone interpolable : mailles dont les 4 coins sont calculés.
            if len(x) > 1 and len(y) > 1:
                c = tranche == CALCULE
                maille = c[:-1, :-1] & c[1:, :-1] & c[:-1, 1:] & c[1:, 1:]
                if maille.any():
                    ax.pcolormesh(
                        x,
                        y,
                        np.where(maille, 1.0, np.nan).T,
                        cmap=_uni(BLEU_CLAIR),
                        vmin=0,
                        vmax=1,
                        zorder=0,
                        linewidth=0,
                    )
                    ax.add_collection(
                        LineCollection(
                            _segments_frontiere(maille, x, y),
                            colors=BLEU,
                            linewidths=1.4,
                            zorder=1,
                            capstyle="projecting",
                        )
                    )
            ax.add_patch(
                Rectangle(
                    (x[0], y[0]),
                    x[-1] - x[0],
                    y[-1] - y[0],
                    fill=False,
                    edgecolor="black",
                    linestyle="--",
                    linewidth=1.0,
                    zorder=1,
                )
            )
            gx, gy = np.meshgrid(x, y, indexing="ij")
            raster = tranche.size > 2000
            for statut, style in (
                (CALCULE, {"marker": "o", "ms": 4.2, "mfc": BLEU, "mec": BLEU, "mew": 0.6}),
                (
                    PARTIEL,
                    {
                        "marker": "o",
                        "ms": 4.2,
                        "mfc": ORANGE,
                        "mec": ORANGE,
                        "fillstyle": "left",
                        "markerfacecoloralt": "white",
                        "mew": 0.8,
                    },
                ),
                (MANQUANT, {"marker": "x", "ms": 4.5, "color": VERMILLON, "mew": 1.2}),
            ):
                m = tranche == statut
                if m.any():
                    ax.plot(
                        gx[m], gy[m], ls="", zorder=4, clip_on=False, rasterized=raster, **style
                    )
            fige = [
                _valeur_pdv(d.pdv[k], d.niveaux[d.pdv[k]][i], libelles)
                for k, i in zip(autres, combi)
            ]
            n_m = int((tranche == MANQUANT).sum())
            n_p = int((tranche == PARTIEL).sum())
            detail = f"{n_m} manquant{'s' if n_m > 1 else ''}" + (
                f", {n_p} partiel{'s' if n_p > 1 else ''}" if n_p else ""
            )
            if fige:
                _titre(ax, ", ".join(fige), detail, fontsize=8.5)
            else:
                _titre(ax, detail, fontsize=8.5)
            ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: _nombre(v)))
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _nombre(v)))
            ax.set_xlim(x[0] - 0.06 * dx, x[-1] + 0.06 * dx)
            ax.set_ylim(y[0] - 0.06 * dy, y[-1] + 0.06 * dy)
            if a % ncol == 0:
                ax.set_ylabel(_etiquette_axe(py, libelles))
            if a // ncol == nlig - 1 or a + ncol >= len(lot):
                ax.set_xlabel(_etiquette_axe(px, libelles))
                ax.tick_params(axis="x", labelbottom=True)
        for ax in list(axes.flat)[len(lot) :]:
            ax.set_visible(False)
        note = f"{len(vignettes)} coupe(s) incomplète(s) sur {total}"
        if seulement_incompletes and completes:
            note += f" ({completes} complète(s) non dessinée(s))"
        if pages > 1:
            note += f" — planche {page + 1}/{pages}"
        _super_titre(fig, titre, note)
        _legende_figure(fig, _poignees(partiels, zone=True, cadre=True), ncol=5 if partiels else 4)
        yield page + 1, fig


def _uni(couleur: str) -> Any:
    from matplotlib.colors import ListedColormap

    return ListedColormap([couleur])


def figures_domaine(
    df: pd.DataFrame,
    pdv: Sequence[str],
    qois: Sequence[str],
    *,
    sortie: str | Path = "FIGURES_DOMAINE",
    niveaux: Mapping[str, Sequence[float]] | None = None,
    groupes: Sequence[str] | None = None,
    coupe: tuple[str, str] | None = None,
    libelles: Mapping[str, Libelle] | None = None,
    formats: Sequence[str] = ("svg",),
    profil: str = "paper",
    max_vignettes: int = 12,
    max_pages: int = 20,
    seulement_incompletes: bool = True,
    filtre: Mapping[str, Any] | None = None,
    cmap: str = "Blues",
    decimales: int = DECIMALES,
    verbeux: bool = True,
) -> list[Path]:
    """Écrit les figures du domaine (synthèse, matrice de paires, coupes) ; renvoie les fichiers.

    ``coupe`` : les deux PDV (abscisse, ordonnée) des planches de coupes, par
    défaut les deux premiers. ``libelles`` : ``{pdv: "nom"}`` ou
    ``{pdv: ("nom", "unité")}``, mathtext accepté (``"$\\\\alpha$"``).
    ``filtre`` : ``{pdv: valeur(s)}`` pour ne dessiner que certaines coupes.
    """
    domaines = construire_domaines(
        df, pdv, qois, niveaux=niveaux, groupes=groupes, decimales=decimales
    )
    pdv = list(pdv)
    if coupe is None and len(pdv) >= 2:
        coupe = (pdv[0], pdv[1])
    sortie = Path(sortie)
    fichiers: list[Path] = []
    for d in domaines:
        dossier = (
            sortie / _nom_fichier("_".join(f"{k}_{v}" for k, v in d.groupe.items()))
            if d.groupe
            else sortie
        )
        titre_base = f"Domaine de calcul — {d.nom()}" if d.groupe else "Domaine de calcul"
        if verbeux:
            print(d.resume())
        with _style(profil):
            fichiers += _enregistrer(
                _figure_synthese(d, libelles, f"{titre_base} : nœuds par niveau"),
                dossier / "01_synthese_pdv",
                formats,
            )
            if len(d.pdv) >= 2:
                fichiers += _enregistrer(
                    _figure_matrice(d, libelles, f"{titre_base} : paires de PDV", cmap),
                    dossier / "02_matrice_paires",
                    formats,
                )
                assert coupe is not None
                base = f"03_coupes_{_nom_fichier(coupe[0])}_{_nom_fichier(coupe[1])}"
                for num, fig in _figures_coupes(
                    d,
                    coupe,
                    libelles,
                    f"{titre_base} : coupes",
                    max_vignettes=max_vignettes,
                    seulement_incompletes=seulement_incompletes,
                    filtre=filtre,
                    max_pages=max_pages,
                ):
                    fichiers += _enregistrer(fig, dossier / f"{base}_{num:02d}", formats)
    if verbeux:
        print(f"{len(fichiers)} fichier(s) écrit(s) dans {sortie}/")
    return fichiers


# ---------------------------------------------------------------------------
# Démonstration et ligne de commande
# ---------------------------------------------------------------------------


def table_demo(graine: int = 3) -> pd.DataFrame:
    """Une table 5D factice : niveaux non uniformes, trous, QOIs partielles, métadonnées."""
    rng = np.random.default_rng(graine)
    niv = {
        "Mach": [0.5, 0.8, 0.9, 1.1, 1.5, 2.0],
        "alpha": [-4.0, 0.0, 4.0, 8.0, 12.0, 16.0],
        "beta": [0.0, 2.0, 4.0, 6.0],
        "DM": [-10.0, 0.0, 10.0],
        "DN": [-10.0, 0.0, 10.0],
    }
    g = np.meshgrid(*niv.values(), indexing="ij")
    df = pd.DataFrame({k: v.ravel() for k, v in zip(niv, g)})
    a, b, m = np.radians(df.alpha), np.radians(df.beta), df.Mach
    df["CA"] = 0.3 + 0.2 * np.exp(-(((m - 1.0) / 0.15) ** 2)) + 0.4 * a**2
    df["CN"] = (2.0 + 0.5 * m) * a + 3 * a * np.abs(a) + 0.01 * df.DM
    df["Cm"] = -(0.8 + 0.3 * m) * a - 0.02 * df.DM + 0.002 * df.DN * b
    df["configuration"] = "F1"
    df["maillage"] = np.where(m > 1.0, "M2_supersonique", "M1")
    df["iterations"] = rng.integers(2000, 6000, len(df))
    garde = ~((df.alpha >= 16) & (df.Mach >= 1.5))  # enveloppe : jamais lancé
    garde &= ~((df.beta == 6) & (df.DM.abs() == 10))  # bloc non lancé
    garde &= rng.random(len(df)) > 0.06  # non convergés
    df = df[garde].reset_index(drop=True)
    df.loc[rng.random(len(df)) < 0.03, "Cm"] = np.nan  # QOI manquante : nœud partiel
    return df


def _principal(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("table", nargs="?", help="CSV des résultats")
    ap.add_argument("--pdv", nargs="+", help="colonnes PDV (ordre = ordre des axes)")
    ap.add_argument("--qoi", nargs="+", help="colonnes QOI")
    ap.add_argument(
        "--groupes", nargs="+", default=None, help="colonnes catégorielles (un domaine par valeur)"
    )
    ap.add_argument("--figures", metavar="DOSSIER", help="écrire les figures du domaine (SVG)")
    ap.add_argument("--coupe", nargs=2, metavar=("X", "Y"), help="PDV des coupes 2D")
    ap.add_argument(
        "--toutes-coupes", action="store_true", help="dessiner aussi les coupes complètes"
    )
    ap.add_argument("--completer", metavar="CSV", help="écrire la table complétée")
    ap.add_argument(
        "--sans-extrapolation", action="store_true", help="laisser les trous hors enveloppe"
    )
    ap.add_argument("--sep", default=",", help="séparateur CSV (défaut ',')")
    ap.add_argument(
        "--demo", metavar="DOSSIER", help="cas 5D factice : table, figures et complétion"
    )
    a = ap.parse_args(argv)

    if a.demo:
        dossier = Path(a.demo)
        dossier.mkdir(parents=True, exist_ok=True)
        df = table_demo()
        df.to_csv(dossier / "table_demo.csv", index=False)
        pdv, qois = ["Mach", "alpha", "beta", "DM", "DN"], ["CA", "CN", "Cm"]
        libelles = {
            "alpha": ("$\\alpha$", "°"),
            "beta": ("$\\beta$", "°"),
            "DM": ("$\\delta_m$", "°"),
            "DN": ("$\\delta_n$", "°"),
        }
        figures_domaine(
            df, pdv, qois, sortie=dossier / "FIGURES", coupe=("alpha", "Mach"), libelles=libelles
        )
        completer_domaine(df, pdv, qois).to_csv(dossier / "table_complete.csv", index=False)
        print(f"Démo écrite dans {dossier}/")
        return 0

    if not (a.table and a.pdv and a.qoi):
        ap.error("TABLE, --pdv et --qoi sont requis (ou --demo DOSSIER).")
    if not (a.figures or a.completer):
        ap.error("rien à faire : --figures DOSSIER et/ou --completer CSV.")
    df = pd.read_csv(a.table, sep=a.sep)
    if a.figures:
        figures_domaine(
            df,
            a.pdv,
            a.qoi,
            sortie=a.figures,
            groupes=a.groupes,
            coupe=tuple(a.coupe) if a.coupe else None,
            seulement_incompletes=not a.toutes_coupes,
        )
    if a.completer:
        complet = completer_domaine(
            df, a.pdv, a.qoi, groupes=a.groupes, extrapoler=not a.sans_extrapolation
        )
        Path(a.completer).parent.mkdir(parents=True, exist_ok=True)
        complet.to_csv(a.completer, sep=a.sep, index=False)
        print(f"Table complétée : {a.completer} ({len(complet)} lignes)")
    return 0


if __name__ == "__main__":
    sys.exit(_principal())
