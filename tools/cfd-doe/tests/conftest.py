"""Contrôles communs à tous les tests : aucun glyphe absent de la police des figures.

Matplotlib ≥ 3.6 complète en silence un glyphe absent de la police principale par
la suivante de la liste (DejaVu) ; une version plus ancienne, comme celle qu'un
cluster fournit souvent, ne le fait pas : elle émet « Glyph … missing from
font(s) » et dessine un carré. Une figure peut donc être propre ici et fautive là-bas
(retour utilisateur : l'espace fine insécable U+202F, absente de TeX Gyre Termes).

Le crochet ci-dessous rejoue la règle **sans repli** : après chaque ``savefig``,
chaque caractère de chaque texte doit exister dans la *première* police trouvée
pour ce texte. Les segments mathtext (``$…$``) sont exclus : ils passent par la
police mathématique (``mathtext.fontset``), pas par celle du texte.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest

_CARTES: dict[str, frozenset[int]] = {}


def _carte(chemin: str) -> frozenset[int]:
    if chemin not in _CARTES:
        from matplotlib.ft2font import FT2Font

        _CARTES[chemin] = frozenset(FT2Font(chemin).get_charmap())
    return _CARTES[chemin]


def _hors_maths(texte: str) -> str:
    """Le texte sans ses segments ``$…$`` (un ``\\$`` n'ouvre pas de segment)."""
    morceaux = re.split(r"(?<!\\)\$", texte)
    return "".join(morceaux[::2]) if len(morceaux) % 2 == 1 else texte


def glyphes_absents(fig: Any) -> list[str]:
    """Les caractères des textes de ``fig`` que leur police principale n'a pas."""
    from matplotlib import font_manager
    from matplotlib.text import Text

    absents: list[str] = []
    for t in fig.findobj(Text):
        texte = t.get_text()
        if not texte or not t.get_visible():
            continue
        chemin = font_manager.findfont(t.get_fontproperties())
        carte = _carte(chemin)
        for c in set(_hors_maths(texte)):
            if c not in "\n\t" and ord(c) not in carte:
                absents.append(f"U+{ord(c):04X} {c!r} dans {texte!r} ({chemin.rsplit('/', 1)[-1]})")
    return sorted(set(absents))


@pytest.fixture(autouse=True)
def _aucun_glyphe_absent(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    try:
        from matplotlib.figure import Figure
    except ImportError:  # pragma: no cover - matplotlib est une dépendance
        yield
        return
    origine = Figure.savefig

    def savefig(self: Any, *args: Any, **kwargs: Any) -> Any:
        resultat = origine(self, *args, **kwargs)  # après le tracé : graduations comprises
        absents = glyphes_absents(self)
        assert not absents, "glyphes absents de la police principale :\n" + "\n".join(absents)
        return resultat

    monkeypatch.setattr(Figure, "savefig", savefig)
    yield
