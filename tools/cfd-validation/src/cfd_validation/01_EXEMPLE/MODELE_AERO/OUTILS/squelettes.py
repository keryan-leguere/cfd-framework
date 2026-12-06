"""Ce que partagent les générateurs de OUTILS/ : lecture du module f2py, valeurs, vérification.

    generer_classe.py            le début de la classe, à coller (imprimé)
    generer_yaml_defauts.py      PYTHON/defauts_init.yaml (valeurs des arguments d'init, par phase)
    generer_yaml_lois.py         PYTHON/lois_dispersion.yaml (lois et arguments qu'elles remplissent)
    generer_yaml_elementaire.py  PYTHON/exemple_pdv_elementaire.yaml (calcul_aero_elementaire)
    generer_yaml_calcul_aero.py  PYTHON/exemple_pdv.yaml (calcul_aero)

Rien n'est écrit à la main : noms, ordre et types viennent des docstrings que
f2py génère, comme pour ``ModeleF2py``. Les valeurs sont celles de la classe
donnée par ``--depuis`` quand elle en a ; sinon 0 ou 0.0 selon le type, marqués
``À RENSEIGNER`` (un 0 oublié est plausible, donc dangereux). Les trois scripts
prennent les mêmes options de base (``arguments_communs``) et construisent le
même ``Contexte`` (``preparer``). Tout ce qui est écrit est **aligné en colonnes**
(``aligner``) : une valeur se change à la main sans chercher.
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ICI = Path(__file__).resolve().parent
PYTHON = ICI.parent / "PYTHON"
if str(PYTHON) not in sys.path:
    sys.path.insert(0, str(PYTHON))

from modele_f2py import (  # noqa: E402
    Argument,
    ErreurModele,
    ModeleF2py,
    Signature,
    importer_bibliotheque,
)

A_RENSEIGNER = "À RENSEIGNER"


# --------------------------------------------------------------------------
# Lecture du module
# --------------------------------------------------------------------------


def routines(module: Any) -> dict[str, Signature]:
    """Les routines exposées par f2py, avec leur signature (les COMMON exclus)."""
    trouvees: dict[str, Signature] = {}
    for nom in sorted(n for n in dir(module) if not n.startswith("_")):
        doc = (getattr(module, nom).__doc__ or "").strip()
        if not doc or " : " in doc.splitlines()[0]:  # « var : type » : un COMMON
            continue
        try:
            trouvees[nom] = Signature.depuis_doc(doc, nom)
        except ErreurModele:
            continue
    return trouvees


def communs(module: Any) -> dict[str, dict[str, str]]:
    """``{bloc: {variable: type f2py}}`` pour chaque COMMON du module."""
    blocs: dict[str, dict[str, str]] = {}
    for nom in sorted(n for n in dir(module) if not n.startswith("_")):
        doc = (getattr(module, nom).__doc__ or "").strip()
        if doc and " : " in doc.splitlines()[0]:
            blocs[nom] = dict(ligne.split(" : ", 1) for ligne in doc.splitlines() if " : " in ligne)
    return blocs


def blocs_de_sondes(blocs: dict[str, dict[str, str]]) -> list[str]:
    """Les COMMON candidats aux sondes : que des scalaires réels."""
    return [b for b, v in blocs.items() if v and all("scalar" in t and t.startswith(("'d'", "'f'")) for t in v.values())]


# --------------------------------------------------------------------------
# Blocs
# --------------------------------------------------------------------------


def _valeur_par_type(a: Argument) -> Any:
    return 0 if a.entier else 0.0


def _type(a: Argument) -> str:
    """« input float » → « float » : le type, sans l'intention f2py."""
    return a.type.replace("input ", "").strip() or "?"


def _litteral(v: Any) -> str:
    return repr(float(v)) if isinstance(v, float) else repr(v)


def aligner(entrees: list[Any], retrait: str = "        ") -> list[str]:
    """Les lignes d'un dictionnaire, **alignées** : les valeurs dans une colonne, les
    commentaires dans une autre — pour qu'on change une valeur à la main sans chercher.

    ``entrees`` : ``(clé, valeur, commentaire)`` — clé et valeur déjà écrites
    (``repr``), la virgule est ajoutée — ou une chaîne, ligne de commentaire.
    """
    paires = [e for e in entrees if not isinstance(e, str)]
    lk = max((len(k) + 1 for k, _, _ in paires), default=0)
    lv = max((len(v) + 1 for _, v, c in paires if c), default=0)
    lignes = []
    for e in entrees:
        if isinstance(e, str):
            lignes.append(f"{retrait}{e}")
            continue
        k, v, c = e
        debut = f"{retrait}{k + ':':<{lk}} "
        lignes.append(f"{debut}{v + ',':<{lv}}  # {c}" if c else f"{debut}{v},")
    return lignes


def _lignes_defauts(attribut: str, signatures: list[Signature], valeurs: dict[str, Any],
                    deja: set[str], commentaire: str) -> tuple[list[str], int]:
    """``ATTRIBUT = {...}`` groupé par phase, aligné ; rend les lignes et le nombre de valeurs à renseigner."""
    entrees: list[Any] = []
    manquantes = 0
    for s in signatures:
        entrees.append(f"# {s}")
        for a in s.entrees:
            if a.nom in deja:
                entrees.append(f"# {a.nom} : déjà dans une phase précédente")
                continue
            deja.add(a.nom)
            if a.optionnel:
                entrees.append(f"# {a.nom} : dimension déduite par f2py, pas de valeur")
                continue
            if a.tableau:
                entrees.append(f"# {a.nom} : tableau ({a.type}), pas de colonne possible")
                continue
            if a.nom in valeurs:
                v, note = valeurs[a.nom], ""
            else:
                v, note = _valeur_par_type(a), f"  {A_RENSEIGNER}"
                manquantes += 1
            entrees.append((repr(a.nom), _litteral(v), f"{_type(a)}{note}"))
    lignes = [f"    #: {commentaire}", f"    {attribut}: ClassVar[dict[str, Any]] = {{", *aligner(entrees), "    }"]
    return lignes, manquantes


def _lignes_domaine(init: list[Signature], calcul: Signature, valeurs: dict[str, Any],
                    bornes: dict[str, Any], combinaisons: dict[str, Any]) -> tuple[list[str], int]:
    """``BORNES`` puis ``COMBINAISONS`` ; rend les lignes et le nombre de bornes à renseigner.

    Bornes : celles de la classe ; sinon, pour un argument de la phase de calcul,
    ``(v, v)`` au défaut connu (0 ou 0.0 sinon), marqué — un domaine réduit à un point
    passe les vérifications, d'où la marque. Un argument d'init sans bornes reste en
    commentaire : le combiner rappelle l'init à chaque ligne, ce n'est qu'un choix.
    """
    lignes = ["    #: Domaine de chaque argument, (min, max), dans les conventions du Fortran ; bornes",
              "    #: entières = argument entier. ``--combinaisons N`` de la validation les discrétise",
              "    #: en N valeurs régulières, bornes comprises.",
              "    BORNES: ClassVar[dict[str, tuple[Any, Any]]] = {"]
    manquantes, vus = 0, set()
    rangs: list[tuple[Any, ...]] = []  # (nom, bas, haut, commentaire) | (ligne,)
    for s, est_calcul in [*((s, False) for s in init), (calcul, True)]:
        rangs.append((f"# {s}",))
        for a in s.entrees:
            if a.nom in vus or a.optionnel or a.tableau:
                continue
            vus.add(a.nom)
            if a.nom in bornes:
                bas, haut = bornes[a.nom]
                rangs.append((a.nom, _litteral(bas), _litteral(haut), _type(a)))
            elif est_calcul:
                v = valeurs.get(a.nom, _valeur_par_type(a))
                v = int(v) if a.entier else float(v)
                rangs.append((a.nom, _litteral(v), _litteral(v), f"{_type(a)}  {A_RENSEIGNER}"))
                manquantes += 1
            else:
                rangs.append((None, a.nom, _type(a)))  # en commentaire, aligné plus bas
    # (min, max) aligné à droite dans chaque colonne : les bornes se lisent en colonne
    lb = max((len(r[1]) for r in rangs if len(r) == 4), default=0)
    lh = max((len(r[2]) for r in rangs if len(r) == 4), default=0)
    lk = max((len(repr(r[1] if r[0] is None else r[0])) + 1 for r in rangs if len(r) > 1), default=0)

    def rang(r: tuple[Any, ...]) -> Any:
        if len(r) == 1:
            return r[0]
        if r[0] is None:  # argument d'init sans bornes : la ligne à décommenter
            return f"# {repr(r[1]) + ':':<{lk}} (min, max),  # {r[2]}, phase d'init : facultatif"
        return (repr(r[0]), f"({r[1]:>{lb}}, {r[2]:>{lh}})", r[3])

    lignes += aligner([rang(r) for r in rangs])
    lignes += ["    }",
               "    #: Combinaisons par défaut de la validation (``--combinaisons`` seul) : valeurs",
               "    #: dans ``BORNES``, en nombre libre par argument.",
               "    COMBINAISONS: ClassVar[dict[str, list[Any]]] = {"]
    lignes += aligner([(repr(k), f"[{', '.join(_litteral(x) for x in v)}]", "") for k, v in combinaisons.items()])
    if not combinaisons:
        lignes.append('        # "alpha": [-5.0, 0.0, 5.0],  aucune : --combinaisons seul ne combine rien')
    lignes.append("    }")
    return lignes, manquantes


def nom_de_classe(nom_module: str) -> str:
    """``aerolib_t0`` → ``ModeleAerolibT0``."""
    return "Modele" + "".join(m[:1].upper() + m[1:] for m in nom_module.split("_") if m)


def valeurs_parametres(parametres: dict[str, str], defauts_parametres: dict[str, Any],
                       valeurs: dict[str, Any]) -> dict[str, tuple[Any, bool]]:
    """Valeur de chaque paramètre : celle de la classe, sinon l'argument Fortran du même
    nom, sinon 0.0 — ``(valeur, à renseigner)``."""
    sortie: dict[str, tuple[Any, bool]] = {}
    for p in parametres:
        if p in defauts_parametres:
            sortie[p] = (defauts_parametres[p], False)
        elif p in valeurs:
            sortie[p] = (valeurs[p], False)
        else:
            sortie[p] = (0.0, True)
    return sortie


def bloc_classe(nom_module: str, init: list[Signature], calcul: Signature, sondes: list[str],
                valeurs: dict[str, Any], *, classe: str | None = None, docstring: str | None = None,
                nom: str | None = None, version: str | None = None,
                parametres: dict[str, str] | None = None,
                defauts_parametres: dict[str, Any] | None = None,
                bornes: dict[str, Any] | None = None,
                combinaisons: dict[str, Any] | None = None,
                fichier_defauts: str = "defauts_init.yaml",
                fichier_lois: str | None = None) -> tuple[str, int]:
    """Le bloc à coller dans la classe : de la ligne ``class`` jusqu'après les défauts,
    domaine (``BORNES``) et combinaisons de la validation (``COMBINAISONS``) compris.

    Les valeurs des arguments d'init ne sont pas dans la classe : ``FICHIER_DEFAUTS``
    désigne leur YAML (``generer_yaml_defauts.py``). ``FICHIER_LOIS`` (lois de
    dispersion, ``generer_yaml_lois.py``) n'est écrit que si la classe d'origine en a
    un : un code générique n'a pas de dispersion.

    Rend le texte et le nombre de valeurs à renseigner (dans la classe ; celles du YAML
    sont comptées par son générateur).
    """
    deja: set[str] = {a.nom for s in init for a in s.entrees}  # les init : dans le YAML
    v_param = valeurs_parametres(parametres or {}, defauts_parametres or {}, valeurs)
    phases = ", ".join(s.nom.upper() for s in init)
    doc = docstring or (f"{phases} puis {calcul.nom.upper()}." if phases else f"{calcul.nom.upper()}.")
    lignes = [
        f"class {classe or nom_de_classe(nom_module)}(ModeleF2py):",
        '    """' + "\n    ".join(inspect.cleandoc(doc).splitlines()) + '"""',
        "",
        f"    BIBLIOTHEQUE: ClassVar[str] = {nom_module!r}",
        "    DOSSIER: ClassVar[str | Path | None] = Path(__file__).resolve().parent",
        f"    PHASES_INIT: ClassVar[tuple[str, ...]] = {tuple(s.nom for s in init)!r}",
        f"    PHASE_CALCUL: ClassVar[str] = {calcul.nom!r}",
        f"    SONDES: ClassVar[tuple[str, ...]] = {tuple(sondes)!r}"
        + ("" if sondes else "  # aucun COMMON de scalaires réels : code pas encore sondé"),
        "",
        "    #: Nom et version du code, recopiés dans les sorties (colonnes modele, version).",
        f"    NOM: ClassVar[str] = {(nom or nom_module.upper())!r}" + ("" if nom else "  # à ajuster"),
        f"    VERSION: ClassVar[str] = {(version or '1.0')!r}" + ("" if version else "  # à ajuster"),
        "",
        "    #: Paramètres de la surcouche (calcul_aero) et leur sens.",
        "    PARAMETRES: ClassVar[dict[str, str]] = {",
        *aligner([(repr(k), repr(v), "") for k, v in (parametres or {}).items()]),
        *([] if parametres else ['        # "nom": "sens (unité)",  à remplir si la classe a une surcouche']),
        "    }",
        "    #: Les PARAMETRES au point de DEFAUTS_CALCUL : jamais utilisées pour calculer ;",
        "    #: le point de référence du YAML de calcul_aero (exemple_pdv.yaml).",
        "    DEFAUTS_PARAMETRES: ClassVar[dict[str, Any]] = {",
        *aligner([(repr(p), _litteral(v), (parametres or {})[p] + (f"  {A_RENSEIGNER}" if manque else ""))
                  for p, (v, manque) in v_param.items()]),
        "    }",
        "",
    ]
    l_init = [
        "    #: Valeurs par défaut des arguments des phases d'init, une section par phase",
        "    #: (OUTILS/generer_yaml_defauts.py l'écrit) : prises quand la colonne est absente.",
        f"    FICHIER_DEFAUTS: ClassVar[str | Path | None] = {fichier_defauts!r}",
    ]
    if fichier_lois:
        l_init += [
            "    #: Lois de dispersion (format cfd-dispersion) et arguments qu'elles remplissent",
            "    #: (OUTILS/generer_yaml_lois.py l'écrit) ; None : pas de dispersion.",
            f"    FICHIER_LOIS: ClassVar[str | Path | None] = {fichier_lois!r}",
        ]
    l_calc, m_calc = _lignes_defauts(
        "DEFAUTS_CALCUL", [calcul], valeurs, deja,
        "Phase de calcul : jamais utilisées pour calculer ; le point de la validation.")
    l_dom, m_dom = _lignes_domaine(init, calcul, valeurs, dict(bornes or {}), dict(combinaisons or {}))
    m_param = sum(manque for _, manque in v_param.values())
    return ("\n".join([*lignes, *l_init, "", *l_calc, "", *l_dom]) + "\n",
            m_calc + m_param + m_dom)


# --------------------------------------------------------------------------
# YAML des valeurs d'init (FICHIER_DEFAUTS) et des lois (FICHIER_LOIS)
# --------------------------------------------------------------------------

#: Fichiers écrits dans PYTHON/ par défaut.
YAML_DEFAUTS = "defauts_init.yaml"
YAML_LOIS = "lois_dispersion.yaml"


def yaml_defauts(init: list[Signature], valeurs: dict[str, Any], *, nom: str,
                 par_les_lois: set[str] | None = None, fichier_lois: str | None = None) -> tuple[str, int]:
    """Le YAML des valeurs d'init : une section par phase, les valeurs alignées.

    ``valeurs`` : celles de la classe (``--depuis``) ; un argument sans valeur reçoit 0
    ou 0.0 selon son type, marqué ``À RENSEIGNER``. ``par_les_lois`` : les arguments
    que remplit le tirage neutre des lois — écrits en commentaire, pas en valeur.
    Rend le texte et le nombre de valeurs à renseigner.
    """
    par_les_lois = par_les_lois or set()
    lignes = [
        f"# Valeurs par défaut des arguments des phases d'init de {nom} (FICHIER_DEFAUTS)",
        "#",
        "# Une section par phase d'init, dans l'ordre d'appel ; un argument absent d'un",
        "# DataFrame (ou vide sur une ligne) prend la valeur écrite ici. Valeurs numériques,",
        "# dans les unités et conventions du Fortran.",
        "# (généré par OUTILS/generer_yaml_defauts.py — valeurs à ajuster)",
    ]
    vus: set[str] = set()
    entrees: list[tuple[str, list[Any]]] = []
    manquantes = 0
    for s in init:
        rangs: list[Any] = []
        lois_ici = []
        for a in s.entrees:
            if a.optionnel or a.tableau or a.nom in vus:
                continue
            vus.add(a.nom)
            if a.nom in par_les_lois:
                lois_ici.append(a.nom)
                continue
            if a.nom in valeurs:
                v, note = valeurs[a.nom], _type(a)
            else:
                v, note = _valeur_par_type(a), f"{_type(a)}  {A_RENSEIGNER}"
                manquantes += 1
            rangs.append((a.nom, _litteral(v), note))
        entrees.append((s.nom, rangs))
        if lois_ici:
            entrees[-1][1].append(f"# {s.nom} : rien à écrire — {', '.join(lois_ici)}")
            entrees[-1][1].append(f"# prennent le tirage neutre de cfd-dispersion ({fichier_lois or YAML_LOIS}),"
                                  " selon la convention")
    largeur = max((len(r[0]) + 1 for _, rangs in entrees for r in rangs if not isinstance(r, str)), default=0)
    lv = max((len(r[1]) for _, rangs in entrees for r in rangs if not isinstance(r, str)), default=0)
    for phase, rangs in entrees:
        valeurs_phase = [r for r in rangs if not isinstance(r, str)]
        commentaires = [r for r in rangs if isinstance(r, str)]
        lignes.append("")
        if valeurs_phase:
            lignes.append(f"{phase}:")
            lignes += [f"  {k + ':':<{largeur}} {v:<{lv}}  # {c}" for k, v, c in valeurs_phase]
        lignes += commentaires
    return "\n".join(lignes) + "\n", manquantes


def yaml_lois(lois: Any | None, phase: Signature | None, *, nom: str) -> tuple[str, int]:
    """Le YAML des lois : convention, puis une loi par coefficient, en table alignée.

    ``lois`` : celles de la classe (``ModeleAero.lire_lois()``, ``--depuis``) ; sans,
    un squelette — une entrée par argument de ``phase``, au nom de l'argument, facteur
    seul, loi constante neutre (FE = 1 en ``lineaire``), marquée ``À RENSEIGNER`` :
    on regroupe ensuite biais et facteur d'un même coefficient à la main.
    Rend le texte et le nombre d'entrées à renseigner.
    """
    if lois is not None:
        convention, correlation = lois.convention, lois.correlation
        entrees = [(c, (b, f), loi, "") for c, ((b, f), loi) in
                   ((c, (lois.correspondance[c], lois.table[c])) for c in lois.table)]
    else:
        convention, correlation = "lineaire", None
        neutre = {"Biais_Type": 1, "Biais_M": 0.0, "Biais_ET": 0.0, "FE_Type": 2, "FE_M": 1.0, "FE_ET": 0.0}
        args = [a.nom for a in phase.entrees if not a.optionnel and not a.tableau] if phase else []
        entrees = [(a.upper(), (None, a), dict(neutre), A_RENSEIGNER) for a in args]
    lignes = [
        f"# Lois de dispersion de {nom} (FICHIER_LOIS), lues par cfd-dispersion",
        "#",
        "# Une loi par coefficient dispersé, au format de cfd-dispersion (Biais_*, FE_*), plus",
        "# les arguments Fortran qui reçoivent ses composantes : arg_biais (null : le code n'a",
        "# qu'un facteur pour ce coefficient, biais de type 1) et arg_fe.",
        "# ET est une DEMI-ÉTENDUE, pas un écart-type : σ = ET/2 pour les gaussiennes.",
        "# Types : 1 nulle, 2 constante, 3 uniforme [M ± ET], 4 gaussienne,",
        "#         5 gaussienne tronquée à ±3σ, 6 gaussienne tronquée à ±2σ.",
        "# (généré par OUTILS/generer_yaml_lois.py — lois à ajuster)",
        "",
        "# La relation que le code applique (CONVENTIONS de cfd-dispersion)",
        f"convention: {convention}",
        "",
        "lois:",
    ]
    if lois is None:
        lignes.insert(-3, "# Squelette : une entrée par argument ; regrouper biais (arg_biais) et facteur")
        lignes.insert(-3, "# (arg_fe) d'un même coefficient sous un nom de coefficient, puis écrire ses lois.")
        lignes.insert(-3, "")
    cellules = []
    for _, (b, f), loi, _ in entrees:
        cases = [f"arg_biais: {b if b is not None else 'null'}", f"arg_fe: {f}"]
        cases += [f"{k}: {_litteral(v)}" for k, v in loi.items()]
        cellules.append(cases)
    n = max((len(c) for c in cellules), default=0)
    largeurs = [max((len(c[i]) + 1 for c in cellules if i < len(c)), default=0) for i in range(n)]
    lc = max((len(str(c)) + 1 for c, *_ in entrees), default=0)
    for (coeff, _, _, note), cases in zip(entrees, cellules):
        corps = " ".join(f"{x + ',':<{w}}" for x, w in zip(cases[:-1], largeurs)) + " " + cases[-1]
        lignes.append(f"  {str(coeff) + ':':<{lc}} {{{corps}}}" + (f"  # {note}" if note else ""))
    if correlation:
        lignes += ["", "# Corrélations entre composantes (« A, B » : coefficient, comme charger_lois_yaml)",
                   "correlation:"]
        for k, v in correlation.items():
            cle = ", ".join(k) if isinstance(k, tuple) else str(k)
            lignes.append(f"  {cle}: {_litteral(v)}")
    return "\n".join(lignes) + "\n", sum(1 for *_, note in entrees if note)


# --------------------------------------------------------------------------
# Fichiers YAML de points de vol (calcul_yaml.py)
# --------------------------------------------------------------------------

#: Fichiers écrits dans PYTHON/ (ou --dossier-yaml).
YAML_ELEMENTAIRE = "exemple_pdv_elementaire.yaml"
YAML_CALCUL_AERO = "exemple_pdv.yaml"

_SYNTAXE = [
    "# Chaque bloc de « pdv » est le produit croisé de ses clés (la dernière varie",
    "# le plus vite), les blocs sont mis bout à bout. Une clé vaut :",
    "#   un scalaire            beta: 0",
    "#   une liste              mach: [0.8, 1.2]",
    "#   une plage, avec pas    alpha: {de: 0, a: 10, pas: 2}   -> 0, 2, 4, 6, 8, 10",
    "#   une plage, en n points alpha: {de: 0, a: 10, n: 5}     -> 0, 2.5, 5, 7.5, 10",
]


def _yaml_valeur(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return repr(float(v)) if isinstance(v, float) else str(v)


def _plage(v: Any) -> str:
    """Une plage d'exemple autour de la valeur de référence (bornes à ajuster)."""
    if isinstance(v, bool):
        return "[false, true]"
    if isinstance(v, int):
        return f"[{v}, {v + 1}]"
    if v == 0:
        return "{de: -1.0, a: 1.0, n: 5}"
    bornes = sorted((round(v / 2, 6), round(1.5 * v, 6)))
    return f"{{de: {bornes[0]!r}, a: {bornes[1]!r}, n: 5}}"


def _yaml(entete: list[str], script: str, fonction: str, csv: str, sondes: bool,
          commun: list[tuple[str, Any, str]], facultatifs: list[tuple[str, Any, str]],
          dispersion: bool = False) -> str:
    """Le fichier : en-tête, fonction, sortie, sondes, commun, puis deux blocs d'exemple.

    ``commun`` / ``facultatifs`` : ``(clé, valeur, commentaire)`` ; les facultatifs
    (arguments des phases d'init) sont en commentaire. Valeurs et commentaires
    alignés en colonnes. ``dispersion`` : la classe a des dispersions, la clé
    ``tirage`` est écrite (neutre).
    """
    lk = max([len(c) + 1 for c, _, _ in [*commun, *facultatifs]] or [0])
    def tete(c: str, v: Any, prefixe: str = "") -> str:  # « # » compensé : valeurs dans une colonne
        return f"  {prefixe}{c + ':':<{lk + 2 - len(prefixe)}} {_yaml_valeur(v)}"
    largeur = max([len(tete(c, v)) for c, v, _ in commun]
                  + [len(tete(c, v, "# ")) for c, v, _ in facultatifs] or [0]) + 2
    def ligne(c: str, v: Any, note: str, prefixe: str = "") -> str:
        texte = tete(c, v, prefixe)
        return f"{texte:<{largeur}}# {note}" if note else texte

    lignes = [*entete, "#", *_SYNTAXE, f"# (généré par OUTILS/{script} — valeurs et plages à ajuster)",
              f"fonction: {fonction}",
              "",
              "# CSV de sortie, relatif à ce fichier",
              f"sortie: SORTIE/{csv}",
              "",
              "# Sorties sondées (COMMON de sondes) dans le CSV : true ou false",
              f"sondes: {_yaml_valeur(sondes)}",
              "",
              *(["# Dispersions (lois de la classe, FICHIER_LOIS) : neutre (un tirage neutre, numéro 0),",
                 "# ou {n: 20, graine: 1, methode: mc} : n tirages, chaque point × chaque tirage",
                 "# (voir exemple_pdv_disperse.yaml)",
                 "tirage: neutre",
                 ""] if dispersion else []),
              "# Valeurs communes à tous les blocs ; un bloc peut les surcharger",
              "commun:",
              *(ligne(c, v, n) for c, v, n in commun)]
    if facultatifs:
        lignes.append("  # facultatifs (phases d'init) : absents, ce sont les DEFAUTS de la classe")
        lignes += [ligne(c, v, n, prefixe="# ") for c, v, n in facultatifs]
    premier = commun[0] if commun else ("x", 0.0, "")
    lignes += [
        "",
        "pdv:",
        "  - nom: point_de_reference       # les valeurs de « commun » seules",
        "",
        f"  - nom: balayage_{premier[0]}",
        f"    {premier[0]}: {_plage(premier[1])}",
    ]
    if len(commun) > 1:
        c, v, _ = commun[1]
        lignes.append(f"    {c}: {_plage(v)}")
    return "\n".join(lignes) + "\n"


def _init_facultatifs(init: list[Signature], valeurs: dict[str, Any]) -> list[tuple[str, Any, str]]:
    vus: dict[str, tuple[str, Any, str]] = {}
    for s in init:
        for a in s.entrees:
            if not a.optionnel and not a.tableau and a.nom not in vus:
                note = f"{s.nom}, {_type(a)}" + ("" if a.nom in valeurs else f"  {A_RENSEIGNER}")
                vus[a.nom] = (a.nom, valeurs.get(a.nom, _valeur_par_type(a)), note)
    return list(vus.values())


def yaml_elementaire(init: list[Signature], calcul: Signature, valeurs: dict[str, Any], *,
                     nom: str, sondes: bool, dispersion: bool = False) -> str:
    """Le YAML de ``calcul_aero_elementaire`` : les arguments Fortran de la phase de calcul,
    au point de ``DEFAUTS_CALCUL`` (``valeurs``) ; ceux des phases d'init en commentaire."""
    commun = []
    for a in calcul.entrees:
        if a.optionnel or a.tableau:
            continue
        if a.nom in valeurs:
            commun.append((a.nom, valeurs[a.nom], _type(a)))
        else:
            commun.append((a.nom, _valeur_par_type(a), f"{_type(a)}  {A_RENSEIGNER}"))
    entete = [
        f"# Points de vol de {nom} en arguments Fortran : python calcul_yaml.py {YAML_ELEMENTAIRE}",
        "#",
        f"# Les arguments de {calcul.nom.upper()}, dans les conventions du code, tous obligatoires.",
        "# Ceux des phases d'init sont facultatifs : absents, ce sont les DEFAUTS de la classe ;",
        "# donnés (dans « commun » ou dans un bloc), ils priment.",
    ]
    return _yaml(entete, "generer_yaml_elementaire.py", "calcul_aero_elementaire", YAML_ELEMENTAIRE.replace(".yaml", ".csv"), sondes,
                 commun, _init_facultatifs(init, valeurs), dispersion)


def yaml_calcul_aero(init: list[Signature], parametres: dict[str, str], defauts_parametres: dict[str, Any],
                     valeurs: dict[str, Any], *, nom: str, dispersion: bool = False) -> str:
    """Le YAML de ``calcul_aero`` : les ``PARAMETRES`` de la classe, au point de
    ``DEFAUTS_PARAMETRES`` ; les arguments des phases d'init en commentaire."""
    commun = [(p, v, parametres[p] + (f"  {A_RENSEIGNER}" if manque else ""))
              for p, (v, manque) in valeurs_parametres(parametres, defauts_parametres, valeurs).items()]
    entete = [
        f"# Points de vol de {nom} en paramètres standard : python calcul_yaml.py {YAML_CALCUL_AERO}",
        "#",
        "# Les PARAMETRES de calcul_aero, convertis par vers_elementaire, tous obligatoires.",
        "# Les arguments des phases d'init sont facultatifs : absents, ce sont les DEFAUTS de la",
        f"# classe. En arguments Fortran tels quels : {YAML_ELEMENTAIRE}.",
    ]
    return _yaml(entete, "generer_yaml_calcul_aero.py", "calcul_aero", YAML_CALCUL_AERO.replace(".yaml", ".csv"), False,
                 commun, _init_facultatifs(init, valeurs), dispersion)


def ecrire_yaml(chemin: Path, texte: str, *, ecraser: bool) -> bool:
    """Écrit le fichier ; refuse d'en remplacer un différent sans ``ecraser``. Rend True si à jour."""
    if chemin.exists():
        if chemin.read_text(encoding="utf-8") == texte:
            print(f"inchangé : {chemin}")
            return True
        if not ecraser:
            print(f"✗ {chemin} existe et diffère : --ecraser pour le remplacer", file=sys.stderr)
            return False
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    print(f"écrit : {chemin}")
    return True


# --------------------------------------------------------------------------
# Vérification d'une classe existante
# --------------------------------------------------------------------------


def verifier_classe(classe: type[ModeleF2py], module: Any) -> list[str]:
    """Ce qui ne va pas entre la classe et le module ; liste vide si tout va."""
    try:
        modele = classe(module, sondes=True)
    except ErreurModele as erreur:
        return [str(erreur)]
    problemes = []
    complets = classe.defauts_complets()
    manquants = [n for n in modele.colonnes_obligatoires if n not in complets]
    if manquants:
        problemes.append(f"sans valeur par défaut : {', '.join(manquants)}")
    types = {a.nom: a for s in (*modele.signatures_init, modele.signature_calcul) for a in s.entrees}
    for nom, v in complets.items():
        a = types.get(nom)
        if a is not None and a.entier and isinstance(v, float) and not v.is_integer():
            problemes.append(f"{nom} : entier pour f2py, {v!r} donné")
    sondes_possibles = blocs_de_sondes(communs(module))
    if not classe.SONDES and sondes_possibles:
        problemes.append(f"SONDES vide, mais le module a des COMMON de sondes : {', '.join(sondes_possibles)}")
    problemes += verifier_parametres(classe, modele)
    return problemes


def verifier_parametres(classe: type[ModeleF2py], modele: ModeleF2py) -> list[str]:
    """DEFAUTS_PARAMETRES : les mêmes clés que PARAMETRES, et ramenés par vers_elementaire
    au point de DEFAUTS_CALCUL — sinon le YAML de calcul_aero ne part pas du point de la validation."""
    parametres = dict(getattr(classe, "PARAMETRES", None) or {})
    defauts = dict(getattr(classe, "DEFAUTS_PARAMETRES", None) or {})
    if not parametres:
        return []
    if set(defauts) != set(parametres):
        manque, trop = sorted(set(parametres) - set(defauts)), sorted(set(defauts) - set(parametres))
        return ["DEFAUTS_PARAMETRES ≠ PARAMETRES : " + "; ".join(
            t for t in (f"manque {', '.join(manque)}" if manque else "",
                        f"en trop {', '.join(trop)}" if trop else "") if t)]
    vers = getattr(modele, "vers_elementaire", None)
    if vers is None:
        return []
    import pandas as pd  # seulement pour la vérification

    try:
        ligne = vers(pd.DataFrame([defauts])).iloc[0]
    except Exception as erreur:  # la classe de l'utilisateur, quoi qu'elle lève
        return [f"vers_elementaire(DEFAUTS_PARAMETRES) échoue : {erreur}"]
    point = {k: v.item() if hasattr(v, "item") else v for k, v in ligne.items()}  # numpy → Python, pour le message
    ecarts = [f"{n} = {point[n]!r} au lieu de {v!r}" for n, v in classe.DEFAUTS_CALCUL.items()
              if n in point and point[n] != v]
    return [f"vers_elementaire(DEFAUTS_PARAMETRES) ne redonne pas DEFAUTS_CALCUL : {', '.join(ecarts)}"] if ecarts else []


# --------------------------------------------------------------------------


def _charger_classe(spec: str) -> type[ModeleF2py]:
    nom_module, _, nom_classe = spec.partition(":")
    if not nom_classe:
        raise SystemExit(f"--depuis {spec!r} : écrire module:Classe (ex. modele_aero:ModeleAero)")
    classe = getattr(importlib.import_module(nom_module), nom_classe)
    if not (isinstance(classe, type) and issubclass(classe, ModeleF2py)):
        raise SystemExit(f"{spec} n'est pas une sous-classe de ModeleF2py")
    return classe


def titre(texte: str) -> str:
    return f"# {'-' * 4} {texte} {'-' * max(4, 72 - len(texte))}"


def arguments_communs(description: str) -> argparse.ArgumentParser:
    """Les options des trois scripts : le module, ses phases, la classe d'où partir."""
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--module", required=True, help="module f2py (celui de construire.sh)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module (défaut PYTHON/)")
    p.add_argument("--calcul", help="phase de calcul (défaut : celle de --depuis)")
    p.add_argument("--init", nargs="*", default=None, help="phases d'init, dans l'ordre d'appel")
    p.add_argument("--depuis", help="classe existante module:Classe — ses phases et ses valeurs")
    p.add_argument("--nom", help="NOM du code (défaut : celui de --depuis, sinon le module en majuscules)")
    return p


@dataclass
class Contexte:
    """Ce que les scripts tirent du module et de la classe."""

    module: Any
    nom_module: str
    classe: type[ModeleF2py] | None
    calcul: Signature
    init: list[Signature]
    #: DEFAUTS et DEFAUTS_CALCUL réunis (vide sans --depuis)
    valeurs: dict[str, Any]
    sondes: list[str]
    blocs: dict[str, dict[str, str]]
    nom: str | None

    @property
    def nom_affiche(self) -> str:
        return self.nom or self.nom_module.upper()

    @property
    def parametres(self) -> dict[str, str]:
        return dict(getattr(self.classe, "PARAMETRES", None) or {})

    @property
    def defauts_parametres(self) -> dict[str, Any]:
        return dict(getattr(self.classe, "DEFAUTS_PARAMETRES", None) or {})

    @property
    def bornes(self) -> dict[str, Any]:
        return dict(getattr(self.classe, "BORNES", None) or {})

    @property
    def combinaisons(self) -> dict[str, Any]:
        return dict(getattr(self.classe, "COMBINAISONS", None) or {})

    @property
    def fichier_defauts(self) -> str:
        return str(getattr(self.classe, "FICHIER_DEFAUTS", None) or YAML_DEFAUTS)

    # Dispersions : seulement si la classe d'origine en déclare (ModeleF2py n'en a pas).
    @property
    def fichier_lois(self) -> str | None:
        f = getattr(self.classe, "FICHIER_LOIS", None)
        return str(f) if f else None

    @property
    def lois(self) -> Any | None:
        """Les lois de la classe (``lire_lois()``), ``None`` si elle n'en a pas."""
        lire = getattr(self.classe, "lire_lois", None)
        return lire() if lire is not None else None

    @property
    def dispersion(self) -> bool:
        return self.lois is not None

    @property
    def par_les_lois(self) -> set[str]:
        """Arguments que remplit le tirage neutre des lois (absents du YAML des défauts)."""
        lois = self.lois
        return {n for b, f in lois.correspondance.values() for n in (b, f) if n} if lois else set()


def preparer(args: argparse.Namespace) -> Contexte | int:
    """Le contexte, ou un code de sortie (1) après avoir dit ce qui manque."""
    try:
        module = importer_bibliotheque(args.module, args.dossier)
    except ModuleNotFoundError as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    disponibles = routines(module)
    classe = _charger_classe(args.depuis) if args.depuis else None
    calcul = args.calcul or (classe.PHASE_CALCUL if classe else None)
    init = args.init if args.init is not None else list(classe.PHASES_INIT) if classe else []
    if not calcul:
        print(f"Routines de {args.module} — choisir --calcul (et --init, dans l'ordre d'appel) :")
        for s in disponibles.values():
            print(f"  {s}")
        return 1
    inconnues = [n for n in (calcul, *init) if n not in disponibles]
    if inconnues:
        print(f"erreur : {', '.join(inconnues)} : pas une routine de {args.module} "
              f"({', '.join(disponibles)})", file=sys.stderr)
        return 1
    blocs = communs(module)
    return Contexte(
        module=module, nom_module=args.module, classe=classe, calcul=disponibles[calcul],
        init=[disponibles[n] for n in init], valeurs=classe.defauts_complets() if classe else {},
        sondes=list(classe.SONDES) if classe else blocs_de_sondes(blocs), blocs=blocs,
        nom=args.nom or getattr(classe, "NOM", None))


def imprimer_communs(blocs: dict[str, dict[str, str]]) -> None:
    """La liste des COMMON : les ``lire("bloc.var")`` des tables de tables_modele.py."""
    if not blocs:
        return
    print(titre("COMMON du module (tables : lire(\"bloc.var\") dans tables_modele.py)"))
    for b, variables in blocs.items():
        texte = f"{b} : " + ", ".join(f"{v} {t}" for v, t in variables.items())
        print(textwrap.fill(texte, 100, initial_indent="#   ", subsequent_indent="#       "))
    print()
