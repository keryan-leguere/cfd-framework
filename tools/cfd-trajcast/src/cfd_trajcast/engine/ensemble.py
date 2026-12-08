"""``VueEnsemble`` : la vue d'ensemble seule — schéma SVG du vol entier, ou vidéo complète.

::

    vue = VueEnsemble.depuis_yaml("CONFIG_ENSEMBLE.yaml")
    vue.figure("vol")                # figure paper : vol.pdf, vol.svg, vol.png (Matplotlib + cfd-plot)
    vue.animer("vol_anime.mp4")      # la même figure animée : vidéo sans rendu 3D
    vue.svg("vol.svg")               # schéma SVG maison, sans aucune dépendance (≈ 0,1 s)
    vue.rendre("vol.mp4")            # la vue d'ensemble rendue en 3D (PyVista), tout le vol
    vue.image(40.5, "apogee.png")    # une image de cette vidéo

Les réglages de la vue (azimut, élévation, cadrage, agrandissement de la maquette)
sont ceux de la première vue ``mode: ensemble`` du fichier (ou de celle nommée par
``vue=``), à défaut ceux par défaut : n'importe quelle configuration convient, même
sans vue d'ensemble. Le schéma SVG et la vidéo partagent caméra, boîte graduée,
agrandissement et couleurs (``style.ensemble``).

La vidéo est un :class:`~cfd_trajcast.engine.pipeline.Film` à une seule vue : la
cadence et l'encodage (``video``), l'habillage (``montage``, ``etude``) et la télémétrie
du fichier sont repris, mais **tout le vol** est montré (``video.de``/``video.a``
ignorés, sauf ``de``/``a`` explicites) ; la télémétrie, si le fichier en a une, va dans
une bande à droite. Le moteur est toujours PyVista : c'est lui qui dessine la vue
d'ensemble. **Pas de logo** : la vue d'ensemble est un document, pas une vitrine
(``logo=True`` le remet).

**Format automatique** (``resolution`` de la vue, ``auto`` par défaut) : la hauteur est
celle de ``video.resolution``, la largeur celle que demande le vol — boîte graduée,
graduations, titres et étiquettes compris (:func:`~cfd_trajcast.engine.decor_ensemble.
largeur_naturelle`), plus la bande de télémétrie. Un vol presque vertical donne une
image haute et étroite au lieu d'une colonne perdue dans un 16:9 ; un vol plus large que
``video.resolution`` garde cette largeur et perd de la hauteur (la moitié au plus).
``resolution: video`` reprend ``video.resolution`` telle quelle, ``[l, h]`` l'impose.
La vidéo animée sans rendu 3D (:meth:`VueEnsemble.animer`) suit la même règle.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cfd_trajcast.core.camera import ParametresEnsemble
from cfd_trajcast.core.disposition import TELEMETRIE, Disposition
from cfd_trajcast.core.temps import instants_de_vol
from cfd_trajcast.data.configuration import (
    ConfigMontage,
    ConfigStyle,
    ConfigTelemetrie,
    Configuration,
    ConfigVideo,
    Etude,
    charger_configuration,
)
from cfd_trajcast.data.maquette import Maquette
from cfd_trajcast.data.trajectoire import Trajectoire
from cfd_trajcast.engine.decor_ensemble import largeur_naturelle
from cfd_trajcast.engine.figure_ensemble import (
    FORMATS_FIGURE,
    AnimationEnsemble,
    FigureEnsemble,
    animation_ensemble,
    figure_ensemble,
)
from cfd_trajcast.engine.pipeline import Film, Progression, ResultatRendu, video_apercu
from cfd_trajcast.engine.scene import construire_scene
from cfd_trajcast.engine.schema_ensemble import Schema, schema_ensemble

__all__ = ["NOM_VUE", "PART_TELEMETRIE", "VueEnsemble"]

#: Nom de la vue dans la vidéo (et de son étiquette, si ``montage.etiquettes_vues``).
NOM_VUE = "ensemble"
#: Largeur de la bande de télémétrie en format automatique, en fraction de la hauteur
#: (celle de la bande « droite » d'un 16:9 : 0,28 × 1920 ≈ 0,5 × 1080).
PART_TELEMETRIE = 0.5


def _pair(v: float) -> int:
    return max(16, round(v / 2) * 2)


def _montage_vue_unique(montage: ConfigMontage, *, telemetrie: bool, logo: bool = False) -> ConfigMontage:
    """Habillage de la vidéo à une vue : sans logo (sauf ``logo``) ; avec la télémétrie en bande
    à droite sur toute la hauteur, rien ne doit s'y poser — un logo prévu à droite passe à
    gauche, et les bandeaux d'événements aussi."""
    if not logo:
        montage = replace(montage, logo=None)
    if not telemetrie:
        return montage
    bandeaux = montage.coin_bandeaux
    if bandeaux.endswith("droite"):
        bandeaux = bandeaux.replace("droite", "gauche")
    logo_ = montage.logo
    if logo_ is not None and logo_.coin.endswith("droite"):
        logo_ = replace(logo_, coin=logo_.coin.replace("droite", "gauche"))
    if logo_ is not None and bandeaux == logo_.coin:
        bandeaux = bandeaux.replace("haut", "bas") if bandeaux.startswith("haut") else bandeaux.replace("bas", "haut")
    return replace(montage, logo=logo_, coin_bandeaux=bandeaux)


class VueEnsemble:
    """La vue d'ensemble d'un vol, en schéma SVG ou en vidéo."""

    def __init__(
        self,
        trajectoire: Trajectoire,
        maquette: Maquette,
        *,
        parametres: ParametresEnsemble | None = None,
        style: ConfigStyle | None = None,
        etude: Etude | None = None,
        video: ConfigVideo | None = None,
        montage: ConfigMontage | None = None,
        telemetrie: ConfigTelemetrie | None = None,
    ) -> None:
        self.trajectoire = trajectoire
        self.maquette = maquette
        self.parametres = parametres or ParametresEnsemble()
        self.style = style or ConfigStyle()
        self.etude = etude or Etude()
        self.video = video or ConfigVideo()
        # Une seule vue : son étiquette ne dirait rien.
        self.montage = replace(montage, etiquettes_vues=False) if montage is not None else \
            ConfigMontage(titre_debut=0, generique_fin=0, etiquettes_vues=False)
        self.telemetrie = telemetrie

    @classmethod
    def depuis_configuration(cls, cfg: Configuration, *, vue: str | None = None,
                             utiliser_cache: bool = True) -> VueEnsemble:
        """Depuis un fichier déjà chargé ; ``vue`` : nom d'une vue ``mode: ensemble``."""
        ensembles = [(nom, p) for nom, p in cfg.vues if isinstance(p, ParametresEnsemble)]
        if vue is not None:
            choisies = [p for nom, p in ensembles if nom == vue]
            if not choisies:
                raise ValueError(f"vue « {vue} » : pas de vue `mode: ensemble` de ce nom ; vues d'ensemble : "
                                 f"{', '.join(nom for nom, _ in ensembles) or 'aucune'}")
            parametres = choisies[0]
        else:
            parametres = ensembles[0][1] if ensembles else ParametresEnsemble()
        return cls(cfg.trajectoire.charger(utiliser_cache=utiliser_cache),
                   Maquette.depuis_declaration(cfg.maquette), parametres=parametres, style=cfg.style,
                   etude=cfg.etude, video=cfg.video, montage=cfg.montage, telemetrie=cfg.telemetrie)

    @classmethod
    def depuis_yaml(cls, chemin: str | Path, *, vue: str | None = None,
                    utiliser_cache: bool = True) -> VueEnsemble:
        """Charge un fichier de configuration (n'importe lequel : la vue d'ensemble est optionnelle)."""
        return cls.depuis_configuration(charger_configuration(chemin), vue=vue, utiliser_cache=utiliser_cache)

    # -- schéma SVG ------------------------------------------------------------------------
    def schema(self, *, taille: int = 1600, poses: int | Sequence[float | str] | None = None,
               titre: str | None = None, sous_titre: str | None = None, theme: str | None = None) -> Schema:
        """Le schéma SVG en mémoire (voir :func:`~cfd_trajcast.engine.schema_ensemble.schema_ensemble`).

        ``titre``/``sous_titre`` : ceux de l'étude par défaut, ``""`` pour aucun ;
        ``theme`` : ``clair``/``sombre``, par défaut ``style.ensemble``.
        """
        return schema_ensemble(
            self.trajectoire, self.maquette, self.parametres,
            theme=theme or self.style.ensemble_theme, sol_altitude=self.style.sol_altitude,
            taille=taille, poses=poses,
            titre=self.etude.titre if titre is None else titre,
            sous_titre=self.etude.sous_titre if sous_titre is None else sous_titre,
        )

    def svg(self, chemin: str | Path, *, taille: int = 1600, poses: int | Sequence[float | str] | None = None,
            titre: str | None = None, sous_titre: str | None = None, theme: str | None = None) -> Schema:
        """Écrit le schéma SVG du vol entier ; aucun rendu 3D."""
        return self.schema(taille=taille, poses=poses, titre=titre, sous_titre=sous_titre,
                           theme=theme).ecrire(chemin)

    # -- figure paper et vidéo sans rendu ----------------------------------------------------
    def figure(self, chemin: str | Path, *, formats: Sequence[str] = FORMATS_FIGURE, largeur_cm: float = 12.0,
               poses: int | Sequence[float | str] | None = None, projection: str = "ortho",
               titre: str = "", legende: bool = True) -> FigureEnsemble:
        """Figure paper (Matplotlib + cfd-plot) : ``chemin``.pdf/.svg/.png.

        Sans titre par défaut (il va dans la légende de l'article) ; la légende proposée
        est rendue dans ``FigureEnsemble.legende``.
        """
        return figure_ensemble(self.trajectoire, self.maquette, self.parametres, chemin,
                               sol_altitude=self.style.sol_altitude, poses=poses, largeur_cm=largeur_cm,
                               formats=formats, projection=projection, titre=titre, legende=legende)

    def animer(self, chemin: str | Path, *, de: float | None = None, a: float | None = None,
               apercu: bool = False, duree: float | None = None, vitesse: float | None = None,
               resolution: tuple[int, int] | None = None, titre: str | None = None,
               progression: Progression | None = None, processus: int | None = None,
               ips: float | None = None) -> AnimationEnsemble:
        """La figure animée en MP4, **sans rendu 3D** (ni OpenGL ni GPU), tout le vol par défaut.

        Cadence, vitesse/durée et ralentis viennent de ``video`` comme pour :meth:`rendre`, le
        format de ``resolution`` (argument, sinon celle de la vue : auto par défaut) ;
        ``ips`` impose la cadence (elle prime sur l'aperçu) ; ``processus`` : convention de
        :mod:`~cfd_trajcast.engine.parallele` (tous les cœurs par défaut) ; ``titre`` :
        celui de l'étude par défaut, ``""`` pour aucun.
        """
        video = replace(self.video, de=None, a=None)
        ajuster = resolution is None and self.parametres.resolution is None
        if resolution is not None:
            video = replace(video, resolution=resolution)
        elif isinstance(self.parametres.resolution, tuple):
            video = replace(video, resolution=self.parametres.resolution)
        if duree is not None or vitesse is not None:
            video = replace(video, duree=duree, vitesse=vitesse, ralentis=() if duree is not None else video.ralentis)
        if apercu:
            video = video_apercu(video)
        if ips is not None:
            if not ips > 0:
                raise ValueError(f"ips = {ips:g} : une cadence positive (images par seconde)")
            video = replace(video, ips=float(ips))
        traj = self.trajectoire
        t0 = float(traj.t[0]) if de is None else float(de)
        t1 = float(traj.t[-1]) if a is None else float(a)
        if not traj.t[0] <= t0 < t1 <= traj.t[-1]:
            raise ValueError(f"intervalle [{t0:g} ; {t1:g}] s : croissant et dans le vol "
                             f"[{traj.t[0]:g} ; {traj.t[-1]:g}] s")
        base = (t1 - t0) / video.duree if video.duree is not None else (video.vitesse or 1.0)
        instants = instants_de_vol(t0, t1, video.ips, base, video.ralentis, video.transition_ralenti)
        return animation_ensemble(traj, self.maquette, self.parametres, chemin, instants, ips=video.ips,
                                  resolution=video.resolution, sol_altitude=self.style.sol_altitude,
                                  titre=self.etude.titre if titre is None else titre, crf=video.crf,
                                  progression=progression, ajuster=ajuster, processus=processus)

    # -- vidéo -------------------------------------------------------------------------------
    def taille_auto(self, *, telemetrie: bool, reference: tuple[int, int] | None = None) -> tuple[int, int]:
        """Format automatique : (largeur, hauteur) de la vidéo à une vue dans le cadre
        ``reference`` (``video.resolution`` par défaut), télémétrie comprise ou non."""
        largeur_ref, hauteur_ref = reference or self.video.resolution
        scene = construire_scene(self.trajectoire, self.maquette, self.style)
        rapport = largeur_naturelle(scene, self.parametres, hauteur_ref) / hauteur_ref
        if telemetrie:
            rapport += PART_TELEMETRIE
        if rapport * hauteur_ref <= largeur_ref:
            return _pair(rapport * hauteur_ref), _pair(hauteur_ref)
        # Plus large que le cadre : sa largeur, et la hauteur qui va avec (la moitié au moins).
        return _pair(largeur_ref), _pair(max(largeur_ref / rapport, hauteur_ref / 2))

    def film(self, *, telemetrie: bool | None = None, resolution: tuple[int, int] | None = None,
             duree: float | None = None, vitesse: float | None = None, logo: bool = False) -> Film:
        """Le :class:`Film` à une vue qui rend la vue d'ensemble.

        ``telemetrie`` : bande de télémétrie à droite (None : si le fichier en configure une).
        ``resolution`` : format imposé (sinon celui de la vue : auto par défaut, voir le
        module). ``duree`` (s de vidéo pour tout le vol) et ``vitesse`` (s de vol par s de
        vidéo) remplacent ceux de ``video`` et s'excluent. ``logo`` : garder celui du fichier.
        """
        avec_telemetrie = self.telemetrie is not None if telemetrie is None else telemetrie
        if avec_telemetrie and self.telemetrie is None:
            config_telemetrie: ConfigTelemetrie | None = ConfigTelemetrie()
        else:
            config_telemetrie = self.telemetrie if avec_telemetrie else None
        video = replace(self.video, de=None, a=None)
        choix = self.parametres.resolution
        if resolution is not None:
            video = replace(video, resolution=resolution)
        elif isinstance(choix, tuple):
            video = replace(video, resolution=choix)
        if duree is not None or vitesse is not None:
            video = replace(video, duree=duree, vitesse=vitesse, ralentis=() if duree is not None else video.ralentis)
        if resolution is None and choix is None:
            largeur, hauteur = self.taille_auto(telemetrie=avec_telemetrie)
            video = replace(video, resolution=(largeur, hauteur))
            if avec_telemetrie:
                part = 1.0 - min(0.9, PART_TELEMETRIE * hauteur / largeur)
                disposition = Disposition(type="libre", libres=((NOM_VUE, (0.0, 0.0, part, 1.0)),
                                                                (TELEMETRIE, (part, 0.0, 1.0 - part, 1.0))))
            else:
                disposition = Disposition(type="unique", principale=NOM_VUE)
        else:
            disposition = Disposition(type="unique", principale=NOM_VUE,
                                      telemetrie="droite" if avec_telemetrie else "aucune")
        montage = _montage_vue_unique(self.montage, telemetrie=avec_telemetrie, logo=logo)
        return Film(self.trajectoire, self.maquette, video=video, vues={NOM_VUE: self.parametres},
                    disposition=disposition, telemetrie=config_telemetrie, montage=montage,
                    etude=self.etude, style=self.style)

    def rendre(self, chemin: str | Path, *, de: float | None = None, a: float | None = None,
               apercu: bool = False, processus: int | None = None, progression: Progression | None = None,
               telemetrie: bool | None = None, resolution: tuple[int, int] | None = None,
               duree: float | None = None, vitesse: float | None = None, ips: float | None = None,
               logo: bool = False) -> ResultatRendu:
        """La vidéo MP4 de la vue d'ensemble, tout le vol par défaut (``de``/``a`` pour une partie).

        ``processus`` : tous les cœurs par défaut (:mod:`~cfd_trajcast.engine.parallele`) ;
        ``ips`` : cadence imposée (sinon ``video.ips``, 15 au plus en aperçu).
        """
        film = self.film(telemetrie=telemetrie, resolution=resolution, duree=duree, vitesse=vitesse, logo=logo)
        return film.rendre(chemin, de=de, a=a, apercu=apercu, processus=processus, progression=progression,
                           ips=ips)

    def image(self, t: float, chemin: str | Path | None = None, *, apercu: bool = False,
              telemetrie: bool | None = None, resolution: tuple[int, int] | None = None,
              logo: bool = False) -> NDArray[np.uint8]:
        """L'image de la vidéo à l'instant de vol ``t`` (PNG si ``chemin``)."""
        return self.film(telemetrie=telemetrie, resolution=resolution, logo=logo).image(t, chemin, apercu=apercu)
