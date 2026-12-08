"""Relire les pièces d'une campagne de validation : ``resume.json`` et, pour la lecture de table, les CSV.

Ce module ne juge rien : il relit ce que les contrôles ont écrit, pour que
l'inspection montre, à côté d'une table, ce que les tests en ont dit. Tout
``resume.json`` est accepté (verdict global) ; trois contrôles sont détaillés
table par table, reconnus à leur contenu plutôt qu'à leur identifiant (que le
script de chaque projet choisit) :

- **lecture** (``identiques`` sans ``faces`` ni ``groupes``) : les nœuds en
  échec, relus dans ``RESULTATS/<TABLE>.csv`` (colonne ``noeud`` = rang du nœud
  dans l'ordre Fortran, celui de ``TableReference.table_plate``) ;
- **bornes** (``faces``) : consigne et comportement observé de chaque face ;
- **interpolation** (``groupes``) : comportement observé de chaque groupe.

Chaque table porte l'empreinte ``sha256_table`` du contenu jugé : l'inspection
la compare à celle de la table qu'elle montre, et dit quand les résultats
portent sur une autre version.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from cfd_validation.data.specification import ErreurSpecification

__all__ = ["ErreurVerifications", "Verification", "lire_verifications"]

LECTURE, BORNES, INTERPOLATION, AUTRE = "lecture", "bornes", "interpolation", "autre"
STATUTS_CONFORMES = ("IDENTIQUE", "TOLERE")
#: Nœuds en échec relus au plus, par table.
ECHECS_MAX = 200


class ErreurVerifications(ErreurSpecification):
    """Un dossier de résultats illisible."""


@dataclass(frozen=True)
class Verification:
    """Un contrôle relu : son en-tête, et le détail par table quand il en a un."""

    dossier: str
    genre: str
    identifiant: str
    controle: str
    verdict: str
    conforme: bool
    date: str
    tables: Mapping[str, dict[str, Any]] = field(default_factory=dict)


def _genre(tables: list[Mapping[str, Any]]) -> str:
    if not tables:
        return AUTRE
    t = tables[0]
    if "faces" in t:
        return BORNES
    if "groupes" in t:
        return INTERPOLATION
    if "identiques" in t and "sha256_table" in t:
        return LECTURE
    return AUTRE


def _csv_resultats(dossier: Path, nom: str) -> Path | None:
    rep = dossier / "RESULTATS"
    for candidat in (nom, re.sub(r"[^A-Za-z0-9_.-]+", "_", nom)):
        chemin = rep / f"{candidat}.csv"
        if chemin.is_file():
            return chemin
    return None


def _echecs_lecture(dossier: Path, nom: str) -> tuple[list[dict[str, Any]], str]:
    """Les nœuds en échec d'une table (un par nœud, le plus grand écart), et une remarque."""
    chemin = _csv_resultats(dossier, nom)
    if chemin is None:
        return [], "RESULTATS absent : nœuds en échec non relus"
    entete = pd.read_csv(chemin, nrows=0).columns
    voulues = [c for c in ("noeud", "statut", "valeur_TAB", "valeur_CODE", "ecart", "combinaison", "miroir")
               if c in entete]
    if "noeud" not in voulues or "statut" not in voulues:
        return [], f"{chemin.name} : colonnes noeud/statut absentes"
    df = pd.read_csv(chemin, usecols=voulues)
    df = df[~df["statut"].isin(STATUTS_CONFORMES)]
    if df.empty:
        return [], ""
    if "ecart" in df:
        df = df.assign(_a=df["ecart"].abs().fillna(float("inf"))).sort_values("_a", ascending=False)
    appels = df.groupby("noeud").size()
    premier = df.drop_duplicates("noeud").head(ECHECS_MAX)
    echecs = []
    for _, ligne in premier.iterrows():
        e = {k: (None if pd.isna(ligne[k]) else (ligne[k].item() if hasattr(ligne[k], "item") else ligne[k]))
             for k in voulues if k != "_a"}
        e["noeud"] = int(ligne["noeud"])
        e["appels"] = int(appels[ligne["noeud"]])
        echecs.append(e)
    reste = len(appels) - len(echecs)
    return echecs, (f"{reste} autres nœuds en échec non montrés" if reste > 0 else "")


def _lire_un(dossier: Path) -> Verification:
    chemin = dossier / "resume.json"
    try:
        resume = json.loads(chemin.read_text(encoding="utf-8"))
    except OSError as erreur:
        raise ErreurVerifications(f"{chemin} : {erreur.strerror}") from None
    except json.JSONDecodeError as erreur:
        raise ErreurVerifications(f"{chemin} : JSON illisible — {erreur}") from None
    if not isinstance(resume, Mapping):
        raise ErreurVerifications(f"{chemin} : attendu un objet JSON")
    tables_json = [t for t in resume.get("tables") or [] if isinstance(t, Mapping) and "nom" in t]
    genre = _genre(tables_json)
    tables: dict[str, dict[str, Any]] = {}
    if genre != AUTRE:
        for t in tables_json:
            d: dict[str, Any] = {
                "sha256": t.get("sha256_table"),
                "conforme": bool(t.get("conforme")),
                "verdict": t.get("verdict", ""),
                "hors_condition": t.get("hors_condition", 0),
            }
            if genre == LECTURE:
                d.update(appels=t.get("appels"), echecs_n=t.get("echecs"), identiques=t.get("identiques"),
                         tolerees=t.get("tolerees"), max_ulp=t.get("max_ulp"))
                d["echecs"], d["remarque"] = _echecs_lecture(dossier, str(t["nom"])) if t.get("echecs") else ([], "")
            elif genre == BORNES:
                d["faces"] = [{k: f.get(k) for k in ("face", "axe", "cote", "consigne", "observe", "borne", "valeur",
                                                     "points", "echecs", "conforme")} for f in t.get("faces") or []]
            else:
                d["groupes"] = [{k: g.get(k) for k in ("groupe", "axes", "observe", "points", "mailles", "echecs",
                                                       "mailles_en_echec", "conforme")} for g in t.get("groupes") or []]
            tables[str(t["nom"])] = d
    env = resume.get("environnement") or {}
    return Verification(
        dossier=str(dossier), genre=genre,
        identifiant=str(resume.get("identifiant", "")), controle=str(resume.get("controle", "")),
        verdict=str(resume.get("verdict") or ("CONFORME" if resume.get("conforme") else "NON CONFORME")),
        conforme=bool(resume.get("conforme")),
        date=str((env.get("date") if isinstance(env, Mapping) else None) or resume.get("debut") or ""),
        tables=tables,
    )


def lire_verifications(dossiers: Iterable[str | Path]) -> list[Verification]:
    """Un ``Verification`` par dossier contenant un ``resume.json``, dans l'ordre donné."""
    sortie = []
    for d in dossiers:
        dossier = Path(d)
        if not (dossier / "resume.json").is_file():
            raise ErreurVerifications(f"{dossier} : pas de resume.json — attendu le dossier de sortie d'un contrôle")
        sortie.append(_lire_un(dossier))
    return sortie
