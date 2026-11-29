"""Le test des formules : le code calcule-t-il ce que dit la spécification ?

Un seul appel du code sur les ``points`` (entrées complètes, une ligne par
point), puis :

- pour chaque :class:`~cfd_validation.data.formules.Formule`, la sortie du code
  est comparée à ``attendu(tableau)``, calculé sur ce même tableau (entrées,
  sorties, sondes) ;
- pour chaque :class:`~cfd_validation.data.formules.Symetrie`, un second appel
  au point miroir (après les ``fixes``) : chaque sortie déclarée est comparée à
  ``parité × sortie`` au point d'origine.

Chaque (formule) et chaque (symétrie, sortie) est un **contrôle** : un verdict,
une tolérance justifiée, une ligne par point. Un contrôle en échec est
**attribué** aux entrées sur lesquelles ses échecs se concentrent (V de Cramér,
comme pour le test d'intégration) : « la formule de Cn échoue, et seulement pour
yg > 0 » montre où chercher dans le code.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from cfd_validation.core import statuts as st
from cfd_validation.core.attribution import comptes_par_niveau, discretiser, v_cramer
from cfd_validation.core.ecarts import comparer_numerique
from cfd_validation.core.tolerance import Tolerance
from cfd_validation.data.formules import FAMILLE_SYMETRIE, ErreurFormule, Formule, Symetrie
from cfd_validation.engine.environnement import Environnement, capturer_environnement

__all__ = [
    "IDENTIFIANT_DEFAUT",
    "V_ATTRIBUTION",
    "BilanControle",
    "Dependance",
    "ResultatFormules",
    "verifier_formules",
]

IDENTIFIANT_DEFAUT = "FORMULES"
DESCRIPTION_DEFAUT = (
    "Le code calcule ce que dit sa spécification : chaque formule déclarée retombe "
    "sur la sortie du code, chaque symétrie déclarée est respectée."
)
#: En deçà de ce V de Cramér, un échec n'est attribué à aucune entrée.
V_ATTRIBUTION = 0.3

Evaluateur = Callable[[pd.DataFrame], pd.DataFrame]


@dataclass(frozen=True)
class Dependance:
    """Une entrée sur laquelle les échecs d'un contrôle se concentrent."""

    entree: str
    v: float
    niveau: str  # le niveau le plus en échec (valeur, ou classe [a ; b[)
    taux: float  # taux d'échec à ce niveau
    taux_ailleurs: float


@dataclass(frozen=True)
class BilanControle:
    """Un contrôle : une formule, ou une sortie d'une symétrie, sur tous les points."""

    nom: str
    famille: str
    sortie: str
    relation: str  # ce qui est vérifié, en clair
    description: str
    tolerance: Tolerance
    resultats: pd.DataFrame
    dependances: tuple[Dependance, ...] = ()
    symetrie: str | None = None
    parite: int | None = None
    transformation: str = ""  # symétrie : S en clair
    fixes: Mapping[str, Any] = field(default_factory=dict)  # symétrie : entrées imposées

    @property
    def n_points(self) -> int:
        return len(self.resultats)

    def _compte(self, statut: int) -> int:
        return int((self.resultats["statut"] == st.NOMS[statut]).sum())

    @property
    def n_identiques(self) -> int:
        return self._compte(st.IDENTIQUE)

    @property
    def n_toleres(self) -> int:
        return self._compte(st.TOLERE)

    @property
    def n_echecs(self) -> int:
        return int((~self.resultats["conforme"]).sum())

    @property
    def conforme(self) -> bool:
        return self.n_echecs == 0

    def _max(self, colonne: str, absolu: bool = True) -> float:
        x = self.resultats[colonne].to_numpy(dtype=np.float64)
        x = np.abs(x) if absolu else x
        x = x[~np.isnan(x)]
        return float(x.max()) if x.size else math.nan

    @property
    def max_abs(self) -> float:
        return self._max("ecart")

    @property
    def max_ulp(self) -> float:
        return self._max("ulp")

    @property
    def max_marge(self) -> float:
        return self._max("marge")

    @property
    def verdict(self) -> str:
        if not self.conforme:
            return "NON CONFORME"
        return "CONFORME — identique bit pour bit" if self.n_toleres == 0 else "CONFORME — dans la tolérance"

    def echecs(self) -> pd.DataFrame:
        return self.resultats.loc[~self.resultats["conforme"]]

    def resume(self) -> dict[str, Any]:
        t = self.tolerance
        return {
            "nom": self.nom, "famille": self.famille, "sortie": self.sortie, "relation": self.relation,
            "description": self.description, "symetrie": self.symetrie, "parite": self.parite,
            "transformation": self.transformation, "fixes": {k: _json(v) for k, v in self.fixes.items()},
            "tolerance": {"rtol": t.rtol, "atol": t.atol, "origine": t.origine, "justification": t.justification},
            "points": self.n_points, "identiques": self.n_identiques, "tolerees": self.n_toleres,
            "echecs": self.n_echecs, "max_abs_ecart": _json(self.max_abs), "max_ulp": _json(self.max_ulp),
            "max_marge": _json(self.max_marge), "conforme": self.conforme, "verdict": self.verdict,
            "dependances": [{"entree": d.entree, "v_cramer": d.v, "niveau": d.niveau, "taux": d.taux,
                             "taux_ailleurs": d.taux_ailleurs} for d in self.dependances],
        }


def _json(v: Any) -> Any:
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return None if math.isnan(v) else ("inf" if v > 0 else "-inf")
    return v


@dataclass(frozen=True)
class ResultatFormules:
    """Tous les contrôles d'un test des formules."""

    identifiant: str
    description: str
    environnement: Environnement
    metadonnees: Mapping[str, str]
    points: pd.DataFrame
    domaine: Mapping[str, tuple[Any, Any]]
    controles: tuple[BilanControle, ...]
    fichiers: tuple[Path, ...] = field(default=())

    @property
    def conforme(self) -> bool:
        return all(c.conforme for c in self.controles)

    @property
    def bit_identique(self) -> bool:
        return self.conforme and all(c.n_toleres == 0 for c in self.controles)

    @property
    def verdict(self) -> str:
        if not self.conforme:
            return "NON CONFORME"
        return "CONFORME — identique bit pour bit" if self.bit_identique else "CONFORME — dans les tolérances"

    @property
    def n_evaluations(self) -> int:
        return sum(c.n_points for c in self.controles)

    @property
    def familles(self) -> list[str]:
        return list(dict.fromkeys(c.famille for c in self.controles))

    @property
    def motifs_non_conformite(self) -> list[str]:
        motifs = []
        for c in self.controles:
            if not c.conforme:
                motif = f"{c.nom} : {c.n_echecs}/{c.n_points} hors tolérance"
                if c.dependances:
                    d = c.dependances[0]
                    motif += f", dépend de {d.entree} (V = {d.v:.2f})"
                motifs.append(motif)
        return motifs

    def controle(self, nom: str) -> BilanControle:
        for c in self.controles:
            if c.nom == nom:
                return c
        raise KeyError(nom)

    def resume(self) -> dict[str, Any]:
        env = self.environnement
        return {
            "controle": "formules",
            "identifiant": self.identifiant,
            "description": self.description,
            "verdict": self.verdict,
            "conforme": self.conforme,
            "environnement": {
                "date": env.date, "hote": env.hote, "utilisateur": env.utilisateur,
                "systeme": env.systeme, "python": env.python, "versions": dict(env.versions),
            },
            "metadonnees": dict(self.metadonnees),
            "points": len(self.points),
            "domaine": {k: [_json(v[0]), _json(v[1])] for k, v in self.domaine.items()},
            "evaluations": self.n_evaluations,
            "controles": [c.resume() for c in self.controles],
            "motifs_non_conformite": self.motifs_non_conformite,
            "fichiers": [str(f) for f in self.fichiers],
        }


# ---------------------------------------------------------------------------
# Calcul
# ---------------------------------------------------------------------------


def _appeler(evaluer: Evaluateur, points: pd.DataFrame, quoi: str) -> pd.DataFrame:
    code = evaluer(points.reset_index(drop=True))
    if not isinstance(code, pd.DataFrame) or len(code) != len(points):
        raise ErreurFormule(f"{quoi} : l'évaluateur doit rendre un DataFrame d'autant de lignes que de points")
    return code.reset_index(drop=True)


def _colonne(code: pd.DataFrame, sortie: str, quoi: str) -> np.ndarray:
    if sortie not in code.columns:
        raise ErreurFormule(f"{quoi} : {sortie} n'est pas une colonne rendue par le code "
                            f"({', '.join(map(str, code.columns))})")
    return code[sortie].to_numpy(dtype=np.float64)


def _attendu(f: Formule, code: pd.DataFrame) -> np.ndarray:
    try:
        valeurs = f.attendu(code.copy())
    except KeyError as erreur:
        raise ErreurFormule(f"formule {f.nom} : colonne {erreur} absente du tableau rendu par le code "
                            f"({', '.join(map(str, code.columns))})") from None
    v = np.broadcast_to(np.asarray(valeurs, dtype=np.float64), (len(code),))
    return np.array(v, dtype=np.float64)


def _resultats(points: pd.DataFrame, attendu: np.ndarray, obtenu: np.ndarray, tol: Tolerance,
               en_plus: Mapping[str, Any] | None = None) -> pd.DataFrame:
    e = comparer_numerique(attendu, obtenu, tol)
    df = points.reset_index(drop=True).copy()
    df.insert(0, "point", np.arange(len(df)))
    for k, v in (en_plus or {}).items():
        df[k] = v
    df["valeur_ATTENDUE"] = attendu
    df["valeur_CODE"] = obtenu
    df["ecart"] = e.ecart
    df["ecart_rel"] = e.ecart_rel
    df["ulp"] = e.ulp
    df["marge"] = e.marge
    df["statut"] = [st.NOMS[int(s)] for s in e.statut]
    df["conforme"] = e.statut < st.ECART
    return df


def attribuer(points: pd.DataFrame, echec: np.ndarray, entrees: Sequence[str]) -> tuple[Dependance, ...]:
    """Les entrées sur lesquelles les échecs se concentrent (V ≥ ``V_ATTRIBUTION``), la plus liée d'abord."""
    if not echec.any() or echec.all():
        return ()
    trouvees = []
    for nom in entrees:
        d = discretiser(points[nom].to_numpy())
        if d.n_niveaux < 2:
            continue
        v = v_cramer(d.codes, echec, d.n_niveaux)
        if math.isnan(v) or v < V_ATTRIBUTION:
            continue
        n, e = comptes_par_niveau(d.codes, echec, d.n_niveaux)
        taux = np.where(n > 0, e / np.maximum(n, 1), 0.0)
        k = int(np.argmax(taux))
        reste_n, reste_e = n.sum() - n[k], e.sum() - e[k]
        trouvees.append(Dependance(nom, float(v), d.libelles[k], float(taux[k]),
                                   float(reste_e / reste_n) if reste_n else math.nan))
    return tuple(sorted(trouvees, key=lambda x: -x.v))


def _entrees_variables(points: pd.DataFrame) -> list[str]:
    return [c for c in points.columns if points[c].nunique(dropna=False) > 1]


def verifier_formules(
    formules: Sequence[Formule],
    evaluer: Evaluateur,
    points: pd.DataFrame,
    *,
    symetries: Sequence[Symetrie] = (),
    domaine: Mapping[str, tuple[Any, Any]] | None = None,
    identifiant: str = IDENTIFIANT_DEFAUT,
    description: str | None = None,
    metadonnees: Mapping[str, Any] | None = None,
) -> ResultatFormules:
    """Rejoue chaque formule et chaque symétrie sur ``points`` ; aucune écriture."""
    if not formules and not symetries:
        raise ErreurFormule("aucune formule ni symétrie à vérifier")
    if len(points) == 0:
        raise ErreurFormule("aucun point")
    noms = [f.nom for f in formules] + [s.nom for s in symetries]
    doublons = sorted({n for n in noms if noms.count(n) > 1})
    if doublons:
        raise ErreurFormule(f"noms en double : {', '.join(doublons)}")
    points = points.reset_index(drop=True)
    entrees = list(points.columns)
    variables = _entrees_variables(points)
    controles: list[BilanControle] = []

    if formules:
        code = _appeler(evaluer, points, "formules")
        for f in formules:
            obtenu = _colonne(code, f.sortie, f"formule {f.nom}")
            attendu = _attendu(f, code)
            df = _resultats(points, attendu, obtenu, f.tolerance)
            controles.append(BilanControle(
                nom=f.nom, famille=f.famille, sortie=f.sortie, relation=f.expression or f"{f.sortie} = attendu(·)",
                description=f.description, tolerance=f.tolerance, resultats=df,
                dependances=attribuer(points, ~df["conforme"].to_numpy(), variables),
            ))

    for s in symetries:
        inconnues = [k for k in s.fixes if k not in entrees]
        if inconnues:
            raise ErreurFormule(f"symétrie {s.nom} : fixes {', '.join(inconnues)} hors des entrées des points")
        base = points.copy()
        for k, v in s.fixes.items():
            base[k] = v
        image = s.miroir(base)
        code_x = _appeler(evaluer, base, f"symétrie {s.nom}")
        code_sx = _appeler(evaluer, image, f"symétrie {s.nom} (miroir)")
        changees = [c for c in entrees if c in image.columns and not base[c].equals(image[c])]
        miroir = {f"miroir_{c}": image[c].to_numpy() for c in changees}
        var_s = _entrees_variables(base)
        for sortie, p in s.parites.items():
            quoi = f"symétrie {s.nom}"
            x = _colonne(code_x, sortie, quoi)
            sx = _colonne(code_sx, sortie, quoi)
            attendu = (0.0 - x) if p == -1 else x
            df = _resultats(base, attendu, sx, s.tolerance, miroir)
            signe = "−" if p == -1 else ""
            controles.append(BilanControle(
                nom=f"{s.nom} · {sortie}", famille=s.famille if s.famille else FAMILLE_SYMETRIE, sortie=sortie,
                relation=f"{sortie}(S·x) = {signe}{sortie}(x)", description=s.description,
                tolerance=s.tolerance, resultats=df, symetrie=s.nom, parite=p,
                transformation=s.decrire_transformation(), fixes=dict(s.fixes),
                dependances=attribuer(base, ~df["conforme"].to_numpy(), var_s),
            ))

    return ResultatFormules(
        identifiant=identifiant,
        description=description or DESCRIPTION_DEFAUT,
        environnement=capturer_environnement(),
        metadonnees={str(k): str(v) for k, v in (metadonnees or {}).items()},
        points=points,
        domaine=dict(domaine or {}),
        controles=tuple(controles),
    )
