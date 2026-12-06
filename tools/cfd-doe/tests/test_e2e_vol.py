"""La chaîne ``03_E2E_VOL`` de bout en bout, sur une copie du dossier (lot de démonstration).

Environ une minute. Demande cfd-trajcast, cfd-plot (figures) et openpyxl (revue).
"""

from __future__ import annotations

import csv
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

E2E = Path(__file__).resolve().parents[1] / "03_E2E_VOL"
MANQUE = [
    m for m in ("cfd_trajcast", "cfd_plot", "openpyxl") if importlib.util.find_spec(m) is None
]

pytestmark = pytest.mark.skipif(bool(MANQUE), reason=f"absent : {', '.join(MANQUE)}")


def _lignes(chemin: Path) -> int:
    with chemin.open(encoding="utf-8") as f:
        return sum(1 for _ in f) - 1


@pytest.fixture(scope="module")
def sortie(tmp_path_factory: pytest.TempPathFactory) -> Path:
    dossier = tmp_path_factory.mktemp("e2e") / "03_E2E_VOL"
    shutil.copytree(E2E, dossier, ignore=shutil.ignore_patterns("SORTIE", "*.csv", "__pycache__"))
    sys.path.insert(0, str(dossier))
    try:
        import executer_e2e  # type: ignore[import-not-found]

        code = executer_e2e.main(["--exemple", "-q", "--sortie", str(dossier / "SORTIE")])
    finally:
        sys.path.remove(str(dossier))
        sys.modules.pop("executer_e2e", None)
        sys.modules.pop("synthese", None)
    assert code == 0
    return dossier / "SORTIE"


def test_lot_de_demonstration(sortie: Path) -> None:
    trajectoires = sorted(p.name for p in (sortie.parent / "TRAJECTOIRES").glob("*.csv"))
    assert trajectoires == ["S1_APOGEE_BASSE.csv", "S2_APOGEE_MOYENNE.csv", "S3_APOGEE_HAUTE.csv"]
    console = (sortie / "01_LECTURE" / "console.txt").read_text(encoding="utf-8")
    assert "24" in console and "S2_APOGEE_MOYENNE (8 tirs)" in console


def test_chaque_etape_ecrit_sa_console(sortie: Path) -> None:
    for etape in ("01_LECTURE", "02_ANALYSE", "03_DOMAINE_VOL", "04_PARTIE1", "05_PARTIE2"):
        assert (sortie / etape / "console.txt").is_file(), etape


def test_figures(sortie: Path) -> None:
    analyse = {p.stem for p in (sortie / "02_ANALYSE" / "FIGURES").glob("*.svg")}
    assert "08_scenarios" in analyse and len(analyse) == 8
    vol = {p.stem for p in (sortie / "03_DOMAINE_VOL" / "FIGURES").glob("*.svg")}
    assert vol == {
        "01_noeuds",
        "02_couverture",
        "03_occupation",
        "04_marges",
        "05_hors_domaine",
        "06_masque",
        "07_scenarios",
    }
    for f in (sortie / "03_DOMAINE_VOL" / "FIGURES").glob("*.svg"):
        assert f.with_suffix(".pdf").is_file() and f.with_suffix(".png").is_file()


def test_doe_couvre_le_masque_et_niveau_fin_inclus(sortie: Path) -> None:
    masque = _lignes(sortie / "03_DOMAINE_VOL" / "masque.csv")
    assert _lignes(sortie / "05_PARTIE2" / "doe.csv") == masque
    fin = sortie / "05_PARTIE2" / "NIVEAU_FIN" / "doe.csv"
    assert 0 < _lignes(fin) < masque
    with fin.open(encoding="utf-8") as f:
        entete = next(csv.reader(f, delimiter="\t"))
    assert {"mach", "NPR", "alphat", "phia", "alpha", "beta", "DM", "DN"} <= set(entete)


def test_synthese(sortie: Path) -> None:
    texte = (sortie / "06_SYNTHESE" / "SYNTHESE.md").read_text(encoding="utf-8")
    for attendu in (
        "**24 tirs** en **3 scénario(s)**",
        "Le masque demande",
        "Chaque scénario tenu à l'écart",
        "tout instant du lot est interpolé",
        "NIVEAU_FIN/doe.csv",
        "07_scenarios",
    ):
        assert attendu in texte, attendu
    # chaque figure citée existe
    for ligne in texte.splitlines():
        if "](../" in ligne:
            cible = ligne.split("](../", 1)[1].split(")", 1)[0]
            assert (sortie / cible).is_file(), cible
