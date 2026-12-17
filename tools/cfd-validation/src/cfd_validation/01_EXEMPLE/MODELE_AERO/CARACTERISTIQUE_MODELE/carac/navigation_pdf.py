"""Signets (volet de navigation) et liens internes ajoutés à un PDF écrit par Matplotlib, sans dépendance.

Matplotlib ne sait écrire ni signets ni liens vers une page. Plutôt que d'exiger pypdf (absent d'un poste isolé),
on ajoute au fichier une **mise à jour incrémentale**, le mécanisme prévu par la norme PDF (ISO 32000-1, 7.5.6) :
les objets nouveaux ou remplacés sont écrits à la fin, suivis d'une table de références qui pointe vers la
précédente (``/Prev``). Rien de ce que Matplotlib a écrit n'est réécrit :

- le catalogue reçoit ``/Outlines`` (l'arbre des signets) et ``/PageMode /UseOutlines`` (volet ouvert) ;
- chaque page qui porte des liens reçoit une nouvelle version avec ses annotations ``/Link`` vers ``/Dest``.

Seule la structure que Matplotlib produit est lue : une table de références classique (``xref``), le catalogue et
l'arbre des pages. Autre chose (table en flux, fichier chiffré) lève ``ErreurNavigation`` : le PDF reste valide,
simplement sans navigation.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path


class ErreurNavigation(ValueError):
    """Le PDF n'a pas la structure attendue : la navigation n'a pas été ajoutée."""


@dataclass(frozen=True)
class Signet:
    """Une entrée du volet : ``page`` à partir de 1, ``enfants`` en dessous (dépliés)."""

    titre: str
    page: int
    enfants: Sequence[Signet] = field(default_factory=tuple)


@dataclass(frozen=True)
class Lien:
    """Un rectangle cliquable de la page ``page`` (à partir de 1), en points depuis le coin bas gauche, vers ``cible``."""

    page: int
    rect: tuple[float, float, float, float]
    cible: int


def _chaine(texte: str) -> bytes:
    """Une chaîne PDF en UTF-16BE avec marque d'ordre : les accents et les symboles passent tels quels."""
    return b"<FEFF" + texte.encode("utf-16-be").hex().upper().encode("ascii") + b">"


class _Lecteur:
    """Les objets du PDF, trouvés par la table de références (jamais par recherche dans les flux)."""

    def __init__(self, octets: bytes) -> None:
        self.octets = octets
        m = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", octets)
        if m is None:
            raise ErreurNavigation("fin de fichier PDF introuvable (startxref)")
        self.debut_xref = int(m.group(1))
        if not octets.startswith(b"xref", self.debut_xref):
            raise ErreurNavigation("table de références en flux : non prise en charge")
        self.positions: dict[int, int] = {}
        i = self.debut_xref + len(b"xref")
        entete = re.compile(rb"\s*(\d+) (\d+)[ \t]*\r?\n")
        while True:
            m = entete.match(octets, i)
            if m is None:
                break
            premier, nombre = int(m.group(1)), int(m.group(2))
            i = m.end()
            for k in range(nombre):
                ligne = octets[i:i + 20]
                if ligne[17:18] == b"n":
                    self.positions[premier + k] = int(ligne[:10])
                i += 20
        fin = octets.find(b"startxref", i)
        bande = re.search(rb"trailer\s*<<(.*?)>>\s*$", octets[i:fin], re.S)
        if bande is None:
            raise ErreurNavigation("trailer introuvable")
        self.trailer = bande.group(1)
        if b"/Encrypt" in self.trailer or b"/Prev" in self.trailer:
            raise ErreurNavigation("PDF chiffré ou déjà mis à jour : non pris en charge")
        self.taille = int(self._cle(self.trailer, rb"/Size\s+(\d+)"))
        self.racine = int(self._cle(self.trailer, rb"/Root\s+(\d+)\s+0\s+R"))
        info = re.search(rb"/Info\s+(\d+)\s+0\s+R", self.trailer)
        self.info = int(info.group(1)) if info else None

    @staticmethod
    def _cle(texte: bytes, motif: bytes) -> bytes:
        m = re.search(motif, texte)
        if m is None:
            raise ErreurNavigation(f"clé {motif!r} absente")
        return m.group(1)

    def objet(self, numero: int) -> bytes:
        """Le corps d'un objet (sans ``N 0 obj`` ni ``endobj``)."""
        if numero not in self.positions:
            raise ErreurNavigation(f"objet {numero} absent de la table de références")
        debut = self.positions[numero]
        m = re.compile(rb"%d\s+0\s+obj\s*" % numero).match(self.octets, debut)
        if m is None:
            raise ErreurNavigation(f"objet {numero} introuvable à sa position")
        fin = self.octets.find(b"endobj", m.end())
        return self.octets[m.end():fin].strip()

    def pages(self) -> list[int]:
        """Les numéros d'objet des pages, dans l'ordre de lecture (arbre ``/Pages`` parcouru en profondeur)."""
        catalogue = self.objet(self.racine)
        racine = int(self._cle(catalogue, rb"/Pages\s+(\d+)\s+0\s+R"))
        ordre: list[int] = []

        def parcourir(numero: int) -> None:
            corps = self.objet(numero)
            if re.search(rb"/Type\s*/Pages\b", corps):
                enfants = re.search(rb"/Kids\s*\[(.*?)\]", corps, re.S)
                if enfants is None:
                    raise ErreurNavigation(f"/Kids absent de l'objet {numero}")
                for n in re.findall(rb"(\d+)\s+0\s+R", enfants.group(1)):
                    parcourir(int(n))
            else:
                ordre.append(numero)

        parcourir(racine)
        return ordre


def _sans(dictionnaire: bytes, cle: bytes) -> bytes:
    """``dictionnaire`` sans l'entrée ``cle`` (valeur : référence, nom ou tableau)."""
    return re.sub(rb"/" + cle + rb"\s*(\d+\s+0\s+R|/\w+|\[[^\]]*\])", b"", dictionnaire)


def _ajouter(dictionnaire: bytes, entrees: bytes) -> bytes:
    """``entrees`` insérées avant le ``>>`` qui ferme ``dictionnaire``."""
    k = dictionnaire.rstrip().rfind(b">>")
    if not dictionnaire.lstrip().startswith(b"<<") or k < 0:
        raise ErreurNavigation("dictionnaire attendu")
    return dictionnaire[:k].rstrip() + b" " + entrees + b" >>"


def ajouter(chemin: Path, signets: Sequence[Signet], liens: Sequence[Lien] = ()) -> None:
    """Ajoute à ``chemin`` (écrit par Matplotlib) les ``signets`` et les ``liens`` ; le volet s'ouvre à la lecture."""
    octets = chemin.read_bytes()
    pdf = _Lecteur(octets)
    pages = pdf.pages()

    def page(n: int) -> int:
        if not 1 <= n <= len(pages):
            raise ErreurNavigation(f"page {n} hors du document ({len(pages)} pages)")
        return pages[n - 1]

    def destination(n: int) -> bytes:
        return b"[%d 0 R /Fit]" % page(n)

    objets: dict[int, bytes] = {}
    suivant = pdf.taille

    def nouveau() -> int:
        nonlocal suivant
        suivant += 1
        return suivant - 1

    # -- signets : la racine, puis chaque niveau chaîné par /Prev et /Next
    racine = nouveau()

    def niveau(entrees: Sequence[Signet], parent: int) -> tuple[int, int, int]:
        """Écrit un niveau ; rend (premier, dernier, entrées visibles dessous, dépliées comprises)."""
        numeros = [nouveau() for _ in entrees]
        visibles = len(entrees)
        for k, (s, n) in enumerate(zip(entrees, numeros)):
            corps = b"<< /Title " + _chaine(s.titre) + b" /Parent %d 0 R /Dest " % parent + destination(s.page)
            if k:
                corps += b" /Prev %d 0 R" % numeros[k - 1]
            if k + 1 < len(numeros):
                corps += b" /Next %d 0 R" % numeros[k + 1]
            if s.enfants:
                premier, dernier, dessous = niveau(s.enfants, n)
                corps += b" /First %d 0 R /Last %d 0 R /Count %d" % (premier, dernier, dessous)
                visibles += dessous
            objets[n] = corps + b" >>"
        return numeros[0], numeros[-1], visibles

    catalogue = _sans(_sans(pdf.objet(pdf.racine), b"Outlines"), b"PageMode")
    if signets:
        premier, dernier, visibles = niveau(signets, racine)
        objets[racine] = b"<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count %d >>" % (premier, dernier, visibles)
        objets[pdf.racine] = _ajouter(catalogue, b"/Outlines %d 0 R /PageMode /UseOutlines" % racine)
    else:
        suivant -= 1  # la racine réservée ne sert pas

    # -- liens : de nouvelles annotations, et une nouvelle version de chaque page qui les porte
    par_page: dict[int, list[int]] = {}
    for lien in liens:
        n = nouveau()
        x0, y0, x1, y1 = lien.rect
        objets[n] = (b"<< /Type /Annot /Subtype /Link /Rect [%.2f %.2f %.2f %.2f] /Border [0 0 0] /Dest "
                     % (x0, y0, x1, y1) + destination(lien.cible) + b" >>")
        par_page.setdefault(page(lien.page), []).append(n)
    for numero, ajoutees in par_page.items():
        corps = pdf.objet(numero)
        existantes: list[bytes] = []
        ref = re.search(rb"/Annots\s+(\d+)\s+0\s+R", corps)
        tableau = re.search(rb"/Annots\s*\[([^\]]*)\]", corps)
        if ref is not None:  # Matplotlib : un tableau à part, souvent vide (les liens url d'une figure)
            existantes = re.findall(rb"\d+\s+0\s+R", pdf.objet(int(ref.group(1))))
        elif tableau is not None:
            existantes = re.findall(rb"\d+\s+0\s+R", tableau.group(1))
        toutes = b" ".join([*existantes, *(b"%d 0 R" % a for a in ajoutees)])
        objets[numero] = _ajouter(_sans(corps, b"Annots"), b"/Annots [" + toutes + b"]")

    if not objets:
        return
    # -- la mise à jour : objets, table de références par plages contiguës, trailer qui renvoie à l'ancienne
    sortie = bytearray(octets if octets.endswith(b"\n") else octets + b"\n")
    positions: dict[int, int] = {}
    for numero in sorted(objets):
        positions[numero] = len(sortie)
        sortie += b"%d 0 obj\n" % numero + objets[numero] + b"\nendobj\n"
    debut_xref = len(sortie)
    sortie += b"xref\n"
    numeros = sorted(positions)
    k = 0
    while k < len(numeros):
        j = k
        while j + 1 < len(numeros) and numeros[j + 1] == numeros[j] + 1:
            j += 1
        sortie += b"%d %d\n" % (numeros[k], j - k + 1)
        for numero in numeros[k:j + 1]:
            sortie += b"%010d 00000 n \n" % positions[numero]
        k = j + 1
    info = b" /Info %d 0 R" % pdf.info if pdf.info is not None else b""
    sortie += (b"trailer\n<< /Size %d /Root %d 0 R%s /Prev %d >>\nstartxref\n%d\n%%%%EOF\n"
               % (max(suivant, pdf.taille), pdf.racine, info, pdf.debut_xref, debut_xref))
    chemin.write_bytes(bytes(sortie))
