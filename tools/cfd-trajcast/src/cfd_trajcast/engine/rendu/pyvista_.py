"""Moteur de rendu PyVista (VTK) hors écran — le seul module qui importe pyvista/vtk.

Sans écran, VTK passe par EGL : sur le GPU s'il y en a un, sinon en logiciel
(llvmpipe). OSMesa n'est pas dans la roue VTK de PyPI (bilan J0). Le module se
lance aussi comme sonde : ``python -m cfd_trajcast.engine.rendu.pyvista_ --sonde``
rend une sphère et affiche le pilote OpenGL — ``cfd-trajcast diagnostic`` l'exécute
dans un sous-processus, parce qu'une fenêtre OpenGL impossible fait planter le
processus au lieu de lever une exception.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cfd_trajcast.core import rotations as rot
from cfd_trajcast.core.camera import echelle_ensemble, ned_ensemble
from cfd_trajcast.engine.decor_ensemble import (
    construire_decor,
    melange,
    pose_maquette,
    preparer_ensemble,
    rasteriser,
    reduire,
    segments_boite,
    surechantillonnage,
    unite,
)
from cfd_trajcast.engine.effets import Ciel, composer_ciel, lueur
from cfd_trajcast.engine.jets import coques_flamme, fumee, lumiere_jets, phase_active, scintillement
from cfd_trajcast.engine.montage import Calque, poser
from cfd_trajcast.engine.scene import THEMES_ENSEMBLE, Plan, Scene
from cfd_trajcast.engine.textures import texture_damier, texture_terrain

__all__ = ["THEMES_ENSEMBLE", "MoteurPyVista", "fenetre_choisie", "sonde"]

#: Préfixe des lignes que la sonde imprime pour le diagnostic.
PREFIXE_SONDE = "SONDE:"


def fenetre_choisie() -> tuple[str | None, str]:
    """Classe de fenêtre VTK que :func:`_pv` imposera (``None`` : VTK choisit) et pourquoi.

    Sans écran, aller droit à EGL : sinon VTK essaie X d'abord et le dit en rouge.
    Un choix explicite de l'utilisateur (``VTK_DEFAULT_OPENGL_WINDOW``) prime.
    VTK ne parle qu'à X ou à EGL : ``WAYLAND_DISPLAY`` ne compte pas.
    """
    impose = os.environ.get("VTK_DEFAULT_OPENGL_WINDOW")
    if impose:
        return impose, "VTK_DEFAULT_OPENGL_WINDOW défini"
    if not os.environ.get("DISPLAY"):
        return "vtkEGLRenderWindow", "DISPLAY non défini"
    return None, f"DISPLAY={os.environ['DISPLAY']} défini"


def _pv() -> Any:
    classe, _ = fenetre_choisie()
    if classe:
        os.environ.setdefault("VTK_DEFAULT_OPENGL_WINDOW", classe)
    import pyvista as pv

    pv.OFF_SCREEN = True
    return pv


def _lignes(pv: Any, segments: NDArray[np.float64]) -> Any:
    """Segments ``(n, 2, 3)`` → un PolyData de lignes."""
    points = segments.reshape(-1, 3)
    cellules = np.hstack([np.full((len(segments), 1), 2), np.arange(len(points)).reshape(-1, 2)]).ravel()
    return pv.PolyData(points, lines=cellules)


@dataclass(frozen=True, eq=False)
class _VueEnsemble:
    """Ce qu'il faut garder d'une vue d'ensemble prête à rendre."""

    plotter: Any
    fusee: Any
    parcouru: Any
    echelle: float
    origine: NDArray[np.float64]
    sol: float
    facteur: int
    calque: Calque | None


class MoteurPyVista:
    """Rend les vues d'un plan ; un ``Plotter`` hors écran par taille d'image demandée."""

    def __init__(self, scene: Scene, plan: Plan) -> None:
        self._pv = _pv()
        self.plan = plan
        self.scene = scene
        #: Ciel peint en NumPy derrière un rendu transparent (étoiles) plutôt que par VTK.
        self._ciel_compose = scene.style.ciel_etoiles > 0
        self._plotters: dict[tuple[int, int], tuple[Any, Any, list[tuple[Any, NDArray[np.float64]]]]] = {}
        self._ensembles: dict[tuple[str, tuple[int, int]], _VueEnsemble] = {}
        self._jets: dict[tuple[int, int], dict[str, Any] | None] = {}

    def _plotter(self, taille: tuple[int, int]) -> tuple[Any, Any, list[tuple[Any, NDArray[np.float64]]]]:
        if taille in self._plotters:
            return self._plotters[taille]
        pv, scene, style = self._pv, self.scene, self.scene.style
        p = pv.Plotter(off_screen=True, window_size=taille)
        if self._ciel_compose:
            # Fond transparent : le ciel (et ses étoiles) est peint derrière, par effets.composer_ciel.
            p.set_background("black")
        elif style.ciel_haut != style.ciel_bas:
            p.set_background(style.ciel_bas, top=style.ciel_haut)
        else:
            p.set_background(style.ciel_bas)
        # Traits à l'échelle de l'image : en 4K, une grille d'un pixel disparaissait.
        trait = max(1.0, unite(*taille))
        m = scene.maquette
        faces = np.hstack([np.full((len(m.faces), 1), 3), m.faces]).ravel()
        materiau: dict[str, Any] = (
            {"pbr": True, "metallic": style.fusee_metal, "roughness": style.fusee_rugosite}
            if style.fusee_metal > 0
            # Phong : le terme ambiant garde une maquette à contre-jour lisible (en PBR, sans carte
            # d'environnement, elle devient noire).
            else {"ambient": 0.2 if style.soleil is not None else 0.0,
                  "diffuse": 0.7 if style.soleil is not None else 1.0,
                  "specular": 0.3 if style.soleil is not None else 0.4, "specular_power": 25}
        )
        fusee = p.add_mesh(pv.PolyData(m.sommets, faces), color=scene.couleur_fusee, smooth_shading=True,
                           split_sharp_edges=True, **materiau)
        # Éléments translatés à chaque image : (maillage, points en coordonnées absolues).
        mobiles: list[tuple[Any, NDArray[np.float64]]] = []
        if scene.trace is not None and style.trace:
            trace = pv.lines_from_points(scene.trace)
            p.add_mesh(trace, color="#5a6b7d", line_width=2 * trait)
            mobiles.append((trace, scene.trace))
        if style.sol == "grille" and scene.sol is not None:
            points_sol, segments = scene.sol
            lignes = np.hstack([np.full((len(segments), 1), 2), segments]).ravel()
            sol = pv.PolyData(points_sol.copy(), lines=lignes)
            p.add_mesh(sol, color=style.sol_couleur, line_width=trait)
            mobiles.append((sol, points_sol))
        elif style.sol in ("terrain", "damier", "uni") and scene.trace is not None:
            plan_sol, absolus = self._sol_texture(p)
            mobiles.append((plan_sol, absolus))
        if style.soleil is not None:
            p.remove_all_lights()
            az, el = np.radians(style.soleil[0]), np.radians(style.soleil[1])
            direction = np.array([np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)])
            soleil = pv.Light(position=tuple(direction), focal_point=(0, 0, 0), light_type="scene light",
                              intensity=style.intensite, color=style.lumiere_couleur)
            soleil.positional = False
            p.add_light(soleil)
            p.add_light(pv.Light(light_type="headlight", intensity=style.ambiance))
        self._jets[taille] = self._creer_jets(p) if scene.propulsion is not None else None
        if self._jets[taille] is not None and style.lumiere_jets > 0:
            # Lumière ponctuelle derrière la tuyère : elle éclaire le culot, la fumée et le sol au
            # décollage. Atténuation quadratique : moitié moins à une taille de maquette.
            lampe = pv.Light(light_type="scene light", intensity=0.0, color="#ffb060")
            lampe.positional = True
            lampe.cone_angle = 180
            lampe.attenuation_values = (1.0, 0.0, 1.0 / max(scene.maquette.taille, 1e-3) ** 2)
            p.add_light(lampe)
            self._jets[taille]["lampe"] = lampe  # type: ignore[index]
        if style.antialiasing != "aucun":
            # Sous EGL, VTK n'a ni FXAA ni MSAA utiles (mesuré au J4b) : seul le SSAA lisse les bords.
            p.enable_anti_aliasing("ssaa")
        self._plotters[taille] = (p, fusee, mobiles)
        return self._plotters[taille]

    def _sol_texture(self, p: Any) -> tuple[Any, NDArray[np.float64]]:
        """Grand plan texturé à z = 0 ; la texture se répète toutes les ``maille`` m."""
        pv, style = self._pv, self.scene.style
        assert self.scene.trace is not None
        horizontal = self.scene.trace[:, :2]
        centre = (horizontal.min(axis=0) + horizontal.max(axis=0)) / 2
        cote = max(40_000.0, 8 * float(np.max(np.ptp(horizontal, axis=0))))
        sol = pv.Plane(center=(centre[0], centre[1], style.sol_altitude), direction=(0, 0, 1), i_size=cote,
                       j_size=cote)
        if style.sol == "uni":
            p.add_mesh(sol, color=style.sol_couleur, ambient=0.3)
        else:
            maille = style.sol_maille or (400.0 if style.sol == "terrain" else 100.0)
            image = texture_terrain(style.sol_couleur) if style.sol == "terrain" else texture_damier(style.sol_couleur)
            sol.active_texture_coordinates = np.asarray(sol.active_texture_coordinates) * (cote / maille)
            texture = pv.Texture(image)
            texture.repeat = True
            texture.mipmap = True
            texture.interpolate = True
            if hasattr(texture, "SetMaximumAnisotropicFiltering"):
                # Le sol se voit en rasant : sans cela, les mipmaps le lissent dès le milieu de l'image.
                texture.SetMaximumAnisotropicFiltering(16.0)
            p.add_mesh(sol, texture=texture, ambient=0.3)
        return sol, np.asarray(sol.points, dtype=float).copy()

    def _creer_jets(self, p: Any) -> dict[str, Any]:
        """Acteurs des flammes (un par phase × tuyère × coque) et des fumées (un par tuyère)."""
        pv, prop = self._pv, self.scene.propulsion
        assert prop is not None
        flammes = []
        for i, phase in enumerate(prop.phases):
            if phase.jet.flamme is None:
                continue
            for n, tuyere in enumerate(prop.tuyeres):
                for coque in coques_flamme(phase.jet.flamme, prop.rayon):
                    faces = np.hstack([np.full((len(coque.faces), 1), 3), coque.faces]).ravel()
                    mesh = pv.PolyData(coque.points, faces)
                    mesh.point_data["rgba"] = coque.rgba
                    acteur = p.add_mesh(mesh, scalars="rgba", rgba=True, lighting=False,
                                        show_scalar_bar=False)
                    acteur.SetVisibility(False)
                    flammes.append((i, n, tuyere, acteur, phase.jet.flamme.scintillement))
        fumees = []
        if any(ph.jet.fumee is not None for ph in prop.phases):
            for tuyere in prop.tuyeres:
                mesh = pv.PolyData(np.zeros((2, 3)), lines=np.array([2, 0, 1]))
                mesh.point_data["rgba"] = np.zeros((2, 4), dtype=np.uint8)
                # La fumée est éclairée comme le reste : la nuit (ambiance faible), elle reste sombre
                # sauf près de la flamme, qui l'éclaire (lumiere_jets).
                ambiant = 0.55 * min(1.0, self.scene.style.ambiance / 0.25)
                p.add_mesh(mesh, scalars="rgba", rgba=True, ambient=ambiant, diffuse=0.6, specular=0.0,
                           show_scalar_bar=False)
                fumees.append((tuyere, mesh))
        # Tri des couches translucides : sans lui, un matériau PBR vu à travers la fumée ou la
        # flamme laisse des fantômes de ses ailettes (constaté au J4).
        p.enable_depth_peeling(number_of_peels=6)
        return {"flammes": flammes, "fumees": fumees}

    def _jets_image(self, k: int, taille: tuple[int, int]) -> None:
        jets = self._jets.get(taille)
        scene, plan, prop = self.scene, self.plan, self.scene.propulsion
        if jets is None or prop is None:
            return
        t = float(plan.t_vol[k])
        r = rot.vers_matrice(plan.attitudes[k])
        actives = dict(phase_active(t, prop.phases, prop.fondu))
        if "lampe" in jets:
            lumiere = lumiere_jets(t, prop.phases, prop.tuyeres, prop.rayon, prop.fondu, plan.attitudes[k])
            lampe = jets["lampe"]
            if lumiere is None:
                lampe.intensity = 0.0
            else:
                position, couleur, poids = lumiere
                lampe.position = tuple(position)
                lampe.focal_point = tuple(position + r @ np.array([-1.0, 0.0, 0.0]))
                lampe.diffuse_color = couleur
                lampe.intensity = self.scene.style.lumiere_jets * poids
        for i, n, tuyere, acteur, amplitude in jets["flammes"]:
            poids = actives.get(i, 0.0)
            acteur.SetVisibility(poids > 0.01)
            if poids <= 0.01:
                continue
            # Scintillement : la flamme s'allonge et se raccourcit, un peu plus en long qu'en large.
            k_long = scintillement(t, amplitude, graine=7 * i + n)
            echelle = np.diag([k_long, 1 + 0.3 * (k_long - 1), 1 + 0.3 * (k_long - 1)])
            m = np.eye(4)
            m[:3, :3] = r @ echelle * poids ** 0.5
            m[:3, 3] = r @ tuyere
            acteur.user_matrix = m
            acteur.GetProperty().SetOpacity(poids)
        if scene.trace is None or scene.trace_t is None or scene.trace_attitudes is None:
            return
        vide = None
        for n, (tuyere, mesh) in enumerate(jets["fumees"]):
            ligne = fumee(t, scene.trace_t, scene.trace, scene.trace_attitudes, tuyere, prop.rayon,
                          prop.phases, prop.fondu, plan.positions[k], plan.attitudes[k], graine=n)
            if ligne is None:
                if vide is None:
                    vide = self._pv.PolyData(np.zeros((2, 3)), lines=np.array([2, 0, 1]))
                    vide.point_data["rgba"] = np.zeros((2, 4), dtype=np.uint8)
                mesh.copy_from(vide)
                continue
            points, rayons, rgba = ligne
            poly = self._pv.lines_from_points(points)
            poly.point_data["rayon"] = rayons
            poly.point_data["rgba"] = rgba
            tube = poly.tube(scalars="rayon", absolute=True, n_sides=20, capping=False)
            tube.set_active_scalars("rgba")
            mesh.copy_from(tube)

    def _plotter_ensemble(self, nom: str, taille: tuple[int, int]) -> _VueEnsemble:
        """Vue d'ensemble : scène en coordonnées NED (classique ou locale), caméra fixe.

        Rendue ``facteur`` fois plus grande puis réduite (anticrénelage) ; les textes sont un
        calque 2D posé avant la réduction (:mod:`cfd_trajcast.engine.decor_ensemble`).
        """
        cle = (nom, taille)
        if cle in self._ensembles:
            return self._ensembles[cle]
        pv, scene = self._pv, self.scene
        if scene.trace is None or scene.trace_t is None:
            raise ValueError("la vue d'ensemble demande le tracé du vol dans la scène")
        params = self.plan.ensembles[nom]
        facteur = surechantillonnage(taille)
        rendu = (taille[0] * facteur, taille[1] * facteur)
        e = preparer_ensemble(scene, params, rendu)
        u = unite(*rendu)
        p = pv.Plotter(off_screen=True, window_size=rendu)
        th = THEMES_ENSEMBLE[scene.style.ensemble_theme]
        p.set_background(th["fond"])
        boite, trace, origine = e.boite, e.trace, e.origine
        mini, maxi, bas_sol = boite.bas, boite.haut, boite.sol
        # Plan horizontal : le plancher de la boîte. Sans éclairage : c'est un aplat, et VTK
        # l'assombrissait (sa normale regarde vers le bas).
        p.add_mesh(pv.Plane(center=((mini[0] + maxi[0]) / 2, (mini[1] + maxi[1]) / 2, bas_sol),
                            direction=(0, 0, 1), i_size=maxi[0] - mini[0], j_size=maxi[1] - mini[1]),
                   color=th["sol"], opacity=0.7, lighting=False)
        # Boîte graduée : grilles des faces du fond (le vol passe devant), puis les douze arêtes.
        grilles, aretes = segments_boite(boite, e.camera.position)
        if len(grilles):
            p.add_mesh(_lignes(pv, grilles), color=melange(th["grille"], th["fond"], 0.30),
                       line_width=max(1, round(1.0 * u)))
        p.add_mesh(_lignes(pv, aretes), color=melange(th["grille"], th["fond"], 0.75), line_width=max(1, round(1.5 * u)))
        au_sol = trace.copy()
        au_sol[:, 2] = bas_sol
        p.add_mesh(pv.lines_from_points(au_sol), color=th["trace_sol"], line_width=max(1, round(1.6 * u)))
        p.add_mesh(pv.lines_from_points(trace), color=th["trace"], line_width=max(1, round(2.2 * u)), opacity=0.6)
        parcouru = pv.lines_from_points(trace[:2])
        p.add_mesh(parcouru, color=th["parcouru"], line_width=max(2, round(4.5 * u)))
        m = scene.maquette
        echelle = echelle_ensemble(scene.trace, m.taille, params)
        faces = np.hstack([np.full((len(m.faces), 1), 3), m.faces]).ravel()
        fusee = p.add_mesh(pv.PolyData(m.sommets, faces), color=th["fusee"], smooth_shading=True,
                           split_sharp_edges=True)
        c = p.camera
        cam = e.camera
        c.position, c.focal_point, c.up = tuple(cam.position), tuple(cam.vise), tuple(cam.haut)
        c.view_angle = cam.champ
        calque = rasteriser(construire_decor(e, scene.style.ensemble_theme, echelle=echelle), *rendu)
        self._ensembles[cle] = _VueEnsemble(p, fusee, parcouru, echelle, origine, boite.sol, facteur, calque)
        return self._ensembles[cle]

    def _image_ensemble(self, k: int, nom: str, taille: tuple[int, int]) -> NDArray[np.uint8]:
        vue = self._plotter_ensemble(nom, taille)
        plan, scene = self.plan, self.scene
        t = float(plan.t_vol[k])
        assert scene.trace is not None and scene.trace_t is not None
        dedans = scene.trace_t <= t
        points = ned_ensemble(np.vstack([scene.trace[dedans], plan.positions[k]]), vue.origine)
        if len(points) < 2:
            points = np.vstack([points, points])
        vue.parcouru.copy_from(self._pv.lines_from_points(points))
        matrice = np.eye(4)
        matrice[:3, :3], matrice[:3, 3] = pose_maquette(
            scene.maquette.sommets, ned_ensemble(plan.positions[k], vue.origine), plan.attitudes[k], vue.echelle, vue.sol)
        vue.fusee.user_matrix = matrice
        vue.plotter.renderer.ResetCameraClippingRange()
        vue.plotter.render()
        image = np.array(np.asarray(vue.plotter.screenshot(return_img=True), dtype=np.uint8)[..., :3])
        attendu = (taille[1] * vue.facteur, taille[0] * vue.facteur)
        if image.shape[:2] != attendu:
            raise RuntimeError(f"vue d'ensemble : image rendue {image.shape[1]}×{image.shape[0]}, "
                               f"attendu {attendu[1]}×{attendu[0]}")
        if vue.calque is not None:
            poser(image, vue.calque)
        return np.ascontiguousarray(reduire(image, vue.facteur))

    def image(self, k: int, vue: str | None = None, taille: tuple[int, int] | None = None) -> NDArray[np.uint8]:
        """Image ``k`` vue par ``vue`` (la première par défaut), RGB ``(hauteur, largeur, 3)``."""
        plan = self.plan
        nom = vue if vue is not None else next(iter(plan.cameras))
        if nom in plan.ensembles:
            return self._image_ensemble(k, nom, taille or (plan.largeur, plan.hauteur))
        cam = plan.cameras[nom]
        p, fusee, mobiles = self._plotter(taille or (plan.largeur, plan.hauteur))
        origine = plan.positions[k]
        matrice = np.eye(4)
        matrice[:3, :3] = rot.vers_matrice(plan.attitudes[k])
        fusee.user_matrix = matrice
        # Origine flottante : tout est translaté pour que la fusée reste en (0, 0, 0).
        for maillage, absolus in mobiles:
            maillage.points = absolus - origine
        self._jets_image(k, taille or (plan.largeur, plan.hauteur))
        c = p.camera
        c.position = tuple(cam.decalage[k])
        c.focal_point = tuple(cam.visee[k])
        c.up = tuple(cam.haut[k])
        c.view_angle = float(cam.champ[k])
        # Plans de découpe : la fusée est à |decalage| de la caméra ; une caméra embarquée en est
        # tout près, une caméra au sol à des kilomètres (précision du tampon de profondeur).
        distance = float(np.linalg.norm(cam.decalage[k]))
        longueur = self.scene.maquette.taille
        c.clipping_range = (max(0.01, 0.05 * (distance - longueur)), distance + 1e5)
        p.render()
        style = self.scene.style
        if self._ciel_compose:
            rgba = np.asarray(p.screenshot(return_img=True, transparent_background=True), dtype=np.uint8)
            camera = (cam.decalage[k], cam.visee[k], cam.haut[k], float(cam.champ[k]))
            image = composer_ciel(rgba, Ciel(style.ciel_haut, style.ciel_bas, style.ciel_etoiles),
                                  camera=camera, t=float(plan.t_vol[k]))
        else:
            image = np.ascontiguousarray(np.asarray(p.screenshot(return_img=True), dtype=np.uint8)[..., :3])
        return lueur(image, style.lueur)

    def fermer(self) -> None:
        """Libère les contextes OpenGL."""
        for p, _, _ in self._plotters.values():
            p.close()
        for vue in self._ensembles.values():
            vue.plotter.close()
        self._plotters.clear()
        self._ensembles.clear()

    def __enter__(self) -> MoteurPyVista:
        return self

    def __exit__(self, *exc: object) -> None:
        self.fermer()


def _etape(nom: str) -> None:
    print(PREFIXE_SONDE, "etape", nom, flush=True)


def sonde() -> int:
    """Rend une sphère 64×64 ; imprime le pilote OpenGL et si l'image est non vide.

    Chaque étape est annoncée *avant* d'être tentée, sortie vidée : un plantage
    (signal) ne laisse rien d'autre au diagnostic pour dire où il a eu lieu.
    """
    _etape("import")
    pv = _pv()
    _etape("fenetre")
    p = pv.Plotter(off_screen=True, window_size=(64, 64))
    p.add_mesh(pv.Sphere(), color="red")
    _etape("rendu")
    image = np.asarray(p.screenshot(return_img=True))
    for ligne in p.ren_win.ReportCapabilities().splitlines():
        if "renderer string" in ligne or "version string" in ligne:
            print(PREFIXE_SONDE, ligne.strip())
    print(PREFIXE_SONDE, "classe", p.ren_win.GetClassName())
    print(PREFIXE_SONDE, "image", "non vide" if image.std() > 1 else "vide")
    p.close()
    return 0 if image.std() > 1 else 1


if __name__ == "__main__":
    if "--sonde" in sys.argv:
        sys.exit(sonde())
