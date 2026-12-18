"""Le rapport au format Word (.docx), écrit avec la seule bibliothèque standard.

Même description que le PDF (``rapport.py``), mais un document **modulaire**, fait pour être repris par
copier-coller dans un autre rapport :

- de vrais styles Word (Titre 1, Titre 2, Légende, Normal…) : collé ailleurs, le texte prend la mise en forme
  du document d'arrivée, et le sommaire se refait tout seul ;
- titres et légendes numérotés par Word (numérotation automatique, champs ``SEQ``), pas écrits en dur ;
- tableaux natifs, éditables ; figures à 300 dpi, texte alternatif compris, chacune avec sa légende : la
  grandeur, les conditions, le point d'application des moments et les entrées constantes ;
- commentaires et épingles du site en texte ordinaire ; langue « français » : le correcteur de Word travaille.

Aucun paquet à installer : un .docx est une archive ZIP de fichiers XML (ECMA-376), que ``zipfile`` suffit à
écrire. python-docx n'apporterait que des raccourcis ; docx2python, lui, ne sait que **lire** un .docx.
"""

from __future__ import annotations

import base64
import os
import re
import struct
import zipfile
from collections.abc import Callable, Mapping, Sequence
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from . import rapport as rp
from . import rendu as rd

#: A4, marges de 2,2 cm : le texte fait 16,6 cm de large (pouces).
PAGE = (8.268, 11.693)
MARGE = 0.866
LARGEUR = PAGE[0] - 2 * MARGE
#: Hauteur la plus grande d'une figure : sa légende tient encore dessous.
HAUTEUR_MAX = 8.3
DPI = 300
EMU = 914400
BLEU, GRIS = "124A78", "595959"
ESPACES = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
           'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
           'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
           'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
           'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
ENTETE_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
#: Une cellule de nombre : « −3,65 », « 1 250 m », « 0,57 (+3 %) », « — », ou vide.
_NOMBRE = re.compile(r"\s*(?:—|[+−-]?\d[\d\s.,]*(?:\s?[^\W\d]{1,4}|°)?(?:\s*\(?[+−-][^)]{1,12}\)?)?)?\s*")
#: Date des fichiers de l'archive : deux exports de la même description donnent le même fichier.
DATE_ZIP = (2026, 1, 1, 0, 0, 0)


# -- texte -------------------------------------------------------------------------------------


class _Morceaux(HTMLParser):
    """``C<sub>N</sub> &lt; 1`` → ``[("C", ""), ("N", "subscript"), (" < 1", "")]``."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pile: list[str] = []
        self.morceaux: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("sub", "sup"):
            self.pile.append("subscript" if tag == "sub" else "superscript")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("sub", "sup") and self.pile:
            self.pile.pop()

    def handle_data(self, data: str) -> None:
        self.morceaux.append((data, self.pile[-1] if self.pile else ""))


def _propre(texte: str) -> str:
    """Sans les caractères de contrôle que XML interdit (un copier-coller en amène) : Word refuserait le fichier."""
    return re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]|[\ud800-\udfff]", "", texte)


def _course(texte: str, proprietes: str = "") -> str:
    rpr = f"<w:rPr>{proprietes}</w:rPr>" if proprietes else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(_propre(texte))}</w:t></w:r>'


def courses(source: Any, proprietes: str = "") -> str:
    """Un texte du site (HTML d'indices) en suites de caractères Word, indices et exposants compris."""
    lecteur = _Morceaux()
    # « x < 3 » n'est pas une balise : seuls sub et sup en sont
    lecteur.feed(re.sub(r"<(?!/?su[bp]>)", "&lt;", str("" if source is None else source)))
    lecteur.close()
    return "".join(_course(t, proprietes + (f'<w:vertAlign w:val="{v}"/>' if v else "")) for t, v in lecteur.morceaux if t)


def brut(texte: Any, proprietes: str = "") -> str:
    """Un texte tapé par l'utilisateur : aucun balisage n'y est lu, ses retours à la ligne sont gardés."""
    return "<w:r><w:br/></w:r>".join(_course(ligne, proprietes) for ligne in str("" if texte is None else texte).split("\n"))


def paragraphe(contenu: str, style: str = "", plus: str = "") -> str:
    ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + plus
    return f"<w:p>{f'<w:pPr>{ppr}</w:pPr>' if ppr else ''}{contenu}</w:p>"


def champ(instruction: str, affiche: str, proprietes: str = "") -> str:
    """Un champ Word (``SEQ``, ``PAGE``…), avec la valeur montrée tant qu'il n'est pas mis à jour."""
    rpr = f"<w:rPr>{proprietes}</w:rPr>" if proprietes else ""
    return (f'<w:r>{rpr}<w:fldChar w:fldCharType="begin"/></w:r><w:r>{rpr}<w:instrText xml:space="preserve"> {instruction} </w:instrText></w:r>'
            f'<w:r>{rpr}<w:fldChar w:fldCharType="separate"/></w:r>{_course(affiche, proprietes)}<w:r>{rpr}<w:fldChar w:fldCharType="end"/></w:r>')


# -- le document ----------------------------------------------------------------------------------


class Document:
    """Accumule le corps, les images et les numéros, puis s'écrit d'un seul tenant."""

    def __init__(self, titre: str, auteur: str = "") -> None:
        self.titre, self.auteur = titre, auteur
        self.corps: list[str] = []
        self.images: list[bytes] = []
        self.figures = self.tableaux = self.signets = 0
        self.sommaire: list[tuple[int, str, str]] = []

    def ajouter(self, xml: str) -> None:
        self.corps.append(xml)

    def titre_numerote(self, niveau: int, texte: str) -> None:
        """Titre 1 ou 2, avec le signet que vise le sommaire."""
        self.signets += 1
        nom = f"_Toc{700000000 + self.signets}"
        self.sommaire.append((niveau, texte, nom))
        self.ajouter(paragraphe(f'<w:bookmarkStart w:id="{self.signets}" w:name="{nom}"/>{courses(texte)}<w:bookmarkEnd w:id="{self.signets}"/>',
                                f"Titre{niveau}"))

    def image(self, png: bytes, description: str, largeur: float = LARGEUR, hauteur: float = HAUTEUR_MAX, *, suivre: bool = True,
              dpi: float | None = DPI) -> None:
        """Une image en ligne dans son paragraphe centré (elle se copie et se déplace comme un caractère)."""
        px, py = struct.unpack(">II", png[16:24])
        w, h = (px / dpi, py / dpi) if dpi else (largeur, largeur * py / px)
        echelle = min(1.0, largeur / w, hauteur / h)
        cx, cy = int(w * echelle * EMU), int(h * echelle * EMU)
        self.images.append(png)
        n = len(self.images)
        dessin = (
            f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:docPr id="{n}" name="Image {n}" descr={quoteattr(_propre(description))}/>'
            '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
            f'<pic:nvPicPr><pic:cNvPr id="{n}" name="image{n}.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="rIdImage{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')
        self.ajouter(paragraphe(dessin, "Figure", "<w:keepNext/>" if suivre else ""))

    def legende(self, genre: str, texte: str, *, suivre: bool = False) -> None:
        """« Figure 3 — … » : un champ SEQ, renuméroté par Word dans le document d'arrivée."""
        if genre == "Figure":
            n = self.figures = self.figures + 1
        else:
            n = self.tableaux = self.tableaux + 1
        self.ajouter(paragraphe(_course(f"{genre} ") + champ(f"SEQ {genre} \\* ARABIC", str(n)) + courses(f" — {texte}"), "Lgende",
                                "<w:keepNext/>" if suivre else ""))

    def tableau(self, entetes: Sequence[Any], lignes: Sequence[Sequence[Any]]) -> None:
        """Un tableau natif : en-tête répété à chaque page, nombres à droite."""
        lignes = [list(x) for x in lignes]
        n = max([len(entetes), *(len(x) for x in lignes)], default=0)
        if not n:
            return
        total = int(LARGEUR * 1440)
        corps = 9.0 if n <= 6 else 8.0 if n <= 9 else 6.5
        taille = "" if n <= 6 else f'<w:sz w:val="{round(2 * corps)}"/>'
        colonnes = [[rd.texte_nu(x[j]) for x in [list(entetes), *lignes] if j < len(x)] for j in range(n)]
        # la place du texte entier (en vingtièmes de point, marges de cellule comprises), au plus 45 signes
        larges = [int(min(45, max(map(len, textes), default=1)) * 11.5 * corps) + 190 for textes in colonnes]
        if sum(larges) > total:  # les colonnes larges cèdent, jusqu'à leur mot le plus long
            mots = [int(max((len(m) for t in textes for m in t.split()), default=1) * 11.5 * corps) + 190 for textes in colonnes]
            mots = [min(m, w) for m, w in zip(mots, larges)]
            souple = sum(w - m for w, m in zip(larges, mots))
            retrait = min(1.0, (sum(larges) - total) / souple) if souple > 0 else 0.0
            larges = [int(w - retrait * (w - m)) for w, m in zip(larges, mots)]
            larges = [w * total // sum(larges) for w in larges] if sum(larges) > total else larges
        droites = [j > 0 and all(_NOMBRE.fullmatch(t) for t in textes[1 if entetes else 0:]) for j, textes in enumerate(colonnes)]

        def cellule(contenu: Any, j: int, entete: bool) -> str:
            jc = f'<w:jc w:val="{"center" if entete and j else "right" if droites[j] else "left"}"/>'
            return (f'<w:tc><w:tcPr><w:tcW w:w="{larges[j]}" w:type="dxa"/></w:tcPr>'
                    f'{paragraphe(courses(contenu, ("<w:b/>" if entete else "") + taille), "Cellule", jc)}</w:tc>')

        def ligne(cellules: Sequence[Any], entete: bool = False) -> str:
            pleines = [*cellules, *[""] * (n - len(cellules))]
            return (f'<w:tr><w:trPr><w:cantSplit/>{"<w:tblHeader/>" if entete else ""}</w:trPr>'
                    f'{"".join(cellule(c, j, entete) for j, c in enumerate(pleines))}</w:tr>')

        avec_entete = bool(entetes) and any(rd.texte_nu(e) for e in entetes)
        self.ajouter(f'<w:tbl><w:tblPr><w:tblStyle w:val="TableauRapport"/><w:tblW w:w="{sum(larges)}" w:type="dxa"/><w:jc w:val="center"/>'
                     f'<w:tblLayout w:type="fixed"/><w:tblLook w:val="{"0420" if avec_entete else "0400"}" w:firstRow="{int(avec_entete)}" w:lastRow="0" '
                     'w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>'
                     f'<w:tblGrid>{"".join(f"<w:gridCol w:w={quoteattr(str(w))}/>" for w in larges)}</w:tblGrid>'
                     f'{ligne(entetes, True) if avec_entete else ""}{"".join(ligne(x) for x in lignes)}</w:tbl>')
        self.ajouter(paragraphe("", "Cellule"))  # deux tableaux qui se suivent fusionneraient

    def saut(self) -> None:
        self.ajouter('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    def _sommaire(self) -> str:
        """Le champ TOC, rempli d'avance : lisible et cliquable avant même que Word ne le mette à jour."""
        lignes = []
        for i, (niveau, texte, signet) in enumerate(self.sommaire):
            debut = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\o "1-2" \\h \\z \\u '
                     '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>') if i == 0 else ""
            fin = '<w:r><w:fldChar w:fldCharType="end"/></w:r>' if i == len(self.sommaire) - 1 else ""
            lignes.append(paragraphe(f'{debut}<w:hyperlink w:anchor="{signet}" w:history="1">{courses(texte)}<w:r><w:tab/></w:r>{champ(f"PAGEREF {signet} " + chr(92) + "h", "")}</w:hyperlink>{fin}', f"TM{niveau}"))
        return "".join(lignes)

    def ecrire(self, chemin: Path) -> None:
        corps = "".join(self.corps).replace("@SOMMAIRE@", self._sommaire())
        pages = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdEntete"/><w:headerReference w:type="first" r:id="rIdEnteteGarde"/>'
                 '<w:footerReference w:type="default" r:id="rIdPied"/><w:footerReference w:type="first" r:id="rIdPiedGarde"/>'
                 f'<w:pgSz w:w="{round(PAGE[0] * 1440)}" w:h="{round(PAGE[1] * 1440)}"/>'
                 f'<w:pgMar w:top="1247" w:right="{round(MARGE * 1440)}" w:bottom="1134" w:left="{round(MARGE * 1440)}" w:header="567" w:footer="510" w:gutter="0"/>'
                 '<w:titlePg/></w:sectPr>')
        liens = "".join(f'<Relationship Id="rIdImage{k}" Type="{_REL}/image" Target="media/image{k}.png"/>' for k in range(1, len(self.images) + 1))
        fichiers: dict[str, str | bytes] = {
            "[Content_Types].xml": _TYPES, "_rels/.rels": _RACINE,
            "docProps/core.xml": _CORE.format(titre=escape(_propre(rd.texte_nu(self.titre))), auteur=escape(_propre(self.auteur))),
            "docProps/app.xml": _APP,
            "word/document.xml": f"{ENTETE_XML}<w:document {ESPACES}><w:body>{corps}{pages}</w:body></w:document>",
            "word/_rels/document.xml.rels": _LIENS.format(images=liens),
            "word/styles.xml": _styles(), "word/numbering.xml": _NUMEROTATION, "word/settings.xml": _REGLAGES,
            "word/header1.xml": f'{ENTETE_XML}<w:hdr {ESPACES}>{paragraphe(courses(self.titre), "En-tte")}</w:hdr>',
            "word/header2.xml": f'{ENTETE_XML}<w:hdr {ESPACES}>{paragraphe("")}</w:hdr>',
            "word/footer2.xml": f'{ENTETE_XML}<w:ftr {ESPACES}>{paragraphe("")}</w:ftr>',
            "word/footer1.xml": f'{ENTETE_XML}<w:ftr {ESPACES}>{paragraphe(champ("PAGE", "1") + _course(" / ") + champ("NUMPAGES", "1"), "Pieddepage")}</w:ftr>',
        }
        fichiers.update({f"word/media/image{k}.png": png for k, png in enumerate(self.images, 1)})
        with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
            for nom, contenu in fichiers.items():
                info = zipfile.ZipInfo(nom, DATE_ZIP)
                info.compress_type = zipfile.ZIP_STORED if nom.endswith(".png") else zipfile.ZIP_DEFLATED
                z.writestr(info, contenu.encode("utf-8") if isinstance(contenu, str) else contenu)


# -- les parties fixes ------------------------------------------------------------------------------

_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PAQUET = "http://schemas.openxmlformats.org/package/2006"
_WML = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_TYPES = (f'{ENTETE_XML}<Types xmlns="{_PAQUET}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
          + "".join(f'<Override PartName="/word/{p}.xml" ContentType="{_WML}.{t}+xml"/>' for p, t in (
              ("document", "document.main"), ("styles", "styles"), ("numbering", "numbering"), ("settings", "settings"),
              ("header1", "header"), ("footer1", "footer"), ("header2", "header"), ("footer2", "footer")))
          + '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
          '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>')
_RACINE = (f'{ENTETE_XML}<Relationships xmlns="{_PAQUET}/relationships"><Relationship Id="rId1" Type="{_REL}/officeDocument" Target="word/document.xml"/>'
           f'<Relationship Id="rId2" Type="{_PAQUET}/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
           f'<Relationship Id="rId3" Type="{_REL}/extended-properties" Target="docProps/app.xml"/></Relationships>')
_LIENS = (f'{ENTETE_XML}<Relationships xmlns="{_PAQUET}/relationships"><Relationship Id="rIdStyles" Type="{_REL}/styles" Target="styles.xml"/>'
          f'<Relationship Id="rIdNum" Type="{_REL}/numbering" Target="numbering.xml"/><Relationship Id="rIdReglages" Type="{_REL}/settings" Target="settings.xml"/>'
          f'<Relationship Id="rIdEntete" Type="{_REL}/header" Target="header1.xml"/><Relationship Id="rIdPied" Type="{_REL}/footer" Target="footer1.xml"/>'
          f'<Relationship Id="rIdEnteteGarde" Type="{_REL}/header" Target="header2.xml"/><Relationship Id="rIdPiedGarde" Type="{_REL}/footer" Target="footer2.xml"/>'
          "{images}</Relationships>")
_CORE = (f'{ENTETE_XML}<cp:coreProperties xmlns:cp="{_PAQUET}/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
         "<dc:title>{titre}</dc:title><dc:creator>{auteur}</dc:creator><dc:language>fr-FR</dc:language></cp:coreProperties>")
_APP = (f'{ENTETE_XML}<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>cfd-validation</Application></Properties>")
#: ``updateFields`` : Word propose, à l'ouverture, de mettre à jour sommaire et numéros de page.
_REGLAGES = (f'{ENTETE_XML}<w:settings {ESPACES}><w:updateFields w:val="true"/><w:defaultTabStop w:val="709"/>'
             '<w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>')
_NUMEROTATION = (
    f'{ENTETE_XML}<w:numbering {ESPACES}><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="multilevel"/>'
    '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:pStyle w:val="Titre1"/><w:lvlText w:val="%1"/><w:lvlJc w:val="left"/>'
    '<w:pPr><w:ind w:left="567" w:hanging="567"/></w:pPr></w:lvl>'
    '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:pStyle w:val="Titre2"/><w:lvlText w:val="%1.%2"/><w:lvlJc w:val="left"/>'
    '<w:pPr><w:ind w:left="567" w:hanging="567"/></w:pPr></w:lvl></w:abstractNum>'
    '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')


def _styles() -> str:
    """Les styles du document. Identifiants de la version française de Word ; noms internes anglais, ceux qu'il reconnaît."""
    def style(ident: str, nom: str, ppr: str = "", rpr: str = "", *, base: str = "Normal", suite: str = "Normal", rapide: bool = True) -> str:
        return (f'<w:style w:type="paragraph" w:styleId="{ident}"><w:name w:val="{nom}"/><w:basedOn w:val="{base}"/><w:next w:val="{suite}"/>'
                f'{"<w:qFormat/>" if rapide else ""}<w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>')

    def taille(pt: float) -> str:
        return f'<w:sz w:val="{round(2 * pt)}"/><w:szCs w:val="{round(2 * pt)}"/>'

    def couleur(c: str) -> str:
        return f'<w:color w:val="{c}"/>'

    def num(niveau: int) -> str:
        return f'<w:numPr><w:ilvl w:val="{niveau}"/><w:numId w:val="1"/></w:numPr>'

    bord = "".join(f'<w:{c} w:val="single" w:sz="4" w:space="0" w:color="BFC7D1"/>' for c in ("top", "bottom", "insideH"))
    return (
        f'{ENTETE_XML}<w:styles {ESPACES}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>'
        f'{taille(10.5)}<w:lang w:val="fr-FR" w:eastAsia="fr-FR" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>'
        '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
        '<w:style w:type="table" w:default="1" w:styleId="TableauNormal"><w:name w:val="Normal Table"/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/>'
        '<w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
        + style("Titre", "Title", '<w:spacing w:before="600" w:after="80" w:line="240" w:lineRule="auto"/>', "<w:b/>" + couleur(BLEU) + taille(26))
        + style("Sous-titre", "Subtitle", '<w:spacing w:after="240"/>', couleur(GRIS) + taille(13))
        + style("Titre1", "heading 1", f'<w:keepNext/><w:pageBreakBefore/>{num(0)}<w:spacing w:before="0" w:after="160"/><w:outlineLvl w:val="0"/>',
                "<w:b/>" + couleur(BLEU) + taille(18))
        + style("Titre2", "heading 2", f'<w:keepNext/>{num(1)}<w:spacing w:before="320" w:after="80"/><w:outlineLvl w:val="1"/>',
                "<w:b/>" + couleur(BLEU) + taille(13))
        + style("Titre3", "heading 3", '<w:keepNext/><w:spacing w:before="200" w:after="60"/><w:outlineLvl w:val="2"/>', "<w:b/>" + taille(11))
        + style("TitreSommaire", "TOC Heading", '<w:keepNext/><w:pageBreakBefore/><w:spacing w:after="160"/>', "<w:b/>" + couleur(BLEU) + taille(18))
        + style("TM1", "toc 1", f'<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{int(LARGEUR * 1440)}"/></w:tabs><w:spacing w:before="120" w:after="40"/>', "<w:b/>", rapide=False)
        + style("TM2", "toc 2", f'<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{int(LARGEUR * 1440)}"/></w:tabs><w:spacing w:after="20"/><w:ind w:left="284"/>', rapide=False)
        + style("Conditions", "Conditions", '<w:keepNext/><w:spacing w:after="80"/>', couleur(GRIS) + taille(10))
        + style("Figure", "Figure", '<w:spacing w:before="60" w:after="40" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/>')
        + style("Lgende", "caption", '<w:spacing w:after="60" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/>', "<w:i/>" + couleur("404040") + taille(9))
        + style("Constantes", "Constantes", '<w:keepLines/><w:spacing w:after="60" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/>', couleur(GRIS) + taille(7.5))
        + style("Note", "Note", '<w:spacing w:after="80"/>', couleur(GRIS) + taille(8.5))
        + style("Cellule", "Cellule", '<w:spacing w:before="20" w:after="20" w:line="240" w:lineRule="auto"/>', taille(9), suite="Cellule")
        + style("En-tte", "header", '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="4" w:color="BFC7D1"/></w:pBdr><w:spacing w:after="0"/>', couleur(GRIS) + taille(8.5), rapide=False)
        + style("Pieddepage", "footer", '<w:spacing w:after="0"/><w:jc w:val="right"/>', couleur(GRIS) + taille(8.5), rapide=False)
        + f'<w:style w:type="table" w:styleId="TableauRapport"><w:name w:val="Tableau rapport"/><w:basedOn w:val="TableauNormal"/><w:tblPr>'
        f'<w:tblStyleRowBandSize w:val="1"/><w:tblBorders>{bord}</w:tblBorders><w:tblCellMar><w:left w:w="85" w:type="dxa"/><w:right w:w="85" w:type="dxa"/></w:tblCellMar></w:tblPr>'
        '<w:tblStylePr w:type="firstRow"><w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="E4EAF2"/></w:tcPr></w:tblStylePr>'
        '<w:tblStylePr w:type="band2Horz"><w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="F6F7F9"/></w:tcPr></w:tblStylePr></w:style></w:styles>')


# -- du rapport au document ---------------------------------------------------------------------------


def _png(donnee: Any) -> bytes:
    return base64.b64decode(str(donnee).split(",", 1)[1])


def _garde(doc: Document, d: Mapping[str, Any]) -> None:
    g = d["garde"]
    doc.ajouter(paragraphe(courses(g.get("titre") or "Carte d'identité aérodynamique"), "Titre"))
    if g.get("sous_titre"):
        doc.ajouter(paragraphe(brut(g["sous_titre"]), "Sous-titre"))
    for cle, hauteur, quoi in (("isometrie", 2.4, "Vue isométrique de la maquette"),
                               ("plans", 3.6, "Mise en plan cotée de la maquette : profil, face, dessus")):
        if d.get(cle):
            doc.image(_png(d[cle]), quoi, hauteur=hauteur, suivre=False, dpi=None)
    lignes = [[nom, escape(str(g[cle]))] for nom, cle in (("Auteur", "auteur"), ("Référence", "reference"), ("Date", "date"), ("Modèle", "modele")) if g.get(cle)]
    if lignes:
        doc.tableau([], lignes)
    if g.get("resume"):
        doc.ajouter(paragraphe(_course("Résumé"), "Titre3"))
        _paragraphes(doc, g["resume"])
    if g.get("generateur"):
        doc.ajouter(paragraphe(courses(g["generateur"]), "Note"))
    doc.ajouter(paragraphe(_course("Sommaire"), "TitreSommaire"))
    doc.ajouter("@SOMMAIRE@")


def _paragraphes(doc: Document, texte: Any) -> None:
    """Une ligne vide sépare deux paragraphes ; un retour simple reste un retour."""
    for p in re.split(r"\n\s*\n", str(texte).strip()):
        if p.strip():
            doc.ajouter(paragraphe(brut(p.strip())))


def _vue(doc: Document, vue: Mapping[str, Any], silhouette: Any) -> None:
    titre, sous = str(vue.get("titre") or vue["nom"]), str(vue.get("sous") or "")
    doc.titre_numerote(2, str(vue["nom"]))
    cadre = rd.Planche(rd.figure_vide(LARGEUR), 0.0, LARGEUR, HAUTEUR_MAX)
    # le pied (CDG, entrées constantes) va sous chaque figure : elles seront copiées une par une
    pied = [str(ligne) for ligne in vue.get("pied") or ()]
    sous_titre = ""
    for k, b in enumerate(vue["blocs"]):
        if b["genre"] == "texte":
            style = {"titre": "Titre3", "sous-titre": "Titre3", "note": "Note"}.get(b.get("style", ""), "")
            sous_titre = str(b["texte"]) if style == "Titre3" else sous_titre
            # ce qui précède un graphique ou un tableau reste avec lui, sur la même page
            suit = k + 1 < len(vue["blocs"]) and vue["blocs"][k + 1]["genre"] != "texte"
            doc.ajouter(paragraphe(courses(b["texte"]), style, "<w:keepNext/>" if suit else ""))
        elif b["genre"] == "tableau":
            if b["lignes"]:
                doc.legende("Tableau", str(b.get("titre") or sous_titre or titre), suivre=True)
                doc.tableau(b.get("entetes") or [], b["lignes"])
        else:
            morceaux = rp.decouper(cadre, rp.avec_image(b, silhouette), HAUTEUR_MAX)
            for i, morceau in enumerate(morceaux):
                propre = {**morceau, "titre": ""} if morceau["genre"] in ("courbes", "carte") else morceau
                png = rd.octets({"blocs": [propre]}, "png", DPI, largeur=LARGEUR)
                texte = " — ".join(x for x in (titre, str(b.get("titre") or ""), sous) if x)
                texte += f" ({i + 1}/{len(morceaux)})" if len(morceaux) > 1 else ""
                doc.image(png, rd.texte_nu(texte))
                dessous = pied if morceau["genre"] != "silhouette" else []
                doc.legende("Figure", texte, suivre=bool(dessous))
                for rang, ligne in enumerate(dessous, 1):
                    doc.ajouter(paragraphe(brut(ligne), "Constantes", "<w:keepNext/>" if rang < len(dessous) else ""))
    if str(vue.get("commentaire") or "").strip():
        _paragraphes(doc, vue["commentaire"])
    for e in vue.get("epingles") or ():
        doc.ajouter(paragraphe(_course(f"Repère {e['n']} : ", "<w:b/>") + brut(e.get("texte") or "(sans texte)")))


def ecrire(description: Any, chemin: Path, dire: Callable[[int, int, str], None] = lambda *_: None) -> int:
    """Écrit le .docx d'une description, d'un seul tenant ; rend le nombre de figures. ``dire`` : comme ``rapport.ecrire``."""
    rp.verifier(description)
    sections = [s for s in description["sections"] if s.get("vues")]
    total, n = sum(len(s["vues"]) for s in sections), 0
    g = description["garde"]
    doc = Document(str(g.get("titre") or "Carte d'identité aérodynamique"), str(g.get("auteur") or ""))
    _garde(doc, description)
    for s in sections:
        doc.titre_numerote(1, str(s["titre"]))
        if s.get("legende"):
            doc.ajouter(paragraphe(courses(s["legende"]), "Conditions"))
        for vue in s["vues"]:
            n += 1
            dire(n, total, str(vue["nom"]))
            _vue(doc, vue, description.get("silhouette"))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_name(f".{chemin.name}.{os.getpid()}.tmp")
    try:
        doc.ecrire(provisoire)
        os.replace(provisoire, chemin)
    finally:
        provisoire.unlink(missing_ok=True)
    return doc.figures
