"""Ce que partagent les générateurs de OUTILS/ : lecture du module f2py, valeurs, textes, vérification.

    generer_tout.py              les huit fichiers d'un nouveau code, d'un coup
    generer_classe.py            1_ELEMENTAIRE/modele_aero_elementaire.py
    generer_yaml_elementaire.py  1_ELEMENTAIRE/exemple_pdv_elementaire.yaml
    generer_surcouche.py         2_SURCOUCHE/modele_aero.py
    generer_yaml_calcul_aero.py  2_SURCOUCHE/exemple_pdv.yaml
    generer_yaml_defauts.py      3_DONNEES/defauts_init.yaml
    generer_yaml_calcul.py       3_DONNEES/defauts_calcul.yaml
    generer_yaml_lois.py         3_DONNEES/lois_dispersion.yaml
    verifier_modele.py           relit les trois dossiers et dit ce qui manque

Noms, ordre et types viennent des docstrings que f2py génère. Deux sources de
valeurs (``preparer``) :

- **un code neuf** — ``--module`` et ``--calcul`` (avec ``--init``, ``--lois``) : 0
  ou 0.0 selon le type, marqués ``À RENSEIGNER`` (un 0 oublié est plausible, donc
  dangereux) ;
- **le modèle déjà écrit** — sans option, ``ModeleAeroElementaire`` de
  1_ELEMENTAIRE : ses valeurs sont reprises, et un argument ajouté au Fortran
  depuis apparaît, marqué.

Aucun script ne remplace un fichier qui diffère sans ``--ecraser``.
"""

from __future__ import annotations

import argparse
import importlib
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ICI = Path(__file__).resolve().parent
PYTHON = ICI.parent / "PYTHON"
ELEMENTAIRE = PYTHON / "1_ELEMENTAIRE"
SURCOUCHE = PYTHON / "2_SURCOUCHE"
DONNEES = PYTHON / "3_DONNEES"
for dossier in (PYTHON, ELEMENTAIRE, SURCOUCHE):
    if str(dossier) not in sys.path:
        sys.path.insert(0, str(dossier))

from modele_f2py import (  # noqa: E402
    Argument,
    ErreurModele,
    ModeleF2py,
    Signature,
    importer_bibliotheque,
)

A_RENSEIGNER = "À RENSEIGNER"
#: Les deux classes, aux noms fixes : la validation, la carte d'identité et calcul_yaml.py les importent.
CLASSE_ELEMENTAIRE = "modele_aero_elementaire:ModeleAeroElementaire"
CLASSE_SURCOUCHE = "modele_aero:ModeleAero"

#: Fichiers écrits, par produit.
FICHIERS = {
    "classe":      ELEMENTAIRE / "modele_aero_elementaire.py",
    "elementaire": ELEMENTAIRE / "exemple_pdv_elementaire.yaml",
    "surcouche":   SURCOUCHE / "modele_aero.py",
    "calcul_aero": SURCOUCHE / "exemple_pdv.yaml",
    "defauts":     DONNEES / "defauts_init.yaml",
    "calcul":      DONNEES / "defauts_calcul.yaml",
    "lois":        DONNEES / "lois_dispersion.yaml",
}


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


# --------------------------------------------------------------------------
# YAML des valeurs d'init (FICHIER_DEFAUTS) et des lois (FICHIER_LOIS)
# --------------------------------------------------------------------------


def yaml_defauts(init: list[Signature], valeurs: dict[str, Any], *, nom: str,
                 par_les_lois: set[str] | None = None) -> tuple[str, int]:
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
            entrees[-1][1].append(f"# prennent le tirage neutre de cfd-dispersion ({FICHIERS['lois'].name}),"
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


def yaml_calcul(calcul: Signature, valeurs: dict[str, Any], bornes: dict[str, Any],
                combinaisons: dict[str, Any], jamais: tuple[str, ...], *, nom: str) -> tuple[str, int]:
    """Le YAML des arguments de calcul : défaut, domaine et combinaisons, une ligne par argument.

    Sans valeur connue : 0 ou 0.0, un domaine réduit à ce point, la ligne marquée
    ``À RENSEIGNER``. Rend le texte et le nombre d'arguments à renseigner.
    """
    lignes = [
        f"# Arguments de la phase de calcul ({calcul.nom.upper()}) de {nom} (FICHIER_CALCUL)",
        "#",
        "# Une ligne par argument, dans les unités et conventions du Fortran :",
        "#   defaut        la valeur de l'argument quand une table ne le pilote pas (validation).",
        "#                 Jamais utilisée pour calculer : un point de vol s'écrit en entier.",
        "#   min, max      son domaine ; bornes entières pour un argument entier.",
        "#                 C'est ce que « --combinaisons N » discrétise.",
        "#   combinaisons  les valeurs de « --combinaisons » sans nombre (liste) ;",
        "#                 non : jamais discrétisé par « --combinaisons N », sauf VAR=N.",
        "# (généré par OUTILS/generer_yaml_calcul.py — valeurs à ajuster)",
        "",
    ]
    rangs: list[tuple[str, list[str], str]] = []
    for a in calcul.entrees:
        if a.optionnel or a.tableau:
            continue
        v = valeurs.get(a.nom, _valeur_par_type(a))
        bas, haut = bornes.get(a.nom, (v, v))
        cases = [f"defaut: {_litteral(v)}", f"min: {_litteral(bas)}", f"max: {_litteral(haut)}"]
        if a.nom in combinaisons:
            cases.append(f"combinaisons: [{', '.join(_litteral(x) for x in combinaisons[a.nom])}]")
        elif a.nom in jamais:
            cases.append("combinaisons: non")
        note = "" if a.nom in valeurs and a.nom in bornes else f"  # {_type(a)}  {A_RENSEIGNER}"
        rangs.append((a.nom, cases, note))
    lk = max((len(n) + 1 for n, _, _ in rangs), default=0)
    largeurs = [max((len(c[i]) + 1 for _, c, _ in rangs), default=0) for i in range(2)]
    largeurs.append(max((len(c[2]) + 1 for _, c, _ in rangs if len(c) > 3), default=0))
    for n, cases, note in rangs:
        corps = " ".join(f"{c + ',':<{w}}" for c, w in zip(cases[:-1], largeurs)) + " " + cases[-1]
        lignes.append(f"{n + ':':<{lk}} {{{corps}}}{note}")
    return "\n".join(lignes) + "\n", sum(1 for *_, note in rangs if note)


def yaml_lois(lois: Any | None, phase: Signature | None, *, nom: str) -> tuple[str, int]:
    """Le YAML des lois : convention, puis une loi par coefficient, en table alignée.

    ``lois`` : celles du modèle (``DISPERSIONS.lues``) ; sans, un squelette des arguments
    de ``phase``, lois constantes neutres (B = 0, F = 1 en ``lineaire``) marquées
    ``À RENSEIGNER`` : ``bxx`` et ``fxx`` appariés en XX, le reste en facteur seul.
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
        biais = {f[1:]: "b" + f[1:] for f in args if f[0] == "f" and "b" + f[1:] in args}  # bcx et fcx → CX
        entrees = []
        for a in args:
            if a in biais.values():
                continue
            if a[0] == "f" and len(a) > 1:
                b = biais.get(a[1:])
                loi = {**neutre, "Biais_Type": 2} if b else dict(neutre)
                entrees.append((a[1:].upper(), (b, a), loi, A_RENSEIGNER))
            else:
                entrees.append((a.upper(), (None, a), dict(neutre), A_RENSEIGNER))
    lignes = [
        f"# Lois de dispersion de {nom} (DISPERSIONS), lues par cfd-dispersion",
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
        lignes.insert(-3, "# Squelette : bXX et fXX appariés en un coefficient XX, le reste en facteur seul ; vérifier")
        lignes.insert(-3, "# les paires (arg_biais, arg_fe) et les noms de coefficients, puis écrire les lois.")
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


def _plage(v: Any, bornes: tuple[Any, Any] | None = None) -> str:
    """Une plage d'exemple : le domaine de la variable, sinon autour de sa référence."""
    if bornes is not None and None not in bornes and bornes[0] < bornes[1]:
        bas, haut = bornes
        if isinstance(bas, int) and isinstance(haut, int):
            return f"[{bas}, {haut}]"
        return f"{{de: {float(bas)!r}, a: {float(haut)!r}, n: 5}}"
    if isinstance(v, bool):
        return "[false, true]"
    if isinstance(v, int):
        return f"[{v}, {v + 1}]"
    if v == 0:
        return "{de: -1.0, a: 1.0, n: 5}"
    bas, haut = sorted((round(v / 2, 6), round(1.5 * v, 6)))
    return f"{{de: {bas!r}, a: {haut!r}, n: 5}}"


def _yaml(entete: list[str], script: str, fonction: str, csv: str, sondes: bool,
          commun: list[tuple[str, Any, str]], facultatifs: list[tuple[str, Any, str]],
          dispersion: bool = False, bornes: dict[str, Any] | None = None) -> str:
    """Le fichier : en-tête, fonction, sortie, sondes, commun, puis deux blocs d'exemple.

    ``commun`` / ``facultatifs`` : ``(clé, valeur, commentaire)`` ; les facultatifs
    (arguments des phases d'init) sont en commentaire. Valeurs et commentaires
    alignés en colonnes. ``dispersion`` : le modèle a des dispersions, la clé
    ``tirage`` est écrite (neutre). ``bornes`` : le domaine, pour les balayages d'exemple.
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
              *(["# Dispersions (3_DONNEES/lois_dispersion.yaml) : neutre (un tirage neutre, numéro 0),",
                 "# ou {n: 20, graine: 1, methode: mc} : n tirages, chaque point × chaque tirage",
                 "tirage: neutre",
                 ""] if dispersion else []),
              "# Valeurs communes à tous les blocs ; un bloc peut les surcharger",
              "commun:",
              *(ligne(c, v, n) for c, v, n in commun)]
    if facultatifs:
        lignes.append("  # facultatifs (phases d'init) : absents, ceux de 3_DONNEES (tirage neutre compris)")
        lignes += [ligne(c, v, n, prefixe="# ") for c, v, n in facultatifs]
    premier = commun[0] if commun else ("x", 0.0, "")
    lignes += [
        "",
        "pdv:",
        "  - nom: point_de_reference       # les valeurs de « commun » seules",
        "",
        f"  - nom: balayage_{premier[0]}",
        f"    {premier[0]}: {_plage(premier[1], (bornes or {}).get(premier[0]))}",
    ]
    if len(commun) > 1:
        c, v, _ = commun[1]
        lignes.append(f"    {c}: {_plage(v, (bornes or {}).get(c))}")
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
                     nom: str, sondes: bool, dispersion: bool = False,
                     bornes: dict[str, Any] | None = None) -> str:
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
        f"# Points de vol de {nom} en arguments Fortran : python ../calcul_yaml.py {FICHIERS['elementaire'].name}",
        "#",
        f"# Les arguments de {calcul.nom.upper()}, dans les conventions du code, tous obligatoires.",
        "# Ceux des phases d'init sont facultatifs : absents, ce sont les valeurs de 3_DONNEES ;",
        "# donnés (dans « commun » ou dans un bloc), ils priment.",
    ]
    return _yaml(entete, "generer_yaml_elementaire.py", "calcul_aero_elementaire", FICHIERS["elementaire"].stem + ".csv",
                 sondes, commun, _init_facultatifs(init, valeurs), dispersion, bornes)


def yaml_calcul_aero(init: list[Signature], parametres: dict[str, tuple[Any, Any, Any, str]],
                     valeurs: dict[str, Any], *, nom: str, dispersion: bool = False) -> str:
    """Le YAML de ``calcul_aero`` : les ``PARAMETRES`` de la surcouche, à leur référence ;
    les arguments des phases d'init en commentaire."""
    commun = [(p, reference, sens) for p, (reference, _, _, sens) in parametres.items()]
    entete = [
        f"# Points de vol de {nom} en paramètres d'usage : python ../calcul_yaml.py {FICHIERS['calcul_aero'].name}",
        "#",
        "# Les PARAMETRES de calcul_aero, convertis par vers_elementaire, tous obligatoires.",
        "# Les arguments des phases d'init sont facultatifs : absents, ce sont les valeurs de 3_DONNEES.",
        f"# En arguments Fortran tels quels : ../1_ELEMENTAIRE/{FICHIERS['elementaire'].name}.",
    ]
    return _yaml(entete, "generer_yaml_calcul_aero.py", "calcul_aero", FICHIERS["calcul_aero"].stem + ".csv", False,
                 commun, _init_facultatifs(init, valeurs), dispersion,
                 {p: (bas, haut) for p, (_, bas, haut, _) in parametres.items()})


# --------------------------------------------------------------------------
# Les deux fichiers Python, depuis gabarits/
# --------------------------------------------------------------------------


def _gabarit(nom: str, **champs: str) -> str:
    """``gabarits/<nom>`` où chaque ``@CHAMP@`` est remplacé."""
    texte = (ICI / "gabarits" / nom).read_text(encoding="utf-8")
    for champ, valeur in champs.items():
        if f"@{champ}@" not in texte:
            raise KeyError(f"gabarits/{nom} : pas de @{champ}@")
        texte = texte.replace(f"@{champ}@", valeur)
    return texte


def _tuple(noms: list[str]) -> str:
    """``("a", "b")``, ``("a",)``, ``()``."""
    return "(" + ", ".join(f'"{n}"' for n in noms) + ("," if len(noms) == 1 else "") + ")"


def texte_classe(nom_module: str, init: list[Signature], calcul: Signature, sondes: list[str], *,
                 nom: str, version: str, dispersion: bool) -> str:
    """``modele_aero_elementaire.py`` en entier : la configuration, et rien à compléter à la main."""
    phases = [s.nom.upper() for s in init]
    doc = f"{', '.join(phases)} puis {calcul.nom.upper()}" if phases else calcul.nom.upper()
    avec = 'Dispersions(DONNEES / "lois_dispersion.yaml")'
    return _gabarit(
        "modele_aero_elementaire.txt", PHASES=doc, CALCUL=calcul.nom.upper(), NOM=nom, VERSION=version,
        BIBLIOTHEQUE=nom_module, PHASES_INIT=_tuple([s.nom for s in init]), PHASE_CALCUL=calcul.nom,
        SONDES=_tuple(sondes), DISPERSIONS=avec if dispersion else "Dispersions(None)")


def _colonnes(rangs: list[list[str]], retrait: str) -> list[str]:
    """Des lignes dont chaque case est cadrée sur la plus large de sa colonne."""
    largeurs = [max(len(r[i]) for r in rangs) for i in range(max(len(r) for r in rangs) - 1)] if rangs else []
    return [(retrait + " ".join(f"{c:<{w}}" for c, w in zip(r[:-1], largeurs)) + " " + r[-1]).rstrip() for r in rangs]


def texte_surcouche(calcul: Signature, valeurs: dict[str, Any], bornes: dict[str, Any]) -> str:
    """``modele_aero.py`` : le squelette de la surcouche, qui **marche tel quel**.

    Chaque argument de calcul devient un paramètre du même nom, chaque sortie une
    sortie du même nom ; il reste à renommer, convertir, enrichir. Le bas du fichier
    (« commun à tous les codes ») est définitif.
    """
    entrees = [a for a in calcul.entrees if not a.optionnel and not a.tableau]
    parametres = []
    for a in entrees:
        v = valeurs.get(a.nom, _valeur_par_type(a))
        bas, haut = bornes.get(a.nom, (None, None))
        parametres.append([f'"{a.nom}":', f"({_litteral(v)},", f"{_litteral(bas)},", f"{_litteral(haut)},",
                           f'"{A_RENSEIGNER} : sens (unité)"),'])
    sorties = [[f'"{n}":', f'"{A_RENSEIGNER} : sens (unité)",'] for n in calcul.noms_sorties]
    fixes = [['"modele":', '"nom du modèle",'], ['"version":', '"version du modèle",'],
             ['"bibliotheque":', '"module f2py appelé",']]
    return _gabarit(
        "modele_aero.txt", CALCUL=calcul.nom.upper(),
        PARAMETRES="\n".join(_colonnes(parametres, " " * 8)),
        SORTIES="\n".join(_colonnes(sorties + fixes, " " * 8)),
        VERS_ELEMENTAIRE="\n".join(_colonnes([[f'"{a.nom}":', f'entrees["{a.nom}"],'] for a in entrees], " " * 12)),
        VERS_SORTIES="\n".join(_colonnes([[f'"{n}":', f'elem["{n}"],'] for n in calcul.noms_sorties], " " * 12)))


def ecrire(chemin: Path, texte: str, *, ecraser: bool) -> bool:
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
    reste = texte.count(A_RENSEIGNER)
    print(f"écrit : {chemin}" + (f"  ({reste} « {A_RENSEIGNER} »)" if reste else ""))
    return True


# --------------------------------------------------------------------------
# Options communes et contexte
# --------------------------------------------------------------------------


def charger_classe(spec: str) -> Any:
    """La classe ``module:Classe``, importée (les trois dossiers de PYTHON/ sont sur le chemin)."""
    nom_module, _, nom_classe = spec.partition(":")
    if not nom_classe:
        raise SystemExit(f"{spec!r} : écrire module:Classe (ex. {CLASSE_ELEMENTAIRE})")
    return getattr(importlib.import_module(nom_module), nom_classe)


def titre(texte: str) -> str:
    return f"# {'-' * 4} {texte} {'-' * max(4, 72 - len(texte))}"


def arguments_communs(description: str, produit: str | None = None) -> argparse.ArgumentParser:
    """Les options de tous les générateurs ; ``produit`` : la clé de ``FICHIERS``, pour ``--sortie``."""
    p = argparse.ArgumentParser(description=description)
    g = p.add_argument_group("code neuf (sans ces options : le modèle déjà écrit)")
    g.add_argument("--module", help="module f2py, celui de construire.sh ; seul : liste ses routines")
    g.add_argument("--calcul", help="phase de calcul")
    g.add_argument("--init", nargs="*", default=None, help="phases d'init, dans l'ordre d'appel")
    g.add_argument("--lois", metavar="PHASE", help="la phase d'init qui reçoit biais et facteurs d'échelle")
    g.add_argument("--nom", help="nom du code (défaut : le module en majuscules)")
    g.add_argument("--version", help="version du code (défaut 1.0)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module (défaut PYTHON/)")
    if produit is not None:
        p.add_argument("--sortie", type=Path, default=FICHIERS[produit],
                       help=f"fichier écrit (défaut PYTHON/{FICHIERS[produit].relative_to(PYTHON)})")
    p.add_argument("--ecraser", action="store_true", help="remplacer un fichier existant qui diffère")
    return p


@dataclass
class Contexte:
    """Ce que les scripts tirent du module et, s'il est déjà écrit, du modèle."""

    module: Any
    nom_module: str
    classe: type[ModeleF2py] | None  # None : code neuf
    calcul: Signature
    init: list[Signature]
    phase_lois: Signature | None
    valeurs: dict[str, Any]  # init et calcul réunis ; vide pour un code neuf
    sondes: list[str]
    blocs: dict[str, dict[str, str]]
    nom: str
    version: str

    @property
    def bornes(self) -> dict[str, Any]:
        return dict(self.classe.BORNES) if self.classe else {}

    @property
    def combinaisons(self) -> dict[str, Any]:
        return dict(self.classe.COMBINAISONS) if self.classe else {}

    @property
    def jamais(self) -> tuple[str, ...]:
        return tuple(self.classe.NON_COMBINES) if self.classe else ()

    @property
    def lois(self) -> Any | None:
        """Les lois du modèle (``DISPERSIONS.lues``), ``None`` pour un code neuf ou sans dispersion."""
        dispersions = getattr(self.classe, "DISPERSIONS", None)
        return dispersions.lues if dispersions else None

    @property
    def dispersion(self) -> bool:
        return self.phase_lois is not None

    @property
    def par_les_lois(self) -> set[str]:
        """Arguments que remplit le tirage neutre des lois (absents du YAML des défauts)."""
        if self.lois is not None:
            return {n for b, f in self.lois.correspondance.values() for n in (b, f) if n}
        return set(self.phase_lois.noms_entrees) if self.phase_lois else set()


def preparer(args: argparse.Namespace) -> Contexte | int:
    """Le contexte, ou un code de sortie (1) après avoir dit ce qui manque."""
    neuf = args.calcul is not None
    if not neuf and (args.init is not None or args.lois):
        print("erreur : --init et --lois décrivent un code neuf, avec --module et --calcul", file=sys.stderr)
        return 1
    if neuf and not args.module:
        print("erreur : --calcul demande --module", file=sys.stderr)
        return 1
    classe = None
    if not neuf and not args.module:
        try:
            classe = charger_classe(CLASSE_ELEMENTAIRE)
        except (ImportError, ErreurModele, ValueError) as erreur:
            print(f"erreur : {CLASSE_ELEMENTAIRE} ne se charge pas : {erreur}\n"
                  "  → code neuf : --module, --calcul (et --init, --lois)", file=sys.stderr)
            return 1
    nom_module = args.module or classe.BIBLIOTHEQUE  # type: ignore[union-attr]
    try:
        module = importer_bibliotheque(nom_module, args.dossier)
    except ModuleNotFoundError as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    disponibles = routines(module)
    if classe is None and not neuf:
        print(f"Routines de {nom_module} — choisir --calcul (et --init, dans l'ordre d'appel) :")
        for s in disponibles.values():
            print(f"  {s}")
        return 1
    calcul = args.calcul or classe.PHASE_CALCUL  # type: ignore[union-attr]
    init = list(classe.PHASES_INIT) if classe else list(args.init or [])
    inconnues = [n for n in (calcul, *init) if n not in disponibles]
    if inconnues:
        print(f"erreur : {', '.join(inconnues)} : pas une routine de {nom_module} "
              f"({', '.join(disponibles)})", file=sys.stderr)
        return 1
    signatures = [disponibles[n] for n in init]
    phase_lois = None
    if args.lois:
        if args.lois not in init:
            print(f"erreur : --lois {args.lois} : choisir parmi --init ({', '.join(init) or 'aucune'})", file=sys.stderr)
            return 1
        phase_lois = disponibles[args.lois]
    elif classe is not None and getattr(classe, "DISPERSIONS", None):
        remplis = set(classe.DISPERSIONS.arguments)
        phase_lois = next((s for s in signatures if remplis & set(s.noms_entrees)), None)
    blocs = communs(module)
    return Contexte(
        module=module, nom_module=nom_module, classe=classe, calcul=disponibles[calcul], init=signatures,
        phase_lois=phase_lois, valeurs=classe.defauts_complets() if classe else {},
        sondes=list(classe.SONDES) if classe else blocs_de_sondes(blocs), blocs=blocs,
        nom=args.nom or getattr(classe, "NOM", None) or nom_module.upper(),
        version=args.version or getattr(classe, "VERSION", None) or "1.0")


def imprimer_communs(blocs: dict[str, dict[str, str]]) -> None:
    """La liste des COMMON : les ``lire("bloc.var")`` des tables de tables_modele.py."""
    if not blocs:
        return
    print(titre("COMMON du module (tables : lire(\"bloc.var\") dans tables_modele.py)"))
    for b, variables in blocs.items():
        texte = f"{b} : " + ", ".join(f"{v} {t}" for v, t in variables.items())
        print(textwrap.fill(texte, 100, initial_indent="#   ", subsequent_indent="#       "))


# --------------------------------------------------------------------------
# Un générateur = une fonction « contexte → texte »
# --------------------------------------------------------------------------


def produire(produit: str, ctx: Contexte) -> str:
    """Le texte du fichier ``produit`` (clé de ``FICHIERS``) pour ce contexte."""
    if produit == "classe":
        return texte_classe(ctx.nom_module, ctx.init, ctx.calcul, ctx.sondes, nom=ctx.nom, version=ctx.version,
                            dispersion=ctx.dispersion)
    if produit == "defauts":
        return yaml_defauts(ctx.init, ctx.valeurs, nom=ctx.nom, par_les_lois=ctx.par_les_lois)[0]
    if produit == "calcul":
        return yaml_calcul(ctx.calcul, ctx.valeurs, ctx.bornes, ctx.combinaisons, ctx.jamais, nom=ctx.nom)[0]
    if produit == "lois":
        return yaml_lois(ctx.lois, ctx.phase_lois, nom=ctx.nom)[0]
    if produit == "elementaire":
        return yaml_elementaire(ctx.init, ctx.calcul, ctx.valeurs, nom=ctx.nom, sondes=bool(ctx.sondes),
                                dispersion=ctx.dispersion, bornes=ctx.bornes)
    if produit == "surcouche":
        return texte_surcouche(ctx.calcul, ctx.valeurs, ctx.bornes)
    if produit == "calcul_aero":
        if ctx.classe is not None:
            parametres = charger_classe(CLASSE_SURCOUCHE).PARAMETRES
        else:  # code neuf : ceux du squelette de generer_surcouche.py
            parametres = {a.nom: (_valeur_par_type(a), None, None, A_RENSEIGNER) for a in ctx.calcul.entrees
                          if not a.optionnel and not a.tableau}
        return yaml_calcul_aero(ctx.init, dict(parametres), ctx.valeurs, nom=ctx.nom, dispersion=ctx.dispersion)
    raise KeyError(produit)


def generer(produit: str, description: str, argv: list[str] | None = None) -> int:
    """Le ``main`` d'un générateur : options, contexte, texte, écriture. 0 à jour, 1 sinon."""
    args = arguments_communs(description, produit).parse_args(argv)
    ctx = preparer(args)
    if isinstance(ctx, int):
        return ctx
    if produit == "lois" and not ctx.dispersion:
        print("erreur : pas de dispersion — code neuf : --lois PHASE, la phase d'init qui reçoit biais et facteurs",
              file=sys.stderr)
        return 1
    return 0 if ecrire(args.sortie, produire(produit, ctx), ecraser=args.ecraser) else 1
