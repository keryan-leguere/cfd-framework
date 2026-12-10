"""Vue d'ensemble : repère NED local, figure paper (Matplotlib + cfd-plot), animation sans rendu.

La figure n'a pas de moteur 3D : Matplotlib projette. Ce qui est vérifié ici, c'est
ce qu'une relecture ne voit pas — le décalage du NED local, l'image **non miroir**
(un trièdre affiché direct), l'absence de glyphe manquant dans la police du profil
``paper``, et que la vidéo sans rendu a le nombre d'images du plan.
"""

from __future__ import annotations

import warnings
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import yaml
from conftest import dataframe_enu_quaternion

from cfd_trajcast.cli import main as cli
from cfd_trajcast.cli.main import EXIT_OK, main
from cfd_trajcast.core.camera import (
    ParametresEnsemble,
    boite_ensemble,
    origine_ensemble,
    titres_axes_ensemble,
)
from cfd_trajcast.data.configuration import ConfigVideo, ErreurConfiguration, charger_configuration
from cfd_trajcast.data.maquette import Maquette
from cfd_trajcast.data.trajectoire import Evenement, Trajectoire
from cfd_trajcast.engine.ensemble import VueEnsemble

cfd_plot = pytest.importorskip("cfd_plot")

from cfd_trajcast.engine import figure_ensemble as fe  # noqa: E402

EVENEMENTS = [Evenement(3.744, "Mach 1"), Evenement(4.0, "Fin de propulsion"), Evenement(40.565, "Apogée")]


@pytest.fixture
def maquette(exemple: Path) -> Maquette:
    return Maquette.depuis_fichier(exemple / "MAQUETTE" / "Aim9.stl", unite="mm", axe_nez="-X",
                                   axe_haut="+Z", origine=(19.05, 0, 0), longueur_imposee=2.87)


def _traj(altitude_depart: float = 0.0) -> Trajectoire:
    df = dataframe_enu_quaternion()
    df["z"] = df["z"] + altitude_depart
    return Trajectoire.depuis_dataframe(df, repere="ENU", attitude="quaternion", evenements=EVENEMENTS)


@pytest.fixture
def traj() -> Trajectoire:
    return _traj()


@pytest.fixture(autouse=True)
def _glyphes() -> object:
    """Un glyphe absent de la police est un UserWarning : ici, une erreur (pas les dépréciations)."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        warnings.simplefilter("default", DeprecationWarning)
        yield


# -- repère NED local ----------------------------------------------------------------------
def test_origine_ned_local_ne_decale_que_la_verticale() -> None:
    pos = np.array([[10.0, 20.0, 1500.0], [50.0, 80.0, 3000.0]])  # ENU
    assert np.array_equal(origine_ensemble(pos, "ned"), np.zeros(3))
    np.testing.assert_allclose(origine_ensemble(pos, "ned_local"), [0.0, 0.0, -1500.0])
    with pytest.raises(ValueError, match="repere"):
        origine_ensemble(pos, "enu")


def test_ned_local_d_un_vol_qui_part_d_altitude_est_le_vol_parti_du_sol() -> None:
    haut, bas = _traj(1500.0), _traj(0.0)
    b_local = boite_ensemble(haut.positions, sol_altitude=1500.0, origine=origine_ensemble(haut.positions, "ned_local"))
    b_ref = boite_ensemble(bas.positions, sol_altitude=0.0)
    np.testing.assert_allclose(b_local.mini, b_ref.mini, atol=1e-9)
    np.testing.assert_allclose(b_local.maxi, b_ref.maxi, atol=1e-9)
    assert b_local.sol == pytest.approx(b_ref.sol)
    b_classique = boite_ensemble(haut.positions, sol_altitude=1500.0)
    assert b_classique.mini[2] == pytest.approx(b_ref.mini[2] - 1500.0)  # NED classique : Bas absolu


def test_titres_et_parametres() -> None:
    assert titres_axes_ensemble("ned") == ("Nord (m)", "Est (m)", "Bas (m)")
    assert titres_axes_ensemble("ned_local")[2] == "Bas local (m)"
    with pytest.raises(ValueError, match="repere"):
        ParametresEnsemble(repere="local")


def test_repere_lu_dans_le_yaml(tmp_path: Path, exemple: Path) -> None:
    import shutil

    shutil.copytree(exemple, tmp_path / "ex")
    cfg = tmp_path / "ex" / "CONFIG_ENSEMBLE.yaml"
    d = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    d["vues"]["ensemble"]["repere"] = "ned_local"
    cfg.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    vue = dict(charger_configuration(cfg).vues)["ensemble"]
    assert isinstance(vue, ParametresEnsemble) and vue.repere == "ned_local"
    d["vues"]["ensemble"]["repere"] = "enu"
    cfg.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ErreurConfiguration, match="repere"):
        charger_configuration(cfg)


# -- figure --------------------------------------------------------------------------------
def test_nombres_a_la_francaise() -> None:
    assert fe._nombre(-1250) == f"−1{fe._espace_fine()}250"
    # Espace fine si Matplotlib a le repli de police (≥ 3.6), insécable sinon (Termes n'a pas U+2009).
    assert fe._espace_fine() in ("\u2009", "\u00a0")
    assert fe._nombre(-0.2) == "0" and fe._secondes(0.0) == "0,0\u00a0s"
    assert fe._secondes(40.565) == "40,6\u00a0s"


def test_image_non_miroir(traj: Trajectoire, maquette: Maquette) -> None:
    """Est, Nord, Haut affichés forment un trièdre direct : vu d'en haut, on tourne de l'Est
    au Nord dans le sens trigonométrique, et le Haut monte à l'écran."""
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d import proj3d

    for azimut in (0.0, 70.0, 200.0):
        scene = fe._Scene(traj, maquette, ParametresEnsemble(azimut=azimut, elevation=30.0), 0.0, 200)
        fig = plt.figure(figsize=(4, 4))
        ax = fe._axes(cfd_plot, fig, scene, (0, 0, 1, 1), "ortho")
        fig.canvas.draw()
        c = (scene.bas + scene.haut) / 2
        pts = c + np.array([[0, 0, 0], [100.0, 0, 0], [0, 100.0, 0], [0, 0, -100.0]])  # O, Est, Nord, Haut
        xs, ys, _ = proj3d.proj_transform(pts[:, 0], pts[:, 1], pts[:, 2], ax.get_proj())
        ecran = ax.transData.transform(np.column_stack([xs, ys]))
        est, nord, haut = ecran[1] - ecran[0], ecran[2] - ecran[0], ecran[3] - ecran[0]
        assert est[0] * nord[1] - est[1] * nord[0] > 0, azimut
        assert haut[1] > 0
        plt.close(fig)


def test_figure_ecrit_les_trois_formats(tmp_path: Path, traj: Trajectoire, maquette: Maquette) -> None:
    f = fe.figure_ensemble(traj, maquette, ParametresEnsemble(repere="ned_local"), tmp_path / "vol_M0.85",
                           largeur_cm=10.0)
    assert [p.name for p in f.fichiers] == ["vol_M0.85.pdf", "vol_M0.85.svg", "vol_M0.85.png"]
    assert all(p.stat().st_size > 1000 for p in f.fichiers)
    assert f.fichiers[0].read_bytes()[:5] == b"%PDF-"
    # Vol haut : hauteur plafonnée à 1,7 fois la largeur demandée, jamais plus large qu'elle.
    assert 7.0 <= f.taille_cm[0] <= 10.0 + 1e-6 and f.taille_cm[1] == pytest.approx(17.0, abs=0.1)
    # Mach 1 et la fin de propulsion sont à quelques mètres : une seule maquette pour les deux.
    assert f.poses == (3.744, 40.565)
    assert "NED local" in f.legende and "agrandie" in f.legende and "3,7\u00a0s" in f.legende


def test_figure_poses_explicites_et_erreurs(tmp_path: Path, traj: Trajectoire, maquette: Maquette) -> None:
    import contextlib

    import matplotlib.figure

    # Matplotlib < 3.6 n'a pas focal_length : champ fixe de 90°, dit par un avertissement.
    ancien = not hasattr(matplotlib.figure.Figure, "set_layout_engine")
    with pytest.warns(UserWarning, match="champ fixe") if ancien else contextlib.nullcontext():
        f = fe.figure_ensemble(traj, maquette, None, tmp_path / "a", poses=[3.744, 4.0],
                               formats=("svg",), projection="persp", legende=False)
    assert f.poses == (3.744, 4.0) and f.projection == "persp" and len(f.fichiers) == 1
    with pytest.raises(fe.ErreurFigure, match="formats"):
        fe.figure_ensemble(traj, maquette, None, tmp_path / "b", formats=("jpg",))
    with pytest.raises(fe.ErreurFigure, match="projection"):
        fe.figure_ensemble(traj, maquette, None, tmp_path / "b", projection="iso")


def test_sans_cfd_plot_message_clair(monkeypatch: pytest.MonkeyPatch, traj: Trajectoire,
                                     maquette: Maquette) -> None:
    import builtins

    vrai_import = builtins.__import__

    def sans(nom: str, *a: object, **k: object) -> object:
        if nom == "cfd_plot":
            raise ImportError("absent")
        return vrai_import(nom, *a, **k)

    monkeypatch.setattr(builtins, "__import__", sans)
    assert not fe.cfd_plot_disponible()
    with pytest.raises(fe.ErreurFigure, match="cfd-plot"):
        fe.figure_ensemble(traj, maquette)


# -- animation -------------------------------------------------------------------------------
@pytest.mark.skipif(not cfd_plot.ffmpeg_available(), reason="ffmpeg absent")
def test_animation_sans_rendu(tmp_path: Path, exemple: Path) -> None:
    from cfd_trajcast.engine.encodage import sonder_video

    vue = VueEnsemble.depuis_yaml(exemple / "CONFIG_ENSEMBLE.yaml")
    vue.video = ConfigVideo(resolution=(320, 180), ips=10, crf=30)
    vue.parametres = replace(vue.parametres, repere="ned_local")
    vus: list[tuple[int, int]] = []
    a = vue.animer(tmp_path / "a.mp4", duree=1.5, progression=lambda k, n: vus.append((k, n)))
    info = sonder_video(a.chemin)
    # Format automatique : la hauteur du cadre, la largeur du contenu (vol presque vertical).
    assert info.hauteur == 180 and info.largeur < 320 and info.largeur % 2 == 0
    assert vus[-1] == (15, 15) and a.images == 15 + 10  # 1 s de pause sur la dernière image
    assert info.n_images == a.images and a.encodeur == "ffmpeg-stream" and a.repere == "ned_local"
    # `resolution: video` : le cadre tel quel ; un format imposé aussi.
    vue.parametres = replace(vue.parametres, resolution="video")
    b = vue.animer(tmp_path / "b.mp4", duree=0.5, processus=1)
    assert (sonder_video(b.chemin).largeur, sonder_video(b.chemin).hauteur) == (320, 180)
    c = vue.animer(tmp_path / "c.mp4", duree=0.5, processus=1, resolution=(200, 200), ips=6)
    assert (c.taille, c.ips, c.images) == ((200, 200), 6, 3 + 6)


@pytest.mark.skipif(not cfd_plot.ffmpeg_available(), reason="ffmpeg absent")
def test_animation_parallele_egale_serie(tmp_path: Path, exemple: Path) -> None:
    """Par tronçons sur plusieurs processus : mêmes images qu'en série, pause finale une fois."""
    from cfd_trajcast.engine.encodage import lire_images, sonder_video

    vue = VueEnsemble.depuis_yaml(exemple / "CONFIG_ENSEMBLE.yaml")
    vue.video = ConfigVideo(resolution=(320, 180), ips=10, crf=18)
    serie = vue.animer(tmp_path / "s.mp4", duree=7.0, processus=1)
    vus: list[tuple[int, int]] = []
    para = vue.animer(tmp_path / "p.mp4", duree=7.0, processus=2, progression=lambda k, n: vus.append((k, n)))
    assert para.processus == 2 and serie.processus == 1 and vus[-1] == (70, 70)
    a, b = sonder_video(serie.chemin), sonder_video(para.chemin)
    assert a.n_images == b.n_images == serie.images == para.images == 70 + 10
    assert (a.largeur, a.hauteur) == (b.largeur, b.hauteur) == serie.taille == para.taille
    ecarts = [np.abs(x.astype(np.int16) - y.astype(np.int16)).mean()
              for x, y in zip(lire_images(serie.chemin), lire_images(para.chemin))]
    assert len(ecarts) == a.n_images and max(ecarts) < 3.0
    assert not list(tmp_path.glob(".*troncons*"))


# -- ligne de commande ---------------------------------------------------------------------
def test_cli_figure_par_defaut(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(["exemple", str(tmp_path / "ex")])
    cfg = tmp_path / "ex" / "CONFIG_ENSEMBLE.yaml"
    assert main(["ensemble", str(cfg), "--formats", "svg,png", "--largeur-cm", "8"]) == EXIT_OK
    assert {p.name for p in (tmp_path / "ex").glob("CONFIG_ENSEMBLE_ensemble.*")} == {
        "CONFIG_ENSEMBLE_ensemble.svg", "CONFIG_ENSEMBLE_ensemble.png"}
    assert "légende" in capsys.readouterr().out


def test_cli_repli_sur_le_schema_sans_cfd_plot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               capsys: pytest.CaptureFixture[str]) -> None:
    main(["exemple", str(tmp_path / "ex")])
    monkeypatch.setattr(cli, "cfd_plot_disponible", lambda: False)
    assert main(["ensemble", str(tmp_path / "ex" / "CONFIG_ENSEMBLE.yaml")]) == EXIT_OK
    assert (tmp_path / "ex" / "CONFIG_ENSEMBLE_ensemble.svg").is_file()
    assert "cfd-plot absent" in capsys.readouterr().out


def test_cli_formats_invalides() -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["ensemble", "x.yaml", "--formats", "jpg"])


# -- mise en page ----------------------------------------------------------------------------
def _allonge(traj: Trajectoire, portee: float, hauteur: float) -> Trajectoire:
    """Le même vol, étiré vers l'Est et aplati."""
    return replace(traj, positions=traj.positions * np.array([portee, 1.0, hauteur]))


def _figure(traj: Trajectoire, maquette: Maquette, monkeypatch: pytest.MonkeyPatch, **options: object):  # type: ignore[no-untyped-def]
    """La figure construite, saisie au passage (``figure_ensemble`` ne rend que ses fichiers)."""
    vues = []
    origine = fe._mettre_en_page

    def espion(fig, ax, scene, graduations, *a, **k):  # type: ignore[no-untyped-def]
        origine(fig, ax, scene, graduations, *a, **k)
        vues.append((fig, ax, scene, graduations))

    monkeypatch.setattr(fe, "_mettre_en_page", espion)
    f = fe.figure_ensemble(traj, maquette, None, None, **options)  # type: ignore[arg-type]
    return f, *vues[0]


@pytest.mark.parametrize(("portee", "hauteur"), [(1.0, 1.0), (12.0, 0.3), (5.0, 1.0)])
def test_le_vol_occupe_la_figure(traj: Trajectoire, maquette: Maquette, monkeypatch: pytest.MonkeyPatch,
                                 portee: float, hauteur: float) -> None:
    """Haut ou long, le vol remplit la figure ; rien ne dépasse, la légende ne couvre pas la boîte."""
    f, fig, ax, _, graduations = _figure(_allonge(traj, portee, hauteur), maquette, monkeypatch)
    with cfd_plot.style_context("paper"):  # la police des mesures est celle de l'écriture
        fig.canvas.draw()
        e = graduations.emprise()
        leg = fig.legends[0].get_window_extent()
    l_px, h_px = fig.get_size_inches() * fig.dpi
    x0, y0, x1, y1 = fe._boite_px(ax)
    assert f.taille_cm[0] <= 12.0 + 1e-6 and f.taille_cm[1] <= 1.7 * 12.0 + 0.01
    assert (x1 - x0) / l_px > 0.45 and max((x1 - x0) / l_px, (y1 - y0) / h_px) > 0.7
    assert e.x0 >= -1 and e.y0 >= -1 and e.x1 <= l_px + 1 and e.y1 <= h_px + 1
    assert leg.x0 >= x1 - 1 or leg.y1 <= y0 + 1
    assert leg.x1 <= l_px + 1 and leg.y0 >= -1
    # Un vol long met sa légende dessous : à droite, elle réduisait la boîte au tiers.
    if portee == 12.0:
        assert leg.y1 <= y0 + 1 and (x1 - x0) / l_px > 0.75


def test_les_marqueurs_ne_cachent_pas_la_maquette(traj: Trajectoire, maquette: Maquette,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    from cfd_trajcast.engine.artistes_ensemble import MarqueurEvenement
    from cfd_trajcast.engine.etiquettes import se_recouvrent

    f, fig, ax, scene, _ = _figure(traj, maquette, monkeypatch)
    marqueurs = [a for a in fig.artists if isinstance(a, MarqueurEvenement)]
    assert len(marqueurs) == 3
    silhouettes = fe._rects_maquette(ax, scene, f.poses)
    demi = 2.0 * fig.dpi / 72
    rects = []
    for m in marqueurs:
        x, y = m.position_px()[1]
        rects.append((x - demi, y - demi, x + demi, y + demi))
    assert not any(se_recouvrent(r, s) for r in rects for s in silhouettes)
    assert not any(se_recouvrent(a, b) for i, a in enumerate(rects) for b in rects[i + 1:])


def test_le_plan_horizontal_est_le_plancher(traj: Trajectoire, maquette: Maquette) -> None:
    scene = fe._Scene(traj, maquette, ParametresEnsemble(), 0.0, 400)
    assert scene.sol == 0.0 == scene.haut[2]  # Bas = 0 au départ, et rien sous le plan
    for t in (0.0, 1.0, 3.744):
        tri, _ = scene.fusee(t)
        assert tri[..., 2].max() <= 0.02 * np.ptp(tri[..., 2]) + 1e-6, t  # culot posé, pas enterré


def test_png_net_en_4k(traj: Trajectoire, maquette: Maquette, tmp_path: Path) -> None:
    """En plein écran, l'image est ajustée à l'écran : elle doit en atteindre la largeur ou la hauteur."""
    from PIL import Image

    for nom, vol in (("haut", traj), ("long", _allonge(traj, 12.0, 0.3))):
        f = fe.figure_ensemble(vol, maquette, None, tmp_path / nom, formats=("png",))
        with Image.open(f.fichiers[0]) as image:
            assert image.width >= 3840 or image.height >= 2160, (nom, image.size)
    assert fe.dpi_png(4.7, 0.5) == 3840 / 4.7 // 1 + 1 and fe.dpi_png(1.0, 1.0) == fe.DPI_PNG_MAX
    assert fe.dpi_png(20.0, 15.0) == fe.DPI_PNG


def test_hauteur_max(traj: Trajectoire, maquette: Maquette) -> None:
    assert fe.figure_ensemble(traj, maquette, hauteur_max_cm=12.0).taille_cm[1] == pytest.approx(12.0, abs=0.1)
    with pytest.raises(fe.ErreurFigure, match="hauteur_max_cm"):
        fe.figure_ensemble(traj, maquette, hauteur_max_cm=1.0)
