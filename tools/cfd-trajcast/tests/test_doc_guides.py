"""Guide utilisateur (``00_DOC/GUIDE/``) : il ne peut pas prendre de retard sur la ligne de commande.

Chaque commande a sa page ; chaque option de la commande doit y figurer, chaque commande
doit avoir une page, et les imports des extraits Python doivent exister.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import re
from pathlib import Path

import pytest

from cfd_trajcast.cli.main import build_parser

GUIDE = Path(__file__).resolve().parents[1] / "00_DOC" / "GUIDE"

#: Commande → page du guide qui la documente.
PAGES = {
    "exemple": "01_EXEMPLE_ET_DIAGNOSTIC.md",
    "diagnostic": "01_EXEMPLE_ET_DIAGNOSTIC.md",
    "check": "02_CHECK.md",
    "rendre": "03_RENDRE.md",
    "image": "04_IMAGE.md",
    "ensemble": "05_ENSEMBLE.md",
    "vent": "06_VENT.md",
    "gui": "07_GUI.md",
    "exporter": "08_EXPORTER.md",
    "lot": "09_LOT_ET_ANALYSER.md",
    "analyser": "09_LOT_ET_ANALYSER.md",
}


def _commandes() -> dict[str, argparse.ArgumentParser]:
    sous = next(a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    return dict(sous.choices)


def test_chaque_commande_a_sa_page() -> None:
    assert set(_commandes()) == set(PAGES)
    index = (GUIDE / "00_INDEX.md").read_text(encoding="utf-8")
    for page in set(PAGES.values()):
        assert (GUIDE / page).is_file(), page
        assert f"({page})" in index, f"{page} absente de l'index"


@pytest.mark.parametrize("commande", sorted(PAGES))
def test_chaque_option_est_documentee(commande: str) -> None:
    texte = (GUIDE / PAGES[commande]).read_text(encoding="utf-8")
    assert f"`{commande}" in texte or f"cfd-trajcast {commande}" in texte
    manquantes = []
    for action in _commandes()[commande]._actions:
        for option in action.option_strings:
            if option in ("-h", "--help"):
                continue
            # L'option, écrite comme on la tape : précédée d'une espace, d'un ` ou d'un |.
            if not re.search(rf"(?<![\w-]){re.escape(option)}(?![\w-])", texte):
                manquantes.append(option)
    assert not manquantes, f"{PAGES[commande]} : options non documentées {manquantes}"


def _extraits_python() -> list[tuple[str, str]]:
    extraits = []
    for page in sorted(GUIDE.glob("*.md")):
        for bloc in re.findall(r"```python\n(.*?)```", page.read_text(encoding="utf-8"), flags=re.S):
            extraits.append((page.name, bloc))
    return extraits


@pytest.mark.parametrize(("page", "code"), _extraits_python())
def test_extraits_python_valides(page: str, code: str) -> None:
    """Chaque extrait se lit, et ce qu'il importe existe (module et nom)."""
    arbre = ast.parse(code)
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.ImportFrom) and noeud.module:
            module = importlib.import_module(noeud.module)
            for alias in noeud.names:
                assert hasattr(module, alias.name), f"{page} : {noeud.module}.{alias.name} introuvable"
