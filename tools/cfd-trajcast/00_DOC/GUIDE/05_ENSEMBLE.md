# `ensemble` — le vol entier : figure, schéma, vidéo

Le vol complet dans une boîte graduée en **NED** (Nord, Est, Bas ; Bas négatif au-dessus
du sol), en proportions vraies, avec le plan horizontal sous le vol et sa trace, les événements et la maquette
agrandie posée le long du vol. Quatre sorties, de la plus légère à la plus lourde :

| Sortie | Commande | Demande | Pour |
|---|---|---|---|
| **Figure paper** PDF + SVG + PNG | `ensemble CONFIG` | Matplotlib + cfd-plot | un article, un rapport |
| Schéma SVG maison | `ensemble CONFIG --schema` | rien | sans cfd-plot (repli automatique) |
| **Figure animée** MP4 | `ensemble CONFIG --video --sans-rendu` | cfd-plot + ffmpeg | une machine sans GPU ni OpenGL |
| Vidéo rendue MP4 | `ensemble CONFIG --video` | VTK + EGL ou X | une présentation |

N'importe quelle configuration convient : une vue `mode: ensemble` dans le YAML est
facultative ; si elle existe, ses réglages (azimut, élévation, repère, format…) sont
repris.

```
cfd-trajcast ensemble CONFIG.yaml [options]
```

## Options

**Communes**

| Option | Défaut | Effet |
|---|---|---|
| `--vue` | la première vue `mode: ensemble`, sinon les réglages par défaut | nom de la vue dont reprendre les réglages |
| `--poses` | aux événements | maquette posée : un nombre (`--poses 6`, réparties sur le vol) ou une liste d'instants et de noms (`--poses "0,Apogée,50"`) |
| `--sans-cache` | — | refaire la simulation RocketPy |

**Figure paper** (la sortie par défaut)

| Option | Défaut | Effet |
|---|---|---|
| `--sortie` | `<config>_ensemble` | base des fichiers, sans extension |
| `--formats` | `pdf,svg,png` | formats, séparés par des virgules |
| `--largeur-cm` | 12 | largeur de la figure, légende comprise (8,5 : une colonne d'article) |
| `--hauteur-max-cm` | 1,7 × la largeur | hauteur à ne pas dépasser : un vol presque vertical donne une figure plus étroite |
| `--projection` | `ortho` | `ortho` (distances lisibles) ou `persp` (perspective) |
| `--sans-legende` | — | sans l'encadré des événements |

Pas de titre sur la figure : le terminal imprime une **légende proposée** à copier sous
la figure dans l'article.

**Schéma SVG**

| Option | Défaut | Effet |
|---|---|---|
| `--schema` | — | le schéma maison au lieu de la figure (aucune dépendance, ≈ 0,1 s) |
| `--svg` | `<config>_ensemble.svg` | fichier SVG ; implique `--schema` |
| `--taille` | 1600 | plus grand côté, en px |
| `--theme` | `style.ensemble` du YAML | `clair` ou `sombre` ; vaut aussi pour la vidéo rendue |

**Vidéo** (en plus de la figure)

| Option | Défaut | Effet |
|---|---|---|
| `--video` | — | écrire aussi la vidéo de tout le vol |
| `--sans-rendu` | — | vidéo = la figure animée (ni OpenGL ni GPU) ; implique `--video` |
| `--mp4` | `<config>_ensemble[_anime][_apercu].mp4` | fichier MP4 ; implique `--video` |
| `--apercu` | — | 540p, 15 ips, encodage rapide |
| `--duree` | `video` du YAML | durée de la vidéo (s) pour tout le vol |
| `--ips` | `video.ips` (30) | images par seconde ; prime sur `--apercu` |
| `-j`, `--processus` | `-2` (tous les cœurs sauf un) | `-1` tous, `0` prudent, `N`, `1` en série |
| `--sans-telemetrie` | — | vidéo rendue sans la bande de télémétrie |

La vidéo montre **toujours tout le vol** (`video.de` / `video.a` sont ignorés). Les
ralentis de `video.ralentis` s'appliquent, sauf avec `--duree`, qui impose une vitesse
uniforme.

## Exemples

```bash
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml                         # figure 12 cm, pdf+svg+png
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --largeur-cm 8.5 --formats pdf   # une colonne
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --poses 8 --projection persp
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --schema --theme sombre --taille 2400
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --video --sans-rendu --apercu    # sans GPU
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --video --apercu                 # rendue en 3D
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --video --duree 20 --ips 60
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --video --sans-telemetrie --mp4 vol.mp4
cfd-trajcast ensemble CONFIG.yaml --vue ensemble                            # choisir la vue
```

## Format de la vidéo : automatique, modifiable dans le YAML

Un vol presque vertical dans un 16:9 laisse les trois quarts de l'image vides. Par
défaut, la vidéo garde la **hauteur** de `video.resolution` et prend la **largeur** que
demande le vol (graduations, titres d'axes et étiquettes compris), plus la télémétrie à
droite. Pour imposer un format, dans la vue `ensemble` du YAML :

```yaml
vues:
  ensemble:
    mode: ensemble
    resolution: auto        # défaut : hauteur de video.resolution, largeur du vol
    # resolution: video     # video.resolution telle quelle (16:9), télémétrie à droite
    # resolution: 4K        # un nom : 540p, 720p, 1080p, 1440p, 4K
    # resolution: [1080, 1920]   # [largeur, hauteur] en pixels pairs (vertical pour un écran)
```

Un vol plus large que haut garde la largeur de `video.resolution` et prend la hauteur
que demande son contenu (la moitié au moins).

## Réglages de la vue dans le YAML

| Clé | Défaut | Effet |
|---|---|---|
| `azimut` | `auto` (de flanc, un peu en arrière de la route moyenne) | ° depuis le Nord |
| `elevation` | 20 | ° au-dessus de l'horizontale |
| `cadrage` | 0,85 | part du cadre occupée par la boîte graduée |
| `echelle_fusee` | `auto` | agrandissement de la maquette ; le facteur est écrit dans l'image |
| `part_fusee` | 0,15 | avec `echelle_fusee: auto` : taille de la maquette en part de l'étendue du vol |
| `champ` | 30 | ° : angle de vue vertical |
| `repere` | `ned_local` | Bas = 0 au point de départ ; `ned` : origine de la trajectoire |
| `plan` | `auto` | plan horizontal, plancher de la boîte : `auto` au point le plus bas du vol, `sol` à `style.sol.altitude`, ou une cote Bas (m) |
| `resolution` | `auto` | voir ci-dessus |

`style.ensemble: clair | sombre` choisit le thème des sorties rendues ; le préréglage
`nuit` le met en sombre.

## Ce qui est volontairement absent

- **Pas de logo** dans la vidéo de la vue d'ensemble seule (`VueEnsemble.rendre(...,
  logo=True)` le remet depuis Python). `cfd-trajcast rendre` garde le logo du YAML.
- Pas de titre sur la figure paper (légende proposée dans le terminal).

## Qualité

La vidéo rendue dessine graduations, titres et étiquettes en 2D (vrai signe moins,
espace fine, virgule décimale) et rend la scène 2 à 4 fois plus grande avant de la
réduire : traits et textes sont lissés, quelle que soit la version de VTK.

Le PNG de la figure a toujours assez de pixels pour un écran 4K en plein écran, quelle que
soit `video.resolution` (qui ne règle que les vidéos).

## Depuis Python

```python
from cfd_trajcast import VueEnsemble
vue = VueEnsemble.depuis_yaml("CONFIG_ENSEMBLE.yaml")        # vue="…" pour en choisir une
vue.figure("vol", formats=("pdf", "svg"), largeur_cm=8.5, poses=6)
vue.svg("vol.svg", taille=2400, theme="sombre")
vue.animer("vol_anime.mp4", apercu=True, processus=-2, ips=30)
vue.rendre("vol_ensemble.mp4", resolution=(1080, 1920), telemetrie=False, logo=True)
vue.image(20.0, "t20.png")
```

`01_EXEMPLE/vue_ensemble.py` montre les quatre sorties (`--sans-rendu`, `--complet`,
`--svg-seul`).

Pour aller plus loin : `../08_FIGURE_ET_ANIMATION.md` (figure, animation, décor),
`../02_CONFIGURATION.md` §5.
