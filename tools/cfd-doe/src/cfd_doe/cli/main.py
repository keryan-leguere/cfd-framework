"""Interface en ligne de commande de cfd-doe.

::

    cfd-doe domaine ETUDE.yaml                 sous-domaines à calculer
    cfd-doe domaine ETUDE.yaml --verbose       … et la démarche qui y mène
    cfd-doe domaine ETUDE.yaml --figures [D]   … et ses figures, cartésien sur polaire
    cfd-doe domaine --traj 6DOF --geometrie cruciforme \\
            --alpha -20 20 --beta -5 5 --dl -10 10 --dm -20 20 --dn -20 20
    cfd-doe check ETUDE.yaml                   le fichier tient-il debout ?
    cfd-doe remplir REMPLISSAGE.yaml           peupler les sous-domaines : doe.csv, figures
    cfd-doe vol VOL.yaml                       domaine visité par un lot de trajectoires
    cfd-doe exemple [DEST]                     recopier l'exemple

Les options priment sur le fichier : ``cfd-doe domaine ETUDE.yaml --repere
cartesien`` montre ce que coûterait de rester en (α, β).

Codes de retour : ``0`` succès, ``1`` erreur d'entrée.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import NoReturn

import yaml
from rich.console import Console

from cfd_doe import __version__
from cfd_doe.data.etude import (
    LIMITES_BRAQUAGE,
    REPERES,
    ErreurEtude,
    Etude,
    charger_etude,
    etude_depuis_dict,
    lire_plage,
)
from cfd_doe.data.geometries import GEOMETRIES
from cfd_doe.data.lot import charger_lot
from cfd_doe.data.remplissage import ErreurRemplissage, charger_remplissage
from cfd_doe.data.trajectoires import TRAJECTOIRES
from cfd_doe.data.vol import charger_vol
from cfd_doe.engine.domaine_vol import construire_domaine, ecrire_domaine
from cfd_doe.engine.precision import mesurer
from cfd_doe.engine.reduction import reduire, vers_dict
from cfd_doe.engine.remplissage import ecrire_comparaison, ecrire_csv, remplir
from cfd_doe.paths import EXEMPLE_DIR
from cfd_doe.report import theme
from cfd_doe.report.console import panneau_erreur, rapport_reduction
from cfd_doe.report.figures import FiguresIndisponibles, tracer_figures
from cfd_doe.report.figures_domaine import FORMATS_DOMAINE, tracer_figures_domaine
from cfd_doe.report.figures_vol import FORMATS_VOL, tracer_figures_vol
from cfd_doe.report.remplissage import rapport_remplissage
from cfd_doe.report.vol import rapport_vol

__all__ = ["build_parser", "main"]

EXIT_OK = 0
EXIT_ERREUR_ENTREE = 1

#: Option de ligne de commande → variable du fichier d'étude.
_OPTIONS_PLAGE = {"alpha": "alpha", "beta": "beta", "dl": "DL", "dm": "DM", "dn": "DN"}


class _Sortie:
    """Les consoles, recréées à chaque appel pour suivre ``sys.stdout`` (tests)."""

    def __init__(self) -> None:
        self.out = Console(highlight=False)
        self.err = Console(stderr=True, highlight=False)


def _echec(sortie: _Sortie, message: str, *, indice: str = "") -> NoReturn:
    sortie.err.print(panneau_erreur(message, indice=indice))
    sys.exit(EXIT_ERREUR_ENTREE)


# ---------------------------------------------------------------------------
# Construction de l'étude
# ---------------------------------------------------------------------------


def _etude(args: argparse.Namespace) -> Etude:
    """Fichier d'étude (s'il y en a un) puis surcharges de la ligne de commande."""
    if args.etude is not None:
        etude = charger_etude(args.etude)
        if args.traj or args.geometrie or args.n_ailettes:
            base = {
                "trajectoire": args.traj or etude.trajectoire.nom,
                "geometrie": _geometrie(args, etude.geometrie.nom, etude.geometrie.n_rotation),
            }
            refaite = etude_depuis_dict(base)
            etude = etude.avec(trajectoire=refaite.trajectoire, geometrie=refaite.geometrie)
    else:
        if not args.traj or not args.geometrie:
            raise ErreurEtude(
                "sans fichier d'étude, donner au moins --traj et --geometrie "
                "(et les plages : --alpha BAS HAUT, …)"
            )
        etude = etude_depuis_dict(
            {"trajectoire": args.traj, "geometrie": _geometrie(args, args.geometrie, None)}
        )

    plages = dict(etude.plages)
    for option, variable in _OPTIONS_PLAGE.items():
        valeur = getattr(args, option)
        if valeur is not None:
            plages[variable] = lire_plage(variable, list(valeur))
    changements: dict[str, object] = {"plages": plages}
    if args.repere:
        changements["repere"] = args.repere
    if args.limite_braquage:
        changements["limite_braquage"] = args.limite_braquage
    return etude.avec(**changements)


def _geometrie(args: argparse.Namespace, defaut: str, n_defaut: int | None) -> object:
    nom = args.geometrie or defaut
    if nom == "n_ailettes":
        return {"type": nom, "n_ailettes": args.n_ailettes or n_defaut}
    if args.n_ailettes:
        raise ErreurEtude("--n-ailettes ne s'emploie qu'avec --geometrie n_ailettes")
    return nom


# ---------------------------------------------------------------------------
# Sous-commandes
# ---------------------------------------------------------------------------


def cmd_domaine(args: argparse.Namespace, sortie: _Sortie) -> int:
    """Réduit le domaine et affiche les sous-domaines."""
    reduction = reduire(_etude(args))
    sortie.out.print(rapport_reduction(reduction, verbeux=args.verbose))
    if args.export is not None:
        chemin = Path(args.export)
        donnees = vers_dict(reduction)
        if chemin.suffix.lower() == ".json":
            chemin.write_text(json.dumps(donnees, indent=2, ensure_ascii=False) + "\n", "utf-8")
        else:
            chemin.write_text(
                yaml.safe_dump(donnees, sort_keys=False, allow_unicode=True), encoding="utf-8"
            )
        sortie.out.print(f"[{theme.OK}]écrit :[/] {chemin}")
    if args.figures is not None:
        formats = tuple(args.formats or FORMATS_DOMAINE)
        try:
            for figure in tracer_figures_domaine(reduction.etude, Path(args.figures), formats):
                sortie.out.print(
                    f"[{theme.OK}]écrit :[/] {figure} [{theme.DISCRET}](figure, "
                    f"{' + '.join(formats)})[/]"
                )
        except FiguresIndisponibles as erreur:
            sortie.out.print(f"[{theme.ATTENTION}]! {erreur}[/]")
    return EXIT_OK


def cmd_check(args: argparse.Namespace, sortie: _Sortie) -> int:
    """Valide un fichier d'étude sans rien calculer d'autre que la réduction."""
    etude = charger_etude(args.etude)
    reduction = reduire(etude)
    sortie.out.print(
        f"[{theme.OK}]✓[/] {etude.nom} [{theme.DISCRET}]— {etude.trajectoire.nom}, "
        f"{etude.geometrie.nom}, repère {reduction.repere}, "
        f"{len(reduction.sous_domaines)} sous-domaine(s)[/]"
    )
    for avert in reduction.avertissements:
        sortie.out.print(f"[{theme.ATTENTION}]! {avert}[/]")
    return EXIT_OK


def cmd_remplir(args: argparse.Namespace, sortie: _Sortie) -> int:
    """Remplit les sous-domaines : rapport, fichier DOE, figures."""
    remplissage = charger_remplissage(args.remplissage)
    if args.repere:
        remplissage = replace(remplissage, etude=remplissage.etude.avec(repere=args.repere))
    if args.retenu:
        if args.retenu not in [p.nom for p in remplissage.plans]:
            raise ErreurEtude(
                f"--retenu : « {args.retenu} » n'est pas un des plans "
                f"({', '.join(p.nom for p in remplissage.plans)})"
            )
        remplissage = replace(remplissage, retenu=args.retenu)
    resultat = remplir(remplissage)
    precision = None
    if args.precision or remplissage.sortie.precision:
        if resultat.contexte.reduction.repere == "cartesien":
            with sortie.out.status("précision : chaque plan sur le modèle d'essai…"):
                precision = mesurer(resultat)
        else:
            sortie.out.print(
                f"[{theme.ATTENTION}]! précision chiffrée : repère cartésien seulement "
                f"(--repere cartesien)[/]"
            )
    sortie.out.print(rapport_remplissage(resultat, verbeux=args.verbose, precision=precision))

    dossier = Path(args.sortie) if args.sortie else remplissage.sortie.dossier
    ecrits: list[tuple[Path, str]] = []
    if not args.sans_csv:
        chemin = dossier / remplissage.sortie.csv
        n = ecrire_csv(resultat.retenu, resultat.contexte, chemin)
        ecrits.append((chemin, f"{n} calculs, plan « {resultat.retenu.nom} », tabulations"))
        chemin = dossier / "plans.csv"
        n = ecrire_comparaison(resultat, chemin)
        ecrits.append((chemin, f"comparaison des {n} plans, tabulations"))
        if remplissage.sortie.tous_les_csv or args.tous_les_csv:
            base = Path(remplissage.sortie.csv)
            for plan in resultat.plans:
                chemin = dossier / f"{base.stem}_{plan.nom}{base.suffix}"
                n = ecrire_csv(plan, resultat.contexte, chemin)
                ecrits.append((chemin, f"{n} calculs, plan « {plan.nom} »"))
    if remplissage.sortie.figures and not args.sans_figures:
        try:
            formats = remplissage.sortie.formats
            for figure in tracer_figures(resultat, dossier / "FIGURES", formats, precision):
                ecrits.append((figure, f"figure, {' + '.join(formats)}"))
        except FiguresIndisponibles as erreur:
            sortie.out.print(f"[{theme.ATTENTION}]! {erreur}[/]")
    if ecrits:
        sortie.out.print()
        for chemin, quoi in ecrits:
            sortie.out.print(f"[{theme.OK}]écrit :[/] {chemin} [{theme.DISCRET}]({quoi})[/]")
    return EXIT_OK


def cmd_vol(args: argparse.Namespace, sortie: _Sortie) -> int:
    """Domaine visité par un lot de trajectoires : rapport et tableaux."""
    vol = charger_vol(args.vol)
    with sortie.out.status("lecture du lot (cfd-trajcast)…"):
        lot = charger_lot(vol.lot, vol.base)
    with sortie.out.status("occupation de la grille et couverture…"):
        domaine = construire_domaine(vol, lot, avec_validation=not args.sans_validation)
    sortie.out.print(rapport_vol(domaine, verbeux=args.verbose))
    dossier = Path(args.sortie) if args.sortie else vol.dossier
    if not args.sans_csv:
        sortie.out.print()
        for chemin, quoi in ecrire_domaine(domaine, dossier):
            sortie.out.print(f"[{theme.OK}]écrit :[/] {chemin} [{theme.DISCRET}]({quoi})[/]")
    if args.figures is not None:
        dossier_figures = Path(args.figures) if args.figures else dossier / "FIGURES"
        formats = tuple(args.formats or FORMATS_VOL)
        try:
            with sortie.out.status("figures…"):
                figures = tracer_figures_vol(domaine, dossier_figures, formats)
            for chemin in figures:
                sortie.out.print(
                    f"[{theme.OK}]écrit :[/] {chemin} [{theme.DISCRET}](figure, {' + '.join(formats)})[/]"
                )
        except FiguresIndisponibles as erreur:
            sortie.out.print(f"[{theme.ATTENTION}]! {erreur}[/]")
    if args.revue is not None:
        from cfd_doe.report.revue import RevueIndisponible, ecrire_revue

        try:
            chemin = ecrire_revue(
                domaine, Path(args.revue) if args.revue else dossier / "revue.xlsx"
            )
            sortie.out.print(
                f"[{theme.OK}]écrit :[/] {chemin} [{theme.DISCRET}](classeur de revue)[/]"
            )
        except RevueIndisponible as erreur:
            sortie.out.print(f"[{theme.ATTENTION}]! {erreur}[/]")
    return EXIT_OK


def cmd_exemple(args: argparse.Namespace, sortie: _Sortie) -> int:
    """Recopie l'exemple livré avec le paquet."""
    destination = Path(args.destination)
    if destination.exists():
        raise ErreurEtude(f"{destination} existe déjà : choisir un autre dossier")
    shutil.copytree(EXEMPLE_DIR, destination, ignore=shutil.ignore_patterns("__pycache__"))
    sortie.out.print(f"[{theme.OK}]exemple copié dans[/] {destination}")
    sortie.out.print(
        f"[{theme.DISCRET}]essayer :[/] cfd-doe domaine {destination / 'ETUDE_FUSEE.yaml'}"
    )
    sortie.out.print(
        f"[{theme.DISCRET}]puis :[/] cfd-doe remplir {destination / 'REMPLISSAGE_FUSEE.yaml'}"
    )
    sortie.out.print(
        f"[{theme.DISCRET}]enfin :[/] python {destination / 'reconstruire_tables.py'}"
        f"  [{theme.DISCRET}](DOE → calculs factices → une table par coefficient)[/]"
    )
    sortie.out.print(
        f"[{theme.DISCRET}]autres cas :[/] {destination / 'CAS'}  "
        f"[{theme.DISCRET}](missile 3DOF, avion 5DOF, obus, drone, fusée à 3 ailettes)[/]"
    )
    return EXIT_OK


# ---------------------------------------------------------------------------
# Analyse des arguments
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Le parseur complet."""
    parser = argparse.ArgumentParser(
        prog="cfd-doe",
        description="Plan d'expériences CFD : réduction du domaine par trajectoire et symétries.",
    )
    parser.add_argument("--version", action="version", version=f"cfd-doe {__version__}")
    sous = parser.add_subparsers(dest="commande", required=True, metavar="COMMANDE")

    domaine = sous.add_parser(
        "domaine",
        help="sous-domaines à calculer",
        description="Réduit le domaine (α, β, δl, δm, δn) selon la trajectoire et les symétries.",
    )
    domaine.add_argument("etude", nargs="?", type=Path, help="fichier d'étude YAML")
    domaine.add_argument(
        "--traj", metavar="TYPE", help=f"type de trajectoire : {', '.join(TRAJECTOIRES)}"
    )
    domaine.add_argument(
        "--geometrie",
        "--sym",
        dest="geometrie",
        metavar="GEO",
        help=f"géométrie : {', '.join([*GEOMETRIES, 'n_ailettes'])}",
    )
    domaine.add_argument(
        "--n-ailettes", type=int, metavar="N", help="nombre d'ailettes (n_ailettes)"
    )
    for option, variable in _OPTIONS_PLAGE.items():
        domaine.add_argument(
            f"--{option}",
            nargs=2,
            type=float,
            metavar=("BAS", "HAUT"),
            help=f"plage de {variable} (degrés)",
        )
    domaine.add_argument("--repere", choices=REPERES, help="repère de travail (défaut : auto)")
    domaine.add_argument(
        "--limite-braquage", choices=LIMITES_BRAQUAGE, help="limite (δm, δn) en polaire (§7.6)"
    )
    domaine.add_argument(
        "--export", metavar="FICHIER", help="écrire les sous-domaines (.yaml ou .json)"
    )
    domaine.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="détailler la démarche : trajectoire, repère, symétries, découpage en sous-domaines",
    )
    domaine.add_argument(
        "--figures",
        nargs="?",
        const="FIGURES_DOMAINE",
        metavar="DOSSIER",
        help="figures du domaine, cartésien et polaire superposés (défaut : FIGURES_DOMAINE)",
    )
    domaine.add_argument(
        "--formats",
        nargs="+",
        choices=("png", "pdf", "svg"),
        metavar="FMT",
        help="formats des figures (défaut : svg)",
    )
    domaine.set_defaults(fonction=cmd_domaine)

    check = sous.add_parser("check", help="valider un fichier d'étude")
    check.add_argument("etude", type=Path)
    check.set_defaults(fonction=cmd_check)

    remplir_ = sous.add_parser(
        "remplir",
        help="peupler les sous-domaines : fichier DOE et figures",
        description="Construit les plans d'un fichier de remplissage, les compare, écrit le DOE "
        "du plan retenu (séparé par des tabulations) et les figures.",
    )
    remplir_.add_argument("remplissage", type=Path, help="fichier de remplissage YAML")
    remplir_.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="détailler chaque plan, par Mach et sous-domaine",
    )
    remplir_.add_argument("--retenu", metavar="PLAN", help="plan à écrire dans le DOE (prime)")
    remplir_.add_argument("--repere", choices=REPERES, help="repère de travail (prime)")
    remplir_.add_argument("--sortie", metavar="DOSSIER", help="dossier de sortie (prime)")
    remplir_.add_argument("--sans-figures", action="store_true", help="ne pas tracer les figures")
    remplir_.add_argument("--sans-csv", action="store_true", help="ne pas écrire le fichier DOE")
    remplir_.add_argument(
        "--tous-les-csv",
        action="store_true",
        help="écrire aussi doe_<plan>.csv pour chaque plan (comme sortie.tous_les_csv)",
    )
    remplir_.add_argument(
        "--precision",
        action="store_true",
        help="chiffrer l'erreur de chaque plan sur le modèle d'essai (repère cartésien)",
    )
    remplir_.set_defaults(fonction=cmd_remplir)

    vol_ = sous.add_parser(
        "vol",
        help="domaine visité par un lot de trajectoires (partie 3)",
        description="Cellules de la grille de table visitées par un lot de trajectoires, "
        "nœuds à calculer, comparaison au pavé et couverture de tirs tenus à l'écart.",
    )
    vol_.add_argument("vol", metavar="VOL.yaml", help="fichier de vol")
    vol_.add_argument("-v", "--verbose", action="store_true", help="cellules les plus lourdes")
    vol_.add_argument("--sortie", metavar="DOSSIER", help="dossier des tableaux (prime)")
    vol_.add_argument("--sans-csv", action="store_true", help="ne rien écrire")
    vol_.add_argument(
        "--sans-validation",
        action="store_true",
        help="ne pas mesurer la couverture de tirs tenus à l'écart",
    )
    vol_.add_argument(
        "--figures",
        nargs="?",
        const="",
        metavar="DOSSIER",
        help="tracer les figures (défaut : FIGURES/ dans le dossier de sortie)",
    )
    vol_.add_argument("--formats", nargs="+", metavar="FMT", help="formats des figures (svg pdf)")
    vol_.add_argument(
        "--revue",
        nargs="?",
        const="",
        metavar="FICHIER",
        help="classeur de revue .xlsx (défaut : revue.xlsx dans le dossier de sortie ; openpyxl)",
    )
    vol_.set_defaults(fonction=cmd_vol)

    exemple = sous.add_parser("exemple", help="recopier l'exemple livré")
    exemple.add_argument("destination", nargs="?", default="cfd-doe-exemple")
    exemple.set_defaults(fonction=cmd_exemple)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Point d'entrée de ``cfd-doe``."""
    sortie = _Sortie()
    args = build_parser().parse_args(argv)
    try:
        code: int = args.fonction(args, sortie)
    except ErreurRemplissage as erreur:
        _echec(sortie, str(erreur), indice="Voir README.md, § « Remplir les sous-domaines ».")
    except ErreurEtude as erreur:
        _echec(sortie, str(erreur), indice="Voir README.md, § « Fichier d'étude ».")
    return code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
