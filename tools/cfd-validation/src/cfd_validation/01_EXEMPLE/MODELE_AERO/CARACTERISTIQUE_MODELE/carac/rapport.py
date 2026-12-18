"""Le rapport PDF, fabriqué ici et non par le navigateur : garde, sommaire, transitions, une vue par page.

Le site compose le rapport et le **décrit** (``80_description.js``) ; ``rendu.py`` retrace chaque vue avec
cfd-plot ; ce module met le tout en pages A4 et écrit le PDF avec Matplotlib. L'impression du navigateur
n'intervient pas : sur certains postes elle rend une feuille blanche.

Deux entrées : ``POST api/rapport`` du site servi, et ``caracteriser.py --rapport RAPPORT.json``, la description
enregistrée depuis un site ouvert comme simple fichier (ni modèle, ni calcul).
"""

from __future__ import annotations

import base64
import io
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from . import rendu as rd

A4 = (8.27, 11.69)
MARGE = 0.62
#: Haut et bas du texte courant (pouces depuis le bas de la page).
HAUT, BAS = A4[1] - 0.95, 0.75
BLEU, BLEU_NUIT, ORANGE, GRIS = "#0072B2", "#0B2742", "#E69F00", "0.42"


class ErreurRapport(ValueError):
    """Une description de rapport inutilisable ; le message va tel quel à l'utilisateur."""


def verifier(description: Any) -> None:
    if not isinstance(description, Mapping) or description.get("version") != 1:
        raise ErreurRapport("description de rapport attendue : le fichier RAPPORT.json enregistré depuis la page « Rapport » du site")
    if not isinstance(description.get("garde"), Mapping) or not isinstance(description.get("sections"), list):
        raise ErreurRapport("description de rapport incomplète : « garde » et « sections » sont attendues")
    if not any(s.get("vues") for s in description["sections"]):
        raise ErreurRapport("le rapport ne contient aucune vue")


class _Document:
    """Des pages A4, gardées en figures jusqu'à ce que le sommaire connaisse leurs numéros."""

    def __init__(self) -> None:
        self.pages: list[tuple[Any, str | None]] = []
        #: les zones cliquables : (rang de la page dans ce document, rectangle en pouces x0, y0, x1, y1, cible)
        self.liens: list[tuple[int, tuple[float, float, float, float], tuple[int, int]]] = []

    def page(self) -> Any:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        fig = Figure(figsize=A4, dpi=100)
        FigureCanvasAgg(fig)
        return fig

    def ecrire(self, fig: Any, pied: str | None = None) -> None:
        self.pages.append((fig, pied))


def _imprimer(pdf: Any, fig: Any, pied: str | None, numero: int) -> None:
    if pied is not None:
        fig.text(MARGE / A4[0], 0.42 / A4[1], rd.texte_mpl(pied), fontsize=7.5, color=GRIS, ha="left", va="center")
        fig.text(1 - MARGE / A4[0], 0.42 / A4[1], str(numero), fontsize=8.5, color=GRIS, ha="right", va="center")
        _trait(fig, 0.60, "0.82", 0.6)
    pdf.savefig(fig, dpi=300, facecolor="white")


def _trait(fig: Any, y: float, couleur: str, epaisseur: float, x0: float = MARGE, x1: float = A4[0] - MARGE) -> None:
    from matplotlib.lines import Line2D

    fig.add_artist(Line2D([x0 / A4[0], x1 / A4[0]], [y / A4[1], y / A4[1]], color=couleur, lw=epaisseur))


def _garde(doc: _Document, d: Mapping[str, Any]) -> None:
    import matplotlib.image as mpimg
    import numpy as np
    from matplotlib.colors import LinearSegmentedColormap

    g = d["garde"]
    fig = doc.page()
    titre = str(g.get("titre") or "Carte d'identité aérodynamique")
    for genre in ("Carte d'identité aérodynamique", "Carte d’identité aérodynamique"):
        if titre.startswith(genre) and ":" in titre[len(genre):][:4]:
            titre = titre[len(genre):].lstrip(chr(0xA0) + " :")
    titre = titre[:1].upper() + titre[1:]
    lignes = rd.replier(titre, 25, A4[0] - 2 * 0.9, gras=True, titre=True)
    sous = rd.replier(str(g.get("sous_titre") or ""), 13, A4[0] - 2 * 0.9, titre=True) if g.get("sous_titre") else []
    bande = 1.75 + 0.45 * len(lignes) + 0.26 * len(sous)
    fond = fig.add_axes((0, 1 - bande / A4[1], 1, bande / A4[1]))
    fond.imshow(np.linspace(0, 1, 256)[None, :], aspect="auto", extent=(0, 1, 0, 1), zorder=0,
                cmap=LinearSegmentedColormap.from_list("garde", [BLEU_NUIT, "#124A78", BLEU]))
    fond.set_axis_off()
    fig.add_axes((0, 1 - (bande + 0.08) / A4[1], 1, 0.08 / A4[1]), facecolor=ORANGE).set(xticks=[], yticks=[])
    for cote in fig.axes[-1].spines.values():
        cote.set_visible(False)
    fig.axes[-1].tick_params(which="both", length=0)
    y = A4[1] - 0.72
    fig.text(0.9 / A4[0], y / A4[1], "CARTE D’IDENTITÉ AÉRODYNAMIQUE", color="#FFD27A", fontsize=10, va="top", fontfamily=rd.POLICE_TITRE)
    y -= 0.48
    for ligne in lignes:
        fig.text(0.9 / A4[0], y / A4[1], ligne, color="white", fontsize=25, fontweight="bold", va="top", fontfamily=rd.POLICE_TITRE)
        y -= 0.45
    for ligne in sous:
        fig.text(0.9 / A4[0], y / A4[1], ligne, color="#D5E3EF", fontsize=13, va="top", fontfamily=rd.POLICE_TITRE)
        y -= 0.26
    y = A4[1] - bande - 0.45
    # la maquette : en isométrie, puis sa mise en plan cotée (profil, face, dessus) — moins haute si les deux y sont
    for cle, hauteur_max, largeur_max in (("isometrie", 2.5 if d.get("plans") else 3.6, A4[0] - 1.4),
                                          ("plans", 3.6, A4[0] - 1.8)):
        if not d.get(cle):
            continue
        image = mpimg.imread(io.BytesIO(base64.b64decode(str(d[cle]).split(",", 1)[1])), format="png")
        rapport = image.shape[0] / image.shape[1]
        w = min(largeur_max, hauteur_max / rapport)
        ax = fig.add_axes(((A4[0] - w) / 2 / A4[0], (y - w * rapport) / A4[1], w / A4[0], w * rapport / A4[1]))
        ax.imshow(image, interpolation="antialiased")
        ax.set_axis_off()
        y -= w * rapport + 0.3
    for nom, cle in (("Auteur", "auteur"), ("Référence", "reference"), ("Date", "date"), ("Modèle", "modele")):
        if not g.get(cle):
            continue
        fig.text(0.9 / A4[0], y / A4[1], nom, fontsize=10, color="#124A78", fontweight="bold", va="top", fontfamily=rd.POLICE_TITRE)
        for ligne in rd.replier(str(g[cle]), 10, A4[0] - 2.1 - 0.9):
            fig.text(2.1 / A4[0], y / A4[1], ligne, fontsize=10, color="0.1", va="top")
            y -= 0.22
    if g.get("resume"):
        y -= 0.25
        p = rd.Planche(fig, 0.9, A4[0] - 1.8, y)
        p.texte("Résumé", 12, couleur="#124A78", gras=True)
        # ce qui ne tient pas sur la garde est dit, jamais coupé sans le dire
        repliees = rd.replier(str(g["resume"]), 10, p.largeur)
        place = int((p.y - 0.95) / (1.32 * 10 / 72))
        suite = repliees[place:]
        for ligne in repliees[:place]:
            fig.text(p.x / A4[0], p.y / A4[1], ligne, fontsize=10, color="0.12", va="top")
            p.y -= 1.32 * 10 / 72
        fig.text(0.9 / A4[0], 0.5 / A4[1], rd.texte_mpl(g.get("generateur") or ""), fontsize=8, color=GRIS)
        doc.ecrire(fig)
        while suite:
            fig, p = _page_suite(doc, "Résumé (suite)")
            place = int((p.y - BAS) / (1.32 * 10 / 72))
            for ligne in suite[:place]:
                fig.text(p.x / A4[0], p.y / A4[1], ligne, fontsize=10, color="0.12", va="top")
                p.y -= 1.32 * 10 / 72
            suite = suite[place:]
            doc.ecrire(fig, "")
        return
    fig.text(0.9 / A4[0], 0.5 / A4[1], rd.texte_mpl(g.get("generateur") or ""), fontsize=8, color=GRIS)
    doc.ecrire(fig)


def _page_suite(doc: _Document, entete: str) -> tuple[Any, rd.Planche]:
    fig = doc.page()
    fig.text(MARGE / A4[0], (A4[1] - 0.55) / A4[1], rd.texte_mpl(entete), fontsize=8.5, color=GRIS, va="center", fontfamily=rd.POLICE_TITRE)
    _trait(fig, A4[1] - 0.70, "0.82", 0.6)
    return fig, rd.Planche(fig, MARGE, A4[0] - 2 * MARGE, HAUT)


def _sommaire(doc: _Document, sections: Sequence[Mapping[str, Any]], pages: Mapping[tuple[int, int], int]) -> None:
    """Le sommaire ; ``pages`` : le numéro de chaque section ``(i, 0)`` et de chaque vue ``(i, j)``."""
    lignes: list[tuple[bool, str, int, tuple[int, int]]] = []
    for i, s in enumerate(sections, 1):
        lignes.append((True, f"{i}. {s['titre']}", pages.get((i, 0), 0), (i, 0)))
        lignes += [(False, f"{i}.{j} {v['nom']}", pages.get((i, j), 0), (i, j)) for j, v in enumerate(s["vues"], 1)]
    n, reste = 0, lignes
    while reste or n == 0:
        n += 1
        fig, p = _page_suite(doc, "Sommaire")
        p.texte("Sommaire" if n == 1 else "Sommaire (suite)", 17, gras=True, apres=0.12)
        while reste:
            section, texte, page, cible = reste[0]
            taille = 10.5 if section else 9.5
            repliees = rd.replier(texte, taille, p.largeur - 0.7 - (0 if section else 0.28), gras=section)
            h = 1.35 * taille / 72 * len(repliees) + (0.12 if section else 0.03)
            if p.y - h < BAS:
                break
            p.y -= 0.12 if section else 0.03
            haut = p.y + 0.02
            fig.text(1 - MARGE / A4[0], p.y / A4[1], str(page), fontsize=taille, ha="right", va="top", color="0.1")
            for ligne in repliees:
                fig.text((MARGE + (0 if section else 0.28)) / A4[0], p.y / A4[1], ligne, fontsize=taille, va="top",
                         fontweight="bold" if section else "normal", color="0.1" if section else "0.3")
                p.y -= 1.35 * taille / 72
            # la ligne entière, numéro de page compris, mène à sa page (le rang : la page en cours de composition)
            doc.liens.append((len(doc.pages), (MARGE, p.y, A4[0] - MARGE, haut), cible))
            reste = reste[1:]
        doc.ecrire(fig, "")


def _transition(doc: _Document, i: int, section: Mapping[str, Any], pied: str) -> None:
    fig = doc.page()
    p = rd.Planche(fig, 1.0, A4[0] - 2.0, 7.9)
    fig.text(1.0 / A4[0], 8.0 / A4[1], str(i), fontsize=54, color="0.65", va="bottom", fontfamily=rd.POLICE_TITRE)
    p.texte(str(section["titre"]), 24, couleur=BLEU_NUIT, gras=True, apres=0.05)
    _trait(fig, p.y, ORANGE, 2.0, 1.0, A4[0] - 1.0)
    p.y -= 0.2
    if section.get("legende"):
        p.texte(str(section["legende"]), 11, couleur="0.35", titre=False, apres=0.2)
    noms = [str(v["nom"]) for v in section["vues"]]
    for k, nom in enumerate(noms):
        if p.y < BAS + 0.5:
            p.texte(f"… et {len(noms) - k} autres", 10, couleur="0.35", titre=False)
            break
        p.texte(f"{i}.{k + 1}  {nom}", 10, couleur="0.35", titre=False, apres=0.04)
    doc.ecrire(fig, pied)


def _vue(doc: _Document, repere: str, section: str, vue: Mapping[str, Any], silhouette: Any, pied: str) -> None:
    """Une vue sur sa page, et les suivantes si elle déborde ; puis son commentaire et ses épingles."""
    entete = f"{repere} · {section}"
    fig, p = _page_suite(doc, entete)
    p.texte(str(vue.get("titre") or vue["nom"]), 14, gras=True, apres=0.02)
    if vue.get("sous"):
        p.texte(str(vue["sous"]), 9.5, couleur="0.42", apres=0.08)

    def tourner() -> None:
        nonlocal fig, p
        doc.ecrire(fig, pied)
        fig, p = _page_suite(doc, f"{entete} (suite)")

    blocs = [avec_image(b, silhouette) for b in blocs_et_pied(vue)]
    for k, b in enumerate(blocs):
        if b["genre"] == "texte":
            taille, gras = {"titre": (11.5, True), "sous-titre": (10, True), "note": (8, False), "pied": (7, False)}.get(b.get("style", ""), (9, False))
            h = 1.32 * taille / 72 * len(rd.replier(b["texte"], taille, p.largeur, gras=gras, titre=gras))
            # un titre ne reste pas seul en bas de page
            if p.y - h - (0.9 if gras and k + 1 < len(blocs) else 0.0) < BAS:
                tourner()
            p.y -= 0.08 if gras else 0.0
            p.texte(b["texte"], taille, gras=gras, titre=gras, couleur="0.42" if b.get("style") in ("note", "pied") else "0.1", apres=0.01 if b.get("style") == "pied" else 0.05)
        elif b["genre"] == "tableau":
            debut = 0
            while debut < len(b["lignes"]):
                suite = p.tableau(b, p.y - BAS, debut)
                if suite < len(b["lignes"]):
                    if suite == debut and p.y > HAUT - 0.3:
                        raise ErreurRapport(f"{vue['nom']} : une ligne de tableau plus haute que la page")
                    tourner()
                debut = suite
        else:
            for morceau in decouper(p, b):
                if p.y - rd.hauteur(p, morceau) < BAS and p.y < HAUT - 1.2:
                    tourner()
                rd.poser(p, morceau, p.y - BAS)
    epingles, commentaire = vue.get("epingles") or [], str(vue.get("commentaire") or "").strip()
    if commentaire or epingles:
        lignes = rd.replier(commentaire, 9.5, p.largeur - 0.3) if commentaire else []
        for e in epingles:
            lignes += rd.replier(f"{e['n']}. {e.get('texte') or '(sans texte)'}", 9.5, p.largeur - 0.3)
        pas = 1.35 * 9.5 / 72
        while lignes:
            place = int((p.y - 0.2 - BAS) / pas)
            if place < min(3, len(lignes)):
                tourner()
                continue
            _commentaire(fig, p, lignes[:place], pas)
            lignes = lignes[place:]
            if lignes:
                tourner()
    doc.ecrire(fig, pied)


def _commentaire(fig: Any, p: rd.Planche, lignes: Sequence[str], pas: float) -> None:
    from matplotlib.patches import Rectangle

    p.y -= 0.06
    h = len(lignes) * pas + 0.16
    for x, w, couleur in ((p.x, p.largeur, "#FFFBEA"), (p.x, 0.045, "#E0B100")):
        fig.add_artist(Rectangle((x / A4[0], (p.y - h) / A4[1]), w / A4[0], h / A4[1], facecolor=couleur, edgecolor="none", zorder=-1))
    y = p.y - 0.08
    for ligne in lignes:
        fig.text((p.x + 0.17) / A4[0], y / A4[1], ligne, fontsize=9.5, va="top", color="0.1")
        y -= pas
    p.y -= h + 0.08


def avec_image(b: Mapping[str, Any], silhouette: Any) -> Mapping[str, Any]:
    """L'image de l'engin n'est jointe qu'une fois à la description : remise dans le bloc qui la montre."""
    return {**b, "image": silhouette["image"]} if b["genre"] == "silhouette" and silhouette else b


def decouper(p: rd.Planche, b: Mapping[str, Any], place: float = HAUT - BAS - 0.6) -> list[Mapping[str, Any]]:
    """Une mosaïque plus haute que ``place`` (pouces), en morceaux de rangées entières."""
    panneaux = b["panneaux"] if b["genre"] == "mosaique" else []
    if len(panneaux) < 2 or rd.hauteur(p, b) <= place:
        return [b]
    colonnes = rd.colonnes_de(panneaux, p.largeur)
    n = colonnes
    while n + colonnes < len(panneaux) and rd.hauteur(p, {**b, "panneaux": panneaux[:n + colonnes]}) <= place:
        n += colonnes
    return [{**b, "panneaux": panneaux[k:k + n], "colonnes": colonnes} for k in range(0, len(panneaux), n)]


def blocs_et_pied(vue: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Les blocs d'une vue, son pied (CDG, entrées constantes) inséré sous le dernier graphique."""
    blocs = list(vue["blocs"])
    rangs = [k for k, b in enumerate(blocs) if b["genre"] not in ("texte", "tableau")]
    if rangs and vue.get("pied"):
        blocs[rangs[-1] + 1:rangs[-1] + 1] = [{"genre": "texte", "style": "pied", "texte": x} for x in vue["pied"]]
    return blocs


def _naviguer(chemin: Path, sections: Sequence[Mapping[str, Any]], pages: Mapping[tuple[int, int], int], sommaire: int,
              liens: Sequence[tuple[int, tuple[float, float, float, float], tuple[int, int]]]) -> None:
    """Le volet de navigation (garde, sommaire, sections et leurs vues) et le sommaire cliquable.

    ``pages`` : le numéro de page de chaque section ``(i, 0)`` et de chaque vue ``(i, j)`` ; ``liens`` : ceux du
    sommaire, rangés dans le document de garde, qui ouvre le PDF (son rang de page est donc le numéro de page).
    """
    import warnings

    from . import navigation_pdf as nav

    signets = [nav.Signet("Page de garde", 1), nav.Signet("Sommaire", sommaire)]
    signets += [nav.Signet(f"{i}. {rd.texte_nu(str(s['titre']))}", pages[i, 0],
                           tuple(nav.Signet(f"{i}.{j} {rd.texte_nu(str(v['nom']))}", pages[i, j])
                                 for j, v in enumerate(s["vues"], 1)))
                for i, s in enumerate(sections, 1)]
    pt = 72.0  # pouces → points PDF
    cliquables = [nav.Lien(rang + 1, (x0 * pt, y0 * pt, x1 * pt, y1 * pt), pages[cible]) for rang, (x0, y0, x1, y1), cible in liens]
    try:
        nav.ajouter(chemin, signets, cliquables)
    except nav.ErreurNavigation as e:  # le PDF reste juste, sans volet ni liens : le dire plutôt que d'échouer
        warnings.warn(f"rapport PDF sans navigation : {e}", stacklevel=2)


def ecrire(description: Any, chemin: Path, dire: Callable[[int, int, str], None] = lambda *_: None) -> int:
    """Écrit le PDF d'une description, d'un seul tenant (jamais un fichier à moitié écrit) ; rend le nombre de pages.

    ``dire(rang, total, nom)`` est appelé avant chaque vue.
    """
    from matplotlib.backends.backend_pdf import PdfPages

    verifier(description)
    sections = [s for s in description["sections"] if s.get("vues")]
    total = sum(len(s["vues"]) for s in sections)
    titre = str(description["garde"].get("titre") or "")
    pied = rd.texte_nu(titre)
    silhouette = description.get("silhouette")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_name(f".{chemin.name}.{os.getpid()}.tmp")
    metas = {"Title": rd.texte_nu(titre), "Author": str(description["garde"].get("auteur") or ""), "Creator": "cfd-validation"}
    try:
        with rd.style():
            corps, garde, places, n = _Document(), _Document(), {}, 0
            for i, s in enumerate(sections, 1):
                places[i, 0] = len(corps.pages) + 1
                _transition(corps, i, s, pied)
                for j, vue in enumerate(s["vues"], 1):
                    n += 1
                    dire(n, total, str(vue["nom"]))
                    places[i, j] = len(corps.pages) + 1
                    _vue(corps, f"{i}.{j}", str(s["titre"]), vue, silhouette, pied)
            _garde(garde, description)
            # le sommaire prend autant de pages quels que soient les numéros : on le compose une fois pour les compter
            blanc = _Document()
            _sommaire(blanc, sections, places)
            avant = len(garde.pages) + len(blanc.pages)
            _sommaire(garde, sections, {k: v + avant for k, v in places.items()})
            pages = garde.pages + corps.pages
            with PdfPages(str(provisoire), metadata=metas) as pdf:
                for numero, (fig, pied_de_page) in enumerate(pages, 1):
                    _imprimer(pdf, fig, pied_de_page, numero)
            debut_sommaire = len(garde.pages) - len(blanc.pages) + 1
            _naviguer(provisoire, sections, {k: v + avant for k, v in places.items()}, debut_sommaire, garde.liens)
        os.replace(provisoire, chemin)
    finally:
        provisoire.unlink(missing_ok=True)
    return len(pages)
