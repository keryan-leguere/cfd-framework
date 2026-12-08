# `gui` — se promener dans le vol

Une fenêtre : le vol en 3D au centre, une frise de temps en bas, toutes les séries de
télémétrie à droite, le vent et les repères locaux (corps, NED local, aérodynamique,
trajectoire) au CDG. Pour **comprendre** un vol avant d'en faire une vidéo, ou pour en
exporter une vue précise.

```
cfd-trajcast gui [CONFIG.yaml] [--moteur mpl|vtk]
```

| Argument / option | Défaut | Effet |
|---|---|---|
| `CONFIG.yaml` | aucun | le vol à ouvrir ; sans lui, Fichier › Ouvrir ou Fichier › Nouveau vol depuis un CSV |
| `--moteur` | `mpl` | vue 3D Matplotlib (sans OpenGL, marche partout) ou `vtk` (OpenGL, plus fluide) |

Installation (extra `[gui]`) : `pip install -e ".[gui]"`, ou hors réseau
`pip install --no-index --find-links WHEELS_PY39 PyQt5 pyvistaqt`, plus
`pip install tools/cfd-plot`. VTK n'est proposé qu'après un essai OpenGL réussi.

## Exemples

```bash
cfd-trajcast gui CONFIG_GUI.yaml                 # vent et CDG : tout s'affiche
cfd-trajcast gui CONFIG.yaml --moteur vtk        # vue VTK d'emblée
cfd-trajcast gui                                 # puis Fichier › Nouveau vol depuis un CSV
```

## L'essentiel des commandes

| Action | Clavier / souris |
|---|---|
| lecture / pause | Espace |
| ±0,05 s, ±1 s | ← / →, Maj + ← / → |
| début, fin | Début, Fin |
| zoom, dézoom | Ctrl++, Ctrl+−, molette (vers le point du vol sous la souris) |
| vol entier, cadrer l'engin | Ctrl+0, Ctrl+1 |
| tourner, déplacer | glisser, bouton du milieu |
| aller à un instant | clic sur le vol (double-clic en VTK), ou clic dans une courbe |

La lecture suit le temps réel × la vitesse choisie (×0,1 à ×10) : si le dessin est lent,
des images sont sautées, le vol ne ralentit pas.

## Ce qui se règle dans le YAML pour l'interface

| Section | Effet |
|---|---|
| `vent` | flèches de vent, panneau Vent (hodographe, profil), repère aérodynamique, α et β |
| `cdg` | la maquette est placée autour du CDG ; les repères sont dessinés au CDG |
| `vues: {ensemble: {mode: ensemble, …}}` | `elevation`, `azimut`, `repere: ned_local` de la vue de départ |

Sans `vent` ni `cdg`, l'interface marche : ces panneaux sont simplement vides.

## Exports (menu Exporter)

Vue courante telle que zoomée (PDF, SVG, PNG ; PNG seul en VTK), courbes, panneau vent,
figure paper du vol entier, et **vidéo** (figure animée ou vue rendue ; intervalle,
résolution, durée), fabriquée dans un sous-processus qu'« Annuler » arrête.

## Pièges

- Environnement OpenFOAM chargé (`LD_LIBRARY_PATH`) : deux Qt peuvent se mélanger.
  L'interface précharge son propre Qt avant tout pour l'éviter ; si elle plante quand
  même au lancement, la relancer dans un terminal sans l'environnement OpenFOAM.
- Vue VTK lente sous XWayland : la synchronisation verticale est coupée d'office
  (`vblank_mode=0`) ; sinon, revenir à `--moteur mpl`.
- Rien ne s'ouvre sans écran (session SSH sans X) : utiliser `ensemble`, `vent` ou `image`.

Pour aller plus loin : `../09_INTERFACE.md`.
