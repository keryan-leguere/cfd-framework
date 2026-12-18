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
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import pytest

from cfd_validation.paths import MODELE_AERO_DIR

DOSSIER = MODELE_AERO_DIR / "CARACTERISTIQUE_MODELE"
if str(DOSSIER) not in sys.path:
    sys.path.insert(0, str(DOSSIER))

from carac import contrat, dynamique, equilibre, silhouette, specs, stabilite, trajectoire  # noqa: E402
from carac.aero import NOMS, Aero  # noqa: E402
from carac.figures import _virgule  # noqa: E402
from carac.modele import (  # noqa: E402
    ENTREES,
    SORTIES_CONTROLE,
    SORTIES_REQUISES,
    ErreurModele,
    Source,
    charger_source,
    lire_domaines,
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


GRILLE = np.arange(-20.0, 21.0, 2.0)


def test_racine_la_plus_proche_du_braquage_nul() -> None:
    def une(f: Any) -> tuple[float, float]:
        d, r = equilibre.resoudre_braquages(lambda i, d: f(d), 1, [GRILLE])
        return float(d[0, 0]), float(r[0, 0])

    assert une(lambda d: 2.0 - 0.5 * d) == pytest.approx((4.0, 0.0))
    assert une(lambda d: (d + 6.0) * (d - 3.0))[0] == pytest.approx(3.0)  # deux racines, −6 et +3
    assert une(lambda d: np.tanh(d - 4.321) * (1.0 + d**2))[0] == pytest.approx(4.321)  # non linéaire dans l'intervalle
    # un changement de signe par saut (à 3) n'est pas une racine : c'est 11 qu'il faut
    assert une(lambda d: np.where(d < 3.0, -1.0, np.where(d < 10.0, 1.0, 11.0 - d)))[0] == pytest.approx(11.0)
    # une valeur non calculable sur la grille (hors domaine) n'empêche pas de trouver à côté
    assert une(lambda d: np.where(np.abs(d) > 12.0, np.nan, 2.0 - 0.5 * d))[0] == pytest.approx(4.0)
    d, r = une(lambda d: 1.0 + 0.0 * d)
    assert (d, r) == (0.0, 1.0)  # gouverne sans effet : on ne braque pas pour rien


def test_trois_moments_annules_ensemble_gouvernes_couplees() -> None:
    """Chaque gouverne agit sur les trois moments, non linéairement : on doit retomber sur la solution posée."""
    rng = np.random.default_rng(3)
    n = 300
    solution = rng.uniform(-12.0, 12.0, (n, 3))
    efficacites = np.array([[0.05, 0.004, 0.006], [0.01, -0.5, 0.02], [0.008, 0.015, -0.4]])

    def moments(i: np.ndarray, d: np.ndarray) -> np.ndarray:
        e = d - solution[i]
        return e @ efficacites.T + 1e-3 * np.stack([0.1 * e[:, 0] * e[:, 1], e[:, 1] ** 2, e[:, 2] * e[:, 0]], axis=1)

    d, r = equilibre.resoudre_braquages(moments, n, [GRILLE] * 3)
    assert np.abs(r).max() <= 1e-6
    np.testing.assert_allclose(d, solution, atol=1e-5)


def test_moments_nuls_un_par_un_et_non_leur_somme() -> None:
    """Cl = +0,1 et Cn = −0,1 (somme nulle) n'est pas un équilibre : le roulis n'a ici aucune gouverne."""
    def moments(i: np.ndarray, d: np.ndarray) -> np.ndarray:
        return np.stack([0.1 + 0.0 * d[:, 0], 1.0 - 0.5 * d[:, 1], -0.1 + 0.0 * d[:, 2]], axis=1)

    d, r = equilibre.resoudre_braquages(moments, 1, [GRILLE] * 3)
    assert abs(r.sum()) < 1e-9 and np.abs(r).max() == pytest.approx(0.1)
    assert d[0].tolist() == pytest.approx([0.0, 2.0, 0.0])  # le tangage, lui, est annulé


def _table_equilibre(butee_franchie_a: float = 2.5) -> pd.DataFrame:
    alpha = np.arange(0.0, 6.0)
    dm = -10.0 / butee_franchie_a * alpha
    return pd.DataFrame({"mach": 0.8, "alpha": alpha, "dm_eq": dm, "CN_eq": 0.1 * alpha, "Cz_eq": 0.1 * alpha,
                         "Cx_eq": 0.2 + 0.01 * alpha, "finesse_eq": 0.1 * alpha / (0.2 + 0.01 * alpha),
                         "altitude": 0.0, "dans_domaine": True, "dans_butee": np.abs(dm) <= 10.0, "Equilibre": "OUI"})


def test_point_a_la_butee_interpole_et_finesse_recalculee() -> None:
    p = equilibre.a_la_butee(_table_equilibre(), 10.0)
    assert p is not None
    assert p["alpha"] == pytest.approx(2.5)
    assert p["dm_eq"] == pytest.approx(-10.0)
    assert p["CN_eq"] == pytest.approx(0.25)
    # un rapport ne s'interpole pas : la finesse vient de Cz et Cx interpolés
    assert p["finesse_eq"] == pytest.approx(0.25 / 0.225)


def test_atteignable_finit_a_la_butee_des_deux_cotes() -> None:
    """Les polaires en nz_eq : rien au-delà de la butée, et un point exactement dessus, de chaque côté."""
    a = np.array([-4.0, -2.0, 0.0, 2.0, 4.0])
    eq = pd.DataFrame({"mach": 1.0, "alpha": a, "dm_eq": -3.0 * a, "CN_eq": 0.1 * a, "altitude": 0.0, "dans_domaine": True,
                       "dans_butee": np.abs(3.0 * a) <= 9.0})
    t = equilibre.atteignable(eq, 9.0)
    assert t["alpha"].tolist() == pytest.approx([-3.0, -2.0, 0.0, 2.0, 3.0])
    assert t["dm_eq"].tolist() == pytest.approx([9.0, 6.0, 0.0, -6.0, -9.0])
    assert t["CN_eq"].iloc[-1] == pytest.approx(0.3)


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
    code = _main()(["--rapide", "--sections", "D", "E", "--sortie", str(tmp_path),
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
                    "--jobs", "1", "--formats", "png"])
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
    assert aero.config(v.configurations["PLEIN"]) == {"xcdg": -3.65, "ycdg": 0.0, "zcdg": 0.0, "ipropu": 1,
                                                        "pp1": 0.0, "pp2": 0.0, "pp3": 0.0}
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
    nz = next(f for f in d["familles"] if f["id"] == "F_MANOEUVRABILITE/05_EN_FACTEUR_DE_CHARGE")
    assert nz["reperes_x"] == [[1.0, "nz = 1"]] and nz["x"]["col"] == "nz_eq"
    assert {"alpha_eq", "dm_eq", "CA_eq", "CN_eq", "Cz_eq", "Cx_eq", "finesse_eq", "Cmq"} <= {g["cle"] for g in nz["grandeurs"]}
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
    return t.assign(idomai=1, dans_domaine=True, CN=t["alpha"] * 0.1, **valeurs)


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


# -- trajectoire, domaines, grilles choisies, altitude, PP -------------------------------------


def test_types_de_trajectoire() -> None:
    attendu = {"1DOF": (), "2DOF": (), "3DOF_MASSE_PONCTUELLE": (), "3DOF_TANGAGE": (("Cm", "dm"),),
               "4DOF": (("Cl", "dl"), ("Cm", "dm")), "5DOF": (("Cm", "dm"), ("Cn", "dn")),
               "6DOF": (("Cl", "dl"), ("Cm", "dm"), ("Cn", "dn"))}
    assert {n: t.axes_equilibre for n, t in trajectoire.TRAJECTOIRES.items()} == attendu
    t = trajectoire.lire_trajectoire("3dof_tangage")
    assert t.montre("Cmq") and not t.montre("CY") and not t.montre("Cnr") and t.montre("coefficient_maison")
    assert trajectoire.lire_trajectoire({"efforts": ["A", "N", "Y", "m"]}).axes_equilibre == (("Cm", "dm"),)
    with pytest.raises(trajectoire.ErreurTrajectoire, match="3DOF_TANGAGE"):
        trajectoire.lire_trajectoire("7DOF")


def test_types_de_trajectoire_identiques_a_cfd_doe() -> None:
    doe = pytest.importorskip("cfd_doe.data.trajectoires")
    noms = {n for n in dir(doe) if n.isupper()}
    table = next(v for v in (getattr(doe, n) for n in noms) if isinstance(v, dict) and "3DOF_TANGAGE" in v)
    assert set(table) == set(trajectoire.TRAJECTOIRES)


def test_domaine_zero_nomme_est_un_domaine() -> None:
    assert lire_domaines({"domaines": {1: "sub"}}) == {"domaines": {1: "sub"}, "hors_domaine": (0,), "hors_domaine_declare": False}
    assert lire_domaines({"domaines": {0: "sub", "1": "super"}}) == {
        "domaines": {0: "sub", 1: "super"}, "hors_domaine": (), "hors_domaine_declare": False}
    assert lire_domaines({"domaines": {0: "Hors tables", 1: "sub"}})["hors_domaine"] == (0,)
    assert lire_domaines({"domaines": {0: "sub"}, "hors_domaine": [-1]})["hors_domaine"] == (-1,)
    # le YAML l'emporte sur les noms du modèle, numéro par numéro
    assert lire_domaines({"domaines": {0: "lent"}}, {1: "rapide"})["domaines"] == {1: "rapide", 0: "lent"}


@pytest.mark.parametrize("declare, exclus", [
    (None, {0, -3}), ([7], {7}), ([0, 7], {0, 7}), ([-3], {-3}), ([], set()),
])
def test_hors_domaine_dit_quels_idomai_exclure_de_l_equilibrage(declare: Any, exclus: set[int]) -> None:
    """Le modèle rend des nombres partout, avec iDomai 0, 7 puis -3 selon le Mach : seule la clé exclut."""
    externe = _externe()

    def modele(df: pd.DataFrame) -> pd.DataFrame:
        return externe.fonction(df).assign(iDomai=np.select([df["Mach"] < 1.0, df["Mach"] < 1.5], [0, 7], -3))

    aero = Aero(Source(modele, LREF, SREF, **lire_domaines({} if declare is None else {"hors_domaine": declare})))
    eq = equilibre.equilibrer(aero, {"xcdg": -1.8}, [0.6, 1.2, 2.0], [0.0, 2.0], (("Cm", "dm"),), {"dm": GRILLE}, {"dm": 20.0})
    hors = eq["idomai"].isin(exclus)
    assert set(eq["idomai"]) == {0, 7, -3}
    assert (eq["Equilibre"] == np.where(hors, "HORS", "OUI")).all()
    assert (eq["dans_butee"] == ~hors).all()
    assert (eq["dm_eq"].isna() == hors).all() and (eq["CN_eq"].isna() == hors).all()
    assert (eq["blocage"] == np.where(hors, "hors domaine", "")).all()


#: Le modèle externe de l'exemple, complété : roulis (δl, β), couplage δl → Cn, effet d'altitude et de PP1
#: sur CA et Cm, et iDomai 0 = subsonique.
MODELE_COMPLET = '''
import importlib.util
import numpy as np

spec = importlib.util.spec_from_file_location("mon_modele_base", {chemin!r})
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
origine = base.code_maison


def calcul_aero(df):
    def code(mach, alpha, beta, dm, dn, propulsion):
        cx, cy, cz, cl, cm, cn = origine(mach, alpha, beta, dm, dn, propulsion)
        dl = np.radians(df["DL"])
        cm = cm - 1.0e-5 * df["Altitude_m"] * alpha
        return cx - 1.0e-5 * df["Altitude_m"] - 0.1 * df["PP1"], cy, cz, 2.0 * dl - 0.3 * beta, cm, cn + 0.4 * dl
    base.code_maison = code
    sortie = base.calcul_aero(df)
    return sortie.assign(iDomai=sortie["iDomai"] - 1)
'''


def _etude_complete(tmp_path: Path, **etude: Any) -> Path:
    import yaml

    (tmp_path / "complet.py").write_text(MODELE_COMPLET.format(chemin=str(DOSSIER / "EXEMPLE_EXTERNE" / "mon_modele.py")), encoding="utf-8")
    d = yaml.safe_load((DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml").read_text(encoding="utf-8"))
    d["modele"].update(source="complet.py:calcul_aero", domaines={0: "subsonique", 1: "supersonique"}, hors_domaine=-1)
    d["trajectoire"] = etude.pop("trajectoire", "6DOF")
    d["configurations"]["PLEIN"]["PP1"] = 1.0
    d["etude"].update(mach=[0.6, 0.9, 1.2, 2.0], mach_polaires=[0.6, 2.0], alpha=[-5, 0, 2, 5, 8], beta=[-4, 0, 4],
                      altitude_carte=[0, 5000, 10000], **etude)
    f = tmp_path / "v.yaml"
    f.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    return f


def _atelier(f: Path, tmp_path: Path) -> Any:
    from carac.figures import Atelier

    v = lire_vehicule(f)
    aero = Aero(charger_source(None, v.modele, f.parent), (float(v.grilles.mach[0]), float(v.grilles.mach[-1])))
    return Atelier(v, aero, None, tmp_path / "S", figures=False, avertir=v.avertissements.ajouter)


def test_equilibre_complet_verifie_par_le_modele(tmp_path: Path) -> None:
    """Le point rendu, rejoué hors de toute la chaîne, donne Cl = Cm = Cn = 0, dérapage, altitude et PP compris."""
    at = _atelier(_etude_complete(tmp_path), tmp_path)
    c = at.confs[0]
    assert set(at.selon_z) == {"CA", "Cm"}
    eq = at.equilibrer(c, [0.6, 2.0], [0.0, 2.0], betas=[0.0, 4.0], altitudes=(0.0, 10000.0))
    assert (eq["Equilibre"] == "OUI").all() and len(eq) == 16
    rejoue = charger_source(None, at.v.modele, tmp_path).fonction(pd.DataFrame({
        **{n: 0.0 for n in ENTREES}, "Mach": eq["mach"], "Altitude_m": eq["altitude"], "alpha_deg": eq["alpha"], "beta_deg": eq["beta"],
        "DL": eq["dl_eq"], "DM": eq["dm_eq"], "DN": eq["dn_eq"], "xcdg": -1.8, "iPropu": 1, "PP1": 1.0}))
    assert np.abs(rejoue[["Cl", "Cm", "Cn"]].to_numpy()).max() < 1e-9
    derape = eq[eq["beta"] != 0.0]
    assert (derape["dl_eq"].abs() > 0.1).all() and (derape["dn_eq"].abs() > 0.1).all()
    # l'altitude change Cm, donc le braquage d'équilibre : il est refait, pas recopié
    a = eq[(eq["mach"] == 2.0) & (eq["alpha"] == 2.0) & (eq["beta"] == 0.0)].set_index("altitude")["dm_eq"]
    assert a[0.0] != pytest.approx(a[10000.0], abs=1e-3)


def test_tout_le_modele_complet_en_6dof_et_en_tangage(tmp_path: Path) -> None:
    """Domaine 0 valide partout, effets d'altitude et de PP1 tracés, figures de la trajectoire seulement."""
    sections = ("polaires", "gouvernes", "stabilite", "equilibrage", "manoeuvrabilite", "dynamique", "performances", "identite")
    ids = {}
    for nom in ("6DOF", "3DOF_TANGAGE", "1DOF"):
        at = _atelier(_etude_complete(tmp_path, trajectoire=nom, pp1=[0.0, 0.5, 1.0]), tmp_path)
        assert at.domaines.hors == (-1,) and at.domaines.idomai == (0, 0, 1, 1)
        for s in sections:
            getattr(at, s)()
        from carac.site import tables_point

        assert tables_point(at) is not None
        ids[nom] = {f["id"]: [q["cle"] for q in f["grandeurs"]] for f in at.site.familles}
    six, plan, un = ids["6DOF"], ids["3DOF_TANGAGE"], ids["1DOF"]
    assert set(six["B_POLAIRES/05_ALTITUDE_EN_ABSCISSE"]) == {"CA", "Cm", "Cz", "Cx", "finesse"}  # seulement ce qui en dépend
    assert set(six["B_POLAIRES/07_PP1_EN_ABSCISSE"]) == {"CA", "Cz", "Cx", "finesse"}
    assert {"C_GOUVERNES/05_ROULIS", "E_EQUILIBRE/07_EN_DERAPAGE", "B_POLAIRES/02_DERAPAGE"} <= set(six)
    assert six["E_EQUILIBRE/01_EN_INCIDENCE"][:3] == ["dl_eq", "dm_eq", "dn_eq"]
    assert not {"C_GOUVERNES/05_ROULIS", "C_GOUVERNES/02_LACET", "B_POLAIRES/02_DERAPAGE", "D_STABILITE/02_ROUTE"} & set(plan)
    assert plan["E_EQUILIBRE/01_EN_INCIDENCE"][0] == "dm_eq" and "dn_eq" not in plan["E_EQUILIBRE/01_EN_INCIDENCE"]
    assert not any(q in ("CY", "Cl", "Cn", "Cnr") for g in plan.values() for q in g)
    assert not any(i.startswith(("C_", "D_", "E_", "F_", "G_")) for i in un) and any(i.startswith("B_") for i in un)


def test_palier_et_nz_max_quand_le_modele_depend_de_l_altitude(tmp_path: Path) -> None:
    at = _atelier(_etude_complete(tmp_path), tmp_path)
    c = at.confs[0]
    q = at.q(carte=True)
    eq = at.equilibre(c, at.g.altitude_carte)
    man = equilibre.manoeuvrabilite(eq, c, q, at.aero.s_ref, None, at.v.butees)
    assert len(man) == len(q) and not man.duplicated(["mach", "altitude"]).any()
    ok = at.palier(c).query("Equilibre == 'OUI'")
    assert len(ok)
    # au point de palier, la portance équilibrée (axes aérodynamiques, Cz et non CN) porte le poids
    r = ok.iloc[0]
    lu = at.equilibrer(c, [r["mach"]], [r["alpha_palier"]], altitudes=(r["altitude"],)).iloc[0]
    assert lu["Cz_eq"] * r["pdyn"] * at.aero.s_ref == pytest.approx(c.masse * 9.80665, rel=2e-3)
    # Cz = CN·cos α − CA·sin α : ce n'est pas CN dès que α n'est plus petit
    a = np.radians(lu["alpha"])
    assert lu["Cz_eq"] == pytest.approx(lu["CN_eq"] * np.cos(a) - lu["CA_eq"] * np.sin(a), rel=1e-12)
    assert lu["dm_eq"] == pytest.approx(r["dm_palier"], abs=0.02)


def test_grilles_choisies_gardees_par_rapide(tmp_path: Path) -> None:
    f = _etude_complete(tmp_path, braquage_polaires=[-15, 0, 7.5], alpha_braquage=[1.0, 3.0])
    g = lire_vehicule(f).grilles
    assert g.alpha.tolist() == [-5, 0, 2, 5, 8] and g.braquage_polaires == (-15.0, 0.0, 7.5) and g.alpha_braquage == (1.0, 3.0)
    assert g.reduites().alpha.tolist() == [-5, 0, 2, 5, 8]
    assert g.alphas_equilibre.tolist() == [0, 2, 5, 8]


def test_marqueurs_de_cfd_plot_quand_il_y_a_peu_de_points() -> None:
    from carac.figures import Atelier

    def marque(n: int) -> bool:
        df = pd.DataFrame({"alpha": np.tile(np.arange(float(n)), 2), "mach": np.repeat([0.5, 0.8], n)})
        s = Atelier._marquer({"A": {"df": df, "marker": ""}}, {"alpha": specs.ALPHA}, {"mach": specs.FP_MACH})
        return "marker" not in s["A"]

    assert marque(5) and marque(15) and not marque(16)


def test_isometrie_nez_a_gauche_et_montant() -> None:
    """Axes corps unitaires : même raccourci √(2/3), nez à gauche et plus haut que le culot."""
    axes = np.stack([np.zeros((3, 3)), np.eye(3), np.eye(3)], axis=1)  # facettes dégénérées 0 → axe
    tri, _ = silhouette.isometrie(axes)
    longueurs = np.linalg.norm(tri[:, 1] - tri[:, 0], axis=1)
    np.testing.assert_allclose(longueurs, math.sqrt(2.0 / 3.0))
    nez = next(t[1] for t in tri if t[1][0] < -0.1 and t[1][1] > 0.1)
    assert nez[0] < 0.0 < nez[1]


# -- comparer plusieurs modèles --------------------------------------------------------------

#: L'exemple livré, réécrit : ``K`` fois sa force normale (au même foyer), autres lref et sref. Chaque
#: modèle a son propre ``reglages.py``, du même nom : ils ne doivent pas se mélanger.
VARIANTE = '''
import importlib.util
from reglages import K, L, S

spec = importlib.util.spec_from_file_location("base_de_la_variante", {chemin!r})
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
origine = base.code_maison


def code(mach, alpha, beta, dm, dn, propulsion):
    cx, cy, cz, cl, cm, cn = origine(mach, alpha, beta, dm, dn, propulsion)
    return cx, cy, K * cz, cl, K * cm, cn


def calcul_aero(df):
    base.code_maison = code
    r = base.calcul_aero(df)
    s, x = base.SREF / S, base.LREF / L
    for c in ("CA", "CN", "CY", "CA_tot", "CN_tot", "CY_tot"):
        r[c] *= s
    for c in ("Cl", "Cm", "Cn", "Cl_tot", "Cm_tot", "Cn_tot"):
        r[c] *= s * x
    for c in ("CYr", "CNq"):
        r[c] *= s * x
    for c in ("Clp", "Cmq", "Cnr", "Cmap", "Cnbp"):
        r[c] *= s * x * x
    return r
'''


def _variante(dossier: Path, *, k: float = 1.0, lref: float = 0.15, sref: float = 0.0176715, **sections: Any) -> Path:
    import yaml

    dossier.mkdir()
    (dossier / "variante.py").write_text(VARIANTE.format(chemin=str(EXTERNE)), encoding="utf-8")
    (dossier / "reglages.py").write_text(f"K, L, S = {k}, {lref}, {sref}\n", encoding="utf-8")
    d = yaml.safe_load((DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml").read_text(encoding="utf-8"))
    d["modele"].update(source="variante.py:calcul_aero", lref=lref, sref=sref, nom="Variante")
    d.update(sections)
    (dossier / "vehicule.yaml").write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    return dossier


def _comparer(sortie: Path, *demandes: str, sections: str = "BDE", yaml: Path | None = None) -> tuple[int, dict[str, Any], pd.DataFrame]:
    """Le script de bout en bout ; rend le code, les données du site de comparaison et ECARTS.csv."""
    code = _main()(["--vehicule", str(yaml or DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml"), "--rapide", "--site-seul", "--sections",
                    *sections, "--sortie", str(sortie), *(["--comparer", *demandes] if demandes else [])])
    dossier = sortie / "COMPARAISON"
    if not dossier.is_dir():
        return code, {}, pd.DataFrame()
    html = (dossier / "COMPARAISON.html").read_text(encoding="utf-8")
    bloc = re.search(r'<script[^>]*id="donnees"[^>]*>(.*?)</script>', html, re.S)
    assert bloc is not None
    return code, json.loads(bloc.group(1)), pd.read_csv(dossier / "ECARTS.csv", sep=None, engine="python")


def _par_grandeur(donnees: dict[str, Any], modele: str) -> dict[str, dict[str, Any]]:
    return {e["grandeur"]: e for e in donnees["comparaison"]["ecarts"] if e["modele"] == modele}


def test_comparaison_references_converties_et_force_normale_retrouvee(tmp_path: Path) -> None:
    """Trois modèles : le même sous d'autres lref/sref (écarts nuls), et CN + 10 % (retrouvé, au bon endroit)."""
    meme = _variante(tmp_path / "meme", lref=0.3, sref=0.07)
    plus = _variante(tmp_path / "plus", k=1.1)
    code, d, table = _comparer(tmp_path / "S", f"Autres refs={meme}", f"CN+10={plus}")
    assert code == 0 and d["comparaison"]["modeles"] == ["Modèle maison 0.1", "Autres refs", "CN+10"]
    identiques = _par_grandeur(d, "Autres refs")
    assert {"CN", "Cm", "Cmq", "CNq", "dm_eq"} <= set(identiques)
    assert all(e["identique"] for e in identiques.values()), [k for k, e in identiques.items() if not e["identique"]]
    e = _par_grandeur(d, "CN+10")
    for c in ("CN", "Cm"):
        assert not e[c]["identique"] and abs(e[c]["relatif"]) == pytest.approx(0.1, rel=1e-6)
    assert e["CA"]["identique"] and e["Cn"]["identique"] and e["dm_eq"]["identique"]  # foyers inchangés
    assert len(table) and any("rapportés à" in a[1] for a in d["avertissements"])
    texte = (tmp_path / "S" / "COMPARAISON" / "COMPARAISON.txt").read_text(encoding="utf-8")
    assert "CN+10" in texte and "Autres refs" in texte
    # chaque source du site dit sa configuration et son modèle, les valeurs sont celles de son modèle
    f = next(f for f in d["familles"] if f["id"] == "B_POLAIRES/01_INCIDENCE")
    assert [s["conf"] for s in f["sources"]] == [f"PLEIN · {m}" for m in d["comparaison"]["modeles"]]
    a, _, b = (np.array(s["col"]["CN"], float) for s in f["sources"])
    np.testing.assert_allclose(b, 1.1 * a, rtol=1e-5)
    assert (tmp_path / "S" / "CARTE_IDENTITE.html").is_file()


def test_comparaison_declaree_dans_le_yaml(tmp_path: Path) -> None:
    """Section ``comparaison``, chemins relatifs au YAML, configuration d'un autre nom, données propres ou non."""
    import yaml

    ref = _variante(tmp_path / "ref")
    confs = yaml.safe_load((ref / "vehicule.yaml").read_text(encoding="utf-8"))["configurations"]
    _variante(tmp_path / "autre", configurations={"DECOLLAGE": {**confs["PLEIN"], "xg_mm": -1700.0}}, gouvernes={"dm": 10.0, "dn": 10.0, "dl": 10.0})
    f = ref / "vehicule.yaml"
    base = f.read_text(encoding="utf-8")

    def lancer(nom: str, **bloc: Any) -> dict[str, Any]:
        f.write_text(base + yaml.safe_dump({"comparaison": {"reference": "Réf", **bloc}}, allow_unicode=True), encoding="utf-8")
        code, d, _ = _comparer(tmp_path / nom, sections="D", yaml=f)
        assert code == 0
        return d

    autre = {"dossier": "../autre", "configurations": {"PLEIN": "DECOLLAGE"}}
    d = lancer("propres", modeles={"B": autre})
    assert d["comparaison"]["modeles"] == ["Réf", "B"]
    differe = {x["libelle"]: x["valeurs"] for x in d["comparaison"]["differences"] if x["differe"]}
    assert any("CDG" in k for k in differe) and any("tangage" in k for k in differe)
    assert not _par_grandeur(d, "B")["Cma"]["identique"]
    d = lancer("reference", modeles={"B": autre}, donnees="reference")
    assert all(e["identique"] for e in _par_grandeur(d, "B").values())
    # sans la correspondance des noms, rien de commun : le modèle est écarté, la référence faite
    d = lancer("sans", modeles={"B": "../autre"})
    assert d == {} and "aucune configuration commune" in (tmp_path / "sans" / "RESUME.txt").read_text(encoding="utf-8")


def test_comparaison_modele_absent_ou_faux_ecarte(tmp_path: Path) -> None:
    faux = _variante(tmp_path / "faux")
    (faux / "variante.py").write_text((faux / "variante.py").read_text(encoding="utf-8").replace('("Cl", "Cm", "Cn", ', '("Cl", "Cn", ')
                                      .replace("    return r\n", '    return r.assign(Cm=-r["Cm"])\n'), encoding="utf-8")
    code, d, _ = _comparer(tmp_path / "S", str(tmp_path / "absent"), f"Faux={faux}", sections="D")
    resume = " ".join((tmp_path / "S" / "RESUME.txt").read_text(encoding="utf-8").split())
    assert code == 0 and d == {} and "introuvable" in resume and "forme standard" in resume


@pytest.mark.parametrize("bloc, message", [
    ("x", "dictionnaire"), ({"modele": {}}, "modele"), ({"donnees": "autres"}, "propres"), ({"modeles": 3}, "liste"),
    ({"modeles": {"A": {"chemin": "x"}}}, "dossier"), ({"modeles": {"A": {"dossier": "x", "conf": {}}}}, "conf"),
])
def test_comparaison_declarations_refusees(bloc: Any, message: str, tmp_path: Path) -> None:
    from carac.comparaison import lire_declarations

    with pytest.raises(ErreurVehicule, match=message):
        lire_declarations(bloc, tmp_path)


def test_sans_comparaison_rien_de_plus(tmp_path: Path) -> None:
    code, d, _ = _comparer(tmp_path / "S", sections="D")
    assert code == 0 and d == {} and not (tmp_path / "S" / "COMPARAISON").exists()
    assert "Comparaison de modèles" not in (tmp_path / "S" / "CARTE_IDENTITE.html").read_text(encoding="utf-8").split('id="donnees"')[1].split("</script>")[0]


def test_serveur_de_la_comparaison_appelle_le_bon_modele(tmp_path: Path) -> None:
    import threading

    from carac.serveur import Calculateur, creer_serveur

    v = lire_vehicule(DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml")
    d = _variante(tmp_path / "plus", k=1.1)
    w = lire_vehicule(d / "vehicule.yaml")
    ref, autre = Aero(_externe()), Aero(charger_source(None, w.modele, d))
    from carac.comparaison import nom_source

    noms = {nom_source("PLEIN", "R"): (ref, v.configurations["PLEIN"]), nom_source("PLEIN", "B"): (autre, w.configurations["PLEIN"])}
    sous = Calculateur(ref, {n: c for n, (_, c) in noms.items()}, {n: a for n, (a, _) in noms.items()})
    (tmp_path / "COMPARAISON").mkdir()
    (tmp_path / "CARTE_IDENTITE.html").write_text("<p>x</p>", encoding="utf-8")
    serveur = creer_serveur(Calculateur(ref, v.configurations), tmp_path, 0, sous_sites={"COMPARAISON": sous})
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    try:
        corps = {"points": {"mach": [0.9], "alpha": [4.0]}, "colonnes": ["CN"]}
        lu = [_http(serveur, "/COMPARAISON/api/calcul", {**corps, "conf": n})[1]["colonnes"]["CN"][0] for n in noms]
        assert lu[1] == pytest.approx(1.1 * lu[0]) and lu[0] == _http(serveur, "/api/calcul", {**corps, "conf": "PLEIN"})[1]["colonnes"]["CN"][0]
        notes = {"version": 1, "modifie": "x", "vues": {}, "rapport": {}, "ajouts": {}}
        assert _http(serveur, "/COMPARAISON/api/annotations", notes)[0] == 200
        assert (tmp_path / "COMPARAISON" / "ANNOTATIONS.json").is_file() and not (tmp_path / "ANNOTATIONS.json").exists()
    finally:
        serveur.shutdown()
        serveur.server_close()


def test_comparaison_figures_et_carte_d_ecart(tmp_path: Path) -> None:
    """Les figures elles-mêmes : une courbe par modèle, la configuration dans le dossier."""
    autre = _variante(tmp_path / "autre", k=1.1)
    assert _main()(["--vehicule", str(DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml"), "--rapide", "--sections", "D", "--sans-cao", "--formats", "svg",
                    "--jobs", "1", "--sortie", str(tmp_path / "S"), "--comparer", f"B={autre}"]) == 0
    figures = list((tmp_path / "S" / "COMPARAISON" / "PLEIN").rglob("*.svg"))
    assert figures and not any(p.stat().st_size == 0 for p in figures)


def test_sous_titre_de_comparaison_tient_dans_la_figure() -> None:
    from carac.entete import _tenir_en_largeur
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(6, 4))
    FigureCanvasAgg(fig)
    court, long_ = fig.text(0.5, 0.5, "M = 0,95", fontsize=8.5), fig.text(0.5, 0.4, "configuration · note " * 6, fontsize=8.5, family="DejaVu Sans")
    for t in (court, long_):
        _tenir_en_largeur(fig, t)
    assert court.get_fontsize() == 8.5 and long_.get_fontsize() < 8.5
    assert long_.get_window_extent(fig.canvas.get_renderer()).width <= 0.82 * fig.bbox.width


# -- écran du modèle, temps restant --------------------------------------------------------


def test_silence_jusqu_aux_descripteurs(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    """``print`` et l'écriture directe au descripteur (un PRINT Fortran) vont au journal ; l'écran revient après."""
    import os

    from carac.silence import Silence

    journal = tmp_path / "MODELE.log"
    silence = Silence(journal)
    with silence():
        print("bavardage python")
        os.write(1, b"bavardage fortran\n")
        os.write(2, b"erreur fortran\n")
    print("visible")
    sorti = capfd.readouterr()
    assert sorti.out == "visible\n" and sorti.err == ""
    texte = journal.read_text(encoding="utf-8")
    assert all(m in texte for m in ("bavardage python", "bavardage fortran", "erreur fortran"))
    with pytest.raises(ZeroDivisionError), silence():
        _ = 1 / 0
    os.write(1, b"rendu\n")
    assert capfd.readouterr().out == "rendu\n"
    with Silence(actif=False)():
        print("bavard")
    assert capfd.readouterr().out == "bavard\n"


def test_prevision_du_temps_restant() -> None:
    from carac.avancement import Cadence, duree

    c = Cadence()
    assert c.prevoir(1, 1000) == 0.0  # rien de mesuré, rien d'inventé
    for n in (100, 1000, 5000):
        c.noter(n, 0.5 + 0.001 * n)
    assert c.prevoir(2, 10_000) == pytest.approx(2 * 0.5 + 10.0)
    assert [duree(s) for s in (0.4, 7, 47, 200, 3900)] == ["moins de 1 s", "7 s", "45 s", "3 min 20", "1 h 05"]


def test_repetition_compte_les_points_reels(tmp_path: Path) -> None:
    """La durée annoncée vient d'une répétition avec un modèle fictif : mêmes points que le vrai calcul.

    Sauf pour l'équilibrage, dont la recherche dépend du modèle : il suffit que l'ordre de grandeur y soit.
    """
    import caracteriser
    from carac import avancement as av
    from carac.figures import Atelier

    v = lire_vehicule(DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml")
    v.grilles = v.grilles.reduites()
    vrai = Aero(_externe(), (float(v.grilles.mach[0]), float(v.grilles.mach[-1])))
    points = []
    for aero in (vrai, av.aero_fictif(vrai, ())):
        at = Atelier(v, aero, None, tmp_path, figures=False)
        at.repetition = True
        points.append([av.mesurer(aero, lambda at=at, s=s: caracteriser.calculer_section(at, s), atelier=at).points for s in "BCDE"])
    assert all(n > 0 for n in points[0]) and points[0][:3] == points[1][:3], points
    assert 0.4 < points[1][3] / points[0][3] < 2.5, points


@pytest.mark.parametrize("option, vu", [([], False), (["--verbose"], True)])
def test_modele_bavard_tu_sauf_demande(option: list[str], vu: bool, tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    d = tmp_path / "bavard"
    d.mkdir()
    (d / "bavard.py").write_text(f"""
import importlib.util
s = importlib.util.spec_from_file_location("muet", {str(next((DOSSIER / "EXEMPLE_EXTERNE").glob("*.py")))!r})
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
def calcul_aero(df):
    print("BAVARDAGE DU MODELE")
    return m.calcul_aero(df)
""", encoding="utf-8")
    import yaml

    lu = yaml.safe_load((DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml").read_text(encoding="utf-8"))
    lu["modele"]["source"] = str(d / "bavard.py") + ":calcul_aero"
    lu["modele"]["verbose"] = False
    (d / "v.yaml").write_text(yaml.safe_dump(lu, allow_unicode=True), encoding="utf-8")
    assert _main()(["--vehicule", str(d / "v.yaml"), "--rapide", "--site-seul", "--sans-cao", "--sections", "B", "--sortie", str(tmp_path / "S"),
                    *option]) == 0
    assert ("BAVARDAGE DU MODELE" in capfd.readouterr().out) is vu


# -- palettes ---------------------------------------------------------------------------------


def test_palettes_declarees_dans_le_yaml(tmp_path: Path) -> None:
    f = tmp_path / "v.yaml"
    f.write_text("configurations: {A: {masse: 1, xg_mm: -10}}\nfigures: {courbes: viridis, cartes: fluo, taille: 3}\n", encoding="utf-8")
    v = lire_vehicule(f)
    assert v.palettes == {"courbes": "viridis", "cartes": "auto"}
    textes = " ".join(message for _, message in v.avertissements)
    assert "fluo" in textes and "taille" in textes
    f.write_text("configurations: {A: {masse: 1, xg_mm: -10}}\n", encoding="utf-8")
    assert lire_vehicule(f).palettes == {"courbes": "auto", "cartes": "auto"}


def test_palettes_memes_teintes_que_matplotlib() -> None:
    """Le site (des teintes) et les figures (un nom de carte) montrent la même palette."""
    import matplotlib
    from matplotlib.colors import to_rgb

    from cfd_validation.report.palettes import CARTES, COURBES, couleurs_courbes

    for cle, p in CARTES.items():
        for teintes, nom in zip((p["champ"], p["signe"]), p["matplotlib"]):
            assert bool(teintes) == (nom is not None) == (cle != "auto")
            if nom:
                milieu = matplotlib.colormaps[nom](0.5) if hasattr(matplotlib, "colormaps") else matplotlib.cm.get_cmap(nom)(0.5)
                assert np.allclose(to_rgb(teintes[len(teintes) // 2]), milieu[:3], atol=0.08), (cle, nom)
    for cle in COURBES:
        n = couleurs_courbes(cle, [-10.0, 0.0, 5.0, 10.0])
        assert n is None if cle == "auto" else (n is not None and len(set(n)) == 4)


def test_courbes_superposees_recolorees_par_condition() -> None:
    from carac.entete import _recolorer
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from cfd_validation.report.palettes import couleurs_courbes

    fig = Figure()
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    machs = [0.1 * k for k in range(1, 10)]  # plus de conditions que de couleurs dans le cycle
    for k, m in enumerate(machs):
        for conf, trait in (("Plein", "-"), ("Vide", "--")):
            ax.plot([0, 1], [0, k], color=f"C{k % 4}", ls=trait, marker="o", label=f"{conf} · M={m:.1f}")
    ax.legend()
    _recolorer(ax, "viridis")
    attendu = couleurs_courbes("viridis", machs)
    assert attendu is not None
    assert [ligne.get_color() for ligne in ax.get_lines()] == [c for c in attendu for _ in range(2)]
    assert [ligne.get_color() for ligne in ax.get_legend().get_lines()] == [c for c in attendu for _ in range(2)]
    assert ax.get_lines()[4].get_markerfacecolor() == attendu[2]


# -- figures et rapport au format cfd-plot ------------------------------------------------------


def _blocs() -> list[dict[str, Any]]:
    """Ce que décrit le site (80_description.js), un bloc de chaque genre."""
    courbes = {"genre": "courbes", "titre": "C<sub>N</sub>", "dx": [0, 2], "dy": [0, 4], "x": {"titre": "Incidence, α (°)", "inverse": False},
               "y": {"titre": "C<sub>m<sub>α̇</sub></sub> ≥ 0"},
               "series": [{"nom": "Plein · M = 0,5", "couleur": "#0072B2", "tirets": "7 4", "largeur": 2, "opacite": 1, "muette": False,
                           "x": [0, 1, 2], "y": [0, None, 4]}],
               "bandes": [], "zones": [], "hlignes": [], "vlignes": [], "obliques": [], "points": [], "epingles": [{"id": "e", "n": 1, "x": 1, "y": 2, "texte": "ici"}]}
    carte = {"genre": "carte", "titre": "Plein", "x": {"titre": "M"}, "y": {"titre": "α (°)"}, "barre": "C<sub>N</sub>",
             "grille": {"x": [0.5, 1, 2], "y": [-5, 5], "z": [[0, 1, 2], [1, 2, None]], "etat": [["OK"] * 3, ["OK", "OK", "HORS"]]},
             "niveaux": [0, 1, 2], "couleurs": ["#ffffff", "#0072B2"], "isos": [], "epingles": []}
    return [{"genre": "texte", "texte": "Un & deux, 5 < 6", "style": "note"}, {"genre": "mosaique", "panneaux": [courbes, courbes]}, carte]


def _description(**garde: Any) -> dict[str, Any]:
    vue = {"nom": "Vue", "titre": "C<sub>N</sub> vs. α", "sous": "M = 0,5", "blocs": _blocs(), "commentaire": "Un commentaire.\nDeux lignes.",
           "epingles": [{"n": 1, "texte": "ici"}]}
    long_ = {"nom": "Longue", "titre": "Longue", "sous": "", "commentaire": "mot " * 2500, "epingles": [],
             "blocs": [{"genre": "mosaique", "panneaux": _blocs()[1]["panneaux"] * 7}]}
    return {"version": 1, "garde": {"titre": "Carte d'identité aérodynamique : essai", "generateur": "x", **garde}, "isometrie": None, "silhouette": None,
            "sections": [{"titre": "Section A", "legende": "ce qu'elle montre", "vues": [vue, long_]}, {"titre": "Vide", "legende": "", "vues": []}]}


@pytest.mark.parametrize("format_, debut", [("svg", b"<?xml"), ("png", b"\x89PNG"), ("pdf", b"%PDF")])
def test_vue_redessinee_au_format_cfd_plot(format_: str, debut: bytes) -> None:
    import warnings

    import matplotlib
    from carac import rendu

    avant = dict(matplotlib.rcParams)
    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=".*[Gg]lyph.*")  # un caractère absent de la police se verrait en carré
        octets = rendu.octets({"titre": "C<sub>N</sub>", "sous": "M = 0,5", "blocs": _blocs()}, format_)
    assert octets.startswith(debut) and len(octets) > 5000
    assert dict(matplotlib.rcParams) == avant


def test_rapport_pdf_sans_navigateur(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from carac import rapport

    vues: list[tuple[int, int, str]] = []
    n = rapport.ecrire(_description(auteur="A"), tmp_path / "R" / "RAPPORT.pdf", lambda *a: vues.append(a))
    octets = (tmp_path / "R" / "RAPPORT.pdf").read_bytes()
    # une page mise à jour (le sommaire et ses liens) a deux versions : compter comme un lecteur, la dernière
    assert octets.startswith(b"%PDF") and sum(bool(re.match(rb"<< /Type /Page\b", o)) for o in _objets_pdf(octets).values()) == n
    # garde, sommaire, transition, la vue, puis la longue sur plusieurs pages ; la section vide n'a rien
    assert n >= 4 + 3 and vues == [(1, 2, "Vue"), (2, 2, "Longue")]
    assert {m.decode() for m in re.findall(rb"/MediaBox \[ ([^\]]*) \]", octets)} <= {"0 0 595.44 841.68"}
    # la description enregistrée par le site, sans serveur ni modèle
    (tmp_path / "d.json").write_text(json.dumps(_description()), encoding="utf-8")
    assert _main()(["--rapport", str(tmp_path / "d.json"), "--sortie", str(tmp_path / "S")]) == 0
    assert (tmp_path / "S" / "RAPPORT.pdf").is_file()
    (tmp_path / "d.json").write_text('{"version": 7}', encoding="utf-8")
    assert _main()(["--rapport", str(tmp_path / "d.json"), "--sortie", str(tmp_path / "T")]) == 1
    assert "RAPPORT.json" in capsys.readouterr().out and not (tmp_path / "T" / "RAPPORT.pdf").exists()


def test_serveur_dessine_et_ecrit_le_rapport(tmp_path: Path) -> None:
    import urllib.request

    serveur, _ = _serveur(tmp_path)
    try:
        etat = _http(serveur, "/api/etat")[1]
        assert [g["cle"] for g in etat["grandeurs"]][:2] == ["CA", "CN"] and {"Cz", "Cx"} <= {g["cle"] for g in etat["grandeurs"]}
        assert all(g["groupe"] and g["col"] for g in etat["grandeurs"]) and etat["max_points"] > 0
        url = f"http://127.0.0.1:{serveur.server_address[1]}/api/figure"
        corps = json.dumps({"titre": "x", "sous": "", "blocs": _blocs(), "format": "png"}).encode()
        with urllib.request.urlopen(urllib.request.Request(url, corps, {"Content-Type": "application/json"}), timeout=60) as r:
            assert r.headers["Content-Type"] == "image/png" and r.read(4) == b"\x89PNG"
        for faux in ({"blocs": _blocs(), "format": "bmp"}, {"titre": "x"}, {"blocs": [_blocs()[0]]}):
            code, r = _http(serveur, "/api/figure", faux)
            assert code == 400 and r["erreur"]
        code, r = _http(serveur, "/api/rapport", {"version": 1})
        assert code == 400 and not (tmp_path / "RAPPORT.pdf").exists()
    finally:
        serveur.shutdown()
        serveur.server_close()


# -- axes aérodynamiques, plages d'équilibre, coupes, iso-q∞, lecture à nz = 1 -------------


def test_axes_aerodynamiques_a_la_main() -> None:
    from carac.aero import axes_aerodynamiques

    # α = β = 0 : les axes aérodynamiques sont les axes corps (Cx = CA, Cz = CN)
    cx, cy, cz = axes_aerodynamiques(np.array([0.3]), np.array([0.1]), np.array([1.2]), np.array([0.0]), np.array([0.0]))
    assert (cx[0], cy[0], cz[0]) == pytest.approx((0.3, 0.1, 1.2), abs=1e-15)
    # α = 90° : la force normale devient une traînée, la force axiale une déportance
    cx, _, cz = axes_aerodynamiques(np.array([0.3]), np.array([0.0]), np.array([1.2]), np.array([90.0]), np.array([0.0]))
    assert (cx[0], cz[0]) == pytest.approx((1.2, -0.3), abs=1e-12)
    # un cas quelconque : la norme est conservée (rotation) et Cz ne dépend pas de β
    ca, cyc, cn, a, b = 0.4, -0.2, 0.9, 17.0, -8.0
    x, y, z = axes_aerodynamiques(np.array([ca]), np.array([cyc]), np.array([cn]), np.array([a]), np.array([b]))
    assert math.hypot(x[0], y[0], z[0]) == pytest.approx(math.hypot(ca, cyc, cn), rel=1e-14)
    z0 = axes_aerodynamiques(np.array([ca]), np.array([cyc]), np.array([cn]), np.array([a]), np.array([0.0]))[2]
    assert z[0] == pytest.approx(z0[0], rel=1e-15)
    assert z[0] == pytest.approx(cn * math.cos(math.radians(a)) - ca * math.sin(math.radians(a)), rel=1e-15)


def _eq_deux_plages() -> pd.DataFrame:
    """Un point de vol, α de −4 à 32 : tenu de 0 à 12 et de 20 à 28, équilibré hors butée à 14 et 30."""
    alpha = np.arange(-4.0, 33.0, 2.0)
    tenu = ((alpha >= 0) & (alpha <= 12)) | ((alpha >= 20) & (alpha <= 28))
    oui = tenu | np.isin(alpha, (14.0, 30.0))
    return pd.DataFrame({
        "mach": 0.8, "altitude": 0.0, "alpha": alpha, "dm_eq": np.where(oui, -alpha / 2, np.nan),
        "CN_eq": np.where(oui, alpha / 10, np.nan), "alpha_eq": alpha, "Equilibre": np.where(oui, "OUI", "NON"),
        "blocage": np.where(oui, "", "Cm"), "dans_butee": tenu, "dans_domaine": True})


def test_plages_et_plage_principale() -> None:
    eq = _eq_deux_plages()
    pl = equilibre.plages(eq)
    assert pl[["alpha_debut", "alpha_fin", "points", "plages"]].to_numpy().tolist() == [[0, 12, 7, 2], [20, 28, 5, 2]]
    p = equilibre.plage_principale(eq)
    ok = p[p["Equilibre"] == "OUI"]["alpha"].tolist()
    # la plage qui contient 0, plus le nœud équilibré au-delà de la butée (14) qui situe la butée exacte
    assert ok == [0, 2, 4, 6, 8, 10, 12, 14]
    coupe = p[p["alpha"] == 24].iloc[0]
    assert coupe["blocage"] == "hors de la plage principale" and np.isnan(coupe["dm_eq"]) and not coupe["dans_butee"]
    assert coupe["alpha_eq"] == 24  # l'abscisse reste
    assert equilibre.plages(p)["plages"].max() == 1
    # sans plage contenant 0 : la plus proche
    loin = eq[eq["alpha"] >= 16]
    assert equilibre.plage_principale(loin).query("Equilibre == 'OUI'")["alpha"].min() == 20


def test_rompre_coupe_entre_deux_plages_et_garde_les_entrees() -> None:
    eq = _eq_deux_plages().assign(configuration="PLEIN", xcdg=-1.2, pp1=0.0)
    ok, refus = eq[eq["Equilibre"] == "OUI"], eq[eq["Equilibre"] != "OUI"]
    r = equilibre.rompre(ok.sample(frac=1.0, random_state=1), refus)
    vides = r[r["alpha"].isna()]
    assert len(vides) == 1 and len(r) == len(ok) + 1
    # trié par α, la coupure entre 14 et 20
    a = r["alpha"].to_numpy()
    k = int(np.flatnonzero(np.isnan(a))[0])
    assert a[k - 1] == 14 and a[k + 1] == 20 and np.all(np.diff(a[:k]) > 0) and np.all(np.diff(a[k + 1:]) > 0)
    v = vides.iloc[0]
    assert v["mach"] == 0.8 and v["configuration"] == "PLEIN" and v["xcdg"] == -1.2 and np.isnan(v["dm_eq"])
    # sans refus entre deux points : rien n'est inséré
    assert equilibre.rompre(ok[ok["alpha"] <= 12], refus)["alpha"].notna().all()


def test_croisements_tous_les_zeros() -> None:
    alpha = np.arange(0.0, 31.0, 1.0)
    # Cm(α) non linéaire : zéros en 10 et 20 (pitch-up), un seul zéro (en 0) pour l'autre braquage
    pol = pd.concat([pd.DataFrame({"mach": 0.9, "dm": 0.0, "alpha": alpha, "Cm": -(alpha - 10) * (alpha - 20) / 100,
                                   "CN": alpha / 10}),
                     pd.DataFrame({"mach": 0.9, "dm": 5.0, "alpha": alpha, "Cm": -alpha / 10, "CN": alpha / 10})])
    k = equilibre.croisements(pol, "Cm", "dm", ("CN",))
    a0 = k[k["dm"] == 0.0]
    assert a0["alpha"].tolist() == [10.0, 20.0] and a0["sens"].tolist() == [1.0, -1.0]
    assert a0["CN"].tolist() == pytest.approx([1.0, 2.0])
    assert k[k["dm"] == 5.0]["alpha"].tolist() == [0.0]
    # entre deux nœuds : interpolé linéairement
    lin = pd.DataFrame({"mach": 0.9, "dm": 0.0, "alpha": [0.0, 4.0], "Cm": [1.0, -3.0], "CN": [0.0, 4.0]})
    assert equilibre.croisements(lin)[["alpha", "CN"]].to_numpy().tolist() == [[1.0, 1.0]]
    assert list(equilibre.croisements(lin[lin["alpha"] > 10]).columns) == ["mach", "dm", "alpha", "sens", "CN"]


def test_figures_coupes_lues_et_verifiees(tmp_path: Path) -> None:
    import yaml

    chemin = tmp_path / "v.yaml"
    chemin.write_text(yaml.safe_dump({
        "nom": "T", "configurations": {"A": {"masse_kg": 10.0, "xg_mm": -500.0}},
        "figures": {"coupes": {"alpha": [-2, 15], "mach": {"de": 0.5}, "dm": "rien", "beta": [3, 1]}},
        "etude": {"plage_equilibre": "principale"}}), encoding="utf-8")
    v = lire_vehicule(chemin)
    assert v.coupes["alpha"] == (-2.0, 15.0) and v.coupes["mach"] == (0.5, None)
    assert "dm" not in v.coupes and "beta" not in v.coupes  # illisible, bornes inversées : refusées avec un avertissement
    textes = " ".join(m for _, m in v.avertissements)
    assert "coupes.dm" in textes and "coupes.beta" in textes
    assert v.grilles.plage_equilibre == "principale"


def test_iso_pression_et_lecture_a_nz_1() -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from carac import habillage as hb

    # niveaux 1-2-5 strictement dans l'étendue, en Pa
    assert hb.niveaux_pression([1500.0, 30000.0, np.nan]) == [2000.0, 5000.0, 10000.0, 20000.0]
    assert hb.niveaux_pression([np.nan]) == [] and hb.texte_pression(500.0) == "q = 0,5 kPa"
    q = pd.DataFrame([(m, z, 0.7 * p * m * m) for m in (0.5, 1.0, 2.0) for z, p in ((0.0, 101325.0), (10000.0, 26500.0))],
                     columns=["mach", "altitude", "pdyn"])
    h = hb.IsoPression.depuis(q)
    assert h.machs == (0.5, 1.0, 2.0) and h.altitudes == (0.0, 10000.0)
    assert h.pdyn[1][2] == pytest.approx(0.7 * 26500.0 * 4)

    class Ctx:
        carto_sweep_key, y_key = "altitude", "nz_eq_max"
        x_spec, carto_sweep_spec = {"col_name": "mach"}, {"col_name": "altitude"}

    fig, ax = plt.subplots()
    ax.set_xlim(0.5, 2.0), ax.set_ylim(0.0, 10000.0)
    n = len(ax.collections)
    h(fig, ax, Ctx())
    assert len(ax.collections) > n and ax.get_xlim() == (0.5, 2.0)
    plt.close(fig)

    assert hb.premier_passage([0.0, 2.0], [10.0, 20.0], 1.0) == pytest.approx(15.0)
    assert hb.premier_passage([0.0, 2.0, 0.5, 3.0], [0.0, 2.0, 10.0, 12.0], 1.0) == pytest.approx(1.0)
    assert np.isnan(hb.premier_passage([0.0, np.nan, 2.0], [0.0, np.nan, 2.0], 1.0))

    class Ctx2:
        carto_sweep_key, sweep_key = None, "nz_eq"
        y_spec: ClassVar[dict[str, str]] = {"unit": "°"}

    fig, ax = plt.subplots()
    ax.plot([0.0, 2.0], [0.0, -10.0], label="Plein")
    ax.plot([0.0, 0.5], [0.0, -4.0], label="Vide")  # n'atteint pas nz = 1
    ax.legend()
    legende = ax.get_legend()
    hb.ValeurA("nz_eq")(fig, ax, Ctx2())
    assert ax.get_legend() is legende  # la légende des courbes reste celle de l'axe
    cartouches = [a for a in ax.artists if a is not legende and hasattr(a, "get_texts")]
    assert [t.get_text() for t in cartouches[0].get_texts()] == ["Plein : −5°"]
    plt.close(fig)


def _silhouette_boite() -> Any:
    """Une maquette en boîtes : un corps de 2 m × 0,1 m et deux ailerons en croix au culot (FRD, nez en x = 0)."""
    def boite(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> np.ndarray:
        s = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])
        faces = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
        return np.array([t for a, b, c, d in faces for t in ((s[a], s[b], s[c]), (s[a], s[c], s[d]))])

    f = np.concatenate([boite(-2.0, 0.0, -0.05, 0.05, -0.05, 0.05), boite(-2.0, -1.7, -0.3, 0.3, -0.01, 0.01),
                        boite(-2.0, -1.7, -0.01, 0.01, -0.3, 0.3)])
    return silhouette.Silhouette(triangles=f[:, :, [0, 2]], teintes=np.ones(len(f)), x_min=-2.0, x_max=0.0, z_min=-0.3,
                                 z_max=0.3, diametre=0.1, envergure=0.6, fichier="boite.stl", facettes=f)


def test_vues_projetees_et_mise_en_plan() -> None:
    sil = _silhouette_boite()
    # profil : nez à gauche (x écran = −x FRD), le haut en haut (−z)
    t, _ = silhouette.projeter(sil.facettes, *silhouette.VUES["profil"])
    assert (t[..., 0].min(), t[..., 0].max()) == pytest.approx((0.0, 2.0)) and t[..., 1].max() == pytest.approx(0.3)
    # face, vue du nez : le côté droit (y > 0) de l'engin est à gauche de l'image
    t, _ = silhouette.projeter(sil.facettes[[12]], *silhouette.VUES["face"])
    assert t[0, :, 0] == pytest.approx(-sil.facettes[12][:, 1])
    from carac.site import image_plans

    assert image_plans(None) is None
    u = image_plans(sil, [("plein", -1.2), ("vide", -1.1)], (0.1, 0.00785))
    assert u is not None and u.startswith("data:image/png;base64,") and len(u) > 20000


def test_rapport_garde_plans_iso_q_et_points(tmp_path: Path) -> None:
    from carac import rapport, rendu
    from carac.site import image_isometrique, image_plans

    sil = _silhouette_boite()
    d = _description(auteur="A")
    d["isometrie"], d["plans"] = image_isometrique(sil), image_plans(sil, [("plein", -1.2)])
    courbes, carte = _blocs()[1]["panneaux"][0], _blocs()[2]
    courbes = {**courbes, "points": [{"x": 1.0, "y": 2.0, "couleur": "#0072B2", "forme": ""}]}
    carte = {**carte, "champs": [{"grille": {"x": [0.5, 1, 2], "y": [-5, 5], "z": [[100, 400, 1600], [90, 360, 1440]]},
                                  "niveaux": [200, 500, 1000], "textes": ["q = 0,2 kPa", "q = 0,5 kPa", "q = 1 kPa"]}]}
    d["sections"][0]["vues"][0]["blocs"] = [{"genre": "mosaique", "panneaux": [courbes, courbes, courbes, courbes]}, carte]
    n = rapport.ecrire(d, tmp_path / "RAPPORT.pdf")
    assert n >= 4 and (tmp_path / "RAPPORT.pdf").read_bytes().startswith(b"%PDF")
    # la carte seule : les tirets d'iso-q∞ sont des lignes de niveau de plus
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    rendu.tracer_carte(ax, carte)
    nommes = [t.get_text() for t in ax.texts]
    assert "q = 0,5 kPa" in nommes and "q = 1 kPa" in nommes
    plt.close(fig)


def test_pitch_up_deux_plages_plage_principale_de_bout_en_bout(tmp_path: Path) -> None:
    """Un modèle externe à pitch-up : Cm(α) repasse par zéro, deux plages par point de vol, la principale gardée.

    Régression : les plages écartées rangées dans ``DataFrame.attrs`` faisaient échouer ``pd.concat`` (rompre).
    """
    externe = DOSSIER / "EXEMPLE_EXTERNE"
    source = (externe / "mon_modele.py").read_text(encoding="utf-8")
    calcul = "    cm = cm0 - (z * cx - x * cz)"
    assert source.count(calcul) == 1
    bosse = ('    a_deg = df["alpha_deg"]\n'
             '    cm0 = cm0 + 12.0 * (np.exp(-(((a_deg - 14.0) / 3.5) ** 2)) - np.exp(-(((a_deg + 14.0) / 3.5) ** 2)))\n')
    (tmp_path / "mon_modele.py").write_text(source.replace(calcul, bosse + calcul).replace(
        '(df["alpha_deg"].abs() <= 15.0)', '(df["alpha_deg"].abs() <= 30.0)'), encoding="utf-8")
    yaml_ = (externe / "vehicule.yaml").read_text(encoding="utf-8")
    # α fin (le mode rapide le grossit trop pour voir la seconde plage), peu de Mach pour rester court
    for avant, apres in (("alpha: {de: -15.0, a: 15.0, pas: 1.0}", "alpha: {de: -30.0, a: 30.0, pas: 1.0}"),
                         ("mach: {de: 0.4, a: 2.8, pas: 0.1}", "mach: [0.5, 0.6]"),
                         ("altitude_carte: {de: 0.0, a: 10000.0, pas: 500.0}", "altitude_carte: [0.0, 5000.0]")):
        assert yaml_.count(avant) == 1
        yaml_ = yaml_.replace(avant, apres)
    (tmp_path / "vehicule.yaml").write_text(yaml_ + "  plage_equilibre: principale\nfigures:\n  coupes:\n    alpha: [0, 16]\n",
                                            encoding="utf-8")
    sortie = tmp_path / "S"
    assert _main()(["--vehicule", str(tmp_path / "vehicule.yaml"), "--sections", "E", "--sortie", str(sortie),
                    "--sans-site", "--silencieux"]) == 0
    plages = pd.read_csv(sortie / "E_EQUILIBRE" / "plages_equilibre_PLEIN.csv")
    assert (plages["plages"] == 2).any()
    pts = pd.read_csv(sortie / "E_EQUILIBRE" / "points_equilibres_PLEIN.csv")
    assert (pts["blocage"] == "hors de la plage principale").any()
    assert any((sortie / "E_EQUILIBRE" / "08_CONTROLE" / "PLEIN").glob("controle_M_*.svg"))


@pytest.mark.parametrize("trajectoire, route", [("3DOF_TANGAGE", False), ("5DOF", True)])
def test_foyer_de_route_seulement_si_la_trajectoire_consomme_le_lacet(tmp_path: Path, trajectoire: str, route: bool,
                                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """Le foyer de route (CYβ, Cnβ) suppose une force latérale et un moment de lacet : absent en 3DOF."""
    import yaml

    d = yaml.safe_load((DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml").read_text(encoding="utf-8"))
    d["trajectoire"] = trajectoire
    d["modele"]["source"] = str(EXTERNE) + ":calcul_aero"
    (tmp_path / "v.yaml").write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    assert _main()(["--vehicule", str(tmp_path / "v.yaml"), "--rapide", "--site-seul", "--sections", "D",
                    "--sortie", str(tmp_path / "S")]) == 0
    html = (tmp_path / "S" / "CARTE_IDENTITE.html").read_text(encoding="utf-8")
    bloc = re.search(r'<script[^>]*id="donnees"[^>]*>(.*?)</script>', html, re.S)
    assert bloc is not None
    donnees = json.loads(bloc.group(1))
    diagramme = next(f for f in donnees["familles"] if f["genre"] == "diagramme")
    assert all(("x_foyer_route" in s["col"]) is route for s in diagramme["sources"])
    point = json.dumps(donnees.get("point", {}))
    assert ("marge_route" in point) is route
    assert ("foyer en lacet" in " ".join(capsys.readouterr().out.split())) is route


def _objets_pdf(octets: bytes) -> dict[int, bytes]:
    """Les objets d'un PDF, la dernière version l'emportant (mise à jour incrémentale) : ce que fait un lecteur."""
    return {int(n): corps for n, corps in re.findall(rb"(\d+) 0 obj\s*(.*?)\s*endobj", octets, re.S)}


def test_rapport_pdf_volet_de_navigation_et_sommaire_cliquable(tmp_path: Path) -> None:
    import warnings

    from carac import rapport

    with warnings.catch_warnings():
        warnings.simplefilter("error")  # « rapport PDF sans navigation » serait une erreur ici
        n = rapport.ecrire(_description(auteur="A"), tmp_path / "R.pdf")
    octets = (tmp_path / "R.pdf").read_bytes()
    objets = _objets_pdf(octets)
    assert octets.count(b"startxref") == 2 and re.search(rb"/Prev \d+", octets.split(b"trailer")[-1])
    racine = int(re.search(rb"/Root (\d+) 0 R", octets.split(b"trailer")[-1]).group(1))  # type: ignore[union-attr]
    catalogue = objets[racine]
    assert b"/PageMode /UseOutlines" in catalogue
    kids = re.search(rb"/Kids \[(.*?)\]", objets[int(re.search(rb"/Pages (\d+) 0 R", catalogue).group(1))]).group(1)  # type: ignore[union-attr]
    pages = [int(k) for k in re.findall(rb"(\d+) 0 R", kids)]
    assert len(pages) == n

    def page_de(corps: bytes) -> int:
        return pages.index(int(re.search(rb"/Dest \[(\d+) 0 R", corps).group(1))) + 1  # type: ignore[union-attr]

    def titre(corps: bytes) -> str:
        return bytes.fromhex(re.search(rb"/Title <FEFF([0-9A-F]*)>", corps).group(1).decode()).decode("utf-16-be")  # type: ignore[union-attr]

    # le volet : garde, sommaire, la section et ses deux vues en dessous, dans l'ordre (/First puis /Next)
    def niveau(premier: int) -> list[tuple[str, int, list[Any]]]:
        sortie, k = [], premier
        while True:
            o = objets[k]
            enfant = re.search(rb"/First (\d+) 0 R", o)
            sortie.append((titre(o), page_de(o), niveau(int(enfant.group(1))) if enfant else []))
            suivant = re.search(rb"/Next (\d+) 0 R", o)
            if suivant is None:
                return sortie
            k = int(suivant.group(1))

    racine_signets = objets[int(re.search(rb"/Outlines (\d+) 0 R", catalogue).group(1))]  # type: ignore[union-attr]
    arbre = niveau(int(re.search(rb"/First (\d+) 0 R", racine_signets).group(1)))  # type: ignore[union-attr]
    assert [(t, p) for t, p, _ in arbre] == [("Page de garde", 1), ("Sommaire", 2), ("1. Section A", 3)]
    assert [(t, p) for t, p, _ in arbre[2][2]] == [("1.1 Vue", 4), ("1.2 Longue", 6)]
    assert b"/Count 5" in racine_signets  # trois entrées et les deux vues, dépliées
    # le sommaire (page 2) : une zone cliquable par ligne, vers la page qu'elle annonce, de haut en bas
    annots = re.search(rb"/Annots \[(.*?)\]", objets[pages[1]]).group(1)  # type: ignore[union-attr]
    liens = [objets[int(a)] for a in re.findall(rb"(\d+) 0 R", annots)]
    assert all(b"/Subtype /Link" in o for o in liens)
    assert [page_de(o) for o in liens] == [3, 4, 6]
    hauts = [float(re.search(rb"/Rect \[[\d.]+ [\d.]+ [\d.]+ ([\d.]+)\]", o).group(1)) for o in liens]  # type: ignore[union-attr]
    assert hauts == sorted(hauts, reverse=True) and all(0 < h < 842 for h in hauts)


def test_navigation_pdf_refuse_une_structure_inconnue_sans_abimer_le_fichier(tmp_path: Path) -> None:
    from carac import navigation_pdf as nav

    f = tmp_path / "x.pdf"
    f.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type /XRef >>\nendobj\nstartxref\n9\n%%EOF\n")
    avant = f.read_bytes()
    with pytest.raises(nav.ErreurNavigation, match="flux"):
        nav.ajouter(f, [nav.Signet("a", 1)])
    assert f.read_bytes() == avant


# -- pied des figures, marge selon l'incidence, points de vol, couleurs, échelles, Word ----------


def test_couleurs_css_du_site_lues_par_matplotlib() -> None:
    """Le site écrit ``rgb(12, 55, 105)`` dès qu'une teinte vient d'une palette continue : Matplotlib le refusait."""
    from carac import rendu
    from matplotlib.colors import is_color_like

    assert rendu.couleur_mpl("rgb(255, 0, 51)") == pytest.approx((1.0, 0.0, 0.2))
    assert rendu.couleur_mpl("rgba(0 0 0 / 50%)") == pytest.approx((0.0, 0.0, 0.0, 0.5))
    assert rendu.couleur_mpl("#0072B2") == "#0072B2"
    for faux in (None, "", "rgb(a, b, c)", "rgb(1,2)", "var(--x)"):
        assert is_color_like(rendu.couleur_mpl(faux))
    blocs = _blocs()
    courbe = blocs[1]["panneaux"][0]
    serie = courbe["series"][0]
    courbe["series"] = [{**serie, "nom": f"c{k}", "couleur": f"rgb({k}, {2 * k}, {255 - k})"} for k in range(12)]
    courbe["points"] = [{"x": 1.0, "y": 2.0, "couleur": "rgb(1, 2, 3)", "forme": ""}]
    blocs[2]["couleurs"] = ["rgb(255, 255, 255)", "rgb(0, 114, 178)"]
    assert rendu.octets({"titre": "t", "sous": "", "blocs": blocs}, "png").startswith(b"\x89PNG")


def test_pied_lu_dans_les_tables() -> None:
    from carac import parametres

    base = {**{n: 0.0 for n in NOMS}, "mach": 0.8, "xcdg": -1.25, "ipropu": 1.0}
    df = pd.DataFrame([{**base, "alpha": a} for a in (0.0, 2.0)])
    p = parametres.pied({"A": {"df": df, "label": "Plein"}, "B": {"df": df.assign(xcdg=-1.5, ipropu=0.0), "label": "Vide"}},
                        ["alpha"], ["Cm", "CN", "marge_locale"])
    moment = parametres.lignes(p, "Cm")
    assert moment[0].startswith("Moments réduits au CDG — Plein : (x ; y ; z) = (−1") and "Vide : " in moment[0]
    assert moment[0].endswith("mm, depuis le nez, axes FRD")
    assert "α = " not in moment[1] and "M = 0,8" in moment[1] and "Plein : iPropu = 1 · Vide : iPropu = 0" in moment[1]
    assert parametres.lignes(p, "CN")[0].startswith("CDG — ")
    assert parametres.lignes(p, "marge_locale")[0].startswith("Marges comptées depuis le CDG")
    # à l'équilibre, les braquages calculés sont nommés, jamais donnés comme constants
    e = parametres.pied({"A": {"df": df, "label": "Plein"}}, ["alpha"], ["nz_eq"], calculees=("alpha", "dl", "dm", "dn"))
    textes = parametres.lignes(e, "nz_eq")
    assert textes[0].startswith("Moments annulés au CDG") and textes[-1].endswith("δl, δm, δn") and "δm" not in textes[1]
    assert parametres.lignes(None, "Cm") == []


def test_pied_du_site_memes_entrees_que_python() -> None:
    from carac import parametres

    js = (DOSSIER.parents[2] / "report" / "caracterisation_web" / "js" / "25_pied.js").read_text(encoding="utf-8")
    bloc = js[js.index("CFDI.ENTREES = "):js.index("var CDG")]
    lues = re.findall(r"\['(\w+)', '([^']+)', '([^']*)'\]", bloc)
    assert lues == [(k, s, u) for k, (s, u) in parametres.SYMBOLES.items()]
    moments = re.search(r"CFDI\.MOMENTS = \[([^\]]*)\]", js)
    assert moments is not None and set(re.findall(r"'(\w+)'", moments.group(1))) <= set(parametres.MOMENTS)


class _Analytique:
    """CN = a·α + b·α³, Cm = −(c·α + d·α³) : la marge se calcule à la main, et dépend de l'incidence."""

    l_ref = 0.2
    a, b, c, d = 0.1, 2e-4, 0.05, 3e-4

    def calculer(self, df: pd.DataFrame) -> pd.DataFrame:
        x = df["alpha"]
        return df.assign(CN=self.a * x + self.b * x**3, Cm=-(self.c * x + self.d * x**3), dans_domaine=x.abs() <= 20.0)


def test_marge_locale_et_centre_de_poussee_a_la_main() -> None:
    m = _Analytique()
    alpha = np.array([-10.0, 0.0, 5.0, 15.0])
    points = pd.DataFrame({**{n: 0.0 for n in NOMS}, "mach": 0.8, "alpha": alpha}, index=[7, 3, 5, 1])
    r = stabilite.marge_locale(m, points, -1.25, pas=0.01)
    tangente = (m.c + 3 * m.d * alpha**2) / (m.a + 3 * m.b * alpha**2)
    assert list(r.index) == [7, 3, 5, 1]
    np.testing.assert_allclose(r["marge_locale"], tangente, rtol=1e-5)
    np.testing.assert_allclose(r["x_foyer_local"], -1.25 - 0.2 * tangente, rtol=1e-6)
    assert r["marge_locale"].iloc[1] == pytest.approx(m.c / m.a)  # à α = 0 : la marge statique ordinaire
    # la sécante (centre de poussée), positive derrière le CDG, et sa position
    s = m.calculer(points)
    secante = stabilite.moins_delta_xcp(s)
    assert math.isnan(secante.iloc[1])
    assert secante.iloc[3] == pytest.approx((m.c + m.d * 225) / (m.a + m.b * 225))
    x_cp = stabilite.centre_de_poussee(s, -1.25, 0.2)
    assert secante.iloc[3] == pytest.approx(-(x_cp.iloc[3] + 1.25) / 0.2)
    # au bord du domaine : la pente se prend du côté permis quand on donne les bornes, sinon elle manque
    bord = points.iloc[[0]].assign(alpha=20.0)
    assert math.isnan(stabilite.marge_locale(m, bord, -1.25)["marge_locale"].iloc[0])
    assert np.isfinite(stabilite.marge_locale(m, bord, -1.25, bornes=(-20.0, 20.0))["marge_locale"].iloc[0])


def test_marge_locale_non_definie_quand_la_portance_plafonne() -> None:
    m = _Analytique()
    m.b = -m.a / 300.0  # ∂CN/∂α = 0 à α = 10
    points = pd.DataFrame({**{n: 0.0 for n in NOMS}, "mach": 0.8, "alpha": [0.0, 10.0]})
    r = stabilite.marge_locale(m, points, 0.0)["marge_locale"]
    assert np.isfinite(r.iloc[0]) and math.isnan(r.iloc[1])


def _avec_points(tmp_path: Path, points: Any, **plus: Any) -> Path:
    import yaml

    d = yaml.safe_load((DOSSIER / "EXEMPLE_EXTERNE" / "vehicule.yaml").read_text(encoding="utf-8"))
    d["modele"]["source"] = str(DOSSIER / "EXEMPLE_EXTERNE" / "mon_modele.py") + ":calcul_aero"
    d["configurations"]["PLEIN"]["points_de_vol"] = points
    d.update(plus)
    f = tmp_path / "vehicule.yaml"
    f.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    return f


@pytest.mark.parametrize(("ecrit", "lus", "dits"), [
    ([{"nom": "Montée", "mach": 0.8, "altitude": 1000}], [("Montée", 0.8, 1000.0)], 0),
    ([0.8, 1000], [("PV1", 0.8, 1000.0)], 0),
    ([[0.8, 1000], [1.2, 0]], [("PV1", 0.8, 1000.0), ("PV2", 1.2, 0.0)], 0),
    ({"mach": 0.8, "altitude": 0}, [("PV1", 0.8, 0.0)], 0),
    ([[0.8, 0], [0.8, 0], "x", {"mach": 1}, {"mach": 0.9, "altitude": 0, "alt": 3}], [("PV1", 0.8, 0.0), ("PV5", 0.9, 0.0)], 4),
    (None, [], 0),
])
def test_points_de_vol_lus(ecrit: Any, lus: list[Any], dits: int, tmp_path: Path) -> None:
    v = lire_vehicule(_avec_points(tmp_path, ecrit))
    assert [(p.nom, p.mach, p.altitude) for p in v.configurations["PLEIN"].points_de_vol] == lus
    messages = [m for m in map(str, v.avertissements) if "points_de_vol" in m]
    assert len(messages) >= dits and (dits or not messages)


def test_points_de_vol_polaires_et_cartes(tmp_path: Path) -> None:
    """Une famille par configuration, une condition « point » dans le site, et un avertissement pour un point mal placé."""
    f = _avec_points(tmp_path, [{"nom": "Montée", "mach": 0.8123456789, "altitude": 1234.5678}, {"nom": "Hors", "mach": 7.0, "altitude": 0}])
    assert _main()(["--vehicule", str(f), "--sortie", str(tmp_path / "S"), "--rapide", "--sections", "J", "--sans-cao"]) == 0
    d = _donnees_site(tmp_path / "S" / "CARTE_IDENTITE.html")
    familles = {x["id"]: x for x in d["familles"] if x["id"].startswith("J_")}
    assert familles and all(k.endswith("_PLEIN") for k in familles)
    inc = next(x for k, x in familles.items() if "01_INCIDENCE" in k)
    point = next(x for x in inc["dims"] if x["col"] == "point")
    assert len(point["noms"]) == 2 and point["noms"][0].startswith("Montée : M = 0,81")
    assert "mach" not in inc["sources"][0]["col"] and set(inc["sources"][0]["col"]["point"]) <= {0, 1}
    assert "Montée" in point["noms"][0] and any(p.stat().st_size for p in (tmp_path / "S" / "J_POINTS_DE_VOL").rglob("*.svg"))
    resume = " ".join((tmp_path / "S" / "RESUME.txt").read_text(encoding="utf-8").split())
    assert "Hors (M 7" in resume and "hors des cartes" in resume and "Montée (M" not in resume


def _donnees_site(page: Path) -> dict[str, Any]:
    texte = page.read_text(encoding="utf-8")
    m = re.search(r"<script[^>]*application/json[^>]*>(.*?)</script>", texte, re.DOTALL)
    assert m is not None
    return dict(json.loads(m.group(1)))


def test_nz_max_d_un_point_de_vol_est_celui_de_la_carte(tmp_path: Path) -> None:
    """Le bilan d'un point va jusqu'à la butée exacte : même nz max que la manœuvrabilité, pas celui du dernier α de la grille."""
    f = _avec_points(tmp_path, [{"nom": "P", "mach": 0.9, "altitude": 2000}])
    at = _atelier(f, tmp_path)
    c = at.confs[0]
    e = at.equilibrer(c, [0.9], at.g.alphas_equilibre, altitudes=(2000.0,))
    q = equilibre.pression_dynamique(at.aero, np.array([0.9]), np.array([2000.0]))
    attendu = equilibre.manoeuvrabilite(e, c, q, at.aero.s_ref, at.v.nz_max, at.v.butees).iloc[0]
    texte = str(next(v for k, v in at.points_de_vol().chiffres if str(k).startswith("P PLEIN")))
    lu = re.search(r"nz max (-?[\d.]+) g", texte.replace(",", "."))
    assert lu is not None and float(lu.group(1)) == pytest.approx(float(attendu["nz_eq_max"]), abs=0.02), texte


def test_sans_point_de_vol_pas_de_section(tmp_path: Path) -> None:
    f = _avec_points(tmp_path, None)
    assert _main()(["--vehicule", str(f), "--sortie", str(tmp_path / "S"), "--rapide", "--sections", "J", "--sans-cao"]) == 0
    assert not (tmp_path / "S" / "J_POINTS_DE_VOL").exists()


def test_niveaux_bornes_par_le_yaml() -> None:
    n = specs.niveaux_bornes(0.5, 4.0)[0]
    assert n[0] == 0.5 and n[-1] == 4.0 and np.all(np.diff(n) > 0) and 4 <= len(n) <= 20


def test_isolignes_et_echelles_du_yaml_sur_les_cartes(tmp_path: Path) -> None:
    f = _avec_points(tmp_path, [0.8, 1000], figures={"isolignes": {"Cm": [0.123], "inconnue": [1]}, "echelles": {"CN": [-0.5, 0.5]}})
    assert _main()(["--vehicule", str(f), "--sortie", str(tmp_path / "S"), "--rapide", "--sections", "B", "--sans-cao"]) == 0
    d = _donnees_site(tmp_path / "S" / "CARTE_IDENTITE.html")
    carte = next(x for x in d["familles"] if x["genre"] == "carte")
    q = {x["cle"]: x for x in carte["grandeurs"]}
    assert q["CN"]["echelle"] == [-0.5, 0.5] and "0.123" in json.dumps(carte)
    assert "inconnue" in (tmp_path / "S" / "RESUME.txt").read_text(encoding="utf-8")


def _xml_docx(chemin: Path) -> dict[str, Any]:
    import zipfile
    from xml.etree import ElementTree

    with zipfile.ZipFile(chemin) as z:
        assert z.testzip() is None
        return {n: ElementTree.fromstring(z.read(n)) if n.endswith((".xml", ".rels")) else z.read(n) for n in z.namelist()}


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def test_rapport_word_complet_et_bien_forme(tmp_path: Path) -> None:
    from carac import word

    d = _description(auteur="A & B")
    vue = d["sections"][0]["vues"][0]
    vue["pied"] = ["Moments réduits au CDG — (x ; y ; z) = (−1 250 ; 0 ; 0) mm", "Entrées constantes — β = 0°"]
    vue["blocs"].append({"genre": "tableau", "titre": "Valeurs", "entetes": ["Grandeur", "C<sub>m</sub>"], "lignes": [["Plein < vide", "−0,5"], ["x", "1 250"]]})
    d["sections"][0]["vues"][1]["blocs"] = _blocs()[1:2]
    vues: list[Any] = []
    n = word.ecrire(d, tmp_path / "R" / "RAPPORT.docx", lambda *a: vues.append(a))
    p = _xml_docx(tmp_path / "R" / "RAPPORT.docx")
    doc = p["word/document.xml"]
    assert len([k for k in p if k.startswith("word/media/")]) >= n >= 3 and vues
    # tout lien interne existe, et chaque partie a son type
    liens = {r.get("Id"): r.get("Target") for r in p["word/_rels/document.xml.rels"]}
    utilises = {v for e in doc.iter() for k, v in e.attrib.items() if "officeDocument/2006/relationships" in k}
    assert utilises <= set(liens) and all(f"word/{t}" in p for t in liens.values())
    types = {x.get("PartName") for x in p["[Content_Types].xml"]} - {None}
    assert {f"/{k}" for k in p if k.startswith("word/") and k.endswith(".xml")} <= types
    # les styles employés sont définis : c'est eux que Word remplace par ceux du rapport d'accueil
    definis = {s.get(W + "styleId") for s in p["word/styles.xml"].iter(W + "style")}
    employes = {e.get(W + "val") for nom in ("pStyle", "rStyle", "tblStyle") for e in doc.iter(W + nom)}
    assert {"Titre1", "Titre2"} <= employes <= definis
    texte = "".join(t.text or "" for t in doc.iter(W + "t"))
    for attendu in ("A & B", "Un & deux, 5 < 6", "Plein < vide", "Moments réduits au CDG", "Un commentaire.", "Deux lignes."):
        assert attendu in texte
    # chaque figure de la vue (mosaïque, carte) porte le point d'application : elles seront copiées une à une
    assert texte.count("Moments réduits au CDG") == texte.count("Entrées constantes") == 2
    champs = "".join(t.text or "" for t in doc.iter(W + "instrText"))
    assert "TOC" in champs and champs.count("SEQ Figure") == n and "SEQ Tableau" in champs
    signets = {b.get(W + "name") for b in doc.iter(W + "bookmarkStart")}
    assert {h.get(W + "anchor") for h in doc.iter(W + "hyperlink")} <= signets
    # une section vide n'a pas de titre ; deux écritures identiques donnent le même fichier
    assert "Vide" not in [t.text for t in doc.iter(W + "t")]
    word.ecrire(d, tmp_path / "bis.docx")
    assert (tmp_path / "bis.docx").read_bytes() == (tmp_path / "R" / "RAPPORT.docx").read_bytes()


def test_rapport_word_depuis_le_serveur_et_la_ligne_de_commande(tmp_path: Path) -> None:
    d = _description()
    d["sections"][0]["vues"] = d["sections"][0]["vues"][:1]
    serveur, _ = _serveur(tmp_path)
    try:
        code, r = _http(serveur, "/api/word", d)
        assert code == 200 and r["adresse"] == "RAPPORT.docx" and Path(r["fichier"]).is_file() and r["figures"] == 2
        assert _http(serveur, "/api/word", {"version": 1})[0] == 400
    finally:
        serveur.shutdown()
        serveur.server_close()
    (tmp_path / "d.json").write_text(json.dumps(d), encoding="utf-8")
    assert _main()(["--rapport", str(tmp_path / "d.json"), "--format", "docx", "--sortie", str(tmp_path / "S")]) == 0
    assert (tmp_path / "S" / "RAPPORT.docx").is_file() and not (tmp_path / "S" / "RAPPORT.pdf").exists()
