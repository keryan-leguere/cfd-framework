"""La cascade (pavé global → masque → méthodes de remplissage) : chiffres, classeur, figure."""

from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

import pytest

from cfd_doe.engine.cascade import (
    DOMAINE,
    REMPLISSAGE,
    VARIANTE,
    cascade_depuis_dossiers,
    construire_cascade,
)

COMPARAISON = [
    {
        "methode": "pavé cartésien, sans symétrie",
        "noeuds": "1000000",
        "part_pave": "4",
        "note": "a",
    },
    {"methode": "pavé global (grille complète)", "noeuds": "250000", "part_pave": "1", "note": ""},
    {"methode": "sous-domaines de la partie 1", "noeuds": "40000", "part_pave": "0.16", "note": ""},
    {"methode": "pavés par bande de mach", "noeuds": "9000", "part_pave": "0.036", "note": ""},
    {"methode": "cellules visitées", "noeuds": "800", "part_pave": "0.0032", "note": ""},
    {"methode": "cellules visitées + marge", "noeuds": "1500", "part_pave": "0.006", "note": ""},
    {"methode": "99 % du poids « impulsion »", "noeuds": "500", "part_pave": "0.002", "note": ""},
    {"methode": "masque (sommets repliés)", "noeuds": "1200", "part_pave": "0.0048", "note": ""},
]
COUT = [
    {"niveau": "fin", "noeuds": "600", "equivalents": "550"},
    {"niveau": "grossier", "noeuds": "1200", "equivalents": "1100.5"},
]


def _plan(nom: str, type_: str, total: int, **kw: str) -> dict[str, str]:
    ligne = {
        "plan": nom,
        "retenu": "",
        "type": type_,
        "methode": nom.capitalize(),
        "precision": "exacte",
        "hypothese": "h",
        "calcul": str(total),
        "controle": "0",
        "test": "0",
        "total": str(total),
        "basse_fidelite": "",
        "haute_fidelite": "",
        "avertissements": "",
    }
    ligne.update(kw)
    return ligne


PLANS = [
    _plan("fin", "factoriel", 600),
    _plan("grossier", "factoriel", 1200),
    _plan("etoile", "etoile", 40, precision="si additive"),
    _plan("krigeage", "krigeage", 60, retenu="oui", calcul="50", test="10", precision="approchée"),
    _plan(
        "multi_fidelite",
        "multi_fidelite",
        90,
        basse_fidelite="70",
        haute_fidelite="20",
        precision="approchée",
    ),
]


def test_chaine_dans_l_ordre_et_references() -> None:
    c = construire_cascade("essai", COMPARAISON, COUT, PLANS)
    assert [e.numero for e in c.chaine] == ["1", "2", "3", "4", "5", "6"]
    assert [e.calculs for e in c.chaine] == [1_000_000, 40_000, 800, 1500, 1200, 600]
    assert c.pave == 1_000_000
    assert c.masque is not None and c.masque.calculs == 1200
    assert c.masque.equivalents == pytest.approx(1100.5)  # le dernier niveau = le masque
    assert c.chaine[-1].equivalents == pytest.approx(550)
    # les factoriels du masque ne sont pas des méthodes de remplissage
    assert [e.etape.split(" (")[-1] for e in c.remplissages] == [
        "etoile)",
        "krigeage)",
        "multi_fidelite)",
    ]
    assert all(e.groupe == REMPLISSAGE for e in c.remplissages)
    retenu = [e for e in c.remplissages if e.retenu]
    assert len(retenu) == 1 and retenu[0].calcul == 50 and retenu[0].test == 10
    mf = c.remplissages[-1]
    assert (mf.basse_fidelite, mf.haute_fidelite) == (70, 20)
    # une méthode part du masque ; une étape, de la précédente
    assert c.precedente(c.remplissages[0]) is c.masque
    assert c.precedente(c.chaine[2]) is c.chaine[1]
    assert c.precedente(c.chaine[0]) is None


def test_variantes_hors_chaine() -> None:
    c = construire_cascade("essai", COMPARAISON, COUT, PLANS)
    assert {e.groupe for e in c.variantes} == {VARIANTE}
    noms = [e.etape for e in c.variantes]
    assert "Grille de travail, sans réduction" in noms
    assert "Pavés par bande de Mach" in noms
    assert all(e.groupe == DOMAINE for e in c.chaine)


def test_grille_egale_au_pave_pas_de_variante_en_double() -> None:
    comparaison = [dict(c) for c in COMPARAISON]
    comparaison[0]["noeuds"] = comparaison[1]["noeuds"] = "250000"
    c = construire_cascade("essai", comparaison, COUT, PLANS)
    assert "Grille de travail, sans réduction" not in [e.etape for e in c.variantes]


def test_sans_plans_s_arrete_au_masque() -> None:
    c = construire_cascade("essai", COMPARAISON, COUT, ())
    assert c.chaine[-1].etape.startswith("Masque")
    assert not c.remplissages


def _ecrire(chemin: Path, lignes: list[dict[str, str]]) -> None:
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]), delimiter="\t")
        w.writeheader()
        w.writerows(lignes)


def test_relue_dans_les_dossiers(tmp_path: Path) -> None:
    vol, p2 = tmp_path / "VOL", tmp_path / "P2"
    vol.mkdir()
    p2.mkdir()
    _ecrire(vol / "comparaison.csv", COMPARAISON)
    _ecrire(vol / "cout.csv", COUT)
    _ecrire(p2 / "plans.csv", PLANS)
    c = cascade_depuis_dossiers("essai", vol, p2)
    assert c == construire_cascade("essai", COMPARAISON, COUT, PLANS, sources=c.sources)
    assert len(c.sources) == 3
    with pytest.raises(FileNotFoundError, match="cfd-doe vol"):
        cascade_depuis_dossiers("essai", tmp_path / "absent")


@pytest.mark.skipif(importlib.util.find_spec("openpyxl") is None, reason="openpyxl absent")
def test_classeur(tmp_path: Path) -> None:
    import openpyxl

    from cfd_doe.report.cascade import ecrire_classeur_cascade

    cascades = {
        "A": construire_cascade("A", COMPARAISON, COUT, PLANS),
        "B/2": construire_cascade("B/2", COMPARAISON, COUT, PLANS[:3]),
    }
    chemin = ecrire_classeur_cascade(cascades, tmp_path / "CASCADE.xlsx")
    wb = openpyxl.load_workbook(chemin)
    assert wb.sheetnames == ["Comparaison des cas", "Cascade A", "Cascade B 2", "Notes"]
    comp = wb["Comparaison des cas"]
    valeurs = [list(r) for r in comp.iter_rows(values_only=True)]
    pave = next(r for r in valeurs if r[0] == "1")
    assert pave[3] == 1_000_000 and pave[5] == 1_000_000
    kri = next(r for r in valeurs if r[1] and str(r[1]).startswith("Krigeage"))
    assert kri[3] == 60 and kri[5] is None  # absent du cas B
    # nombres en nombres, pas en texte
    detail = [list(r) for r in wb["Cascade A"].iter_rows(values_only=True)]
    masque = next(r for r in detail if r[1] == "Masque : sommets repliés")
    assert masque[3] == 1200 and masque[7] == pytest.approx(1200 / 1500 - 1)
    assert masque[8] == pytest.approx(1_000_000 / 1200)
    assert masque[11] == pytest.approx(1100.5)


@pytest.mark.skipif(importlib.util.find_spec("cfd_plot") is None, reason="cfd-plot absent")
def test_figure(tmp_path: Path) -> None:
    import warnings

    from cfd_doe.report.cascade import figure_cascade

    cascades = {"A": construire_cascade("A", COMPARAISON, COUT, PLANS)}
    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=".*[Gg]lyph.*")
        chemin = figure_cascade(cascades, tmp_path / "cascade", ("svg",))
    assert chemin.is_file() and chemin.suffix == ".svg"
