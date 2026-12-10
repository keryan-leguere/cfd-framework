"""Encapsulation générique d'un code Fortran à phases (ENTRY) compilé par f2py.

Rien ici ne connaît le modèle aéro. Une sous-classe désigne le module et ses
phases (voir ``1_ELEMENTAIRE/modele_aero_elementaire.py``)::

    class MonCode(ModeleF2py):
        BIBLIOTHEQUE = "moncode"            # module produit par construire.sh
        PHASES_INIT = ("monini", "moncfg")  # appelées dans l'ordre, avant le calcul (sans code de retour)
        PHASE_CALCUL = "moncal"             # appelée à chaque point
        FICHIER_DEFAUTS = "3_DONNEES/defauts_init.yaml"    # valeurs par défaut des phases d'init
        FICHIER_CALCUL = "3_DONNEES/defauts_calcul.yaml"   # défaut, bornes, combinaisons du calcul

et ajoute par-dessus ce qui est propre au code (conversions, sorties en plus).

Les noms d'arguments ne sont écrits nulle part : ils sont lus dans la
docstring que f2py génère pour chaque phase (``bibliotheque.moncal.__doc__``),
en minuscules, dans l'ordre d'appel. Ce sont eux qui deviennent les colonnes
du DataFrame d'entrée de ``calcul_elementaire`` — **tous**, ceux des phases
d'init compris : l'objet ne garde aucune valeur d'argument, il n'y a pas de
constante cachée. Les phases d'init sont rappelées quand une ligne change
leurs valeurs.

**Sondes** (``SONDES = ("probe",)``) : blocs COMMON que le code remplit en
cours de calcul pour la validation (une valeur lue dans une table, avant que le
code la transforme). Leurs variables réelles sont remises à NaN avant chaque
appel, puis rendues avec les sorties, sous leur nom f2py (``valid_tab_cx``) :
une sonde que l'appel n'a pas atteinte vaut NaN, jamais la valeur de l'appel
précédent. Les sondes sont **facultatives** : un code pas encore sondé n'a pas
de bloc, et ``sondes=`` à la construction dit quoi en faire — ``None`` (défaut)
lit les blocs de ``SONDES`` présents et ignore les absents (avertissement,
liste dans ``sondes_absentes``) ; ``True`` les exige tous (erreur sinon) ;
``False`` n'en lit aucun. ``lire("aertab.tcx")`` rend une copie de n'importe quelle variable
de COMMON — les tables et leurs grilles, telles que le code les voit.

**Valeurs par défaut** (facultatives, déclarées par la sous-classe) : celles
des arguments des phases d'init, que ``completer_init`` met dans les colonnes
absentes (à la sous-classe de l'appeler dans ses calculs), sont lues dans un
**fichier YAML**, ``FICHIER_DEFAUTS`` (relatif à ``DOSSIER``), une section par
phase ::

    aerini:
      xref: 1.2
      lref: 0.2
    aercfg:
      biaicx: 0.0

``defauts_init()`` le rend à plat (``{argument: valeur}``), sans charger le
module ; une sous-classe peut l'étendre (valeurs calculées). Un dictionnaire
``DEFAUTS`` dans la classe est encore accepté, mais pas les deux à la fois.
``DEFAUTS_CALCUL`` (rempli par ``FICHIER_CALCUL``, plus bas) donne ceux de la phase de calcul, **jamais utilisés pour
calculer** : un point de référence (« là où une table ne pilote pas
l'argument ») que la validation reprend par ``defauts_complets()``. Une
section qui n'est pas une phase d'init, un argument qui n'est pas de sa phase,
une valeur non numérique : refusés. ``calcul_elementaire`` lui-même n'en prend
aucune.

**Domaine et combinaisons** (facultatifs, déclarés par la sous-classe) :
``BORNES = {argument: (min, max)}`` est le domaine de chaque entrée du modèle,
des bornes entières désignant un argument entier ; ``COMBINAISONS = {argument:
[valeurs]}`` les valeurs que la validation combine par défaut (test de lecture,
``--combinaisons``). ``combinaisons()`` rend ces dernières, ``combinaisons(3)``
discrétise **chaque** argument borné en 3 valeurs régulières bornes comprises
(alpha dans [-5, 5] → -5, 0, 5), ``combinaisons(par_variable={"alpha": 5})``
n'en change qu'un (0 le retire). Un argument de ``NON_COMBINES`` n'est jamais
discrétisé par ``combinaisons(3)``, seulement si on le nomme : le produit est en
3^k, et un argument qu'aucune table ne lit n'a pas à le multiplier. À la
construction : clés qui ne sont pas des arguments, min > max, défaut ou
combinaison hors bornes, valeur non entière pour un argument entier, tout est refusé.

**Un seul fichier pour la phase de calcul** : ``FICHIER_CALCUL`` (relatif à
``DOSSIER``), une ligne par argument, remplit ``DEFAUTS_CALCUL``, ``BORNES``,
``COMBINAISONS`` et ``NON_COMBINES`` à la définition de la classe ::

    mach:   {defaut: 0.8, min:   0.3, max:  2.0}
    alpha:  {defaut: 0.0, min: -20.0, max: 20.0, combinaisons: [-5.0, 0.0, 5.0]}
    vit:    {defaut: 272.0, min: 1.0, max: 900.0, combinaisons: non}

L'état Fortran (variables SAVE, COMMON) est **global au processus** : deux
objets sur la même bibliothèque partagent le même état. La dernière
initialisation est notée **sur la bibliothèque elle-même**, et refaite dès qu'un
point en demande une autre. Deux bibliothèques de dossiers différents ont chacune
leur état, même sous le même nom (``importer_bibliotheque``).

Python 3.9+, numpy, pandas.
"""

from __future__ import annotations

import atexit
import hashlib
import importlib
import importlib.machinery
import importlib.util
import math
import re
import shutil
import tempfile
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

import numpy as np
import pandas as pd

__all__ = [
    "Argument",
    "ErreurModele",
    "ModeleF2py",
    "Signature",
    "discretiser",
    "ecrire_csv",
    "importer_bibliotheque",
    "lire_fichier_calcul",
]


class ErreurModele(RuntimeError):
    """Une phase Fortran a signalé une erreur, ou l'appel est mal formé."""


# --------------------------------------------------------------------------
# Signature d'une phase, lue dans la docstring f2py
# --------------------------------------------------------------------------

# « cx,cy,ierr = aercal(mach,alpha,[n]) » ou « aero() »
_LIGNE_APPEL = re.compile(r"^\s*(?:(?P<sorties>[\w,\s]+?)\s*=\s*)?(?P<nom>\w+)\((?P<entrees>.*)\)\s*$")
# « mach : input float » / « coef : rank-1 array('d') with bounds (6) »
_LIGNE_TYPE = re.compile(r"^\s*(?P<nom>\w+)\s*:\s*(?P<type>.+?)\s*$")
_SECTIONS = ("Parameters", "Other Parameters", "Returns")


@dataclass(frozen=True)
class Argument:
    """Un argument de phase tel que f2py le décrit."""

    nom: str
    type: str = ""          # texte f2py brut : « input float », « int »…
    optionnel: bool = False

    @property
    def tableau(self) -> bool:
        return "array" in self.type

    @property
    def entier(self) -> bool:
        return not self.tableau and re.search(r"\bint\b", self.type) is not None

    @property
    def reel(self) -> bool:
        return not self.tableau and re.search(r"\bfloat\b", self.type) is not None


@dataclass(frozen=True)
class Signature:
    """Entrées et sorties d'une phase, dans l'ordre de la docstring f2py."""

    nom: str
    entrees: tuple[Argument, ...]
    sorties: tuple[Argument, ...]

    @property
    def noms_entrees(self) -> tuple[str, ...]:
        return tuple(a.nom for a in self.entrees)

    @property
    def noms_sorties(self) -> tuple[str, ...]:
        return tuple(a.nom for a in self.sorties)

    @classmethod
    def depuis_doc(cls, doc: str | None, nom: str = "?") -> Signature:
        """Lit la docstring générée par f2py.

        La première ligne donne les noms et l'ordre (« sorties = phase(entrées) »,
        les optionnelles entre crochets) ; les sections Parameters / Returns
        donnent les types.
        """
        if not doc or not doc.strip():
            raise ErreurModele(f"{nom} : pas de docstring f2py, signature illisible")
        lignes = doc.strip().splitlines()
        appel = _LIGNE_APPEL.match(lignes[0])
        if appel is None:
            raise ErreurModele(f"{nom} : première ligne de docstring inattendue : {lignes[0]!r}")

        texte_entrees = appel["entrees"]
        debut_opt = texte_entrees.find("[")
        obligatoires = texte_entrees if debut_opt < 0 else texte_entrees[:debut_opt]
        optionnels = "" if debut_opt < 0 else texte_entrees[debut_opt:]
        noms_obl = [n for n in re.split(r"[,\s\[\]]+", obligatoires) if n]
        noms_opt = [n for n in re.split(r"[,\s\[\]]+", optionnels) if n]
        noms_sorties = [n for n in re.split(r"[,\s]+", appel["sorties"] or "") if n]

        types: dict[str, str] = {}
        section = None
        for ligne in lignes[1:]:
            propre = ligne.strip()
            if propre in _SECTIONS:
                section = propre
                continue
            if section is None or not propre or set(propre) == {"-"}:
                continue
            m = _LIGNE_TYPE.match(ligne)
            if m and (section != "Returns" or m["nom"] in noms_sorties):
                types.setdefault(m["nom"], m["type"])

        entrees = tuple(Argument(n, types.get(n, ""), False) for n in noms_obl) + tuple(
            Argument(n, types.get(n, ""), True) for n in noms_opt
        )
        sorties = tuple(Argument(n, types.get(n, "")) for n in noms_sorties)
        return cls(appel["nom"], entrees, sorties)

    def __str__(self) -> str:
        entrees = ", ".join(a.nom + ("=…" if a.optionnel else "") for a in self.entrees)
        sorties = ", ".join(self.noms_sorties)
        return f"{sorties} = {self.nom}({entrees})" if sorties else f"{self.nom}({entrees})"


# --------------------------------------------------------------------------
# Chargement du module compilé
# --------------------------------------------------------------------------


#: Les modules déjà chargés par ``importer_bibliotheque`` : (fichier réel, empreinte) → module.
_BIBLIOTHEQUES: dict[tuple[str, str], ModuleType] = {}


def importer_bibliotheque(nom: str, dossier: str | Path | None = None) -> ModuleType:
    """Importe le module f2py ``nom`` depuis ``dossier`` (par défaut : sys.path).

    Le module est reconnu à son **fichier et à son contenu**, pas à son nom : deux
    ``aerolib`` de deux dossiers cohabitent, chacun avec son état Fortran, et un module
    recompilé pendant la session est rechargé. C'est une copie temporaire qui est
    chargée : le système ne recharge jamais deux fois un même chemin, et recompiler
    par-dessus un module en service ferait tomber le processus.
    """
    if dossier is None:
        return importlib.import_module(nom)
    chemins = [Path(dossier) / f"{nom}{s}" for s in importlib.machinery.EXTENSION_SUFFIXES]
    chemin = next((c for c in chemins if c.is_file()), None)
    if chemin is None:
        autres = sorted(c.name for c in Path(dossier).glob(f"{nom}.*.so"))
        raise ModuleNotFoundError(
            f"module f2py « {nom} » introuvable dans {dossier} : le construire d'abord (bash construire.sh {nom})"
            + (f" — {', '.join(autres)} est d'un autre Python que celui-ci ({chemins[0].name})" if autres else ""))
    contenu = chemin.read_bytes()
    cle = (str(chemin.resolve()), hashlib.sha256(contenu).hexdigest())
    if cle not in _BIBLIOTHEQUES:
        copie = Path(tempfile.mkdtemp(prefix="modele_f2py_")) / chemin.name
        atexit.register(shutil.rmtree, copie.parent, ignore_errors=True)
        copie.write_bytes(contenu)
        spec = importlib.util.spec_from_file_location(nom, copie)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.__file__ = str(chemin)  # le vrai fichier, pour les messages
        _BIBLIOTHEQUES[cle] = module
    return _BIBLIOTHEQUES[cle]


# --------------------------------------------------------------------------
# La classe
# --------------------------------------------------------------------------

# Attribut posé sur la bibliothèque : les arguments de sa dernière initialisation. L'état
# Fortran est global à la bibliothèque : c'est elle qu'on suit, ni l'objet ni le nom du module.
_INIT_COURANTE = "_init_courante"


class ModeleF2py:
    """Un code Fortran à phases, appelé sur un DataFrame qui porte **tous** ses arguments.

    Paramètres
    ----------
    bibliotheque
        Le module f2py, ou son nom (importé depuis ``dossier``). Défaut :
        ``BIBLIOTHEQUE`` de la sous-classe.
    dossier
        Où chercher le module par son nom. Défaut : ``DOSSIER`` de la
        sous-classe, sinon ``sys.path``.
    sondes
        ``None`` : les blocs de ``SONDES`` présents dans le module, les absents
        ignorés avec un avertissement (code pas encore sondé) ; ``True`` : tous
        exigés ; ``False`` : aucune sonde lue ni rendue.
    verbose
        Gardé dans ``self.verbose`` pour les sous-classes qui affichent leurs calculs ;
        rien n'est écrit ici.

    L'objet ne garde aucune valeur d'argument : construire l'objet charge le
    module et lit les signatures, rien de plus. Les phases d'init sont
    appelées par le calcul, avec les valeurs de la ligne.
    """

    BIBLIOTHEQUE: ClassVar[str] = ""
    DOSSIER: ClassVar[str | Path | None] = None
    PHASES_INIT: ClassVar[tuple[str, ...]] = ()
    PHASE_CALCUL: ClassVar[str] = ""
    # Blocs COMMON de sondes, lus après chaque calcul (voir le module).
    SONDES: ClassVar[tuple[str, ...]] = ()
    # Valeurs par défaut (voir le module) : init, dans le YAML FICHIER_DEFAUTS (ou, à
    # défaut, le dictionnaire DEFAUTS), complétées par completer_init ; calcul, jamais
    # utilisées pour calculer (point de référence de la validation).
    FICHIER_DEFAUTS: ClassVar[str | Path | None] = None
    DEFAUTS: ClassVar[Mapping[str, Any]] = {}
    DEFAUTS_CALCUL: ClassVar[Mapping[str, Any]] = {}
    # Domaine de chaque entrée, (min, max), et combinaisons par défaut de la validation.
    BORNES: ClassVar[Mapping[str, tuple[Any, Any]]] = {}
    COMBINAISONS: ClassVar[Mapping[str, Sequence[Any]]] = {}
    # Arguments bornés que combinaisons(N) laisse à leur défaut.
    NON_COMBINES: ClassVar[tuple[str, ...]] = ()
    # Le YAML qui remplit les quatre attributs de la phase de calcul (voir le module).
    FICHIER_CALCUL: ClassVar[str | Path | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        fichier = cls.__dict__.get("FICHIER_CALCUL")
        if not fichier:
            return
        ecrits = [a for a in ATTRIBUTS_CALCUL if a in cls.__dict__]
        if ecrits:
            raise ErreurModele(f"{cls.__name__} : {', '.join(ecrits)} dans la classe et dans FICHIER_CALCUL — "
                               "une seule source")
        for attribut, valeur in zip(ATTRIBUTS_CALCUL, lire_fichier_calcul(cls.chemin_fichier(fichier))):
            setattr(cls, attribut, valeur)

    def __init__(
        self,
        bibliotheque: ModuleType | str | None = None,
        dossier: str | Path | None = None,
        *,
        sondes: bool | None = None,
        verbose: bool = True,
    ) -> None:
        self.verbose = verbose
        if isinstance(bibliotheque, ModuleType):
            self.bibliotheque = bibliotheque
        else:
            nom = bibliotheque or self.BIBLIOTHEQUE
            if not nom:
                raise ErreurModele(f"{type(self).__name__} : aucune bibliothèque f2py désignée")
            self.bibliotheque = importer_bibliotheque(nom, dossier if dossier is not None else self.DOSSIER)
        if not self.PHASE_CALCUL:
            raise ErreurModele(f"{type(self).__name__} : PHASE_CALCUL non défini")

        self.signatures_init = tuple(self._signature(p) for p in self.PHASES_INIT)
        self.signature_calcul = self._signature(self.PHASE_CALCUL)
        self.sondes_absentes: tuple[str, ...] = ()
        self.sondes = self._sondes(sondes)
        self._types = {a.nom: a for s in (*self.signatures_init, self.signature_calcul) for a in s.entrees}
        source_init = f"{self.FICHIER_DEFAUTS}" if self.FICHIER_DEFAUTS else f"{type(self).__name__}.DEFAUTS"
        for source, valeurs, phase, admis in (
                (source_init, self.defauts_init(), "d'init", self.arguments_init),
                (f"{type(self).__name__}.DEFAUTS_CALCUL", self.DEFAUTS_CALCUL, f"de {self.PHASE_CALCUL}",
                 self.arguments_calcul)):
            intrus = sorted(set(valeurs) - set(admis))
            if intrus:
                raise ErreurModele(
                    f"{source} : {', '.join(intrus)} n'est pas un argument "
                    f"des phases {phase} ({', '.join(admis) or 'aucun'})"
                )
        if self.FICHIER_DEFAUTS:  # dans le YAML, chaque argument sous sa propre phase
            for phase, valeurs in self.defauts_par_phase().items():
                s = next(s for s in self.signatures_init if s.nom == phase)
                ailleurs = sorted(set(valeurs) - set(s.noms_entrees))
                if ailleurs:
                    raise ErreurModele(f"{self.FICHIER_DEFAUTS} : {', '.join(ailleurs)} sous « {phase} », "
                                       f"qui prend {', '.join(s.noms_entrees) or 'aucun argument'}")
        self._verifier_domaine()

    def _verifier_domaine(self) -> None:
        """BORNES et COMBINAISONS contre les arguments du module et contre les défauts."""
        classe, admis = type(self).__name__, self.colonnes_entree
        for attribut in ("BORNES", "COMBINAISONS", "NON_COMBINES"):
            intrus = sorted(set(getattr(self, attribut)) - set(admis))
            if intrus:
                raise ErreurModele(f"{classe}.{attribut} : {', '.join(intrus)} n'est pas un argument "
                                   f"du modèle ({', '.join(admis)})")
        for nom, bornes in self.BORNES.items():
            bas, haut = _bornes(nom, bornes, classe)
            entieres = all(isinstance(b, int) and not isinstance(b, bool) for b in (bas, haut))
            if self._types[nom].entier and not entieres:  # sinon discretiser rendrait 0.5
                raise ErreurModele(f"{classe}.BORNES[{nom!r}] = {bornes!r} : {nom} est entier pour f2py, "
                                   "bornes à écrire en entiers")
        defauts = self.defauts_complets()
        for nom, (bas, haut) in self.BORNES.items():
            if nom in defauts and not bas <= defauts[nom] <= haut:
                raise ErreurModele(f"{classe} : défaut {nom} = {defauts[nom]!r} hors de BORNES [{bas}, {haut}]")
        for nom, valeurs in self.COMBINAISONS.items():
            valeurs = list(valeurs)
            if not valeurs:
                raise ErreurModele(f"{classe}.COMBINAISONS[{nom!r}] : aucune valeur")
            if self._types[nom].entier:
                faux = [v for v in valeurs if not float(v).is_integer()]
                if faux:
                    raise ErreurModele(f"{classe}.COMBINAISONS[{nom!r}] : {faux} pour un argument entier")
            if nom in self.BORNES:
                bas, haut = self.BORNES[nom]
                dehors = [v for v in valeurs if not bas <= v <= haut]
                if dehors:
                    raise ErreurModele(f"{classe}.COMBINAISONS[{nom!r}] : {dehors} hors de BORNES [{bas}, {haut}]")

    @classmethod
    def combinaisons(cls, niveaux: int | None = None,
                     par_variable: Mapping[str, int] | None = None) -> dict[str, list[Any]]:
        """Les valeurs à combiner, sans charger le module.

        ``niveaux`` absent : ``COMBINAISONS`` ; donné : chaque argument de ``BORNES``
        discrétisé en ``niveaux`` valeurs, sauf ceux de ``NON_COMBINES``. ``par_variable`` remplace ensuite, argument
        par argument, par la discrétisation demandée (il faut ses ``BORNES``) ; 0 le retire.
        """
        if niveaux is None:
            sortie = {k: list(v) for k, v in cls.COMBINAISONS.items()}
        else:
            sortie = {k: discretiser(b, niveaux, k) for k, b in cls.BORNES.items() if k not in cls.NON_COMBINES}
        for nom, n in (par_variable or {}).items():
            if n == 0:
                sortie.pop(nom, None)
                continue
            if nom not in cls.BORNES:
                raise ErreurModele(f"{nom} : pas de BORNES dans {cls.__name__}, impossible de le discrétiser "
                                   f"(bornés : {', '.join(cls.BORNES) or 'aucun'})")
            sortie[nom] = discretiser(cls.BORNES[nom], n, nom)
        return sortie

    @classmethod
    def combinaisons_depuis(cls, specs: Sequence[str]) -> dict[str, list[Any]]:
        """``combinaisons`` depuis une ligne de commande : ``[]`` (défauts), ``["3"]``,
        ``["alpha=5", "dm=0"]``, ``["3", "ipropu=0"]``…"""
        niveaux: int | None = None
        par_variable: dict[str, int] = {}
        for spec in specs:
            nom, egal, texte = spec.partition("=")
            try:
                n = int(texte if egal else nom)
            except ValueError:
                raise ErreurModele(f"combinaisons : « {spec} » — attendu N ou VARIABLE=N (N entier)") from None
            if n < 0 or (not egal and n == 0):
                raise ErreurModele(f"combinaisons : « {spec} » — N ≥ 1 (VARIABLE=0 retire la variable)")
            if not egal:
                if niveaux is not None:
                    raise ErreurModele(f"combinaisons : deux nombres de niveaux ({niveaux}, {n})")
                niveaux = n
            else:
                par_variable[nom.strip().lower()] = n
        return cls.combinaisons(niveaux, par_variable)

    # -- description -------------------------------------------------------

    def _signature(self, phase: str) -> Signature:
        fonction = getattr(self.bibliotheque, phase, None)
        if fonction is None:
            disponibles = sorted(n for n in dir(self.bibliotheque) if not n.startswith("_"))
            raise ErreurModele(
                f"{self.bibliotheque.__name__} n'a pas de phase « {phase} » ({', '.join(disponibles)})"
            )
        return Signature.depuis_doc(fonction.__doc__, phase)

    def _common(self, bloc: str) -> tuple[Any, dict[str, str]]:
        """Le bloc COMMON ``bloc`` et ses variables ``{nom: type f2py}`` (docstring du bloc)."""
        objet = getattr(self.bibliotheque, bloc, None)
        doc = getattr(objet, "__doc__", None) or ""
        variables = {m["nom"]: m["type"] for m in map(_LIGNE_TYPE.match, doc.splitlines()) if m}
        if objet is None or not variables:
            communs = sorted(n for n in dir(self.bibliotheque) if not n.startswith("_")
                             and " : " in (getattr(self.bibliotheque, n).__doc__ or "").strip().split("\n")[0])
            raise ErreurModele(
                f"{self.bibliotheque.__name__} n'a pas de COMMON « {bloc} » (COMMON : {', '.join(communs) or 'aucun'})"
            )
        return objet, variables

    def _sondes(self, mode: bool | None) -> dict[str, tuple[Any, bool]]:
        """``{variable: (bloc, réelle)}`` pour chaque bloc de ``SONDES`` retenu (voir ``sondes=``)."""
        sondes: dict[str, tuple[Any, bool]] = {}
        if mode is False:
            return sondes
        absents = []
        for bloc in self.SONDES:
            try:
                objet, variables = self._common(bloc)
            except ErreurModele:
                if mode:  # exigées : l'erreur dit quels COMMON existent
                    raise
                absents.append(bloc)
                continue
            for nom, type_ in variables.items():
                if "array" in type_:
                    raise ErreurModele(f"sonde {bloc}.{nom} : tableau ({type_}), une sonde est un scalaire")
                sondes[nom] = (objet, type_.startswith(("'d'", "'f'")))
        if absents:
            self.sondes_absentes = tuple(absents)
            warnings.warn(
                f"{self.bibliotheque.__name__} : pas de COMMON de sondes {', '.join(absents)} "
                "(code pas encore sondé ?) — calcul sans ces sondes",
                stacklevel=3,
            )
        doublons = sorted(set(sondes) & set(self.signature_calcul.noms_sorties))
        if doublons:
            raise ErreurModele(f"sonde(s) homonyme(s) d'une sortie de {self.PHASE_CALCUL} : {', '.join(doublons)}")
        return sondes

    def lire(self, chemin: str) -> np.ndarray:
        """Copie d'une variable de COMMON : ``lire("aertab.tcx")``.

        Un tableau garde la forme et l'ordre des indices du Fortran : ``TCX(NM, NA)``
        donne un tableau ``(NM, NA)``, ``[i, j]`` étant ``TCX(I+1, J+1)``.
        """
        bloc, _, variable = chemin.lower().partition(".")
        objet, variables = self._common(bloc)
        if variable not in variables:
            raise ErreurModele(f"COMMON {bloc} : pas de variable « {variable} » ({', '.join(variables)})")
        return np.array(getattr(objet, variable), copy=True)

    @property
    def arguments_init(self) -> tuple[str, ...]:
        """Entrées des phases d'init, dans l'ordre d'appel, sans doublon."""
        return tuple(dict.fromkeys(n for s in self.signatures_init for n in s.noms_entrees))

    @property
    def arguments_calcul(self) -> tuple[str, ...]:
        return self.signature_calcul.noms_entrees

    @property
    def colonnes_entree(self) -> tuple[str, ...]:
        """Colonnes lues par ``calcul_elementaire`` : init puis calcul, dans l'ordre des phases."""
        return tuple(dict.fromkeys(self.arguments_init + self.arguments_calcul))

    @property
    def colonnes_obligatoires(self) -> tuple[str, ...]:
        """Les arguments non optionnels pour f2py (les dimensions ``[n]`` qu'il déduit ne le sont pas)."""
        return tuple(n for n in self.colonnes_entree if not self._types[n].optionnel)

    @property
    def colonnes_sortie(self) -> tuple[str, ...]:
        """Sorties de la phase de calcul, puis sondes."""
        return (*self.signature_calcul.noms_sorties, *self.sondes)

    @classmethod
    def chemin_fichier(cls, nom: str | Path) -> Path:
        """Un fichier de la classe (``FICHIER_DEFAUTS``…) : relatif à ``DOSSIER``, sinon tel quel."""
        chemin = Path(nom)
        if not chemin.is_absolute() and cls.DOSSIER is not None:
            chemin = Path(cls.DOSSIER) / chemin
        return chemin

    @classmethod
    def defauts_par_phase(cls) -> dict[str, dict[str, Any]]:
        """Le YAML ``FICHIER_DEFAUTS`` lu et vérifié : ``{phase: {argument: valeur}}`` (vide sans fichier).

        Lu une fois par contenu (mis en cache, relu s'il change) ; sans charger le module.
        """
        if not cls.FICHIER_DEFAUTS:
            return {}
        chemin = cls.chemin_fichier(cls.FICHIER_DEFAUTS)
        if not chemin.is_file():
            raise ErreurModele(f"{cls.__name__}.FICHIER_DEFAUTS : {chemin} introuvable "
                               "(OUTILS/generer_yaml_defauts.py l'écrit)")
        texte = chemin.read_text(encoding="utf-8")
        cle = (cls.__qualname__, str(chemin), texte)
        if cle not in _DEFAUTS_LUS:
            _DEFAUTS_LUS[cle] = _lire_defauts(texte, chemin, cls.PHASES_INIT)
        return {p: dict(v) for p, v in _DEFAUTS_LUS[cle].items()}

    @classmethod
    def defauts_init(cls) -> dict[str, Any]:
        """Les valeurs par défaut des arguments d'init, à plat : le YAML, sinon ``DEFAUTS``.

        Une sous-classe l'étend pour des valeurs calculées plutôt qu'écrites.
        """
        if cls.FICHIER_DEFAUTS and cls.DEFAUTS:
            raise ErreurModele(f"{cls.__name__} : FICHIER_DEFAUTS et DEFAUTS à la fois — une seule source "
                               "des valeurs d'init")
        if not cls.FICHIER_DEFAUTS:
            return dict(cls.DEFAUTS)
        return {k: v for valeurs in cls.defauts_par_phase().values() for k, v in valeurs.items()}

    @classmethod
    def defauts_complets(cls) -> dict[str, Any]:
        """``defauts_init()`` puis ``DEFAUTS_CALCUL`` : une valeur par argument, sans charger le module."""
        return {**cls.defauts_init(), **cls.DEFAUTS_CALCUL}

    @property
    def defauts(self) -> dict[str, Any]:
        """``defauts_complets()`` dans l'ordre des colonnes ; erreur s'il manque un argument obligatoire."""
        complets = self.defauts_complets()
        manquants = [n for n in self.colonnes_obligatoires if n not in complets]
        if manquants:
            raise ErreurModele(
                f"{type(self).__name__} : pas de valeur par défaut pour {', '.join(manquants)} "
                "(FICHIER_DEFAUTS pour l'init, FICHIER_CALCUL pour le calcul)"
            )
        return {n: complets[n] for n in self.colonnes_entree if n in complets}

    def completer_init(self, entrees: pd.DataFrame) -> pd.DataFrame:
        """Arguments des phases d'init absents, ou vides sur une ligne : la valeur de ``defauts_init()``."""
        df = entrees.copy()
        defauts = self.defauts_init()
        for nom in self.arguments_init:
            if nom in defauts:
                df[nom] = df[nom].fillna(defauts[nom]) if nom in df.columns else defauts[nom]
        return df

    def decrire(self) -> str:
        """Les phases telles que f2py les expose."""
        lignes = [f"Bibliothèque {self.bibliotheque.__name__}"]
        for s in self.signatures_init:
            lignes.append(f"  init    {s}")
        lignes.append(f"  calcul  {self.signature_calcul}")
        if self.sondes:
            lignes.append(f"  sondes  {', '.join(self.sondes)}")
        return "\n".join(lignes)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.bibliotheque.__name__})"

    # -- appels ------------------------------------------------------------

    @staticmethod
    def _nommer(signature: Signature, brut: Any) -> dict[str, Any]:
        """Associe la valeur rendue par f2py aux noms de sortie."""
        noms = signature.noms_sorties
        if not noms:
            return {}
        valeurs = (brut,) if len(noms) == 1 else tuple(brut)
        return dict(zip(noms, valeurs))

    @staticmethod
    def _arguments(signature: Signature, point: Mapping[str, Any]) -> dict[str, Any]:
        """Les mots-clés d'une phase, pris dans le point (les optionnels absents sont laissés à f2py)."""
        manquants = [a.nom for a in signature.entrees if not a.optionnel and a.nom not in point]
        if manquants:
            raise ErreurModele(f"{signature.nom} : argument(s) non renseigné(s) : {', '.join(manquants)}")
        return {a.nom: point[a.nom] for a in signature.entrees if a.nom in point}

    def _initialiser(self, point: Mapping[str, Any]) -> None:
        """Toutes les phases d'init, dans l'ordre, si l'une a changé d'arguments depuis la dernière init.

        Toutes, et pas seulement celle qui change : une phase peut remettre à
        zéro ce qu'une autre a posé, l'ordre d'appel est celui de ``PHASES_INIT``.
        """
        cle = tuple((s.nom, tuple(self._arguments(s, point).values())) for s in self.signatures_init)
        if getattr(self.bibliotheque, _INIT_COURANTE, None) == cle:
            return
        setattr(self.bibliotheque, _INIT_COURANTE, None)
        for s in self.signatures_init:  # pas de code de retour : une init refusée se lit au calcul
            getattr(self.bibliotheque, s.nom)(**self._arguments(s, point))
        setattr(self.bibliotheque, _INIT_COURANTE, cle)

    def calcul_point(self, **point: Any) -> dict[str, Any]:
        """Un point : ``{argument: valeur}`` pour tous les arguments, init compris.

        Les phases d'init sont appelées si leurs arguments diffèrent de la
        dernière init faite sur la bibliothèque, puis la phase de calcul. Rend
        ``{sortie: valeur}``, sondes comprises.
        """
        inconnus = sorted(set(point) - set(self.colonnes_entree))
        if inconnus:
            raise ErreurModele(
                f"{', '.join(inconnus)} : pas un argument du modèle ({', '.join(self.colonnes_entree)})"
            )
        self._initialiser(point)
        s = self.signature_calcul
        args = self._arguments(s, point)
        for nom, (bloc, reelle) in self.sondes.items():
            if reelle:
                setattr(bloc, nom, np.nan)
        resultat = self._nommer(s, getattr(self.bibliotheque, s.nom)(**args))
        for nom, (bloc, _) in self.sondes.items():
            resultat[nom] = np.asarray(getattr(bloc, nom)).item()
        return resultat

    # -- DataFrame ---------------------------------------------------------

    def calcul_elementaire(self, entrees: pd.DataFrame, *, csv: str | Path | None = None,
                           progres: Callable[[int], None] | None = None) -> pd.DataFrame:
        """Une ligne par point, **tous** les arguments Fortran en colonnes : rend l'entrée augmentée des sorties.

        Colonnes lues : ``colonnes_entree`` (init puis calcul), toutes
        obligatoires sauf les dimensions que f2py déduit. Les phases d'init sont
        rappelées quand une ligne change leurs valeurs : un DataFrame à constantes
        fixes ne les appelle qu'une fois. Les autres colonnes sont recopiées
        telles quelles. Les sorties sont ajoutées dans l'ordre de la docstring,
        puis les sondes ; une sortie tableau devient ``nom_1 … nom_n``.

        ``csv`` : écrit aussi le résultat dans ce fichier (``ecrire_csv``) ; ``progres`` :
        appelée en cours de route avec le nombre de points faits (200 fois au plus).
        """
        s = self.signature_calcul
        tableaux = [n for n in self.colonnes_entree if self._types[n].tableau]
        if tableaux:
            raise ErreurModele(f"entrée(s) tableau, pas de colonne possible : {', '.join(tableaux)}")
        manquantes = [n for n in self.colonnes_obligatoires if n not in entrees.columns]
        if manquantes:
            raise ErreurModele(
                f"colonne(s) absente(s) : {', '.join(manquantes)} "
                f"(attendues : {', '.join(self.colonnes_obligatoires)})"
            )
        doublons = sorted(set(self.colonnes_sortie) & set(entrees.columns))
        if doublons:
            raise ErreurModele(f"colonne(s) de sortie déjà présentes en entrée : {', '.join(doublons)}")
        lues = [n for n in self.colonnes_entree if n in entrees.columns]

        pas = max(1, math.ceil(len(entrees) / 200))
        colonnes: dict[str, list[Any]] = {}
        for numero, valeurs in enumerate(zip(*(entrees[n].tolist() for n in lues))):
            point = {n: _convertir(self._types[n], v, numero) for n, v in zip(lues, valeurs)}
            for nom, valeur in _aplatir(self.calcul_point(**point)).items():
                colonnes.setdefault(nom, []).append(valeur)
            if progres is not None and ((numero + 1) % pas == 0 or numero + 1 == len(entrees)):
                progres(numero + 1)

        if not colonnes:  # DataFrame vide : colonnes de sortie quand même
            colonnes = {n: [] for n in self.colonnes_sortie}
        sortie = entrees.copy()
        for nom, liste in colonnes.items():
            dtype = "float64" if self.sondes.get(nom, (None, False))[1] else _dtype(s, nom)
            sortie[nom] = pd.Series(liste, index=entrees.index, dtype=dtype)
        if csv is not None:
            ecrire_csv(sortie, csv)
        return sortie


# Les YAML de valeurs par défaut déjà lus : (classe, chemin, contenu) → {phase: {argument: valeur}}.
_DEFAUTS_LUS: dict[tuple[str, str, str], dict[str, dict[str, Any]]] = {}


def _lire_defauts(texte: str, chemin: Path, phases: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Le YAML des valeurs d'init : une section par phase d'init, des valeurs numériques, chaque
    argument une seule fois. Les arguments eux-mêmes sont vérifiés à la construction (module chargé)."""
    import yaml

    try:
        contenu = yaml.safe_load(texte) or {}
    except yaml.YAMLError as erreur:
        raise ErreurModele(f"{chemin} : YAML illisible — {erreur}") from erreur
    if not isinstance(contenu, Mapping):
        raise ErreurModele(f"{chemin} : une section par phase d'init attendue ({', '.join(phases)})")
    inconnues = [str(p) for p in contenu if p not in phases]
    if inconnues:
        raise ErreurModele(f"{chemin} : {', '.join(inconnues)} n'est pas une phase d'init "
                           f"({', '.join(phases) or 'aucune'})")
    sortie: dict[str, dict[str, Any]] = {}
    vus: dict[str, str] = {}
    for phase, valeurs in contenu.items():
        valeurs = valeurs or {}
        if not isinstance(valeurs, Mapping):
            raise ErreurModele(f"{chemin} : « {phase} » doit contenir argument: valeur")
        for nom, v in valeurs.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ErreurModele(f"{chemin} : {phase}.{nom} = {v!r}, une valeur numérique est attendue")
            if nom in vus:
                raise ErreurModele(f"{chemin} : {nom} sous « {vus[nom]} » et sous « {phase} »")
            vus[nom] = str(phase)
        sortie[str(phase)] = {str(k): v for k, v in valeurs.items()}
    return sortie


#: Ce que FICHIER_CALCUL remplit, dans l'ordre où lire_fichier_calcul le rend.
ATTRIBUTS_CALCUL = ("DEFAUTS_CALCUL", "BORNES", "COMBINAISONS", "NON_COMBINES")
#: Clés d'une ligne de FICHIER_CALCUL ; seule « defaut » est obligatoire.
CLES_CALCUL = ("defaut", "min", "max", "combinaisons")


def lire_fichier_calcul(
    chemin: Path,
) -> tuple[dict[str, Any], dict[str, tuple[Any, Any]], dict[str, list[Any]], tuple[str, ...]]:
    """Le YAML de la phase de calcul → défauts, bornes, combinaisons, arguments jamais combinés."""
    import yaml

    if not chemin.is_file():
        raise ErreurModele(f"FICHIER_CALCUL : {chemin} introuvable (OUTILS/generer_yaml_calcul.py l'écrit)")
    try:
        contenu = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as erreur:
        raise ErreurModele(f"{chemin} : YAML illisible — {erreur}") from erreur
    if not isinstance(contenu, Mapping):
        raise ErreurModele(f"{chemin} : une ligne « argument: {{defaut: …}} » par argument est attendue")
    defauts: dict[str, Any] = {}
    bornes: dict[str, tuple[Any, Any]] = {}
    combinaisons: dict[str, list[Any]] = {}
    jamais: list[str] = []
    for nom, ligne in contenu.items():
        ou = f"{chemin} : {nom}"
        if not isinstance(ligne, Mapping) or "defaut" not in ligne:
            raise ErreurModele(f"{ou} — écrire {{defaut: …}}, avec min, max et combinaisons au besoin")
        inconnues = sorted(str(c) for c in set(ligne) - set(CLES_CALCUL))
        if inconnues:
            raise ErreurModele(f"{ou} : clé(s) inconnue(s) {', '.join(inconnues)} (attendues : {', '.join(CLES_CALCUL)})")
        valeurs = ligne.get("combinaisons", [])
        if valeurs is False or valeurs == "non":  # « non » n'est pas un booléen YAML, « no » en est un
            jamais.append(str(nom))
            valeurs = []
        elif not isinstance(valeurs, list) or ("combinaisons" in ligne and not valeurs):
            raise ErreurModele(f"{ou}.combinaisons = {valeurs!r} : une liste de valeurs, ou non")
        nombres = [ligne["defaut"], *(ligne[c] for c in ("min", "max") if c in ligne), *valeurs]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in nombres):
            raise ErreurModele(f"{ou} : des valeurs numériques sont attendues, lu {dict(ligne)!r}")
        if ("min" in ligne) != ("max" in ligne):
            raise ErreurModele(f"{ou} : min et max vont ensemble")
        defauts[str(nom)] = ligne["defaut"]
        if "min" in ligne:
            bornes[str(nom)] = (ligne["min"], ligne["max"])
        if valeurs:
            combinaisons[str(nom)] = list(valeurs)
    return defauts, bornes, combinaisons, tuple(jamais)


def ecrire_csv(df: pd.DataFrame, chemin: str | Path) -> Path:
    """Le DataFrame en CSV, relisible sans perte, dossier créé au besoin.

    Les réels sont écrits par ``repr`` (le défaut de pandas) : le plus court
    texte qui redonne le même double — ``0.8``, pas ``0.80000000000000004``.
    Relire avec ``pd.read_csv(…, float_precision="round_trip")`` avant pandas 3
    (son lecteur rapide par défaut peut se tromper d'un ULP) ; le défaut suffit après.

    L'index est écrit seulement s'il porte quelque chose (pas le 0, 1, 2… par
    défaut) : un ``set_index("cas")`` se retrouve en première colonne.
    """
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(chemin, index=not isinstance(df.index, pd.RangeIndex))
    return chemin


def _bornes(nom: str, bornes: Any, classe: str = "") -> tuple[Any, Any]:
    try:
        bas, haut = bornes
        ok = math.isfinite(float(bas)) and math.isfinite(float(haut)) and bas <= haut
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise ErreurModele(f"{classe + '.' if classe else ''}BORNES[{nom!r}] = {bornes!r} : attendu (min, max) finis, min ≤ max")
    return bas, haut


def discretiser(bornes: tuple[Any, Any], n: int, nom: str = "?") -> list[Any]:
    """``n`` valeurs régulières de ``[min, max]``, bornes comprises ; 1 = le milieu.

    Bornes entières (``int``) : valeurs arrondies, doublons retirés — ``(0, 1)`` en
    3 donne ``[0, 1]``. Réelles : arrondies à 12 décimales, pour que ``(1.0, 1.4)``
    en 3 donne 1.2 et non 1.2000000000000002, et sans −0.
    """
    bas, haut = _bornes(nom, bornes)
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ErreurModele(f"{nom} : {n!r} niveau(x) — attendu un entier ≥ 1")
    brutes = [(bas + haut) / 2] if n == 1 else [bas + (haut - bas) * i / (n - 1) for i in range(n)]
    if all(isinstance(b, int) and not isinstance(b, bool) for b in (bas, haut)):
        return sorted({round(v) for v in brutes})
    return list(dict.fromkeys(round(float(v), 12) + 0.0 for v in brutes))


def _convertir(argument: Argument, valeur: Any, numero: int) -> Any:
    """Valeur de cellule → type attendu par f2py ; refuse un entier non entier."""
    if argument.entier:
        if isinstance(valeur, float) and not (math.isfinite(valeur) and valeur.is_integer()):
            raise ErreurModele(f"ligne {numero} : {argument.nom} = {valeur!r} n'est pas un entier")
        return int(valeur)
    if argument.reel:
        return float(valeur)
    return valeur


def _aplatir(sorties: Mapping[str, Any]) -> dict[str, Any]:
    """Une sortie tableau devient nom_1 … nom_n ; un scalaire numpy devient Python."""
    plat: dict[str, Any] = {}
    for nom, valeur in sorties.items():
        if isinstance(valeur, np.ndarray) and valeur.ndim > 0:
            for k, v in enumerate(valeur.ravel().tolist(), start=1):
                plat[f"{nom}_{k}"] = v
        else:
            plat[nom] = valeur.item() if isinstance(valeur, np.generic) else valeur
    return plat


def _dtype(signature: Signature, nom: str) -> str | None:
    """int64 pour une sortie entière, float64 pour une réelle, sinon déduit (tableau aplati)."""
    for a in signature.sorties:
        if a.nom == nom:
            return "int64" if a.entier else "float64" if a.reel else None
    return None
