"""Le modèle de l'inspection : tout ce que la page montre, en un dictionnaire JSON.

La page ne recalcule que ce qui dépend du regard (une coupe, une valeur entre
deux nœuds, une bande de dispersion à l'abscisse survolée). Tout le reste est
établi ici, une fois, et testé en Python : les tables telles que déclarées
(valeurs dans l'ordre Fortran, premier indice le plus rapide), leurs consignes,
leurs empreintes, les nœuds à regarder, les lois et leurs densités, et ce que
les contrôles déjà passés ont dit de chaque table.

Rien n'est inventé : une consigne non déclarée reste ``None`` (la page la dit
« non déclarée »), une loi sans table reste dans la page des lois, des
résultats obtenus sur une autre version d'une table sont gardés mais marqués.
"""

from __future__ import annotations

import inspect
import math
from collections.abc import Mapping, Sequence
from datetime import date as _date
from typing import Any

import numpy as np

from cfd_validation.core.lois import Composante, facteur_effectif
from cfd_validation.core.singularites import SEUIL, chercher_singularites
from cfd_validation.data.lois import LoiCoefficient, LoisDispersion
from cfd_validation.data.tables import TableReference
from cfd_validation.data.verifications import Verification
from cfd_validation.engine.environnement import empreinte_table

__all__ = ["FORMAT", "construire_inspection"]

#: Version du format JSON lu par la page.
FORMAT = 1


def _nombre(x: Any) -> float | None:
    """Un flottant JSON : ``None`` pour NaN, ±1e308 bornés pour ±inf (JSON n'a pas d'infini)."""
    v = float(x)
    if math.isnan(v):
        return None
    if math.isinf(v):
        return math.copysign(1.7976931348623157e308, v)
    return v


def _liste(a: Any) -> list[float | None]:
    return [_nombre(v) for v in np.asarray(a, dtype=np.float64).ravel(order="F")]


def _libelle(libelles: Mapping[str, Any], nom: str) -> tuple[str, str]:
    v = libelles.get(nom)
    if v is None:
        return nom, ""
    if isinstance(v, str):
        return v, ""
    texte, unite = tuple(v)
    return str(texte), str(unite)


def _inversion(t: TableReference) -> dict[str, str] | None:
    f = t.vers_entrees
    if f is None:
        return None
    doc = inspect.getdoc(f) or ""
    return {"nom": getattr(f, "__qualname__", getattr(f, "__name__", repr(f))), "doc": doc.split("\n\n")[0]}


def _composante(c: Composante) -> dict[str, Any]:
    lo, hi = c.support
    d: dict[str, Any] = {
        "type": c.type, "libelle": c.libelle, "M": c.M, "ET": c.ET,
        "moyenne": c.moyenne, "sigma": c.sigma, "sigma_mere": c.sigma_mere,
        "support": [_nombre(lo), _nombre(hi)], "dirac": c.dirac,
    }
    if not c.dirac:
        x, y = c.courbe()
        d["courbe"] = {"x": [float(v) for v in x], "y": [float(v) for v in y]}
    return d


def _loi(loi: LoiCoefficient, convention: str, tables: set[str]) -> dict[str, Any]:
    moy, sig, (lo, hi) = facteur_effectif(loi.fe, convention)
    return {
        "nom": loi.nom, "table": loi.table if loi.table in tables else None, "table_declaree": loi.table,
        "arg_biais": loi.arg_biais, "arg_fe": loi.arg_fe,
        "biais": _composante(loi.biais), "fe": _composante(loi.fe),
        "facteur": {"moyenne": moy, "sigma": sig, "support": [_nombre(lo), _nombre(hi)]},
    }


def _verifs_table(t: TableReference, sha: str, verifs: Sequence[Verification]) -> list[dict[str, Any]]:
    sortie = []
    for i, v in enumerate(verifs):
        d = v.tables.get(t.nom)
        if d is None:
            continue
        sortie.append({**d, "verification": i, "genre": v.genre, "meme_table": d.get("sha256") == sha})
    return sortie


def _table(t: TableReference, libelles: Mapping[str, Any], lois: Mapping[str, LoiCoefficient],
           verifs: Sequence[Verification], seuil: float) -> dict[str, Any]:
    v = np.asarray(t.valeurs, dtype=np.float64)
    finies = v[np.isfinite(v)]
    sha = empreinte_table(t.table_plate()).sha256
    axes = []
    for nom, g in t.axes.items():
        texte, unite = _libelle(libelles, nom)
        cmin, cmax = t.consignes_axe(nom)
        axes.append({"nom": nom, "libelle": texte, "unite": unite, "grille": [float(x) for x in g],
                     "consignes": [cmin, cmax], "absolu": nom in t.absolus})
    texte, unite = _libelle(libelles, t.nom)
    tol = t.tolerance
    return {
        "nom": t.nom, "libelle": texte, "unite": unite, "description": t.description, "sonde": t.sonde,
        "forme": list(t.forme), "n_noeuds": t.n_noeuds, "axes": axes, "valeurs": _liste(v),
        "min": _nombre(finies.min()) if finies.size else None,
        "max": _nombre(finies.max()) if finies.size else None,
        "non_finis": int(v.size - finies.size),
        "conditions": t.decrire_conditions,
        "conditions_liste": [{"entree": c.entree, "operateur": c.operateur, "valeur": c.valeur}
                             for c in t.liste_conditions],
        "fixes": {str(k): (val.item() if hasattr(val, "item") else val) for k, val in t.fixes.items()},
        "tolerance": {"rtol": tol.rtol, "atol": tol.atol, "justification": tol.justification,
                      "origine": tol.origine},
        "inversion": _inversion(t), "sha256": sha,
        "dependances": [{"axe": a, "description": d.decrire(a), "entrees": list(d.entrees),
                         "libres": list(d.libres) if d.libres is not None else None}
                        for a, d in t.dependances.items()],
        "singularites": [
            {"indices": list(s.indices), "raison": s.raison, "score": _nombre(s.score),
             "axe": None if s.axe is None else t.noms_axes[s.axe],
             "attendu": None if s.attendu is None else _nombre(s.attendu)}
            for s in chercher_singularites(v, t.grilles, seuil=seuil)
        ],
        "loi": lois[t.nom].nom if t.nom in lois else None,
        "verifications": _verifs_table(t, sha, verifs),
    }


def construire_inspection(
    tables: Sequence[TableReference],
    *,
    lois: LoisDispersion | None = None,
    libelles: Mapping[str, Any] | None = None,
    verifications: Sequence[Verification] = (),
    metadonnees: Mapping[str, Any] | None = None,
    titre: str = "Inspection du modèle",
    date: str | None = None,
    seuil_singularites: float = SEUIL,
) -> dict[str, Any]:
    """Le dictionnaire que lit la page (``FORMAT``), sérialisable tel quel en JSON strict."""
    if not tables:
        raise ValueError("aucune table à inspecter")
    noms = [t.nom for t in tables]
    doubles = sorted({n for n in noms if noms.count(n) > 1})
    if doubles:
        raise ValueError(f"tables en double : {', '.join(doubles)} — un nom par table")
    libelles = dict(libelles or {})
    par_table = lois.par_table() if lois else {}
    donnees_tables = [_table(t, libelles, par_table, verifications, seuil_singularites) for t in tables]
    donnees_lois = None
    if lois is not None:
        donnees_lois = {
            "convention": lois.convention, "formule": lois.formule, "source": lois.source,
            "remarques": list(lois.remarques),
            "coefficients": [_loi(c, lois.convention, set(noms)) for c in lois.coefficients],
        }
    return {
        "format": FORMAT,
        "titre": titre,
        "date": date if date is not None else _date.today().isoformat(),
        "metadonnees": {str(k): str(v) for k, v in (metadonnees or {}).items()},
        "seuil_singularites": seuil_singularites,
        "tables": donnees_tables,
        "lois": donnees_lois,
        "verifications": [
            {"dossier": v.dossier, "genre": v.genre, "identifiant": v.identifiant, "controle": v.controle,
             "verdict": v.verdict, "conforme": v.conforme, "date": v.date,
             "tables": sorted(v.tables)}
            for v in verifications
        ],
    }
