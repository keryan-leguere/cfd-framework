"""D'où vient le modèle aéro : un dossier MODELE_AERO, ou **n'importe quelle fonction** Python.

Tout ce que ``carac/`` demande à un modèle tient dans ``Source`` : une fonction
``calcul_aero(df) -> df`` à la forme standard (``ENTREES``, ``SORTIES``), sa longueur et sa surface de
référence. Le reste (nom, bornes, noms des domaines, dispersions) sert à l'affichage.

Deux façons de le donner, dans ``vehicule.yaml`` (section ``modele``) ou par ``--modele`` :

- ``/chemin/MODELE_AERO`` : un dossier de ce paquet, réel ou lien (``OUTILS/charger_modele.py``) ;
- ``mon_modele.py:calcul_aero`` : une fonction à soi, qui ne doit rien à ce paquet.

Le contrat complet et la marche à suivre : INTERFACE.md. ``contrat.py`` le vérifie.
"""

from __future__ import annotations

import importlib.util
import inspect
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from .silence import BAVARD, Silence

MODELE_AERO = Path(__file__).resolve().parents[2]

#: Les 19 colonnes données à ``calcul_aero`` : nom → sens, unité.
ENTREES: dict[str, str] = {
    "Mach": "nombre de Mach",
    "Altitude_m": "altitude pression, géopotentielle en atmosphère standard (m)",
    "alpha_deg": "incidence (deg)",
    "beta_deg": "dérapage (deg)",
    "DL": "braquage en roulis (deg)",
    "DM": "braquage en tangage (deg)",
    "DN": "braquage en lacet (deg)",
    "P_deg": "vitesse de roulis (deg/s)",
    "Q_deg": "vitesse de tangage (deg/s)",
    "R_deg": "vitesse de lacet (deg/s)",
    "alpha_point": "dérivée de l'incidence (deg/s)",
    "beta_point": "dérivée du dérapage (deg/s)",
    "xcdg": "CDG depuis le nez, x vers l'avant (m) : négatif",
    "ycdg": "CDG depuis le nez, y à droite (m)",
    "zcdg": "CDG depuis le nez, z vers le bas (m)",
    "iPropu": "propulsion : 0 éteinte, 1 allumée",
    "PP1": "paramètre propulsif 1",
    "PP2": "paramètre propulsif 2",
    "PP3": "paramètre propulsif 3",
}
#: Les coefficients aérodynamiques de la forme standard : six statiques, cinq amortissements
#: (par vitesse réduite P·L/2V, Q·L/2V, R·L/2V, en rad), deux amortissements temporels.
COEFFICIENTS_STATIQUES = ("CA", "CN", "CY", "Cl", "Cm", "Cn")
AMORTISSEMENTS = ("Clp", "CYr", "Cmq", "CNq", "Cnr")
AMORTISSEMENTS_TEMPORELS = ("Cmap", "Cnbp")
COEFFICIENTS = (*COEFFICIENTS_STATIQUES, *AMORTISSEMENTS, *AMORTISSEMENTS_TEMPORELS)
#: Sans elles, pas de carte d'identité. Un coefficient que le modèle n'a pas se rend à 0.
SORTIES_REQUISES = (*COEFFICIENTS, "iDomai")
#: Elles ne servent qu'au contrôle du contrat : absentes, ce qu'elles vérifient ne l'est pas.
SORTIES_CONTROLE = ("CA_tot", "CN_tot", "CY_tot", "Cl_tot", "Cm_tot", "Cn_tot", "Fx", "Fy", "Fz", "Mx", "My", "Mz")


class ErreurModele(ValueError):
    """Le modèle ne se charge pas, ou ne respecte pas la forme standard."""


@dataclass
class Source:
    """Un modèle prêt à être appelé. ``fonction(df) -> df`` ; ``dispersee(df, n, graine) -> df`` si elle existe."""

    fonction: Callable[[Any], Any]
    l_ref: float
    s_ref: float
    nom: str = "modèle"
    version: str = ""
    origine: str = ""  # d'où il vient, pour l'affichage
    x_ref: float | None = None  # point de référence des moments, m depuis le nez ; None : inconnu
    domaines: dict[int, str] = field(default_factory=dict)  # {iDomai: nom}, sans les numéros hors domaine
    hors_domaine: tuple[int, ...] = (0,)  # les iDomai qui veulent dire « hors domaine »
    hors_domaine_declare: bool = False  # dit par vehicule.yaml : cette liste est alors la seule règle
    bornes: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)  # par ENTREES
    ignores: tuple[str, ...] = ()
    dispersee: Callable[[Any, int, int | None], Any] | None = None
    #: colonnes rendues en plus des ``COEFFICIENTS`` et traitées comme eux (``modele.coefficients_en_plus``)
    en_plus: tuple[str, ...] = ()
    #: entoure chaque appel : ce que le modèle écrit va à l'écran (``BAVARD``) ou dans un journal
    silence: Silence = BAVARD

    @property
    def titre(self) -> str:
        return f"{self.nom} {self.version}".strip()


def _importer(fichier: Path, nom: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(nom, fichier)
    if spec is None or spec.loader is None:
        raise ErreurModele(f"{fichier} : pas un fichier Python")
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    try:
        spec.loader.exec_module(module)
    except Exception as erreur:
        sys.modules.pop(nom, None)
        raise ErreurModele(f"{fichier} ne s'importe pas : {type(erreur).__name__} : {erreur}") from erreur
    return module


#: Les dossiers des modèles externes déjà chargés.
_DOSSIERS: list[Path] = []


def _importer_isole(fichier: Path) -> ModuleType:
    """Importe un modèle externe avec ses modules voisins **à lui**, même si un autre en a de mêmes noms.

    Deux versions d'un modèle ont chacune leur ``noyau.py`` : sans cela, la seconde prendrait
    celui de la première, sans un mot. Les modules voisins s'importent en tête du fichier.
    """
    dossier = fichier.parent
    autres = [d for d in _DOSSIERS if d != dossier]
    prefixe = str(dossier)
    ecartes = {n: m for n, m in list(sys.modules.items()) if not n.startswith("_modele_externe_")
               and any(d in Path(str(getattr(m, "__file__", None) or "/")).parents for d in autres)}
    for n in ecartes:
        del sys.modules[n]
    if dossier not in _DOSSIERS:
        _DOSSIERS.append(dossier)
    if prefixe not in sys.path:
        sys.path.append(prefixe)
    if autres:
        sys.path.insert(0, prefixe)
    try:
        return _importer(fichier, f"_modele_externe_{fichier.stem}" + (f"_{len(_DOSSIERS)}" if autres else ""))
    finally:
        if autres:
            sys.path.remove(prefixe)
        sys.modules.update(ecartes)


def depuis_dossier(dossier: Path, declare: Mapping[str, Any] | None = None) -> Source:
    """Un MODELE_AERO : références, bornes, domaines et lois sont lus dans ses classes."""
    outil = _importer(MODELE_AERO / "OUTILS" / "charger_modele.py", "_carac_charger_modele")
    try:
        charge = outil.charger_modele(dossier)
        modele = charge.ModeleAero(verbose=False)
    except Exception as erreur:
        raise ErreurModele(str(erreur)) from erreur
    elem = modele.elementaire
    defauts = elem.defauts_init()
    absents = [n for n in ("lref", "sref") if n not in defauts]
    if absents:
        raise ErreurModele(f"{dossier} : pas de {', '.join(absents)} dans les valeurs d'init")
    return Source(
        fonction=modele.calcul_aero, l_ref=float(defauts["lref"]), s_ref=float(defauts["sref"]),
        nom=elem.NOM, version=elem.VERSION, origine=f"module {elem.bibliotheque.__name__}",
        x_ref=round(float(defauts["xref"]) - modele.X_NEZ, 9) if "xref" in defauts else None,
        **lire_domaines(declare or {}, modele.DOMAINES),
        bornes={n: (bas, haut) for n, (_, bas, haut, _) in modele.PARAMETRES.items()},
        ignores=tuple(modele.PARAMETRES_IGNORES),
        dispersee=(lambda df, n, graine: modele.calcul_aero(df, n, graine=graine)) if elem.DISPERSIONS else None,
        en_plus=lire_en_plus(declare or {}),
    )


def depuis_fonction(fichier: Path, nom: str, declare: Mapping[str, Any]) -> Source:
    """``fichier.py:nom`` ; ``declare`` : la section ``modele`` de vehicule.yaml (lref, sref…)."""
    if not fichier.is_file():
        raise ErreurModele(f"{fichier} introuvable")
    fonction = getattr(_importer_isole(fichier), nom, None)
    if not callable(fonction):
        raise ErreurModele(f"{fichier} : pas de fonction « {nom} »")
    absents = [c for c in ("lref", "sref") if declare.get(c) is None]
    if absents:
        raise ErreurModele(f"vehicule.yaml, section modele : {' et '.join(absents)} à déclarer (m et m²) — une fonction ne "
                           "donne pas ses références, et sans elles ni marge en calibres ni efforts")
    try:
        admis = inspect.signature(fonction).parameters
    except (TypeError, ValueError):
        admis = {}  # type: ignore[assignment]
    dispersee: Callable[[Any, int, int | None], Any] | None = None
    if "n_tirage" in admis:
        options = {"graine"} & set(admis)

        def _dispersee(df: Any, n: int, graine: int | None) -> Any:
            return fonction(df, n_tirage=n, **dict.fromkeys(options, graine))

        dispersee = _dispersee
    return Source(
        fonction=fonction, l_ref=float(declare["lref"]), s_ref=float(declare["sref"]),
        nom=str(declare.get("nom") or fichier.stem), version=str(declare.get("version") or ""),
        origine=f"{fichier.name}:{nom}", x_ref=None if declare.get("xref") is None else float(declare["xref"]),
        **lire_domaines(declare),
        dispersee=dispersee, en_plus=lire_en_plus(declare),
    )


def lire_domaines(declare: Mapping[str, Any], du_modele: Mapping[int, str] | None = None) -> dict[str, Any]:
    """``domaines`` et ``hors_domaine`` de la ``Source``, d'après ``vehicule.yaml`` puis le modèle.

    Les noms du YAML l'emportent, numéro par numéro, sur ceux du modèle. Un numéro est **hors domaine**
    s'il est dans ``hors_domaine`` (YAML, qui décide alors seul, négatifs compris) ; sinon, s'il porte un nom qui commence
    par « hors » ; sinon, 0 quand personne ne l'a nommé. Un 0 nommé « subsonique » est donc un domaine
    comme un autre.
    """
    noms = {int(k): str(v) for k, v in {**(du_modele or {}), **{int(k): v for k, v in (declare.get("domaines") or {}).items()}}.items()}
    if "hors_domaine" in declare:
        hors = {int(k) for k in declare["hors_domaine"]}
    else:
        hors = {n for n, nom in noms.items() if nom.strip().lower().startswith("hors")} | ({0} - set(noms))
    return {"domaines": {n: nom for n, nom in noms.items() if n not in hors}, "hors_domaine": tuple(sorted(hors)),
            "hors_domaine_declare": "hors_domaine" in declare}


def lire_en_plus(declare: Mapping[str, Any]) -> tuple[str, ...]:
    """``coefficients_en_plus`` de la section ``modele`` : des noms de colonnes, ni entrées ni sorties standard."""
    noms = declare.get("coefficients_en_plus") or ()
    if isinstance(noms, str):
        noms = (noms,)
    noms = tuple(str(n) for n in noms)
    deja = [n for n in noms if n in ENTREES or n in SORTIES_REQUISES or n in SORTIES_CONTROLE]
    if deja:
        raise ErreurModele(f"coefficients_en_plus : {', '.join(deja)} fait déjà partie de la forme standard")
    return tuple(dict.fromkeys(noms))


def charger_source(choix: str | Path | None = None, declare: Mapping[str, Any] | None = None,
                   dossier_yaml: Path | None = None, silence: Silence = BAVARD) -> Source:
    """Le modèle à caractériser : ``choix`` (``--modele``), sinon ``declare["source"]``, sinon ce MODELE_AERO.

    Un chemin relatif part du dossier courant pour ``choix``, de vehicule.yaml pour ``declare``.
    ``silence`` : ce que le modèle écrit, dès son import, va dans son journal.
    """
    with silence():
        source = _charger_source(choix, declare or {}, dossier_yaml)
    source.silence = silence
    return source


def _charger_source(choix: str | Path | None, declare: Mapping[str, Any], dossier_yaml: Path | None) -> Source:
    if choix is None:
        choix = declare.get("source")
        racine = dossier_yaml or Path.cwd()
    else:
        racine = Path.cwd()
    if choix is None:
        return depuis_dossier(MODELE_AERO, declare)
    texte = str(choix)
    avant, deux_points, fonction = texte.rpartition(":")
    if deux_points and avant.endswith(".py"):
        return depuis_fonction((racine / Path(avant).expanduser()).resolve(), fonction, declare)
    chemin = racine / Path(texte).expanduser()
    if chemin.suffix == ".py":
        raise ErreurModele(f"{texte} : dire quelle fonction appeler, « {texte}:calcul_aero »")
    return depuis_dossier(chemin, declare)
