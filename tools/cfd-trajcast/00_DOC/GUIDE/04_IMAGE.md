# `image` — une seule image, pour régler les caméras

Rendre une vidéo pour voir si une caméra est bien placée coûte des minutes ; une image
coûte quelques secondes. C'est **la même image** que celle que la vidéo montrera à cet
instant : toutes les vues, la télémétrie, le titre, les bandeaux et le logo.

```
cfd-trajcast image CONFIG.yaml --t T [--sortie F.png] [--apercu] [--sans-cache]
```

| Option | Défaut | Effet |
|---|---|---|
| `--t` | **obligatoire** | instant de vol (s) |
| `--sortie` | `<config>_t<T>.png` | fichier PNG |
| `--apercu` | — | à la résolution de l'aperçu (540p) |
| `--sans-cache` | — | refaire la simulation RocketPy |

## Exemples

```bash
cfd-trajcast image CONFIG.yaml --t 0             # sur la rampe
cfd-trajcast image CONFIG.yaml --t 3.7           # au passage de Mach 1
cfd-trajcast image CONFIG_MULTIVUES.yaml --t 40 --apercu
cfd-trajcast image CONFIG.yaml --t 12.5 --sortie reglage/poursuite_12.png
```

## Méthode de réglage

1. Choisir trois ou quatre instants qui comptent : départ, fin de propulsion, apogée,
   un virage.
2. Modifier une clé de la vue (`azimut`, `elevation`, `cadrage`, `champ`, `position`…),
   refaire les images, comparer.
3. Rendre ensuite un `rendre --apercu` pour juger du mouvement (lissage, séquence).

| Vue | Ce qui se règle | Effet |
|---|---|---|
| `poursuite` | `azimut` (0 derrière, 90 à droite, 180 devant), `elevation`, `cadrage` (part de la hauteur occupée par la fusée), `lissage` (s) | cadrage et inertie de la caméra |
| `sol` | `position` (ENU, m), `cadrage` ou `champ` | point de vue fixe qui zoome sur la fusée |
| `embarquee` | `position_corps` (FRD, m), `visee`, `champ` | caméra fixée à l'engin |
| `orbite` | `elevation`, `vitesse_angulaire` (°/s de vidéo) | tour de l'engin |
| `images_cles` | liste `cles` de `{t, azimut, elevation, distance, champ}` | mouvement de caméra écrit à la main |
| `ensemble` | `azimut`, `elevation`, `cadrage`, `echelle_fusee` | le vol entier, caméra fixe |

L'instant demandé est rendu en calculant le plan **depuis le début du vol** : les
caméras lissées et les séquences dépendent de ce qui précède, l'image est donc exacte.

## Depuis Python

```python
from cfd_trajcast import Film
image = Film.depuis_yaml("CONFIG.yaml").image(12.5, "t12.png", apercu=True)   # tableau (h, l, 3)
```

Pour aller plus loin : `../03_CAMERA_ET_VIDEO.md` (chaque caméra en détail).
