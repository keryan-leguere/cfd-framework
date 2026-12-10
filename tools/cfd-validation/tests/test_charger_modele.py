"""OUTILS/charger_modele.py : un modèle chargé par son chemin, à jour, et plusieurs à la fois.

Les cas qui trompent en silence : deux modèles aux mêmes noms de fichiers, de classes et de
module compilé ; un modèle recompilé ou retouché pendant la session ; un lien redirigé.
"""

from __future__ import annotations

import importlib.util
import os
import pickle
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd
import pytest

from cfd_validation.paths import EXEMPLE_DIR

PROJET = EXEMPLE_DIR / "MODELE_AERO"
SCRIPT = PROJET / "OUTILS" / "charger_modele.py"
BIN = str(Path(sys.executable).parent)
CHEMIN = os.pathsep.join([BIN, os.environ.get("PATH", "")])
try:
    import numpy.distutils  # type: ignore[import-not-found,unused-ignore]  # absent en Python >= 3.12

    _OUTILS: tuple[str, ...] = ("gfortran",)
except ImportError:
    _OUTILS = ("gfortran", "meson", "ninja")
avec_compilateur = pytest.mark.skipif(not all(shutil.which(o, path=CHEMIN) for o in _OUTILS),
                                      reason="gfortran, meson ou ninja absent")


@pytest.fixture
def ch() -> Any:
    """Le script, importé neuf : aucun modèle en mémoire."""
    avant = dict(sys.modules)
    spec = importlib.util.spec_from_file_location("charger_modele_teste", SCRIPT)
    assert spec is not None and spec.loader is not None
    module: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules["charger_modele_teste"] = module
    spec.loader.exec_module(module)
    yield module
    for nom in set(sys.modules) - set(avant):
        if "__" in nom and nom.startswith("modele_"):
            del sys.modules[nom]
    sys.modules.pop("charger_modele_teste", None)


def _copier(dossier: Path) -> Path:
    for d in ("PYTHON", "SOURCES"):
        shutil.copytree(PROJET / d, dossier / d, ignore=shutil.ignore_patterns("*.so", "__pycache__", "SORTIE", "*.log"))
    return dossier


def _construire(modele: Path) -> None:
    res = subprocess.run(["bash", str(modele / "PYTHON" / "construire.sh")], capture_output=True, text=True,
                         env={**os.environ, "PATH": CHEMIN, "CFD_VALIDATION_PYTHON": sys.executable})
    assert res.returncode == 0, res.stdout + res.stderr


def _remplacer(fichier: Path, ancien: str, nouveau: str) -> None:
    texte = fichier.read_text()
    assert ancien in texte, (fichier, ancien)
    fichier.write_text(texte.replace(ancien, nouveau))


@pytest.fixture(scope="module")
def deux(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """V1 : le modèle livré. V2 : mêmes noms partout, CX + 1 dans le Fortran, nez et lref différents."""
    racine = tmp_path_factory.mktemp("modeles")
    v1, v2 = _copier(racine / "V1"), _copier(racine / "V2")
    _remplacer(v2 / "SOURCES" / "aero_modele.f", "CX = CX + SBIACX", "CX = CX + SBIACX + 1D0")
    _remplacer(v2 / "PYTHON/1_ELEMENTAIRE/modele_aero_elementaire.py", 'VERSION:         ClassVar[str] = "1.0"', 'VERSION:         ClassVar[str] = "2.0"')
    _construire(v1)
    _construire(v2)
    return v1, v2


def _points(m: Any) -> pd.DataFrame:
    point = {n: ref for n, (ref, *_) in m.ModeleAero.PARAMETRES.items()}
    return pd.DataFrame([{**point, "Mach": mach, "alpha_deg": a, "DM": 5.0} for mach in (0.5, 1.2) for a in (-4.0, 0.0, 7.0)])


def _ca(m: Any, **options: Any) -> np.ndarray:
    return np.asarray(m.ModeleAero(verbose=False).calcul_aero(_points(m), **options)["CA"])


# -- sans compilateur ---------------------------------------------------------------


def test_chemins_refuses(ch: Any, tmp_path: Path) -> None:
    with pytest.raises(ch.ErreurChargement, match="introuvable"):
        ch.charger_modele(tmp_path / "rien")
    (tmp_path / "fichier").write_text("")
    with pytest.raises(ch.ErreurChargement, match="pas un dossier"):
        ch.charger_modele(tmp_path / "fichier")
    (tmp_path / "lien").symlink_to(tmp_path / "disparu")
    with pytest.raises(ch.ErreurChargement, match=r"lien cassé.*disparu"):
        ch.charger_modele(tmp_path / "lien")
    (tmp_path / "vide").mkdir()
    with pytest.raises(ch.ErreurChargement, match=r"pas un modèle.*modele_f2py\.py"):
        ch.charger_modele(tmp_path / "vide")


def test_reel_lien_relatif_et_python_designent_le_meme_modele(ch: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    modele = _copier(tmp_path / "AERO")
    (tmp_path / "lien").symlink_to(modele)
    (tmp_path / "lien_python").symlink_to(modele / "PYTHON")
    (tmp_path / "relatif").symlink_to("AERO")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    m = ch.charger_modele(modele)
    assert m.dossier == modele.resolve()
    for autre in ("AERO", "lien", "lien_python", "relatif", "~/AERO", modele / "PYTHON", str(modele) + "/"):
        assert ch.charger_modele(autre) is m, autre


def test_rien_ne_fuit(ch: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Un ``modele_aero`` déjà importé par le script de l'utilisateur est le sien, avant comme après."""
    sien = ModuleType("modele_aero")
    monkeypatch.setitem(sys.modules, "modele_aero", sien)
    chemins, chercheurs = list(sys.path), list(sys.meta_path)
    m = ch.charger_modele(_copier(tmp_path / "AERO"))
    assert sys.modules["modele_aero"] is sien
    assert sys.path == chemins and sys.meta_path == chercheurs
    assert m.surcouche is not sien
    assert pickle.loads(pickle.dumps(m.ErreurModele("x"))).args == ("x",)
    assert pickle.loads(pickle.dumps(m.ModeleAero)) is m.ModeleAero


def test_fichier_faux_nomme_et_rien_de_garde(ch: Any, tmp_path: Path) -> None:
    modele = _copier(tmp_path / "AERO")
    fichier = modele / "PYTHON/2_SURCOUCHE/modele_aero.py"
    bon = fichier.read_text()
    fichier.write_text("import module_qui_n_existe_pas\n")
    chemins = list(sys.path)
    with pytest.raises(ch.ErreurChargement, match=r"2_SURCOUCHE/modele_aero\.py.*module_qui_n_existe_pas"):
        ch.charger_modele(modele)
    assert sys.path == chemins
    fichier.write_text(bon)
    assert ch.charger_modele(modele).nom == "MODELE_AERO 1.0"


def test_retouche_dans_la_meme_seconde(ch: Any, tmp_path: Path) -> None:
    """Même taille, même date : ``__pycache__`` rendrait l'ancien fichier."""
    modele = _copier(tmp_path / "AERO")
    fichier = modele / "PYTHON/1_ELEMENTAIRE/modele_aero_elementaire.py"
    date = fichier.stat()
    m1 = ch.charger_modele(modele)
    _remplacer(fichier, 'VERSION:         ClassVar[str] = "1.0"', 'VERSION:         ClassVar[str] = "1.1"')
    os.utime(fichier, ns=(date.st_atime_ns, date.st_mtime_ns))
    m2 = ch.charger_modele(modele)
    assert (m1.nom, m2.nom) == ("MODELE_AERO 1.0", "MODELE_AERO 1.1")
    assert ch.charger_modele(modele) is m2


def test_version_trop_ancienne_refusee(ch: Any, tmp_path: Path) -> None:
    modele = _copier(tmp_path / "AERO")
    _remplacer(modele / "PYTHON/modele_f2py.py", "_BIBLIOTHEQUES", "_AUTRE")
    with pytest.raises(ch.ErreurChargement, match="trop ancien"):
        ch.charger_modele(modele)


def test_non_construit_le_dit(ch: Any, tmp_path: Path) -> None:
    m = ch.charger_modele(_copier(tmp_path / "AERO"))
    with pytest.raises((ImportError, RuntimeError), match=r"construire\.sh"):
        m.ModeleAero(verbose=False)


# -- avec le Fortran ------------------------------------------------------------------


@avec_compilateur
def test_deux_modeles_aux_memes_noms(ch: Any, deux: tuple[Path, Path]) -> None:
    m1, m2 = (ch.charger_modele(d) for d in deux)
    assert m1.ModeleAero is not m2.ModeleAero and (m1.nom, m2.nom) == ("MODELE_AERO 1.0", "MODELE_AERO 2.0")
    a, b = m1.ModeleAero(verbose=False), m2.ModeleAero(verbose=False)
    df = _points(m1)
    attendu = np.asarray(a.calcul_aero(df)["CA"])
    for _ in range(3):  # alternés : ni les tables ni l'état ne passent de l'un à l'autre
        assert np.array_equal(b.calcul_aero(df)["CA"], _ca(m2))
        np.testing.assert_allclose(b.calcul_aero(df)["CA"], attendu - 1.0, rtol=0, atol=1e-14)
        assert np.array_equal(a.calcul_aero(df)["CA"], attendu)


@avec_compilateur
def test_etats_fortran_separes(ch: Any, deux: tuple[Path, Path]) -> None:
    """L'init (lref, sref, dispersions) de l'un ne touche pas celle de l'autre."""
    m1, m2 = (ch.charger_modele(d) for d in deux)
    a, b = m1.ModeleAero(verbose=False), m2.ModeleAero(verbose=False)
    df = _points(m1)
    fx = np.asarray(a.calcul_aero(df)["Fx"])
    b.calcul_aero(df.assign(sref=10.0, bcx=0.5))
    assert np.array_equal(a.calcul_aero(df)["Fx"], fx)


@avec_compilateur
def test_lien_redirige(ch: Any, deux: tuple[Path, Path], tmp_path: Path) -> None:
    lien = tmp_path / "COURANT"
    lien.symlink_to(deux[0])
    m1 = ch.charger_modele(lien)
    avant = _ca(m1)
    lien.unlink()
    lien.symlink_to(deux[1])
    m2 = ch.charger_modele(lien)
    np.testing.assert_allclose(_ca(m2), avant - 1.0, rtol=0, atol=1e-14)
    assert np.array_equal(_ca(m1), avant)


@avec_compilateur
def test_recompile_pendant_la_session(ch: Any, deux: tuple[Path, Path], tmp_path: Path) -> None:
    """Le module recompilé **par-dessus** l'ancien, en service : le nouveau est pris, l'ancien objet tient."""
    modele = tmp_path / "AERO"
    shutil.copytree(deux[0], modele)
    m1 = ch.charger_modele(modele)
    vieux = m1.ModeleAero(verbose=False)
    avant = np.asarray(vieux.calcul_aero(_points(m1))["CA"])
    so2 = next((deux[1] / "PYTHON").glob("*.so"))
    (modele / "PYTHON" / so2.name).write_bytes(so2.read_bytes())  # même inode, réécrit en place
    m2 = ch.charger_modele(modele)
    assert m2 is not m1
    np.testing.assert_allclose(_ca(m2), avant - 1.0, rtol=0, atol=1e-14)
    assert np.array_equal(vieux.calcul_aero(_points(m1))["CA"], avant)


@avec_compilateur
def test_donnees_changees(ch: Any, deux: tuple[Path, Path], tmp_path: Path) -> None:
    """Un YAML d'init corrigé vaut pour tous, même un objet déjà construit : il est relu à chaque appel."""
    modele = tmp_path / "AERO"
    shutil.copytree(deux[0], modele)
    m1 = ch.charger_modele(modele)
    vieux = m1.ModeleAero(verbose=False)
    df = _points(m1)
    assert not (vieux.calcul_aero(df)["elem_sref"] == 0.9999).any()
    yaml = modele / "PYTHON/3_DONNEES/defauts_init.yaml"
    lignes = [("  sref: 0.9999" if li.strip().startswith("sref:") else li) for li in yaml.read_text().splitlines()]
    yaml.write_text("\n".join(lignes) + "\n")
    m2 = ch.charger_modele(modele)
    assert m2 is not m1
    neuf = m2.ModeleAero(verbose=False).calcul_aero(df)
    assert (neuf["elem_sref"] == 0.9999).all()
    pd.testing.assert_frame_equal(vieux.calcul_aero(df), neuf)


@avec_compilateur
def test_recharger_donne_un_etat_neuf(ch: Any, deux: tuple[Path, Path]) -> None:
    m1 = ch.charger_modele(deux[0])
    m2 = ch.charger_modele(deux[0], recharger=True)
    assert m2 is not m1 and np.array_equal(_ca(m1), _ca(m2))
    b1, b2 = (m.ModeleAero(verbose=False).elementaire.bibliotheque for m in (m1, m2))
    assert b1 is not b2


@avec_compilateur
def test_disperse_et_fils(ch: Any, deux: tuple[Path, Path]) -> None:
    """Les lois de dispersion suivent le modèle ; charger depuis plusieurs fils rend un seul objet."""
    m1, m2 = (ch.charger_modele(d) for d in deux)
    np.testing.assert_allclose(_ca(m2, n_tirage=5, graine=1), _ca(m1, n_tirage=5, graine=1) - 1.0, rtol=0, atol=1e-13)
    charge: list[Any] = []
    fils = [threading.Thread(target=lambda: charge.append(ch.charger_modele(deux[0]))) for _ in range(8)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert len(charge) == 8 and all(c is m1 for c in charge)


@avec_compilateur
def test_depuis_un_script_ailleurs(deux: tuple[Path, Path], tmp_path: Path) -> None:
    """Le cas réel : un script dans son dossier, le chargeur copié à côté, deux modèles et un lien."""
    shutil.copy(SCRIPT, tmp_path)
    (tmp_path / "MODELE").symlink_to(deux[0])
    (tmp_path / "modele_aero.py").write_text("raise RuntimeError('le fichier du script, pas celui du modèle')\n")
    (tmp_path / "etude.py").write_text(
        "import pandas as pd\nfrom charger_modele import charger_modele\n"
        f"v1, v2 = charger_modele('MODELE'), charger_modele({str(deux[1])!r})\n"
        "df = pd.DataFrame([{n: r for n, (r, *_) in v1.ModeleAero.PARAMETRES.items()}])\n"
        "a, b = (m.ModeleAero().calcul_aero(df)['CA'][0] for m in (v1, v2))\n"
        "print(f'ECART {a - b:.6f}')\n")
    res = subprocess.run([sys.executable, "etude.py"], cwd=tmp_path, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert "ECART 1.000000" in res.stdout
    assert "version 1.0" in res.stdout and "version 2.0" in res.stdout  # un en-tête par modèle
    res = subprocess.run([sys.executable, str(SCRIPT), str(deux[1])], capture_output=True, text=True)
    assert res.returncode == 0 and "MODELE_AERO 2.0" in res.stdout
