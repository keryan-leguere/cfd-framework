"""Le modèle aéro d'exemple (01_EXEMPLE/MODELE_AERO) et son encapsulation f2py.

Deux parties :

- la lecture des docstrings f2py (``Signature``), sans compilateur ;
- le modèle compilé dans un dossier temporaire (deux fois : -O0 et
  -O3 -ffast-math), appelé par ``ModeleAeroElementaire`` (1_ELEMENTAIRE) et sa
  surcouche ``ModeleAero`` (2_SURCOUCHE) — sauté sans gfortran, meson ou ninja. Ces tests vérifient aussi le Fortran lui-même : nœuds des tables
  au bit près, symétrie, transport des moments, propulsion, codes IERR.

La suite n'écrit jamais dans le paquet.
"""

from __future__ import annotations

import importlib
import importlib.util
import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd
import pytest

from cfd_validation import Dispersions, ErreurDispersion
from cfd_validation.paths import EXEMPLE_DIR

PROJET = EXEMPLE_DIR / "MODELE_AERO"
PYTHON = PROJET / "PYTHON"
BIN = str(Path(sys.executable).parent)
# f2py prend distutils tant que numpy.distutils existe, meson sinon : meson et ninja ne
# sont requis que dans le second cas (construire.sh n'impose aucun backend).
try:
    import numpy.distutils  # type: ignore[import-not-found,unused-ignore]  # absent en Python >= 3.12

    _OUTILS: tuple[str, ...] = ("gfortran",)
except ImportError:
    _OUTILS = ("gfortran", "meson", "ninja")
OUTILLAGE = all(shutil.which(o, path=os.pathsep.join([BIN, os.environ.get("PATH", "")])) for o in _OUTILS)
avec_compilateur = pytest.mark.skipif(not OUTILLAGE, reason="gfortran, meson ou ninja absent")


ELEMENTAIRE, SURCOUCHE, DONNEES = (PYTHON / d for d in ("1_ELEMENTAIRE", "2_SURCOUCHE", "3_DONNEES"))


def _charger(nom: str) -> ModuleType:
    """Les scripts de PYTHON/ et de ses dossiers s'importent entre eux par leur nom : même chose ici."""
    for dossier in (PYTHON, ELEMENTAIRE, SURCOUCHE):
        if str(dossier) not in sys.path:
            sys.path.insert(0, str(dossier))
    return importlib.import_module(nom)


mf = _charger("modele_f2py")
me = _charger("modele_aero_elementaire")
ma = _charger("modele_aero")
cy = _charger("calcul_yaml")
#: L'encapsulation primaire : celle que juge la validation.
Elem = me.ModeleAeroElementaire
#: Codes IERR de AERCAL.
IERR_NOMINAL, IERR_NON_INITIALISE, IERR_HORS_DOMAINE, IERR_IPROPU, IERR_VITESSE = range(5)


def _lire_csv(chemin: Path, **options: Any) -> pd.DataFrame:
    """Relecture exacte : ``round_trip`` avant pandas 3, le défaut après (l'option y est dépréciée)."""
    if int(pd.__version__.split(".")[0]) < 3:
        options["float_precision"] = "round_trip"
    return pd.read_csv(chemin, **options)


# --------------------------------------------------------------------------
# Sources
# --------------------------------------------------------------------------


def test_tables_a_jour() -> None:
    """aero_tables.f correspond à OUTILS/generer_tables.py."""
    res = subprocess.run(
        [sys.executable, str(PROJET / "OUTILS" / "generer_tables.py"), "--verifier"],
        capture_output=True, text=True,
    )
    assert res.returncode == 0, res.stderr


def test_sources_format_fixe_et_ascii() -> None:
    """Colonne 72 tenue (au-delà, tronqué sans erreur) et ASCII pur (f2py refuse le reste)."""
    fichiers = [*PROJET.glob("SOURCES/*.f"), *PROJET.glob("SOURCES/*.inc")]
    assert len(fichiers) == 5
    for f in fichiers:
        texte = f.read_bytes()
        assert all(o < 128 for o in texte), f.name
        for i, ligne in enumerate(texte.decode().splitlines(), start=1):
            assert len(ligne) <= 72 or ligne[:1] in "Cc*!", f"{f.name}:{i}"


def test_une_directive_f2py_apres_chaque_entry() -> None:
    lignes = (PROJET / "SOURCES" / "aero_modele.f").read_text().splitlines()
    entrees = [i for i, ligne in enumerate(lignes) if ligne.lstrip().upper().startswith("ENTRY ")]
    assert len(entrees) == 4  # AERINI, AERCFG, AERDSP, AERCAL
    for i in entrees:
        j = i + 1
        while lignes[j][:1] not in "Cc" or not lignes[j].strip():  # les lignes de continuation de l'ENTRY
            j += 1
        suite = [ligne for ligne in lignes[j : j + 6] if ligne.upper().startswith("CF2PY")]
        assert any("INTENT(IN)" in s.upper() for s in suite), lignes[i]
        # seule la phase de calcul a des sorties : les phases d'init n'ont pas de code de retour
        assert any("INTENT(OUT)" in s.upper() for s in suite) == ("AERCAL" in lignes[i].upper()), lignes[i]


# --------------------------------------------------------------------------
# Lecture des docstrings f2py (sans compilateur)
# --------------------------------------------------------------------------

DOC_AERCAL = """cx,cy,ierr = aercal(mach,alpha,ipropu)

Wrapper for ``aercal``.

Parameters
----------
mach : input float
alpha : input float
ipropu : input int

Returns
-------
cx : float
cy : float
ierr : int
"""

DOC_OPTIONNEL = """coef,ierr = phase(x,tab,[n,mode])

Wrapper for ``phase``.

Parameters
----------
x : input float
tab : input rank-1 array('d') with bounds (n)

Other Parameters
----------------
n : input int, optional
    Default: shape(tab, 0)
mode : input int, optional

Returns
-------
coef : rank-1 array('d') with bounds (6)
ierr : int
"""


def test_signature_scalaire() -> None:
    s = mf.Signature.depuis_doc(DOC_AERCAL)
    assert s.nom == "aercal"
    assert s.noms_entrees == ("mach", "alpha", "ipropu")
    assert s.noms_sorties == ("cx", "cy", "ierr")
    assert [a.reel for a in s.entrees] == [True, True, False]
    assert [a.entier for a in s.entrees] == [False, False, True]
    assert s.sorties[-1].entier
    assert str(s) == "cx, cy, ierr = aercal(mach, alpha, ipropu)"


def test_signature_optionnels_et_tableaux() -> None:
    s = mf.Signature.depuis_doc(DOC_OPTIONNEL)
    assert s.noms_entrees == ("x", "tab", "n", "mode")
    assert [a.optionnel for a in s.entrees] == [False, False, True, True]
    assert s.entrees[1].tableau and not s.entrees[1].reel
    assert s.entrees[2].entier
    assert s.sorties[0].tableau


def test_signature_sans_sortie() -> None:
    s = mf.Signature.depuis_doc("aero()\n\nWrapper for ``aero``.\n")
    assert s.noms_entrees == () and s.noms_sorties == ()


@pytest.mark.parametrize("doc", [None, "", "pas une signature"])
def test_signature_illisible(doc: str | None) -> None:
    with pytest.raises(mf.ErreurModele):
        mf.Signature.depuis_doc(doc, "x")


# --------------------------------------------------------------------------
# Points de vol en YAML (sans compilateur)
# --------------------------------------------------------------------------


def test_yaml_valeurs() -> None:
    assert cy.valeurs("x", 3.0) == [3.0]
    assert cy.valeurs("x", [1, 2]) == [1, 2]
    assert cy.valeurs("x", {"de": 0, "a": 10, "pas": 2}) == [0, 2, 4, 6, 8, 10]
    assert cy.valeurs("x", {"de": 0, "a": 0.3, "pas": 0.1}) == pytest.approx([0, 0.1, 0.2, 0.3])  # « a » gardé
    assert cy.valeurs("x", {"de": 0, "a": 9, "pas": 2}) == [0, 2, 4, 6, 8]
    assert cy.valeurs("x", {"de": 0, "a": 10, "n": 5}) == [0, 2.5, 5, 7.5, 10]
    for mauvais, motif in (({"de": 0, "a": 10}, "de, a, pas"), ({"de": 0, "a": 1, "pas": 0}, "positif"),
                           ({"de": 2, "a": 1, "pas": 1}, "de = 2"), ([], "vide")):
        with pytest.raises(cy.ErreurYaml, match=motif):
            cy.valeurs("alpha", mauvais)


def test_yaml_exemple_et_refus(tmp_path: Path) -> None:
    fonction, sortie, df, sondes, tirage = cy.lire_pdv(SURCOUCHE / "exemple_pdv.yaml")
    assert tirage is None  # « tirage: neutre »
    assert fonction == "calcul_aero" and sortie == SURCOUCHE / "SORTIE" / "exemple_pdv.csv" and sondes is False
    # généré par OUTILS/generer_yaml_calcul_aero.py : le point de référence des PARAMETRES, puis un balayage
    assert df.groupby("bloc", sort=False).size().to_dict() == {"point_de_reference": 1, "balayage_Mach": 25}
    reference = {p: v for p, (v, *_) in ma.ModeleAero.PARAMETRES.items()}
    assert df.iloc[0][list(reference)].to_dict() == reference
    balayage = df[df["bloc"] == "balayage_Mach"]
    assert list(balayage["alpha_deg"][:5]) == [-20.0, -10.0, 0.0, 10.0, 20.0]  # dernière clé la plus rapide
    assert sorted(set(balayage["Mach"])) == pytest.approx([0.3, 0.725, 1.15, 1.575, 2.0])  # le domaine déclaré
    assert set(df.columns) - {"bloc"} == set(ma.ModeleAero.PARAMETRES)  # init facultatifs : en commentaire
    f = tmp_path / "f.yaml"
    for texte, motif in (("pdv: {mach: 1}\nautre: 1\n", "inconnue"), ("fonction: x\npdv: {mach: 1}\n", "fonction"),
                         ("sortie: a.csv\n", "pdv"), ("sondes: oui\npdv: {mach: 1}\n", "sondes")):
        f.write_text(texte)
        with pytest.raises(cy.ErreurYaml, match=motif):
            cy.lire_pdv(f)
    f.write_text("pdv: {mach: 1}\n")
    assert cy.lire_pdv(f)[1] == tmp_path / "f.csv"  # sortie par défaut : à côté du YAML
    assert cy.lire_pdv(f).sondes is False  # sondes : faux par défaut
    elem = cy.lire_pdv(ELEMENTAIRE / "exemple_pdv_elementaire.yaml")
    assert elem.fonction == "calcul_aero_elementaire" and elem.sondes is True
    assert set(elem.df.columns) - {"bloc"} == set(Elem.DEFAUTS_CALCUL)  # init : défauts au calcul
    assert elem.df.iloc[0][list(Elem.DEFAUTS_CALCUL)].to_dict() == Elem.DEFAUTS_CALCUL


# --------------------------------------------------------------------------
# Modèle compilé
# --------------------------------------------------------------------------

#: Arguments de AERINI : le calcul les prend avec le point (pas de constante cachée dans l'objet).
#: AERDSP au tirage neutre (biais 0, facteurs 1) : ne disperse rien.
NEUTRE: dict[str, Any] = {"bcx": 0.0, "fcx": 1.0, "fcy": 1.0, "bcz": 0.0, "fcz": 1.0, "fcl": 1.0,
                          "bcm": 0.0, "fcm": 1.0, "bcn": 0.0, "fcn": 1.0, "fdcxp": 1.0, "fdcmg": 1.0}
INIT: dict[str, Any] = {"xref": 1.2, "yref": 0.0, "zref": 0.0, "lref": 0.2, "sref": 0.031415926535897934,
                        "biaicx": 0.0, **NEUTRE}
#: Les valeurs d'init écrites dans PYTHON/3_DONNEES/defauts_init.yaml (AERINI, AERCFG), à plat.
YAML_INIT: dict[str, Any] = {k: v for s in Elem.defauts_par_phase().values() for k, v in s.items()}
#: Les arguments des seuls efforts (amortissement, pression dynamique) : sans effet sur cx … cn.
DYNAMIQUE: dict[str, Any] = {"p": 0.0, "q": 0.0, "r": 0.0, "alphap": 0.0, "betap": 0.0, "vit": 300.0, "pdyn": 5.0e4}
POINT: dict[str, Any] = {"mach": 0.9, "alpha": 8.0, "beta": 3.0, "xg": 1.05, "yg": 0.004, "zg": -0.012,
                         "ipropu": 1, "dm": 5.0, "dn": 0.0, **DYNAMIQUE}
NOMS = ("cx", "cy", "cz", "cl", "cm", "cn")
EFFORTS = ("fx", "fy", "fz", "mx", "my", "mz")
AMORTISSEMENT = ("clp", "cmq", "cmap", "cnr", "cnbp")
RESULTATS = (*NOMS, *AMORTISSEMENT, *EFFORTS, "idomai", "ierr")
TABLES_SONDEES = ("cx", "cz", "cm", "cy", "cl", "cn", "dcxp", "dcmg", "dczr", "dcxb", *AMORTISSEMENT)
SONDES = (*(f"valid_tab_{n}" for n in TABLES_SONDEES),
          *(f"valid_dsp_{n}{s}" for n in ("cx", "cz", "cm", "cy", "cl", "cn", "dcxp", "dcmg") for s in ("_nom", "")))


def _construire(dossier: Path, nom: str, fflags: str, script: Path = PYTHON / "construire.sh") -> None:
    res = subprocess.run(
        ["bash", str(script), nom, str(dossier)], capture_output=True, text=True,
        env={**os.environ, "FFLAGS": fflags, "CFD_VALIDATION_PYTHON": sys.executable},
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "aerini(xref,yref,zref,lref,sref)" in res.stdout and "ierr = aerini" not in res.stdout
    assert "aercfg(biaicx)" in res.stdout
    assert "aerdsp(bcx,fcx,fcy,bcz,fcz,fcl,bcm,fcm,bcn,fcn,fdcxp,fdcmg)" in res.stdout
    assert ("cx,cy,cz,cl,cm,cn,clp,cmq,cmap,cnr,cnbp,fx,fy,fz,mx,my,mz,idomai,ierr = "
            "aercal(mach,alpha,beta,xg,yg,zg,ipropu,dm,dn,p,q,r,alphap,betap,vit,pdyn)") in res.stdout
    journal = (dossier / f"{nom}.compilation.log").read_text(encoding="utf-8")
    assert journal.startswith(f"# Compilation f2py de {nom} — réussie")
    for rubrique in ("## Machine", "## Compilateurs", "## Python et f2py", "## Sources (SHA-256)",
                     "## Commandes réelles du compilateur Fortran", "## Module", "## Sortie complète de f2py"):
        assert rubrique in journal, rubrique
    # les options réellement reçues par le compilateur : au journal et à l'écran
    reelles = next(ligne for ligne in journal.splitlines() if ligne.startswith("options réelles :"))
    assert all(o in reelles.split() for o in fflags.split()), reelles
    assert any(ligne.startswith("options : ") and fflags.split()[0] in ligne for ligne in res.stdout.splitlines())
    # les options demandées arrivent bien au compilateur, sur chaque source
    commandes = journal.split("## Commandes réelles du compilateur Fortran")[1].split("## Module")[0]
    # meson donne une ligne par source ; distutils (Python < 3.12), une par famille de compilateur
    debuts = (("Fortran f77 compiler", "Fortran fix compiler") if "Fortran f77 compiler" in commandes
              else ("aero_interp.f", "aero_modele.f", "aero_tables.f"))
    for debut in debuts:
        ligne = next(x for x in commandes.splitlines() if x.strip().startswith(debut))
        assert all(o in ligne.split() for o in fflags.split()), ligne


@pytest.fixture(scope="module")
def bibliotheques(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Deux compilations ; l'appel brut avant toute init est fait ici, une seule fois."""
    if not OUTILLAGE:
        pytest.skip("gfortran, meson ou ninja absent")
    dossier = tmp_path_factory.mktemp("f2py")
    _construire(dossier, "aerolib_t0", "-O0")
    _construire(dossier, "aerolib_t3", "-O3 -ffast-math")
    t0 = mf.importer_bibliotheque("aerolib_t0", dossier)
    t3 = mf.importer_bibliotheque("aerolib_t3", dossier)
    avant_init = t0.aercal(**POINT)
    return {"dossier": dossier, "t0": t0, "t3": t3, "avant_init": avant_init}


@pytest.fixture
def modele(bibliotheques: dict[str, Any]) -> Any:
    return Elem(bibliotheques["t0"], verbose=False)


@pytest.fixture
def haut(bibliotheques: dict[str, Any]) -> Any:
    """La surcouche, sur le même module."""
    return ma.ModeleAero(bibliotheques["t0"], verbose=False)


@avec_compilateur
def test_aercal_avant_aerini(bibliotheques: dict[str, Any]) -> None:
    *coefs, ierr = bibliotheques["avant_init"]
    assert ierr == IERR_NON_INITIALISE
    assert coefs == [0.0] * 18  # amortissement, efforts et domaine compris


@avec_compilateur
def test_noms_lus_dans_la_docstring(modele: Any) -> None:
    assert modele.arguments_init == ("xref", "yref", "zref", "lref", "sref", "biaicx", *NEUTRE)
    assert [s.nom for s in modele.signatures_init] == ["aerini", "aercfg", "aerdsp"]
    assert modele.arguments_calcul == tuple(POINT)
    assert tuple(modele.sondes) == SONDES
    assert modele.colonnes_entree == modele.arguments_init + modele.arguments_calcul
    assert modele.signature_calcul.noms_sorties == RESULTATS
    assert modele.colonnes_obligatoires == modele.colonnes_entree
    assert modele.colonnes_sortie == (*RESULTATS, *SONDES)
    assert "aercal(mach, alpha" in modele.decrire()
    assert not hasattr(modele, "lref")  # l'objet ne garde aucune valeur d'argument


@avec_compilateur
def test_refus_du_point(modele: Any) -> None:
    # AERINI n'a pas de code de retour : une LREF nulle laisse le modèle non initialisé
    refuse = modele.calcul_point(**{**INIT, "lref": 0.0}, **POINT)
    assert refuse["ierr"] == IERR_NON_INITIALISE and refuse["cx"] == 0.0
    assert modele.calcul_point(**INIT, **POINT)["ierr"] == IERR_NOMINAL  # réinit à la ligne suivante
    with pytest.raises(mf.ErreurModele, match="inconnu"):
        modele.calcul_point(**INIT, **POINT, inconnu=1.0)
    with pytest.raises(mf.ErreurModele, match=r"aerini.*lref"):
        modele.calcul_point(**{k: v for k, v in INIT.items() if k != "lref"}, **POINT)


@avec_compilateur
def test_noeuds_au_bit_pres(modele: Any, bibliotheques: dict[str, Any]) -> None:
    """CDG au point de référence, sans propulsion ni gouverne : AERCAL rend les tables du COMMON.

    Plus les deux incréments lus ailleurs (DCZR en radians, DCXB en |beta|), donnés par leurs sondes.
    """
    tab = bibliotheques["t0"].aertab
    neutre = {"xg": 1.2, "yg": 0.0, "zg": 0.0, "ipropu": 0, "dm": 0.0, "dn": 0.0, **DYNAMIQUE}
    for i, j in itertools.product(range(7), range(7)):
        r = modele.calcul_point(**INIT, mach=tab.tmach[i], alpha=tab.talpha[j], beta=0.0, **neutre)
        assert r["ierr"] == IERR_NOMINAL
        # |beta| = 0 : première colonne de TDCXB, nulle ; sous Mach 0.8, TDCXB n'est pas lue (sonde NaN)
        lue = tab.tmach[i] > 0.8
        assert r["valid_tab_dcxb"] == 0.0 if lue else math.isnan(r["valid_tab_dcxb"])
        assert [r["cx"], r["cz"], r["cm"]] == [float(tab.tcx[i, j]) + (r["valid_tab_dcxb"] if lue else 0.0),
                                               float(tab.tcz[i, j]) + r["valid_tab_dczr"], float(tab.tcm[i, j])]
        r = modele.calcul_point(**INIT, mach=tab.tmach[i], alpha=0.0, beta=tab.tbeta[j], **neutre)
        assert [r["cy"], r["cl"], r["cn"]] == [float(tab.tcy[i, j]), float(tab.tcl[i, j]), float(tab.tcn[i, j])]


@avec_compilateur
def test_centre_de_maille(modele: Any, bibliotheques: dict[str, Any]) -> None:
    tab = bibliotheques["t0"].aertab
    m, a = 0.5 * (tab.tmach[2] + tab.tmach[3]), 0.5 * (tab.talpha[4] + tab.talpha[5])
    r = modele.calcul_point(**INIT, mach=m, alpha=a, beta=0.0, xg=1.2, yg=0.0, zg=0.0, ipropu=0, dm=0.0, dn=0.0,
                            **DYNAMIQUE)
    assert r["cz"] - r["valid_tab_dczr"] == pytest.approx(tab.tcz[2:4, 4:6].mean(), abs=1e-15)


@avec_compilateur
def test_symetrie_en_beta(modele: Any) -> None:
    plus = modele.calcul_point(**INIT, **{**POINT, "yg": 0.0})
    moins = modele.calcul_point(**INIT, **{**POINT, "yg": 0.0, "beta": -POINT["beta"]})
    for n in ("cy", "cl", "cn"):
        assert plus[n] == pytest.approx(-moins[n], abs=1e-15)
    for n in ("cx", "cz", "cm"):
        assert plus[n] == pytest.approx(moins[n], abs=1e-15)


@avec_compilateur
def test_transport_des_moments(bibliotheques: dict[str, Any]) -> None:
    """M(G) = M(R) + (R − G) × F / LREF, avec un point de référence et une LREF non standard."""
    xref, yref, zref, lref = 1.1, 0.002, -0.003, 0.25
    m = Elem(bibliotheques["t0"])
    init = {**INIT, "xref": xref, "yref": yref, "zref": zref, "lref": lref}
    en_r = m.calcul_point(**init, **{**POINT, "xg": xref, "yg": yref, "zg": zref})
    en_g = m.calcul_point(**init, **POINT)
    for n in ("cx", "cy", "cz"):
        assert en_g[n] == en_r[n]
    rx, ry, rz = ((xref - POINT["xg"]) / lref, (yref - POINT["yg"]) / lref, (zref - POINT["zg"]) / lref)
    cx, cy, cz = en_r["cx"], en_r["cy"], en_r["cz"]
    assert en_g["cl"] == pytest.approx(en_r["cl"] + ry * cz - rz * cy, abs=1e-14)
    assert en_g["cm"] == pytest.approx(en_r["cm"] + rz * cx - rx * cz, abs=1e-14)
    assert en_g["cn"] == pytest.approx(en_r["cn"] + rx * cy - ry * cx, abs=1e-14)


@avec_compilateur
def test_biais_de_configuration(modele: Any) -> None:
    """AERCFG : CX décalé du biais, la sonde de la table non ; le transport voit le CX biaisé."""
    sans = modele.calcul_point(**INIT, **POINT)
    avec = modele.calcul_point(**{**INIT, "biaicx": 0.01}, **POINT)
    assert avec["cx"] - sans["cx"] == pytest.approx(0.01, abs=1e-15)
    assert avec["valid_tab_cx"] == sans["valid_tab_cx"]
    assert (avec["cy"], avec["cz"], avec["cl"]) == (sans["cy"], sans["cz"], sans["cl"])
    rz, ry = (INIT["zref"] - POINT["zg"]) / INIT["lref"], (INIT["yref"] - POINT["yg"]) / INIT["lref"]
    assert avec["cm"] - sans["cm"] == pytest.approx(rz * 0.01, abs=1e-15)
    assert avec["cn"] - sans["cn"] == pytest.approx(-ry * 0.01, abs=1e-15)
    # le biais reste posé tant qu'AERCFG n'est pas rappelée, et revient à zéro quand on la rappelle
    assert modele.calcul_point(**INIT, **POINT) == sans


@avec_compilateur
def test_propulsion(modele: Any, bibliotheques: dict[str, Any]) -> None:
    tab = bibliotheques["t0"].aertab
    sans = modele.calcul_point(**INIT, **{**POINT, "ipropu": 0})
    avec = modele.calcul_point(**INIT, **POINT)
    assert avec["cx"] - sans["cx"] == pytest.approx(np.interp(POINT["mach"], tab.tmachp, tab.tdcxp), abs=1e-14)
    assert (avec["cy"], avec["cz"]) == (sans["cy"], sans["cz"])


@avec_compilateur
def test_codes_ierr(modele: Any) -> None:
    assert modele.calcul_point(**INIT, **{**POINT, "mach": 3.0})["ierr"] == IERR_HORS_DOMAINE
    assert modele.calcul_point(**INIT, **{**POINT, "alpha": -30.0})["ierr"] == IERR_HORS_DOMAINE
    # grille propulsive (0.4…1.8) plus étroite que la grille aéro (0.3…2.0)
    assert modele.calcul_point(**INIT, **{**POINT, "mach": 0.35, "ipropu": 0})["ierr"] == IERR_NOMINAL
    assert modele.calcul_point(**INIT, **{**POINT, "mach": 0.35, "ipropu": 1})["ierr"] == IERR_HORS_DOMAINE
    r = modele.calcul_point(**INIT, **{**POINT, "ipropu": 2})
    assert r["ierr"] == IERR_IPROPU and [r[n] for n in NOMS] == [0.0] * 6
    r = modele.calcul_point(**INIT, **{**POINT, "vit": 0.0})  # l'amortissement divise par la vitesse
    assert r["ierr"] == IERR_VITESSE and [r[n] for n in RESULTATS[:-1]] == [0.0] * 18
    sature = modele.calcul_point(**INIT, **{**POINT, "mach": 3.0})
    bord = modele.calcul_point(**INIT, **{**POINT, "mach": 2.0})
    assert [sature[n] for n in NOMS] == [bord[n] for n in NOMS]


@avec_compilateur
def test_etat_fortran_partage_entre_objets(bibliotheques: dict[str, Any]) -> None:
    """Deux objets, une bibliothèque, deux LREF : l'init suivie est celle de la bibliothèque."""
    a, b = Elem(bibliotheques["t0"]), Elem(bibliotheques["t0"])
    seul = a.calcul_point(**{**INIT, "lref": 0.1}, **POINT)
    assert b.calcul_point(**{**INIT, "lref": 0.4}, **POINT)["cm"] != seul["cm"]  # réinitialise le Fortran
    assert a.calcul_point(**{**INIT, "lref": 0.1}, **POINT) == seul


@avec_compilateur
def test_deux_compilations_cote_a_cote(bibliotheques: dict[str, Any]) -> None:
    """-O0 et -O3 -ffast-math chargées ensemble : états séparés, écarts de quelques ULP."""
    a, b = Elem(bibliotheques["t0"]), Elem(bibliotheques["t3"])
    ra = a.calcul_point(**{**INIT, "lref": 0.1}, **POINT)
    rb = b.calcul_point(**INIT, **POINT)
    rc = a.calcul_point(**INIT, **POINT)
    assert ra["cm"] != rb["cm"]
    for n in NOMS:
        assert rb[n] == pytest.approx(rc[n], rel=1e-13, abs=1e-15)


# -- DataFrame --------------------------------------------------------------


def _plan() -> pd.DataFrame:
    lignes = [{"cas": f"C{i}", **INIT, **POINT, "mach": m, "alpha": a, "ipropu": p}
              for i, (m, a, p) in enumerate(itertools.product((0.5, 1.2, 2.5), (-5.0, 0.0, 12.0), (0, 1)))]
    return pd.DataFrame(lignes)


@avec_compilateur
def test_calcul_aero_elementaire(modele: Any) -> None:
    df = _plan()
    sortie = modele.calcul_aero_elementaire(df)
    # sans n_tirage : un tirage neutre, numéro 0 (colonne « tirage », celle de cfd-dispersion)
    assert list(sortie.columns) == [*df.columns, "tirage", *RESULTATS, *SONDES]
    assert set(sortie["tirage"]) == {0}
    assert all(sortie[c].dtype == np.float64 for c in SONDES)
    pd.testing.assert_frame_equal(sortie[df.columns], df)  # entrées recopiées, cas compris
    assert sortie["ierr"].dtype == np.int64 and sortie["cx"].dtype == np.float64
    ligne = df.iloc[7]
    attendu = modele.calcul_point(**{n: ligne[n] for n in modele.colonnes_entree})
    assert {n: sortie.iloc[7][n] for n in attendu} == attendu
    assert set(sortie["ierr"]) == {0, 2}


@avec_compilateur
def test_calcul_aero_elementaire_index_conserve(modele: Any) -> None:
    df = _plan().set_index("cas")
    assert list(modele.calcul_aero_elementaire(df).index) == list(df.index)


@avec_compilateur
def test_init_par_ligne(modele: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """AERINI rappelée seulement quand une ligne change ses arguments."""
    appels: list[float] = []
    aerini = modele.bibliotheque.aerini
    monkeypatch.setattr(modele.bibliotheque, mf._INIT_COURANTE, {})
    monkeypatch.setattr(modele.bibliotheque, "aerini", lambda **a: (appels.append(a["lref"]), aerini(**a))[1])
    df = pd.DataFrame([{**INIT, **POINT}] * 5).assign(lref=[0.1, 0.1, 0.2, 0.2, 0.1])
    sortie = modele.calcul_aero_elementaire(df)
    assert appels == [0.1, 0.2, 0.1]
    seul = {lref: modele.calcul_point(**{**INIT, "lref": lref}, **POINT)["cm"] for lref in (0.1, 0.2)}
    assert list(sortie["cm"]) == [seul[0.1], seul[0.1], seul[0.2], seul[0.2], seul[0.1]]


@avec_compilateur
def test_calcul_aero_elementaire_refus(modele: Any) -> None:
    df = _plan()
    with pytest.raises(mf.ErreurModele, match=r"absente.*alpha"):
        modele.calcul_aero_elementaire(df.drop(columns="alpha"))
    with pytest.raises(mf.ErreurModele, match=r"absente.*alpha"):
        modele.calcul_elementaire(df.drop(columns="alpha"))
    with pytest.raises(mf.ErreurModele, match=r"absente.*lref"):
        modele.calcul_elementaire(df.drop(columns="lref"))  # le générique n'a aucune valeur par défaut
    with pytest.raises(mf.ErreurModele, match=r"déjà présentes.*cx"):
        modele.calcul_aero_elementaire(df.assign(cx=0.0))
    with pytest.raises(mf.ErreurModele, match=r"ipropu = 0.5"):
        modele.calcul_aero_elementaire(df.assign(ipropu=0.5))
    flottant = modele.calcul_aero_elementaire(df.assign(ipropu=1.0))["ierr"]
    entier = modele.calcul_aero_elementaire(df.assign(ipropu=1))["ierr"]
    assert list(flottant) == list(entier)


@avec_compilateur
def test_calcul_aero_elementaire_init_par_defaut(modele: Any) -> None:
    """Arguments d'init absents ou vides : defauts_init() (YAML + tirage neutre) ; donnés, ils priment."""
    df = _plan()
    init = list(Elem.defauts_init())
    assert set(init) == set(modele.arguments_init)
    complet = modele.calcul_aero_elementaire(df.assign(**Elem.defauts_init()))
    sans = modele.calcul_aero_elementaire(df.drop(columns=init))
    pd.testing.assert_frame_equal(sans[complet.columns.drop(init)], complet[complet.columns.drop(init)])
    assert {k: sans[k].unique().tolist() for k in init} == {k: [v] for k, v in Elem.defauts_init().items()}
    trou = df.drop(columns=init).assign(lref=[0.4] + [math.nan] * (len(df) - 1))
    r = modele.calcul_aero_elementaire(trou)
    assert r["lref"].iloc[0] == 0.4 and set(r["lref"].iloc[1:]) == {Elem.defauts_init()["lref"]}
    assert r["cm"].iloc[0] != sans["cm"].iloc[0] and r["cm"].iloc[1:].tolist() == sans["cm"].iloc[1:].tolist()


@avec_compilateur
def test_defauts_du_modele(modele: Any, bibliotheques: dict[str, Any]) -> None:
    """3_DONNEES (init, calcul) : une valeur par argument, reprise par la validation, jamais par le calcul."""
    assert set(Elem.defauts_init()) == set(modele.arguments_init)
    assert set(Elem.DEFAUTS_CALCUL) == set(modele.arguments_calcul)
    # le YAML donne AERINI et AERCFG ; AERDSP vient du tirage neutre des lois, rien n'est écrit
    assert set(Elem.defauts_par_phase()) == {"aerini", "aercfg"}
    assert list(modele.defauts) == list(modele.colonnes_entree)
    tables = _charger_tables(VALIDATION, "tables_defauts")
    assert tables.DEFAUTS == Elem.defauts_complets()  # rien de réécrit dans tables_modele.py
    with pytest.raises(mf.ErreurModele, match=r"absente.*mach"):  # DEFAUTS_CALCUL ne calcule rien
        modele.calcul_aero_elementaire(_plan().drop(columns="mach"))
    faute = type("Faute", (Elem,), {"DEFAUTS_CALCUL": {**Elem.DEFAUTS_CALCUL, "mahc": 0.8}})
    with pytest.raises(mf.ErreurModele, match=r"DEFAUTS_CALCUL : mahc"):
        faute(bibliotheques["t0"])
    with pytest.raises(mf.ErreurModele, match=r"DEFAUTS : alpha.*init"):  # mauvaise phase
        type("Phase", (Elem,), {"FICHIER_DEFAUTS": None,
                                          "DEFAUTS": {**YAML_INIT, "alpha": 0.0}})(bibliotheques["t0"])
    incomplet = type("Incomplet", (Elem,), {"DEFAUTS_CALCUL": {"mach": 0.8}})(bibliotheques["t0"])
    with pytest.raises(mf.ErreurModele, match=r"pas de valeur par défaut pour alpha"):
        _ = incomplet.defauts


@avec_compilateur
def test_sondes_facultatives(bibliotheques: dict[str, Any]) -> None:
    """Code pas encore sondé : sondes=None ignore le bloc absent (avertissement), True le refuse, False n'en lit aucun."""
    NonSonde = type("NonSonde", (Elem,), {"SONDES": ("probe", "inexistant")})

    with pytest.warns(UserWarning, match="inexistant"):
        m = NonSonde(bibliotheques["t0"])
    assert m.sondes_absentes == ("inexistant",) and tuple(m.sondes) == SONDES[:len(TABLES_SONDEES)]  # /PROBE/ seul
    with pytest.raises(mf.ErreurModele, match="inexistant"):
        NonSonde(bibliotheques["t0"], sondes=True)
    sans = Elem(bibliotheques["t0"], sondes=False)
    assert sans.sondes == {} and sans.colonnes_sortie == RESULTATS
    r = sans.calcul_aero_elementaire(_plan())
    assert not [c for c in r.columns if c.startswith("valid_tab_")]
    avec = Elem(bibliotheques["t0"]).calcul_aero_elementaire(_plan())
    assert r["cm"].tolist() == avec["cm"].tolist()  # les sorties ne dépendent pas des sondes


@avec_compilateur
def test_calcul_aero_elementaire_vide(modele: Any) -> None:
    sortie = modele.calcul_aero_elementaire(_plan().iloc[:0])
    assert len(sortie) == 0 and list(sortie.columns)[-len(RESULTATS + SONDES):] == [*RESULTATS, *SONDES]


# -- 2_SURCOUCHE/modele_aero.py : paramètres d'usage → sorties d'usage ----------------

STANDARD: dict[str, Any] = {"Mach": 0.9, "Altitude_m": 0.0, "alpha_deg": 8.0, "beta_deg": 3.0, "DL": 0.0, "DM": 5.0,
                            "DN": 0.0, "P_deg": 0.0, "Q_deg": 0.0, "R_deg": 0.0, "alpha_point": 0.0, "beta_point": 0.0,
                            "xcdg": -3.85, "ycdg": 0.004, "zcdg": -0.012, "iPropu": 1, "PP1": 0.0, "PP2": 0.0, "PP3": 0.0}


def test_forme_standard_de_la_surcouche() -> None:
    """La forme demandée, noms et ordre : 19 paramètres ; 6 statiques, 5 + 2 amortissements, 6 totaux, 6 efforts, iDomai."""
    assert list(ma.ModeleAero.PARAMETRES) == list(STANDARD) == [
        "Mach", "Altitude_m", "alpha_deg", "beta_deg", "DL", "DM", "DN", "P_deg", "Q_deg", "R_deg", "alpha_point",
        "beta_point", "xcdg", "ycdg", "zcdg", "iPropu", "PP1", "PP2", "PP3"]
    assert list(ma.ModeleAero.SORTIES) == [
        "CA", "CN", "CY", "Cl", "Cm", "Cn", "Clp", "CYr", "Cmq", "CNq", "Cnr", "Cmap", "Cnbp",
        "CA_tot", "CN_tot", "CY_tot", "Cl_tot", "Cm_tot", "Cn_tot", "Fx", "Fy", "Fz", "Mx", "My", "Mz", "iDomai"]
    assert ma.ModeleAero.SORTIES_NULLES == ("CYr", "CNq")  # absentes du Fortran


@avec_compilateur
def test_calcul_aero_colonnes(haut: Any) -> None:
    """Dans l'ordre : l'entrée telle quelle, tirage et i_disp, SORTIES, puis le Fortran préfixé elem_ — rien en double."""
    df = pd.DataFrame([{"cas": "A", **STANDARD}], index=["ligne"])
    for sondes in (True, False):
        m = ma.ModeleAero(haut.elementaire.bibliotheque, sondes=sondes, verbose=False)
        sortie = m.calcul_aero(df)
        elementaires = (*m.elementaire.colonnes_entree, *m.elementaire.colonnes_sortie)
        assert list(sortie.columns) == [*df.columns, "tirage", "i_disp", *ma.ModeleAero.SORTIES,
                                        *(f"elem_{c}" for c in elementaires)]
    assert list(sortie.index) == ["ligne"] and sortie.columns.is_unique
    pd.testing.assert_frame_equal(sortie[df.columns], df)


@avec_compilateur
def test_calcul_aero_conversions_et_renommage(modele: Any, haut: Any) -> None:
    """CDG du nez au culot (4,9 m), atmosphère, changement de signe : le même calcul que le point élémentaire."""
    ligne = haut.calcul_aero(pd.DataFrame([STANDARD])).iloc[0]
    assert (ligne["elem_xg"], ligne["elem_yg"], ligne["elem_zg"], ligne["elem_ipropu"]) == (1.05, 0.004, -0.012, 1)
    assert {k: ligne[f"elem_{k}"] for k in INIT} == INIT
    point = {**POINT, "vit": ligne["elem_vit"], "pdyn": ligne["elem_pdyn"]}
    attendu = modele.calcul_point(**INIT, **point)
    assert {n: ligne[f"elem_{n}"] for n in attendu} == attendu
    assert (ligne["CA"], ligne["CN"], ligne["CY"]) == (-attendu["cx"], -attendu["cz"], attendu["cy"])
    assert (ligne["Cl"], ligne["Cm"], ligne["Cn"]) == (attendu["cl"], attendu["cm"], attendu["cn"])  # statiques
    assert [ligne[e] for e in ("Clp", "Cmq", "Cnr", "Cmap", "Cnbp")] == [attendu[e] for e in ("clp", "cmq", "cnr", "cmap", "cnbp")]
    assert [ligne[e] for e in ("Fx", "Fy", "Fz", "Mx", "My", "Mz")] == [attendu[e] for e in EFFORTS]
    # un argument d'init donné en colonne prime sur le défaut
    assert haut.calcul_aero(pd.DataFrame([{**STANDARD, "lref": 0.4}])).iloc[0]["Cm"] != ligne["Cm"]


@avec_compilateur
def test_moments_transportes_au_cdg(haut: Any) -> None:
    """CDG déplacé de δ, axes FRD au nez : ΔCm, ΔCn, ΔCl du transport ; les forces ne bougent pas."""
    ref, dx, dy, dz = (haut.calcul_aero(pd.DataFrame([{**STANDARD, "ycdg": 0.0, "zcdg": 0.0, **d}])).iloc[0]
                       for d in ({}, {"xcdg": -3.75}, {"ycdg": 0.02}, {"zcdg": 0.02}))
    for bloc, attendu in ((dx, {"Cl": 0.0, "Cm": -0.5 * ref["CN"], "Cn": -0.5 * ref["CY"]}),  # 0,1 m / 0,2 m
                          (dy, {"Cl": 0.1 * ref["CN"], "Cm": 0.0, "Cn": -0.1 * ref["CA"]}),
                          (dz, {"Cl": 0.1 * ref["CY"], "Cm": 0.1 * ref["CA"], "Cn": 0.0})):
        for moment, ecart in attendu.items():
            assert bloc[moment] - ref[moment] == pytest.approx(ecart, abs=1e-12)
        assert [bloc[c] for c in ("CA", "CN", "CY")] == [ref[c] for c in ("CA", "CN", "CY")]


@avec_compilateur
def test_calcul_aero_refus(haut: Any) -> None:
    df = pd.DataFrame([STANDARD])
    with pytest.raises(mf.ErreurModele, match=r"xg.*calcul_aero_elementaire"):
        haut.calcul_aero(df.assign(xg=1.0))  # argument Fortran mêlé aux paramètres d'usage
    with pytest.raises(mf.ErreurModele, match=r"absent.*iPropu.*casse.*lu : ipropu"):
        haut.calcul_aero(df.rename(columns={"iPropu": "ipropu"}).drop(columns="PP1").assign(PP1=0.0))
    for colonne in ("CA", "iDomai", "elem_cx", "i_disp"):  # une sortie de calcul_aero donnée en entrée
        with pytest.raises(mf.ErreurModele, match=f"déjà présente.*{colonne}"):
            haut.calcul_aero(df.assign(**{colonne: 0.0}))
    with pytest.raises(mf.ErreurModele, match=r"ipropu = 0\.5"):
        haut.calcul_aero(df.assign(iPropu=0.5))
    with pytest.raises(mf.ErreurModele, match=r"Altitude_m hors"):
        haut.calcul_aero(df.assign(Altitude_m=-10.0))
    with pytest.warns(UserWarning, match="devant le nez"):
        haut.calcul_aero(df.assign(xcdg=3.85))
    hors = haut.calcul_aero(df.assign(Mach=3.0)).iloc[0]
    assert (hors["elem_ierr"], hors["iDomai"]) == (IERR_HORS_DOMAINE, 0)


def test_atmosphere_valeurs_de_reference() -> None:
    """Sol, tropopause (11 km), 20 et 32 km : les valeurs publiées de l'ISA 1976, par cfd-atm ; refus hors domaine."""
    atm = ma.atmosphere(pd.Series([0.0, 11000.0, 20000.0, 32000.0]))
    temperature = atm["son"] ** 2 / (1.4 * 287.05287)
    assert temperature.tolist() == pytest.approx([288.15, 216.65, 216.65, 228.65], rel=1e-7)
    # les tables de 1976 sont calculées avec R = 287,0531 (R*/M), cfd-atm prend 287,05287 : 1e-6
    # relatif sur R donne ~3e-6 sur p à 32 km (l'exposant g0·h/(R·T) y vaut ~5)
    assert (atm["rho"] * 287.05287 * temperature).tolist() == pytest.approx([101325.0, 22632.06, 5474.889, 868.0187], rel=5e-6)
    assert atm["rho"][0] == pytest.approx(1.225, rel=1e-4) and atm["son"][0] == pytest.approx(340.294, rel=1e-5)
    for mauvais in (-1.0, ma.H_TOP + 0.1, float("nan")):
        with pytest.raises(mf.ErreurModele, match="Altitude_m hors"):
            ma.atmosphere(pd.Series([0.0, mauvais]))


@avec_compilateur
def test_efforts_et_amortissement_du_fortran(haut: Any) -> None:
    """Efforts = q·S·C au CDG ; les vitesses angulaires entrent dans les moments, jamais dans Cl, Cm, Cn."""
    base = pd.DataFrame([{**STANDARD, "Altitude_m": 5000.0}])
    statique = haut.calcul_aero(base).iloc[0]
    atm = ma.atmosphere(pd.Series([5000.0]))
    v = 0.9 * atm["son"][0]
    assert statique["elem_vit"] == pytest.approx(v, rel=1e-15)
    assert statique["elem_pdyn"] == pytest.approx(0.5 * atm["rho"][0] * v**2, rel=1e-15)
    assert INIT["sref"] == pytest.approx(math.pi * 0.01)  # maître-couple d'un diamètre LREF = 0,2 m
    q_s = statique["elem_pdyn"] * INIT["sref"]
    for f, c in (("Fx", "elem_cx"), ("Fy", "CY"), ("Fz", "elem_cz")):
        assert statique[f] == pytest.approx(q_s * statique[c], rel=1e-14)
    for m, c in (("Mx", "Cl"), ("My", "Cm"), ("Mz", "Cn")):
        assert statique[m] == pytest.approx(q_s * 0.2 * statique[c], rel=1e-14)
        assert statique[f"{c}_tot"] == pytest.approx(statique[c], rel=1e-13)  # sans vitesse angulaire
    for c in ("CA", "CN", "CY"):
        assert statique[f"{c}_tot"] == pytest.approx(statique[c], rel=1e-14)
    vitesses = {"P_deg": 30.0, "Q_deg": -12.0, "R_deg": 7.0, "alpha_point": 5.0, "beta_point": -3.0}
    dyn = haut.calcul_aero(base.assign(**vitesses)).iloc[0]
    for c in ("CA", "CN", "CY", "Cl", "Cm", "Cn", "Fx", "Fy", "Fz"):  # statiques : inchangés
        assert dyn[c] == statique[c], c
    lire = haut.elementaire.lire
    k = {d: float(np.interp(0.9, lire("aertab.tmacha"), lire(f"aertab.t{d}"))) for d in AMORTISSEMENT}
    reduite = {n: math.radians(w) * 0.2 / (2.0 * v) for n, w in vitesses.items()}
    attendu = {"Cl": k["clp"] * reduite["P_deg"], "Cm": k["cmq"] * reduite["Q_deg"] + k["cmap"] * reduite["alpha_point"],
               "Cn": k["cnr"] * reduite["R_deg"] + k["cnbp"] * reduite["beta_point"]}
    for (c, ecart), m in zip(attendu.items(), ("Mx", "My", "Mz")):
        assert ecart != 0.0 and dyn[f"{c}_tot"] - dyn[c] == pytest.approx(ecart, rel=1e-9, abs=1e-15)
        assert dyn[m] == pytest.approx(q_s * 0.2 * (dyn[c] + ecart), rel=1e-13)  # les totaux


@avec_compilateur
def test_domaine_rendu_par_le_fortran(haut: Any) -> None:
    """iDomai : le régime de Mach, 0 hors validité ou hors grille ; DOMAINES ne fait que le nommer."""
    machs = [0.3, 0.79, 0.8, 1.19, 1.2, 2.0]
    df = pd.DataFrame([{**STANDARD, "iPropu": 0, "Mach": m, "alpha_deg": 2.0} for m in machs])
    sortie = haut.calcul_aero(df)
    assert sortie["iDomai"].tolist() == [1, 1, 2, 2, 3, 3]
    assert ma.ModeleAero.DOMAINES == {0: "hors domaine", 1: "subsonique", 2: "transsonique", 3: "supersonique"}
    hors = haut.calcul_aero(df.iloc[:1].assign(xcdg=-3.4, alpha_deg=0.0)).iloc[0]  # CDG hors validité, code nominal
    assert (hors["elem_ierr"], hors["iDomai"]) == (0, 0)
    grille = haut.calcul_aero(df.iloc[:1].assign(iPropu=1)).iloc[0]  # Mach 0.3 sous la grille propulsive : ierr 2
    assert (grille["elem_ierr"], grille["iDomai"]) == (2, 0)


@avec_compilateur
@pytest.mark.parametrize("parametre", [p for p, (_, bas, _, _) in ma.ModeleAero.PARAMETRES.items()
                                       if bas is not None and p not in ("Altitude_m", "DL", "iPropu", "Mach")])
def test_parametres_et_domaine_du_fortran_coherents(haut: Any, parametre: str) -> None:
    """min, max de PARAMETRES (affichage) = les bornes de validité du Fortran (IDOMF) : dedans aux bornes, dehors après."""
    _, bas, haute, _ = ma.ModeleAero.PARAMETRES[parametre]
    reference = {p: v for p, (v, *_) in ma.ModeleAero.PARAMETRES.items()}
    valeurs = [bas, haute, bas - 1e-6 * (haute - bas), haute + 1e-6 * (haute - bas)]
    sortie = haut.calcul_aero(pd.DataFrame([{**reference, parametre: v} for v in valeurs]))
    assert (sortie["iDomai"] > 0).tolist() == [True, True, False, False]


@avec_compilateur
def test_parametres_et_domaine_des_arguments_coherents(haut: Any) -> None:
    """Les bornes des PARAMETRES, converties, sont celles de 3_DONNEES/defauts_calcul.yaml."""
    reference = {p: v for p, (v, *_) in ma.ModeleAero.PARAMETRES.items()}
    for parametre, argument in (("xcdg", "xg"), ("ycdg", "yg"), ("zcdg", "zg"), ("alpha_point", "alphap"),
                                ("Mach", "mach"), ("alpha_deg", "alpha"), ("beta_deg", "beta"), ("DM", "dm"), ("DN", "dn"),
                                ("P_deg", "p"), ("Q_deg", "q"), ("R_deg", "r"), ("iPropu", "ipropu")):
        _, bas, haute, _ = ma.ModeleAero.PARAMETRES[parametre]
        converti = haut.vers_elementaire(pd.DataFrame([{**reference, parametre: v} for v in (bas, haute)]))[argument]
        assert sorted(converti) == pytest.approx(list(Elem.BORNES[argument])), parametre


@avec_compilateur
def test_calcul_aero_parametres_ignores(haut: Any) -> None:
    """DL, PP1 … PP3 : acceptés, sans effet, et une valeur non nulle le dit."""
    df = pd.DataFrame([STANDARD])
    reference = haut.calcul_aero(df)
    with pytest.warns(UserWarning, match=r"DL \(braquage en roulis.*n'est pas pris en compte"):
        avec = haut.calcul_aero(df.assign(DL=5.0, PP2=1.0))
    assert avec[list(ma.ModeleAero.SORTIES)].equals(reference[list(ma.ModeleAero.SORTIES)])


def test_surcouche_et_elementaire_restent_courtes() -> None:
    """Le retour utilisateur d'origine : une surcouche de 875 lignes, impossible à recopier sur la machine isolée."""
    assert len((ELEMENTAIRE / "modele_aero_elementaire.py").read_text(encoding="utf-8").splitlines()) <= 80
    texte = (SURCOUCHE / "modele_aero.py").read_text(encoding="utf-8")
    assert len(texte.splitlines()) <= 265  # 19 paramètres et 26 sorties, une ligne chacun
    for parti in ("amortissement.yaml", "lois_dispersion", "np.interp", "np.exp"):  # Fortran, paquet, cfd-atm
        assert parti not in texte, parti


# -- 3_DONNEES/defauts_calcul.yaml (FICHIER_CALCUL) ------------------------------------


def test_fichier_calcul_lu(tmp_path: Path) -> None:
    """Défaut, domaine, combinaisons, « non » : une ligne par argument ; min, max et combinaisons facultatifs."""
    f = tmp_path / "c.yaml"
    f.write_text("a: {defaut: 1.0, min: 0.0, max: 2.0, combinaisons: [0.0, 2.0]}\n"
                 "b: {defaut: 0, min: 0, max: 1, combinaisons: non}\nc: {defaut: 3.0}\n")
    Lue = type("Lue", (mf.ModeleF2py,), {"FICHIER_CALCUL": f})
    assert Lue.DEFAUTS_CALCUL == {"a": 1.0, "b": 0, "c": 3.0} and Lue.BORNES == {"a": (0.0, 2.0), "b": (0, 1)}
    assert Lue.COMBINAISONS == {"a": [0.0, 2.0]} and Lue.NON_COMBINES == ("b",)
    assert Lue.combinaisons(2) == {"a": [0.0, 2.0]} and Lue.combinaisons(None, {"b": 2})["b"] == [0, 1]


@pytest.mark.parametrize(("texte", "motif"), [
    ("a: 1.0\n", "écrire {defaut"),
    ("a: {min: 0.0, max: 1.0}\n", "écrire {defaut"),
    ("a: {defaut: 1.0, mini: 0.0}\n", "inconnue.*mini"),
    ("a: {defaut: 1.0, min: 0.0}\n", "min et max vont ensemble"),
    ("a: {defaut: oui}\n", "valeurs numériques"),
    ("a: {defaut: 1.0, combinaisons: []}\n", "une liste de valeurs, ou non"),
    ("a: {defaut: 1.0, combinaisons: 3}\n", "une liste de valeurs, ou non"),
    ("- a\n", "une ligne"),
    ("a: {defaut: 1.0\n", "illisible"),
])
def test_fichier_calcul_refus(tmp_path: Path, texte: str, motif: str) -> None:
    f = tmp_path / "c.yaml"
    f.write_text(texte)
    with pytest.raises(mf.ErreurModele, match=motif):
        type("Lue", (mf.ModeleF2py,), {"FICHIER_CALCUL": f})


def test_fichier_calcul_absent_ou_double(tmp_path: Path) -> None:
    with pytest.raises(mf.ErreurModele, match=r"introuvable.*generer_yaml_calcul"):
        type("Lue", (mf.ModeleF2py,), {"FICHIER_CALCUL": tmp_path / "rien.yaml"})
    with pytest.raises(mf.ErreurModele, match="une seule source"):
        type("Lue", (mf.ModeleF2py,), {"FICHIER_CALCUL": DONNEES / "defauts_calcul.yaml", "BORNES": {}})


@avec_compilateur
def test_csv_des_deux_classes(modele: Any, haut: Any, tmp_path: Path) -> None:
    """``csv=`` écrit le résultat rendu, relu à l'identique ; l'index nommé est gardé."""
    df = _plan().set_index("cas")
    brut = modele.calcul_aero_elementaire(df, csv=tmp_path / "A" / "brut.csv")  # dossier créé
    relu = _lire_csv(tmp_path / "A" / "brut.csv", index_col="cas")
    pd.testing.assert_frame_equal(relu, brut, check_dtype=False)
    std = pd.DataFrame([STANDARD] * 2).assign(alpha_deg=[0.0, 4.0], ycdg=0.0, zcdg=0.0)
    sortie = haut.calcul_aero(std, csv=tmp_path / "std.csv")
    relu = _lire_csv(tmp_path / "std.csv")
    assert list(relu.columns) == list(sortie.columns) and "cas" not in relu.columns
    assert relu["Cm"].tolist() == sortie["Cm"].tolist() and relu["elem_ierr"].tolist() == [0, 0]
    for c in ("elem_yg", "elem_zg"):
        assert relu[c].map(lambda v: math.copysign(1.0, v)).tolist() == [1.0, 1.0]


@avec_compilateur
def test_calcul_yaml(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """calcul_yaml.py sur l'exemple de la surcouche : 26 points, CSV ; sans biaicx, le défaut."""
    sortie = tmp_path / "pdv.csv"
    code = cy.main([str(SURCOUCHE / "exemple_pdv.yaml"), "--module", "aerolib_t0",
                    "--dossier", str(bibliotheques["dossier"]), "--sortie", str(sortie)])
    assert code == 0
    d = _lire_csv(sortie)
    assert len(d) == 26 and set(d["elem_ierr"]) == {IERR_NOMINAL}
    assert set(d["elem_biaicx"]) == {Elem.defauts_init()["biaicx"]}
    assert not [c for c in d.columns if "valid_tab_" in c]  # sondes: false
    f = tmp_path / "e.yaml"
    f.write_text("fonction: calcul_aero_elementaire\npdv: {mach: 1}\n")
    assert cy.main([str(f), "--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"])]) == 1


@avec_compilateur
def test_calcul_yaml_elementaire_sans_init(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """En arguments Fortran sans xref … biaicx : les défauts ; sondes: true les ajoute au CSV.

    Les deux exemples balaient les mêmes Mach et incidences : mêmes coefficients, au signe et au nom près.
    """
    sortie = tmp_path / "elem.csv"
    assert cy.main([str(ELEMENTAIRE / "exemple_pdv_elementaire.yaml"), "--module", "aerolib_t0",
                    "--dossier", str(bibliotheques["dossier"]), "--sortie", str(sortie)]) == 0
    d = _lire_csv(sortie)
    assert len(d) == 26 and set(d["ierr"]) == {0} and set(SONDES) <= set(d.columns)
    assert set(d["lref"]) == {Elem.defauts_init()["lref"]} and set(d["xref"]) == {Elem.defauts_init()["xref"]}
    standard = tmp_path / "standard.csv"
    assert cy.main([str(SURCOUCHE / "exemple_pdv.yaml"), "--module", "aerolib_t0",
                    "--dossier", str(bibliotheques["dossier"]), "--sortie", str(standard)]) == 0
    s = _lire_csv(standard)
    assert (s[[f"elem_{n}" for n in NOMS]].to_numpy() == d[list(NOMS)].to_numpy()).all()
    assert (s["CN"] == -d["cz"]).all() and (s["Cm"] == d["cm"]).all()


@avec_compilateur
def test_exemples_d_appel(tmp_path: Path) -> None:
    """Les exemples Python de 1_ELEMENTAIRE et 2_SURCOUCHE tournent dans une copie, module construit sur place."""
    copie = tmp_path / "PYTHON"
    shutil.copytree(PYTHON, copie, ignore=shutil.ignore_patterns("*.so", "SORTIE", "__pycache__"))
    shutil.copytree(PROJET / "SOURCES", tmp_path / "SOURCES")
    _construire(copie, "aerolib", "-O2", copie / "construire.sh")
    for script in ("1_ELEMENTAIRE/exemple_elementaire.py", "2_SURCOUCHE/exemple_calcul_aero.py"):
        res = subprocess.run([sys.executable, str(copie / script)], cwd=tmp_path, capture_output=True, text=True)
        assert res.returncode == 0 and res.stdout, res.stderr


# -- sondes et lecture des COMMON ----------------------------------------------


@avec_compilateur
def test_sondes_lues_avant_toute_transformation(modele: Any) -> None:
    """Les sondes valent la lecture brute : propulsion, gouvernes et transport viennent après."""
    r = modele.calcul_point(**INIT, **POINT)
    assert r["cx"] == pytest.approx(r["valid_tab_cx"] + r["valid_tab_dcxb"] + r["valid_tab_dcxp"], abs=1e-15)
    assert r["valid_tab_dcxb"] < 0.0 and r["valid_tab_dczr"] != 0.0
    assert r["valid_tab_dcmg"] != 0.0
    au_cdg_de_reference = modele.calcul_point(**INIT, **{**POINT, "xg": 1.2, "yg": 0.0, "zg": 0.0})
    assert au_cdg_de_reference["cm"] == pytest.approx(r["valid_tab_cm"] + r["valid_tab_dcmg"], abs=1e-15)


@avec_compilateur
def test_sonde_non_atteinte_vaut_nan(modele: Any) -> None:
    """DCXP n'est lue que propulsion allumée : sinon NaN, jamais la valeur de l'appel précédent."""
    assert not math.isnan(modele.calcul_point(**INIT, **POINT)["valid_tab_dcxp"])
    assert math.isnan(modele.calcul_point(**INIT, **{**POINT, "ipropu": 0})["valid_tab_dcxp"])
    refus = modele.calcul_point(**INIT, **{**POINT, "ipropu": 2})  # IERR 3 : retour avant toute lecture
    assert all(math.isnan(refus[s]) for s in SONDES)


@avec_compilateur
def test_lire_common(modele: Any, bibliotheques: dict[str, Any]) -> None:
    tcx = modele.lire("aertab.tcx")
    assert tcx.shape == (7, 7) and np.array_equal(tcx, bibliotheques["t0"].aertab.tcx)
    tcx[0, 0] = 99.0  # une copie : la table du code n'est pas touchée
    assert bibliotheques["t0"].aertab.tcx[0, 0] != 99.0
    assert modele.lire("AERTB5.TDCMG").shape == (6, 5, 5, 7, 5)
    with pytest.raises(mf.ErreurModele, match="aertab, aertb5, prbdsp, probe"):
        modele.lire("inconnu.x")
    with pytest.raises(mf.ErreurModele, match="tmach"):
        modele.lire("aertab.pas_la")


# -- test de lecture de table (VALIDATION/01_lecture_tables.py) ----------------

VALIDATION = PROJET / "VALIDATION"
LECTURE = VALIDATION / "01_LECTURE_TABLES" / "01_lecture_tables.py"
#: 15 tables, une déclaration chacune — DCXB, tabulée en |beta|, comprise (absolus=("beta",)).
TABLES_DECLAREES = {"CX", "CZ", "CM", "CY", "CL", "CN", "DCXP", "DCZR", "DCXB", "DCMG",
                    "CLP", "CMQ", "CMAP", "CNR", "CNBP"}


def _lecture(bibliotheques: dict[str, Any], sortie: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LECTURE), "--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"]),
         "--sortie", str(sortie), *options],
        capture_output=True, text=True, env={**os.environ, "COLUMNS": "100", "MPLBACKEND": "Agg"},
    )


@avec_compilateur
def test_lecture_tables_conforme(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    res = _lecture(bibliotheques, tmp_path / "L", "--sans-figures")
    assert res.returncode == 0, res.stdout + res.stderr
    resume = json.loads((tmp_path / "L" / "resume.json").read_text())
    tables = {t["nom"]: t for t in resume["tables"]}
    assert set(tables) == TABLES_DECLAREES
    assert all(t["conforme"] for t in tables.values())
    assert all(t["tolerees"] == 0 for n, t in tables.items() if n != "DCMG")  # aux nœuds, bit pour bit hors 5D
    assert tables["DCMG"]["noeuds"] == 5250 and tables["DCMG"]["inversion"]  # 6 × 5 × 5 × 7 × 5
    # DCXB, lue au-dessus de Mach 0.8, jouée en ±beta : 4 Mach × (7 |beta| + 6 miroirs, |beta| = 0 n'en a pas)
    # jugés ; les 3 Mach du dessous × 13 hors condition.
    dcxb = tables["DCXB"]
    assert dcxb["conditions"] == "mach > 0.8" and dcxb["hors_condition"] == 39 and dcxb["appels"] == 52
    assert dcxb["miroirs"] == {"+": {"echecs": 0, "appels": 28}, "\u2212beta": {"echecs": 0, "appels": 24}}
    resultats = pd.read_csv(tmp_path / "L" / "RESULTATS" / "CX.csv")
    assert {"valeur_TAB", "valeur_CODE", "ecart", "conforme"} <= set(resultats.columns)
    assert (tmp_path / "L" / "TABLES" / "DCMG.csv").exists()


@avec_compilateur
def test_lecture_tables_combinaisons(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    res = _lecture(bibliotheques, tmp_path / "C", "--combinaisons", "--sans-figures")
    assert res.returncode == 0, res.stdout + res.stderr
    tables = {t["nom"]: t for t in json.loads((tmp_path / "C" / "resume.json").read_text())["tables"]}
    assert tables["CX"]["combinaisons"] > 1 and "alpha" in tables["CX"]["combinaisons_ignorees"]
    assert "ipropu" in tables["DCXP"]["combinaisons_ignorees"]  # fixée



# -- BORNES et COMBINAISONS de la classe : --combinaisons [N] [VAR=N] -----------------


def test_discretiser() -> None:
    """N valeurs régulières bornes comprises ; entières arrondies sans doublon ; 1 = milieu."""
    assert mf.discretiser((-5.0, 5.0), 3) == [-5.0, 0.0, 5.0]
    assert mf.discretiser((1.0, 1.4), 3) == [1.0, 1.2, 1.4]  # pas 1.2000000000000002
    assert mf.discretiser((-0.05, 0.05), 3) == [-0.05, 0.0, 0.05]
    assert math.copysign(1.0, mf.discretiser((-1.0, 1.0), 3)[1]) == 1.0  # pas de −0
    assert mf.discretiser((0, 1), 3) == [0, 1] and all(type(v) is int for v in mf.discretiser((0, 4), 5))
    assert mf.discretiser((-20.0, 20.0), 1) == [0.0] and mf.discretiser((2.0, 2.0), 4) == [2.0]
    for bornes, n in (((1.0, 0.0), 2), ((0.0, math.inf), 2), ((0.0,), 2), ((0.0, 1.0), 0), ((0.0, 1.0), 2.5)):
        with pytest.raises(mf.ErreurModele):
            mf.discretiser(bornes, n)  # type: ignore[arg-type]


def test_combinaisons_de_la_classe() -> None:
    """Sans nombre : COMBINAISONS ; N : chaque argument de BORNES ; VAR=N : celui-là ; VAR=0 : retiré."""
    M = Elem
    assert M.combinaisons() == M.combinaisons_depuis([]) == {k: list(v) for k, v in M.COMBINAISONS.items()}
    assert M.combinaisons() is not M.COMBINAISONS  # une copie : la classe reste la source
    trois = M.combinaisons_depuis(["3"])
    # p … pdyn n'entrent dans aucune table : « combinaisons: non » les laisse à leur défaut
    assert M.NON_COMBINES == ("p", "q", "r", "alphap", "betap", "vit", "pdyn")
    assert list(trois) == [a for a in M.BORNES if a not in M.NON_COMBINES]
    assert M.combinaisons_depuis(["q=3"])["q"] == [-360.0, 0.0, 360.0]  # demandé nommément : discrétisé
    assert trois["alpha"] == [-20.0, 0.0, 20.0] and trois["ipropu"] == [0, 1] and trois["xg"] == [1.0, 1.2, 1.4]
    mixte = M.combinaisons_depuis(["alpha=5", "dm=0", "yg=3"])
    assert mixte["alpha"] == [-20.0, -10.0, 0.0, 10.0, 20.0] and "dm" not in mixte
    assert mixte["beta"] == M.COMBINAISONS["beta"] and mixte["yg"] == [-0.05, 0.0, 0.05]
    assert "mach" not in M.combinaisons_depuis(["2", "mach=0"])
    for specs, motif in ((["x"], "VARIABLE=N"), (["alpha=deux"], "VARIABLE=N"), (["0"], "N ≥ 1"),
                         (["alpha=-1"], "N ≥ 1"), (["2", "3"], "deux nombres"), (["lref=3"], "pas de BORNES")):
        with pytest.raises(mf.ErreurModele, match=motif):
            M.combinaisons_depuis(specs)


@avec_compilateur
def test_domaine_verifie_a_la_construction(bibliotheques: dict[str, Any]) -> None:
    """BORNES et COMBINAISONS sont vérifiées contre les arguments du module et les défauts."""
    module = bibliotheques["t0"]
    Elem(module)  # la classe livrée passe
    B, C = Elem.BORNES, Elem.COMBINAISONS
    cas = [
        ({"BORNES": {**B, "alfa": (0.0, 1.0)}}, "alfa n'est pas un argument"),
        ({"COMBINAISONS": {**C, "alfa": [0.0]}}, "alfa n'est pas un argument"),
        ({"BORNES": {**B, "alpha": (5.0, -5.0)}}, "min ≤ max"),
        ({"BORNES": {**B, "ipropu": (0.0, 1.0)}}, "bornes à écrire en entiers"),
        ({"BORNES": {**B, "mach": (1.0, 2.0)}}, "défaut mach = 0.8 hors de BORNES"),
        ({"COMBINAISONS": {**C, "alpha": [-30.0, 0.0]}}, r"\[-30.0\] hors de BORNES"),
        ({"COMBINAISONS": {**C, "ipropu": [0, 0.5]}}, "pour un argument entier"),
        ({"COMBINAISONS": {**C, "dm": []}}, "aucune valeur"),
    ]
    for attributs, motif in cas:
        with pytest.raises(mf.ErreurModele, match=motif):
            type("Fausse", (Elem,), attributs)(module)


@avec_compilateur
def test_lecture_tables_combinaisons_par_les_bornes(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """--combinaisons 3 : toutes les entrées bornées en 3 valeurs, produit complet — 984 069 appels jugés, conforme."""
    res = _lecture(bibliotheques, tmp_path / "C3", "--combinaisons", "3", "--sans-figures")
    assert res.returncode == 0, res.stdout + res.stderr
    resume = json.loads((tmp_path / "C3" / "resume.json").read_text())
    tables = {t["nom"]: t for t in resume["tables"]}
    assert all(t["conforme"] for t in tables.values())
    # CX : mach, alpha pilotés ; beta, xg, yg, zg, dm, dn en 3 et ipropu en 2 → 3⁶ × 2
    assert tables["CX"]["combinaisons"] == 3 ** 6 * 2 and tables["CX"]["combinaisons_ignorees"] == ["mach", "alpha"]
    assert tables["DCXP"]["combinaisons"] == 3 ** 7  # ipropu fixée
    assert tables["DCMG"]["combinaisons"] == 3 ** 3 * 2  # alpha, beta, dm, dn pilotés par la 5D
    assert sum(t["appels"] for t in tables.values()) == 984_069  # appels jugés : DCXB hors condition exclus
    assert resume["combinaisons"]["alpha"] == [-20.0, 0.0, 20.0] and resume["combinaisons"]["ipropu"] == [0, 1]
    assert "combinaisons_3" in (tmp_path / "C3" / "lecture_tables.log").read_text()


@pytest.mark.parametrize("copie", ["VALIDATION", "VALIDATION_PRODUCTION"])
@pytest.mark.parametrize("script", ["01_LECTURE_TABLES/01_lecture_tables.py", "02_BORNES_TABLES/02_bornes_tables.py",
                                    "03_INTERPOLATION_TABLES/03_interpolation_tables.py"])
def test_combinaisons_erreur_d_appel(copie: str, script: str, tmp_path: Path) -> None:
    """Une discrétisation mal écrite : erreur d'appel (1), jamais « non conforme » (2), avant tout
    chargement du module — d'où un dossier qui n'existe pas."""
    for spec in ("alpha=x", "lref=3"):
        res = subprocess.run([sys.executable, str(PROJET / copie / script), "--combinaisons", spec,
                              "--dossier", "/nulle/part", "--sortie", str(tmp_path / "E")],
                             capture_output=True, text=True)
        assert res.returncode == 1 and spec.split("=")[0] in res.stderr, res.stderr
    assert not (tmp_path / "E").exists()


@avec_compilateur
@pytest.mark.parametrize(("script", "appels"), [("02_BORNES_TABLES/02_bornes_tables.py", 41_229),
                                                ("03_INTERPOLATION_TABLES/03_interpolation_tables.py", 426_723)])
def test_bornes_interpolation_combinaisons(bibliotheques: dict[str, Any], tmp_path: Path, script: str, appels: int) -> None:
    """--combinaisons sur 02 et 03 : les COMBINAISONS de la classe, conforme ; scénario et dossier suivent."""
    res = subprocess.run([sys.executable, str(VALIDATION / script), "--module", "aerolib_t0",
                          "--dossier", str(bibliotheques["dossier"]), "--combinaisons", "--sans-figures",
                          "--sortie", str(tmp_path / "C")], capture_output=True, text=True,
                         env={**os.environ, "COLUMNS": "100", "MPLBACKEND": "Agg"})
    assert res.returncode == 0, res.stdout + res.stderr
    resume = json.loads((tmp_path / "C" / "resume.json").read_text())
    assert resume["appels"] == appels and resume["combinaisons"] == {k: list(v) for k, v in Elem.COMBINAISONS.items()}
    tables = {t["nom"]: t for t in resume["tables"]}
    assert tables["CX"]["combinaisons"] == 37 and tables["CX"]["combinaisons_ignorees"] == ["alpha"]
    assert "ipropu" in tables["DCXP"]["combinaisons_ignorees"]  # fixée
    assert resume["metadonnees"]["scénario"] == "combinaisons" and "Combinaisons" in res.stdout
    assert {"combinaison"} <= set(pd.read_csv(tmp_path / "C" / "RESULTATS" / "CX.csv", nrows=1).columns)


def _lecture_copie_options(copie: Path, sortie: Path, *options: str,
                           script: str = "01_LECTURE_TABLES/01_lecture_tables.py") -> tuple[int, dict[str, Any]]:
    res = subprocess.run([sys.executable, str(copie / "VALIDATION" / script),
                          "--sortie", str(sortie), "--sans-figures", *options], capture_output=True, text=True,
                         env={**os.environ, "MPLBACKEND": "Agg"})
    assert res.returncode in (0, 2), res.stdout + res.stderr
    return res.returncode, {t["nom"]: t for t in json.loads((sortie / "resume.json").read_text())["tables"]}


@avec_compilateur
def test_combinaisons_par_les_bornes_revelent_une_faute(tmp_path: Path) -> None:
    """Sonde de CN posée après l'effet du braquage en lacet : invisible aux défauts
    (dn = 0) et aux COMBINAISONS de la classe (sans dn) ; dn=3 la trouve et l'attribue à dn,
    dans les trois tests de table."""
    copie = _construire_fautif(tmp_path, "dn", "      VALID_TAB_CN = CN\n", "      VALID_TAB_CN = CN + 0.1D0*DN\n")
    code, _ = _lecture_copie_options(copie, tmp_path / "N")
    assert code == 0
    code, _ = _lecture_copie_options(copie, tmp_path / "C", "--combinaisons")
    assert code == 0
    code, tables = _lecture_copie_options(copie, tmp_path / "D", "--combinaisons", "dn=3")
    assert code == 2 and [n for n, t in tables.items() if not t["conforme"]] == ["CN"]
    assert list(tables["CN"]["dependances"]) == ["dn"]
    # la même sonde, hors bornes et entre les nœuds : 02 et 03 la trouvent aussi, et l'attribuent
    for script in ("02_BORNES_TABLES/02_bornes_tables.py", "03_INTERPOLATION_TABLES/03_interpolation_tables.py"):
        code, _ = _lecture_copie_options(copie, tmp_path / f"{script[:2]}N", script=script)
        assert code == 0, script
        code, tables = _lecture_copie_options(copie, tmp_path / f"{script[:2]}D", "--combinaisons", "dn=3", script=script)
        assert code == 2 and [n for n, t in tables.items() if not t["conforme"]] == ["CN"], script
        # dn=3 s'ajoute aux COMBINAISONS de la classe : alpha 3 × xg 2 × ipropu 2 × dm 3 × dn 3, + les défauts
        # (xg = 1.2 hors de {1.0, 1.4}) ; CN pilote mach et beta
        assert list(tables["CN"]["dependances"]) == ["dn"] and tables["CN"]["combinaisons"] == 109, script


@avec_compilateur
def test_lecture_tables_defaut_detecte(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    res = _lecture(bibliotheques, tmp_path / "D")
    assert res.returncode == 0
    res = _lecture(bibliotheques, tmp_path / "D", "--defaut")
    assert res.returncode == 2, res.stdout + res.stderr
    tables = {t["nom"]: t for t in json.loads((tmp_path / "D" / "resume.json").read_text())["tables"]}
    assert tables["CM"]["echecs"] == 1 and all(t["conforme"] for n, t in tables.items() if n != "CM")
    assert sorted(p.name for p in (tmp_path / "D" / "FIGURES").iterdir()) == [
        "synthese_tables_01.svg", "synthese_tables_02.svg", "synthese_tables_03.svg"]  # SVG seul


# -- VALIDATION/RUN_VALIDATION.sh et le récapitulatif ---------------------------


def _recap(sortie: Path, *tests: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(VALIDATION / "recapituler.py"), str(sortie), *tests],
                          capture_output=True, text=True)


def _resume(dossier: Path, conforme: bool, echecs: int = 0) -> None:
    dossier.mkdir(parents=True)
    tables = [{"nom": "CX", "appels": 49, "echecs": echecs, "conforme": conforme},
              {"nom": "CY", "appels": 51, "echecs": 0, "conforme": True}]
    (dossier / "resume.json").write_text(json.dumps({"conforme": conforme, "verdict": "…", "tables": tables}))


def test_recapitulatif(tmp_path: Path) -> None:
    _resume(tmp_path / "01_OK", True)
    res = _recap(tmp_path, "01_OK:0")
    assert res.returncode == 0 and "TOUT EST À 100 %" in res.stdout and "2/2 tables, 100 appels" in res.stdout
    assert (tmp_path / "RECAP.txt").read_text() == res.stdout

    _resume(tmp_path / "02_KO", False, echecs=1)
    res = _recap(tmp_path, "01_OK:0", "02_KO:2", "03_PLANTE:1")
    assert res.returncode == 1 and "1/3 tests conformes — À REPRENDRE" in res.stdout
    assert "99.0 %" in res.stdout and "✗ CX : 1/49 en échec" in res.stdout  # 99/100, jamais arrondi à 100
    assert "03_PLANTE                ERREUR" in res.stdout
    assert f"voir {tmp_path.name}/03_PLANTE.txt" in res.stdout  # relatif au parent du dossier du récapitulatif

    # NOM:CODE:DOSSIER — les pièces ailleurs (dans le répertoire du test) ; la sortie terminal à côté
    _resume(tmp_path / "04_LOIN" / "SORTIE" / "RUN_VALIDATION", True)
    res = _recap(tmp_path, f"04_LOIN:0:{tmp_path / '04_LOIN' / 'SORTIE' / 'RUN_VALIDATION'}",
                 f"05_PLANTE:1:{tmp_path / '05_PLANTE' / 'SORTIE' / 'RUN_VALIDATION'}")
    assert "04_LOIN                  CONFORME" in res.stdout
    assert f"voir {tmp_path.name}/05_PLANTE/SORTIE/RUN_VALIDATION.txt" in res.stdout

    # test des formules : des contrôles plutôt que des tables
    (tmp_path / "06_FORMULES").mkdir()
    controles = [{"nom": "CX", "points": 100, "echecs": 3, "conforme": False},
                 {"nom": "latérale · cy", "points": 100, "echecs": 0, "conforme": True}]
    (tmp_path / "06_FORMULES" / "resume.json").write_text(
        json.dumps({"conforme": False, "points": 100, "controles": controles}))
    res = _recap(tmp_path, "06_FORMULES:2")
    assert "1/2 contrôles, 100 points" in res.stdout and "98.5 %" in res.stdout and "✗ CX : 3/100 en échec" in res.stdout


def _verifier_run_validation(stdout: str, copie: Path) -> None:
    """Verdicts, appels (--combinaisons sur les trois tests de table) et emplacement des pièces."""
    assert "6/6 tests conformes — TOUT EST À 100 %" in stdout and "15/15 tables, 43975 appels" in stdout
    assert "02_BORNES_TABLES         CONFORME      15/15 tables, 41229 appels" in stdout
    assert "03_INTERPOLATION_TABLES  CONFORME      15/15 tables, 426723 appels" in stdout
    assert "04_FORMULES              CONFORME      50/50 contrôles, 2000 points" in stdout
    assert "05_DISPERSION            CONFORME      6/6 contrôles, 2000 points" in stdout
    assert "06_INTEGRATION           CONFORME      19/19 sorties, 1208 lignes" in stdout
    assert "— 01_LECTURE_TABLES/SORTIE/RUN_VALIDATION.txt" in stdout
    assert sorted(p.name for p in (copie / "SORTIE").iterdir()) == ["RECAP.txt"]  # ici : le récapitulatif seul
    for rep in ("01_LECTURE_TABLES", "02_BORNES_TABLES", "03_INTERPOLATION_TABLES", "04_FORMULES", "05_DISPERSION",
                "06_INTEGRATION"):
        # chaque test lancé dans son répertoire : ses pièces et sa sortie terminal y sont
        assert (copie / rep / "SORTIE" / "RUN_VALIDATION" / "resume.json").exists(), rep
        assert "Verdict" in (copie / rep / "SORTIE" / "RUN_VALIDATION.txt").read_text(), rep


@avec_compilateur
def test_run_validation(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """Le script bash lance chaque test, transmet ses options et récapitule ; sortie dans une copie."""
    copie = tmp_path / "VALIDATION"
    shutil.copytree(VALIDATION, copie, ignore=shutil.ignore_patterns("SORTIE", "__pycache__"))
    (tmp_path / "PYTHON").symlink_to(PYTHON)  # ../../PYTHON depuis le script de test
    res = subprocess.run(
        ["bash", str(copie / "RUN_VALIDATION.sh"), "--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"]),
         "--sans-figures"],
        capture_output=True, text=True, env={**os.environ, "CFD_VALIDATION_PYTHON": sys.executable},
    )
    assert res.returncode == 0, res.stdout + res.stderr
    _verifier_run_validation(res.stdout, copie)


# -- VALIDATION_PRODUCTION/ : la même validation, sans option de falsification ---

PRODUCTION = PROJET / "VALIDATION_PRODUCTION"
SCRIPTS = ("01_LECTURE_TABLES/01_lecture_tables.py", "02_BORNES_TABLES/02_bornes_tables.py",
           "03_INTERPOLATION_TABLES/03_interpolation_tables.py", "04_FORMULES/04_formules.py",
           "05_DISPERSION/05_dispersion.py", "06_INTEGRATION/06_integration.py")
#: Ce qui sert à fausser un test dans la démonstration ; rien de tout cela en production.
FALSIFICATION = ("--defaut", "cm_faussee", "consigne_cx_alpha", "cm_en_palier", "args.defaut", "defaut=",
                 "propulsion_doublee")


def _charger_script(chemin: Path, nom: str) -> ModuleType:
    """Un script de test, avec **son** tables_modele : démonstration et production en ont chacune un."""
    spec = importlib.util.spec_from_file_location(nom, chemin)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    communs = ("tables_modele", "formules_modele", "dispersion_modele")  # importés par les scripts, propres à chaque copie
    deja = {n: sys.modules.pop(n) for n in communs if n in sys.modules}
    chemins = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        for n in communs:
            sys.modules.pop(n, None)
        sys.modules.update(deja)
        sys.path[:] = chemins
    return module


def _charger_tables(dossier: Path, nom: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(nom, dossier / "tables_modele.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_production_sans_falsification() -> None:
    """Aucun fichier de production ne sait fausser un test ; le reste suit la démonstration."""
    for fichier in [*SCRIPTS, "tables_modele.py", "formules_modele.py", "RUN_VALIDATION.sh"]:
        texte = (PRODUCTION / fichier).read_text(encoding="utf-8")
        code = "\n".join(ligne for ligne in texte.splitlines() if not ligne.lstrip().startswith("#"))
        trouves = [m for m in FALSIFICATION if m in code.split('"""', 2)[-1]]  # hors docstring de tête
        assert not trouves, f"{fichier} : {trouves}"
    assert (PRODUCTION / "recapituler.py").read_bytes() == (VALIDATION / "recapituler.py").read_bytes()
    for commun in ("formules_modele.py", "dispersion_modele.py"):
        assert (PRODUCTION / commun).read_bytes() == (VALIDATION / commun).read_bytes(), commun
    references = sorted(p.name for p in (VALIDATION / "06_INTEGRATION" / "REFERENCE").glob("*.csv"))
    assert references and references == sorted(p.name for p in (PRODUCTION / "06_INTEGRATION" / "REFERENCE").glob("*.csv"))
    for nom in references:
        assert (PRODUCTION / "06_INTEGRATION" / "REFERENCE" / nom).read_bytes() == \
               (VALIDATION / "06_INTEGRATION" / "REFERENCE" / nom).read_bytes()
    assert not (PRODUCTION / "06_INTEGRATION" / "generer_reference.py").exists()
    demo4, prod4 = (_charger_script(d / "06_INTEGRATION" / "06_integration.py", f"int_{d.name}") for d in (VALIDATION, PRODUCTION))
    for nom in ("CAMPAGNE", "ALIAS", "PROPULSION", "RTOL", "ATOL", "JUSTIFICATION", "TOLERANCES", "FORMATS"):
        assert getattr(prod4, nom) == getattr(demo4, nom), nom
    demo = (VALIDATION / "RUN_VALIDATION.sh").read_text(encoding="utf-8").splitlines()
    prod = (PRODUCTION / "RUN_VALIDATION.sh").read_text(encoding="utf-8").splitlines()
    assert [ligne for ligne in prod if not ligne.startswith("#")] == [ligne for ligne in demo if not ligne.startswith("#")]
    for nom in ("DEFAUTS", "LIBELLES", "MACH_ALPHA", "MACH_BETA"):
        assert getattr(_charger_tables(PRODUCTION, "tables_prod"), nom) == getattr(_charger_tables(VALIDATION, "tables_demo"), nom)


@pytest.mark.parametrize("script", SCRIPTS)
def test_production_refuse_defaut(script: str) -> None:
    """``--defaut`` en production : erreur d'appel (1), jamais « non conforme » (2) ; avant tout chargement du module."""
    res = subprocess.run([sys.executable, str(PRODUCTION / script), "--defaut", "--dossier", "/nulle/part"],
                         capture_output=True, text=True)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "--defaut" in res.stderr


@avec_compilateur
def test_production_memes_tables(bibliotheques: dict[str, Any]) -> None:
    """Les deux déclarations, sans falsification, donnent les mêmes tables au bit près."""
    modele = Elem("aerolib_t0", dossier=bibliotheques["dossier"])
    demo = _charger_tables(VALIDATION, "tables_demo").declarer_tables(modele)
    prod = _charger_tables(PRODUCTION, "tables_prod").declarer_tables(modele)
    assert [t.nom for t in prod] == [t.nom for t in demo]
    for d, p in zip(demo, prod):
        np.testing.assert_array_equal(p.valeurs, d.valeurs)
        assert list(p.axes) == list(d.axes)
        for axe in d.axes:
            np.testing.assert_array_equal(p.axes[axe], d.axes[axe])
        assert (p.sonde, dict(p.fixes), p.bornes, p.rtol, p.atol, p.justification, p.description, p.absolus) == \
               (d.sonde, dict(d.fixes), d.bornes, d.rtol, d.atol, d.justification, d.description, d.absolus)
        assert (p.vers_entrees is None) == (d.vers_entrees is None)
        if d.vers_entrees is not None and p.vers_entrees is not None:
            df = pd.DataFrame({"alphat": [0.0, 10.0, 20.0], "phia": [-90.0, 45.0, 180.0],
                               "alpha_rad": [-0.35, 0.0, 0.17]})
            for k, v in d.vers_entrees(df).items():
                np.testing.assert_array_equal(p.vers_entrees(df)[k], v)


@avec_compilateur
def test_run_validation_production(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """La copie de production donne les mêmes verdicts et les mêmes nombres d'appels que la démonstration."""
    copie = tmp_path / "VALIDATION_PRODUCTION"
    shutil.copytree(PRODUCTION, copie, ignore=shutil.ignore_patterns("SORTIE", "__pycache__"))
    (tmp_path / "PYTHON").symlink_to(PYTHON)
    res = subprocess.run(
        ["bash", str(copie / "RUN_VALIDATION.sh"), "--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"]),
         "--sans-figures"],
        capture_output=True, text=True, env={**os.environ, "CFD_VALIDATION_PYTHON": sys.executable},
    )
    assert res.returncode == 0, res.stdout + res.stderr
    _verifier_run_validation(res.stdout, copie)


# -- VALIDATION/06_INTEGRATION : CSV d'un autre environnement ---------------------

INTEGRATION = VALIDATION / "06_INTEGRATION"


def test_integration_helper_noms() -> None:
    """Les en-têtes des deux outils d'export ramenés aux noms du modèle ; refus explicites."""
    mod = _charger_script(INTEGRATION / "06_integration.py", "int_demo")
    assert [mod.nom_type(c) for c in ("Alpha (deg)", "ALPHA [deg]", "DELTA_M [deg]", "Biais CX", "Lref (m)", "IERR")] == \
           ["alpha", "alpha", "dm", "biaicx", "lref", "ierr"]
    entrees, sorties = [*INIT, *POINT], list(RESULTATS)  # ceux de calcul_aero_elementaire (test suivant)
    for fichier in sorted((INTEGRATION / "REFERENCE").glob("*.csv")):
        df = mod.normaliser_colonnes(pd.read_csv(fichier), [*entrees, *sorties])
        assert set(df.columns) == {*entrees, *sorties}, fichier.name
        assert df["ipropu"].dtype == "int64" and set(df["ipropu"]) <= {0, 1}
    lues = mod.lire_reference(INTEGRATION / "REFERENCE", entrees, sorties)
    assert list(lues.columns) == [mod.CAMPAGNE, *entrees, *sorties] and len(lues) == 1208
    assert set(lues.attrs["fichiers"]) == {p.name for p in (INTEGRATION / "REFERENCE").glob("*.csv")}
    with pytest.raises(mod.ErreurLecture, match="« Temperature » → temperature"):
        mod.normaliser_colonnes(pd.DataFrame({"Mach": [0.5], "Temperature": [288.0]}), entrees)
    with pytest.raises(mod.ErreurLecture, match="plusieurs en-têtes donnent alpha"):
        mod.normaliser_colonnes(pd.DataFrame({"Alpha (deg)": [0.0], "ALPHA [deg]": [0.0]}), entrees)
    base = {c: [0.0] for c in [*entrees, *sorties]}
    with pytest.raises(mod.ErreurLecture, match="propulsion : valeurs"):
        mod.normaliser_colonnes(pd.DataFrame({**base, "ipropu": ["PEUT-ETRE"]}), [*entrees, *sorties])


def _integration(bibliotheques: dict[str, Any], sortie: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(INTEGRATION / "06_integration.py"), "--module", "aerolib_t0",
         "--dossier", str(bibliotheques["dossier"]), "--sortie", str(sortie), "--sans-figures", *options],
        capture_output=True, text=True, env={**os.environ, "COLUMNS": "100", "MPLBACKEND": "Agg"},
    )


@avec_compilateur
def test_integration_conforme_et_defaut(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """Les CSV -O3 -ffast-math passent dans la tolérance ; la régression simulée est attribuée à dm."""
    res = _integration(bibliotheques, tmp_path / "ok")
    assert res.returncode == 0, res.stdout + res.stderr
    resume = json.loads((tmp_path / "ok" / "resume.json").read_text())
    assert resume["structure"]["lignes_reference"] == 1208 and resume["structure"]["appariees"] == 1208
    assert {b["nom"]: b["hors_tolerance"] for b in resume["sorties"]} == dict.fromkeys(RESULTATS, 0)
    assert "campagne_C_gouvernes.csv" in json.dumps(resume["metadonnees"])
    res = _integration(bibliotheques, tmp_path / "ko", "--defaut")
    assert res.returncode == 2, res.stdout + res.stderr
    resume = json.loads((tmp_path / "ko" / "resume.json").read_text())
    cm = next(b for b in resume["sorties"] if b["nom"] == "cm")
    assert cm["hors_tolerance"] == 162  # 2 braquages × 81 lignes de la campagne C
    v = {a["entree"]: a["v_cramer"] for a in resume["attribution"]}
    assert v["dm"] == pytest.approx(1.0) and max(v.values(), key=lambda x: x or 0.0) == v["dm"]


@avec_compilateur
def test_integration_colonnes_du_modele(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """Colonnes = arguments de calcul_aero_elementaire ; init impérative ; inconnue refusée — erreur (1)."""
    mod = _charger_script(INTEGRATION / "06_integration.py", "int_colonnes")
    modele = mod.ModeleAeroElementaire("aerolib_t0", dossier=bibliotheques["dossier"], sondes=True)
    entrees, sorties = mod.colonnes_modele(modele)
    assert entrees == [*INIT, *POINT] and sorties == list(RESULTATS)  # les sondes n'en sont pas

    def lancer(dossier: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(INTEGRATION / "06_integration.py"), "--reference", str(dossier),
                               "--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"]),
                               "--sortie", str(tmp_path / "SORTIE"), "--sans-figures"], capture_output=True, text=True)

    source = INTEGRATION / "REFERENCE" / "campagne_A_incidence.csv"
    for cas, transformer, attendu in (
        ("inconnue", lambda df: df.assign(Temperature=288.0), "Temperature"),
        ("sans_biais", lambda df: df.drop(columns="Biais CX"), "colonne(s) absente(s) : biaicx"),
        ("lref_vide", lambda df: df.assign(**{"Lref (m)": [None] + [0.2] * (len(df) - 1)}), "case(s) vide(s) en entrée : lref"),
    ):
        (tmp_path / cas).mkdir()
        transformer(pd.read_csv(source)).to_csv(tmp_path / cas / source.name, index=False)
        res = lancer(tmp_path / cas)
        assert res.returncode == 1 and attendu in res.stderr, (cas, res.stderr)


def test_construire_refuse_non_ascii_ou_dossier_vide(tmp_path: Path) -> None:
    """Les refus de construire.sh, avant tout appel à f2py (sans compilateur)."""
    copie = tmp_path / "MODELE"
    shutil.copytree(PROJET, copie, ignore=shutil.ignore_patterns("*.so", "SORTIE", "__pycache__"))
    script = copie / "PYTHON" / "construire.sh"
    env = {**os.environ, "CFD_VALIDATION_PYTHON": sys.executable}
    lancer = lambda: subprocess.run(["bash", str(script), "x", str(tmp_path)], capture_output=True, text=True, env=env)  # noqa: E731
    include = copie / "SOURCES" / "aero_dim.inc"  # un INCLUDE est vérifié comme une source
    include.write_text(include.read_text() + "C     é\n", encoding="utf-8")
    res = lancer()
    assert res.returncode == 1 and "non ASCII" in res.stderr and "aero_dim.inc" in res.stdout + res.stderr
    for f in (copie / "SOURCES").glob("*.f"):
        f.unlink()
    res = lancer()
    assert res.returncode == 1 and "aucune source" in res.stderr


def test_construire_n_impose_pas_de_backend() -> None:
    """« --backend meson » échoue là où meson manque : f2py choisit seul (retour utilisateur)."""
    texte = (PYTHON / "construire.sh").read_text()
    assert "--backend" not in texte.replace("aucun --backend", "")


def test_cmake_sh_configure_au_besoin() -> None:
    """« build is not a directory » : cmake.sh configure build/ s'il manque, depuis n'importe où."""
    texte = (PROJET / "cmake.sh").read_text()
    assert 'cmake -S "$ICI" -B "$BUILD"' in texte and "CMakeCache.txt" in texte


@pytest.mark.skipif(not (shutil.which("cmake") and shutil.which("make")), reason="cmake ou make absent")
def test_cmake_python_bavard(tmp_path: Path) -> None:
    """Retour utilisateur (machine isolée) : « build.make:70: *** missing separator ».

    Un Python servi par un module ou une image écrivait une bannière sur stdout ;
    prise dans EXT_SUFFIX, elle coupait la règle du module en deux lignes.
    """
    bavard = tmp_path / "python"
    bavard.write_text(f'#!/usr/bin/env bash\necho "Module python chargé"\nexec "{sys.executable}" "$@"\n')
    bavard.chmod(0o755)
    build = tmp_path / "build"
    conf = subprocess.run(["cmake", "-S", str(PROJET), "-B", str(build), "-G", "Unix Makefiles", f"-DPYTHON={bavard}"],
                          capture_output=True, text=True, check=False)
    assert conf.returncode == 0, conf.stderr
    ext = subprocess.run([sys.executable, "-c", "import sysconfig; print(sysconfig.get_config_var('EXT_SUFFIX'))"],
                         capture_output=True, text=True, check=True).stdout.strip()
    assert f"aerolib{ext}" in conf.stdout
    simulation = subprocess.run(["make", "-n", "-C", str(build), "modele"], capture_output=True, text=True, check=False)
    assert simulation.returncode == 0, simulation.stderr
    assert "missing separator" not in simulation.stderr


@pytest.mark.skipif(not (shutil.which("cmake") and shutil.which("make")), reason="cmake ou make absent")
def test_cmake_meme_commande_que_construire(tmp_path: Path) -> None:
    """Retour utilisateur : « cmake --build build » échouait où « bash construire.sh » passait.

    CMake passait toujours FC=gfortran et FFLAGS=-O2 ; sous numpy.distutils, construire.sh
    ajoutait alors --fcompiler/--f77exec/--f90exec/--opt à f2py. Par défaut, rien n'est passé ;
    donnés, ils le sont.
    """
    def commande(build: Path, *options: str) -> str:
        conf = subprocess.run(["cmake", "-S", str(PROJET), "-B", str(build), "-G", "Unix Makefiles",
                               f"-DPYTHON={sys.executable}", *options], capture_output=True, text=True, check=False)
        assert conf.returncode == 0, conf.stderr
        # -B : la commande est affichée même si le module construit est plus récent que les sources
        make = subprocess.run(["make", "-n", "-B", "-C", str(build), "modele"], capture_output=True, text=True, check=False)
        assert make.returncode == 0, make.stderr
        return next(ligne for ligne in make.stdout.splitlines() if "construire.sh" in ligne)

    nue = commande(tmp_path / "defaut")
    assert "FFLAGS=" not in nue and "FC=" not in nue and "CFD_VALIDATION_PYTHON=" in nue
    donnee = commande(tmp_path / "o3", "-DFFLAGS=-O3", "-DFC=gfortran")
    assert "FFLAGS=-O3" in donnee and "FC=gfortran" in donnee


def test_construire_prend_le_dossier() -> None:
    """Les sources sont celles du dossier, pas une liste : un .f ajouté est compilé sans rien changer."""
    texte = (PYTHON / "construire.sh").read_text()
    assert 'DOSSIER_SOURCES="$RACINE/SOURCES"' in texte and '"*.f90"' in texte
    assert "aero_modele.f" not in texte


# -- consignes hors grille et test des bornes (VALIDATION/02_BORNES_TABLES) ------


@avec_compilateur
def test_consignes_hors_grille(modele: Any, bibliotheques: dict[str, Any]) -> None:
    """Le Fortran extrapole en alpha, sature en Mach, et lève IERR = 2 dans les deux cas."""
    tab = bibliotheques["t0"].aertab
    neutre = {"beta": 0.0, "xg": 1.2, "yg": 0.0, "zg": 0.0, "ipropu": 0, "dm": 0.0, "dn": 0.0, **DYNAMIQUE}
    a, t = tab.talpha, tab.tcx
    r = modele.calcul_point(**INIT, mach=float(tab.tmach[2]), alpha=26.0, **neutre)
    attendu = t[2, -1] + (26.0 - a[-1]) / (a[-1] - a[-2]) * (t[2, -1] - t[2, -2])
    assert r["valid_tab_cx"] == pytest.approx(attendu, abs=1e-15) and r["ierr"] == IERR_HORS_DOMAINE
    r = modele.calcul_point(**INIT, mach=2.5, alpha=float(a[3]), **neutre)
    assert r["valid_tab_cx"] == float(t[-1, 3]) and r["ierr"] == IERR_HORS_DOMAINE


BORNES = VALIDATION / "02_BORNES_TABLES" / "02_bornes_tables.py"


def _bornes(bibliotheques: dict[str, Any], sortie: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(BORNES), "--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"]),
         "--sortie", str(sortie), *options],
        capture_output=True, text=True, env={**os.environ, "COLUMNS": "100", "MPLBACKEND": "Agg"},
    )


@avec_compilateur
def test_bornes_tables_conforme(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    res = _bornes(bibliotheques, tmp_path / "B", "--sans-figures")
    assert res.returncode == 0, res.stdout + res.stderr
    tables = {t["nom"]: t for t in json.loads((tmp_path / "B" / "resume.json").read_text())["tables"]}
    assert set(tables) == TABLES_DECLAREES
    faces = {f["face"]: f for f in tables["CX"]["faces"]}
    assert faces["alpha+"]["observe"] == "extrapole" and faces["mach+"]["observe"] == "sature"
    dcmg = tables["DCMG"]
    assert sorted(f["face"] for f in dcmg["non_testees"]) == ["alphat−", "phia+", "phia−"]
    assert {f["face"]: f["observe"] for f in dcmg["faces"]}["alphat+"] == "extrapole"
    assert dcmg["appels"] == 2 * 875 + 1050 + 2 * 750 + 2 * 1050  # mach±, alphat+, dm±, dn± (6×5×5×7×5)
    # |beta| < 0 n'existe pas (inatteignable sans le déclarer) ; au-delà de 10, des deux côtés, extrapole.
    # Sous Mach 0.3, la table n'est pas lue (condition mach > 0.8) : face hors condition.
    dcxb = tables["DCXB"]
    assert [(f["face"], f["consigne"]) for f in dcxb["non_testees"]] == [
        ("beta−", "inatteignable"), ("mach−", "hors condition")]
    assert {f["face"]: f["observe"] for f in dcxb["faces"]}["beta+"] == "extrapole"
    assert set(dcxb["miroirs"]) == {"+", "\u2212beta"}  # la face beta+ jouée en beta = 11 et beta = −11
    assert {f["face"]: f["observe"] for f in tables["DCZR"]["faces"]} == {
        "mach−": "sature", "mach+": "sature", "alpha_rad−": "extrapole", "alpha_rad+": "extrapole"}


@avec_compilateur
def test_bornes_tables_consigne_fausse_detectee(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    res = _bornes(bibliotheques, tmp_path / "D", "--defaut")
    assert res.returncode == 2, res.stdout + res.stderr
    resume = json.loads((tmp_path / "D" / "resume.json").read_text())
    assert resume["motifs_non_conformite"] == [
        "CX alpha− : attendu sature, observé extrapole (7/7 hors tolérance)",
        "CX alpha+ : attendu sature, observé extrapole (7/7 hors tolérance)",
    ]
    assert [p.name for p in sorted((tmp_path / "D" / "FIGURES").iterdir())] == [
        "synthese_bornes_01.svg", "synthese_bornes_02.svg", "synthese_bornes_03.svg"]


# -- interpolation et polaires (VALIDATION/03_INTERPOLATION_TABLES) -------------

INTERPOLATION = VALIDATION / "03_INTERPOLATION_TABLES" / "03_interpolation_tables.py"


def _interpolation(bibliotheques: dict[str, Any], sortie: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(INTERPOLATION), "--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"]),
         "--sortie", str(sortie), *options],
        capture_output=True, text=True, env={**os.environ, "COLUMNS": "100", "MPLBACKEND": "Agg"},
    )


@avec_compilateur
def test_interpolation_tables_conforme(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    res = _interpolation(bibliotheques, tmp_path / "I", "--sans-figures")
    assert res.returncode == 0, res.stdout + res.stderr
    resume = json.loads((tmp_path / "I" / "resume.json").read_text())
    tables = {t["nom"]: t for t in resume["tables"]}
    assert set(tables) == TABLES_DECLAREES and resume["appels"] == 68787
    assert {g["groupe"] for g in tables["DCMG"]["groupes"]} == {"mach", "alphat", "phia", "dm", "dn", "centres"}
    assert {g["observe"] for t in tables.values() for g in t["groupes"]} == {"linéaire"}


@avec_compilateur
def test_interpolation_palier_detecte_et_polaires(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    pytest.importorskip("cfd_plot")
    res = _interpolation(bibliotheques, tmp_path / "D", "--defaut", "--jobs", "2")
    assert res.returncode == 2, res.stdout + res.stderr
    resume = json.loads((tmp_path / "D" / "resume.json").read_text())
    assert resume["motifs_non_conformite"] == [
        "CM alpha : attendu linéaire, observé palier (126/126 hors tolérance, 6/6 maille(s))",
        "CM centres : attendu linéaire, observé ni l'un ni l'autre (36/36 hors tolérance, 36/36 maille(s))",
    ]
    polaires = tmp_path / "D" / "POLAIRES"
    assert (polaires / "CM" / "POLAIRE_ALPHA" / "MACH_0.8" / "CM_vs_alpha.svg").exists()
    assert (polaires / "CM" / "POLAIRE_ALPHA" / "SUPERPOSITION" / "CM_vs_alpha_by_MACH.svg").exists()
    assert (polaires / "DCMG" / "POLAIRE_ALPHAT" / "SUPERPOSITION" / "PHIA_90" / "DCMG_vs_alphat_by_DM.svg").exists()
    assert (polaires / "CM" / "POLAIRE_ALPHA" / "COTE_A_COTE" / "CM_vs_alpha_by_MACH.svg").exists()
    # regroupements : 2D (8 × 2) puis DCMG (7), chacun superposé et côte à côte
    assert len(list(polaires.rglob("*.svg"))) == sum(p["courbes"] for p in resume["polaires"]) + 2 * (16 + 7)


# -- cas pratiques de construction : table en radians, table en |beta| ----------


def _construire_fautif(tmp_path: Path, nom: str, avant: str, apres: str, fichier: str = "aero_modele.f") -> Path:
    """Une copie du projet, une faute injectée dans ``SOURCES/<fichier>``, compilée sous ``nom``."""
    copie = tmp_path / nom
    shutil.copytree(PROJET, copie, ignore=shutil.ignore_patterns("*.so", "*.log", "SORTIE", "__pycache__"))
    source = copie / "SOURCES" / fichier
    texte = source.read_text()
    assert texte.count(avant) == 1, avant
    source.write_text(texte.replace(avant, apres))
    res = subprocess.run(["bash", str(copie / "PYTHON" / "construire.sh")], capture_output=True, text=True,
                         env={**os.environ, "FFLAGS": "-O0", "CFD_VALIDATION_PYTHON": sys.executable})
    assert res.returncode == 0, res.stdout + res.stderr  # les SOURCES de la copie, pas celles du projet
    return copie


def _lecture_copie(copie: Path, sortie: Path) -> dict[str, Any]:
    res = subprocess.run([sys.executable, str(copie / "VALIDATION" / "01_LECTURE_TABLES" / "01_lecture_tables.py"),
                          "--sortie", str(sortie), "--sans-figures"], capture_output=True, text=True,
                         env={**os.environ, "MPLBACKEND": "Agg"})
    assert res.returncode == 2, res.stdout + res.stderr  # non conforme
    return {t["nom"]: t for t in json.loads((sortie / "resume.json").read_text())["tables"]}


@avec_compilateur
@pytest.mark.parametrize(("faute", "fichier", "avant", "apres", "seule_en_echec"), [
    # le code oublie la valeur absolue : seule DCXB échoue, et du seul côté −beta (vérifié plus bas)
    ("abs", "aero_modele.f", "MACH, ABS(BETA), IS)", "MACH, BETA, IS)", "DCXB"),
    # le code lit la table en radians avec l'angle en degrés
    ("rad", "aero_modele.f", "     &              MACH, ARAD, IS)", "     &              MACH, ALPHA, IS)", "DCZR"),
    # format N/TX/T : le pas d'index pris sur la dimension de TX (LDX = 5) au lieu de NT(K)
    ("pas", "aero_interp.f", "            IPAS = IPAS * NT(D)", "            IPAS = IPAS * LDX", "DCMG"),
    # format N/TX/T : la grille lue en TX(J,K) (colonne) au lieu de TX(K,J) (ligne)
    ("tx", "aero_interp.f", "            XK(J) = TX(D, J)", "            XK(J) = TX(J, D)", "DCMG"),
])
def test_lecture_indirecte_faute_detectee(tmp_path: Path, faute: str, fichier: str, avant: str, apres: str,
                                          seule_en_echec: str) -> None:
    """Chaque déclaration indirecte attrape la faute qui la concerne, et elle seule."""
    tables = _lecture_copie(_construire_fautif(tmp_path, faute, avant, apres, fichier), tmp_path / "L")
    assert [n for n, t in tables.items() if not t["conforme"]] == [seule_en_echec]
    if faute == "abs":  # une seule déclaration suffit : les échecs sont tous du côté −beta, tous sauf |beta| = 0
        assert tables["DCXB"]["miroirs"] == {"+": {"echecs": 0, "appels": 28},
                                             "\u2212beta": {"echecs": 24, "appels": 24}}


def test_table_ntx_relue_dans_le_common(bibliotheques: dict[str, Any]) -> None:
    """DCMG au format N/TX/T : NT, une ligne de TX par paramètre, T aux dimensions exactes ; non carrée."""
    modele = Elem("aerolib_t0", dossier=bibliotheques["dossier"])
    nt, tx = modele.lire("aertb5.ntdcmg"), modele.lire("aertb5.txdcmg")
    assert nt.tolist() == [6, 5, 5, 7, 5] and tx.shape == (5, 7)
    t = next(t for t in _charger_tables(VALIDATION, "tables_ntx").declarer_tables(modele) if t.nom == "DCMG")
    assert t.forme == (6, 5, 5, 7, 5) and t.n_noeuds == 5250
    assert t.axes["mach"].tolist() == [0.3, 0.6, 0.8, 1.0, 1.5, 2.0] and t.axes["dm"].size == 7
    assert np.array_equal(t.valeurs, modele.lire("aertb5.tdcmg"))


@avec_compilateur
def test_condition_de_lecture_dcxb(bibliotheques: dict[str, Any]) -> None:
    """DCXB n'est lue qu'au-dessus de Mach 0.8 : sonde NaN et incrément nul en dessous."""
    modele = Elem("aerolib_t0", dossier=bibliotheques["dossier"])
    df = pd.DataFrame({"mach": [0.8, 0.80001, 1.5], "alpha": 0.0, "beta": 5.0, "xg": 1.2, "yg": 0.0, "zg": 0.0,
                       "ipropu": 0, "dm": 0.0, "dn": 0.0, **DYNAMIQUE})
    r = modele.calcul_aero_elementaire(df)
    assert np.isnan(r["valid_tab_dcxb"].iloc[0]) and not np.isnan(r["valid_tab_dcxb"].iloc[1:]).any()
    assert r["cx"].iloc[0] == r["valid_dsp_cx"].iloc[0] + r["biaicx"].iloc[0]


def test_declarations_indirectes() -> None:
    """vers_entrees : radians → degrés comme l'inverse de ALPHA / DEG."""
    tm = _charger_tables(VALIDATION, "tables_indirectes")
    df = pd.DataFrame({"alpha_rad": [0.0, 0.17, -0.35]})
    np.testing.assert_allclose(tm.radians_vers_degres(df)["alpha"], [0.0, 9.740282517223996, -20.053522829578812])


@avec_compilateur
def test_dcxb_valeur_absolue_et_radians(modele: Any) -> None:
    """``declarer_dcxb_radians`` : DCXB en |beta| degrés, pour un code qui recevrait beta en radians.

    Le « code en radians » est AERCAL derrière une conversion en degrés ; les trois
    tests passent, et un code qui ne convertit pas échoue des deux côtés.
    """
    from cfd_validation import relire_tables, verifier_bornes, verifier_interpolation

    for dossier in (VALIDATION, PRODUCTION):
        tm = _charger_tables(dossier, f"tables_radians_{dossier.name}")
        t = tm.declarer_dcxb_radians(modele)
        assert t.absolus == ("beta_deg",) and t.bornes["beta_deg"] == ("inatteignable", "extrapole")

        def en_radians(df: pd.DataFrame) -> pd.DataFrame:
            assert df["beta"].abs().max() < 0.2  # des radians : |beta| ≤ 11° au plus loin
            return modele.calcul_aero_elementaire(df.assign(beta=np.degrees(df["beta"])))

        lecture = relire_tables([t], en_radians, tm.DEFAUTS)
        assert lecture.conforme
        assert lecture.tables[0].resume()["miroirs"] == {"+": {"echecs": 0, "appels": 28},
                                                         "\u2212beta_deg": {"echecs": 0, "appels": 24}}
        assert verifier_bornes([t], en_radians, tm.DEFAUTS).conforme
        assert verifier_interpolation([t], en_radians, tm.DEFAUTS).conforme
        # Sans conversion (des radians lus comme des degrés) : faux des deux côtés.
        faux = relire_tables([t], modele.calcul_aero_elementaire, tm.DEFAUTS).tables[0].echecs_par_miroir()
        assert faux["+"][0] > 0 and faux["\u2212beta_deg"][0] > 0


# -- OUTILS/generer_*.py : les fichiers des trois dossiers de PYTHON/ -------------------


def _outil(nom: str) -> ModuleType:
    """Un script de OUTILS/, importé comme module."""
    if str(PROJET / "OUTILS") not in sys.path:
        sys.path.append(str(PROJET / "OUTILS"))
    return importlib.import_module(nom)


#: Générateurs qui réécrivent à l'identique le fichier livré.
GENERATEURS = {
    "generer_classe": "1_ELEMENTAIRE/modele_aero_elementaire.py",
    "generer_yaml_elementaire": "1_ELEMENTAIRE/exemple_pdv_elementaire.yaml",
    "generer_exemple_elementaire": "1_ELEMENTAIRE/exemple_elementaire.py",
    "generer_surcouche": "2_SURCOUCHE/modele_aero.py",
    "generer_yaml_calcul_aero": "2_SURCOUCHE/exemple_pdv.yaml",
    "generer_exemple_surcouche": "2_SURCOUCHE/exemple_calcul_aero.py",
    "generer_yaml_defauts": "3_DONNEES/defauts_init.yaml",
    "generer_yaml_calcul": "3_DONNEES/defauts_calcul.yaml",
    "generer_yaml_lois": "3_DONNEES/lois_dispersion.yaml",
}


@pytest.fixture
def generateurs(bibliotheques: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Les options d'un générateur sur le modèle en place, avec le module compilé ici.

    ``aerolib`` est le nom écrit dans la classe : le module de test est servi sous ce nom.
    """
    sq = _outil("squelettes")
    monkeypatch.setattr(sq, "importer_bibliotheque", lambda nom, dossier=None: bibliotheques["t0"])
    return ["--dossier", str(bibliotheques["dossier"])]


@avec_compilateur
@pytest.mark.parametrize(("script", "fichier"), GENERATEURS.items(), ids=list(GENERATEURS))
def test_fichier_livre_est_celui_du_generateur(generateurs: list[str], tmp_path: Path, script: str, fichier: str,
                                               capsys: pytest.CaptureFixture[str]) -> None:
    """Sans option : le fichier livré, octet pour octet ; relancé, inchangé ; modifié, refusé sans --ecraser."""
    outil, sortie = _outil(script), tmp_path / "f"
    args = [*generateurs, "--sortie", str(sortie)]
    assert outil.main(args) == 0 and "écrit" in capsys.readouterr().out
    assert sortie.read_bytes() == (PYTHON / fichier).read_bytes()
    assert outil.main(args) == 0 and "inchangé" in capsys.readouterr().out
    sortie.write_text("# à moi\n")
    assert outil.main(args) == 1 and "--ecraser" in capsys.readouterr().err
    assert sortie.read_text() == "# à moi\n"
    assert outil.main([*args, "--ecraser"]) == 0 and sortie.read_bytes() == (PYTHON / fichier).read_bytes()


@avec_compilateur
def test_generateurs_erreurs_d_appel(bibliotheques: dict[str, Any], tmp_path: Path,
                                     capsys: pytest.CaptureFixture[str]) -> None:
    """Module seul : la liste des routines ; routine inconnue, --lois hors de --init, pas de lois : refus nommés."""
    gc, gt = _outil("generer_classe"), _outil("generer_tout")
    args = ["--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"])]
    sortie = ["--sortie", str(tmp_path / "x")]
    assert gc.main([*args, *sortie]) == 1 and "aercal(mach" in capsys.readouterr().out
    assert gc.main([*args, *sortie, "--calcul", "aercla"]) == 1 and "aercla" in capsys.readouterr().err
    assert gc.main([*args, *sortie, "--calcul", "aercal", "--init", "aerini", "--lois", "aerdsp"]) == 1
    assert "--lois aerdsp" in capsys.readouterr().err
    assert gc.main([*sortie, "--init", "aerini"]) == 1 and "--module" in capsys.readouterr().err
    assert _outil("generer_yaml_lois").main([*args, *sortie, "--calcul", "aercal"]) == 1
    assert "pas de dispersion" in capsys.readouterr().err
    assert gt.main(["--destination", str(tmp_path / "y")]) == 1 and "--module" in capsys.readouterr().err
    assert not (tmp_path / "x").exists() and not (tmp_path / "y").exists()


def _remplir(yaml_: Path, valeurs: dict[str, str]) -> None:
    """Ce que fait l'utilisateur : la ligne de chaque argument remplacée, la marque ôtée."""
    lignes = []
    for ligne in yaml_.read_text(encoding="utf-8").splitlines():
        cle = ligne.split(":")[0].strip()
        if "À RENSEIGNER" in ligne and cle in valeurs:
            retrait = ligne[:len(ligne) - len(ligne.lstrip())]
            ligne = f"{retrait}{cle}: {valeurs[cle]}"
        lignes.append(ligne)
    yaml_.write_text("\n".join(lignes) + "\n", encoding="utf-8")


@avec_compilateur
def test_nouveau_code_de_bout_en_bout(tmp_path: Path) -> None:
    """Le parcours d'un code neuf : construire, tout générer, se faire dire ce qui manque, remplir, calculer.

    Dans une copie où les trois dossiers sont vidés : rien ne peut venir du modèle livré.
    """
    copie = tmp_path / "PROJET"
    shutil.copytree(PROJET, copie, ignore=shutil.ignore_patterns("*.so", "*.log", "SORTIE", "__pycache__", "build",
                                                                 "VALIDATION*", "CARACTERISTIQUE_MODELE"))
    python = copie / "PYTHON"
    for dossier in ("1_ELEMENTAIRE", "2_SURCOUCHE", "3_DONNEES"):
        shutil.rmtree(python / dossier)

    def lancer(*commande: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, *commande], cwd=python, capture_output=True, text=True,
                              env={**os.environ, "MPLBACKEND": "Agg"})

    res = subprocess.run(["bash", str(python / "construire.sh"), "moncode"], capture_output=True, text=True,
                         env={**os.environ, "FFLAGS": "-O0", "CFD_VALIDATION_PYTHON": sys.executable})
    assert res.returncode == 0, res.stdout + res.stderr
    res = lancer("../OUTILS/generer_tout.py", "--module", "moncode", "--calcul", "aercal", "--init", "aerini", "aercfg",
                 "aerdsp", "--lois", "aerdsp", "--nom", "MONCODE", "--version", "2.1")
    assert res.returncode == 0, res.stdout + res.stderr
    assert sorted(str(p.relative_to(python)) for p in python.glob("[1-3]_*/*")) == [
        "1_ELEMENTAIRE/exemple_elementaire.py", "1_ELEMENTAIRE/exemple_pdv_elementaire.yaml",
        "1_ELEMENTAIRE/modele_aero_elementaire.py", "2_SURCOUCHE/exemple_calcul_aero.py",
        "2_SURCOUCHE/exemple_pdv.yaml", "2_SURCOUCHE/modele_aero.py",
        "3_DONNEES/defauts_calcul.yaml", "3_DONNEES/defauts_init.yaml", "3_DONNEES/lois_dispersion.yaml"]
    classe = (python / "1_ELEMENTAIRE" / "modele_aero_elementaire.py").read_text(encoding="utf-8")
    assert "À RENSEIGNER" not in classe  # la classe élémentaire est complète
    assert '"MONCODE"' in classe and '"2.1"' in classe and '"moncode"' in classe and '("prbdsp", "probe")' in classe

    res = lancer("../OUTILS/verifier_modele.py")  # rien n'est rempli : code 1, chaque fichier nommé
    assert res.returncode == 1, res.stdout + res.stderr
    for fichier in ("defauts_init.yaml", "defauts_calcul.yaml", "lois_dispersion.yaml", "modele_aero.py"):
        assert fichier in res.stdout, res.stdout
    # le squelette, lancé avant d'être rempli, ne calcule pas en silence : LREF = 0 n'initialise pas le code
    res = lancer("calcul_yaml.py", "1_ELEMENTAIRE/exemple_pdv_elementaire.yaml", "--sortie", str(tmp_path / "vide.csv"))
    assert res.returncode == 0, res.stdout + res.stderr
    assert set(pd.read_csv(tmp_path / "vide.csv")["ierr"]) == {IERR_NON_INITIALISE}

    # remplir : init, calcul (défaut et domaine), lois
    donnees = python / "3_DONNEES"
    _remplir(donnees / "defauts_init.yaml", {k: repr(v) for k, v in YAML_INIT.items()})
    _remplir(donnees / "defauts_calcul.yaml",
             {a: f"{{defaut: {v!r}, min: {Elem.BORNES[a][0]!r}, max: {Elem.BORNES[a][1]!r}}}"
              for a, v in Elem.DEFAUTS_CALCUL.items()})
    lois = donnees / "lois_dispersion.yaml"
    texte = lois.read_text(encoding="utf-8")
    assert "arg_biais: bcx," in texte and re.search(r"CY: +\{arg_biais: null, +arg_fe: fcy,", texte)  # appariés
    lois.write_text(texte.replace("  # À RENSEIGNER", ""), encoding="utf-8")  # lois neutres gardées telles quelles
    surcouche = python / "2_SURCOUCHE" / "modele_aero.py"
    texte = surcouche.read_text(encoding="utf-8")
    assert texte.count("À RENSEIGNER") == 5, texte  # le nez, les domaines, les codes d'erreur, deux relectures
    texte = texte.replace("X_NEZ: ClassVar[float] = 0.0  # À RENSEIGNER", "X_NEZ: ClassVar[float] = 4.9")
    texte = texte.replace("(-1.0, -2.0,", "(-3.7, -3.9,").replace("0.0,     \"CDG depuis le nez, x", "-3.5,    \"CDG depuis le nez, x")
    texte = "\n".join(li for li in texte.splitlines() if "À RENSEIGNER" not in li) + "\n"
    surcouche.write_text(texte, encoding="utf-8")
    for script in ("generer_yaml_elementaire.py", "generer_yaml_calcul_aero.py", "generer_exemple_elementaire.py",
                   "generer_exemple_surcouche.py"):  # points de vol, valeurs remplies
        res = lancer(f"../OUTILS/{script}", "--ecraser")
        assert res.returncode == 0, res.stdout + res.stderr
    res = lancer("../OUTILS/verifier_modele.py")
    assert res.returncode == 0 and "Modèle cohérent" in res.stdout, res.stdout + res.stderr

    # et le calcul donne ce que donne le modèle livré, par les deux classes
    for yaml_, prefixe in (("1_ELEMENTAIRE/exemple_pdv_elementaire.yaml", ""), ("2_SURCOUCHE/exemple_pdv.yaml", "elem_")):
        csv = tmp_path / f"{prefixe}r.csv"
        res = lancer("calcul_yaml.py", yaml_, "--sortie", str(csv))
        assert res.returncode == 0, res.stdout + res.stderr
        d = _lire_csv(csv)
        assert len(d) == 26 and set(d[f"{prefixe}ierr"]) == {IERR_NOMINAL} and d[f"{prefixe}cx"].nunique() > 1
    livre = ma.ModeleAero(mf.importer_bibliotheque("moncode", python), verbose=False).calcul_aero(d[list(STANDARD)])
    for c in ma.ModeleAero.SORTIES:
        assert d[c].tolist() == livre[c].tolist(), c
    for script in ("1_ELEMENTAIRE/exemple_elementaire.py", "2_SURCOUCHE/exemple_calcul_aero.py"):
        res = lancer(script)
        assert res.returncode == 0 and "À RENSEIGNER" not in (python / script).read_text(encoding="utf-8"), res.stderr
        assert "version 2.1" in res.stdout and "100 calcul(s)" in res.stdout


@avec_compilateur
def test_verifier_modele_sur_le_modele_livre(bibliotheques: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    vm = _outil("verifier_modele")
    assert vm.main(["--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"])]) == 0
    assert "Modèle cohérent" in capsys.readouterr().out


@avec_compilateur
def test_verifier_modele_nomme_les_fautes(bibliotheques: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Chaque oubli de remplissage, posé sur la surcouche livrée, est signalé par son nom."""
    vm, module = _outil("verifier_modele"), bibliotheques["t0"]
    H = ma.ModeleAero

    def probleme(**attributs: Any) -> list[str]:
        faux = type("ModeleAero", (H,), attributs)
        monkeypatch.setattr(vm.sq, "charger_classe", lambda spec: faux)
        return vm.surcouche(Elem(module))

    assert probleme() == []
    assert "référence des PARAMETRES : xg = 1.05, mais 1.2" in probleme(
        PARAMETRES={**H.PARAMETRES, "xcdg": (-3.85, -3.9, -3.5, "CDG (m)")})[0]
    assert "bornes des PARAMETRES : dm va de" in probleme(
        PARAMETRES={**H.PARAMETRES, "DM": (0.0, -30.0, 20.0, "braquage (deg)")})[0]
    assert "ne rend pas : dn" in probleme(vers_elementaire=lambda s, e: H.vers_elementaire(s, e).drop(columns="dn"))[0]
    assert "en trop" in probleme(vers_elementaire=lambda s, e: H.vers_elementaire(s, e).assign(zz=0.0))[0]
    assert "non rendue(s) : Cq" in probleme(SORTIES={**H.SORTIES, "Cq": "?"})[0]


# -- OUTILS/generer_libelles.py : le bloc LIBELLES de tables_modele.py ------------------


@avec_compilateur
@pytest.mark.parametrize("dossier", [VALIDATION, PRODUCTION], ids=["demo", "production"])
def test_generer_libelles_aller_retour(bibliotheques: dict[str, Any], dossier: Path, tmp_path: Path,
                                       capsys: pytest.CaptureFixture[str]) -> None:
    """Le bloc collé redonne le LIBELLES du fichier, clé pour clé ; rien à renseigner."""
    gl = _outil("generer_libelles")
    fichier = tmp_path / "libelles.py"
    assert gl.main(["--tables", str(dossier / "tables_modele.py"), "--module", "aerolib_t0",
                    "--dossier", str(bibliotheques["dossier"]), "--sortie", str(fichier)]) == 0
    sortie = capsys.readouterr()
    assert gl.A_RENSEIGNER not in sortie.out and fichier.read_text() in sortie.out
    espace: dict[str, Any] = {}
    exec(fichier.read_text(), espace)  # c'est le copier-coller qu'on teste
    attendu = _charger_tables(dossier, f"tables_lib_{dossier.name}").LIBELLES
    assert espace["LIBELLES"] == attendu


@avec_compilateur
def test_generer_libelles_cles_nouvelles_et_obsoletes(bibliotheques: dict[str, Any]) -> None:
    """Nouvelle clé : 0 marqué ; ancienne valeur reprise ; clé sans table gardée en commentaire."""
    gl = _outil("generer_libelles")
    tm = _charger_tables(VALIDATION, "tables_lib_cles")
    modele = Elem("aerolib_t0", dossier=bibliotheques["dossier"])
    existants = {k: v for k, v in tm.LIBELLES.items() if k not in ("alpha", "DCMG")}
    existants["ancienne"] = (r"$\gamma$", "°")
    texte, a_renseigner = gl.bloc_libelles(tm.declarer_tables(modele), existants, modele)
    assert a_renseigner == 2
    lignes = texte.splitlines()
    alpha = next(x for x in lignes if x.lstrip().startswith('"alpha":'))
    assert '"alpha": 0,' in alpha and gl.A_RENSEIGNER in alpha and "argument de AERCAL" in alpha
    dcmg = next(x for x in lignes if x.lstrip().startswith('"DCMG":'))
    assert gl.A_RENSEIGNER in dcmg and "gouvernes" in dcmg  # description de la table
    assert '    # "ancienne": (r"$\\gamma$", "°"),' in lignes
    espace: dict[str, Any] = {}
    exec(texte, espace)
    assert espace["LIBELLES"]["alpha"] == 0 and "ancienne" not in espace["LIBELLES"]
    assert {k: v for k, v in espace["LIBELLES"].items() if v != 0} == {k: v for k, v in existants.items() if k != "ancienne"}


# -- OUTILS/domaines_validite.py : les domaines dans les arguments du calcul ----------


def _tables_domaines() -> list[Any]:
    """Une table directe, une via un axe décroissant (deux moitiés, même sonde), une polaire, une fixée."""
    from cfd_validation import TableReference

    g = np.array([0.0, 1.0, 2.0])
    polaire = lambda df: {  # noqa: E731
        "a": df["r"].to_numpy() * np.cos(np.radians(df["phi"].to_numpy())),
        "b": df["r"].to_numpy() * np.sin(np.radians(df["phi"].to_numpy())),
    }
    return [
        TableReference("T", np.zeros((3, 3)), {"m": g, "a": np.array([-1.0, 0.0, 1.0])}, sonde="s_t",
                       bornes={"m": "sature", "a": "extrapole"}),
        TableReference("H", np.zeros(3), {"ab": g}, sonde="s_h", vers_entrees=lambda df: {"b": df["ab"].to_numpy()},
                       bornes={"ab": ("inatteignable", "extrapole")}),
        TableReference("H_NEG", np.zeros(3), {"ab": g}, sonde="s_h", vers_entrees=lambda df: {"b": 0.0 - df["ab"].to_numpy()},
                       bornes={"ab": ("inatteignable", "extrapole")}),
        TableReference("P", np.zeros((3, 5)), {"r": np.array([0.0, 0.5, 1.0]),
                                               "phi": np.array([-180.0, -90.0, 0.0, 90.0, 180.0])},
                       sonde="s_p", vers_entrees=polaire),
        TableReference("F", np.zeros(3), {"m": np.array([0.5, 1.0, 1.5])}, sonde="s_f", fixes={"p": 1}),
    ]


def test_domaines_modes_et_domaine_commun() -> None:
    """direct / via (décroissant : consignes inversées) / couplé / fixé ; deux moitiés réunies par la sonde."""
    dv = _outil("domaines_validite")
    doms = {d.argument: d for d in dv.domaines(_tables_domaines(), ["m", "a", "b", "p", "z"],
                                               {"m": (0.0, 3.0), "a": (-1.0, 1.0), "b": (-2.0, 2.0)})}
    modes = {(c.table, c.argument): c.mode for d in doms.values() for c in d.couvertures}
    assert modes == {("T", "m"): "direct", ("T", "a"): "direct", ("F", "m"): "direct", ("F", "p"): "fixe",
                     ("H", "b"): "via", ("H_NEG", "b"): "via", ("P", "a"): "couple", ("P", "b"): "couple"}
    h_neg = next(c for c in doms["b"].couvertures if c.table == "H_NEG")
    assert (h_neg.lo, h_neg.hi) == (-2.0, 0.0) and h_neg.consignes == ("extrapole", "inatteignable")
    assert doms["b"].par_sonde()["s_h"] == (-2.0, 2.0)  # H et H_NEG réunies, pas intersectées ({0})
    assert doms["b"].commun == pytest.approx((-1.0, 1.0)) and doms["b"].limitantes() == (["P"], ["P"])
    assert doms["m"].commun == (0.5, 1.5) and doms["m"].limitantes() == (["F"], ["F"])
    assert doms["p"].commun is None and doms["z"].couvertures == []
    assert "fixé par F (1)" in dv.rapport(list(doms.values()))


def test_domaines_part_hors_grille_couplee() -> None:
    """Disque de rayon 1 dans le carré [−1, 1]² : 1 − π/4 du carré en sort."""
    dv = _outil("domaines_validite")
    tables = _tables_domaines()
    doms = dv.domaines(tables, ["a", "b"], {})
    ((a, b, c, part),) = dv.plans(tables, doms)
    assert (a, b, c.table) == ("a", "b", "P")
    assert part == pytest.approx(1.0 - math.pi / 4.0, rel=0.01)


@avec_compilateur
def test_domaines_validite_sur_le_modele(bibliotheques: dict[str, Any], tmp_path: Path,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    """Le vrai modèle : Mach limité par DCXP, coins α × β hors de DCMG ; production = démonstration."""
    pytest.importorskip("cfd_plot")
    from conftest import glyphes_manquants_en_erreur

    dv = _outil("domaines_validite")
    commun = ["--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"])]
    with glyphes_manquants_en_erreur():
        assert dv.main([*commun, "--sortie", str(tmp_path / "demo")]) == 0
    sortie = capsys.readouterr().out
    mach = next(ligne for ligne in sortie.splitlines() if ligne.startswith("mach"))
    assert "[0.4, 1.8]" in mach and "DCXP" in mach
    assert "hors de la grille de DCMG" in sortie
    noms = {p.name for p in (tmp_path / "demo").iterdir()}
    assert {"domaines.csv", "01_synthese.svg", "03_plan_alpha_beta.svg",
            *(f"02_remplissage_{a}.svg" for a in ("mach", "alpha", "beta", "dm", "dn"))} <= noms
    csv = pd.read_csv(tmp_path / "demo" / "domaines.csv")
    assert len(csv) == 28 and set(csv["mode"]) == {"direct", "via", "couple", "fixe"}
    assert dv.main([*commun, "--tables", str(PRODUCTION / "tables_modele.py"),
                    "--sortie", str(tmp_path / "prod"), "--sans-figures"]) == 0
    assert (tmp_path / "prod" / "domaines.csv").read_bytes() == (tmp_path / "demo" / "domaines.csv").read_bytes()


# -- VALIDATION/04_FORMULES : reconstruction, transport, symétries ----------------------

FORMULES = VALIDATION / "04_FORMULES"


def _formules(bibliotheques: dict[str, Any], sortie: Path, *options: str,
              copie: Path = VALIDATION) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(copie / "04_FORMULES" / "04_formules.py"), "--module", "aerolib_t0",
         "--dossier", str(bibliotheques["dossier"]), "--sortie", str(sortie), *options],
        capture_output=True, text=True, env={**os.environ, "COLUMNS": "100", "MPLBACKEND": "Agg"},
    )


@avec_compilateur
def test_formules_conformes_puis_defaut_attribue(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """Le vrai code : 26 formules au bit près, 24 contrôles de symétrie tolérés ; --defaut : CX seul, dû à ipropu."""
    res = _formules(bibliotheques, tmp_path / "ok", "--points", "500", "--sans-figures")
    assert res.returncode == 0, res.stdout + res.stderr
    resume = json.loads((tmp_path / "ok" / "resume.json").read_text())
    controles = {c["nom"]: c for c in resume["controles"]}
    assert len(controles) == 50 and resume["points"] == 500 and all(c["conforme"] for c in controles.values())
    assert all(controles[n]["identiques"] == 500 for n in ("CX", "CY", "CZ", "Cl", "Cm", "Cn", "CLP", "CMQ", "CMAP", "CNR", "CNBP", *EFFORTS, "idomai"))  # bit pour bit
    assert all(controles[f"{c} dispersé"]["identiques"] == 500 for c in Elem.DISPERSIONS.correspondance)  # AERDSP aussi
    assert controles["latérale · cm"]["tolerance"]["justification"]
    assert (tmp_path / "ok" / "RESULTATS" / "27_laterale_cx.csv").exists()  # accents translittérés
    assert "Symétrie" in res.stdout and "CONFORME — dans les tolérances" in res.stdout

    res = _formules(bibliotheques, tmp_path / "ko", "--points", "500", "--defaut")
    assert res.returncode == 2, res.stdout + res.stderr
    resume = json.loads((tmp_path / "ko" / "resume.json").read_text())
    en_echec = [c for c in resume["controles"] if not c["conforme"]]
    assert [c["nom"] for c in en_echec] == ["CX"]  # le transport voit le même CX faux : Cm, Cn cohérents
    assert en_echec[0]["dependances"][0]["entree"] == "ipropu"
    assert en_echec[0]["dependances"][0]["v_cramer"] == pytest.approx(1.0)
    assert "L'échec dépend de ipropu" in res.stdout
    assert (tmp_path / "ko" / "FIGURES" / "03_echec_09_CX.svg").exists()


@avec_compilateur
def test_formules_production_meme_verdict(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """La copie de production : mêmes contrôles, mêmes tolérances, même verdict."""
    demo = _formules(bibliotheques, tmp_path / "demo", "--points", "300", "--sans-figures")
    prod = _formules(bibliotheques, tmp_path / "prod", "--points", "300", "--sans-figures", copie=PRODUCTION)
    assert demo.returncode == prod.returncode == 0, prod.stdout + prod.stderr
    lire = lambda d: [{k: c[k] for k in ("nom", "relation", "tolerance", "identiques", "echecs")}  # noqa: E731
                      for c in json.loads((tmp_path / d / "resume.json").read_text())["controles"]]
    assert lire("demo") == lire("prod")


@avec_compilateur
@pytest.mark.parametrize(("faute", "avant", "apres", "en_echec"), [
    # signe du transport : Cn reste impair (la symétrie passe), seule sa formule l'attrape
    ("transport", "      CN = CN + RX * CY - RY * CX", "      CN = CN + RX * CY + RY * CX", ["Cn"]),
    # |DN| à l'entrée de la table des gouvernes : les sondes lisent ce que lit le code, toutes les
    # formules passent ; seule la symétrie latérale (δn → −δn) voit que Cm ne suit plus
    ("miroir", "      VG(5) = DN", "      VG(5) = ABS(DN)", ["latérale · cm", "latérale, efforts · my"]),
    # condition de lecture élargie : les tests de table ne jugent pas ce qui est hors condition,
    # la reconstruction de CX voit l'incrément ajouté entre Mach 0.5 et 0.8
    ("condition", "      IF (MACH .GT. MDCXB) THEN", "      IF (MACH .GE. 0.5D0) THEN", ["CX"]),
])
def test_formules_faute_fortran_detectee(tmp_path: Path, faute: str, avant: str, apres: str,
                                         en_echec: list[str]) -> None:
    """Une faute du Fortran compilé : attrapée par le seul contrôle qui la concerne."""
    copie = _construire_fautif(tmp_path, faute, avant, apres)
    res = subprocess.run([sys.executable, str(copie / "VALIDATION" / "04_FORMULES" / "04_formules.py"),
                          "--points", "500", "--sortie", str(tmp_path / "F"), "--sans-figures"],
                         capture_output=True, text=True, env={**os.environ, "MPLBACKEND": "Agg"})
    assert res.returncode == 2, res.stdout + res.stderr
    controles = json.loads((tmp_path / "F" / "resume.json").read_text())["controles"]
    assert [c["nom"] for c in controles if not c["conforme"]] == en_echec


# -- Dispersions : AERDSP, tirage= hors du modèle, test 05 -------------------------------

DISPERSION_DEMO = VALIDATION / "05_DISPERSION" / "05_dispersion.py"
DISPERSION_PROD = PRODUCTION / "05_DISPERSION" / "05_dispersion.py"
avec_dispersion = pytest.mark.skipif(importlib.util.find_spec("cfd_dispersion") is None,
                                     reason="cfd-dispersion absent")


def test_lois_lues_dans_le_yaml() -> None:
    """lois_dispersion.yaml : convention, lois au format cfd-dispersion, arguments de AERDSP ; facteur seul = biais nul."""
    lois = Elem.DISPERSIONS.lues
    assert Elem.DISPERSIONS.fichier == DONNEES / "lois_dispersion.yaml" and lois.convention == "lineaire"
    assert set(lois.table) == set(lois.correspondance) == {"CX", "CZ", "CM", "CN", "CY", "CL", "DCXP", "DCMG"}
    assert lois.correspondance["CX"] == ("bcx", "fcx") and lois.correspondance["CY"] == (None, "fcy")
    assert set(Elem.DISPERSIONS.arguments) == set(NEUTRE)
    assert all(set(loi) == {"Biais_Type", "Biais_M", "Biais_ET", "FE_Type", "FE_M", "FE_ET"} for loi in lois.table.values())
    for coeff, (biais, _) in lois.correspondance.items():
        if biais is None:
            assert lois.table[coeff]["Biais_Type"] == 1, coeff


def test_defauts_init_yaml_refus(tmp_path: Path) -> None:
    """defauts_init.yaml : phase inconnue, valeur non numérique, argument deux fois, YAML + dictionnaire : refusés."""
    f = tmp_path / "d.yaml"
    for texte, motif in (("aerxxx: {xref: 1.2}\n", "n'est pas une phase d'init"),
                         ("aerini: {xref: oui}\n", "valeur numérique"),
                         ("aerini: {xref: 1.2}\naercfg: {xref: 1.0}\n", "sous « aerini » et sous « aercfg »")):
        f.write_text(texte)
        with pytest.raises(mf.ErreurModele, match=motif):
            type("D", (Elem,), {"FICHIER_DEFAUTS": str(f)}).defauts_init()
    with pytest.raises(mf.ErreurModele, match="une seule source"):
        type("Deux", (Elem,), {"DEFAUTS": {"xref": 1.2}}).defauts_init()
    f.write_text("aerini: {xref: 1.2, yref: 0.0, zref: 0.0, lref: 0.2, sref: 0.03}\naercfg: {biaicx: 0.0}\n"
                 "aerdsp: {fcx: 1.0}\n")
    with pytest.raises(ErreurDispersion, match="tirée des lois"):  # une valeur AERDSP écrite ET tirée
        type("D", (Elem,), {"FICHIER_DEFAUTS": str(f)}).defauts_init()


@avec_compilateur
def test_defauts_init_yaml_argument_hors_phase(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    f = tmp_path / "d.yaml"
    f.write_text("aerini: {xref: 1.2, yref: 0.0, zref: 0.0, lref: 0.2, sref: 0.03, biaicx: 0.0}\n")
    with pytest.raises(mf.ErreurModele, match="biaicx sous « aerini »"):
        type("D", (Elem,), {"FICHIER_DEFAUTS": str(f)})(bibliotheques["t0"])


@avec_dispersion
def test_defauts_de_aerdsp_par_le_tirage_neutre() -> None:
    """Les valeurs par défaut de AERDSP ne sont écrites nulle part : tirage_neutre de cfd-dispersion."""
    defauts = Elem.defauts_init()
    assert {k: defauts[k] for k in NEUTRE} == NEUTRE == Elem.DISPERSIONS.tirage_neutre()
    assert not set(NEUTRE) & {k for s in Elem.defauts_par_phase().values() for k in s}  # pas dans le YAML
    sans_lois = type("SansLois", (Elem,), {"DISPERSIONS": Dispersions(None)})
    assert not set(NEUTRE) & set(sans_lois.defauts_init())  # sans lois : pas de valeur pour AERDSP


@avec_compilateur
@avec_dispersion
def test_n_tirage(modele: Any, haut: Any) -> None:
    """6 points × n tirages : n blocs, le même tirage à tous les points, numérotés 0 … n−1, reproductibles."""
    tires = list(modele.DISPERSIONS.arguments)
    df = pd.DataFrame([{**POINT, "alpha": a, "beta": b} for a in (0.0, 4.0, 8.0) for b in (-3.0, 3.0)])
    res = modele.calcul_aero_elementaire(df, n_tirage=30, graine=5)
    assert len(res) == 6 * 30 and res["tirage"].tolist() == [i for i in range(30) for _ in range(6)]
    assert (res.groupby("tirage")[tires].nunique() == 1).all().all()
    assert res[tires].drop_duplicates().shape[0] == 30
    again = modele.calcul_aero_elementaire(df, n_tirage=30, graine=5)
    assert again[tires].equals(res[tires])
    for coeff, (arg_b, arg_f) in modele.DISPERSIONS.correspondance.items():  # B + F·nominale, au bit près
        nom_, dsp = modele.DISPERSIONS.sondes[coeff]
        assert np.array_equal(res[nom_], res[f"valid_tab_{coeff.lower()}"], equal_nan=True), coeff  # ici : la table
        attendu = (res[arg_b] if arg_b else 0.0) + res[arg_f] * res[nom_]
        assert np.array_equal(res[dsp], attendu, equal_nan=True), coeff
    # calcul_aero : la même chose en paramètres d'usage
    std = pd.DataFrame([{**STANDARD, "alpha_deg": a, "ycdg": 0.0, "zcdg": 0.0} for a in (0.0, 5.0)])
    sortie = haut.calcul_aero(std, n_tirage=4, graine=1)
    assert len(sortie) == 8 and sorted(set(sortie["tirage"])) == [0, 1, 2, 3] and set(sortie["elem_ierr"]) == {0}
    assert set(sortie["i_disp"]) == {1} and sortie["elem_bcx"].nunique() == 4
    explicite = haut.calcul_aero(std, 4, i_disp=1, graine=1)  # i_disp = 1 : la même chose, dite
    pd.testing.assert_frame_equal(explicite, sortie)
    nominal = haut.calcul_aero(std, i_disp=0)
    assert set(nominal["tirage"]) == {0} and set(nominal["i_disp"]) == {0} and len(nominal) == 2
    for i_disp, n in ((0, 4), (1, None), (2, None), (2, 4)):
        with pytest.raises(mf.ErreurModele, match=f"i_disp = {i_disp} et n_tirage = {n}"):
            haut.calcul_aero(std, n, i_disp=i_disp)
    # une grandeur délivrée est la somme des mêmes tables dispersées que dans l'élémentaire
    plat = haut.vers_cfd_dispersion(sortie)
    assert {"CX_Biais", "CX_FE", "CX", "CX_nominal", "tirage", "mach", "Mach"} <= set(plat.columns)
    assert plat["CX_FE"].tolist() == sortie["elem_fcx"].tolist()


@avec_compilateur
@avec_dispersion
def test_tirage_neutre_par_defaut_et_refus(modele: Any) -> None:
    """Sans n_tirage : un tirage neutre, numéro 0, sorties identiques aux valeurs B = 0, F = 1 posées à la main."""
    df = pd.DataFrame([{**POINT, "beta": b} for b in (-4.0, 3.0)])
    neutre = modele.calcul_aero_elementaire(df)
    assert neutre["tirage"].tolist() == [0, 0]
    a_la_main = modele.calcul_aero_elementaire(df.assign(**NEUTRE))
    assert neutre[list(RESULTATS)].equals(a_la_main[list(RESULTATS)])
    donne = modele.calcul_aero_elementaire(df.assign(fcx=1.1))  # un tirage écrit dans les colonnes
    assert (donne["valid_dsp_cx"] == 1.1 * donne["valid_tab_cx"]).all()
    with pytest.raises(ErreurDispersion, match="entier ≥ 1"):
        modele.calcul_aero_elementaire(df, n_tirage=0)
    with pytest.raises(ErreurDispersion, match="pas les deux"):
        modele.calcul_aero_elementaire(df.assign(fcx=1.0), n_tirage=3)


@avec_compilateur
@avec_dispersion
def test_vers_cfd_dispersion(modele: Any) -> None:
    """Les arguments de AERDSP renommés <COEFF>_Biais/_FE (pas recopiés) : valider_lot les lit tels quels."""
    import cfd_dispersion as cd

    df = pd.DataFrame([{**POINT, "alpha": a} for a in (0.0, 6.0)])
    # graine fixée : un lot conforme est rejeté par valider_lot avec le risque annoncé (5 %, Šidák) ;
    # la graine 1 en donne un accepté, le test vérifie la forme des colonnes, pas la statistique
    sortie = modele.calcul_aero_elementaire(df, n_tirage=400, graine=1)
    plat = modele.DISPERSIONS.vers_cfd_dispersion(sortie)
    assert not set(modele.DISPERSIONS.arguments) & set(plat.columns)  # renommés, pas dupliqués
    assert plat["CX"].equals(sortie["valid_dsp_cx"]) and plat["CX_nominal"].equals(sortie["valid_dsp_cx_nom"])
    verdicts = cd.valider_lot(plat, modele.DISPERSIONS.lois(), unique_par=("tirage",))
    assert verdicts["valide"].all(), verdicts.loc[~verdicts["valide"], ["coefficient", "composante", "motif"]]


def test_yaml_tirage(tmp_path: Path) -> None:
    assert cy.lire_tirage(None) is None and cy.lire_tirage("neutre") is None
    assert cy.lire_tirage({"n": 5}) == {"n": 5, "graine": None, "methode": "mc"}
    for mauvais, motif in (({"n": 0}, "tirage.n"), ({"graine": 1}, "n absent"), ({"n": 2, "methode": "x"}, "methode"),
                           ({"CX": {"Biais": 0.01, "FE": 1}}, "bcx … fdcmg"), ("oui", "neutre")):
        with pytest.raises(cy.ErreurYaml, match=motif):
            cy.lire_tirage(mauvais)
    disperse = cy.lire_pdv(SURCOUCHE / "exemple_pdv_disperse.yaml")
    assert disperse.tirage == {"n": 20, "graine": 2026, "methode": "lhs"} and disperse.sondes is True


@avec_compilateur
@avec_dispersion
def test_yaml_disperse_de_bout_en_bout(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    sortie = tmp_path / "d.csv"
    assert cy.main([str(SURCOUCHE / "exemple_pdv_disperse.yaml"), "--module", "aerolib_t0",
                    "--dossier", str(bibliotheques["dossier"]), "--sortie", str(sortie)]) == 0
    df = _lire_csv(sortie)
    n_points = len(cy.lire_pdv(SURCOUCHE / "exemple_pdv_disperse.yaml").df)
    assert len(df) == 20 * n_points and df["tirage"].nunique() == 20
    assert np.array_equal(df["elem_valid_dsp_cx"], df["elem_bcx"] + df["elem_fcx"] * df["elem_valid_tab_cx"])


def _dispersion(bibliotheques: dict[str, Any], script: Path, sortie: Path,
                *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), "--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"]),
         "--sortie", str(sortie), *options],
        capture_output=True, text=True, env={**os.environ, "COLUMNS": "120", "MPLBACKEND": "Agg"},
    )


@avec_compilateur
@avec_dispersion
def test_dispersion_conforme_puis_defauts(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """05 : conforme ; ET pris pour σ → C1, C2, C5 ; B appliqué après F sur CZ → C2, C3, C4."""
    res = _dispersion(bibliotheques, DISPERSION_DEMO, tmp_path / "ok", "--sans-figures")
    assert res.returncode == 0, res.stdout + res.stderr
    resume = json.loads((tmp_path / "ok" / "resume.json").read_text())
    assert resume["conforme"] and len(resume["controles"]) == 6 and resume["points"] == 2000
    assert "CONFORME — 6/6 contrôles" in res.stdout
    log = (tmp_path / "ok" / "dispersion.log").read_text()
    assert "Pièces produites (SHA-256)" in log and "RESULTATS/C4_reponse.csv" in log
    c4 = pd.read_csv(tmp_path / "ok" / "RESULTATS" / "C4_reponse.csv")
    assert (c4["identiques"] == c4["n"]).all()  # au bit près

    attendus = {"lois": {"C1", "C2", "C5"}, "modele": {"C2", "C3", "C4"}}
    for defaut, en_echec in attendus.items():
        res = _dispersion(bibliotheques, DISPERSION_DEMO, tmp_path / defaut, "--sans-figures", "--defaut", defaut)
        assert res.returncode == 2, res.stdout + res.stderr
        controles = json.loads((tmp_path / defaut / "resume.json").read_text())["controles"]
        assert {c["nom"].split()[0] for c in controles if not c["conforme"]} == en_echec, defaut


@avec_compilateur
@avec_dispersion
def test_dispersion_production_meme_verdict(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    assert (VALIDATION / "dispersion_modele.py").read_bytes() == (PRODUCTION / "dispersion_modele.py").read_bytes()
    demo = _dispersion(bibliotheques, DISPERSION_DEMO, tmp_path / "demo", "--sans-figures", "--tirages", "200")
    prod = _dispersion(bibliotheques, DISPERSION_PROD, tmp_path / "prod", "--sans-figures", "--tirages", "200")
    assert demo.returncode == prod.returncode == 0, prod.stdout + prod.stderr
    lire = lambda d: json.loads((tmp_path / d / "resume.json").read_text())["controles"]  # noqa: E731
    assert lire("demo") == lire("prod")
    refus = _dispersion(bibliotheques, DISPERSION_PROD, tmp_path / "x", "--defaut", "lois")
    assert refus.returncode == 1  # option de démonstration absente : erreur, pas « non conforme »


@avec_compilateur
@avec_dispersion
def test_dispersion_avec_figures(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    pytest.importorskip("cfd_plot")
    res = _dispersion(bibliotheques, DISPERSION_DEMO, tmp_path / "F", "--tirages", "100", "--polaires", "10",
                      "--jobs", "2")
    assert res.returncode == 0, res.stdout + res.stderr
    figures = tmp_path / "F" / "FIGURES"
    assert (figures / "01_lois.svg").exists() and (figures / "02_loi_delivree.svg").exists()
    assert len(list((figures / "HISTOGRAMMES").rglob("*.svg"))) == 4 * 8
    # Polaires dispersées : celles du test 03 des 8 tables dispersées, ni DCZR ni DCXB (non dispersées).
    polaires = figures / "POLAIRES"
    assert sorted(d.name for d in polaires.iterdir()) == ["CL", "CM", "CN", "CX", "CY", "CZ", "DCMG", "DCXP"]
    svg = list(polaires.rglob("*.svg"))
    assert len(svg) == 145 and len(list(polaires.rglob("COTE_A_COTE/**/*.svg"))) > 0
    assert not list(polaires.rglob("SUPERPOSITION"))  # un faisceau par courbe : pas de superposition
    texte = (polaires / "CX" / "POLAIRE_ALPHA" / "MACH_0.95" / "CX_vs_alpha.svg").read_text()
    assert "Code, 10 tirages" in texte and "Loi : min – max" in texte and "CX' = B + F·CX" in texte
    faisceaux = pd.read_csv(tmp_path / "F" / "RESULTATS" / "polaires_faisceaux.csv")
    assert len(faisceaux) == 16 and (faisceaux["hors_support"] == 0).all() and (faisceaux["tirages"] == 10).all()
    assert "Polaires dispersées" in res.stdout and "RESULTATS/polaires_faisceaux.csv" in (
        tmp_path / "F" / "dispersion.log").read_text()
    resume = json.loads((tmp_path / "F" / "resume.json").read_text())
    assert resume["polaires"] == {"tirages": 10, "polaires": 16, "hors_support": 0}


@avec_compilateur
@avec_dispersion
def test_polaires_dispersees_hors_support(modele: Any) -> None:
    """ET pris pour σ au tirage : les faisceaux sortent du support des lois bornées, jamais des autres."""
    from cfd_validation import valider_dispersion

    script = _charger_script(DISPERSION_DEMO, "dsp_demo")
    tables = _charger_tables(VALIDATION, "tables_faisceaux")
    hors = {}
    for nom, lois in (("nominal", None), ("double", script.lois_et_sigma())):
        res = valider_dispersion(
            modele.DISPERSIONS, modele.calcul_aero_elementaire, script.cfg.POINTS_DE_VOL, n_tirages=40,
            lois_de_tirage=lois, tables=tables.declarer_tables(modele), defauts=tables.DEFAUTS,
            polaires=tables.POLAIRES, n_polaires=40, sortie=None, afficher=False)
        hors[nom] = {f"{x.table}:{x.abscisse}": x.hors_support for x in res.faisceaux.itertuples()}
    assert set(hors["nominal"]) == set(hors["double"]) and len(hors["nominal"]) == 16
    assert not any(hors["nominal"].values())
    assert hors["double"]["CX:alpha"] > 0 and hors["double"]["CY:beta"] > 0  # lois tronquées
    assert hors["double"]["DCMG:dm"] == 0  # facteur gaussien non tronqué : support infini


@avec_compilateur
@avec_dispersion
@pytest.mark.parametrize(("faute", "avant", "apres", "en_echec"), [
    # AERDSP branché de travers : le facteur de CL appliqué à CY
    ("branchement", "      CY = SFCY * CY", "      CY = SFCL * CY", {"C2", "C3", "C4", "C5"}),
    # dispersion appliquée avant la sonde nominale : la « nominale » devient la valeur dispersée
    ("ordre", "      VALID_DSP_CX_NOM = CX\n      CX = SBCX + SFCX * CX",
     "      CX = SBCX + SFCX * CX\n      VALID_DSP_CX_NOM = CX", {"C2", "C3", "C4", "C6"}),
])
def test_dispersion_faute_fortran_detectee(tmp_path: Path, faute: str, avant: str, apres: str,
                                           en_echec: set[str]) -> None:
    copie = _construire_fautif(tmp_path, faute, avant, apres)
    res = subprocess.run([sys.executable, str(copie / "VALIDATION" / "05_DISPERSION" / "05_dispersion.py"),
                          "--sortie", str(tmp_path / "F"), "--sans-figures", "--tirages", "200"],
                         capture_output=True, text=True, env={**os.environ, "MPLBACKEND": "Agg"})
    assert res.returncode == 2, res.stdout + res.stderr
    controles = json.loads((tmp_path / "F" / "resume.json").read_text())["controles"]
    assert {c["nom"].split()[0] for c in controles if not c["conforme"]} == en_echec


@avec_compilateur
def test_dczr_par_dependance(modele: Any) -> None:
    """DCZR déclarée par ce que le code calcule (alpha_rad = alpha / DEG) : alpha retrouvé, la table au bit près."""
    from cfd_validation import relire_tables
    from cfd_validation.engine.bornes_tables import verifier_bornes
    from cfd_validation.engine.interpolation_tables import verifier_interpolation

    for dossier in (VALIDATION, PRODUCTION):
        tm = _charger_tables(dossier, f"tables_dependance_{dossier.name}")
        t = tm.declarer_dczr_dependance(modele)
        assert t.tolerance.exacte  # aucune tolérance déclarée, quand l'inverse en demandait une
        lecture = relire_tables([t], modele.calcul_aero_elementaire, tm.DEFAUTS, combinaisons={"beta": [-5.0, 5.0]})
        assert lecture.conforme and (lecture.tables[0].resultats["ulp"] == 0).all()
        assert len(lecture.tables[0].resultats) == 49 * 3
        for verifier in (verifier_bornes, verifier_interpolation):
            assert verifier([t], modele.calcul_aero_elementaire, tm.DEFAUTS).conforme


@avec_compilateur
def test_dcmg_par_dependance_bute_sur_la_coupure(modele: Any) -> None:
    """En (alphaT, phiA), phiA = −180° n'est l'image d'aucun (alpha, beta) : refusé et nommé, pas jugé faux."""
    import dataclasses

    from cfd_validation import Dependance, ErreurTable, relire_tables

    deg = 57.295779513082321

    def angles(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        return df["alpha"].to_numpy() / deg, df["beta"].to_numpy() / deg

    def alphat(df: pd.DataFrame) -> np.ndarray:
        a, b = angles(df)
        return np.arccos(np.clip(np.cos(a) * np.cos(b), -1.0, 1.0)) * deg

    def phia(df: pd.DataFrame) -> np.ndarray:
        a, b = angles(df)
        return np.arctan2(np.sin(b), np.sin(a) * np.cos(b)) * deg

    tm = _charger_tables(VALIDATION, "tables_dcmg_dependance")
    bornes = {"alpha": (-45.0, 45.0), "beta": (-45.0, 45.0)}
    dcmg = next(t for t in tm.declarer_tables(modele) if t.nom == "DCMG")
    par_dependance = dataclasses.replace(dcmg, vers_entrees=None, dependances={
        "alphat": Dependance(("alpha", "beta"), relation=alphat, bornes=bornes),
        "phia": Dependance(("alpha", "beta"), relation=phia, bornes=bornes)})
    with pytest.raises(ErreurTable, match=r"1050/5250 point\(s\) sans solution .*phia=-180"):
        relire_tables([par_dependance], modele.calcul_aero_elementaire, tm.DEFAUTS)


@avec_compilateur
@avec_dispersion
def test_dispersion_calcul_entre_table_et_dispersion(tmp_path: Path) -> None:
    """Un calcul entre la table et la dispersion (CY ×1,5) : la nominale est la référence, le test reste conforme."""
    copie = _construire_fautif(tmp_path, "entre", "      VALID_TAB_CY = CY\n      VALID_DSP_CY_NOM = CY\n",
                               "      VALID_TAB_CY = CY\n      CY = 1.5D0 * CY\n      VALID_DSP_CY_NOM = CY\n")
    res = subprocess.run([sys.executable, str(copie / "VALIDATION" / "05_DISPERSION" / "05_dispersion.py"),
                          "--sortie", str(tmp_path / "F"), "--sans-figures", "--tirages", "200"],
                         capture_output=True, text=True, env={**os.environ, "MPLBACKEND": "Agg"})
    assert res.returncode == 0, res.stdout + res.stderr
    c4 = pd.read_csv(tmp_path / "F" / "RESULTATS" / "C4_reponse.csv")
    assert (c4["identiques"] == c4["n"]).all()  # dispersée = B + F·nominale, au bit près, CY compris


@avec_compilateur
@avec_dispersion
def test_dispersion_sondes_absentes_nommees(modele: Any) -> None:
    """Des sondes que le code n'a pas (noms d'un autre code) : une erreur qui les nomme, pas un KeyError."""
    from cfd_validation import valider_dispersion

    autres = Dispersions(DONNEES / "lois_dispersion.yaml", sonde_nominale="valid_dsp_{c}_nominale")
    points = _charger_script(DISPERSION_DEMO, "dsp_sondes").cfg.POINTS_DE_VOL
    with pytest.raises(ErreurDispersion, match=r"(?s)CY : valid_dsp_cy_nominale.*rend : .*valid_dsp_cy_nom,"):
        valider_dispersion(autres, modele.calcul_aero_elementaire, points, n_tirages=20, sortie=None, afficher=False)


# -- Le générique ne sait rien des dispersions ; le modèle s'en passe ---------------------


def test_modele_f2py_ignore_les_dispersions() -> None:
    """Les tirages sont l'affaire du paquet (Dispersions) : ni modele_f2py.py, ni les deux classes n'en gèrent."""
    source = (PYTHON / "modele_f2py.py").read_text(encoding="utf-8").lower()
    assert "dispersion" not in source and "tirage" not in source
    assert not hasattr(mf.ModeleF2py, "DISPERSIONS") and isinstance(Elem.DISPERSIONS, Dispersions)
    for fichier in (ELEMENTAIRE / "modele_aero_elementaire.py", SURCOUCHE / "modele_aero.py"):
        texte = fichier.read_text(encoding="utf-8")
        for gestion in ("import cfd_dispersion", "from cfd_dispersion", "tirer_lot", "charger_lois", "yaml.safe_load"):
            assert gestion not in texte, f"{fichier.name} : {gestion}"


@avec_compilateur
def test_modele_sans_dispersion_du_tout(bibliotheques: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Dispersions(None), sans AERDSP : les deux classes calculent, sans colonne tirage, et n_tirage est refusé."""
    SansDispersion = type("SansDispersion", (Elem,), {
        "PHASES_INIT": ("aerini", "aercfg"), "SONDES": ("probe",), "DISPERSIONS": Dispersions(None)})
    modele = SansDispersion(bibliotheques["t0"])
    df = pd.DataFrame([POINT])
    sortie = modele.calcul_aero_elementaire(df)
    assert sortie["ierr"].item() == IERR_NOMINAL and "tirage" not in sortie
    with pytest.raises(ErreurDispersion, match="sans dispersion"):
        modele.calcul_aero_elementaire(df, n_tirage=3)
    monkeypatch.setattr(ma, "ModeleAeroElementaire", SansDispersion)
    haute = ma.ModeleAero(bibliotheques["t0"], verbose=False).calcul_aero(pd.DataFrame([STANDARD]))
    assert haute["elem_ierr"].item() == 0 and "tirage" not in haute and haute["i_disp"].item() == 0


@avec_compilateur
def test_modele_sans_cfd_dispersion(bibliotheques: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """cfd-dispersion absent : un modèle sans lois calcule ; avec des lois, le tirage neutre le réclame, clairement."""
    monkeypatch.setitem(sys.modules, "cfd_dispersion", None)  # import impossible
    sans = {"PHASES_INIT": ("aerini", "aercfg"), "DISPERSIONS": Dispersions(None)}
    assert type("SansLois", (Elem,), sans)(bibliotheques["t0"]).calcul_aero_elementaire(
        pd.DataFrame([POINT]))["ierr"].item() == 0
    # un objet neuf : celui de la classe garde le tirage neutre déjà calculé
    avec = type("AvecLois", (Elem,), {"DISPERSIONS": Dispersions(DONNEES / "lois_dispersion.yaml")})
    with pytest.raises(ErreurDispersion, match="cfd-dispersion n'est pas installé"):
        avec(bibliotheques["t0"])


@avec_compilateur
def test_exemples_sans_sonde_de_dispersion(tmp_path: Path) -> None:
    """Un code sans COMMON /PRBDSP/ : exemples, YAML (sondes: true compris) passent, avec un avertissement."""
    copie = tmp_path / "sans_prbdsp"
    shutil.copytree(PROJET, copie, ignore=shutil.ignore_patterns("*.so", "*.log", "SORTIE", "__pycache__", "build"))
    inc = copie / "SOURCES" / "aero_probe.inc"
    texte = inc.read_text()
    inc.write_text(texte[:texte.index("      DOUBLE PRECISION VALID_DSP_CX")])
    source = copie / "SOURCES" / "aero_modele.f"
    source.write_text("\n".join(ligne for ligne in source.read_text().splitlines()
                                if not ligne.lstrip().startswith("VALID_DSP_")) + "\n")
    res = subprocess.run(["bash", str(copie / "PYTHON" / "construire.sh")], capture_output=True, text=True,
                         env={**os.environ, "FFLAGS": "-O0", "CFD_VALIDATION_PYTHON": sys.executable})
    assert res.returncode == 0 and "COMMON /prbdsp/" not in res.stdout, res.stdout + res.stderr
    env = {**os.environ, "MPLBACKEND": "Agg"}
    lancer = lambda *a: subprocess.run([sys.executable, *a], cwd=copie / "PYTHON", capture_output=True,  # noqa: E731
                                       text=True, env=env)
    res = lancer("1_ELEMENTAIRE/exemple_elementaire.py")
    assert res.returncode == 0 and "pas de COMMON de sondes prbdsp" in res.stderr, res.stdout + res.stderr
    res = lancer("2_SURCOUCHE/exemple_calcul_aero.py")
    assert res.returncode == 0, res.stdout + res.stderr
    for yaml_ in ("2_SURCOUCHE/exemple_pdv.yaml", "1_ELEMENTAIRE/exemple_pdv_elementaire.yaml",
                  "2_SURCOUCHE/exemple_pdv_disperse.yaml"):
        res = lancer("calcul_yaml.py", yaml_, "--sortie", str(tmp_path / f"{Path(yaml_).stem}.csv"))
        if "disperse" in yaml_ and importlib.util.find_spec("cfd_dispersion") is None:
            continue
        assert res.returncode == 0, res.stdout + res.stderr
    if importlib.util.find_spec("cfd_dispersion") and importlib.util.find_spec("cfd_plot"):
        res = lancer("2_SURCOUCHE/exemple_dispersion.py", "-n", "5", "--sortie", str(tmp_path / "F"), "--jobs", "1")
        assert res.returncode == 0 and "valider_lot sur vers_cfd_dispersion" in res.stdout, res.stdout + res.stderr


# -- OUTILS/inspecter_modele.py : la page d'inspection, sur le code compilé ------------


@avec_compilateur
def test_inspection_du_modele(bibliotheques: dict[str, Any], tmp_path: Path) -> None:
    """Les quinze tables lues dans le COMMON, les huit lois rattachées, une page autonome."""
    sortie = tmp_path / "inspection.html"
    code = _outil("inspecter_modele").main(["--module", "aerolib_t0", "--dossier", str(bibliotheques["dossier"]),
                                            "--sortie", str(sortie), "--sans-resultats", "--date", "2026-12-07"])
    assert code == 0
    texte = sortie.read_text(encoding="utf-8")
    d = json.loads(re.search(r'<script type="application/json" id="donnees">(.*?)</script>', texte, re.S).group(1))
    tables = {t["nom"]: t for t in d["tables"]}
    assert len(tables) == 15 and tables["DCMG"]["n_noeuds"] == 5250
    tcx = Elem(bibliotheques["t0"]).lire("aertab.tcx")
    assert tables["CX"]["valeurs"] == np.asarray(tcx, dtype=float).ravel(order="F").tolist()
    assert tables["DCXB"]["conditions"] == "mach > 0.8" and tables["DCXB"]["axes"][1]["absolu"]
    assert tables["DCMG"]["axes"][1]["consignes"] == ["inatteignable", "extrapole"]
    assert {c["nom"]: c["table"] for c in d["lois"]["coefficients"]} == {n: n for n in (
        "CX", "CZ", "CM", "CN", "CY", "CL", "DCXP", "DCMG")}
    assert tables["CX"]["axes"][1]["libelle_html"] == "α"
    # les tables livrées sont saines : au plus le nœud de DCXB documenté dans core/singularites
    assert sum(len(t["singularites"]) for t in tables.values()) <= 1
