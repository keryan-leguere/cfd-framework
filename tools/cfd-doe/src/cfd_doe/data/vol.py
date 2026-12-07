"""Fichier ``VOL.yaml`` : le domaine à calculer quand on connaît les trajectoires (partie 3).

::

    nom: Fusée, lot de 24 tirs
    lot: LOT.yaml                    # YAML avec une section lot: (cfd-trajcast), ou la section en ligne
    etude: ETUDE.yaml                # partie 1 : symétries, repère ; sans elle, pas de repli
    grille:                          # la grille de la future table
      mach: [0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.7]
      alpha: {pas: 2.5}              # niveaux multiples du pas, encadrant le lot
      beta: {pas: 2.5}
      DM: {pas: 2.5, de: -20, a: 20} # bornes imposées
      altitude: [0, 5000, 10000, 20000]   # grandeur du lot : lue à chaque instant
    parametres:                      # axes croisés : NE viennent PAS de la trajectoire,
      NPR: {de: 1, a: 9, n: 5}       # chaque point de vol est calculé à chaque niveau
      # NPR: [1, 3, 5, 7, 9]         # … ou les niveaux ; {de, a, pas} aussi
    plans: {masque: {type: factoriel}}   # plans de la partie 2 (REMPLISSAGE_VOL.yaml généré)
    retenu: masque                   # le plan écrit dans doe.csv (défaut : le niveau le plus large)
    poids: impulsion                 # temps | impulsion (q̄·dt) | uniforme : pondère les HDR
    hdr: [0.99, 0.999]               # parts du poids comparées dans le rapport
    marge: {alpha: 1, beta: 1}       # cellules ajoutées de part et d'autre, par axe
    fidelite: {fin: 0.99, grossier: tout}   # niveaux du masque : part du poids (HDR) ou « tout »
                                     #   (cellules visitées) ; marge appliquée à chacun
    diagonales: false                # marge en croix (défaut) ou dans toutes les directions
    bandes: {axe: mach, bornes: [0.1, 0.8, 1.2, 2.0, 3.0, 4.7]}   # comparaison « pavés par bande »
    validation:
      tenus_a_l_ecart: 0.25          # part des tirs gardés pour mesurer la couverture
      tirages: 5
      graine: 0
      appris: [6, 12, 18]            # tailles de lot d'apprentissage (défaut : 4 tailles)
    sortie: {dossier: DOMAINE_VOL}

Les chemins sont relatifs au fichier. Clés inconnues refusées.

**Paramètres croisés.** Seules leurs bornes sont connues (pas de colonne dans le lot) : on fait
l'hypothèse que chaque point de vol peut les rencontrer toutes, avec la même chance, du min au
max (loi uniforme). Rien ne les réduit donc : chaque nœud du masque est calculé à chacun de
leurs niveaux, et leur poids est le même à chaque niveau.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from cfd_doe.data.etude import ErreurEtude
from cfd_doe.data.format import DECIMALES_NOEUD, formater_nombre

__all__ = ["POIDS", "AxeGrille", "ErreurVol", "Validation", "Vol", "charger_vol", "vol_depuis_dict"]

#: Pondération des cellules : temps passé, impulsion aérodynamique q̄·dt, ou un par instant.
POIDS = ("temps", "impulsion", "uniforme")

_CLES = {
    "nom",
    "etude",
    "lot",
    "grille",
    "parametres",
    "plans",
    "retenu",
    "poids",
    "hdr",
    "fidelite",
    "marge",
    "diagonales",
    "bandes",
    "validation",
    "sortie",
}


class ErreurVol(ErreurEtude):
    """Fichier de vol invalide : le message dit où et quoi faire."""


@dataclass(frozen=True)
class AxeGrille:
    """Les niveaux d'un axe : donnés (``valeurs``), ou un ``pas`` (bornes ``de``/``a`` ou tirées du lot)."""

    nom: str
    valeurs: tuple[float, ...] | None = None
    pas: float | None = None
    de: float | None = None
    a: float | None = None

    def decrire(self) -> str:
        if self.valeurs is not None:
            return f"{len(self.valeurs)} niveaux donnés"
        assert self.pas is not None
        if self.de is None or self.a is None:
            bornes = "bornes du lot"
        else:
            bornes = f"de {formater_nombre(self.de, 6)} à {formater_nombre(self.a, 6)}"
        return f"pas {formater_nombre(self.pas, 6)}, {bornes}"


@dataclass(frozen=True)
class Validation:
    """Couverture mesurée sur des tirs tenus à l'écart (§4.2 du document 03)."""

    tenus_a_l_ecart: float = 0.25
    tirages: int = 5
    graine: int = 0
    appris: tuple[int, ...] = ()


@dataclass(frozen=True)
class Vol:
    """Le contenu validé de ``VOL.yaml``."""

    lot: Path | Mapping[str, Any]
    grille: tuple[AxeGrille, ...]
    nom: str = ""
    base: Path = field(default_factory=Path.cwd)
    etude: Path | None = None
    poids: str = "impulsion"
    hdr: tuple[float, ...] = (0.99, 0.999)
    marge: Mapping[str, int] = field(default_factory=dict)
    diagonales: bool = False
    bandes_axe: str | None = None
    bandes_bornes: tuple[float, ...] = ()
    validation: Validation = field(default_factory=Validation)
    dossier: Path = Path("DOMAINE_VOL")
    source: str = ""
    #: Axes croisés (NPR…) : indépendants de la trajectoire, tous leurs niveaux à chaque point.
    parametres: Mapping[str, tuple[float, ...]] = field(default_factory=dict)
    #: Plans de la partie 2, recopiés tels quels dans le REMPLISSAGE_VOL.yaml généré.
    plans: Mapping[str, Any] = field(default_factory=dict)
    #: Plan écrit dans ``doe.csv`` (``None`` : le niveau de fidélité le plus large).
    retenu: str | None = None
    #: Niveaux de fidélité, du plus étroit au plus large : (nom, part du poids ; ``None`` = tout).
    fidelite: tuple[tuple[str, float | None], ...] = ()

    @property
    def axes(self) -> tuple[str, ...]:
        return tuple(a.nom for a in self.grille)


def _fidelite(valeur: Any) -> tuple[tuple[str, float | None], ...]:
    """``{nom: part | tout}`` → niveaux rangés du plus étroit au plus large."""
    if valeur is None:
        return ()
    if not isinstance(valeur, Mapping) or not valeur:
        raise ErreurVol("fidelite : {nom: part du poids dans ]0, 1] ou « tout »}")
    niveaux: list[tuple[str, float | None]] = []
    for nom, part in valeur.items():
        if isinstance(part, str) and part.strip().lower() == "tout":
            niveaux.append((str(nom), None))
            continue
        x = _nombre(part, f"fidelite.{nom}")
        if not 0 < x <= 1:
            raise ErreurVol(f"fidelite.{nom} : part du poids dans ]0, 1], ou « tout »")
        niveaux.append((str(nom), x))
    parts = [p for _, p in niveaux]
    if len(set(parts)) != len(parts):
        raise ErreurVol("fidelite : deux niveaux de même part")
    return tuple(sorted(niveaux, key=lambda t: 2.0 if t[1] is None else t[1]))


def _nombre(valeur: Any, ou: str) -> float:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise ErreurVol(f"{ou} : un nombre est attendu, reçu {valeur!r}")
    return float(valeur)


def _axe(nom: str, spec: Any) -> AxeGrille:
    ou = f"grille.{nom}"
    if isinstance(spec, list):
        spec = {"valeurs": spec}
    if not isinstance(spec, Mapping):
        raise ErreurVol(f"{ou} : une liste de niveaux, ou {{pas: …}}, ou {{valeurs: […]}}")
    inconnues = set(spec) - {"valeurs", "pas", "de", "a"}
    if inconnues:
        raise ErreurVol(f"{ou} : clé(s) inconnue(s) {', '.join(sorted(map(str, inconnues)))}")
    if ("valeurs" in spec) == ("pas" in spec):
        raise ErreurVol(f"{ou} : soit valeurs, soit pas")
    if "valeurs" in spec:
        if set(spec) != {"valeurs"} or not isinstance(spec["valeurs"], list):
            raise ErreurVol(f"{ou}.valeurs : une liste de niveaux, sans pas ni bornes")
        valeurs = tuple(_nombre(v, ou) for v in spec["valeurs"])
        if len(valeurs) < 2 or any(b <= a for a, b in zip(valeurs, valeurs[1:])):
            raise ErreurVol(f"{ou} : au moins deux niveaux strictement croissants")
        return AxeGrille(nom, valeurs=valeurs)
    pas = _nombre(spec["pas"], f"{ou}.pas")
    if pas <= 0:
        raise ErreurVol(f"{ou}.pas : un pas positif")
    if ("de" in spec) != ("a" in spec):
        raise ErreurVol(f"{ou} : de et a vont ensemble")
    de = a = None
    if "de" in spec:
        de, a = _nombre(spec["de"], f"{ou}.de"), _nombre(spec["a"], f"{ou}.a")
        if a <= de:
            raise ErreurVol(f"{ou} : a doit dépasser de")
    return AxeGrille(nom, pas=pas, de=de, a=a)


def _entier(valeur: Any, ou: str, minimum: int = 0) -> int:
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur < minimum:
        raise ErreurVol(f"{ou} : un entier ≥ {minimum} est attendu, reçu {valeur!r}")
    return valeur


def _validation(d: Any) -> Validation:
    if d is None:
        return Validation()
    if not isinstance(d, Mapping):
        raise ErreurVol("validation : un dictionnaire est attendu")
    inconnues = set(d) - {"tenus_a_l_ecart", "tirages", "graine", "appris"}
    if inconnues:
        raise ErreurVol(f"validation : clé(s) inconnue(s) {', '.join(sorted(map(str, inconnues)))}")
    part = _nombre(d.get("tenus_a_l_ecart", 0.25), "validation.tenus_a_l_ecart")
    if not 0 < part < 1:
        raise ErreurVol("validation.tenus_a_l_ecart : une part dans ]0, 1[")
    appris = d.get("appris", [])
    if not isinstance(appris, list):
        raise ErreurVol("validation.appris : une liste d'entiers")
    return Validation(
        tenus_a_l_ecart=part,
        tirages=_entier(d.get("tirages", 5), "validation.tirages", 1),
        graine=_entier(d.get("graine", 0), "validation.graine"),
        appris=tuple(_entier(n, "validation.appris", 1) for n in appris),
    )


def vol_depuis_dict(d: Mapping[str, Any], base: Path, source: str = "") -> Vol:
    """Valide le contenu d'un ``VOL.yaml`` ; ``base`` = dossier des chemins relatifs."""
    if not isinstance(d, Mapping):
        raise ErreurVol("VOL : un dictionnaire YAML est attendu")
    inconnues = set(d) - _CLES
    if inconnues:
        raise ErreurVol(
            f"clé(s) inconnue(s) {', '.join(sorted(map(str, inconnues)))} ; "
            f"clés permises : {', '.join(sorted(_CLES))}"
        )
    for cle in ("lot", "grille"):
        if cle not in d:
            raise ErreurVol(f"{cle} : clé obligatoire absente")
    lot: Path | Mapping[str, Any]
    if isinstance(d["lot"], str):
        lot = base / d["lot"]
        if not lot.is_file():
            raise ErreurVol(f"lot : fichier introuvable : {lot}")
    elif isinstance(d["lot"], Mapping):
        lot = d["lot"]
    else:
        raise ErreurVol("lot : un chemin de YAML (section lot:) ou la section en ligne")
    if not isinstance(d["grille"], Mapping) or not d["grille"]:
        raise ErreurVol("grille : un axe au moins, {nom: niveaux}")
    grille = tuple(_axe(str(nom), spec) for nom, spec in d["grille"].items())
    poids = str(d.get("poids", "impulsion"))
    if poids not in POIDS:
        raise ErreurVol(f"poids : {poids!r} inconnu ; permis : {', '.join(POIDS)}")
    hdr = d.get("hdr", [0.99, 0.999])
    if not isinstance(hdr, list) or not all(
        isinstance(h, (int, float)) and 0 < h <= 1 for h in hdr
    ):
        raise ErreurVol("hdr : une liste de parts dans ]0, 1]")
    fidelite = _fidelite(d.get("fidelite"))
    marge = d.get("marge") or {}
    if not isinstance(marge, Mapping):
        raise ErreurVol("marge : {axe: nombre de cellules}")
    axes = {a.nom for a in grille}
    for nom, m in marge.items():
        if nom not in axes:
            raise ErreurVol(f"marge.{nom} : pas un axe de la grille ({', '.join(sorted(axes))})")
        _entier(m, f"marge.{nom}")
    bandes = d.get("bandes")
    bandes_axe: str | None = None
    bornes: tuple[float, ...] = ()
    if bandes is not None:
        if not isinstance(bandes, Mapping) or set(bandes) != {"axe", "bornes"}:
            raise ErreurVol("bandes : {axe: …, bornes: […]}")
        bandes_axe = str(bandes["axe"])
        if bandes_axe not in axes:
            raise ErreurVol(f"bandes.axe : {bandes_axe!r} n'est pas un axe de la grille")
        if not isinstance(bandes["bornes"], list):
            raise ErreurVol("bandes.bornes : une liste croissante")
        bornes = tuple(_nombre(b, "bandes.bornes") for b in bandes["bornes"])
        if len(bornes) < 2 or any(b <= a for a, b in zip(bornes, bornes[1:])):
            raise ErreurVol("bandes.bornes : au moins deux bornes strictement croissantes")
    sortie = d.get("sortie") or {}
    if not isinstance(sortie, Mapping) or set(sortie) - {"dossier"}:
        raise ErreurVol("sortie : {dossier: …}")
    etude = d.get("etude")
    if etude is not None and not (base / str(etude)).is_file():
        raise ErreurVol(f"etude : fichier introuvable : {base / str(etude)}")
    bruts = d.get("parametres") or {}
    if not isinstance(bruts, Mapping):
        raise ErreurVol("parametres : {nom: [niveaux]} ou {nom: {de, a, n | pas}}")
    parametres: dict[str, tuple[float, ...]] = {}
    for nom, spec in bruts.items():
        ou = f"parametres.{nom}"
        if str(nom) in axes:
            raise ErreurVol(
                f"{ou} : déjà un axe de la grille ; un paramètre croisé ne se lit pas "
                "sur la trajectoire, il n'y figure pas"
            )
        valeurs = _niveaux_parametre(spec, ou)
        if len(set(valeurs)) != len(valeurs):
            raise ErreurVol(f"{ou} : niveau en double")
        parametres[str(nom)] = valeurs
    plans = d.get("plans") or {}
    if not isinstance(plans, Mapping):
        raise ErreurVol("plans : {nom: {type: …}} (format du fichier de remplissage)")
    if plans and etude is None:
        raise ErreurVol("plans : demande une etude (la partie 2 remplit ses sous-domaines)")
    retenu = d.get("retenu")
    # Les plans écrits : les factoriels par niveau de fidélité (ou « masque »), puis ceux d'ici.
    connus = [*(nom for nom, _ in fidelite), *([] if fidelite else ["masque"]), *map(str, plans)]
    if retenu is not None and str(retenu) not in connus:
        raise ErreurVol(f"retenu : {retenu!r} n'est pas un des plans ({', '.join(connus)})")
    return Vol(
        lot=lot,
        grille=grille,
        nom=str(d.get("nom", "")),
        base=base,
        etude=None if etude is None else base / str(etude),
        poids=poids,
        hdr=tuple(float(h) for h in hdr),
        fidelite=fidelite,
        marge={str(k): int(v) for k, v in marge.items()},
        diagonales=bool(d.get("diagonales", False)),
        bandes_axe=bandes_axe,
        bandes_bornes=bornes,
        validation=_validation(d.get("validation")),
        dossier=base / str(sortie.get("dossier", "DOMAINE_VOL")),
        source=source,
        parametres=parametres,
        plans=dict(plans),
        retenu=None if retenu is None else str(retenu),
    )


def _niveaux_parametre(spec: Any, ou: str) -> tuple[float, ...]:
    """Niveaux d'un paramètre croisé : une liste, ``{de, a, n}`` ou ``{de, a, pas}`` (bornes comprises)."""
    if isinstance(spec, list):
        if not spec:
            raise ErreurVol(f"{ou} : une liste de niveaux non vide")
        return tuple(sorted(_nombre(v, ou) for v in spec))
    if not isinstance(spec, Mapping):
        raise ErreurVol(f"{ou} : une liste de niveaux, ou {{de, a, n}}, ou {{de, a, pas}}")
    inconnues = set(spec) - {"de", "a", "n", "pas"}
    if inconnues:
        raise ErreurVol(f"{ou} : clé(s) inconnue(s) {', '.join(sorted(map(str, inconnues)))}")
    if "de" not in spec or "a" not in spec:
        raise ErreurVol(f"{ou} : de et a (les bornes) sont obligatoires")
    de, a = _nombre(spec["de"], f"{ou}.de"), _nombre(spec["a"], f"{ou}.a")
    if a <= de:
        raise ErreurVol(f"{ou} : a doit dépasser de")
    if ("n" in spec) == ("pas" in spec):
        raise ErreurVol(f"{ou} : soit n (nombre de niveaux), soit pas")
    if "n" in spec:
        n = _entier(spec["n"], f"{ou}.n", 2)
        return tuple(round(de + (a - de) * k / (n - 1), DECIMALES_NOEUD) + 0.0 for k in range(n))
    pas = _nombre(spec["pas"], f"{ou}.pas")
    if pas <= 0:
        raise ErreurVol(f"{ou}.pas : un pas positif")
    n = math.floor((a - de) / pas + 1e-9)
    niveaux = [round(de + k * pas, DECIMALES_NOEUD) + 0.0 for k in range(n + 1)]
    if abs(niveaux[-1] - a) > 1e-9 * max(1.0, abs(a)):
        raise ErreurVol(
            f"{ou} : (a − de) doit être un multiple du pas, pour garder les deux bornes"
        )
    return tuple(niveaux)


def charger_vol(chemin: str | Path) -> Vol:
    """Lit et valide un ``VOL.yaml``."""
    p = Path(chemin)
    if not p.is_file():
        raise ErreurVol(f"fichier introuvable : {p}")
    try:
        contenu = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ErreurVol(f"{p.name} : YAML illisible : {exc}") from None
    return vol_depuis_dict(contenu, p.resolve().parent, source=str(p))
