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

from carac import contrat, dynamique, equilibre, specs, stabilite  # noqa: E402
from carac.aero import NOMS, Aero  # noqa: E402
from carac.figures import _virgule  # noqa: E402
from carac.modele import (  # noqa: E402
    ENTREES,
    SORTIES_CONTROLE,
    SORTIES_REQUISES,
    ErreurModele,
    Source,
    charger_source,
)
from carac.vehicule import ErreurVehicule, lire_vehicule  # noqa: E402


def _modele_construit() -> bool:
    try:
        charger_source()
    except ErreurModele:  # module absent, non construit ou illisible : on saute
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
    s = pd.DataFrame({"alpha": [0.0, 0.5, 5.0], "Cm": [0.0, -0.01, -0.1], "CN": [0.0, 0.02, 0.2]})
    x = stabilite.centre_de_poussee(s, 1.25, 0.2)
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
    f.write_text("nom: essai\nconfigurations:\n  PLEIN: {masse: 60.0, xg_mm: -3650.0}\nbizarre: 1\n",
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
    """Origine au nez, x vers l'avant : un CDG devant le nez est écarté ; l'ancienne section « repere » est signalée."""
    f = tmp_path / "v.yaml"
    f.write_text("repere: {nez_modele_mm: 4900.0}\nconfigurations:\n"
                 "  PLEIN: {masse: 60.0, xg_mm: -3650.0}\n  FAUX: {masse: 60.0, xg_mm: 1250.0}\n", encoding="utf-8")
    v = lire_vehicule(f)
    assert list(v.configurations) == ["PLEIN"] and v.configurations["PLEIN"].xg == pytest.approx(-3.65)
    assert {"configurations.FAUX", "repere"} <= {s for s, _ in v.avertissements}


def test_grilles_gardent_le_zero(tmp_path: Path) -> None:
    """Dérivées, écarts et gains se réfèrent à 0 : ajouté s'il manque, gardé par le mode rapide."""
    f = tmp_path / "v.yaml"
    f.write_text("etude: {alpha: [-3, -1, 1, 3], braquage: {de: -3, a: 12, pas: 1}}\n", encoding="utf-8")
    v = lire_vehicule(f)
    assert v.grilles.alpha.tolist() == [-3, -1, 0, 1, 3] and any("0 ajouté" in m for _, m in v.avertissements)
    assert 0.0 in v.grilles.reduites().braquage


def test_rapide_braquages_min_nul_max(tmp_path: Path) -> None:
    """Section C en ``--rapide`` : la butée et zéro ; sans butée, les bords de la grille."""
    from types import SimpleNamespace

    from carac.figures import Atelier

    f = tmp_path / "v.yaml"
    f.write_text("etude: {braquage: {de: -20, a: 20, pas: 1}}\n", encoding="utf-8")
    g = lire_vehicule(f).grilles
    rapide, complet = SimpleNamespace(g=g.reduites()), SimpleNamespace(g=g)
    assert Atelier._braquages(rapide, 15.0).tolist() == [-15.0, 0.0, 15.0]
    assert Atelier._braquages(rapide, None).tolist() == [-20.0, 0.0, 20.0]
    assert len(Atelier._braquages(complet, 15.0)) == 41


# -- le branchement d'un modèle ------------------------------------------------------------


EXTERNE = DOSSIER / "EXEMPLE_EXTERNE" / "mon_modele.py"
LREF, SREF = 0.15, 0.0176715


def _externe() -> Source:
    return charger_source(f"{EXTERNE}:calcul_aero", {"lref": LREF, "sref": SREF})


def _controles(fonction: Any, **reference: float) -> list[contrat.Controle]:
    source = Source(fonction, reference.get("lref", LREF), reference.get("sref", SREF))
    return contrat.verifier(Aero(source), [0.6, 1.2, 2.0], {"xcdg": -1.8, "ipropu": 1})


def test_noms_standard_partout_les_memes() -> None:
    """Une seule forme standard : celle des outils, celle de la surcouche livrée, celle que carac demande."""
    sys.path.insert(0, str(MODELE_AERO_DIR / "OUTILS"))
    try:
        sq = importlib.import_module("squelettes")
    finally:
        sys.path.remove(str(MODELE_AERO_DIR / "OUTILS"))
    assert list(NOMS.values()) and set(NOMS.values()) == set(ENTREES) == set(sq.PARAMETRES_STANDARD)
    assert set(SORTIES_REQUISES) | set(SORTIES_CONTROLE) == set(sq.SORTIES_STANDARD)
    assert list(ENTREES) == list(sq.PARAMETRES_STANDARD)


def test_modele_externe_conforme_et_physique_retrouvee() -> None:
    """Foyer à 0,75 m du culot d'une fusée de 3 m, gouvernes à 0,15 m : lus tels quels depuis le nez."""
    controles = {c.nom: c for c in _controles(_externe().fonction)}
    assert not contrat.fautes(list(controles.values()))
    assert controles["Foyer en tangage (alpha)"].detail == controles["Foyer en lacet (beta)"].detail == "x = −2,25 m du nez"
    assert controles["Gouvernes en tangage (DM)"].detail == "x = −2,85 m du nez"
    aero = Aero(_externe())
    d = stabilite.foyers(stabilite.derivees(aero, {"xcdg": -1.8}, np.array([0.6, 2.0])), -1.8)
    assert d["marge"].to_numpy() == pytest.approx([3.0, 3.0]) and d["x_foyer"].to_numpy() == pytest.approx([-2.25, -2.25])


def _avec(**entrees: Any) -> Any:
    """Le modèle externe, ses **entrées** mal lues : la faute type d'un adaptateur."""
    def fonction(df: pd.DataFrame) -> pd.DataFrame:
        sortie = _externe().fonction(df.assign(**{c: f(df) for c, f in entrees.items()}))
        return sortie.assign(iDomai=1)
    return fonction


def _sortie(**sorties: Any) -> Any:
    """Le modèle externe, des **sorties** fausses."""
    def fonction(df: pd.DataFrame) -> pd.DataFrame:
        s = _externe().fonction(df)
        return s.assign(**{c: f(s, df) for c, f in sorties.items()})
    return fonction


ROTATIONS = ("P_deg", "Q_deg", "R_deg", "alpha_point", "beta_point")


@pytest.mark.parametrize(("fonction", "nom", "explication"), [
    (_avec(xcdg=lambda d: 0.0 * d["xcdg"]), "Cm au CDG, xcdg", "pas transportés"),
    (_avec(xcdg=lambda d: -d["xcdg"]), "Cm au CDG, xcdg", "signe inversé"),
    (_avec(xcdg=lambda d: d["xcdg"] / 1000.0), "Cm au CDG, xcdg", "mm au lieu de m"),
    (_avec(xcdg=lambda d: d["xcdg"] * 1000.0), "Cn au CDG, xcdg", "m au lieu de mm"),
    (_avec(ycdg=lambda d: -d["ycdg"]), "Cl au CDG, ycdg", "signe inversé"),
    (_avec(zcdg=lambda d: -d["zcdg"]), "Cm au CDG, zcdg", "signe inversé"),
    (_avec(**{r: (lambda d, r=r: np.degrees(d[r])) for r in ROTATIONS}), "Cmq", "deg/s"),
    (_avec(**{r: (lambda d, r=r: np.radians(d[r])) for r in ROTATIONS}), "Cnr", "convertie deux fois"),
    (_avec(**{r: (lambda d, r=r: 2.0 * d[r]) for r in ROTATIONS}), "Clp", "L/V"),
    (_avec(beta_point=lambda d: 0.0 * d["beta_point"]), "Cnbp", "n'entre pas"),
    (_sortie(CN=lambda s, d: -s["CN"]), "CN_tot sans rotation", "signe inversé"),
    (_sortie(Fz=lambda s, d: -s["Fz"]), "Fz", "signe inversé"),
    (_sortie(Cm=lambda s, d: s["Cm_tot"] + 0.1), "Cm_tot sans rotation", "écart"),
    (_sortie(CY=lambda s, d: s["CY"].where(d.index < 3)), "CY_tot sans rotation", "non finie"),
])
def test_contrat_nomme_l_erreur_de_convention(fonction: Any, nom: str, explication: str) -> None:
    fautes = {c.nom: c.detail for c in contrat.fautes(_controles(fonction))}
    assert nom in fautes and explication in fautes[nom], fautes


def test_contrat_references_et_etat_garde() -> None:
    fonction = _externe().fonction
    assert {"Fx", "Fy", "Fz"} <= {c.nom for c in contrat.fautes(_controles(fonction, sref=2 * SREF))}
    assert {"My", "Mz", "Cmq", "Cm au CDG, xcdg"} <= {c.nom for c in contrat.fautes(_controles(fonction, lref=2 * LREF))}

    def a_memoire(df: pd.DataFrame) -> pd.DataFrame:  # chaque ligne garde un peu de la précédente
        s = fonction(df)
        return s.assign(CN=s["CN"] + 0.1 * s["CN"].shift(fill_value=0.0))

    assert "Une ligne, un point" in {c.nom for c in contrat.fautes(_controles(a_memoire))}
    inverse = _sortie(Cm=lambda s, d: -s["Cm"], Cm_tot=lambda s, d: -s["Cm_tot"], My=lambda s, d: -s["My"])
    assert "Cm au CDG, xcdg" in {c.nom for c in contrat.fautes(_controles(inverse))}


@pytest.mark.parametrize(("fonction", "message"), [
    (lambda f, d: f(d).iloc[1:], "une par entrée"),
    (lambda f, d: f(d).to_numpy(), "DataFrame"),
    (lambda f, d: f(d).rename(columns={"iDomai": "idomai"}), "idomai → iDomai"),
    (lambda f, d: f(d).drop(columns="Cmap"), "Cmap"),
    (lambda f, d: f(d).assign(iDomai=0.5), "entier"),
    (lambda f, d: pd.concat([d, f(d)], axis=1).sort_values("Mach"), "réordonnées"),
    (lambda f, d: pd.concat([d.assign(alpha_deg=np.radians(d["alpha_deg"])), f(d)], axis=1), "alpha_deg"),
])
def test_forme_de_la_sortie_controlee_a_chaque_appel(fonction: Any, message: str) -> None:
    aero = Aero(Source(lambda d: fonction(_externe().fonction, d), LREF, SREF))
    with pytest.raises(ErreurModele, match=message):
        aero.calculer(aero.plan({"xcdg": -1.8}, alpha=[3.0, 1.0], mach=[2.0, 0.6]))


def test_colonnes_de_controle_facultatives() -> None:
    """Sans totaux ni efforts, la carte se fait ; ce qu'ils vérifiaient est signalé, pas passé sous silence."""
    controles = _controles(lambda d: _externe().fonction(d)[list(SORTIES_REQUISES)])
    assert not contrat.fautes(controles)
    assert {"Fx", "My", "Cm_tot sans rotation"} <= {c.nom for c in controles if c.etat == contrat.A_REGARDER}


def test_sources_refusees(tmp_path: Path) -> None:
    with pytest.raises(ErreurModele, match="lref et sref"):
        charger_source(f"{EXTERNE}:calcul_aero")
    with pytest.raises(ErreurModele, match="pas de fonction"):
        charger_source(f"{EXTERNE}:autre", {"lref": 1.0, "sref": 1.0})
    with pytest.raises(ErreurModele, match="quelle fonction"):
        charger_source(str(EXTERNE))
    with pytest.raises(ErreurModele, match="introuvable"):
        charger_source(tmp_path / "rien")
    (tmp_path / "casse.py").write_text("import module_absent\n")
    with pytest.raises(ErreurModele, match="module_absent"):
        charger_source(f"{tmp_path / 'casse.py'}:f", {"lref": 1.0, "sref": 1.0})


def test_avertissement_du_modele_repris_une_fois() -> None:
    import warnings as w

    def bavard(df: pd.DataFrame) -> pd.DataFrame:
        w.warn("hors table", stacklevel=1)
        return _externe().fonction(df)  # type: ignore[no-any-return]

    recus: list[tuple[str, str]] = []
    aero = Aero(Source(bavard, LREF, SREF), avertir=lambda s, m: recus.append((s, m)))
    aero.calculer(aero.plan({}, mach=[1.0]))
    assert recus == [("modele", "le modèle avertit : hors table")]


def test_dispersions_d_une_fonction_externe(tmp_path: Path) -> None:
    """Un argument ``n_tirage`` suffit : le tirage varie le moins vite, colonne ``tirage`` rendue."""
    (tmp_path / "disp.py").write_text(
        f"import sys\nsys.path.insert(0, {str(EXTERNE.parent)!r})\nimport numpy as np, pandas as pd\nimport mon_modele\n"
        "def calcul_aero(df, n_tirage=None, graine=None):\n"
        "    if n_tirage is None:\n        return mon_modele.calcul_aero(df)\n"
        "    b = np.random.default_rng(graine).normal(size=n_tirage)\n"
        "    return pd.concat([mon_modele.calcul_aero(df).assign(tirage=i + 1, CA=lambda s: s.CA + b[i]) "
        "for i in range(n_tirage)], ignore_index=True)\n")
    aero = Aero(charger_source(f"{tmp_path / 'disp.py'}:calcul_aero", {"lref": LREF, "sref": SREF}))
    plan = aero.plan({"xcdg": -1.8}, mach=[0.6, 2.0], alpha=[0.0, 4.0])
    s = aero.calculer(plan, 3, graine=1)
    assert s["tirage"].tolist() == [1] * 4 + [2] * 4 + [3] * 4 and s["mach"].tolist() == plan["mach"].tolist() * 3
    assert s.groupby("tirage")["CA"].first().nunique() == 3


def test_script_sur_le_modele_externe(tmp_path: Path) -> None:
    """Sans Fortran : l'exemple livré, du YAML au site."""
    yaml = DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml"
    assert _main()(["--vehicule", str(yaml), "--controler"]) == 0
    assert _main()(["--vehicule", str(yaml), "--rapide", "--site-seul", "--sortie", str(tmp_path)]) == 0
    resume = (tmp_path / "RESUME.txt").read_text(encoding="utf-8")
    assert "Modèle maison 0.1" in resume and "3,00" in resume and "−2,250" in resume


def test_script_refuse_un_modele_faux(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "faux.py").write_text(
        f"import sys\nsys.path.insert(0, {str(EXTERNE.parent)!r})\nimport mon_modele\n"
        "def calcul_aero(df):\n    return mon_modele.calcul_aero(df.assign(xcdg=-df['xcdg']))\n")
    yaml = tmp_path / "v.yaml"
    yaml.write_text((DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml").read_text().replace("mon_modele.py", "faux.py"))
    commun = ["--vehicule", str(yaml), "--rapide", "--site-seul", "--sortie", str(tmp_path / "S"), "--sections", "D"]
    assert _main()(commun) == 2 and not (tmp_path / "S").exists()
    assert "signe inversé" in " ".join(capsys.readouterr().out.split())
    assert _main()([*commun, "--passer-outre"]) == 0
    assert "à ne pas croire" in (tmp_path / "S" / "RESUME.txt").read_text(encoding="utf-8")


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
    f.write_text("nom: essai\nconfigurations:\n  PLEIN: {masse: 62.0, xg_mm: -3650.0, ipropu: 1}\n",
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
    v = lire_vehicule(DOSSIER / "vehicule.yaml")
    aero = Aero(charger_source())
    for c in v.configurations.values():
        d = stabilite.foyers(stabilite.derivees(aero, aero.config(c), np.array([0.5, 1.1, 1.8])), c.xg)
        assert np.allclose((c.xg - d["x_foyer"]) / aero.l_ref, d["marge"])
        assert (d["marge"] > 0.0).all()  # la fusée livrée est statiquement stable


@avec_modele
def test_modele_livre_conforme_et_cdg_en_metres() -> None:
    """Le point de référence des tables (1,2 m du culot, nez à 4,9 m) est à −3,700 m du nez ; mm du YAML → m."""
    v = lire_vehicule(DOSSIER / "vehicule.yaml")
    aero = Aero(charger_source(MODELE_AERO_DIR))
    assert aero.x_ref == -3.7
    assert aero.config(v.configurations["PLEIN"]) == {"xcdg": -3.65, "ycdg": 0.0, "zcdg": 0.0, "ipropu": 1}
    assert not contrat.fautes(contrat.verifier(aero, [0.5, 1.1, 1.8], aero.config(v.configurations["PLEIN"])))


@avec_modele
def test_amortissement_lu_egal_a_la_pente_des_totaux() -> None:
    """Cmq, Clp, Cnr en sortie du modèle = la dérivée des coefficients totaux par la vitesse réduite."""
    v = lire_vehicule(DOSSIER / "vehicule.yaml")
    aero = Aero(charger_source())
    point = {**aero.neutre(), **aero.config(v.configurations["PLEIN"]), "mach": 0.8, "alpha": 3.0, "altitude": 0.0}
    nul = aero.calculer(pd.DataFrame([point])).iloc[0]
    for vitesse, total, derivee in (("p", "Cl", "Clp"), ("q", "Cm", "Cmq"), ("r", "Cn", "Cnr")):
        d = aero.calculer(pd.DataFrame([{**point, vitesse: 10.0}])).iloc[0]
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


# -- site : recette, figures par vue, serveur local --------------------------------------


def _table_modele(**valeurs: Any) -> pd.DataFrame:
    """Une table comme en rend ``Aero.calculer`` : les 19 entrées, ``idomai``, un coefficient."""
    aero = Aero(_externe())
    t = aero.plan({"xcdg": -1.8, "ipropu": 1}, mach=[0.5, 0.95], alpha=[0.0, 5.0])
    return t.assign(idomai=1, CN=t["alpha"] * 0.1, **valeurs)


def test_registre_recette_et_figures_de_chaque_condition(tmp_path: Path) -> None:
    """Recette = entrées constantes par configuration ; figures rattachées à leurs conditions, chemins relatifs au site."""
    from carac import site

    r = site.Registre()
    tables = {"A": _table_modele(), "B": _table_modele(xcdg=-1.6)}
    sources = {k: {"df": t} for k, t in tables.items()}
    f = r.ajouter("courbes", "B_POLAIRES", "01_INCIDENCE", sources, {"CN": specs.CN}, {"alpha": specs.ALPHA}, {"mach": specs.FP_MACH})
    assert f["recette"] is True
    recettes = {s["conf"]: s["recette"] for s in f["sources"]}
    assert recettes["B"]["xcdg"] == -1.6 and recettes["A"]["ipropu"] == 1.0
    assert "mach" not in recettes["A"] and "alpha" not in recettes["A"]  # ce qui varie n'est pas une recette
    base = tmp_path / "SORTIE" / "B_POLAIRES" / "01_INCIDENCE"
    ecrits = [base / "ALPHA" / "M_0.95" / "CN_vs_alpha.svg", base / "ALPHA" / "M_0.5" / "CN_vs_alpha.png",
              base / "ALPHA" / "SUPERPOSITION" / "CN_vs_alpha_by_M.svg", base / "ALPHA" / "M_0.95" / "CA_vs_alpha.svg"]
    r.figures(f, {"CN": specs.CN}, ecrits, {"mach": specs.FP_MACH}, base)
    lot = r.exporter(tmp_path / "SORTIE")[0]["fichiers"]["CN"]
    assert [(x["chemin"], x["cond"], x["superpose"]) for x in lot] == [
        ("B_POLAIRES/01_INCIDENCE/ALPHA/M_0.95/CN_vs_alpha.svg", {"mach": 0.95}, False),
        ("B_POLAIRES/01_INCIDENCE/ALPHA/SUPERPOSITION/CN_vs_alpha_by_M.svg", {}, True)]
    # une famille calculée d'autre chose que le modèle ne se recalcule pas
    g = r.ajouter("courbes", "D_STABILITE", "01_TANGAGE", {"A": {"df": pd.DataFrame({"mach": [0.5], "CNa": [2.0]})}},
                  {"CNa": specs.CNA}, {"mach": specs.MACH})
    assert "recette" not in g


def test_registre_nomme_les_grandeurs_nulles() -> None:
    from carac.figures import Atelier

    sources = {"A": {"df": _table_modele(CY=0.0, Cl=np.nan)}}
    vides = Atelier._vides(sources, {"CN": specs.CN, "CY": specs.CY, "Cl": specs.CL_ROULIS})
    assert vides == {"CY": "identiquement nul", "Cl": "aucune valeur"}


def test_contour_sans_set_path_effects() -> None:
    """Matplotlib < 3.8 : un ContourSet n'est pas un Artist, les effets vont sur ses collections."""
    from carac.habillage import _effets_contour

    class Collection:
        def __init__(self) -> None:
            self.effets: list[Any] = []

        def set_path_effects(self, e: list[Any]) -> None:
            self.effets = e

    class Ancien:  # pas de set_path_effects : ce que rend contour() avant Matplotlib 3.8
        def __init__(self) -> None:
            self.collections = [Collection(), Collection()]

    ancien = Ancien()
    _effets_contour(ancien, ["trait"])
    assert all(c.effets == ["trait"] for c in ancien.collections)
    recent = Collection()  # Matplotlib ≥ 3.8 : l'objet a set_path_effects
    _effets_contour(recent, ["trait"])
    assert recent.effets == ["trait"]


def test_silhouette_peinte_de_la_plus_lointaine_a_la_plus_proche() -> None:
    """Nez à gauche, haut en haut : on voit la fusée depuis y < 0 ; la facette en y = −1 passe par-dessus."""
    from carac.silhouette import ordre_peintre

    tri = np.zeros((3, 3, 3))
    tri[:, :, 1] = np.array([-1.0, 1.0, 0.0])[:, None]
    assert ordre_peintre(tri).tolist() == [1, 2, 0]


def _serveur(tmp_path: Path) -> Any:
    import threading

    from carac.serveur import Calculateur, creer_serveur

    v = lire_vehicule(DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml")
    (tmp_path / "CARTE_IDENTITE.html").write_text("<!DOCTYPE html><p>site</p>", encoding="utf-8")
    serveur = creer_serveur(Calculateur(Aero(_externe()), v.configurations), tmp_path, 0)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur, v


def _http(serveur: Any, chemin: str, corps: Any = None, type_: str = "application/json") -> tuple[int, Any]:
    import urllib.error
    import urllib.request

    url = f"http://127.0.0.1:{serveur.server_address[1]}{chemin}"
    donnees = None if corps is None else (corps if isinstance(corps, bytes) else json.dumps(corps).encode())
    requete = urllib.request.Request(url, data=donnees, headers={"Content-Type": type_} if donnees is not None else {})
    try:
        with urllib.request.urlopen(requete, timeout=20) as r:
            texte = r.read().decode()
            return r.status, json.loads(texte) if r.headers.get("Content-Type", "").startswith("application/json") else texte
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def test_serveur_calcule_comme_aero_et_garde_les_notes(tmp_path: Path) -> None:
    serveur, v = _serveur(tmp_path)
    try:
        code, etat = _http(serveur, "/api/etat")
        assert code == 200 and [p["col"] for p in etat["parametres"]] == list(NOMS)
        assert etat["coefficients"][:13] == ["CA", "CN", "CY", "Cl", "Cm", "Cn", "Clp", "CYr", "Cmq", "CNq", "Cnr", "Cmap", "Cnbp"]
        conf = next(iter(v.configurations))
        code, r = _http(serveur, "/api/calcul", {"conf": conf, "fixes": {"beta": 2.0},
                                                 "points": {"mach": [0.87, 0.87], "alpha": [0.0, 4.0]},
                                                 "colonnes": ["CN", "x_cp", "dCm_dm"]})
        assert code == 200 and r["n"] == 2
        aero = Aero(_externe())
        attendu = aero.calculer(aero.plan({**aero.config(v.configurations[conf]), "beta": 2.0}, mach=[0.87], alpha=[0.0, 4.0]))
        assert r["colonnes"]["CN"] == pytest.approx(attendu["CN"].tolist())
        assert r["colonnes"]["beta"] == [2.0, 2.0] and r["colonnes"]["xcdg"] == attendu["xcdg"].tolist()
        assert r["colonnes"]["x_cp"][0] is None and r["colonnes"]["dCm_dm"] == [0.0, 0.0]
        for corps, message in (({"points": {"zz": [1]}}, "inconnue"), ({"points": {"mach": [1, 2], "alpha": [1]}}, "longueur"),
                               ({"conf": "?", "points": {"mach": [1]}}, "configuration"),
                               ({"points": {"mach": ["x"]}}, "nombre fini")):
            code, e = _http(serveur, "/api/calcul", corps)
            assert code == 400 and message in e["erreur"]
        assert _http(serveur, "/api/calcul", b"{}", "text/plain")[0] == 415  # pas de formulaire d'un autre site
        assert _http(serveur, "/api/annotations") == (200, {"annotations": None})
        notes = {"version": 1, "modifie": "2026-01-01", "vues": {"page=accueil": {"commentaire": "é"}}, "rapport": {}, "ajouts": {}}
        assert _http(serveur, "/api/annotations", notes)[0] == 200
        assert _http(serveur, "/api/annotations")[1]["annotations"] == notes
        assert _http(serveur, "/api/annotations", [1])[0] == 400
        assert json.loads((tmp_path / "ANNOTATIONS.json").read_text(encoding="utf-8")) == notes
        assert _http(serveur, "/CARTE_IDENTITE.html")[0] == 200
    finally:
        serveur.shutdown()
        serveur.server_close()


def test_servir_seul_sans_site_refuse(tmp_path: Path) -> None:
    yaml = DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml"
    assert _main()(["--vehicule", str(yaml), "--servir-seul", "--sortie", str(tmp_path / "rien")]) == 1
