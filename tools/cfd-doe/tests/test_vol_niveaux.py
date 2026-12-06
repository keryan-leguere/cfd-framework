"""Jalon P5 : niveaux de fidélité, coût de maillage, choix de la marge, revue, figures.

Sur un cas léger (3DOF tangage, cruciforme, cartésien : α et δm seuls libres) pour que la
reconstruction tienne sur la grille complète.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from cfd_doe.data.masque import ErreurMasque, lire_masque
from cfd_doe.data.remplissage import charger_remplissage
from cfd_doe.data.vol import ErreurVol, charger_vol, vol_depuis_dict
from cfd_doe.engine.cout import libelle_maillage, stabilisateurs, tableau_cout
from cfd_doe.engine.reconstruction import reconstruire
from cfd_doe.engine.remplissage import preparer, remplir
from cfd_doe.paths import EXEMPLE_DIR

cfd_trajcast = pytest.importorskip("cfd_trajcast")

from cfd_doe.cli.main import main  # noqa: E402
from cfd_doe.data.lot import charger_lot  # noqa: E402
from cfd_doe.engine.domaine_vol import construire_domaine, ecrire_domaine  # noqa: E402

LOT = Path(cfd_trajcast.__file__).parent / "01_EXEMPLE" / "LOT.yaml"
MACH = [0.1, 0.5, 0.9, 1.2, 2.0, 3.0, 4.0, 4.7]
CFD_PLOT = importlib.util.find_spec("cfd_plot") is not None


def _cas(
    dossier: Path, trajectoire: str = "3DOF_TANGAGE", repere: str = "cartesien", **plus: Any
) -> Path:
    (dossier / "ETUDE.yaml").write_text(
        yaml.safe_dump(
            {
                "etude": {"nom": "P5"},
                "trajectoire": trajectoire,
                "geometrie": "cruciforme",
                "repere": repere,
            }
        ),
        encoding="utf-8",
    )
    grille: dict[str, Any] = {"mach": MACH, "alpha": {"pas": 5}, "DM": {"pas": 5}}
    if trajectoire == "6DOF":
        grille |= {"beta": {"pas": 5}, "DN": {"pas": 5}, "DL": {"pas": 5}}
    contenu = {
        "nom": "P5",
        "lot": str(LOT),
        "etude": "ETUDE.yaml",
        "grille": grille,
        "parametres": {"NPR": [1, 1000]},
        "marge": {"alpha": 1},
        "fidelite": {"grossier": "tout", "fin": 0.9},
        "validation": {"tirages": 1},
        "sortie": {"dossier": "SORTIE"},
        **plus,
    }
    p = dossier / "VOL.yaml"
    p.write_text(yaml.safe_dump(contenu, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return p


@pytest.fixture(scope="module")
def cas(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    dossier = tmp_path_factory.mktemp("p5")
    vol = charger_vol(_cas(dossier))
    d = construire_domaine(vol, charger_lot(vol.lot, vol.base))
    ecrire_domaine(d, vol.dossier)
    return d, vol


# --- fidelite -------------------------------------------------------------------------------


def test_fidelite_rangee_du_plus_etroit_au_plus_large(tmp_path: Path) -> None:
    vol = charger_vol(_cas(tmp_path))
    assert vol.fidelite == (("fin", 0.9), ("grossier", None))


@pytest.mark.parametrize(
    ("valeur", "message"),
    [
        ({"a": 1.5}, "]0, 1]"),
        ({"a": "souvent"}, "nombre"),
        ({"a": 0.9, "b": 0.9}, "même part"),
        ([0.9], "nom"),
    ],
)
def test_fidelite_refusee(tmp_path: Path, valeur: object, message: str) -> None:
    d = yaml.safe_load(_cas(tmp_path).read_text(encoding="utf-8"))
    d["fidelite"] = valeur
    with pytest.raises(ErreurVol, match=message):
        vol_depuis_dict(d, tmp_path)


def test_niveaux_emboites_et_ecrits(cas) -> None:  # type: ignore[no-untyped-def]
    d, vol = cas
    assert d.niveau is not None and set(d.niveau.tolist()) == {"fin", "grossier"}
    lignes = {c.methode: c.noeuds for c in d.comparaison}
    assert lignes["niveau « fin »"] < lignes["niveau « grossier »"]
    masque = lire_masque(vol.dossier / "masque.csv")
    assert masque.noms_niveaux and set(masque.noms_niveaux) == {"fin", "grossier"}
    fin = masque.restreindre(["fin"])
    assert 0 < len(fin) < len(masque)
    with pytest.raises(ErreurMasque, match="absent"):
        masque.restreindre(["moyen"])


def test_un_plan_par_niveau(cas) -> None:  # type: ignore[no-untyped-def]
    d, vol = cas
    remplissage = charger_remplissage(vol.dossier / "REMPLISSAGE_VOL.yaml")
    assert [p.niveaux_masque for p in remplissage.plans] == [("fin",), ("fin", "grossier")]
    # le DOE écrit par défaut couvre tout le masque : le niveau le plus large
    assert remplissage.retenu == "grossier"
    resultat = remplir(remplissage)
    compte = {p.spec.nom: p.compter() for p in resultat.plans}
    assert compte["fin"] == int((d.niveau == "fin").sum())
    assert compte["grossier"] == len(d.niveau)


# --- coût -----------------------------------------------------------------------------------


@pytest.mark.parametrize("repere", ["cartesien", "polaire"])
def test_stabilisateurs(repere: str) -> None:
    remplissage = charger_remplissage(EXEMPLE_DIR / "REMPLISSAGE_FUSEE.yaml")
    import dataclasses

    c = preparer(dataclasses.replace(remplissage, etude=remplissage.etude.avec(repere=repere)))
    zero = {v: np.array([0.0, 0.0, 0.0]) for v in c.variables}
    if repere == "cartesien":
        zero["alpha"] = np.array([0.0, 5.0, 5.0])
        zero["beta"] = np.array([0.0, 0.0, 3.0])
        attendu = [c.ordre_groupe, 2, 1]  # axe ; plan vertical ; générique
    else:
        zero["alphat"] = np.array([0.0, 5.0, 5.0])
        zero["phia"] = np.array([0.0, 0.0, 10.0])
        attendu = [c.ordre_groupe, 2, 1]  # axe sans braquage ; plan φa = 0 ; générique
    assert stabilisateurs(c, zero).tolist() == attendu


def test_tableau_cout_cumule() -> None:
    stab = np.array([1, 2, 2, 8, 1])
    niveaux = np.array(["fin", "fin", "grossier", "grossier", "grossier"])
    fin, grossier = tableau_cout(stab, niveaux, ["fin", "grossier"])
    assert (fin.noeuds, grossier.noeuds) == (2, 5)
    assert fin.equivalents == pytest.approx(1.5)
    assert grossier.equivalents == pytest.approx(1 + 0.5 + 0.5 + 0.125 + 1)
    assert [libelle_maillage(k) for k in (1, 2, 8)] == ["complet", "demi", "secteur 1/8"]


def test_cout_ecrit(cas) -> None:  # type: ignore[no-untyped-def]
    d, vol = cas
    assert [c.niveau for c in d.cout] == ["fin", "grossier"]
    assert d.cout[-1].noeuds == len(d.stabilisateur)
    texte = (vol.dossier / "cout.csv").read_text(encoding="utf-8")
    # vol dans le plan de tangage : β = δn = δl = 0 partout, plan de symétrie vertical
    # toujours respecté — jamais de maillage complet, demi au moins
    assert texte.splitlines()[0].startswith("niveau\tnoeuds\tdemi")
    assert d.stabilisateur.min() >= 2
    assert "maillage" in (vol.dossier / "masque.csv").read_text(encoding="utf-8").splitlines()[0]


# --- marges ---------------------------------------------------------------------------------


def test_marges_comparees(cas) -> None:  # type: ignore[no-untyped-def]
    d, vol = cas
    noms = [m.nom for m in d.marges]
    assert noms[0] == "aucune" and sum(m.retenue for m in d.marges) == 1
    assert next(m for m in d.marges if m.retenue).marges == {"alpha": 1}
    aucune, retenue = d.marges[0], next(m for m in d.marges if m.retenue)
    assert aucune.noeuds < retenue.noeuds
    assert aucune.point is not None and retenue.point is not None
    assert retenue.point.instants >= aucune.point.instants  # mêmes tirages
    assert (vol.dossier / "marges.csv").is_file()


# --- partie 2 : la reconstruction laisse vide hors du masque --------------------------------


def test_reconstruction_vide_hors_masque(cas) -> None:  # type: ignore[no-untyped-def]
    _, vol = cas
    sys.path.insert(0, str(EXEMPLE_DIR))
    import reconstruire_tables as rt

    resultat = remplir(charger_remplissage(vol.dossier / "REMPLISSAGE_VOL.yaml"), ["grossier"])
    c, plan = resultat.contexte, resultat.plans[0]
    tables = reconstruire(plan, c, rt.calculer(plan.points, c))
    coef = next(iter(tables.valeurs))
    pleins = ~np.isnan(tables.valeurs[coef])
    assert 0 < pleins.sum() < len(pleins)
    points = tables.grille.points()
    for i in np.flatnonzero(pleins)[:: max(1, pleins.sum() // 200)]:
        assert c.admis(dict(zip(tables.grille.colonnes, map(float, points[i]))))


# --- revue et figures -----------------------------------------------------------------------


def test_revue(cas, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    openpyxl = pytest.importorskip("openpyxl")
    from cfd_doe.report.revue import ecrire_revue

    d, _ = cas
    chemin = ecrire_revue(d, tmp_path / "revue.xlsx")
    classeur = openpyxl.load_workbook(chemin)
    assert classeur.sheetnames == [
        "Synthèse",
        "Lot",
        "Domaine",
        "Par Mach",
        "Couverture",
        "Marges",
        "Coût",
        "Hors domaine",
    ]
    assert classeur["Lot"].max_row == d.lot_brut.n_tirs + 1


@pytest.mark.skipif(not CFD_PLOT, reason="cfd-plot absent")
def test_cli_figures_et_revue(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pytest.importorskip("openpyxl")
    vol = _cas(tmp_path, validation={"tirages": 1, "appris": [12]})
    import warnings

    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=".*[Gg]lyph.*missing.*")
        code = main(["vol", str(vol), "--figures", "--formats", "svg", "--revue"])
    assert code == 0
    sortie = tmp_path / "SORTIE"
    noms = sorted(p.stem for p in (sortie / "FIGURES").glob("*.svg"))
    assert noms == [
        "01_noeuds",
        "02_couverture",
        "03_occupation",
        "04_marges",
        "05_hors_domaine",
        "06_masque",
    ]
    assert (sortie / "revue.xlsx").is_file()
    texte = capsys.readouterr().out
    assert "Choix de la marge" in texte and "équivalents" in texte
