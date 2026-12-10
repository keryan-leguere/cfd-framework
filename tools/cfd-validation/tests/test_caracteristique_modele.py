"""Carte d'identité aérodynamique (01_EXEMPLE/MODELE_AERO/CARACTERISTIQUE_MODELE).

Deux familles :

* la mécanique de vol des petits modules ``carac/`` contre des cas qui se calculent à la
  main (racine du braquage d'équilibre, foyer et marge, mode à deux états, point à la
  butée, niveaux ronds des cartes) — aucun modèle compilé n'est nécessaire ;
* le script de bout en bout en mode ``--rapide`` sur le vrai modèle, sauté si le module
  f2py de PYTHON/ n'est pas construit : un fichier véhicule incomplet doit donner des
  avertissements et un script qui va au bout, jamais une erreur.
"""

from __future__ import annotations

import importlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from cfd_validation.paths import MODELE_AERO_DIR

DOSSIER = MODELE_AERO_DIR / "CARACTERISTIQUE_MODELE"
if str(DOSSIER) not in sys.path:
    sys.path.insert(0, str(DOSSIER))

from carac import dynamique, equilibre, specs, stabilite  # noqa: E402
from carac.figures import _virgule  # noqa: E402
from carac.vehicule import ErreurVehicule, lire_vehicule  # noqa: E402


def _modele_construit() -> bool:
    sys.path.insert(0, str(MODELE_AERO_DIR / "PYTHON" / "2_SURCOUCHE"))
    try:
        importlib.import_module("modele_aero").ModeleAero()
    except Exception:  # module absent, non construit ou illisible : on saute
        return False
    return True


avec_modele = pytest.mark.skipif(not _modele_construit(), reason="module f2py de PYTHON/ non construit")


# -- équilibre -------------------------------------------------------------------------


def test_racine_du_braquage_d_equilibre() -> None:
    b = np.arange(-20.0, 21.0, 1.0)
    assert equilibre.racines_braquage(2.0 - 0.5 * b, b) == pytest.approx(4.0)
    assert math.isnan(equilibre.racines_braquage(1.0 + 0.0 * b, b))
    # deux racines (−6 et +3) : la plus proche du neutre
    assert equilibre.racines_braquage((b + 6.0) * (b - 3.0), b) == pytest.approx(3.0)


def _table_equilibre(butee_franchie_a: float = 2.5) -> pd.DataFrame:
    alpha = np.arange(0.0, 6.0)
    dm = -10.0 / butee_franchie_a * alpha
    return pd.DataFrame({"mach": 0.8, "alpha": alpha, "dm_eq": dm, "CN_eq": 0.1 * alpha, "Cz_eq": 0.1 * alpha,
                         "Cx_eq": 0.2 + 0.01 * alpha, "finesse_eq": 0.1 * alpha / (0.2 + 0.01 * alpha),
                         "idomai": 1})


def test_point_a_la_butee_interpole_et_finesse_recalculee() -> None:
    p = equilibre.a_la_butee(_table_equilibre(), 10.0)
    assert p is not None
    assert p["alpha"] == pytest.approx(2.5)
    assert p["dm_eq"] == pytest.approx(-10.0)
    assert p["CN_eq"] == pytest.approx(0.25)
    # un rapport ne s'interpole pas : la finesse vient de Cz et Cx interpolés
    assert p["finesse_eq"] == pytest.approx(0.25 / 0.225)


def test_point_a_la_butee_absent_si_non_encadree() -> None:
    assert equilibre.a_la_butee(_table_equilibre(), None) is None
    assert equilibre.a_la_butee(_table_equilibre(), 50.0) is None


# -- stabilité -------------------------------------------------------------------------


def test_foyer_et_marge() -> None:
    d = pd.DataFrame({"mach": [0.8], "lref": [0.2], "CNa": [0.1], "Cma": [-0.05], "CYb": [-0.1], "Cnb": [0.04]})
    f = stabilite.foyers(d, 1.25).iloc[0]
    assert f["marge"] == pytest.approx(0.5)  # calibres
    assert f["x_foyer"] == pytest.approx(1.15)  # x vers le nez : le foyer est derrière le CDG
    assert (f["x_g"] - f["x_foyer"]) / 0.2 == pytest.approx(f["marge"])
    assert f["marge_route"] == pytest.approx(0.4)
    assert f["CNa_rad"] == pytest.approx(0.1 * 180.0 / math.pi)


def test_centre_de_poussee_masque_les_petites_incidences() -> None:
    s = pd.DataFrame({"alpha": [0.0, 0.5, 5.0], "elem_lref": 0.2, "Cm": [0.0, -0.01, -0.1], "CN": [0.0, 0.02, 0.2]})
    x = stabilite.centre_de_poussee(s, 1.25)
    assert math.isnan(x.iloc[0]) and math.isnan(x.iloc[1])
    assert x.iloc[2] == pytest.approx(1.25 - 0.1)


def test_mode_a_deux_etats() -> None:
    # [[-1, 1], [-4, -1]] : trace −2, déterminant 5, pôles −1 ± 2j
    m = dynamique.mode_deux_etats(np.array([-1.0]), 1.0, np.array([-4.0]), np.array([-1.0]))
    assert m["wn"][0] == pytest.approx(math.sqrt(5.0))
    assert m["zeta"][0] == pytest.approx(1.0 / math.sqrt(5.0))
    assert m["frequence"][0] == pytest.approx(2.0 / (2.0 * math.pi))
    assert m["pole1"][0] == pytest.approx(complex(-1.0, 2.0))
    assert m["t_demi"][0] == pytest.approx(math.log(2.0))
    instable = dynamique.mode_deux_etats(np.array([0.5]), 1.0, np.array([-4.0]), np.array([0.5]))
    assert instable["zeta"][0] < 0.0 and math.isfinite(instable["t_doublement"][0])


# -- cartes ------------------------------------------------------------------------------


@pytest.mark.parametrize("valeurs", [(0.03, 3.7), (-0.21, 0.24), (1e-4, 2.3e-4), (120.0, 9800.0)])
def test_niveaux_ronds_couvrent_les_valeurs(valeurs: tuple[float, float]) -> None:
    lo, hi = valeurs
    remplissage, lignes = specs.niveaux(np.linspace(lo, hi, 50), symetrique=lo < 0.0 < hi)
    assert remplissage[0] <= lo and remplissage[-1] >= hi
    assert set(lignes) <= set(remplissage)
    pas = np.diff(lignes)
    assert np.allclose(pas, pas[0])
    mantisse = pas[0] / 10 ** math.floor(math.log10(pas[0]))
    assert any(math.isclose(mantisse, m) for m in (1.0, 2.0, 2.5, 5.0))
    if lo < 0.0 < hi:
        assert remplissage[0] == pytest.approx(-remplissage[-1])


def test_ecritures_a_la_francaise() -> None:
    assert specs.etiquette(-0.15) == "−0.15"
    assert specs.etiquette(2.2e-16) == "0"
    assert _virgule("0.56 à 0.58 cal, M 1.5, 1.2e-05") == "0,56 à 0,58 cal, M 1,5, 1,2e−05"


# -- véhicule : avertissements, jamais d'erreur -------------------------------------------


def test_vehicule_incomplet_donne_des_avertissements(tmp_path: Path) -> None:
    f = tmp_path / "v.yaml"
    f.write_text("nom: essai\nrepere: {nez_modele_mm: 4900.0}\nconfigurations:\n  PLEIN: {masse: 60.0, xg_mm: -3650.0}\nbizarre: 1\n",
                 encoding="utf-8")
    v = lire_vehicule(f)
    sections = {s for s, _ in v.avertissements}
    assert {"configurations.PLEIN", "gouvernes", "structure", "propulsion", "maquette", "etude",
            "fichier"} <= sections
    assert v.butee_dm is None and v.nz_max is None and v.propulsion is None and v.cao is None
    assert not v.configurations["PLEIN"].inerties


def test_vehicule_illisible(tmp_path: Path) -> None:
    with pytest.raises(ErreurVehicule):
        lire_vehicule(tmp_path / "absent.yaml")
    f = tmp_path / "v.yaml"
    f.write_text("- une\n- liste\n", encoding="utf-8")
    with pytest.raises(ErreurVehicule):
        lire_vehicule(f)


def test_positions_au_nez_en_frd(tmp_path: Path) -> None:
    """Origine au nez, x vers l'avant : sans la position du nez on refuse, un CDG devant le nez est écarté."""
    f = tmp_path / "v.yaml"
    f.write_text("configurations:\n  PLEIN: {masse: 60.0, xg_mm: -3650.0}\n", encoding="utf-8")
    with pytest.raises(ErreurVehicule, match="nez_modele_mm"):
        lire_vehicule(f)
    f.write_text("repere: {nez_modele_mm: 4900.0}\nconfigurations:\n"
                 "  PLEIN: {masse: 60.0, xg_mm: -3650.0}\n  FAUX: {masse: 60.0, xg_mm: 1250.0}\n", encoding="utf-8")
    v = lire_vehicule(f)
    assert list(v.configurations) == ["PLEIN"] and v.configurations["PLEIN"].xg == pytest.approx(-3.65)
    assert any(s == "configurations.FAUX" for s, _ in v.avertissements)


# -- de bout en bout ---------------------------------------------------------------------


def _main() -> Any:
    return importlib.import_module("caracteriser").main


@avec_modele
def test_script_rapide_vehicule_livre(tmp_path: Path) -> None:
    code = _main()(["--rapide", "--sections", "D", "E", "--sortie", str(tmp_path), "--sans-rapport",
                    "--jobs", "1", "--formats", "png"])
    assert code == 0
    resume = (tmp_path / "RESUME.txt").read_text(encoding="utf-8")
    assert "Marge statique PLEIN" in resume and "α équilibré max" in resume
    assert (tmp_path / "D_STABILITE" / "04_diagramme_stabilite.png").is_file()
    assert list((tmp_path / "E_EQUILIBRE" / "05_CARTES").rglob("dm_eq_vs_mach_alpha.png"))


@avec_modele
def test_script_va_au_bout_sans_donnees_hors_aero(tmp_path: Path) -> None:
    f = tmp_path / "v.yaml"
    f.write_text("nom: essai\nrepere: {nez_modele_mm: 4900.0}\nconfigurations:\n  PLEIN: {masse: 62.0, xg_mm: -3650.0, ipropu: 1}\n",
                 encoding="utf-8")
    sortie = tmp_path / "SORTIE"
    code = _main()(["--rapide", "--vehicule", str(f), "--sections", "D", "G", "H", "--sortie", str(sortie),
                    "--sans-rapport", "--jobs", "1", "--formats", "png"])
    assert code == 0
    resume = (sortie / "RESUME.txt").read_text(encoding="utf-8")
    assert "inerties absentes" in resume
    assert "performances" in resume
    assert (sortie / "D_STABILITE" / "04_diagramme_stabilite.png").is_file()


@avec_modele
def test_marge_du_modele_coherente_avec_le_foyer() -> None:
    from carac.aero import Aero, charger_modele

    v = lire_vehicule(DOSSIER / "vehicule.yaml")
    aero = Aero(charger_modele(), v.nez_modele_mm)
    for c in v.configurations.values():
        d = stabilite.foyers(stabilite.derivees(aero, aero.config(c), np.array([0.5, 1.1, 1.8])), c.xg)
        assert np.allclose((c.xg - d["x_foyer"]) / aero.l_ref, d["marge"])
        assert (d["marge"] > 0.0).all()  # la fusée livrée est statiquement stable


@avec_modele
def test_cdg_converti_du_nez_vers_le_repere_du_modele() -> None:
    """Le point de référence des tables (1 200 mm depuis la base, nez à 4 900) est à −3,700 m du nez ; y et z changent de signe."""
    from carac.aero import Aero, charger_modele

    v = lire_vehicule(DOSSIER / "vehicule.yaml")
    aero = Aero(charger_modele(), v.nez_modele_mm)
    assert aero.x_ref == pytest.approx(-3.7)
    assert aero.config(v.configurations["PLEIN"])["xg_mm"] == pytest.approx(1250.0)


@avec_modele
def test_amortissement_lu_egal_a_la_pente_des_totaux() -> None:
    """Cmq, Clp, Cnr en sortie du modèle = la dérivée des coefficients totaux par la vitesse réduite."""
    from carac.aero import Aero, charger_modele

    v = lire_vehicule(DOSSIER / "vehicule.yaml")
    aero = Aero(charger_modele(), v.nez_modele_mm)
    point = {**aero.neutre(), **aero.config(v.configurations["PLEIN"]), "mach": 0.8, "alpha": 3.0, "altitude": 0.0}
    nul = aero.modele.calcul_aero(pd.DataFrame([point])).iloc[0]
    for vitesse, total, derivee in (("p", "Cl", "Clp"), ("q", "Cm", "Cmq"), ("r", "Cn", "Cnr")):
        d = aero.modele.calcul_aero(pd.DataFrame([{**point, vitesse: 10.0}])).iloc[0]
        reduite = math.radians(10.0) * aero.l_ref / (2.0 * d["vitesse"])
        assert (d[f"{total}_tot"] - nul[f"{total}_tot"]) / reduite == pytest.approx(d[derivee], rel=1e-9)


@avec_modele
def test_site_ecrit_et_explore_les_memes_tables(tmp_path: Path) -> None:
    code = _main()(["--rapide", "--site-seul", "--sortie", str(tmp_path), "--jobs", "1", "--sans-cao"])
    assert code == 0
    assert {p.name for p in tmp_path.iterdir()} == {"CARTE_IDENTITE.html", "RESUME.txt"}  # ni figure ni dossier vide
    page = (tmp_path / "CARTE_IDENTITE.html").read_text(encoding="utf-8")
    d = json.loads(re.search(r'id="donnees">(.*?)</script>', page, re.S).group(1))  # type: ignore[union-attr]
    genres = {f["id"]: f["genre"] for f in d["familles"]}
    assert genres["B_POLAIRES/01_INCIDENCE"] == "courbes" and genres["F_MANOEUVRABILITE/01_CARTES_NZ_MAX"] == "carte"
    assert genres["G_DYNAMIQUE/03_POLES"] == "poles" and genres["D_STABILITE/04_DIAGRAMME"] == "diagramme"
    assert all(g["col"] in s["col"] for f in d["familles"] for s in f["sources"] for g in f["grandeurs"])
    assert {f["section"] for f in d["familles"]} <= {s["cle"] for s in d["sections"]}
    tables = {t["nom"]: t for t in d["point"]["tables"]}
    for q in d["point"]["grandeurs"]:
        assert any(q["col"] in s["col"] for s in tables[q["table"]]["sources"]), q["nom"]


def test_nombre_signe_moins_typographique() -> None:
    """Un entier négatif s'écrit avec le signe moins (« δm = −15° »), comme un réel."""
    from carac import entete as en

    assert en.nombre(-15.0) == "−15"
    assert en.nombre(-0.5) == "−0,50"
    assert en.nombre(-3000.0) == "−3\u00a0000"
    assert en.nombre(5.0) == "5"


def test_niveaux_braquage_dans_la_butee() -> None:
    """Planche repliée par δm : multiples de 5° dans la butée, neutre compris ; sans butée, toute la grille."""
    from carac.figures import Atelier

    grille = np.arange(-20.0, 20.5, 1.0)
    assert Atelier._niveaux_braquage(grille, 15.0) == [-15.0, -10.0, -5.0, 0.0, 5.0, 10.0, 15.0]
    assert Atelier._niveaux_braquage(grille, None) == [-20.0, -15.0, -10.0, -5.0, 0.0, 5.0, 10.0, 15.0, 20.0]
    assert 0.0 in Atelier._niveaux_braquage(np.array([-3.0, 3.0]), None)
