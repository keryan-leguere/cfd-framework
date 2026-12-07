"""La chaîne ``03_E2E_VOL`` de bout en bout, sur une copie du dossier (lot de démonstration).

Les deux cas (polaire cruciforme, cartésien à un plan de symétrie) avec une liste de plans
réduite — l'étoile, l'hypercube latin et le krigeage —, pour rester sous quelques minutes ; la
chaîne complète compare toutes les méthodes. Demande cfd-trajcast, cfd-plot (figures) et
openpyxl (revue et cascade).
"""

from __future__ import annotations

import csv
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest
import yaml

E2E = Path(__file__).resolve().parents[1] / "03_E2E_VOL"
CAS = ("CAS_POLAIRE", "CAS_CARTESIEN")
#: Les plans gardés pour le test (un par famille : structuré, tiré, krigeage).
PLANS_TEST = ("etoile", "lhs", "krigeage")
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
    for cas in CAS:
        chemin = dossier / cas / "VOL.yaml"
        vol = yaml.safe_load(chemin.read_text(encoding="utf-8"))
        vol["plans"] = {k: v for k, v in vol["plans"].items() if k in PLANS_TEST}
        chemin.write_text(yaml.safe_dump(vol, allow_unicode=True, sort_keys=False), "utf-8")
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
    # NPR n'est pas dans les trajectoires : seules ses bornes sont déclarées (VOL.yaml)
    with (sortie.parent / "TRAJECTOIRES" / "S1_APOGEE_BASSE.csv").open(encoding="utf-8") as f:
        assert "NPR" not in next(csv.reader(f))


def test_chaque_etape_ecrit_sa_console(sortie: Path) -> None:
    for etape in ("01_LECTURE", "02_ANALYSE"):
        assert (sortie / etape / "console.txt").is_file(), etape
    for cas in CAS:
        for etape in ("03_DOMAINE_VOL", "04_PARTIE1", "05_PARTIE2"):
            assert (sortie / cas / etape / "console.txt").is_file(), (cas, etape)


def test_figures(sortie: Path) -> None:
    analyse = {p.stem for p in (sortie / "02_ANALYSE" / "FIGURES").glob("*.svg")}
    assert "08_scenarios" in analyse and len(analyse) == 8
    for cas in CAS:
        figures = sortie / cas / "03_DOMAINE_VOL" / "FIGURES"
        vol = {p.stem for p in figures.glob("*.svg")}
        assert vol == {
            "01_noeuds",
            "02_couverture",
            "03_occupation",
            "04_marges",
            "05_hors_domaine",
            "06_masque",
            "07_scenarios",
        }, cas
        for f in figures.glob("*.svg"):
            assert f.with_suffix(".pdf").is_file() and f.with_suffix(".png").is_file()


def _plans(sortie: Path, cas: str) -> dict[str, dict[str, str]]:
    with (sortie / cas / "05_PARTIE2" / "plans.csv").open(encoding="utf-8") as f:
        return {p["plan"]: p for p in csv.DictReader(f, delimiter="\t")}


def test_partie2_compare_les_methodes_dans_le_masque(sortie: Path) -> None:
    for cas in CAS:
        plans = _plans(sortie, cas)
        masque = _lignes(sortie / cas / "03_DOMAINE_VOL" / "masque.csv")
        assert set(PLANS_TEST) <= set(plans), cas
        # le factoriel du niveau le plus large est le masque ; les méthodes en demandent moins
        factoriels = [p for p in plans.values() if p["type"] == "factoriel"]
        assert max(int(p["total"]) for p in factoriels) == masque
        for nom in PLANS_TEST:
            assert 0 < int(plans[nom]["total"]) < masque / 10, (cas, nom)
        assert [n for n, p in plans.items() if p["retenu"] == "oui"] == ["krigeage"]
        doe = sortie / cas / "05_PARTIE2" / "doe.csv"
        assert _lignes(doe) == int(plans["krigeage"]["total"])
        with doe.open(encoding="utf-8") as f:
            entete = set(next(csv.reader(f, delimiter="\t")))
        attendu = {"mach", "NPR", "alpha", "beta", "DM", "DN"}
        if cas == "CAS_POLAIRE":
            attendu |= {"alphat", "phia"}
        assert attendu <= entete, (cas, entete)


def test_npr_croise_a_ses_niveaux(sortie: Path) -> None:
    with (sortie / "CAS_POLAIRE" / "03_DOMAINE_VOL" / "masque.csv").open(encoding="utf-8") as f:
        npr = {float(r["NPR"]) for r in csv.DictReader(f, delimiter="\t")}
    assert npr == {1.0, 3.0, 5.0, 7.0, 9.0}  # {de: 1, a: 9, n: 5}


def test_cascade(sortie: Path) -> None:
    import openpyxl

    d = sortie / "06_SYNTHESE"
    wb = openpyxl.load_workbook(d / "CASCADE.xlsx")
    assert wb.sheetnames == [
        "Comparaison des cas",
        "Cascade polaire",
        "Cascade cartésien",
        "Notes",
    ]
    lignes = [list(r) for r in wb["Comparaison des cas"].iter_rows(values_only=True)]
    pave = next(r for r in lignes if r[0] == "1")
    masque = next(r for r in lignes if r[1] == "Masque : sommets repliés")
    krigeage = next(r for r in lignes if str(r[1]).startswith("Krigeage"))
    for k in (3, 5):  # calculs polaire, cartésien
        assert pave[k] > masque[k] > krigeage[k] > 0
    assert masque[3] == _lignes(sortie / "CAS_POLAIRE" / "03_DOMAINE_VOL" / "masque.csv")
    assert (d / "FIGURES" / "cascade.svg").is_file()


def test_synthese(sortie: Path) -> None:
    texte = (sortie / "06_SYNTHESE" / "SYNTHESE.md").read_text(encoding="utf-8")
    for attendu in (
        "**24 tirs** en **3 scénario(s)**",
        "NPR** n'est pas dans les trajectoires",
        "La cascade : du pavé global au plan de calculs",
        "CASCADE.xlsx",
        "CAS_POLAIRE",
        "CAS_CARTESIEN",
        "tout instant du lot est interpolé",
        "toutes les méthodes dans le masque",
        "07_scenarios",
    ):
        assert attendu in texte, attendu
    # chaque fichier cité existe
    for ligne in texte.splitlines():
        if "](../" in ligne:
            cible = ligne.split("](../", 1)[1].split(")", 1)[0]
            if not cible.startswith("../"):
                assert (sortie / cible).is_file(), cible
