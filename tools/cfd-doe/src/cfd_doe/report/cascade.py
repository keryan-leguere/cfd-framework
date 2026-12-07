"""La cascade en classeur (``CASCADE.xlsx``) et en figure, prêts pour un rapport.

Classeur :

* **Comparaison des cas** — une ligne par étape, une colonne de calculs par cas : ce qu'on
  colle dans le corps du rapport ;
* une feuille **Cascade <cas>** par cas — étape, hypothèse, calculs (et leur répartition par
  rôle pour les méthodes de remplissage), division par rapport à l'étape précédente et au
  pavé global, part du pavé, précision de la table, coût en équivalents configuration
  complète ; puis les variantes de comparaison ;
* **Notes** — les définitions (calcul, contrôle, test, précision, équivalent) et les sources.

Les nombres sont des nombres (formats Excel, pas du texte) : le relecteur peut recalculer.
Demande openpyxl (extra ``[revue]``). La figure passe par cfd-plot, comme les autres.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from cfd_doe.engine.cascade import DOMAINE, REMPLISSAGE, Cascade, Etape
from cfd_doe.report.revue import RevueIndisponible, _classeur

__all__ = ["RevueIndisponible", "ecrire_classeur_cascade", "figure_cascade"]

_ENTETE = "1F3B57"
_GROUPE = "DCE6F0"
_RETENU = "E2F0D9"
_FORMAT_ENTIER = "#,##0"
_FORMAT_FACTEUR = '[<10]"÷ "0.0;"÷ "#,##0'
_FORMAT_PART = "0.000%"
_FORMAT_VARIATION = "+0.0%;\u22120.0%;0.0%"

_COLONNES = (
    ("N°", 6),
    ("Étape", 34),
    ("Hypothèse (ce qui est retiré, ou comment on remplit)", 62),
    ("Calculs", 13),
    ("dont calcul", 12),
    ("dont contrôle", 12),
    ("dont test", 11),
    ("Variation / étape précédente", 14),
    ("÷ pavé global", 14),
    ("% du pavé global", 14),
    ("Précision de la table", 18),
    ("Équiv. config. complète", 14),
    ("Remarque", 60),
)

NOTES = (
    ("Calculs", "Nombre de calculs CFD à lancer (un point de vol × un jeu de paramètres)."),
    ("dont calcul", "Calculs qui construisent la table (ou le métamodèle)."),
    (
        "dont contrôle",
        "Calculs d'un plan par somme (décomposition) où plusieurs effets sont actifs à la "
        "fois : on y compare le calcul à la somme reconstruite (erreur d'additivité).",
    ),
    (
        "dont test",
        "Calculs non utilisés pour ajuster un métamodèle : la seule mesure honnête de son "
        "erreur (optimiste : les points de test évitent les bords).",
    ),
    (
        "Précision de la table",
        "exacte : chaque nœud est un calcul ou son image ; si additive : exacte si les effets "
        "s'ajoutent (vérifié aux contrôles) ; approchée : prédiction d'un métamodèle (vérifiée "
        "aux tests).",
    ),
    (
        "Équiv. config. complète",
        "Coût de maillage : un nœud sur un plan de symétrie se calcule sur un demi-maillage "
        "(compte ½), sur un axe sur un secteur 1/k (compte 1/k).",
    ),
    (
        "Variation / étape précédente",
        "Calculs de l'étape rapportés à ceux de l'étape précédente, moins 1 : −99 % = cent fois "
        "moins. Positive pour la marge, qui ajoute des nœuds. Pour une méthode de remplissage, "
        "l'étape précédente est le masque (le factoriel « tout calculer » qu'elle remplace).",
    ),
    (
        "Paramètres croisés",
        "Les paramètres qui ne sont pas dans les trajectoires (NPR…) ne sont connus que par "
        "leurs bornes : chaque point de vol est calculé à chacun de leurs niveaux (loi "
        "uniforme, aucune réduction). Tous les comptes les incluent.",
    ),
)


def _style_entete(cellule: Any) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill

    cellule.font = Font(bold=True, color="FFFFFF")
    cellule.fill = PatternFill("solid", fgColor=_ENTETE)
    cellule.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")


def _bordure() -> Any:
    from openpyxl.styles import Border, Side

    fin = Side(style="thin", color="B7C4D1")
    return Border(left=fin, right=fin, top=fin, bottom=fin)


def _titre(feuille: Any, titre: str, sous_titre: str, largeur: int) -> None:
    from openpyxl.styles import Alignment, Font

    feuille.append([titre])
    feuille.cell(row=feuille.max_row, column=1).font = Font(bold=True, size=13, color=_ENTETE)
    if sous_titre:
        feuille.append([sous_titre])
        c = feuille.cell(row=feuille.max_row, column=1)
        c.font = Font(italic=True, color="555555")
        c.alignment = Alignment(wrap_text=False)
    feuille.append([])
    del largeur


def _ligne_groupe(feuille: Any, texte: str, n: int) -> None:
    from openpyxl.styles import Font, PatternFill

    feuille.append([texte])
    ligne = feuille.max_row
    for k in range(1, n + 1):
        c = feuille.cell(row=ligne, column=k)
        c.fill = PatternFill("solid", fgColor=_GROUPE)
        c.border = _bordure()
    feuille.cell(row=ligne, column=1).font = Font(bold=True, color=_ENTETE)


def _ecrire_etape(feuille: Any, cascade: Cascade, e: Etape) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill

    precedente = cascade.precedente(e)
    pave = cascade.pave
    feuille.append(
        [
            e.numero,
            e.etape + (" — retenu" if e.retenu else ""),
            e.hypothese,
            e.calculs,
            e.calcul,
            e.controle,
            e.test,
            e.calculs / precedente.calculs - 1
            if precedente is not None and precedente.calculs
            else None,
            pave / e.calculs if pave and e.calculs else None,
            e.calculs / pave if pave else None,
            e.precision,
            e.equivalents,
            _remarque(e),
        ]
    )
    ligne = feuille.max_row
    formats = {
        4: _FORMAT_ENTIER,
        5: _FORMAT_ENTIER,
        6: _FORMAT_ENTIER,
        7: _FORMAT_ENTIER,
        8: _FORMAT_VARIATION,
        9: _FORMAT_FACTEUR,
        10: _FORMAT_PART,
        12: _FORMAT_ENTIER,
    }
    for k in range(1, len(_COLONNES) + 1):
        c = feuille.cell(row=ligne, column=k)
        c.border = _bordure()
        c.alignment = Alignment(wrap_text=k in (2, 3, 13), vertical="top")
        if k in formats:
            c.number_format = formats[k]
        if e.retenu:
            c.fill = PatternFill("solid", fgColor=_RETENU)
            c.font = Font(bold=True)


def _remarque(e: Etape) -> str:
    morceaux = []
    if e.basse_fidelite is not None and e.haute_fidelite is not None:
        morceaux.append(
            f"{e.basse_fidelite} en basse fidélité, {e.haute_fidelite} en haute fidélité"
        )
    if e.note:
        morceaux.append(e.note)
    return " ; ".join(morceaux)


def _feuille_cascade(classeur: Any, cascade: Cascade) -> None:
    from openpyxl.utils import get_column_letter

    f = classeur.create_sheet(_nom_feuille(f"Cascade {cascade.nom}"))
    _titre(
        f,
        f"Du pavé global au plan de calculs — {cascade.nom}",
        cascade.description,
        len(_COLONNES),
    )
    f.append([nom for nom, _ in _COLONNES])
    entete = f.max_row
    for k, (_, largeur) in enumerate(_COLONNES, start=1):
        _style_entete(f.cell(row=entete, column=k))
        f.column_dimensions[get_column_letter(k)].width = largeur
    f.row_dimensions[entete].height = 44
    f.freeze_panes = f"C{entete + 1}"
    _ligne_groupe(f, "Réduction du domaine (chaque étape part de la précédente)", len(_COLONNES))
    for e in cascade.chaine:
        _ecrire_etape(f, cascade, e)
    if cascade.remplissages:
        _ligne_groupe(
            f,
            "Méthodes de remplissage dans le masque (partie 2) — chacune remplace le masque",
            len(_COLONNES),
        )
        for e in cascade.remplissages:
            _ecrire_etape(f, cascade, e)
    if cascade.variantes:
        _ligne_groupe(
            f, "Variantes (autres descriptions du domaine, pour comparaison)", len(_COLONNES)
        )
        for e in cascade.variantes:
            _ecrire_etape(f, cascade, e)
    _mise_en_page(f, entete)


def _mise_en_page(f: Any, entete: int) -> None:
    """Impression : paysage, toute la largeur sur une page, ligne d'en-tête répétée."""
    from openpyxl.worksheet.properties import PageSetupProperties

    f.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    f.page_setup.orientation = "landscape"
    f.page_setup.fitToWidth = 1
    f.page_setup.fitToHeight = 0
    f.print_title_rows = f"{entete}:{entete}"


def _trouver(cascade: Cascade, cle: str) -> Etape | None:
    """L'étape du cas qui porte cette clé (``None`` : absente de ce cas)."""
    return next((x for x in cascade.chaine + cascade.remplissages if _cle(x) == cle), None)


def _cle(e: Etape) -> str:
    """Ce qui identifie une étape d'un cas à l'autre (le numéro des méthodes peut changer)."""
    return e.etape if e.groupe == REMPLISSAGE else e.numero


def _feuille_comparaison(classeur: Any, cascades: Mapping[str, Cascade]) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    f = classeur.active
    f.title = "Comparaison des cas"
    _titre(
        f,
        "Nombre de calculs CFD, du pavé global au plan de calculs",
        "Une colonne par cas d'engin ; « ÷ pavé » : facteur de réduction depuis le factoriel "
        "complet sans symétrie. Détail et hypothèses : une feuille par cas.",
        3 + 2 * len(cascades),
    )
    entete = ["N°", "Étape", "Groupe"]
    for nom in cascades:
        entete += [f"{nom} — calculs", f"{nom} — ÷ pavé"]
    f.append(entete)
    ligne_entete = f.max_row
    for k in range(1, len(entete) + 1):
        _style_entete(f.cell(row=ligne_entete, column=k))
    f.row_dimensions[ligne_entete].height = 32
    ordre: dict[str, Etape] = {}
    for cascade in cascades.values():
        for e in cascade.chaine + cascade.remplissages:
            ordre.setdefault(_cle(e), e)
    groupes = {DOMAINE: "réduction du domaine", REMPLISSAGE: "remplissage du masque"}
    for cle, modele in ordre.items():
        valeurs: list[Any] = [
            modele.numero,
            modele.etape,
            groupes[modele.groupe],
        ]
        retenu = False
        for cascade in cascades.values():
            trouvee = _trouver(cascade, cle)
            if trouvee is None:
                valeurs += [None, None]
                continue
            retenu = retenu or trouvee.retenu
            valeurs += [
                trouvee.calculs,
                cascade.pave / trouvee.calculs if trouvee.calculs else None,
            ]
        f.append(valeurs)
        ligne = f.max_row
        for k in range(1, len(entete) + 1):
            c = f.cell(row=ligne, column=k)
            c.border = _bordure()
            c.alignment = Alignment(wrap_text=k == 2, vertical="top")
            if k > 3:
                c.number_format = _FORMAT_ENTIER if (k - 4) % 2 == 0 else _FORMAT_FACTEUR
            if retenu:
                c.fill = PatternFill("solid", fgColor=_RETENU)
                c.font = Font(bold=True)
    largeurs = [6, 40, 22] + [16, 13] * len(cascades)
    for k, largeur in enumerate(largeurs, start=1):
        f.column_dimensions[get_column_letter(k)].width = largeur
    f.freeze_panes = f"C{ligne_entete + 1}"
    _mise_en_page(f, ligne_entete)
    f.append([])
    f.append(["En vert : le plan retenu (écrit dans doe.csv)."])
    f.cell(row=f.max_row, column=1).font = Font(italic=True, color="555555")


def _feuille_notes(classeur: Any, cascades: Mapping[str, Cascade]) -> None:
    from openpyxl.styles import Alignment, Font

    f = classeur.create_sheet("Notes")
    _titre(f, "Définitions et sources", "", 2)
    f.append(["Terme", "Définition"])
    for k in (1, 2):
        _style_entete(f.cell(row=f.max_row, column=k))
    for terme, texte in NOTES:
        f.append([terme, texte])
        f.cell(row=f.max_row, column=1).font = Font(bold=True)
        f.cell(row=f.max_row, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    f.append([])
    f.append(["Cas", "Sources (relues, rien n'est recalculé)"])
    for k in (1, 2):
        _style_entete(f.cell(row=f.max_row, column=k))
    for nom, cascade in cascades.items():
        f.append([nom, "\n".join(str(s) for s in cascade.sources)])
        f.cell(row=f.max_row, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    f.column_dimensions["A"].width = 26
    f.column_dimensions["B"].width = 110


def _nom_feuille(nom: str) -> str:
    """Un nom de feuille Excel : 31 caractères, sans ``[]:*?/\\``."""
    for interdit in "[]:*?/\\":
        nom = nom.replace(interdit, " ")
    return nom[:31]


def ecrire_classeur_cascade(cascades: Mapping[str, Cascade], chemin: str | Path) -> Path:
    """Écrit ``CASCADE.xlsx`` : comparaison des cas, une cascade par cas, notes."""
    openpyxl = _classeur()
    classeur = openpyxl.Workbook()
    _feuille_comparaison(classeur, cascades)
    for cascade in cascades.values():
        _feuille_cascade(classeur, cascade)
    _feuille_notes(classeur, cascades)
    p = Path(chemin)
    p.parent.mkdir(parents=True, exist_ok=True)
    classeur.save(p)
    return p


# ---------------------------------------------------------------------------
# Figure
# ---------------------------------------------------------------------------


def figure_cascade(
    cascades: Mapping[str, Cascade], chemin: str | Path, formats: Sequence[str] = ("svg", "pdf")
) -> Path:
    """Barres horizontales, échelle logarithmique : une rangée par étape, une couleur par cas.

    Les étapes de domaine en bleu soutenu, les méthodes de remplissage plus claires ; le plan
    retenu cerclé. Lève ``FiguresIndisponibles`` sans cfd-plot.
    """
    import numpy as np

    from cfd_doe.report.figures import PAGE, _enregistrer, _n, _style, _titre

    noms = list(cascades)
    ordre: dict[str, Etape] = {}
    for cascade in cascades.values():
        for etape in cascade.chaine + cascade.remplissages:
            ordre.setdefault(_cle(etape), etape)
    cles = list(ordre)
    couleurs = ("#0072B2", "#D55E00", "#009E73", "#CC79A7")
    with _style() as cp:
        hauteur = 0.24 * len(cles) * max(1, len(noms)) ** 0.5 + 1.2
        fig, ax = cp.new_figure(figsize=(PAGE, hauteur))
        y = np.arange(len(cles))[::-1].astype(float)
        epaisseur = 0.8 / max(1, len(noms))
        for j, nom in enumerate(noms):
            cascade = cascades[nom]
            for i, cle in enumerate(cles):
                e = _trouver(cascade, cle)
                if e is None or e.calculs <= 0:
                    continue
                yy = y[i] + (len(noms) - 1) * epaisseur / 2 - j * epaisseur
                clair = e.groupe == REMPLISSAGE
                ax.barh(
                    yy,
                    e.calculs,
                    height=epaisseur * 0.9,
                    color=couleurs[j % len(couleurs)],
                    alpha=0.55 if clair else 0.95,
                    edgecolor="black" if e.retenu else "none",
                    linewidth=1.0 if e.retenu else 0.0,
                    label=nom if i == 0 else None,
                )
                ax.annotate(
                    _n(e.calculs),
                    (e.calculs, yy),
                    xytext=(2, 0),
                    textcoords="offset points",
                    va="center",
                    fontsize=5.5,
                )
        ax.set_xscale("log")
        ax.tick_params(axis="y", which="minor", left=False, right=False)
        ax.set_yticks(y)
        ax.set_yticklabels(
            [
                (f"{ordre[c].numero}  " if ordre[c].groupe == DOMAINE else "")
                + ordre[c].etape.replace(" (haute fidélité)", "")
                for c in cles
            ],
            fontsize=6,
        )
        n_domaine = sum(1 for c in cles if ordre[c].groupe == DOMAINE)
        if n_domaine < len(cles):
            ax.axhline(y[n_domaine - 1] - 0.5, color="0.5", linewidth=0.6, linestyle="--")
        ax.set_xlabel("Nombre de calculs CFD (échelle logarithmique)")
        ax.set_xlim(left=max(1.0, min(x.calculs for x in ordre.values()) / 3))
        ax.set_xlim(right=ax.get_xlim()[1] * 6)
        if len(noms) > 1:
            ax.legend(loc="lower right", fontsize=6, frameon=False)
        _titre(
            ax,
            "Du pavé global au plan de calculs",
            "barres soutenues : réduction du domaine ; claires : méthodes de remplissage\n"
            "du masque ; cerclée : plan retenu",
        )
        return _enregistrer(fig, Path(chemin), formats)
