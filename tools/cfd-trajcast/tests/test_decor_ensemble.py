"""Vue d'ensemble rendue : décor 2D (graduations, titres, événements), suréchantillonnage, format.

Le décor remplace les textes de VTK (nombres « -8000 », police fixe, texte 3D flou sous
VTK < 9.6) : il doit écrire à la française, ne rien superposer, rester dans l'image, et
se poser sans liseré sombre. Le format automatique doit contenir tout le décor.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from conftest import dataframe_enu_quaternion

from cfd_trajcast.core.camera import ParametresEnsemble, boite_ensemble
from cfd_trajcast.data.configuration import ConfigStyle
from cfd_trajcast.data.maquette import Maquette
from cfd_trajcast.data.trajectoire import Evenement, Trajectoire
from cfd_trajcast.engine.decor_ensemble import (
    Texte,
    construire_decor,
    largeur_naturelle,
    melange,
    mesurer,
    preparer_ensemble,
    rasteriser,
    reduire,
    segments_boite,
    surechantillonnage,
    valeurs_graduees,
)
from cfd_trajcast.engine.scene import construire_scene


@pytest.fixture
def maquette(exemple: Path) -> Maquette:
    return Maquette.depuis_fichier(exemple / "MAQUETTE" / "Aim9.stl", unite="mm", axe_nez="-X",
                                   axe_haut="+Z", origine=(19.05, 0, 0), longueur_imposee=2.87)


@pytest.fixture
def traj() -> Trajectoire:
    return Trajectoire.depuis_dataframe(
        dataframe_enu_quaternion(), repere="ENU", attitude="quaternion",
        evenements=[Evenement(3.744, "Mach 1"), Evenement(4.0, "Fin de propulsion"), Evenement(40.565, "Apogée")],
    )


def _textes(decor):  # type: ignore[no-untyped-def]
    return [e for e in decor.elements if isinstance(e, Texte)]


def test_valeurs_graduees_completent_un_axe_court(traj: Trajectoire) -> None:
    boite = boite_ensemble(traj.positions)
    assert boite.pas == 2000.0
    # Est : 0 → 2 000, deux graduations de grille seulement → pas / 2.
    assert list(valeurs_graduees(boite, 1)) == [0.0, 1000.0, 2000.0]
    # Bas : assez de graduations, celles de la grille.
    assert np.array_equal(valeurs_graduees(boite, 2), boite.graduations(2))


def test_decor_a_la_francaise_sans_chevauchement(traj: Trajectoire, maquette: Maquette) -> None:
    scene = construire_scene(traj, maquette)
    e = preparer_ensemble(scene, ParametresEnsemble(), (1400, 1080))
    decor = construire_decor(e, "clair", echelle=253.0)
    textes = _textes(decor)
    contenus = [t.texte for t in textes]
    assert "\u22128\u202f000" in contenus and "2\u202f000" in contenus  # vrai moins, espace fine
    assert not any("-" in c for c in contenus)                       # jamais le tiret ASCII
    assert {"Nord (m)", "Est (m)", "Bas (m)"} <= set(contenus)
    assert "Apogée · 40,6\u00a0s" in contenus and any(c.startswith("Maquette agrandie") for c in contenus)
    # Le titre de l'axe vertical se lit de bas en haut.
    bas = next(t for t in textes if t.texte == "Bas (m)")
    assert bas.angle == pytest.approx(90, abs=10)
    # Textes horizontaux : dans l'image, et jamais l'un sur l'autre.
    rects = []
    for t in textes:
        if t.angle:
            continue
        w, h = mesurer(t.texte, t.corps)
        r = (t.x - w / 2, t.y - h / 2, t.x + w / 2, t.y + h / 2)
        assert 0 <= r[0] and r[2] <= 1400 and 0 <= r[1] and r[3] <= 1080, t.texte
        rects.append(r)
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (a, b)


def test_calque_sans_liseré_sombre(traj: Trajectoire, maquette: Maquette) -> None:
    """Thème sombre : textes clairs ; leurs bords semi-transparents gardent la couleur du texte."""
    scene = construire_scene(traj, maquette, ConfigStyle(ensemble_theme="sombre"))
    e = preparer_ensemble(scene, ParametresEnsemble(), (1400, 1080))
    calque = rasteriser(construire_decor(e, "sombre", echelle=1.0), 1400, 1080)
    assert calque is not None
    rgba = calque.rgba.astype(int)
    bord = (rgba[..., 3] > 20) & (rgba[..., 3] < 200)
    assert bord.sum() > 100
    # Aucun pixel de bord noirci : la composition « over » sans prémultiplication les garde clairs.
    assert np.percentile(rgba[bord][:, :3].max(axis=1), 5) > 100


def test_format_naturel_contient_tout_le_decor(traj: Trajectoire, maquette: Maquette) -> None:
    scene = construire_scene(traj, maquette)
    params = ParametresEnsemble()
    largeur = largeur_naturelle(scene, params, 1080)
    assert largeur % 2 == 0 and 600 < largeur < 1300  # un vol de 7 km de haut pour 2 km de portée
    e = preparer_ensemble(scene, params, (largeur, 1080))
    x0, _, x1, _ = construire_decor(e, "clair", note=False).emprise
    assert 0 <= x0 and x1 <= largeur
    # Proportionnel à la hauteur (corps et focale le sont).
    assert largeur_naturelle(scene, params, 540) == pytest.approx(largeur / 2, abs=4)
    # La boîte occupe une part moindre de la hauteur : l'image se resserre avec elle.
    assert largeur_naturelle(scene, replace(params, cadrage=0.6), 1080) < largeur


def test_segments_de_la_boite(traj: Trajectoire) -> None:
    boite = boite_ensemble(traj.positions)
    grilles, aretes = segments_boite(boite, np.array([-20000.0, 5000.0, -3000.0]))
    assert aretes.shape == (12, 2, 3) and grilles.shape[1:] == (2, 3) and len(grilles) > 0
    assert melange("#000000", "#ffffff", 0.25) == "#bfbfbf"


def test_surechantillonnage_et_reduction() -> None:
    assert surechantillonnage((1920, 1080)) == 2
    assert surechantillonnage((960, 540)) == 3
    assert surechantillonnage((320, 180)) == 4
    assert surechantillonnage((3840, 2160)) == 2
    assert surechantillonnage((6000, 2160)) == 1           # 12 000 px : au-delà du tampon permis
    image = np.zeros((4, 6, 3), dtype=np.uint8)
    image[:2, :2] = 255
    image[0, 2] = 200
    petite = reduire(image, 2)
    assert petite.shape == (2, 3, 3)
    assert petite[0, 0, 0] == 255 and petite[0, 1, 0] == 50 and petite[1, 2, 0] == 0
    assert reduire(image, 1) is image


@pytest.mark.usefixtures("rendu")
def test_vue_rendue_anticrenelee(exemple: Path) -> None:
    """Le rendu de la vue d'ensemble a des bords adoucis (suréchantillonnage)."""
    from cfd_trajcast.engine.ensemble import VueEnsemble

    vue = VueEnsemble.depuis_yaml(exemple / "CONFIG_ENSEMBLE.yaml")
    img = vue.image(20.0, telemetrie=False, resolution=(480, 540)).astype(int)
    fond = np.array([0xF3, 0xF5, 0xF8])
    ecart = np.abs(img - fond).max(axis=2)
    # Beaucoup de niveaux intermédiaires (bords anticrénelés), pas seulement fond / trait.
    assert len(np.unique(ecart[(ecart > 10) & (ecart < 120)])) > 60
    # Même dans le style `sobre` (antialiasing: aucun) : la vue d'ensemble est suréchantillonnée.
    assert vue.style.antialiasing == "aucun"
