"""Un nom en grandes lettres, pour l'en-tête d'un calcul : une police 5 × 5, sans dépendance.

Les pixels sont rendus par demi-blocs (deux lignes de pixels par ligne de texte), donc
à peu près carrés : trois lignes de haut. Un terminal qui n'affiche pas les blocs reçoit
des ``#``, un pixel par caractère.
"""

from __future__ import annotations

import re
import unicodedata

__all__ = ["grandes_lettres"]

HAUTEUR = 5
#: Chaque lettre, ligne par ligne, « # » pour un pixel plein.
_POLICE: dict[str, str] = {
    "A": ".###. #...# ##### #...# #...#", "B": "####. #...# ####. #...# ####.",
    "C": ".#### #.... #.... #.... .####", "D": "####. #...# #...# #...# ####.",
    "E": "##### #.... ####. #.... #####", "F": "##### #.... ####. #.... #....",
    "G": ".#### #.... #..## #...# .####", "H": "#...# #...# ##### #...# #...#",
    "I": "### .#. .#. .#. ###",           "J": "..### ...#. ...#. #..#. .##..",
    "K": "#...# #..#. ###.. #..#. #...#", "L": "#.... #.... #.... #.... #####",
    "M": "#...# ##.## #.#.# #...# #...#", "N": "#...# ##..# #.#.# #..## #...#",
    "O": ".###. #...# #...# #...# .###.", "P": "####. #...# ####. #.... #....",
    "Q": ".###. #...# #.#.# #..#. .##.#", "R": "####. #...# ####. #..#. #...#",
    "S": ".#### #.... .###. ....# ####.", "T": "##### ..#.. ..#.. ..#.. ..#..",
    "U": "#...# #...# #...# #...# .###.", "V": "#...# #...# #...# .#.#. ..#..",
    "W": "#...# #...# #.#.# ##.## #...#", "X": "#...# .#.#. ..#.. .#.#. #...#",
    "Y": "#...# .#.#. ..#.. ..#.. ..#..", "Z": "##### ...#. ..#.. .#... #####",
    "0": ".###. #..## #.#.# ##..# .###.", "1": ".#. ##. .#. .#. ###",
    "2": "####. ....# .###. #.... #####", "3": "####. ....# .###. ....# ####.",
    "4": "#..#. #..#. ##### ...#. ...#.", "5": "##### #.... ####. ....# ####.",
    "6": ".###. #.... ####. #...# .###.", "7": "##### ...#. ..#.. .#... .#...",
    "8": ".###. #...# .###. #...# .###.", "9": ".###. #...# .#### ....# .###.",
    " ": "... ... ... ... ...",           "_": "... ... ... ... ###",
    "-": "... ... ### ... ...",           ".": ". . . . #",
    "+": "... .#. ### .#. ...",           "/": "..# ..# .#. #.. #..",
}


def _pixels(texte: str) -> list[str]:
    """Les cinq lignes de pixels de ``texte``, une colonne vide entre deux lettres."""
    lettres = [_POLICE[c].split() for c in texte]
    return [".".join(lettre[i] for lettre in lettres) for i in range(HAUTEUR)]


def grandes_lettres(nom: str, largeur: int = 80, *, blocs: bool = True) -> list[str]:
    """Les lignes à imprimer, au plus ``largeur`` colonnes ; vide si le nom ne s'y prête pas.

    Un nom trop large est coupé à ses séparateurs (``_``, ``-``, espace). Un caractère
    hors police, ou un mot qui ne tient pas seul : pas de grandes lettres, à l'appelant
    d'écrire le nom en clair.
    """
    texte = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode("ascii").upper().strip()
    if not texte or len(texte) < len(nom.strip()) or any(c not in _POLICE for c in texte):
        return []
    rangees: list[str] = []
    for mot in re.findall(r"[^ _\-]+[ _\-]*|[ _\-]+", texte):
        if rangees and len(_pixels(rangees[-1] + mot.rstrip())[0]) <= largeur:
            rangees[-1] += mot
        else:
            rangees.append(mot)
    lignes: list[str] = []
    for rangee in rangees:
        pixels = _pixels(rangee.strip(" ") or " ")
        if len(pixels[0]) > largeur:
            return []
        if not blocs:
            lignes += [p.replace(".", " ").rstrip() for p in pixels]
            continue
        pixels.append("." * len(pixels[0]))
        demi = {"..": " ", "#.": "▀", ".#": "▄", "##": "█"}
        lignes += ["".join(demi[h + b] for h, b in zip(pixels[i], pixels[i + 1])).rstrip() for i in range(0, HAUTEUR, 2)]
    return lignes
