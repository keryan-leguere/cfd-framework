"""Les palettes du site d'analyse et des figures : déclarées une fois, pour que les deux disent la même chose.

Deux familles :

- ``COURBES`` : la couleur de chaque courbe d'un faisceau. ``liste`` : des teintes franches, une par courbe
  (au-delà, on recommence) ; ``degrade`` : de la première valeur à la dernière, la couleur dit l'ordre ;
  ``divergente`` : deux teintes de part et d'autre de zéro (incidences ou braquages signés) ;
- ``CARTES`` : le champ d'une carte, et sa version signée, centrée sur zéro ; ``matplotlib`` : les cartes de
  couleurs dont ces teintes sont tirées, (champ, signe), que prennent les figures.

Les dégradés s'arrêtent avant les teintes trop claires pour une courbe sur fond blanc.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

AUTO = "auto"


def _l(texte: str) -> tuple[str, ...]:
    return tuple(texte.split())


_VIRIDIS = _l("#440154 #482878 #3e4989 #31678e #26828e #1e9c89 #32b67a #69cd5b #b0dd2f")
_PLASMA = _l("#0d0887 #44039e #7100a8 #9814a0 #ba3388 #d45270 #e97257 #f89540 #febe2a")

COURBES: dict[str, dict[str, Any]] = {
    AUTO: {"nom": "Automatique", "genre": "auto", "couleurs": ()},
    "franche": {"nom": "Franche", "genre": "liste",
                "couleurs": _l("#1f77b4 #e03a3e #2ca02c #ff7f0e #9467bd #8c564b #17becf #bcbd22")},
    "sobre": {"nom": "Sobre", "genre": "liste",
              "couleurs": _l("#332288 #88ccee #44aa99 #117733 #999933 #ddcc77 #cc6677 #882255 #aa4499")},
    "viridis": {"nom": "Viridis", "genre": "degrade", "couleurs": _VIRIDIS},
    "plasma": {"nom": "Plasma", "genre": "degrade", "couleurs": _PLASMA},
    "cividis": {"nom": "Cividis", "genre": "degrade",
                "couleurs": _l("#00224e #0f3570 #39486c #545a6d #6c6d72 #848279 #9e9676 #baac6d #d6c35d")},
    "bleus": {"nom": "Bleus", "genre": "degrade",
              "couleurs": _l("#a6cee4 #87bddc #66abd4 #4b98ca #3585bf #206fb4 #0f5aa3 #08458a #08306b")},
    "arc": {"nom": "Arc-en-ciel", "genre": "degrade",
            "couleurs": _l("#3b2f80 #467df4 #1fb3c4 #23b56a #7db51f #c9ad1c #fe9029 #df3f08 #9b0f01")},
    "froid_chaud": {"nom": "Froid – chaud (signe)", "genre": "divergente",
                    "couleurs": _l("#08306b #206fb4 #66abd4 #4d4d4d #f4987a #dd5f4b #9b0f01")},
    "gris": {"nom": "Niveaux de gris", "genre": "degrade",
             "couleurs": _l("#000000 #151515 #2b2b2b #414141 #575757 #6c6c6c #828282 #989898 #aeaeae")},
}

CARTES: dict[str, dict[str, Any]] = {
    AUTO: {"nom": "Automatique", "champ": (), "signe": (), "matplotlib": (None, None)},
    "spectral": {"nom": "Spectrale", "champ": _l("#5e4fa2 #3f97b7 #89d0a4 #d8ef9b #fffebe #fed27f #f88c51 #dc484c #9e0142"),
                 "signe": _l("#3b4cc0 #6282ea #8db0fe #b9d0f9 #dddcdc #f5c4ac #f4987a #dd5f4b #b40426"), "matplotlib": ("Spectral_r", "coolwarm")},
    "viridis": {"nom": "Viridis", "champ": _l("#440154 #472d7b #3b528b #2c728e #21918c #28ae80 #5ec962 #addc30 #fde725"),
                "signe": _l("#005046 #21847c #6dbfb4 #bfe7e1 #f4f5f5 #f3e4bb #d7b169 #ab6e1f #6e4007"), "matplotlib": ("viridis", "BrBG_r")},
    "plasma": {"nom": "Plasma", "champ": _l("#0d0887 #4c02a1 #7e03a8 #aa2395 #cc4778 #e66c5c #f89540 #fdc527 #f0f921"),
               "signe": _l("#3f1268 #6f559e #a59dc8 #d4d4e8 #f6f6f7 #fedbac #f6aa4f #ce720f #974907"), "matplotlib": ("plasma", "PuOr_r")},
    "gris": {"nom": "Niveaux de gris", "champ": _l("#f9f9f9 #ececec #d9d9d9 #c3c3c3 #a5a5a5 #888888 #6c6c6c #515151 #2e2e2e"),
             "signe": _l("#3f1268 #6f559e #a59dc8 #d4d4e8 #f6f6f7 #fedbac #f6aa4f #ce720f #974907"), "matplotlib": ("Greys", "PuOr_r")},
}


def entre(couleurs: Sequence[str], t: float) -> str:
    """La couleur à la fraction ``t`` (0 à 1) d'une suite de teintes, par interpolation linéaire."""
    u = min(1.0, max(0.0, t)) * (len(couleurs) - 1)
    i = min(int(u), len(couleurs) - 2)
    a, b = (tuple(int(c[k:k + 2], 16) for k in (1, 3, 5)) for c in (couleurs[i], couleurs[i + 1]))
    return "#" + "".join(f"{int(x + (u - i) * (y - x) + 0.5):02x}" for x, y in zip(a, b))


def couleurs_courbes(cle: str, valeurs: Sequence[float]) -> list[str] | None:
    """Une couleur par courbe, dans l'ordre de ``valeurs`` (celles de la condition) ; ``None`` pour ``auto``.

    Même règle que ``CFDI.couleursPalette`` (15_palettes.js) : le rang compte, pas l'écart entre les
    valeurs ; une palette divergente met zéro au milieu, même si les valeurs ne l'entourent pas également.
    """
    p = COURBES[cle]
    c, n = p["couleurs"], len(valeurs)
    if p["genre"] == "auto":
        return None
    if p["genre"] == "liste":
        return [c[i % len(c)] for i in range(n)]
    if p["genre"] == "divergente":
        negatives, positives = sum(v < 0 for v in valeurs), sum(v > 0 for v in valeurs)
        if negatives and positives:
            return [entre(c, 0.5 if v == 0 else 0.42 * i / negatives if v < 0 else 1 - 0.42 * (n - 1 - i) / positives)
                    for i, v in enumerate(valeurs)]
    return [entre(c, i / (n - 1) if n > 1 else 0.0) for i in range(n)]


def pour_le_site(courbes: str = AUTO, cartes: str = AUTO) -> dict[str, Any]:
    """Ce que le site reçoit : les palettes, et celle de départ de chaque famille."""
    return {"courbes": COURBES, "cartes": CARTES, "defaut": {"courbes": courbes, "cartes": cartes}}
