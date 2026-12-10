# `rendre` — la vidéo de présentation

Le film complet : une ou plusieurs caméras, la télémétrie animée, le titre, les
bandeaux d'événements, le logo, la propulsion, le style. Tout se règle dans le YAML ; la
ligne de commande ne choisit que la portion du vol, la qualité et le parallélisme.

```
cfd-trajcast rendre CONFIG.yaml [--sortie F.mp4] [--apercu] [--de T] [--a T]
                                [-j N] [--ips N] [--sans-cache]
```

| Option | Défaut | Effet |
|---|---|---|
| `--sortie` | `<config>.mp4`, `<config>_apercu.mp4` avec `--apercu` | fichier MP4 |
| `--apercu` | — | 540p au plus, 15 ips au plus, encodage rapide |
| `--de` | `video.de` du YAML, sinon début du vol | premier instant de vol montré (s) |
| `--a` | `video.a` du YAML, sinon fin du vol | dernier instant de vol montré (s) |
| `-j`, `--processus` | `-2` (tous les cœurs sauf un) | `-1` tous, `0` prudent, `N` exactement, `1` en série |
| `--ips` | `video.ips` du YAML (30) | images par seconde ; prime sur `--apercu` |
| `--sans-cache` | — | refaire la simulation RocketPy |

En ligne de commande, `--de` et `--a` sont des secondes ; dans le YAML, `video.de` et
`video.a` acceptent aussi un **nom d'événement** (`a: "Apogée"`).

## Exemples

```bash
cfd-trajcast rendre CONFIG.yaml --apercu                 # régler : vite, petit
cfd-trajcast rendre CONFIG.yaml                          # la vidéo finale, 1080p 30 ips
cfd-trajcast rendre CONFIG.yaml --de 2 --a 8             # seulement la propulsion
cfd-trajcast rendre CONFIG.yaml --ips 60                 # plus fluide (deux fois plus long)
cfd-trajcast rendre CONFIG.yaml --apercu --ips 30        # aperçu 540p mais à 30 ips
cfd-trajcast rendre CONFIG.yaml -j -1                    # tous les cœurs, la machine ne sert qu'à cela
cfd-trajcast rendre CONFIG.yaml -j 1                     # en série (débogage, machine chargée)
cfd-trajcast rendre CONFIG.yaml --sortie /tmp/essai.mp4
cfd-trajcast rendre SCENARIOS/FUSEE_NUIT_4K.yaml         # 4K de nuit
```

## Régler la vidéo dans le YAML

| Je veux… | Clé | Exemple |
|---|---|---|
| changer la définition | `video.resolution` | `720p`, `4K`, `[1080, 1920]` (vertical) |
| changer la cadence | `video.ips` | `60` |
| une durée imposée | `video.duree` | `30` (s de vidéo, tout le vol) |
| accélérer / ralentir | `video.vitesse` | `2.0` (2 s de vol par s de vidéo) |
| ralentir un passage | `video.ralentis` | `[{de: 3.4, a: 4.6, vitesse: 0.25}]` |
| couper le vol | `video.de`, `video.a` | `a: "Apogée"` |
| qualité / taille du fichier | `video.codec` | `{crf: 23, preset: veryfast}` (plus petit, plus rapide) |
| ajouter des caméras | `vues` | `poursuite`, `sol`, `embarquee`, `ensemble`, `orbite`, `images_cles` |
| les placer | `disposition` | `unique`, `incrustation`, `grille`, `libre` |
| changer de disposition en cours de vol | `sequence` | `[{de: "Apogée", disposition: …, transition: fondu}]` |
| la télémétrie | `telemetrie.grandeurs` | `[altitude, mach, {colonne: q0, unite: kPa, facteur: 0.001}]` |
| titre, bandeaux, logo | `etude`, `montage` | `montage.logo: {fichier: logo.png, coin: bas_gauche}` |
| flamme, fumée | `propulsion.phases` | `[{de: 0, a: "Fin de propulsion", jet: fusee_poudre}]` |
| l'ambiance | `style.preset` | `sobre`, `conference`, `nuit` |
| Blender au lieu de VTK | `moteur.type` | `blender` (bpy, Python 3.13) |

Chaque YAML de `01_EXEMPLE/` montre ces variantes en commentaire.

## Ce qui est écrit, ce que le rapport dit

Le MP4 (H.264, `yuv420p`, lisible partout). Le rapport donne le format, la durée et le
nombre d'images, la portion de vol, le temps de rendu par image et, en parallèle, le
nombre de processus et de tronçons recollés.

## Temps de rendu

Le rendu parallèle découpe la vidéo en tronçons d'au moins 30 images, rendus dans des
processus séparés puis recollés sans réencodage. Mesure sur un portable 8 cœurs à GPU
intégré (1080p, 4 vues, style conférence) : 15 images/s en série, 22 en parallèle ;
l'encodage x264 est le poste principal (`codec.preset: veryfast` : 26 images/s). Une
vidéo de 30 images au plus reste en série (préparer un processus coûte 2 à 3 s). En 4K,
la mémoire limite le nombre de processus.

## Pièges

- Écran noir ou plantage au démarrage : `cfd-trajcast diagnostic`.
- Fusée à l'envers ou qui roule dans le mauvais sens : convention d'attitude, voir
  `check --coherence`.
- Fusée minuscule ou géante : `maquette.unite` / `longueur_imposee`.
- Une caméra `sol` qui ne voit rien : `position` est en **ENU** (x Est, y Nord, z Haut).

## Depuis Python

```python
from cfd_trajcast import Film
film = Film.depuis_yaml("CONFIG.yaml")
film.rendre("vol.mp4", apercu=True, processus=-2, ips=30, de=0.0, a=20.0)
```

Pour aller plus loin : `../03_CAMERA_ET_VIDEO.md` (caméras, dispositions, télémétrie,
habillage), `../05_PROPULSION_ET_SCENARIOS.md`, `../06_ROCKETPY_ET_PERFORMANCE.md`
(RocketPy, parallélisme), `../07_4K_NUIT_BLENDER.md`.
