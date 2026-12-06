"""Lot de trajectoires : des CSV de conditions de vol, un ou plusieurs tirs.

Un lot ne porte **ni position ni attitude** : chaque instant est une condition de vol
(t, Mach, altitude, α, β, φa, braquages, colonnes libres). C'est l'entrée de l'analyse de
trajectoire (``engine/analyse_lot.py``) et de la partie 3 de cfd-doe, qui importe ce module.
Le rendu vidéo, lui, garde sa règle : une ``Trajectoire`` sans attitude est refusée.

Section YAML ``lot:`` (clés inconnues refusées, chemins relatifs au fichier YAML) ::

    lot:
      fichiers: TRAJECTOIRES/tir_*.csv     # motif glob, ou liste de motifs
      colonne_tir: null                    # plusieurs tirs dans un fichier : colonne qui les distingue
      tirs_concatenes: false               # ou : tirs mis bout à bout, un nouveau tir dès que t recule
      colonnes: {t: time, mach: Mach, altitude: Altitude, alpha: alpha, beta: beta,
                 phia: phi, DL: dl, DM: dm, DN: dn}
      unites: {t: s, altitude: m, angle: deg}
      autres: {NPR: axe, PARA1: info}      # colonnes libres : axe (domaine) ou info
      evenements:                          # facultatif, l'une des trois formes
        seuils: [{nom: Fin de propulsion, condition: "NPR < 1.05"},
                 {nom: Apogée, maximum: altitude}]
        # fichier: evenements.csv          # colonnes tir, t, nom (ou t, nom : tous les tirs)
        # colonne: phase                   # libellé de phase par instant
      phases: [propulsé, balistique]       # facultatif : nom des phases entre événements
      jusqu_a: null                        # événement qui clôt le domaine utile
      tolerance_phia: 0.5                  # écart φa lu / φa(α, β) toléré (deg)

Unités internes : s, m, **degrés**, Pa. Les colonnes libres restent dans l'unité du fichier.

**Scénarios.** Chaque fichier est un scénario (son nom sans extension) ; ses tirs en portent le
nom (``SCENARIO_A:003``). Un fichier qui contient plusieurs tirs les distingue par
``colonne_tir``, ou, sans colonne, par ``tirs_concatenes: true`` : les tirs sont écrits l'un
après l'autre, chacun avec son temps croissant, et un tir commence là où le temps recule.
"""

from __future__ import annotations

import csv
import glob
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from numpy.typing import NDArray

from cfd_trajcast.core import conditions as cond
from cfd_trajcast.data.constats import ALERTE, ERREUR, INFO, Constat
from cfd_trajcast.data.trajectoire import UNITES_ANGLE, UNITES_LONGUEUR, UNITES_TEMPS, Evenement

__all__ = [
    "ALIAS",
    "ROLES",
    "ROLES_AUTRES",
    "ROLES_OBLIGATOIRES",
    "DeclarationLot",
    "ErreurLot",
    "Lot",
    "proposer_declaration",
]

Tableau = NDArray[np.float64]

#: Rôles canoniques, dans l'ordre d'affichage.
ROLES = ("t", "mach", "altitude", "alpha", "beta", "phia", "DL", "DM", "DN")
ROLES_OBLIGATOIRES = ("t", "mach", "altitude", "alpha", "beta")
BRAQUAGES = ("DL", "DM", "DN")
#: Rôle d'une colonne libre : ``axe`` compte dans le domaine (cfd-doe), ``info`` non.
ROLES_AUTRES = ("axe", "info")
#: Grandeurs calculées, ajoutées à chaque instant.
CALCULEES = ("alphat", "qbar", "dt")
#: Noms reconnus par ``--proposer`` (comparés en minuscules, sans espaces ni soulignés).
ALIAS: dict[str, tuple[str, ...]] = {
    "t": ("t", "time", "temps", "times"),
    "mach": ("mach", "m", "machnumber", "nombredemach"),
    "altitude": ("altitude", "alt", "h", "z", "zp", "altitudem"),
    "alpha": ("alpha", "aoa", "incidence", "alphadeg"),
    "beta": ("beta", "derapage", "sideslip", "betadeg"),
    "phia": ("phi", "phia", "phiaero", "roulisaero"),
    "DL": ("dl", "deltal", "braquagel", "dlb"),
    "DM": ("dm", "deltam", "braquagem", "dmb"),
    "DN": ("dn", "deltan", "braquagen", "dnb"),
}

_CLES = {"fichiers", "colonne_tir", "tirs_concatenes", "colonnes", "unites", "autres", "evenements", "phases",
         "jusqu_a", "tolerance_phia"}
_CONDITION = re.compile(r"^\s*(.+?)\s*(<=|>=|==|!=|<|>)\s*([-+]?[0-9.]+(?:[eE][-+]?[0-9]+)?)\s*$")
_EXTREMA = ("maximum", "minimum")
_OPERATEURS = {
    "<": np.less, "<=": np.less_equal, ">": np.greater, ">=": np.greater_equal,
    "==": np.equal, "!=": np.not_equal,
}


class ErreurLot(ValueError):
    """Déclaration ou fichier de lot inutilisable : le message dit où et quoi faire."""


# ---------------------------------------------------------------------------
# Déclaration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Seuil:
    """Événement repéré sur une colonne, de deux façons.

    * ``condition`` : premier instant où ``colonne op valeur`` devient vrai (après avoir été
      faux) — fin de propulsion sur ``NPR < 1.05`` ;
    * ``maximum`` / ``minimum`` : instant de l'extremum de la colonne — fin de propulsion au
      Mach maximal, apogée à l'altitude maximale. Un extremum au premier ou au dernier instant
      n'est pas un événement (le tir a commencé ou fini avant) : il est ignoré.
    """

    nom: str
    colonne: str
    operateur: str
    valeur: float

    @classmethod
    def depuis_texte(cls, nom: str, condition: str, ou: str) -> Seuil:
        m = _CONDITION.match(condition)
        if m is None:
            raise ErreurLot(f"{ou} : condition {condition!r} illisible ; forme attendue "
                            "« COLONNE < 1.05 » (<, <=, >, >=, ==, !=)")
        return cls(nom=nom, colonne=m.group(1), operateur=m.group(2), valeur=float(m.group(3)))

    def decrire(self) -> str:
        if self.operateur in _EXTREMA:
            return f"{self.operateur} de {self.colonne}"
        return f"{self.colonne} {self.operateur} {self.valeur:g}"


@dataclass(frozen=True)
class DeclarationLot:
    """Ce que dit la section ``lot:`` ; les chemins y sont déjà absolus."""

    fichiers: tuple[str, ...]
    colonnes: Mapping[str, str]
    base: Path = field(default_factory=Path.cwd)
    colonne_tir: str | None = None
    tirs_concatenes: bool = False
    unite_temps: str = "s"
    unite_altitude: str = "m"
    unite_angle: str = "deg"
    autres: Mapping[str, str] = field(default_factory=dict)
    seuils: tuple[Seuil, ...] = ()
    fichier_evenements: Path | None = None
    colonne_phase: str | None = None
    phases: tuple[str, ...] = ()
    jusqu_a: str | None = None
    tolerance_phia: float = 0.5

    def __post_init__(self) -> None:
        inconnus = set(self.colonnes) - set(ROLES)
        if inconnus:
            raise ErreurLot(f"lot.colonnes : rôle(s) inconnu(s) {', '.join(sorted(inconnus))} ; "
                            f"rôles permis : {', '.join(ROLES)} (le reste va dans lot.autres)")
        manquants = [r for r in ROLES_OBLIGATOIRES if r not in self.colonnes]
        if manquants:
            raise ErreurLot(f"lot.colonnes : rôle(s) obligatoire(s) absent(s) : {', '.join(manquants)}")
        for nom, unites, permis in (("t", self.unite_temps, UNITES_TEMPS),
                                    ("altitude", self.unite_altitude, UNITES_LONGUEUR),
                                    ("angle", self.unite_angle, UNITES_ANGLE)):
            if unites not in permis:
                raise ErreurLot(f"lot.unites.{nom} : {unites!r} inconnue ; permises : {', '.join(permis)}")
        for nom, role in self.autres.items():
            if role not in ROLES_AUTRES:
                raise ErreurLot(f"lot.autres.{nom} : rôle {role!r} inconnu ; permis : axe, info")
            if nom in ROLES or nom in CALCULEES:
                raise ErreurLot(f"lot.autres.{nom} : nom réservé (rôle canonique ou grandeur calculée)")
        doublons = {c for c in self.colonnes.values() if list(self.colonnes.values()).count(c) > 1}
        doublons |= set(self.colonnes.values()) & set(self.autres)
        if doublons:
            raise ErreurLot(f"lot : colonne(s) déclarée(s) deux fois : {', '.join(sorted(doublons))}")
        formes = sum(x is not None and x != () for x in
                     (self.seuils, self.fichier_evenements, self.colonne_phase))
        if formes > 1:
            raise ErreurLot("lot.evenements : une seule forme parmi seuils, fichier, colonne")
        if self.tolerance_phia <= 0:
            raise ErreurLot("lot.tolerance_phia : un angle positif (deg) est attendu")
        if self.tirs_concatenes and self.colonne_tir is not None:
            raise ErreurLot("lot : colonne_tir et tirs_concatenes s'excluent (une seule façon de "
                            "séparer les tirs d'un fichier)")

    @classmethod
    def depuis_dict(cls, d: Mapping[str, Any], base: Path) -> DeclarationLot:
        """Lit la section ``lot:`` d'un YAML ; ``base`` = dossier du fichier."""
        if not isinstance(d, Mapping):
            raise ErreurLot("lot : un dictionnaire est attendu")
        inconnues = set(d) - _CLES
        if inconnues:
            raise ErreurLot(f"lot : clé(s) inconnue(s) {', '.join(sorted(map(str, inconnues)))} ; "
                            f"clés permises : {', '.join(sorted(_CLES))}")
        for cle in ("fichiers", "colonnes"):
            if cle not in d:
                raise ErreurLot(f"lot.{cle} : clé obligatoire absente")
        fichiers = d["fichiers"]
        if isinstance(fichiers, str):
            fichiers = [fichiers]
        if not isinstance(fichiers, list) or not fichiers:
            raise ErreurLot("lot.fichiers : un motif glob ou une liste de motifs est attendu")
        colonnes = _mapping(d["colonnes"], "lot.colonnes")
        unites = _mapping(d.get("unites") or {}, "lot.unites")
        if set(unites) - {"t", "altitude", "angle"}:
            raise ErreurLot("lot.unites : clés permises t, altitude, angle")
        autres = _mapping(d.get("autres") or {}, "lot.autres")
        seuils: tuple[Seuil, ...] = ()
        fichier_evt: Path | None = None
        colonne_phase: str | None = None
        evts = d.get("evenements")
        if evts is not None:
            if not isinstance(evts, Mapping):
                raise ErreurLot("lot.evenements : un dictionnaire est attendu (seuils, fichier ou colonne)")
            if len(evts) != 1 or set(evts) - {"seuils", "fichier", "colonne"}:
                raise ErreurLot("lot.evenements : exactement une clé parmi seuils, fichier, colonne")
            if "seuils" in evts:
                if not isinstance(evts["seuils"], list):
                    raise ErreurLot("lot.evenements.seuils : une liste de {nom, condition}")
                liste = []
                for i, s in enumerate(evts["seuils"]):
                    ou = f"lot.evenements.seuils[{i}]"
                    formes = [c for c in ("condition", *_EXTREMA) if isinstance(s, Mapping) and c in s]
                    if not isinstance(s, Mapping) or len(formes) != 1 or set(s) != {"nom", formes[0]}:
                        raise ErreurLot(f"{ou} : clés attendues nom et une seule parmi "
                                        "condition, maximum, minimum")
                    if formes[0] == "condition":
                        liste.append(Seuil.depuis_texte(str(s["nom"]), str(s["condition"]), ou))
                    else:
                        liste.append(Seuil(nom=str(s["nom"]), colonne=str(s[formes[0]]),
                                           operateur=formes[0], valeur=float("nan")))
                seuils = tuple(liste)
            elif "fichier" in evts:
                fichier_evt = _absolu(str(evts["fichier"]), base)
            else:
                colonne_phase = str(evts["colonne"])
        phases = d.get("phases") or []
        if not isinstance(phases, list):
            raise ErreurLot("lot.phases : une liste de noms est attendue")
        return cls(
            fichiers=tuple(str(_absolu(str(f), base)) for f in fichiers),
            colonnes=colonnes,
            base=base,
            colonne_tir=None if d.get("colonne_tir") is None else str(d["colonne_tir"]),
            tirs_concatenes=_booleen(d.get("tirs_concatenes", False), "lot.tirs_concatenes"),
            unite_temps=unites.get("t", "s"),
            unite_altitude=unites.get("altitude", "m"),
            unite_angle=unites.get("angle", "deg"),
            autres=autres,
            seuils=seuils,
            fichier_evenements=fichier_evt,
            colonne_phase=colonne_phase,
            phases=tuple(str(p) for p in phases),
            jusqu_a=None if d.get("jusqu_a") is None else str(d["jusqu_a"]),
            tolerance_phia=float(d.get("tolerance_phia", 0.5)),
        )

    @classmethod
    def depuis_yaml(cls, chemin: str | Path) -> DeclarationLot:
        """Lit un YAML : sa section ``lot:``, ou tout le fichier s'il n'a que les clés d'un lot."""
        p = Path(chemin)
        if not p.is_file():
            raise ErreurLot(f"fichier introuvable : {p}")
        try:
            contenu = yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ErreurLot(f"{p.name} : YAML illisible : {exc}") from None
        if not isinstance(contenu, Mapping):
            raise ErreurLot(f"{p.name} : un dictionnaire YAML est attendu")
        section = contenu.get("lot", contenu)
        return cls.depuis_dict(section, p.resolve().parent)

    def chemins(self) -> list[Path]:
        """Les fichiers CSV, motifs développés, triés, sans doublon."""
        trouves: list[Path] = []
        for motif in self.fichiers:
            liste = sorted(glob.glob(motif)) if glob.has_magic(motif) else [motif]
            if not liste or not Path(liste[0]).exists():
                raise ErreurLot(f"lot.fichiers : aucun fichier pour {motif!r}")
            trouves += [Path(f) for f in liste if Path(f) not in trouves]
        return trouves

    def decrire(self) -> list[tuple[str, str]]:
        """(clé, valeur) lisibles, pour le rapport."""
        lignes = [("unités", f"t en {self.unite_temps}, altitude en {self.unite_altitude}, "
                             f"angles en {self.unite_angle}")]
        if self.colonne_tir:
            lignes.append(("tirs", f"colonne {self.colonne_tir}"))
        if self.seuils:
            lignes.append(("événements", " ; ".join(f"{s.nom} : {s.decrire()}" for s in self.seuils)))
        elif self.fichier_evenements:
            lignes.append(("événements", f"fichier {self.fichier_evenements.name}"))
        elif self.colonne_phase:
            lignes.append(("événements", f"changements de la colonne {self.colonne_phase}"))
        if self.jusqu_a:
            lignes.append(("domaine utile", f"jusqu'à « {self.jusqu_a} »"))
        return lignes


def _booleen(valeur: Any, ou: str) -> bool:
    if not isinstance(valeur, bool):
        raise ErreurLot(f"{ou} : true ou false attendu, reçu {valeur!r}")
    return valeur


def _mapping(valeur: Any, ou: str) -> dict[str, str]:
    if not isinstance(valeur, Mapping):
        raise ErreurLot(f"{ou} : un dictionnaire est attendu, reçu {type(valeur).__name__}")
    return {str(k): str(v) for k, v in valeur.items()}


def _absolu(chemin: str, base: Path) -> Path:
    p = Path(chemin).expanduser()
    return p if p.is_absolute() else base / p


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


def _lire_csv(chemin: Path) -> pd.DataFrame:
    try:
        df = pd.read_csv(chemin, sep=None, engine="python", comment="#")
    except (pd.errors.ParserError, UnicodeDecodeError, ValueError) as exc:
        raise ErreurLot(f"{chemin.name} illisible comme CSV : {exc}") from None
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _numerique(df: pd.DataFrame, nom: str, ou: str) -> Tableau:
    if nom not in df.columns:
        raise ErreurLot(f"{ou} : colonne {nom!r} absente ; colonnes : {', '.join(map(str, df.columns))}")
    return np.asarray(pd.to_numeric(df[nom], errors="coerce").to_numpy(dtype=float))


@dataclass
class _Tir:
    """Un tir en cours de lecture (unités internes)."""

    nom: str
    valeurs: dict[str, Tableau]
    scenario: str = ""
    libelles_phase: NDArray[np.str_] | None = None
    evenements: list[Evenement] = field(default_factory=list)


def _tirs_du_fichier(decl: DeclarationLot, chemin: Path, constats: list[Constat],
                     plusieurs_fichiers: bool) -> list[_Tir]:
    df = _lire_csv(chemin)
    ou = chemin.name
    if decl.colonne_tir is not None:
        if decl.colonne_tir not in df.columns:
            raise ErreurLot(f"{ou} : colonne de tir {decl.colonne_tir!r} absente")
        groupes = [(str(k), g) for k, g in df.groupby(decl.colonne_tir, sort=False)]
        groupes = [(f"{chemin.stem}:{k}" if plusieurs_fichiers else k, g) for k, g in groupes]
    elif decl.tirs_concatenes:
        colonne_t = decl.colonnes["t"]
        if colonne_t not in df.columns:
            raise ErreurLot(f"{ou} : colonne {colonne_t!r} absente (rôle t)")
        t = pd.to_numeric(df[colonne_t], errors="coerce").to_numpy(dtype=float)
        # un nouveau tir dès que le temps recule (les NaN ne coupent pas : ils seront retirés)
        precedent = pd.Series(t).ffill().shift().to_numpy()
        debuts = np.flatnonzero(t < precedent)
        bornes = [0, *debuts.tolist(), len(df)]
        groupes = [(f"{chemin.stem}:{k + 1:03d}", df.iloc[a:b])
                   for k, (a, b) in enumerate(zip(bornes[:-1], bornes[1:]))]
    else:
        groupes = [(chemin.stem, df)]
    facteurs = {"t": UNITES_TEMPS[decl.unite_temps], "altitude": UNITES_LONGUEUR[decl.unite_altitude]}
    angle = UNITES_ANGLE[decl.unite_angle] * 180.0 / np.pi  # vers des degrés
    for role in ("alpha", "beta", "phia", *BRAQUAGES):
        facteurs[role] = angle
    connues = {*decl.colonnes.values(), *decl.autres, decl.colonne_tir, decl.colonne_phase}
    tirs = []
    for nom, g in groupes:
        g = g.reset_index(drop=True)
        valeurs = {role: _numerique(g, col, ou) * facteurs.get(role, 1.0)
                   for role, col in decl.colonnes.items()}
        valeurs |= {col: _numerique(g, col, ou) for col in decl.autres}
        # Colonnes numériques non déclarées : gardées comme info, signalées une fois par fichier.
        libres = [c for c in g.columns if c not in connues and pd.api.types.is_numeric_dtype(g[c])]
        valeurs |= {c: _numerique(g, c, ou) for c in libres}
        libelles = None
        if decl.colonne_phase is not None:
            if decl.colonne_phase not in g.columns:
                raise ErreurLot(f"{ou} : colonne de phase {decl.colonne_phase!r} absente")
            libelles = g[decl.colonne_phase].astype(str).str.strip().to_numpy(dtype=str)
        # un fichier n'est un scénario que s'il regroupe des tirs ; un tir par fichier : aucun
        groupe = decl.colonne_tir is not None or decl.tirs_concatenes
        tirs.append(_Tir(nom=nom, valeurs=valeurs, scenario=chemin.stem if groupe else "",
                         libelles_phase=libelles))
    if libres := [c for c in df.columns
                  if c not in connues and pd.api.types.is_numeric_dtype(df[c])]:
        constats.append(Constat(INFO, "colonne_non_declaree",
                                f"{ou} : colonne(s) non déclarée(s) gardée(s) en info : {', '.join(libres)}",
                                "les déclarer dans lot.autres (axe ou info)"))
    return tirs


def _nettoyer(tir: _Tir, constats: list[Constat]) -> _Tir | None:
    """Retire les instants incomplets ; vérifie le temps ; ``None`` si le tir est inutilisable."""
    requis = [r for r in ROLES if r in tir.valeurs]
    finis = np.all([np.isfinite(tir.valeurs[r]) for r in requis], axis=0)
    if not finis.all():
        constats.append(Constat(ALERTE, "instants_incomplets",
                                f"{tir.nom} : {int((~finis).sum())} instant(s) avec une valeur manquante "
                                "ou non numérique, retiré(s)"))
        tir.valeurs = {k: v[finis] for k, v in tir.valeurs.items()}
        if tir.libelles_phase is not None:
            tir.libelles_phase = tir.libelles_phase[finis]
    t = tir.valeurs["t"]
    if len(t) < 2:
        constats.append(Constat(ALERTE, "tir_trop_court", f"{tir.nom} : moins de deux instants, ignoré"))
        return None
    pas = np.diff(t)
    if np.any(pas <= 0):
        k = int(np.flatnonzero(pas <= 0)[0])
        nature = "dupliqué" if pas[k] == 0 else "décroissant"
        conseil = (" ; plusieurs tirs bout à bout dans le fichier : lot.tirs_concatenes: true"
                   if nature == "décroissant" else "")
        raise ErreurLot(f"{tir.nom} : temps {nature} entre les instants {k + 1} et {k + 2} "
                        f"(t = {t[k]:g} puis {t[k + 1]:g} s) ; il doit être strictement croissant"
                        + conseil)
    return tir


def _evenements_fichier(chemin: Path) -> list[tuple[str | None, Evenement]]:
    if not chemin.is_file():
        raise ErreurLot(f"lot.evenements.fichier : introuvable : {chemin}")
    with open(chemin, encoding="utf-8") as f:
        lignes = [ligne for ligne in f if ligne.strip() and not ligne.lstrip().startswith("#")]
    lecteur = csv.DictReader(lignes)
    champs = set(lecteur.fieldnames or ())
    if not {"t", "nom"} <= champs:
        raise ErreurLot(f"{chemin.name} : colonnes t et nom attendues (et tir, facultative)")
    try:
        return [(r["tir"].strip() if "tir" in champs and r["tir"] else None,
                 Evenement(t=float(r["t"]), nom=r["nom"].strip())) for r in lecteur]
    except ValueError as exc:
        raise ErreurLot(f"{chemin.name} : {exc}") from None


def _seuil(tir: _Tir, s: Seuil) -> Evenement | None:
    if s.colonne not in tir.valeurs:
        raise ErreurLot(f"événement « {s.nom} » : colonne {s.colonne!r} inconnue ; "
                        f"connues : {', '.join(tir.valeurs)}")
    if s.operateur in _EXTREMA:
        v = tir.valeurs[s.colonne]
        k = int(np.argmax(v) if s.operateur == "maximum" else np.argmin(v))
        return Evenement(t=float(tir.valeurs["t"][k]), nom=s.nom) if 0 < k < len(v) - 1 else None
    vrai = _OPERATEURS[s.operateur](tir.valeurs[s.colonne], s.valeur)
    bascules = np.flatnonzero(vrai[1:] & ~vrai[:-1]) + 1
    return Evenement(t=float(tir.valeurs["t"][bascules[0]]), nom=s.nom) if len(bascules) else None


def _evenements(decl: DeclarationLot, tirs: list[_Tir], constats: list[Constat]) -> list[str]:
    """Remplit ``tir.evenements`` ; renvoie les noms d'événements dans l'ordre du vol."""
    if decl.seuils:
        for tir in tirs:
            tir.evenements = [e for s in decl.seuils if (e := _seuil(tir, s)) is not None]
        noms = [s.nom for s in decl.seuils]
    elif decl.fichier_evenements is not None:
        lus = _evenements_fichier(decl.fichier_evenements)
        connus = {t.nom for t in tirs}
        inconnus = sorted({n for n, _ in lus if n is not None and n not in connus})
        if inconnus:
            constats.append(Constat(ALERTE, "evenement_tir_inconnu",
                                    f"événements de tirs absents du lot : {', '.join(inconnus[:5])}"))
        for tir in tirs:
            tir.evenements = [e for n, e in lus if n is None or n == tir.nom]
        noms = list(dict.fromkeys(e.nom for _, e in lus))
    elif decl.colonne_phase is not None:
        for tir in tirs:
            lib = tir.libelles_phase
            assert lib is not None
            k = np.flatnonzero(lib[1:] != lib[:-1]) + 1
            tir.evenements = [Evenement(t=float(tir.valeurs["t"][i]), nom=str(lib[i])) for i in k]
        noms = list(dict.fromkeys(str(x) for tir in tirs
                                  for x in (tir.libelles_phase if tir.libelles_phase is not None else ())))
        return noms  # ici les noms sont ceux des phases, première comprise
    else:
        return []
    for tir in tirs:
        tir.evenements.sort(key=lambda e: e.t)
    # Ordre du vol : instant médian de chaque événement sur le lot.
    medianes = {n: float(np.median([e.t for tir in tirs for e in tir.evenements if e.nom == n] or [np.inf]))
                for n in noms}
    absents = {n: sum(all(e.nom != n for e in tir.evenements) for tir in tirs) for n in noms}
    for n, n_absents in absents.items():
        if n_absents:
            constats.append(Constat(ALERTE if n_absents == len(tirs) else INFO, "evenement_absent",
                                    f"événement « {n} » absent de {n_absents} tir(s) sur {len(tirs)}"))
    return sorted(noms, key=lambda n: medianes[n])


def _phases(decl: DeclarationLot, tir: _Tir, noms_evt: list[str]) -> NDArray[np.int64]:
    """Numéro de phase de chaque instant."""
    t = tir.valeurs["t"]
    if decl.colonne_phase is not None:
        assert tir.libelles_phase is not None
        index = {n: i for i, n in enumerate(noms_evt)}
        return np.array([index[x] for x in tir.libelles_phase], dtype=np.int64)
    phase = np.zeros(len(t), dtype=np.int64)
    rang = {n: i + 1 for i, n in enumerate(noms_evt)}
    for e in tir.evenements:
        phase = np.where(t >= e.t, np.maximum(phase, rang[e.nom]), phase)
    return phase


def _noms_phases(decl: DeclarationLot, noms_evt: list[str]) -> tuple[str, ...]:
    if decl.colonne_phase is not None:
        n_attendu, defaut = len(noms_evt), tuple(noms_evt)
    else:
        n_attendu = len(noms_evt) + 1
        defaut = ("début", *(f"après {n}" for n in noms_evt)) if noms_evt else ("vol",)
    if not decl.phases:
        return defaut
    if len(decl.phases) != n_attendu:
        raise ErreurLot(f"lot.phases : {n_attendu} nom(s) attendu(s) (événements : "
                        f"{', '.join(noms_evt) or 'aucun'}), {len(decl.phases)} donné(s)")
    return decl.phases


@dataclass(frozen=True, eq=False)
class Lot:
    """Tous les instants de tous les tirs, à plat (un tableau par grandeur, même longueur).

    ``valeurs`` porte les rôles canoniques présents (t, mach, altitude, alpha, beta, phia,
    DL, DM, DN), les grandeurs calculées (alphat, qbar, dt) et les colonnes libres ;
    ``tir`` et ``phase`` sont des indices dans ``noms_tirs`` et ``noms_phases``.
    """

    valeurs: Mapping[str, Tableau]
    tir: NDArray[np.int64]
    phase: NDArray[np.int64]
    noms_tirs: tuple[str, ...]
    noms_phases: tuple[str, ...]
    evenements: Mapping[str, tuple[Evenement, ...]]
    roles_autres: Mapping[str, str]
    declaration: DeclarationLot
    fichiers: tuple[Path, ...]
    constats: tuple[Constat, ...] = ()
    #: Scénario de chaque tir, dans l'ordre de ``noms_tirs`` : le nom du fichier qui regroupe
    #: plusieurs tirs (``colonne_tir`` ou ``tirs_concatenes``), ``""`` pour un tir par fichier.
    scenarios: tuple[str, ...] = ()

    # -- construction -------------------------------------------------------

    @classmethod
    def depuis_declaration(cls, decl: DeclarationLot) -> Lot:
        """Lit les fichiers, nettoie, découpe en phases, coupe à ``jusqu_a``, calcule."""
        constats: list[Constat] = []
        chemins = decl.chemins()
        bruts: list[_Tir] = []
        for chemin in chemins:
            bruts += _tirs_du_fichier(decl, chemin, constats, len(chemins) > 1)
        noms = [t.nom for t in bruts]
        if len(set(noms)) != len(noms):
            raise ErreurLot("lot : deux tirs portent le même nom ; utiliser colonne_tir ou renommer")
        tirs = [t for b in bruts if (t := _nettoyer(b, constats)) is not None]
        if not tirs:
            raise ErreurLot("lot : aucun tir utilisable")
        noms_evt = _evenements(decl, tirs, constats)
        noms_phases = _noms_phases(decl, noms_evt)
        if decl.jusqu_a is not None:
            evt_connus = noms_evt if decl.colonne_phase is None else noms_evt[1:]
            if decl.jusqu_a not in evt_connus:
                raise ErreurLot(f"lot.jusqu_a : événement « {decl.jusqu_a} » inconnu ; "
                                f"connus : {', '.join(evt_connus) or 'aucun'}")
        morceaux: dict[str, list[Tableau]] = {}
        tir_idx, phase_idx = [], []
        sans_fin = 0
        for i, tir in enumerate(tirs):
            phase = _phases(decl, tir, noms_evt)
            garde = np.ones(len(phase), dtype=bool)
            if decl.jusqu_a is not None:
                fin = [e.t for e in tir.evenements if e.nom == decl.jusqu_a]
                if fin:
                    garde = tir.valeurs["t"] <= fin[0]
                else:
                    sans_fin += 1
            v = {k: x[garde] for k, x in tir.valeurs.items()}
            v["dt"] = cond.pas_temporels(v["t"])
            v["alphat"] = cond.incidence_totale(v["alpha"], v["beta"])
            v["qbar"] = cond.pression_dynamique(v["mach"], v["altitude"])
            for k, x in v.items():
                morceaux.setdefault(k, []).append(x)
            tir_idx.append(np.full(int(garde.sum()), i, dtype=np.int64))
            phase_idx.append(phase[garde])
        if sans_fin:
            constats.append(Constat(ALERTE, "sans_fin_de_domaine",
                                    f"{sans_fin} tir(s) sans l'événement « {decl.jusqu_a} » : gardés en entier"))
        manquants = {k for k in morceaux if len(morceaux[k]) != len(tirs)}
        if manquants:
            raise ErreurLot(f"lot : colonne(s) présente(s) dans une partie des fichiers seulement : "
                            f"{', '.join(sorted(manquants))}")
        valeurs = {k: np.concatenate(x) for k, x in morceaux.items()}
        phia_calcule = cond.roulis_aerodynamique(valeurs["alpha"], valeurs["beta"])
        if "phia" in valeurs:
            constats += _controle_phia(valeurs, phia_calcule, decl.tolerance_phia)
        else:
            valeurs["phia"] = phia_calcule
        roles_autres = {c: decl.autres.get(c, "info") for c in valeurs
                        if c not in ROLES and c not in CALCULEES}
        return cls(
            valeurs=valeurs,
            tir=np.concatenate(tir_idx),
            phase=np.concatenate(phase_idx),
            noms_tirs=tuple(t.nom for t in tirs),
            noms_phases=noms_phases,
            evenements={t.nom: tuple(t.evenements) for t in tirs},
            roles_autres=roles_autres,
            declaration=decl,
            fichiers=tuple(chemins),
            constats=tuple(constats),
            scenarios=tuple(t.scenario for t in tirs),
        )

    @classmethod
    def depuis_yaml(cls, chemin: str | Path) -> Lot:
        """Raccourci : déclaration lue dans un YAML, puis lecture des fichiers."""
        return cls.depuis_declaration(DeclarationLot.depuis_yaml(chemin))

    # -- accès --------------------------------------------------------------

    def __getitem__(self, nom: str) -> Tableau:
        try:
            return self.valeurs[nom]
        except KeyError:
            raise KeyError(f"grandeur {nom!r} absente du lot ; présentes : {', '.join(self.valeurs)}") from None

    @property
    def n_tirs(self) -> int:
        return len(self.noms_tirs)

    @property
    def n_instants(self) -> int:
        return len(self.tir)

    @property
    def noms_scenarios(self) -> tuple[str, ...]:
        """Les scénarios, dans l'ordre des fichiers."""
        return tuple(dict.fromkeys(self.scenarios))

    def scenario_des_tirs(self) -> NDArray[np.int64]:
        """Indice (dans ``noms_scenarios``) du scénario de chaque tir."""
        noms = self.noms_scenarios
        return np.asarray([noms.index(s) for s in self.scenarios], dtype=np.int64)

    def scenario_des_instants(self) -> NDArray[np.int64]:
        """Indice du scénario de chaque instant."""
        return self.scenario_des_tirs()[self.tir]

    @property
    def braquages(self) -> tuple[str, ...]:
        """Les braquages présents dans le lot (une fusée passive n'en a aucun)."""
        return tuple(b for b in BRAQUAGES if b in self.valeurs)

    @property
    def axes_libres(self) -> tuple[str, ...]:
        """Colonnes libres déclarées ``axe`` : elles comptent dans le domaine."""
        return tuple(c for c, r in self.roles_autres.items() if r == "axe")

    def duree(self) -> NDArray[np.float64]:
        """Durée de chaque tir (s)."""
        return np.asarray([self["dt"][self.tir == i].sum() for i in range(self.n_tirs)])

    def sous_lot(self, tirs: Sequence[int]) -> Lot:
        """Le lot restreint à certains tirs (indices), renumérotés dans l'ordre donné."""
        index = np.asarray(tirs, dtype=np.int64)
        garde = np.isin(self.tir, index)
        renum = np.full(self.n_tirs, -1, dtype=np.int64)
        renum[index] = np.arange(len(index))
        noms = tuple(self.noms_tirs[i] for i in index)
        return Lot(
            valeurs={k: v[garde] for k, v in self.valeurs.items()},
            tir=renum[self.tir[garde]],
            phase=self.phase[garde],
            noms_tirs=noms,
            noms_phases=self.noms_phases,
            evenements={n: self.evenements[n] for n in noms},
            roles_autres=self.roles_autres,
            declaration=self.declaration,
            fichiers=self.fichiers,
            constats=self.constats,
            scenarios=tuple(self.scenarios[i] for i in index) if self.scenarios else (),
        )

    def vers_dataframe(self) -> pd.DataFrame:
        """Une ligne par instant : tir, phase, rôles, calculées, colonnes libres."""
        ordre = [*[r for r in ROLES if r in self.valeurs], *CALCULEES,
                 *[c for c in self.valeurs if c not in ROLES and c not in CALCULEES]]
        df = pd.DataFrame({k: self.valeurs[k] for k in ordre})
        df.insert(0, "phase", np.asarray(self.noms_phases, dtype=object)[self.phase])
        df.insert(0, "tir", np.asarray(self.noms_tirs, dtype=object)[self.tir])
        if len(self.noms_scenarios) > 1:
            df.insert(0, "scenario", np.asarray(self.scenarios, dtype=object)[self.tir])
        return df


def _controle_phia(valeurs: Mapping[str, Tableau], calcule: Tableau, tolerance: float) -> list[Constat]:
    defini = valeurs["alphat"] > cond.ALPHAT_PHIA_DEFINI
    if not defini.any():
        return []
    ecart = np.abs(cond.ecart_angulaire(valeurs["phia"][defini], calcule[defini]))
    k = int(np.argmax(ecart))
    message = (f"φa lu contre φa(α, β) : écart max {ecart[k]:.3g}° "
               f"(α = {valeurs['alpha'][defini][k]:.3g}°, β = {valeurs['beta'][defini][k]:.3g}°), "
               f"tolérance {tolerance:g}°")
    if ecart[k] > tolerance:
        part = float((ecart > tolerance).mean())
        return [Constat(ERREUR, "phia_incoherent", f"{message} ; {part:.1%} des instants hors tolérance",
                        "vérifier la convention de φa (cfd-doe : atan2(sin β, sin α cos β), 0–360°) "
                        "ou la colonne déclarée")]
    return [Constat(INFO, "phia_coherent", message)]


# ---------------------------------------------------------------------------
# Proposition d'une déclaration
# ---------------------------------------------------------------------------


def _cle(nom: str) -> str:
    return re.sub(r"[\s_\-()\[\]]", "", nom.lower())


def proposer_declaration(fichiers: Sequence[Path]) -> tuple[dict[str, Any], list[str]]:
    """Devine la section ``lot:`` d'après l'en-tête du premier CSV (alias de :data:`ALIAS`).

    Renvoie le dictionnaire et les remarques (rôles obligatoires non trouvés…).
    """
    if not fichiers:
        raise ErreurLot("aucun fichier à inspecter")
    df = _lire_csv(fichiers[0])
    colonnes: dict[str, str] = {}
    pris: set[str] = set()
    for role, alias in ALIAS.items():
        for c in df.columns:
            if c not in pris and _cle(c) in alias:
                colonnes[role] = c
                pris.add(c)
                break
    remarques = [f"rôle obligatoire « {r} » non reconnu : à renseigner" for r in ROLES_OBLIGATOIRES
                 if r not in colonnes]
    autres = {c: "info" for c in df.columns if c not in pris and pd.api.types.is_numeric_dtype(df[c])}
    texte = [c for c in df.columns if c not in pris and c not in autres]
    if texte:
        remarques.append(f"colonne(s) non numérique(s) ({', '.join(texte)}) : "
                         "colonne_tir ou evenements.colonne ?")
    if autres:
        remarques.append("colonnes libres proposées en info : passer en axe celles qui font le domaine")
    dossiers = {f.parent for f in fichiers}
    motif = (str(fichiers[0].parent / "*.csv") if len(dossiers) == 1 and len(fichiers) > 1
             else str(fichiers[0]))
    d: dict[str, Any] = {"fichiers": motif, "colonnes": colonnes,
                         "unites": {"t": "s", "altitude": "m", "angle": "deg"}}
    if autres:
        d["autres"] = autres
    return {"lot": d}, remarques
