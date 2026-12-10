# `vent` — le vent le long du vol : roses Nord/Est et profil

Pour un rapport ou une présentation : le vent rencontré par l'engin, en **roses** Nord/Est
(Nord en haut, Est à droite, une flèche par instant) synchronisées avec le **profil
d'altitude** en fonction du temps. En figure fixe ou en vidéo, sans rendu 3D.

Il faut une section `vent:` dans le YAML (code 1 sinon) et cfd-plot
(`pip install tools/cfd-plot`). Exemple prêt : `01_EXEMPLE/CONFIG_GUI.yaml`.

```
cfd-trajcast vent CONFIG.yaml [options]
```

## Déclarer le vent dans le YAML

```yaml
vent:
  colonnes: [VN, VE, VZ]     # trois colonnes du CSV : Nord, Est, vertical (dans cet ordre)
  vz: haut                   # obligatoire : haut (VZ > 0, l'air monte) | bas (NED strict)
  sens: vers                 # vers : où va l'air (défaut) | depuis : d'où il vient (météo)
  unite: m/s                 # m/s | km/h | kt
```

`sens` dit comment **lire** les colonnes ; l'option `--sens` ne change que l'**affichage**.

## Options

**Figure**

| Option | Défaut | Effet |
|---|---|---|
| `--sortie` | `<config>_vent` | base des fichiers, sans extension |
| `--formats` | `pdf,svg,png` | formats, séparés par des virgules |
| `--largeur-cm` | 16 | largeur finale ; décide du nombre de roses par rangée (4 à 16 cm) |
| `--instants` | aux événements (5 instants s'il n'y en a pas) | une rose par instant : un nombre, ou une liste d'instants (s) et de noms d'événements ; 24 au plus |
| `--sens` | `vers` | flèche vers où va l'air, ou `depuis` d'où vient le vent (convention météo) |
| `--titre` | aucun | titre de la figure ; la vidéo prend celui de l'étude |

**Vidéo**

| Option | Défaut | Effet |
|---|---|---|
| `--video` | — | écrire aussi la vidéo MP4 (grande rose, profil révélé, état courant) |
| `--mp4` | `<config>_vent_anime[_apercu].mp4` | fichier MP4 ; implique `--video` |
| `--apercu` | — | 540p, 15 ips, encodage rapide |
| `--duree` | `video` du YAML | durée de la vidéo (s) pour la portion montrée |
| `--de`, `--a` | tout le vol | portion du vol montrée (s) |
| `--ips` | `video.ips` (30) | images par seconde ; prime sur `--apercu` |
| `-j`, `--processus` | `-2` (tous les cœurs sauf un) | `-1` tous, `0` prudent, `N`, `1` en série |
| `--sans-cache` | — | refaire la simulation RocketPy |

## Exemples

```bash
cfd-trajcast vent CONFIG_GUI.yaml                               # une rose par événement
cfd-trajcast vent CONFIG_GUI.yaml --instants 8 --sens depuis    # 8 roses, convention météo
cfd-trajcast vent CONFIG_GUI.yaml --instants "2,10,Apogée" --formats pdf --largeur-cm 12
cfd-trajcast vent CONFIG_GUI.yaml --titre "Vent du 12 mars"
cfd-trajcast vent CONFIG_GUI.yaml --video --apercu              # + la vidéo
cfd-trajcast vent CONFIG_GUI.yaml --video --de 0 --a 45 --duree 20 --ips 60
```

## Lire les figures

- La flèche part du centre ; sa longueur est le vent **horizontal** (même échelle sur
  toutes les roses d'une figure : deux flèches de même longueur, même force).
- Sous chaque rose : vitesse et direction (« 15,5 m/s vers 016° »), direction opposée
  (« vient de 196° » ; avec `--sens depuis`, « va vers … »), vent vertical, altitude. L'azimut se compte depuis le Nord, dans le sens horaire.
- La courbe grise est l'hodographe : le vent horizontal sur tout le vol.
- Chaque instant porte un numéro, une couleur et un marqueur, repris sur le profil.
- Le terminal propose une légende d'article (instants, sens de la flèche, rayon).

## Depuis Python

```python
from cfd_trajcast import VueVent
vue = VueVent.depuis_yaml("CONFIG_GUI.yaml")
vue.figure("vent", instants=[2.0, "Apogée"], sens="depuis", largeur_cm=12)
vue.animer("vent.mp4", apercu=True, de=0, a=45, processus=-2, ips=30)
```

`01_EXEMPLE/figures_vent.py` montre les deux. Pour aller plus loin :
`../10_FIGURES_VENT.md`, `../02_CONFIGURATION.md` §12.
