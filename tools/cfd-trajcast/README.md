# cfd-trajcast

Transforme une simulation de vol (fusée, avion, tout engin : trajectoire + attitude)
et sa CAO en vidéo de présentation : rendu 3D, flammes et fumées par phases,
télémétrie animée, titres, MP4.
100 % pip, Linux, Python ≥ 3.9.

**État : jalon J6 (feuille de route terminée)** — conventions, lecture de la trajectoire et de la CAO,
validation (`cfd-trajcast check`), rendu MP4 (`cfd-trajcast rendre`) avec
plusieurs vues simultanées (vue d'ensemble NED, poursuite, sol, embarquée), enchaînements de
dispositions, panneau de télémétrie, titre, bandeaux d'événements et logo.
Style « conférence » (ciel, terrain, soleil, anticrénelage), jets par phases
(flammes évasées, fumées, plusieurs tuyères), caméras orbite et à images clés,
ralentis, générateur de trajectoires par manœuvres et scénarios avion / panne /
fusée bi-étage (`01_EXEMPLE/SCENARIOS/`). Lecture directe d'une simulation RocketPy
(événements compris), cache disque, rendu parallèle par tronçons, export CSV. 4K,
préréglage `nuit` (ciel étoilé, lueur, flammes qui éclairent la scène), moteur
Blender optionnel (bpy : EEVEE ou Cycles), CI.

## Installation

```bash
cd tools/cfd-trajcast
pip install -e .                # noyau : lecture et analyse de lots de trajectoires (sans rendu)
pip install -e ".[rendu]"       # [rendu] : vidéo, images, CAO (pyvista, vtk, trimesh, ffmpeg)
pip install -e ".[step]"        # [step] : lecture des STEP (cascadio / OpenCASCADE)
pip install -e ".[rocketpy]"    # [rocketpy] : simulations RocketPy (Python ≥ 3.10)
pip install -e ".[blender]"     # [blender] : moteur Blender (bpy 5.x : Python 3.13)
pip install -e ".[dev]"         # tests, ruff, mypy
```

### Machine sans réseau (air-gap)

Contrairement aux autres paquets de `tools/`, `pip install --no-deps` **ne suffit pas** :
cfd-trajcast importe des bibliothèques compilées rarement présentes (VTK, ffmpeg, OpenCASCADE).
Elles sont livrées en roues pour **Python 3.9, Linux x86_64, glibc ≥ 2.28** (RHEL/Rocky 8) :
15 fichiers, 167 Mo, `SHA256SUMS` joint, publiés dans la release GitHub
[`cfd-trajcast-roues-py39`](https://github.com/keryan-leguere/cfd-framework/releases/tag/cfd-trajcast-roues-py39)
(`gh release download cfd-trajcast-roues-py39 -D WHEELS_PY39` sur une machine connectée).

| Roue | Rôle |
|---|---|
| `vtk` 9.5.2 (108 Mo) | moteur 3D de la vidéo |
| `pyvista` 0.46.5, `scooby`, `pooch` + `requests`, `urllib3`, `idna`, `certifi`, `charset_normalizer`, `platformdirs`, `typing_extensions` | pilotage de VTK |
| `imageio_ffmpeg` 0.6.0 (29 Mo, contient le binaire ffmpeg), `imageio` | encodage MP4 — importé dès `import cfd_trajcast` |
| `trimesh` 4.12.2 | lecture STL/OBJ/GLB |
| `cascadio` 0.1.1 (28 Mo) | lecture STEP (facultatif si la CAO est en STL) |

Sont supposés **déjà installés** : `numpy`, `pandas`, `matplotlib`, `pillow`, `pyyaml`, `rich`.

1. Vérifier la cible (les roues compilées en dépendent exactement) :

   ```bash
   python3 -VV        # attendu : Python 3.9.x
   ldd --version      # 1re ligne : glibc ≥ 2.28 (RHEL/Rocky 8 : 2.28)
   python3 -c "import platform; print(platform.libc_ver(), platform.machine())"   # (glibc, 2.28+), x86_64
   python3 -c "import numpy, pandas, matplotlib, PIL, yaml, rich"   # les paquets « standard » sont là ?
   ```

2. Installer, sans réseau :

   ```bash
   cd WHEELS_PY39 && sha256sum -c SHA256SUMS && cd ..
   python3 -m pip install --no-index --find-links WHEELS_PY39 \
       vtk pyvista trimesh imageio imageio-ffmpeg cascadio
   python3 -m pip install --no-deps --no-build-isolation tools/cfd-trajcast
   python3 -m pip check
   ```

   Interface (`cfd-trajcast gui`) : `python3 -m pip install --no-index --find-links WHEELS_PY39
   PyQt5 pyvistaqt` et `python3 -m pip install tools/cfd-plot` (`00_DOC/09_INTERFACE.md`).

3. Lanceur en `#!/usr/bin/env python3` et complétion bash (pour tous les paquets de
   `tools/`) : `python3 tools/installation/installer_lanceurs.py`, à relancer après
   chaque `pip install`.
4. Vérifier le rendu : `cfd-trajcast diagnostic` (ou `python3 -m cfd_trajcast diagnostic`).
   La vidéo demande aussi, **hors pip**, `libEGL` + Mesa (paquets `mesa-libEGL mesa-dri-drivers`
   sur RHEL 8) ou un serveur X / `xvfb-run`. Le schéma SVG (`cfd-trajcast ensemble`) n'en a pas
   besoin.

**Mettre à jour une seule bibliothèque** (une roue plus récente téléchargée à part, ici
pyvista) : donner le chemin de la roue elle-même — remplacer le nom par celui du fichier
téléchargé —, et le dossier des roues pour ses dépendances, toujours sans réseau.

```bash
python3 -m pip install --upgrade --no-index --find-links WHEELS_PY39 \
    WHEELS_PY39/pyvista-0.46.5-py3-none-any.whl
python3 -m pip check                  # dépendances cohérentes ?
python3 -c "import pyvista, vtk; print(pyvista.__version__, vtk.__version__)"
cfd-trajcast diagnostic               # le rendu marche toujours ?
```

`--upgrade` remplace la version installée ; ajouter `--force-reinstall --no-deps` pour
réinstaller la même version (roue corrompue) sans toucher aux dépendances. Une roue de VTK
se met à jour de la même façon (`WHEELS_PY39/vtk-9.5.2-cp39-cp39-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`) ;
le texte des graduations de la vue d'ensemble ne dépend plus de VTK (décor 2D dessiné à
part), sa netteté est donc la même avec VTK 9.5 qu'avec 9.6 et plus.

Le lot se refait sur une machine connectée avec `outils/telecharger_roues_py39.sh` (il faut un
interpréteur 3.9 : avec un autre, `pip download --python-version 3.9` évalue les conditions
`python_version < "3.10"` avec la mauvaise version et oublie des dépendances).

## En cinq lignes

```python
from cfd_trajcast import Film, Maquette, Trajectoire

traj = Trajectoire.depuis_csv("vol.csv", repere="NED", attitude={"type": "euler", "sequence": "ZYX"})
fusee = Maquette.depuis_fichier("fusee.step", axe_nez="-X", axe_haut="+Z", longueur_attendue=2.87)
Film(traj, fusee).rendre("vol.mp4")
```

La vue d'ensemble seule — figure paper du vol entier, sa version animée (aucune des deux
n'a besoin de rendu 3D), schéma SVG sans dépendance, ou vidéo rendue :

```python
from cfd_trajcast import VueEnsemble

vue = VueEnsemble.depuis_yaml("CONFIG_ENSEMBLE.yaml")   # n'importe quelle configuration
vue.figure("vol")                                       # vol.pdf/.svg/.png, style paper de cfd-plot
vue.animer("vol_anime.mp4")                             # la figure animée, ni OpenGL ni GPU
vue.svg("vol.svg")                                      # schéma maison, ≈ 0,1 s
vue.rendre("vol_ensemble.mp4")                          # rendue en 3D (PyVista), tout le vol
```

La vue d'ensemble est en NED local : Bas = 0 au point de départ, et le plan horizontal
sous le vol. `repere: ned` dans la vue revient au NED classique (`00_DOC/08_FIGURE_ET_ANIMATION.md`).

## En ligne de commande

```bash
cfd-trajcast diagnostic         # rendu hors écran possible ? ffmpeg ? extras ? interface ?
cfd-trajcast gui CONFIG_GUI.yaml   # interface : naviguer dans le vol, télémétrie, repères, vent
cfd-trajcast exemple ex/        # AIM-9 + vol de référence analytique
cd ex && cfd-trajcast check CONFIG.yaml
cfd-trajcast rendre CONFIG.yaml --apercu
cfd-trajcast rendre CONFIG_MULTIVUES.yaml --apercu   # 3 vues + télémétrie + habillage
cfd-trajcast rendre CONFIG_ENSEMBLE.yaml --apercu    # vue d'ensemble NED + 3 zooms
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml           # figure paper du vol entier (PDF, SVG, PNG)
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --video --sans-rendu --apercu   # … animée, sans rendu 3D
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --video --apercu   # … ou rendue en 3D (PyVista)
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --schema  # schéma SVG maison (sans cfd-plot)
python vue_ensemble.py [--sans-rendu]                # la même chose depuis Python
cfd-trajcast vent CONFIG_GUI.yaml --video --apercu   # roses Nord/Est du vent + profil vertical, et leur vidéo
python figures_vent.py                               # la même chose depuis Python
cfd-trajcast rendre CONFIG_VIRAGE.yaml --apercu      # style conférence, images clés, ralentis
bash SCENARIOS/RUN_SCENARIOS.sh                      # avion, panne en spirale, fusée bi-étage
cfd-trajcast image CONFIG.yaml --t 12.5
cd ROCKETPY && cfd-trajcast rendre CONFIG_ROCKETPY.yaml --apercu   # vol RocketPy (≥ 3.10)
cfd-trajcast rendre CONFIG.yaml -j 4                 # 4 processus (défaut -2 : tous les cœurs sauf un)
cfd-trajcast rendre CONFIG.yaml --ips 60             # 60 images/s (défaut : video.ips du YAML)
cfd-trajcast exporter CONFIG.yaml                    # trajectoire lue → CSV (ENU, quaternion)
cfd-trajcast rendre SCENARIOS/FUSEE_NUIT_4K.yaml     # 4K, de nuit
cfd-trajcast rendre SCENARIOS/FUSEE_NUIT_BLENDER.yaml   # moteur Blender (bpy)
```

Codes de retour : 0 succès, 1 entrée illisible, 2 contrôle en erreur (ou, pour
`diagnostic`, aucun rendu possible). `check --coherence` ajoute le contrôle
nez/vitesse, à demander seulement si la trajectoire contient une montée.
`python -m cfd_trajcast` est l'équivalent sans script console.

**Processus** (`-j`, `rendre`, `ensemble --video`, `vent --video`) : `-2` tous les cœurs
sauf un (défaut), `-1` tous, `0` réglage prudent (cœurs − 2, au plus 6), `N` exactement N,
`1` en série. Les images ne dépendent que de leur instant : la vidéo se fabrique par
tronçons d'au moins 30 images, recollés sans réencodage. Avec `-1`/`-2`/`0`, le nombre de
processus est aussi borné par la mémoire disponible (un processus 4K ≈ 1,8 Go) ; un `N`
explicite ne l'est pas.

**Cadence** (images par seconde) : `video.ips` dans le YAML (30 par défaut), ou `--ips N`
en ligne de commande, qui prime sur le YAML **et** sur `--apercu` (qui sinon la plafonne
à 15) ; depuis Python, `Film.rendre(..., ips=)`, `VueEnsemble.rendre/animer(..., ips=)`,
`VueVent.animer(..., ips=)`. La durée de la vidéo ne change pas : plus d'images par
seconde, c'est plus d'images à calculer.

## Documentation

Pour **utiliser** une commande, commencer par `00_DOC/GUIDE/00_INDEX.md`. Les YAML de
`01_EXEMPLE/` sont commentés : `CONFIG.yaml` montre en commentaire les variantes de
chaque section.

| Fichier | Sujet |
|---|---|
| `00_DOC/GUIDE/` | **guide utilisateur** : une page par commande, toutes ses options, exemples, pièges (vérifié par un test) |
| `00_DOC/01_REPERES.md` | conventions, déclarations, contrôles — **à lire en premier** |
| `00_DOC/02_CONFIGURATION.md` | **référence** de toutes les clés du YAML (vérifiée par un test) |
| `00_DOC/03_CAMERA_ET_VIDEO.md` | `rendre`, `image` ; sections `video`, `vues`, `disposition`, `sequence`, `telemetrie`, `montage` |
| `00_DOC/05_PROPULSION_ET_SCENARIOS.md` | jets par phases, générateur de manœuvres, scénarios |
| `00_DOC/06_ROCKETPY_ET_PERFORMANCE.md` | RocketPy, cache, rendu parallèle et débit |
| `00_DOC/07_4K_NUIT_BLENDER.md` | 4K, préréglage nuit (étoiles, lueur, lumière des jets), moteur Blender |
| `00_DOC/08_FIGURE_ET_ANIMATION.md` | vue d'ensemble : figure paper, animation sans rendu 3D, repère NED local |
| `00_DOC/09_INTERFACE.md` | interface interactive (`cfd-trajcast gui`) : vent, CDG, repères, exports, installation |
| `00_DOC/10_FIGURES_VENT.md` | `cfd-trajcast vent` : roses Nord/Est synchronisées avec le profil vertical, figure et vidéo |
| `00_DOC/11_LOTS_DE_TRAJECTOIRES.md` | lots de trajectoires (`cfd-trajcast lot`, `analyser`) : un CSV par scénario, tirs bout à bout, analyse temps / impulsion, sans rendu |
| `00_DOC/04_RENDU_HORS_ECRAN.md` | bilan du jalon J0 : rendu sans écran, mesures |
| `02_CONTROLE/README.md` | contrôle qualitatif de chaque jalon |

## Tests

```bash
pytest          # ~720 tests ; STEP sauté sans cascadio, RocketPy sans rocketpy, Blender sans bpy, rendu sans OpenGL
ruff check . && mypy src
```
