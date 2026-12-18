"""Carte d'identité aérodynamique de la fusée : toutes les figures d'une validation fonctionnelle.

    python caracteriser.py                        # vehicule.yaml, toutes les sections → SORTIE/
    python caracteriser.py --rapide               # grilles clairsemées (essai, ~1 min)
    python caracteriser.py --site-seul            # le site HTML seul, sans figures (quelques secondes)
    python caracteriser.py --sections B D F       # quelques sections seulement
    python caracteriser.py --vehicule autre.yaml --sortie /tmp/carte --jobs 4
    python caracteriser.py --modele /chemin/MODELE_AERO            # un autre modèle du paquet
    python caracteriser.py --modele mon_modele.py:calcul_aero      # n'importe quelle fonction df → df
    python caracteriser.py --controler            # le modèle respecte-t-il la forme standard ? rien d'autre
    python caracteriser.py --site-seul --servir   # le site, servi en local : calculer depuis le navigateur
    python caracteriser.py --servir-seul          # sert la SORTIE déjà écrite, avec le modèle derrière
    python caracteriser.py --rapport RAPPORT.json --format pdf docx   # en PDF, en Word (modifiable)
    python caracteriser.py --rapport RAPPORT.json # le PDF d'un rapport composé dans le site, en figures cfd-plot
    python caracteriser.py --silencieux           # sans ce que le modèle écrit à l'écran (gardé dans SORTIE/MODELE.log)
    python caracteriser.py --comparer V2=/chemin/MODELE_AERO_V2    # ce modèle face à un ou plusieurs autres

Le modèle est appelé **de l'extérieur**, par une fonction ``calcul_aero(df) -> df`` à la forme
standard : la surcouche de ce MODELE_AERO par défaut, ou une fonction à soi (INTERFACE.md).
Avant tout calcul, ``carac/contrat.py`` vérifie sur ses réponses que les conventions (axes,
unités, moments au CDG) sont les bonnes ; une faute arrête le script (code 2).
Aucun script de VALIDATION/ n'est utilisé — ceux-là vérifient le code ; celui-ci regarde ce que
le code dit de la fusée.

Les données hors aéro (masses, CDG, inerties, butées, propulsion, CAO) sont dans
``vehicule.yaml``. Ce qui y manque est annoncé en avertissement, et le script va au bout
sans les figures qui en dépendent.

Sections (dossiers de SORTIE/) ; celles que le type de trajectoire ne demande pas sont réduites ou sautées :

    A  identité          carte d'identité, domaine du modèle
    B  coefficients      les 13 coefficients (6 statiques, Clp CYr Cmq CNq Cnr, Cmα̇ Cnβ̇) et Cz, Cx, finesse :
                         en α, en β, en Mach (CA0 et zoom transsonique) ; cartes M × α ; effets de l'altitude, PP1 à PP3
    C  gouvernes         tous les coefficients en δm, δn et δl ; polaires en α par δm ; carte ΔCm(M, δm)
    D  stabilité         CNα, Cmα, foyer, marges, centre de poussée (silhouette en encart), diagramme
    E  équilibrage       braquages annulant Cl, Cm et Cn : δm_eq, δn_eq, δl_eq, α_eq, CN_eq, Cz_eq, Cx_eq, finesse_eq, nz_eq, polaire équilibrée, gains
    F  manœuvrabilité    cartes nz_eq max (M × Z), limites, vol en palier, polaires en nz_eq
    G  dynamique         oscillations d'incidence et de lacet, roulis, lieu des pôles
    H  performances      traînée, excès de poussée, finesse max, Breguet, planée
    I  dispersions       polaires dispersées

Sorties : ``SORTIE/CARTE_IDENTITE.html`` (le site : tout explorer dans un navigateur, un seul
fichier, sans réseau ; servi par ``--servir``, il appelle aussi le modèle et garde commentaires,
épingles et rapport dans ``SORTIE/ANNOTATIONS.json``), ``SORTIE/<section>/…`` (SVG + PNG),
``SORTIE/RESUME.txt`` (chiffres clés, avertissements). Le rapport PDF se compose dans le site :
« Ajouter au rapport » en bas d'une vue, puis « Rapport PDF ».

Comparer des modèles : ``--comparer``, ou la section ``comparaison`` de vehicule.yaml. Chacun a son
``CARACTERISTIQUE_MODELE/vehicule.yaml``. En plus de la carte d'identité, inchangée :
``SORTIE/COMPARAISON/`` avec son site (``COMPARAISON.html``), ses figures (une courbe par modèle, un
dossier par configuration), ``ECARTS.csv`` et ``COMPARAISON.txt``.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

os.environ.setdefault("MPLBACKEND", "Agg")

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

from carac import comparaison as cmp  # noqa: E402
from carac import contrat  # noqa: E402
from carac import silhouette as sh  # noqa: E402
from carac import site as st_site  # noqa: E402
from carac.aero import Aero  # noqa: E402
from carac.avancement import Suivi, aero_fictif, duree, mesurer, repeter  # noqa: E402
from carac.figures import SECTIONS, Atelier  # noqa: E402
from carac.modele import ErreurModele, charger_source  # noqa: E402
from carac.silence import BAVARD, JOURNAL, Silence, ecran  # noqa: E402
from carac.site import ecrire_site  # noqa: E402
from carac.vehicule import ErreurVehicule, lire_vehicule  # noqa: E402
from rich.console import Console  # noqa: E402
from rich.markup import escape  # noqa: E402
from rich.panel import Panel  # noqa: E402
from rich.table import Table  # noqa: E402

console = Console(highlight=False)

#: Ordre de calcul : l'identité (A) en dernier, elle reprend les chiffres des autres.
ORDRE = ("B", "C", "D", "E", "F", "G", "H", "I", "J", "A")
METHODES = {"A": "identite", "B": "polaires", "C": "gouvernes", "D": "stabilite", "E": "equilibrage",
            "F": "manoeuvrabilite", "G": "dynamique", "H": "performances", "I": "dispersions", "J": "points_de_vol"}
DOSSIERS = {d[0][0]: d[0] for d in SECTIONS}


def analyseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="caracteriser.py", description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--vehicule", type=Path, default=ICI / "vehicule.yaml", help="données hors aéro (YAML)")
    p.add_argument("--modele", metavar="SOURCE", default=None,
                   help="un dossier MODELE_AERO, ou fichier.py:fonction (défaut : vehicule.yaml, sinon ce MODELE_AERO)")
    p.add_argument("--controler", action="store_true", help="contrôle la forme standard du modèle, et s'arrête")
    p.add_argument("--passer-outre", action="store_true", help="continue malgré une faute de la forme standard")
    p.add_argument("--tolerance", type=float, default=contrat.TOLERANCE, metavar="T",
                   help=f"écart relatif admis par le contrôle de la forme standard (défaut : {contrat.TOLERANCE:g})")
    p.add_argument("--sortie", type=Path, default=ICI / "SORTIE", help="dossier des figures (défaut : SORTIE/)")
    p.add_argument("--sections", nargs="+", metavar="X", choices=list(METHODES), default=list(METHODES),
                   help="sections à produire, parmi A … J (défaut : toutes)")
    p.add_argument("--rapide", action="store_true", help="grilles clairsemées, gouvernes aux braquages min, nul et max : un essai en une minute")
    p.add_argument("--jobs", type=int, default=-1, help="processus de tracé (−1 : tous les cœurs)")
    p.add_argument("--formats", nargs="+", default=["svg", "png"], help="formats des figures (svg, png, pdf…)")
    p.add_argument("--sans-cao", action="store_true", help="ignore la maquette (pas de silhouette)")
    p.add_argument("--site-seul", action="store_true",
                   help="calcule tout, mais n'écrit que le site (CARTE_IDENTITE.html) et RESUME.txt : pas de figures")
    p.add_argument("--sans-site", action="store_true", help="pas de site")
    p.add_argument("--servir", action="store_true",
                   help="à la fin, sert SORTIE/ sur http://127.0.0.1 : le site appelle alors le modèle (une valeur de Mach "
                        "à soi, des entrées données à la main) et garde les notes dans SORTIE/ANNOTATIONS.json")
    p.add_argument("--servir-seul", action="store_true", help="sert la SORTIE déjà écrite, avec le modèle, sans rien recalculer")
    p.add_argument("--rapport", type=Path, metavar="JSON", default=None,
                   help="écrit le PDF d'un rapport composé dans le site (« Enregistrer la description »), sans modèle ni calcul")
    p.add_argument("--format", nargs="+", choices=("pdf", "docx"), default=["pdf"], metavar="FORMAT",
                   help="avec --rapport : pdf (défaut), docx (Word, modifiable), ou les deux : --format pdf docx")
    p.add_argument("--comparer", nargs="+", metavar="[NOM=]DOSSIER", default=None,
                   help="autres modèles à comparer à celui-ci : des dossiers MODELE_AERO (ou leur vehicule.yaml) ; "
                        "remplace comparaison.modeles de vehicule.yaml")
    p.add_argument("--sans-comparaison", action="store_true", help="ignore la section comparaison de vehicule.yaml")
    p.add_argument("--port", type=int, default=8765, help="port du serveur local (défaut : 8765 ; 0 : un port libre)")
    bavard = p.add_mutually_exclusive_group()
    bavard.add_argument("--verbose", dest="verbose", action="store_true", default=None,
                        help="montre ce que le modèle écrit à l'écran (défaut, sauf modele.verbose: non dans vehicule.yaml)")
    bavard.add_argument("--silencieux", dest="verbose", action="store_false",
                        help=f"cache ce que le modèle écrit à l'écran, quel que soit son langage ; gardé dans SORTIE/{JOURNAL}")
    p.add_argument("--sans-navigateur", action="store_true", help="avec --servir : n'ouvre pas le navigateur")
    return p


def main(argv: list[str] | None = None) -> int:
    args = analyseur().parse_args(argv)
    debut = time.time()
    # l'écran du script, à part de ce que le modèle muet écrit
    avant, console.file = console.file, ecran()
    try:
        return executer(args, debut)
    finally:
        if console.file is not sys.stdout:
            console.file.close()
        console.file = avant


def silence_de(declare: Any, args: argparse.Namespace) -> Silence:
    """Ce qui entoure les appels d'un modèle : la ligne de commande l'emporte sur sa section ``modele``."""
    bavard = args.verbose if args.verbose is not None else declare.get("verbose", True)
    return BAVARD if bavard else Silence(args.sortie.resolve() / JOURNAL)


def ecrire_rapport(args: argparse.Namespace, debut: float) -> int:
    """``--rapport`` : la description enregistrée par le site → SORTIE/RAPPORT.pdf, SORTIE/RAPPORT.docx."""
    import json

    from carac import rapport, word
    from carac.serveur import RAPPORT, WORD

    ecrits = []
    try:
        description = json.loads(args.rapport.read_text(encoding="utf-8"))
        with console.status("Rapport…") as etat:
            for module, nom_fichier, quoi in ((rapport, RAPPORT, "pages"), (word, WORD, "figures")):
                if Path(nom_fichier).suffix[1:] not in args.format:
                    continue
                n = module.ecrire(description, args.sortie / nom_fichier,
                                  lambda i, total, nom: etat.update(f"Vue {i}/{total} : {escape(nom)}"))
                ecrits.append(f"{args.sortie / nom_fichier} : {n} {quoi}")
    except (OSError, UnicodeDecodeError, ValueError) as erreur:
        console.print(f"[red]{escape(str(args.rapport))} : {escape(str(erreur))}[/]")
        return 1
    for ligne in ecrits:
        console.print(f"[green]✓[/] {ligne}, {duree(time.time() - debut)}")
    return 0


def executer(args: argparse.Namespace, debut: float) -> int:
    if args.rapport is not None:
        return ecrire_rapport(args, debut)
    try:
        v = lire_vehicule(args.vehicule)
    except ErreurVehicule as erreur:
        console.print(f"[red]vehicule.yaml : {erreur}[/]")
        return 1
    if args.rapide:
        v.grilles = v.grilles.reduites()
    if args.sans_cao:
        v.cao = None
        v.avertissements.ajouter("maquette", "--sans-cao : pas de silhouette")

    def avertir(section: str, message: str) -> None:
        if (section, message) in [tuple(m) for m in v.avertissements]:
            return
        v.avertissements.ajouter(section, message)
        console.print(f"  [yellow]⚠ {section} : {escape(message)}[/]")

    console.print(Panel.fit(f"Carte d'identité aérodynamique — [cyan]{v.nom}[/]\n"
                            f"[dim]{args.vehicule}  →  {args.sortie}"
                            f"{'  (mode rapide)' if args.rapide else ''}[/]", border_style="blue"))
    for section, message in v.avertissements:
        console.print(f"  [yellow]⚠ {section} : {escape(message)}[/]")
    console.print(f"Trajectoire [cyan]{escape(v.trajectoire.nom)}[/] ({escape(v.trajectoire.description)}) : {v.trajectoire.coefficients}")

    suivi = Suivi(console)
    try:
        silence = silence_de(v.modele, args)
        source = charger_source(args.modele, v.modele, args.vehicule.resolve().parent, silence)
        aero = Aero(source, (float(v.grilles.mach[0]), float(v.grilles.mach[-1])), avertir)
        aero.suivi = suivi
        if silence.actif:
            console.print(f"  [dim]ce que le modèle écrit va dans {silence.journal} (--verbose pour le voir)[/]")
        reference = "" if aero.x_ref is None else f", moments des tables en x = {aero.x_ref:g} m depuis le nez"
        console.print(f"Modèle [cyan]{escape(source.titre)}[/] ({escape(source.origine)}), "
                      f"Lref = {aero.l_ref:g} m, Sref = {aero.s_ref:.5f} m²{reference}")
        conforme = controler(aero, v, avertir, detail=args.controler, tolerance=args.tolerance, suivi=suivi)
    except ErreurModele as erreur:
        console.print(f"[red]modèle : {escape(str(erreur))}[/]")
        return 1
    try:
        declares, donnees, nom = ([], "", None) if args.sans_comparaison else cmp.lire_declarations(
            v.comparaison, args.vehicule.resolve().parent, args.comparer)
    except ErreurVehicule as erreur:
        console.print(f"[red]{escape(str(erreur))}[/]")
        return 1
    modeles = [cmp.Modele(nom or cmp.nom_propre(source.titre), v, aero, aero.l_ref, aero.s_ref, source.origine)]
    messages: list[tuple[str, str]] = []  # ceux de la comparaison, repris dans son site
    if declares:
        modeles += charger_compares(declares, modeles[0], donnees, args, avertir, messages)
        conforme_tous = len(modeles) == len(declares) + 1
    if args.controler:
        return 0 if conforme and (not declares or conforme_tous) else 2
    if args.servir_seul:
        if not conforme and not args.passer_outre:
            console.print("[red]Le modèle ne respecte pas la forme standard[/] : --passer-outre pour le servir quand même.")
            return 2
        if not (args.sortie / "CARTE_IDENTITE.html").exists():
            console.print(f"[red]{args.sortie / 'CARTE_IDENTITE.html'} n'existe pas[/] : lancer d'abord caracteriser.py "
                          "(--site-seul suffit), ou --servir après le calcul")
            return 1
        return servir(aero, v, args.sortie, args.port, ouvrir=not args.sans_navigateur, modeles=modeles)
    if not conforme:
        if not args.passer_outre:
            console.print("[red]Le modèle ne respecte pas la forme standard : les figures seraient fausses.[/] "
                          "Voir INTERFACE.md ; --passer-outre pour continuer quand même.")
            return 2
        avertir("modele", "forme standard non respectée (--passer-outre) : résultats à ne pas croire")
    silhouette = sh.charger(v.cao, avertir)
    if silhouette is not None:
        console.print(f"CAO [cyan]{silhouette.fichier}[/] : {silhouette.longueur:.3f} m, "
                      f"Ø {silhouette.diametre:.3f} m, {len(silhouette.triangles)} facettes")

    args.sortie.mkdir(parents=True, exist_ok=True)
    prevoir_preparation(suivi, aero, v)
    with suivi.phase("preparation"):
        atelier = Atelier(v, aero, silhouette, args.sortie, formats=tuple(args.formats), n_jobs=args.jobs,
                          avertir=avertir, figures=not args.site_seul)
    atelier.suivi = suivi
    if atelier.selon_z:
        console.print(f"  {', '.join(atelier.selon_z)} : dépendent de l'altitude à Mach donné. Équilibre, stabilité et modes "
                      "refaits à chaque altitude (plus long)")
    titres = {d[0]: (d[0], d[1], d[2]) for d in SECTIONS}
    tableau = Table(title="Figures", title_justify="left", show_edge=False, header_style="blue")
    for col in ("Section", "Fichiers", "Durée"):
        tableau.add_column(col, justify="right" if col != "Section" else "left")
    lettres = [x for x in ORDRE if x in args.sections]
    comparees = [x for x in lettres if x in cmp.SECTIONS] if len(modeles) > 1 else []
    with console.status("Estimation de la durée…"):
        prevu = repeter(aero, v, [(x, f"{x}. {titres[DOSSIERS[x]][1]}", lambda at, x=x: calculer_section(at, x)) for x in lettres],
                        figures=not args.site_seul, formats=tuple(args.formats), selon_z=atelier.selon_z,
                        apres=None if args.sans_site else st_site.tables_point)
    for m in modeles[1:]:
        prevu += [(f"{m.nom}/{cle}", f"{m.nom}, {titre}", replace(t, figures=0)) for cle, titre, t in prevu if cle in comparees]
    suivi.prevoir(prevu)
    total = suivi.reste()[1]
    if total >= 5:
        console.print(f"Durée estimée : environ [cyan]{duree(total)}[/] "
                      f"({en_milliers(sum(t.points for _, _, t in prevu))} points à calculer"
                      + (f", {en_milliers(sum(t.figures for _, _, t in prevu))} fichiers à tracer)" if not args.site_seul else ")"))
    for lettre in lettres:
        dossier = DOSSIERS[lettre]
        t0 = time.time()
        with suivi.phase(lettre):
            bilan = calculer_section(atelier, lettre)
        passe, reste = time.time() - t0, suivi.reste()[1]
        console.print(f"[green]✓[/] {lettre}. {titres[dossier][1]} : "
                      + (f"{len(bilan.fichiers)} fichier(s) en " if not args.site_seul else "") + duree(passe)
                      + (f"[dim], reste environ {duree(reste)}[/]" if reste >= 5 else ""))
        tableau.add_row(f"{lettre}. {titres[dossier][1]}", str(len(bilan.fichiers)), duree(passe))
    if not args.site_seul:
        console.print(tableau)
    for col in sorted(set(v.coupes) - set(atelier._coupes_vues)):
        avertir("figures", f"coupes.{col} : aucune figure des sections calculées n'a « {col} » pour axe ou condition, sans effet")
    for reglage, vues in (("isolignes", atelier.isolignes_vues), ("echelles", atelier.echelles_vues)):
        for cle in sorted(set(getattr(v, reglage)) - vues):
            avertir("figures", f"{reglage}.{cle} : aucune carte des sections calculées ne montre « {cle} », sans effet")

    chiffres = [(k, val) for d in SECTIONS for k, val in atelier.bilans.get(d[0], _Vide()).chiffres]
    if chiffres:
        t = Table(title="Chiffres clés", title_justify="left", show_edge=False, show_header=False)
        t.add_column(style="dim")
        t.add_column()
        for k, val in chiffres:
            t.add_row(k, val)
        console.print(t)
    comparaison = None
    if len(modeles) > 1:
        modeles[0].atelier = atelier
        comparaison = comparer(modeles, donnees, args, avertir, messages, suivi)
    ecrire_resume(args.sortie / "RESUME.txt", v, aero, chiffres)
    if not args.sans_site:
        liens = [("Comparaison de modèles", f"{cmp.DOSSIER}/{cmp.SITE}")] if comparaison is not None else []
        with suivi.phase("site", "Site"):
            site = ecrire_site(atelier, args.sortie / "CARTE_IDENTITE.html", SECTIONS, liens=liens)
        console.print(f"[green]✓[/] site {site} ({site.stat().st_size / 1e6:.1f} Mo, à ouvrir dans un navigateur)")
    n = sum(1 for _ in v.avertissements)
    console.print(f"\n{sum(len(b.fichiers) for b in atelier.bilans.values())} fichiers, {en_milliers(aero.appels)} points "
                  f"calculés par le modèle, {duree(time.time() - debut)} · "
                  + (f"[yellow]{n} avertissement(s), repris dans RESUME.txt[/]" if n else "[green]aucun avertissement[/]"))
    if args.servir and not args.sans_site:
        return servir(aero, v, args.sortie, args.port, ouvrir=not args.sans_navigateur,
                      modeles=comparaison.modeles if comparaison is not None else ())
    return 0


def en_milliers(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def prevoir_preparation(suivi: Suivi, aero: Aero, v: Any) -> None:
    """Ce que demande la construction de l'atelier : les domaines, et si les coefficients dépendent de l'altitude."""
    fictif = aero_fictif(aero, ())
    suivi.prevoir([("preparation", "Domaines et effet de l'altitude",
                    mesurer(fictif, lambda: Atelier(v, fictif, None, Path("."), figures=False)))])


def calculer_section(atelier: Atelier, lettre: str) -> Any:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*tight_layout.*")
        warnings.filterwarnings("ignore", message="No contour levels were found.*")  # une carte uniforme
        return getattr(atelier, METHODES[lettre])()


def charger_compares(declares: Any, reference: Any, donnees: str, args: argparse.Namespace, avertir: Any,
                     messages: list[tuple[str, str]]) -> list[Any]:
    """Les modèles à comparer, contrôlés ; celui qui ne se charge pas est écarté avec un avertissement."""
    def dire(section: str, message: str) -> None:
        if (section, message) not in messages:
            messages.append((section, message))
            console.print(f"  [yellow]⚠ {escape(section)} : {escape(message)}[/]")

    def conforme(aero: Aero, v: Any, dire_de: Any) -> bool:
        return controler(aero, v, dire_de, detail=args.controler, tolerance=args.tolerance, suivi=Suivi(console)) or args.passer_outre

    prets, chemins = [], []
    for d in declares:
        console.print(f"Comparé à [cyan]{escape(d.nom or str(d.chemin))}[/] ({escape(str(d.chemin))})")
        try:
            m = cmp.charger(d, reference, donnees, dire, conforme, lambda declare: silence_de(declare, args))
        except ErreurModele as erreur:
            avertir("comparaison", f"{d.nom or d.chemin} écarté : {erreur}")
            continue
        prets.append(m)
        chemins.append(d.chemin)
    cmp.distinguer([reference, *prets], chemins)
    return prets


def comparer(modeles: list[Any], donnees: str, args: argparse.Namespace, avertir: Any, messages: list[tuple[str, str]],
             suivi: Suivi) -> Any:
    """Calcule les modèles comparés, trace, chiffre et écrit ``SORTIE/COMPARAISON/`` ; ``None`` si rien n'est comparable."""
    reference, t0 = modeles[0], time.time()
    gardes = [reference]
    for m in modeles[1:]:
        suivi.changer_de_modele(m.nom)
        m.aero.suivi = suivi
        try:
            with suivi.phase(f"{m.nom}/preparation", f"{m.nom}, domaines"):
                m.atelier = Atelier(m.v, m.aero, reference.atelier.sil, args.sortie, n_jobs=1, figures=False,
                                    avertir=lambda s, x, nom=m.nom: messages.append((f"{nom}, {s}", x)))  # type: ignore[misc]
            for lettre in ORDRE:
                if lettre in args.sections and lettre in cmp.SECTIONS:
                    with suivi.phase(f"{m.nom}/{lettre}", f"{m.nom}, section {lettre}"):
                        calculer_section(m.atelier, lettre)
        except Exception as erreur:  # un modèle qui casse n'emporte ni la référence ni les autres
            avertir("comparaison", f"{m.nom} écarté, son calcul échoue : {type(erreur).__name__} : {erreur}")
            suivi.abandonner(f"{m.nom}/")
            continue
        gardes.append(m)
        console.print(f"[green]✓[/] {escape(m.nom)} calculé, {en_milliers(m.aero.appels)} points")
    suivi.changer_de_modele("")
    if len(gardes) < 2:
        return None
    c = cmp.Comparaison(gardes, args.sortie / cmp.DOSSIER, donnees=donnees, avertissements=list(dict.fromkeys(messages)))
    if not c.confs:
        avertir("comparaison", "aucune configuration de masse commune : rien à comparer")
        return None
    with console.status("Comparaison : écarts et figures …"), warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*tight_layout.*")
        warnings.filterwarnings("ignore", message="No contour levels were found.*")
        c.tracer(formats=tuple(args.formats), n_jobs=args.jobs, figures=not args.site_seul)
    ecrits = c.ecrire_tableaux()
    principaux = [e for e in c.ecarts_principaux().to_dict("records") if not e["identique"]]
    if principaux:
        titre = f"Écarts à {reference.nom}" + (f" : les 15 plus grands sur {len(principaux)}, en relatif" if len(principaux) > 15 else "")
        t = Table(title=titre, title_justify="left", show_edge=False, header_style="blue")
        for col in ("", "Grandeur", "Écart max", "Relatif", "Où"):
            t.add_column(col, justify="right" if col in ("Écart max", "Relatif") else "left")
        for e in principaux[:15]:
            conf, nom, grandeur, ecart, relatif, _, _, ou = cmp.ligne_ecart(e)
            t.add_row(*map(escape, (f"{conf}, {nom}", grandeur, ecart, relatif, ou)))
        console.print(t)
    for ligne in c.identiques():
        console.print(f"  identiques en {escape(ligne)}")
    if not args.sans_site:
        ecrits.append(c.ecrire_site(SECTIONS))
    console.print(f"[green]✓[/] comparaison de {len(gardes)} modèles : {len(c.fichiers)} figure(s) et "
                  f"{', '.join(p.name for p in ecrits)} dans {c.racine}, {time.time() - t0:.0f} s")
    return c


def servir(aero: Aero, v: Any, sortie: Path, port: int, *, ouvrir: bool = True, modeles: Any = ()) -> int:
    """Sert ``sortie`` sur 127.0.0.1 avec le modèle derrière (``carac/serveur.py``), jusqu'à Ctrl-C.

    ``modeles`` : ceux de la comparaison ; son site, s'il est écrit, est servi aussi, chacun appelant le sien.
    """
    import webbrowser

    from carac.serveur import ANNOTATIONS, Calculateur, creer_serveur

    sous_sites = {}
    if len(modeles) > 1 and (sortie / cmp.DOSSIER / cmp.SITE).exists():
        lies = cmp.calculables(modeles)
        sous_sites[cmp.DOSSIER] = Calculateur(aero, {n: c for n, (_, c) in lies.items()}, {n: a for n, (a, _) in lies.items()}, v.trajectoire)
    try:
        serveur = creer_serveur(Calculateur(aero, v.configurations, trajectoire=v.trajectoire), sortie, port,
                                journal=lambda m: console.print(f"  [dim]{escape(m)}[/]"), sous_sites=sous_sites)
    except OSError as erreur:
        console.print(f"[red]port {port} indisponible ({erreur})[/] : --port N, ou --port 0 pour un port libre")
        return 1
    url = f"http://127.0.0.1:{serveur.server_address[1]}/CARTE_IDENTITE.html"
    console.print(Panel.fit(f"Site servi : [cyan]{url}[/]\n[dim]modèle {escape(aero.source.titre)} derrière ; notes dans "
                            f"{sortie / ANNOTATIONS}\n"
                            + (f"comparaison : http://127.0.0.1:{serveur.server_address[1]}/{cmp.DOSSIER}/{cmp.SITE}\n" if sous_sites else "")
                            + "Ctrl-C pour arrêter[/]", border_style="green"))
    if ouvrir:
        webbrowser.open(url)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        console.print("serveur arrêté")
    finally:
        serveur.server_close()
    return 0


def controler(aero: Aero, v: Any, avertir: Any, *, detail: bool, suivi: Suivi, tolerance: float = contrat.TOLERANCE) -> bool:
    """Le contrat de la forme standard (``carac/contrat.py``) ; vrai s'il n'y a pas de faute."""
    base = aero.config(next(iter(v.configurations.values()))) if v.configurations else {"xcdg": aero.x_ref or -1.0}
    bas, haut = (float(v.grilles.mach[i]) for i in (0, -1))
    machs, fictif = [round(bas + f * (haut - bas), 3) for f in (0.1, 0.5, 0.9)], aero_fictif(aero, ())
    suivi.prevoir([("controle", "Contrôle de la forme standard", mesurer(fictif, lambda: contrat.verifier(fictif, machs, base)))])
    aero.suivi = suivi
    with suivi.phase("controle"):
        controles = contrat.verifier(aero, machs, base, tolerance=tolerance)
    if tolerance != contrat.TOLERANCE:
        avertir("modele", f"contrôle de la forme standard à la tolérance {tolerance:g} (défaut {contrat.TOLERANCE:g})")
    fautes = contrat.fautes(controles)
    regarder = [c for c in controles if c.etat == contrat.A_REGARDER]
    if detail or fautes:
        t = Table(title="Forme standard du modèle", title_justify="left", show_edge=False, header_style="blue")
        for col in ("", "Contrôle", "Relation", "Constat"):
            t.add_column(col)
        marque = {contrat.TENU: "[green]✓[/]", contrat.A_REGARDER: "[yellow]?[/]", contrat.FAUTE: "[red]✗[/]"}
        for c in controles if detail else fautes:
            t.add_row(marque[c.etat], escape(c.nom), escape(c.relation), escape(c.detail))
        console.print(t)
    if not detail:
        # seulement les axes que la trajectoire consomme : pas de lacet en 3DOF
        axes = {"tangage": v.trajectoire.tangage, "lacet": v.trajectoire.lacet}
        positions = [f"{c.nom.split(' (')[0].lower()} {c.detail}" for c in controles if c.detail.startswith("x = ")
                     and all(garde or axe not in c.nom for axe, garde in axes.items())]
        console.print(f"  efforts appliqués en : {' ; '.join(positions)}")
        for c in regarder:
            avertir("modele", f"{c.nom} : {c.detail}")
    console.print(f"{'[red]✗' if fautes else '[green]✓'}[/] forme standard : {len(controles) - len(fautes) - len(regarder)} "
                  f"relation(s) tenue(s), {len(fautes)} faute(s), {len(regarder)} à regarder")
    return not fautes


class _Vide:
    chiffres: tuple[tuple[str, str], ...] = ()


def ecrire_resume(chemin: Path, v: object, aero: Aero, chiffres: list[tuple[str, str]]) -> None:
    lignes = [f"Carte d'identité aérodynamique — {v.nom}",  # type: ignore[attr-defined]
              f"Modèle {aero.source.titre}, Lref = {aero.l_ref:g} m, Sref = {aero.s_ref:.5f} m²",
              f"Trajectoire {v.trajectoire.nom} : {v.trajectoire.coefficients}",  # type: ignore[attr-defined]
              "", "CHIFFRES CLÉS"]
    largeur = max((len(k) for k, _ in chiffres), default=10)
    lignes += [f"  {k:<{largeur}}  {val}" for k, val in chiffres]
    lignes += ["", "AVERTISSEMENTS"]
    avertissements = list(v.avertissements)  # type: ignore[attr-defined]
    lignes += [f"  [{s}] {m}" for s, m in avertissements] or ["  aucun"]
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
