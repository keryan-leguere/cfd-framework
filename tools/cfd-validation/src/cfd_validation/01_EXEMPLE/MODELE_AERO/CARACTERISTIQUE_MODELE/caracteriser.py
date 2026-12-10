"""Carte d'identité aérodynamique de la fusée : toutes les figures d'une validation fonctionnelle.

    python caracteriser.py                        # vehicule.yaml, toutes les sections → SORTIE/
    python caracteriser.py --rapide               # grilles clairsemées (essai, ~1 min)
    python caracteriser.py --site-seul            # le site HTML seul, sans figures (quelques secondes)
    python caracteriser.py --sections B D F       # quelques sections seulement
    python caracteriser.py --vehicule autre.yaml --sortie /tmp/carte --jobs 4

Le modèle est appelé **de l'extérieur**, par sa surcouche standard ``calcul_aero``
(PYTHON/2_SURCOUCHE/modele_aero.py) : Mach, altitude, α, β, braquages, propulsion, vitesses
angulaires, CDG. Aucun script de VALIDATION/ n'est utilisé — ceux-là vérifient le
code ; celui-ci regarde ce que le code dit de la fusée.

Les données hors aéro (masses, CDG, inerties, butées, propulsion, CAO) sont dans
``vehicule.yaml``. Ce qui y manque est annoncé en avertissement, et le script va au bout
sans les figures qui en dépendent.

Sections (dossiers de SORTIE/, pages du rapport) :

    A  identité          carte d'identité, domaine du modèle
    B  polaires          CA, CN, Cm, Cz, Cx, finesse en α ; CY, Cn, Cl en β ; CA0(M) ; cartes M × α
    C  gouvernes         tangage : Cm, CN, ΔCm en δm ; lacet : Cn, CY, Cm en δn ; polaires en α par δm ; carte ΔCm(M, δm)
    D  stabilité         CNα, Cmα, foyer, marges, centre de poussée (silhouette en encart), diagramme
    E  équilibrage       δm_eq, α_eq, CN_eq, Cz_eq, Cx_eq, finesse_eq, nz_eq, polaire équilibrée, gains
    F  manœuvrabilité    cartes nz_eq max (M × Z), limites, vol en palier
    G  dynamique         oscillations d'incidence et de lacet, roulis, lieu des pôles
    H  performances      traînée, excès de poussée, finesse max, Breguet, planée
    I  dispersions       polaires dispersées (i_disp = 1)

Sorties : ``SORTIE/CARTE_IDENTITE.html`` (le site : tout explorer dans un navigateur, un seul
fichier, sans réseau), ``SORTIE/<section>/…`` (SVG + PNG), ``SORTIE/CARTE_IDENTITE.pdf`` (toutes les
figures, sommaire cliquable), ``SORTIE/RESUME.txt`` (chiffres clés, avertissements).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import warnings
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

from carac import silhouette as sh  # noqa: E402
from carac.aero import Aero, charger_modele  # noqa: E402
from carac.figures import SECTIONS, Atelier  # noqa: E402
from carac.site import ecrire_site  # noqa: E402
from carac.vehicule import ErreurVehicule, lire_vehicule  # noqa: E402
from rich.console import Console  # noqa: E402
from rich.panel import Panel  # noqa: E402
from rich.table import Table  # noqa: E402

console = Console(highlight=False)

#: Ordre de calcul : l'identité (A) en dernier, elle reprend les chiffres des autres.
ORDRE = ("B", "C", "D", "E", "F", "G", "H", "I", "A")
METHODES = {"A": "identite", "B": "polaires", "C": "gouvernes", "D": "stabilite", "E": "equilibrage",
            "F": "manoeuvrabilite", "G": "dynamique", "H": "performances", "I": "dispersions"}


def analyseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="caracteriser.py", description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--vehicule", type=Path, default=ICI / "vehicule.yaml", help="données hors aéro (YAML)")
    p.add_argument("--sortie", type=Path, default=ICI / "SORTIE", help="dossier des figures (défaut : SORTIE/)")
    p.add_argument("--sections", nargs="+", metavar="X", choices=list(METHODES), default=list(METHODES),
                   help="sections à produire, parmi A … I (défaut : toutes)")
    p.add_argument("--rapide", action="store_true", help="grilles clairsemées : un essai en une minute")
    p.add_argument("--jobs", type=int, default=-1, help="processus de tracé (−1 : tous les cœurs)")
    p.add_argument("--formats", nargs="+", default=["svg", "png"], help="formats des figures (PNG toujours)")
    p.add_argument("--sans-cao", action="store_true", help="ignore la maquette (pas de silhouette)")
    p.add_argument("--sans-rapport", action="store_true", help="pas de PDF")
    p.add_argument("--site-seul", action="store_true",
                   help="calcule tout, mais n'écrit que le site (CARTE_IDENTITE.html) et RESUME.txt : ni figures ni PDF")
    p.add_argument("--sans-site", action="store_true", help="pas de site")
    return p


def main(argv: list[str] | None = None) -> int:
    args = analyseur().parse_args(argv)
    debut = time.time()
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
        v.avertissements.ajouter(section, message)
        console.print(f"  [yellow]⚠ {section} : {message}[/]")

    console.print(Panel.fit(f"Carte d'identité aérodynamique — [cyan]{v.nom}[/]\n"
                            f"[dim]{args.vehicule}  →  {args.sortie}"
                            f"{'  (mode rapide)' if args.rapide else ''}[/]", border_style="blue"))
    for section, message in v.avertissements:
        console.print(f"  [yellow]⚠ {section} : {message}[/]")

    modele = charger_modele()
    aero = Aero(modele, v.nez_modele_mm or 0.0)
    console.print(f"Modèle [cyan]{modele.elementaire.NOM} {modele.elementaire.VERSION}[/] ({modele.elementaire.bibliotheque.__name__}), "
                  f"Lref = {aero.l_ref:g} m, Sref = {aero.s_ref:.5f} m², moments des tables en x = {aero.x_ref:g} m depuis le nez")
    ecart = aero.depend_de_l_altitude(v.grilles.mach, v.grilles.altitudes)
    if ecart > 0.0:
        avertir("modele", f"les coefficients dépendent de l'altitude (écart {ecart:.2e}) : les cartes M × Z "
                          "calculent l'équilibre au sol et ne passent à l'altitude que par q")

    silhouette = sh.charger(v.cao, avertir)
    if silhouette is not None:
        console.print(f"CAO [cyan]{silhouette.fichier}[/] : {silhouette.longueur:.3f} m, "
                      f"Ø {silhouette.diametre:.3f} m, {len(silhouette.triangles)} facettes")

    args.sortie.mkdir(parents=True, exist_ok=True)
    atelier = Atelier(v, aero, silhouette, args.sortie, formats=tuple(args.formats), n_jobs=args.jobs,
                      avertir=avertir, figures=not args.site_seul)
    titres = {d[0]: (d[0], d[1], d[2]) for d in SECTIONS}
    lettre_vers = {d[0][0]: d[0] for d in SECTIONS}
    tableau = Table(title="Figures", title_justify="left", show_edge=False, header_style="blue")
    for col in ("Section", "Fichiers", "Pages", "Durée"):
        tableau.add_column(col, justify="right" if col != "Section" else "left")
    for lettre in ORDRE:
        if lettre not in args.sections:
            continue
        dossier = lettre_vers[lettre]
        t0 = time.time()
        with console.status(f"{lettre}. {titres[dossier][1]} …"), warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*tight_layout.*")
            bilan = getattr(atelier, METHODES[lettre])()
        duree = time.time() - t0
        console.print(f"[green]✓[/] {lettre}. {titres[dossier][1]} : {len(bilan.fichiers)} fichier(s) en {duree:.0f} s")
        tableau.add_row(f"{lettre}. {titres[dossier][1]}", str(len(bilan.fichiers)), str(len(bilan.pages)),
                        f"{duree:.0f} s")
    console.print(tableau)

    chiffres = [(k, val) for d in SECTIONS for k, val in atelier.bilans.get(d[0], _Vide()).chiffres]
    if chiffres:
        t = Table(title="Chiffres clés", title_justify="left", show_edge=False, show_header=False)
        t.add_column(style="dim")
        t.add_column()
        for k, val in chiffres:
            t.add_row(k, val)
        console.print(t)
    ecrire_resume(args.sortie / "RESUME.txt", v, aero, chiffres)
    if not args.sans_site:
        site = ecrire_site(atelier, args.sortie / "CARTE_IDENTITE.html", SECTIONS)
        console.print(f"[green]✓[/] site {site} ({site.stat().st_size / 1e6:.1f} Mo, à ouvrir dans un navigateur)")
    if not (args.sans_rapport or args.site_seul):
        rapport(atelier, args.sortie / "CARTE_IDENTITE.pdf", titres)
    n = sum(1 for _ in v.avertissements)
    console.print(f"\n{sum(len(b.fichiers) for b in atelier.bilans.values())} fichiers, {aero.appels} appels du "
                  f"modèle, {time.time() - debut:.0f} s · "
                  + (f"[yellow]{n} avertissement(s), repris dans RESUME.txt[/]" if n else "[green]aucun avertissement[/]"))
    return 0


class _Vide:
    chiffres: tuple[tuple[str, str], ...] = ()


def ecrire_resume(chemin: Path, v: object, aero: Aero, chiffres: list[tuple[str, str]]) -> None:
    lignes = [f"Carte d'identité aérodynamique — {v.nom}",  # type: ignore[attr-defined]
              f"Modèle {aero.modele.elementaire.NOM} {aero.modele.elementaire.VERSION}, Lref = {aero.l_ref:g} m, Sref = {aero.s_ref:.5f} m²",
              "", "CHIFFRES CLÉS"]
    largeur = max((len(k) for k, _ in chiffres), default=10)
    lignes += [f"  {k:<{largeur}}  {val}" for k, val in chiffres]
    lignes += ["", "AVERTISSEMENTS"]
    avertissements = list(v.avertissements)  # type: ignore[attr-defined]
    lignes += [f"  [{s}] {m}" for s, m in avertissements] or ["  aucun"]
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def rapport(atelier: Atelier, chemin: Path, titres: dict[str, tuple[str, str, str]]) -> None:
    import tempfile

    from cfd_plot.pdf.assemble import ReportSection, pdf_report

    with tempfile.TemporaryDirectory() as tmp, console.status("Rapport PDF …"):
        sections = []
        for dossier, titre, legende in SECTIONS:
            bilan = atelier.bilans.get(dossier)
            if bilan and bilan.pages:
                pages = [str(_reduire(p, Path(tmp) / dossier / f"{i:03d}.png")) for i, p in enumerate(bilan.pages)]
                sections.append(ReportSection(titre, pages, caption=legende))
        if not sections:
            return
        pdf_report(sections, chemin, title=f"Carte d'identité aérodynamique — {atelier.v.nom}",
                   subtitle=f"Modèle {atelier.aero.modele.elementaire.NOM} {atelier.aero.modele.elementaire.VERSION}",
                   divider_depth=1)
    console.print(f"[green]✓[/] rapport {chemin} ({sum(len(s.items) for s in sections)} figures)")


#: Largeur des images du rapport (px) : ~160 dpi sur une page A4 paysage, assez pour lire et
#: zoomer ; les PNG à 300 dpi des figures restent intacts dans SORTIE/
LARGEUR_RAPPORT = 1800


def _reduire(source: Path, cible: Path) -> Path:
    """Une copie de ``source`` au plus ``LARGEUR_RAPPORT`` px de large, pour le PDF ; la figure reste intacte."""
    from PIL import Image

    with Image.open(source) as image:
        if image.width <= LARGEUR_RAPPORT:
            return source
        hauteur = round(image.height * LARGEUR_RAPPORT / image.width)
        cible.parent.mkdir(parents=True, exist_ok=True)
        image.convert("RGB").resize((LARGEUR_RAPPORT, hauteur), Image.Resampling.LANCZOS).save(cible, optimize=True)
    return cible


if __name__ == "__main__":
    sys.exit(main())
