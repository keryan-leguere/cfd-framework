"""Inspection : lois, nœuds à regarder, modèle JSON, relecture des contrôles, page HTML, scripts JS.

La page elle-même (le DOM) est vérifiée en navigateur ; ici, tout ce qui se
décide hors de lui : ce que la page reçoit, et les scripts sans DOM sous node,
dont l'interpolation comparée à l'oracle Python.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from cfd_validation import (
    ErreurLois,
    TableReference,
    ecrire_inspection,
    lire_lois,
    valider_bornes_tables,
    valider_interpolation_tables,
    valider_lecture_tables,
)
from cfd_validation.core.bornes import interpoler
from cfd_validation.core.lois import Composante, facteur_effectif
from cfd_validation.core.singularites import chercher_singularites
from cfd_validation.data.verifications import ErreurVerifications, lire_verifications
from cfd_validation.engine.environnement import empreinte_table
from cfd_validation.engine.inspection import construire_inspection
from cfd_validation.paths import MODELE_AERO_DIR
from cfd_validation.report.inspection import (
    DOSSIER_WEB,
    SCRIPTS,
    mathtext_vers_html,
)

RACINE = Path(__file__).resolve().parents[1]
EXECUTER_JS = RACINE / "tests" / "inspection_js" / "executer.js"
NODE = shutil.which("node")
avec_node = pytest.mark.skipif(NODE is None, reason="node absent")

GX = np.array([0.3, 0.6, 0.8, 0.95, 1.1, 1.5, 2.0])
GA = np.array([-10.0, -5.0, 0.0, 5.0, 10.0])
GD = np.array([-20.0, 0.0, 20.0])


def lisse(x: Any, a: Any, d: Any = 0.0) -> Any:
    """Une table régulière, raide selon Mach seulement (une bosse en 1.1)."""
    return 0.02 * a + 0.05 * np.exp(-((x - 1.1) / 0.3) ** 2) + 0.001 * a * d


def table_2d(nom: str = "CX", valeurs: Any = None, **kw: Any) -> TableReference:
    v = lisse(GX[:, None], GA[None, :]) if valeurs is None else valeurs
    return TableReference(nom, v, {"mach": GX, "alpha": GA}, sonde="s", **kw)


def table_3d() -> TableReference:
    v = lisse(GX[:, None, None], GA[None, :, None], GD[None, None, :])
    return TableReference("CM", v, {"mach": GX, "alpha": GA, "dm": GD}, sonde="s",
                          bornes={"mach": "sature", "alpha": "extrapole"})


# --------------------------------------------------------------------------
# core : les six familles de lois
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("type_", "support", "sigma"), [
    (1, (0.0, 0.0), 0.0),
    (2, (0.5, 0.5), 0.0),
    (3, (0.4, 0.6), 0.1 / math.sqrt(3)),
    (4, (-math.inf, math.inf), 0.05),
    (5, (0.35, 0.65), None),
    (6, (0.4, 0.6), None),
])
def test_composante_support_et_sigma(type_: int, support: tuple[float, float], sigma: float | None) -> None:
    c = Composante(type_, 0.5, 0.1)
    assert c.support == pytest.approx(support)
    if sigma is not None:
        assert c.sigma == pytest.approx(sigma)
    if not c.dirac:  # densité d'aire 1, écart-type relu sur la densité
        x, y = c.courbe(20001)
        aire = np.trapezoid(y, x) if hasattr(np, "trapezoid") else np.trapz(y, x)
        assert aire == pytest.approx(1.0, abs=2e-4 if type_ == 4 else 1e-6)
        if type_ != 4:
            m2 = (np.trapezoid if hasattr(np, "trapezoid") else np.trapz)(y * (x - 0.5) ** 2, x)
            assert math.sqrt(m2) == pytest.approx(c.sigma, rel=1e-4)


def test_composante_et_zero_et_refus() -> None:
    assert Composante(5, 1.0, 0.0).dirac and Composante(5, 1.0, 0.0).support == (1.0, 1.0)
    assert Composante(4, 0.0, 0.02).sigma_mere == 0.01  # σ = ET/2, la demi-étendue n'est pas σ
    assert Composante(3, 0.0, 0.02).sigma_mere is None
    for args in ((7, 0, 1), (3.5, 0, 1), (True, 0, 1), (3, float("nan"), 1), (3, 0, -1)):
        with pytest.raises(ValueError):
            Composante(*args)
    with pytest.raises(ValueError, match="Dirac"):
        Composante(1, 0.0, 0.0).densite(np.zeros(2))


def test_composante_contre_openturns() -> None:
    """Moments et support identiques à ceux que cfd-dispersion tire (OpenTURNS)."""
    loi = pytest.importorskip("cfd_dispersion.core.loi")
    for t in (3, 4, 5, 6):
        ref = loi._construire(t, 0.2, 0.08)
        c = Composante(t, 0.2, 0.08)
        assert c.sigma == pytest.approx(ref.getStandardDeviation()[0], rel=1e-10)
        assert c.moyenne == pytest.approx(ref.getMean()[0], abs=1e-14)
        if t != 4:
            r = ref.getRange()
            assert c.support == pytest.approx((r.getLowerBound()[0], r.getUpperBound()[0]), rel=1e-12)
        x = np.linspace(*c.courbe()[0][[1, -2]], 7)
        assert c.densite(x) == pytest.approx([ref.computePDF(float(v)) for v in x], rel=1e-9)


def test_facteur_effectif_par_convention() -> None:
    fe = Composante(3, 2.0, 1.0)  # FE uniforme dans [1, 3]
    def plat(r: Any) -> list[float]:
        return [r[0], r[1], *r[2]]
    assert plat(facteur_effectif(fe, "lineaire")) == pytest.approx([2.0, 1 / math.sqrt(3), 1.0, 3.0])
    assert plat(facteur_effectif(fe, "pourcentage")) == pytest.approx([1.02, 0.01 / math.sqrt(3), 1.01, 1.03])
    assert plat(facteur_effectif(fe, "relatif")) == pytest.approx([3.0, 1 / math.sqrt(3), 2.0, 4.0])
    with pytest.raises(ValueError, match="convention"):
        facteur_effectif(fe, "quadratique")


# --------------------------------------------------------------------------
# data : lois lues sans cfd-dispersion
# --------------------------------------------------------------------------


LOI_CX = {"Biais_Type": 5, "Biais_M": 0.0, "Biais_ET": 0.01, "FE_Type": 6, "FE_M": 1.0, "FE_ET": 0.08}


def test_lois_du_modele_aero() -> None:
    lois = lire_lois(MODELE_AERO_DIR / "PYTHON" / "3_DONNEES" / "lois_dispersion.yaml")
    assert lois.convention == "lineaire" and lois.formule == "biais + FE · c"
    cx = lois.par_table()["CX"]
    assert (cx.arg_biais, cx.arg_fe) == ("bcx", "fcx")
    assert lois.par_table()["CY"].arg_biais is None


@pytest.mark.parametrize(("lois", "motif"), [
    ({"CX": {**LOI_CX, "Biais_Type": 9}}, "type de loi"),
    ({"CX": {k: v for k, v in LOI_CX.items() if k != "FE_ET"}}, "FE_ET manquant"),
    ({"CX": {**LOI_CX, "FE_SD": 1}}, "clé inconnue FE_SD"),
    ({"CX": LOI_CX, "CX2": {**LOI_CX, "table": "CX"}}, "plusieurs lois pour la table CX"),
    ({"convention": "carre", "lois": {"CX": LOI_CX}}, "convention"),
    ({}, "aucune loi"),
    ({"CX": 3}, "attendu un dictionnaire"),
])
def test_lois_refusees(lois: Any, motif: str) -> None:
    with pytest.raises(ErreurLois, match=motif):
        lire_lois(lois)


def test_lois_correlation_relevee(tmp_path: Path) -> None:
    f = tmp_path / "l.yaml"
    f.write_text("convention: relatif\ncorrelation: [[1, 0.5], [0.5, 1]]\nlois:\n  CX: " + json.dumps(LOI_CX) + "\n")
    lois = lire_lois(f, convention="pourcentage")  # l'argument l'emporte
    assert lois.convention == "pourcentage" and lois.correlation and "indépendants" in lois.remarques[0]
    with pytest.raises(ErreurLois, match=r"introuvable|No such file"):
        lire_lois(tmp_path / "absent.yaml")


# --------------------------------------------------------------------------
# core : nœuds à regarder
# --------------------------------------------------------------------------


def test_table_raide_selon_un_axe_rien_a_regarder() -> None:
    """La bosse en Mach écarte les nœuds selon Mach seulement : pas une faute."""
    t = table_3d()
    assert chercher_singularites(t.valeurs, t.grilles) == []


@pytest.mark.parametrize("faute", [lambda v: v * 10, lambda v: -v, lambda v: v + 0.2])
def test_faute_de_saisie_en_tete(faute: Any) -> None:
    t = table_3d()
    v = t.valeurs.copy()
    v[4, 1, 1] = faute(v[4, 1, 1])
    s = chercher_singularites(v, t.grilles)
    assert s and s[0].indices == (4, 1, 1) and s[0].raison == "pic"
    assert s[0].attendu == pytest.approx(t.valeurs[4, 1, 1], abs=0.05)  # la droite des voisins retrouve la valeur saine


def test_non_finis_et_angle_mort_des_coins() -> None:
    t = table_3d()
    v = t.valeurs.copy()
    v[1, 2, 1] = np.nan
    v[0, 0, 0] *= 10  # un coin : au bord de tous les axes, jamais jugé (documenté)
    s = chercher_singularites(v, t.grilles)
    assert s[0].indices == (1, 2, 1) and s[0].raison == "non fini"
    assert all(x.indices != (0, 0, 0) for x in s)


def test_increments_nuls_par_plans() -> None:
    """Une table d'incréments nulle sur des plans entiers ne fait pas crier ses arrondis."""
    v = np.outer(np.linspace(1, 2, 6), np.array([-20.0, -10.0, 0.0, 10.0, 20.0])) * 1e-3
    v[:, 2] = 0.0
    assert chercher_singularites(v, (np.linspace(0, 1, 6), np.array([-20.0, -10.0, 0.0, 10.0, 20.0]))) == []


# --------------------------------------------------------------------------
# engine : le modèle JSON
# --------------------------------------------------------------------------


def test_modele_json_ordre_fortran_empreinte_lois() -> None:
    v = lisse(GX[:, None], GA[None, :])
    v[0, 0] = np.nan
    t = table_2d(valeurs=v, bornes={"mach": "sature"}, conditions={"mach": "> 0.5"}, fixes={"ipropu": np.int64(1)})
    d = construire_inspection([t, table_3d()], lois=lire_lois({"CX": LOI_CX, "CZ": LOI_CX}),
                              libelles={"alpha": (r"$\alpha$", "°"), "CX": "$C_X$"}, date="2026-12-07")
    json.dumps(d, allow_nan=False)  # JSON strict : NaN → null
    tx = d["tables"][0]
    assert tx["valeurs"][0] is None and tx["valeurs"][1] == v[1, 0]  # premier indice le plus rapide
    assert tx["valeurs"][1:] == t.table_plate()["valeur"].tolist()[1:]
    assert tx["sha256"] == empreinte_table(t.table_plate()).sha256  # celle des resume.json
    assert tx["axes"][0]["consignes"] == ["sature", "sature"] and tx["axes"][1]["consignes"] == [None, None]
    assert tx["axes"][1]["libelle"] == r"$\alpha$" and tx["axes"][1]["unite"] == "°"
    assert tx["conditions_liste"] == [{"entree": "mach", "operateur": ">", "valeur": 0.5}]
    assert tx["fixes"] == {"ipropu": 1} and tx["non_finis"] == 1 and tx["loi"] == "CX"
    assert d["tables"][1]["loi"] is None
    lois = {c["nom"]: c for c in d["lois"]["coefficients"]}
    assert lois["CZ"]["table"] is None and lois["CZ"]["table_declaree"] == "CZ"  # loi sans table : gardée
    assert lois["CX"]["biais"]["support"] == pytest.approx([-0.015, 0.015])
    assert lois["CX"]["facteur"]["support"] == pytest.approx([0.92, 1.08])
    assert d["date"] == "2026-12-07"


def test_modele_json_infini_et_refus() -> None:
    d = construire_inspection([table_2d()], lois=lire_lois({"CX": {**LOI_CX, "Biais_Type": 4}}))
    assert d["lois"]["coefficients"][0]["biais"]["support"] == [-1.7976931348623157e308, 1.7976931348623157e308]
    with pytest.raises(ValueError, match="en double"):
        construire_inspection([table_2d(), table_2d()])
    with pytest.raises(ValueError, match="aucune table"):
        construire_inspection([])


# --------------------------------------------------------------------------
# data : relire les contrôles
# --------------------------------------------------------------------------


def code(valeurs: np.ndarray, *, sonde: str = "s") -> Any:
    """Un « code » qui interpole ``valeurs`` comme le demande la consigne (saturé en Mach)."""
    t = table_2d(valeurs=valeurs, bornes={"mach": "sature", "alpha": "extrapole"})
    regles = [("sature", "sature"), ("extrapole", "extrapole")]

    def evaluer(df: pd.DataFrame) -> pd.DataFrame:
        pts = df[["mach", "alpha"]].to_numpy(dtype=float)
        return df.assign(**{sonde: interpoler(t.valeurs, t.grilles, pts, regles)})
    return evaluer


@pytest.fixture(scope="module")
def campagne(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Les trois tests de table sur un code qui lit faux un nœud de CX."""
    racine = tmp_path_factory.mktemp("campagne")
    saine = lisse(GX[:, None], GA[None, :])
    fausse = saine.copy()
    fausse[2, 3] += 1e-3
    tables = [table_2d(bornes={"mach": "sature", "alpha": "extrapole"})]
    options = {"defauts": {"mach": 0.8, "alpha": 0.0}, "figures": False, "afficher": False}
    dossiers = {"lecture": racine / "L", "bornes": racine / "B", "interpolation": racine / "I"}
    valider_lecture_tables(tables, code(fausse), sortie=dossiers["lecture"], **options)
    valider_bornes_tables(tables, code(saine), sortie=dossiers["bornes"], **options)
    valider_interpolation_tables(tables, code(saine), sortie=dossiers["interpolation"], polaires={}, **options)
    return dossiers


def test_relecture_des_trois_tests(campagne: dict[str, Path]) -> None:
    verifs = lire_verifications([campagne["lecture"], campagne["bornes"], campagne["interpolation"]])
    assert [v.genre for v in verifs] == ["lecture", "bornes", "interpolation"]
    lecture, bornes, interp = (v.tables["CX"] for v in verifs)
    assert not verifs[0].conforme and verifs[1].conforme and verifs[2].conforme
    assert [e["noeud"] for e in lecture["echecs"]] == [2 + 3 * len(GX)]  # rang Fortran du nœud (2, 3)
    assert lecture["echecs"][0]["valeur_CODE"] - lecture["echecs"][0]["valeur_TAB"] == pytest.approx(1e-3)
    assert {f["face"] for f in bornes["faces"]} >= {"mach+", "alpha−"}
    assert {g["groupe"] for g in interp["groupes"]} >= {"mach", "alpha"}


def test_resultats_rattaches_a_leur_version_de_table(campagne: dict[str, Path]) -> None:
    verifs = lire_verifications([campagne["lecture"]])
    d = construire_inspection([table_2d()], verifications=verifs)
    v = d["tables"][0]["verifications"][0]
    assert v["meme_table"] and not v["conforme"] and v["genre"] == "lecture"
    modifiee = table_2d(valeurs=lisse(GX[:, None], GA[None, :]) + 1e-15)  # un ULP suffit à changer l'empreinte
    assert not construire_inspection([modifiee], verifications=verifs)["tables"][0]["verifications"][0]["meme_table"]


def test_relecture_refus(tmp_path: Path) -> None:
    with pytest.raises(ErreurVerifications, match=r"pas de resume\.json"):
        lire_verifications([tmp_path])
    (tmp_path / "resume.json").write_text("{pas du json")
    with pytest.raises(ErreurVerifications, match="JSON illisible"):
        lire_verifications([tmp_path])
    (tmp_path / "resume.json").write_text(json.dumps({"identifiant": "X", "conforme": False, "debut": "2026"}))
    v = lire_verifications([tmp_path])[0]  # un contrôle sans détail par table : son verdict seul
    assert (v.genre, v.verdict, v.date, v.tables) == ("autre", "NON CONFORME", "2026", {})


# --------------------------------------------------------------------------
# report : la page
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("entree", "sortie"), [
    (r"$\Delta C_{X,\mathrm{prop}}$", "ΔC<sub>X,prop</sub>"),
    (r"$\partial\alpha$", "∂α"),
    (r"$\alpha_T$", "α<sub>T</sub>"),
    (r"$C_{m_{\alpha}}$", "C<sub>m<sub>α</sub></sub>"),
    (r"Mach $M^2$ <b>", "Mach M<sup>2</sup> &lt;b&gt;"),
    ("CX", "CX"),
])
def test_mathtext_vers_html(entree: str, sortie: str) -> None:
    assert mathtext_vers_html(entree) == sortie


def _donnees_de_la_page(texte: str) -> Any:
    m = re.search(r'<script type="application/json" id="donnees">(.*?)</script>', texte, re.S)
    assert m, "bloc de données absent"
    return json.loads(m.group(1))


def test_page_autonome_et_sure(tmp_path: Path) -> None:
    piege = table_2d(description="</script><script>alert(1)</script> <!-- & ")
    chemin = ecrire_inspection([piege, table_3d()], tmp_path / "x" / "inspection.html", date="2026-12-07",
                               lois={"CX": LOI_CX}, libelles={"alpha": (r"$\alpha$", "°")})
    texte = chemin.read_text(encoding="utf-8")
    assert texte.count("</script>") == len(SCRIPTS) + 2  # les scripts, les données, le démarrage
    d = _donnees_de_la_page(texte)
    assert d["tables"][0]["description"].startswith("</script>")  # relue intacte
    assert d["tables"][0]["axes"][1]["libelle_html"] == "α"
    assert not re.search(r"(src|href)=\"https?:", texte)  # aucune ressource réseau
    assert "@DONNEES@" not in texte and "@CSS@" not in texte


def test_page_reproductible(tmp_path: Path) -> None:
    a = ecrire_inspection([table_2d()], tmp_path / "a.html", date="2026-12-07").read_bytes()
    b = ecrire_inspection([table_2d()], tmp_path / "b.html", date="2026-12-07").read_bytes()
    assert a == b


def test_scripts_tous_inlines() -> None:
    """Un script ajouté au dossier sans l'être à SCRIPTS manquerait à la page."""
    assert sorted(p.name for p in (DOSSIER_WEB / "js").glob("*.js")) == sorted(SCRIPTS)


# --------------------------------------------------------------------------
# JS sous node
# --------------------------------------------------------------------------


@avec_node
def test_suite_js() -> None:
    r = subprocess.run([NODE, str(EXECUTER_JS)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


@avec_node
def test_interpolation_js_contre_oracle() -> None:
    """La page et le test des bornes interpolent la même chose, consignes comprises."""
    t = table_3d()
    regles = [("sature", "sature"), ("extrapole", "extrapole"), ("sature", "extrapole")]
    d = construire_inspection([TableReference(t.nom, t.valeurs, t.axes, sonde="s", bornes={
        "mach": "sature", "alpha": "extrapole", "dm": ("sature", "extrapole")})])["tables"][0]
    rng = np.random.default_rng(3)
    points = np.column_stack([rng.uniform(0.0, 2.4, 400), rng.uniform(-14, 14, 400), rng.uniform(-30, 30, 400)])
    points[:20] = [[g0, g1, g2] for g0, g1, g2 in zip(GX[[0, 1, 2, 3, 0]].repeat(4), GA[[0, 2, 4, 1]].repeat(5), np.tile(GD, 7)[:20])]
    attendu = interpoler(t.valeurs, t.grilles, points, regles)
    r = subprocess.run([NODE, str(EXECUTER_JS), "--oracle"], input=json.dumps({"table": d, "points": points.tolist()}),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    obtenu = np.array(json.loads(r.stdout))
    np.testing.assert_allclose(obtenu, attendu, rtol=1e-13, atol=1e-15)
    assert np.array_equal(obtenu[:20], attendu[:20])  # sur les nœuds : au bit près
