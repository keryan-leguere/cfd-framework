# `exemple` et `diagnostic` — démarrer

## `cfd-trajcast exemple` : recopier l'exemple livré

```
cfd-trajcast exemple [DEST] [--force]
```

| Argument / option | Défaut | Effet |
|---|---|---|
| `DEST` | `cfd-trajcast-exemple` | dossier où recopier l'exemple |
| `--force` | — | écrire dans `DEST` même s'il existe (les fichiers du même nom sont remplacés, les autres gardés) |

Sans `--force`, un `DEST` existant est refusé (code 1) : rien n'est écrasé par mégarde.

Ce qui est copié :

| Fichier | Pour |
|---|---|
| `CONFIG.yaml` | le minimum : une caméra de poursuite, quaternions ENU |
| `CONFIG_EULER.yaml` | le même vol lu en NED + angles d'Euler, CAO en STEP |
| `CONFIG_MULTIVUES.yaml` | trois caméras, télémétrie, séquence de dispositions, titre, logo |
| `CONFIG_ENSEMBLE.yaml` | vue d'ensemble NED + trois zooms ; base de `cfd-trajcast ensemble` |
| `CONFIG_VIRAGE.yaml` | style conférence, caméra à images clés, orbite, ralentis, propulsion |
| `CONFIG_GUI.yaml` | vent et CDG : base de `gui` et de `vent` |
| `LOT.yaml` + `LOT/` | 24 tirs dispersés pour `lot` / `analyser` |
| `ROCKETPY/` | trajectoire calculée par RocketPy (Python ≥ 3.10) |
| `SCENARIOS/` | avion, panne en spirale, fusée bi-étage, nuit 4K, Blender |
| `MAQUETTE/Aim9.stl`, `.stp` | la CAO de l'AIM-9 (38,1 mm, mise à 2,87 m) |
| `vue_ensemble.py`, `figures_vent.py` | les mêmes sorties depuis Python |
| `RUN_EXEMPLE.sh` | enchaîne les commandes de l'exemple |

```bash
cfd-trajcast exemple ex/ && cd ex
cfd-trajcast check CONFIG.yaml
cfd-trajcast rendre CONFIG.yaml --apercu
bash RUN_EXEMPLE.sh                         # tout, d'un coup
```

## `cfd-trajcast diagnostic` : ce que cette machine sait faire

```
cfd-trajcast diagnostic
```

Aucune option. Le rapport donne, dans l'ordre où il faut le lire :

1. les **versions** de numpy, vtk, pyvista, trimesh, matplotlib, pillow, imageio-ffmpeg,
   comparées aux minimums (une version trop ancienne est un échec) ;
2. le **système** : bibliothèques EGL/GL trouvées, fournisseurs EGL, droits sur le GPU ;
3. les **essais de rendu** hors écran (EGL, EGL logiciel, X) et l'étape où chacun s'arrête ;
4. l'erreur complète de chaque essai raté ;
5. la **fenêtre** que le moteur prendra vraiment ;
6. une **cause probable** en dernière ligne.

Code 0 : le rendu marche. Code 2 : aucun rendu possible, ou une version trop ancienne.

Sans rendu possible, restent disponibles : `check`, `exporter`, `lot`, `analyser`,
`vent`, `ensemble` (figure, schéma, et `--video --sans-rendu`) et `gui` (vue Matplotlib).

**Mettre à jour une bibliothèque trop ancienne sans réseau** (exemple : pyvista) :

```bash
python3 -m pip install --upgrade --no-index --find-links WHEELS_PY39 \
    WHEELS_PY39/pyvista-0.46.5-py3-none-any.whl     # le nom du fichier téléchargé
python3 -m pip check
cfd-trajcast diagnostic
```

Pour aller plus loin : `../04_RENDU_HORS_ECRAN.md` (lire un diagnostic en échec), README
§ « Machine sans réseau ».
