"""Le script 01_EXEMPLE/domaine_calcul.py : figures du domaine N-D et complétion multilinéaire.

L'oracle de la complétion est un champ dont on connaît la valeur partout :
multilinéaire (reproduit exactement quel que soit le motif des trous), affine
(extrapolation exacte), ou quelconque mais connu sur un sous-produit (le
résultat doit être son interpolation multilinéaire, calculée ici axe par axe
avec ``np.interp``).
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
import pytest

from cfd_doe.paths import EXEMPLE_DIR

matplotlib.use("Agg")
sys.path.insert(0, str(EXEMPLE_DIR))
import domaine_calcul as dc

NIVEAUX = {
    "Mach": [0.5, 0.8, 0.9, 1.2, 2.0],
    "alpha": [-4.0, 0.0, 3.0, 8.0],
    "beta": [0.0, 2.5, 5.0],
    "DM": [-10.0, 0.0, 10.0],
    "DN": [-5.0, 5.0],
}
PDV = list(NIVEAUX)


def _grille(niveaux: dict[str, list[float]] = NIVEAUX) -> pd.DataFrame:
    g = np.meshgrid(*niveaux.values(), indexing="ij")
    return pd.DataFrame({k: v.ravel() for k, v in zip(niveaux, g)})


def _multilineaire(df: pd.DataFrame) -> np.ndarray:
    m, a, b, dm, dn = (df[p].to_numpy() for p in PDV)
    return 1.0 + 0.5 * m - 0.2 * a + 0.1 * m * a * b - 0.03 * dm * dn + 0.01 * m * a * b * dm * dn


def _non_lineaire(df: pd.DataFrame) -> np.ndarray:
    return np.sin(df.Mach * 2) + df.alpha**2 / 10 + np.cos(df.beta) * df.DM / 7 + np.exp(df.DN / 10)


def _complet(df: pd.DataFrame, qois: list[str], **kw) -> pd.DataFrame:
    return dc.completer_domaine(df, PDV, qois, verbeux=False, **kw)


def _aligner(complet: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    return complet.merge(ref, on=PDV, suffixes=("", "_ref"))


def test_multilineaire_reproduit_quel_que_soit_le_motif() -> None:
    ref = _grille()
    ref["C"] = _multilineaire(ref)
    rng = np.random.default_rng(0)
    trouee = ref[rng.random(len(ref)) > 0.35]  # trous épars, bords compris
    trouee = trouee[~((trouee.Mach == 2.0) & (trouee.alpha == 8.0))]  # un coin entier
    c = _aligner(_complet(trouee, ["C"]), ref)
    assert len(c) == len(ref)
    np.testing.assert_allclose(c["C"], c["C_ref"], rtol=0, atol=1e-11)
    assert set(c["origine"]) == {"calcul", "interpole", "extrapole"}
    assert (c.loc[c.origine == "calcul", "passe"] == 0).all()
    assert (c.loc[c.origine != "calcul", "passe"] > 0).all()


def test_sous_produit_donne_l_interpolation_multilineaire() -> None:
    ref = _grille()
    ref["C"] = _non_lineaire(ref)
    garde = {
        "Mach": [0.5, 0.9, 2.0],
        "alpha": [-4.0, 8.0],
        "beta": [0.0, 5.0],
        "DM": [-10.0, 10.0],
        "DN": [-5.0, 5.0],
    }
    sous = ref[np.logical_and.reduce([ref[p].isin(v) for p, v in garde.items()])]
    c = _aligner(_complet(sous, ["C"], niveaux=NIVEAUX), ref)
    # Référence : produit tensoriel d'interpolations 1-D sur le sous-produit.
    v = sous.sort_values(PDV)["C"].to_numpy().reshape([len(garde[p]) for p in PDV])
    for k, p in enumerate(PDV):
        v = np.apply_along_axis(
            lambda ligne, k=k, p=p: np.interp(NIVEAUX[p], garde[p], ligne), k, v
        )
    attendu = v.ravel()
    obtenu = c.sort_values(PDV)["C"].to_numpy()
    np.testing.assert_allclose(obtenu, attendu, rtol=0, atol=1e-12)
    assert (c.origine != "extrapole").all()  # tout est encadré


def test_extrapolation_lineaire_exacte_et_desactivable() -> None:
    ref = _grille()
    ref["C"] = 2.0 + 3.0 * ref.Mach - 0.5 * ref.alpha + 0.1 * ref.DM
    interieur = ref[(ref.Mach <= 1.2) & (ref.alpha >= 0)]
    c = _aligner(_complet(interieur, ["C"], niveaux=NIVEAUX), ref)
    np.testing.assert_allclose(c["C"], c["C_ref"], rtol=0, atol=1e-12)
    assert (c.loc[(c.Mach == 2.0) | (c.alpha == -4.0), "origine"] == "extrapole").all()

    sans = _complet(interieur, ["C"], niveaux=NIVEAUX, extrapoler=False)
    assert sans["C"].isna().sum() == len(ref) - len(interieur)
    assert (sans.loc[sans.C.isna(), "origine"] == "trou").all()


def test_un_seul_voisin_connu_donne_une_constante() -> None:
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0], "C": [np.nan, np.nan, 4.0]})
    c = dc.completer_domaine(df, ["x"], ["C"], verbeux=False)
    assert c["C"].tolist() == [4.0, 4.0, 4.0]


def test_qois_partielles_et_metadonnees() -> None:
    ref = _grille()
    ref["CA"] = _multilineaire(ref)
    ref["CN"] = 2 * _multilineaire(ref)
    ref["config"] = "F1"
    ref["iterations"] = np.arange(len(ref))
    df = ref.drop(index=[0, 7]).copy()
    df.loc[df.index[3], "CN"] = np.nan
    c = _complet(df, ["CA", "CN"])
    assert {"origine_CA", "origine_CN"} <= set(c.columns)  # trous différents par QOI
    assert (c.config == "F1").all()  # constante recopiée sur les nœuds créés
    assert c.iterations.dtype == "Int64" and c.iterations.isna().sum() == 2


def test_groupes_separes_memes_niveaux() -> None:
    ref = _grille()
    ref["C"] = _multilineaire(ref)
    a = ref.assign(conf="A")
    b = ref[ref.Mach < 2.0].assign(conf="B", C=lambda d: d.C + 1)
    df = pd.concat([a, b], ignore_index=True)
    doms = dc.construire_domaines(df, PDV, ["C"], groupes=["conf"])
    assert [d.groupe for d in doms] == [{"conf": "A"}, {"conf": "B"}]
    assert doms[1].forme == doms[0].forme and doms[1].compte()["manquants"] == len(ref) - len(b)
    c = dc.completer_domaine(df, PDV, ["C"], groupes=["conf"], verbeux=False)
    assert len(c) == 2 * len(ref)
    cb = c[c.conf == "B"].merge(ref, on=PDV, suffixes=("", "_ref"))
    np.testing.assert_allclose(cb.C, cb.C_ref + 1, atol=1e-11)


def test_doublons_nomment_la_colonne_qui_separe() -> None:
    ref = _grille()
    ref["C"] = 1.0
    df = pd.concat([ref.assign(maillage="M1"), ref.assign(maillage="M2")], ignore_index=True)
    with pytest.raises(ValueError, match="maillage"):
        dc.construire_domaine(df, PDV, ["C"])


def test_niveaux_imposes_et_lignes_hors_niveaux() -> None:
    ref = _grille()
    ref["C"] = 1.0
    niveaux = {"Mach": [0.5, 0.8, 0.9, 1.2, 2.0, 3.0]}  # 3.0 jamais calculé, 0.5…2 présents
    d = dc.construire_domaine(ref, PDV, ["C"], niveaux=niveaux)
    assert d.forme[0] == 6 and d.compte()["manquants"] == len(ref) // 5
    with pytest.warns(UserWarning, match="hors des niveaux"):
        d = dc.construire_domaine(ref, PDV, ["C"], niveaux={"Mach": [0.5, 0.8]})
    assert d.n_hors_niveaux == len(ref) * 3 // 5


def test_arrondi_des_noeuds() -> None:
    df = pd.DataFrame({"x": [0.1 + 0.2, 0.3, 0.6], "C": [1.0, 2.0, 3.0]})
    with pytest.raises(ValueError, match="plusieurs lignes"):
        dc.construire_domaine(df, ["x"], ["C"])


def test_colonnes_mal_declarees() -> None:
    df = pd.DataFrame({"x": [0.0], "C": [1.0]})
    with pytest.raises(ValueError, match="absentes"):
        dc.construire_domaine(df, ["x", "y"], ["C"])
    with pytest.raises(ValueError, match="deux fois"):
        dc.construire_domaine(df, ["x"], ["x"])


# ---------------------------------------------------------------------------
# Figures : SVG seulement, toutes dimensions
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def table() -> pd.DataFrame:
    return dc.table_demo()


def test_figures_svg_seulement_en_5d(table: pd.DataFrame, tmp_path: Path) -> None:
    pdv = ["Mach", "alpha", "beta", "DM", "DN"]
    with pytest.warns(UserWarning, match="planches"):
        fichiers = dc.figures_domaine(
            table,
            pdv,
            ["CA", "CN", "Cm"],
            sortie=tmp_path,
            coupe=("alpha", "Mach"),
            max_pages=2,
            verbeux=False,
        )
    noms = sorted(f.name for f in fichiers)
    assert noms == [
        "01_synthese_pdv.svg",
        "02_matrice_paires.svg",
        "03_coupes_alpha_Mach_01.svg",
        "03_coupes_alpha_Mach_02.svg",
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == noms  # aucun PNG / PDF
    assert all(f.read_text(encoding="utf-8").lstrip().startswith("<?xml") for f in fichiers)


def test_figures_6d_et_filtre(tmp_path: Path) -> None:
    niv = {**NIVEAUX, "DL": [-5.0, 5.0]}
    ref = _grille(niv)
    ref["C"] = 1.0
    df = ref[np.random.default_rng(1).random(len(ref)) > 0.1]
    pdv = list(niv)
    f = dc.figures_domaine(
        df,
        pdv,
        ["C"],
        sortie=tmp_path,
        coupe=("alpha", "Mach"),
        filtre={"beta": 0.0, "DM": [0.0, 10.0]},
        verbeux=False,
    )
    assert {p.name for p in f} >= {
        "01_synthese_pdv.svg",
        "02_matrice_paires.svg",
        "03_coupes_alpha_Mach_01.svg",
    }
    with pytest.raises(ValueError, match="aucun niveau"):
        dc.figures_domaine(df, pdv, ["C"], sortie=tmp_path, filtre={"beta": 1.234}, verbeux=False)


def test_coupes_completes_non_dessinees(tmp_path: Path) -> None:
    ref = _grille()
    ref["C"] = 1.0
    f = dc.figures_domaine(ref, PDV, ["C"], sortie=tmp_path, verbeux=False)
    assert [p.name for p in f] == ["01_synthese_pdv.svg", "02_matrice_paires.svg"]


def test_figures_par_groupe_et_1d(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "x": [0.0, 1.0, 2.0] * 2,
            "C": [1.0, np.nan, 2.0, 3.0, 4.0, 5.0],
            "conf": ["A"] * 3 + ["B.2"] * 3,
        }
    )
    f = dc.figures_domaine(df, ["x"], ["C"], sortie=tmp_path, groupes=["conf"], verbeux=False)
    assert sorted(str(p.relative_to(tmp_path)) for p in f) == [
        "conf_A/01_synthese_pdv.svg",
        "conf_Bp2/01_synthese_pdv.svg",
    ]


def test_repli_sans_cfd_plot(
    table: pd.DataFrame, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dc, "_cp", None)
    f = dc.figures_domaine(
        table,
        ["Mach", "alpha", "beta", "DM", "DN"],
        ["CA"],
        sortie=tmp_path,
        filtre={"DM": 0.0, "DN": 0.0},
        verbeux=False,
    )
    assert f and all(p.suffix == ".svg" and p.exists() for p in f)


def test_segments_frontiere_d_un_carre() -> None:
    m = np.zeros((3, 3), bool)
    m[1, 1] = True
    segs = dc._segments_frontiere(m, np.arange(4.0), np.arange(4.0))
    assert len(segs) == 4
    assert sorted(map(tuple, (tuple(map(tuple, s)) for s in segs))) == sorted(
        [((1, 1), (1, 2)), ((2, 1), (2, 2)), ((1, 1), (2, 1)), ((1, 2), (2, 2))]
    )


def test_cli_demo(tmp_path: Path) -> None:
    assert dc._principal(["--demo", str(tmp_path)]) == 0
    assert (tmp_path / "table_complete.csv").exists()
    assert {p.suffix for p in (tmp_path / "FIGURES").iterdir()} == {".svg"}


def test_cli_table(table: pd.DataFrame, tmp_path: Path) -> None:
    src = tmp_path / "t.csv"
    table.to_csv(src, sep=";", index=False)
    dc._principal(
        [
            str(src),
            "--pdv",
            "Mach",
            "alpha",
            "beta",
            "DM",
            "DN",
            "--qoi",
            "CA",
            "--sep",
            ";",
            "--completer",
            str(tmp_path / "c.csv"),
        ]
    )
    c = pd.read_csv(tmp_path / "c.csv", sep=";")
    assert len(c) == np.prod([6, 6, 4, 3, 3]) and c.CA.notna().all()
