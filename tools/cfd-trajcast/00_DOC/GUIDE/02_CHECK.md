# `check` — vérifier une configuration sans rien rendre

À lancer **après chaque modification du YAML** : une seconde, aucune bibliothèque de
rendu nécessaire. Une convention mal déclarée ne fait rien planter, elle produit une
vidéo fausse ; `check` est l'endroit où elle se voit.

```
cfd-trajcast check CONFIG.yaml [--coherence] [--sans-cache]
```

| Option | Effet |
|---|---|
| `--coherence` | contrôle en plus que le nez suit la vitesse pendant la montée (voir plus bas) |
| `--sans-cache` | refaire la simulation RocketPy au lieu de relire son cache |

## Ce que le rapport montre

- **Conventions retenues** : repère (ENU/NED), unités, colonnes lues, type d'attitude,
  ordre et sens du quaternion ou séquence d'Euler, repère corps. C'est ce que le
  programme a compris, à comparer avec ce que vous vouliez dire.
- **Résumé du vol** : durée, échantillons, altitude, portée, vitesse et Mach maximaux,
  événements.
- **Maquette** : fichier, unité, axes nez et haut, longueur après mise à l'échelle.
- **Constats** : `info`, `alerte` (la vidéo sera faite) ou `erreur` (code 2).

Alertes courantes : trop peu d'échantillons, étendue de plusieurs centaines de km
(unité `km` lue en `m` ?), Mach invraisemblable (temps en `ms` lu en `s` ?).

## `--coherence` : la convention d'attitude est-elle la bonne ?

À n'utiliser **que si la trajectoire contient une montée** (fusée propulsée ou
balistique) : pendant la montée, une fusée stable vole nez au vent. Si l'angle médian
entre son axe et sa vitesse dépasse 20°, la conversion est rejouée sous les autres
conventions (quaternion conjugué, `xyzw`, NED/ENU, séquence extrinsèque…) et le rapport
**nomme celle qui rendrait le vol cohérent**. Il ne corrige rien : corrigez le YAML.

Rien n'est supposé par défaut sur le profil de vol (vol plané, descente sous parachute,
tronçon de vol, avion) ; c'est pourquoi ce contrôle est optionnel.

## Exemples

```bash
cfd-trajcast check CONFIG.yaml                    # conventions et constats
cfd-trajcast check CONFIG_EULER.yaml              # doit dire la même chose que CONFIG.yaml
cfd-trajcast check CONFIG.yaml --coherence        # + cohérence nez / vitesse
cd ROCKETPY && cfd-trajcast check CONFIG_ROCKETPY.yaml --sans-cache   # refaire la simulation
```

Code 0 : conforme (alertes permises). 1 : YAML ou fichier illisible. 2 : contrôle en erreur.

`rendre`, `image` et `ensemble` font les mêmes contrôles avant de commencer et refusent
une configuration en erreur, en renvoyant vers `check`.

## Depuis Python

```python
from cfd_trajcast.data.configuration import charger_configuration
from cfd_trajcast.data.maquette import Maquette
from cfd_trajcast.data.validation import verifier

cfg = charger_configuration("CONFIG.yaml")
constats = verifier(cfg.trajectoire.charger(), Maquette.depuis_declaration(cfg.maquette), coherence=True)
```

Pour aller plus loin : `../01_REPERES.md` (conventions, quaternions, Euler),
`../02_CONFIGURATION.md` §2–3.
