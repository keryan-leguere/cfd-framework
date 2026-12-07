"""Le masque : les nœuds de la grille de référence qu'on accepte de calculer (partie 3 → partie 2).

Écrit par ``cfd-doe vol`` (``masque.csv``, tabulations, une ligne par nœud, coordonnées
au format :func:`cfd_doe.data.format.nombre_csv`), lu par ``cfd-doe remplir`` (clé
``masque:`` du fichier de remplissage). Les colonnes sont celles d'un point du DOE —
``mach``, paramètres, variables du repère de travail — et toute colonne absente du masque est
libre. La colonne ``sous_domaine`` est informative ; ``niveau`` nomme le niveau de fidélité le
plus étroit qui contient le nœud (``fin``, ``grossier``…) : un plan la lit par son option
``niveaux_masque`` (les niveaux qu'il accepte).

**Règle d'admission** (:meth:`Masque.admet`) : un point est admis si tous les sommets de la plus
petite cellule de grille qui le contient sont dans le masque. Sur une colonne, une valeur
égale à un niveau compte pour ce seul niveau ; entre deux niveaux, pour les deux. Un nœud de
grille est donc admis s'il est dans le masque ; un point tiré entre les nœuds l'est si la table
l'interpolera sans sortir du masque.
"""

from __future__ import annotations

import csv
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path

from cfd_doe.data.etude import ErreurEtude
from cfd_doe.data.format import DECIMALES_NOEUD

__all__ = ["COLONNES_INFO", "ErreurMasque", "Masque", "lire_masque"]

#: Colonnes du masque qui ne sont pas des coordonnées.
COLONNES_INFO = ("sous_domaine", "niveau", "maillage")
#: Écart toléré entre une valeur et un niveau de grille.
TOLERANCE_NIVEAU = 1e-7


class ErreurMasque(ErreurEtude):
    """Masque illisible ou incompatible avec la grille."""


def _cle(valeurs: Sequence[float]) -> tuple[float, ...]:
    return tuple(round(float(v), DECIMALES_NOEUD) + 0.0 for v in valeurs)


@dataclass(frozen=True)
class Masque:
    """Les nœuds admis, sur un jeu de colonnes."""

    colonnes: tuple[str, ...]
    cles: frozenset[tuple[float, ...]]
    source: str = ""
    #: Niveau de fidélité de chaque nœud (colonne ``niveau``), vide sans niveaux.
    niveaux: Mapping[tuple[float, ...], str] = field(default_factory=dict)

    @property
    def noms_niveaux(self) -> tuple[str, ...]:
        """Les niveaux présents, dans l'ordre de première apparition."""
        return tuple(dict.fromkeys(self.niveaux.values()))

    def restreindre(self, noms: Sequence[str]) -> Masque:
        """Le masque réduit aux nœuds des niveaux ``noms``."""
        inconnus = [n for n in noms if n not in self.noms_niveaux]
        if inconnus:
            raise ErreurMasque(
                f"niveaux_masque : {', '.join(inconnus)} absent(s) du masque ; niveaux : "
                f"{', '.join(self.noms_niveaux) or 'aucun (pas de colonne niveau)'}"
            )
        garde = frozenset(k for k in self.cles if self.niveaux.get(k) in noms)
        return Masque(
            self.colonnes,
            garde,
            f"{self.source} [{', '.join(noms)}]",
            {k: v for k, v in self.niveaux.items() if k in garde},
        )

    def __len__(self) -> int:
        return len(self.cles)

    def noeuds(self) -> list[dict[str, float]]:
        """Les nœuds du masque, dans un ordre stable."""
        return [dict(zip(self.colonnes, cle)) for cle in sorted(self.cles)]

    def contient(
        self, valeurs: Mapping[str, float], defaut: Mapping[str, float] | None = None
    ) -> bool:
        """Le nœud (valeurs exactes de grille) est-il dans le masque ?

        ``defaut`` : valeur d'une colonne absente de ``valeurs`` (variable fixée).
        """
        defaut = defaut or {}
        return _cle([valeurs.get(c, defaut.get(c, 0.0)) for c in self.colonnes]) in self.cles

    def sommets(
        self, valeurs: Mapping[str, float], niveaux: Mapping[str, Sequence[float]]
    ) -> list[dict[str, float]] | None:
        """Sommets de la plus petite cellule de grille qui contient le point (``None`` : hors grille).

        ``niveaux`` : la grille de référence, par colonne. Sur une colonne, une valeur égale à
        un niveau compte pour ce seul niveau ; entre deux niveaux, pour les deux. Une colonne
        sans niveaux connus est prise telle quelle.
        """
        choix: list[tuple[float, ...]] = []
        for c in self.colonnes:
            x = float(valeurs[c])
            grille = niveaux.get(c, ())
            if not grille:
                choix.append((x,))
                continue
            if any(b < a for a, b in zip(grille, grille[1:])):
                grille = sorted(grille)
            # le niveau le plus proche : l'un des deux qui encadrent x
            i = bisect_left(grille, x)
            proche = min(grille[max(0, i - 1) : i + 1], key=lambda n: abs(n - x))
            if abs(proche - x) <= TOLERANCE_NIVEAU * max(1.0, abs(x)):
                choix.append((proche,))
                continue
            if x < grille[0] or x > grille[-1]:
                return None
            choix.append((grille[i - 1], grille[i]))
        return [dict(zip(self.colonnes, sommet)) for sommet in product(*choix)]

    def admet(self, valeurs: Mapping[str, float], niveaux: Mapping[str, Sequence[float]]) -> bool:
        """Tous les sommets de la cellule qui contient le point sont-ils dans le masque ?

        Sans symétrie. Le contexte de la partie 2 (``Contexte.admis``) accepte en plus un sommet
        dont l'image par une symétrie est dans le masque : le masque ne garde que les
        représentants.
        """
        sommets = self.sommets(valeurs, niveaux)
        return sommets is not None and all(self.contient(s) for s in sommets)


def lire_masque(chemin: str | Path, colonnes_admises: Sequence[str] | None = None) -> Masque:
    """Lit ``masque.csv`` ; ``colonnes_admises`` : refuse toute autre colonne de coordonnée."""
    p = Path(chemin)
    if not p.is_file():
        raise ErreurMasque(f"masque : fichier introuvable : {p}")
    with open(p, newline="", encoding="utf-8") as f:
        lecteur = csv.reader(f, delimiter="\t")
        try:
            entete = next(lecteur)
        except StopIteration:
            raise ErreurMasque(f"masque {p.name} : fichier vide") from None
        index = [i for i, c in enumerate(entete) if c not in COLONNES_INFO]
        colonnes = tuple(entete[i] for i in index)
        if not colonnes:
            raise ErreurMasque(f"masque {p.name} : aucune colonne de coordonnée")
        if colonnes_admises is not None:
            hors = [c for c in colonnes if c not in colonnes_admises]
            if hors:
                raise ErreurMasque(
                    f"masque {p.name} : colonne(s) {', '.join(hors)} inconnue(s) du plan ; "
                    f"colonnes du DOE : {', '.join(colonnes_admises)}"
                )
        i_niveau = entete.index("niveau") if "niveau" in entete else None
        cles = set()
        niveaux: dict[tuple[float, ...], str] = {}
        for n, ligne in enumerate(lecteur, start=2):
            if not ligne:
                continue
            try:
                cle = _cle([float(ligne[i]) for i in index])
            except (ValueError, IndexError):
                raise ErreurMasque(f"masque {p.name}, ligne {n} : valeur non numérique") from None
            cles.add(cle)
            if i_niveau is not None and i_niveau < len(ligne) and ligne[i_niveau]:
                niveaux[cle] = ligne[i_niveau]
    if not cles:
        raise ErreurMasque(f"masque {p.name} : aucun nœud")
    return Masque(colonnes, frozenset(cles), str(p), niveaux)
