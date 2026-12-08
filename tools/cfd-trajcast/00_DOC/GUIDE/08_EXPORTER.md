# `exporter` — la trajectoire telle que lue, en CSV

Écrit la trajectoire **après lecture et conversion** dans les conventions internes :
ENU (m, origine à la rampe), quaternion Hamilton `(w, x, y, z)` corps FRD → ENU, temps en
secondes : colonnes `t, x, y, z, qw, qx, qy, qz`, puis les autres colonnes numériques
du fichier d'origine telles que lues (10 chiffres significatifs).

Usages :
- figer une trajectoire **RocketPy** en CSV (plus besoin de RocketPy ni de Python ≥ 3.10
  pour la rendre ensuite) ;
- vérifier ce que le programme a compris d'un CSV en NED / Euler / unités exotiques ;
- donner la trajectoire à un autre outil dans une convention unique.

```
cfd-trajcast exporter CONFIG.yaml [--sortie F.csv] [--sans-cache]
```

| Option | Défaut | Effet |
|---|---|---|
| `--sortie` | `<config>_trajectoire.csv` | fichier CSV |
| `--sans-cache` | — | refaire la simulation RocketPy |

Les événements, s'il y en a, vont dans un second CSV `t,nom` à côté,
`<nom>_evenements.csv`. Le terminal imprime
la section `trajectoire:` à recopier dans un YAML pour relire le fichier exporté :

```yaml
trajectoire:
  fichier: CONFIG_trajectoire.csv
  repere: ENU
  attitude: { type: quaternion, colonnes: [qw, qx, qy, qz] }
  evenements: CONFIG_trajectoire_evenements.csv   # s'il y en a
```

## Exemples

```bash
cfd-trajcast exporter CONFIG_EULER.yaml                  # NED + Euler → ENU + quaternion
cd ROCKETPY && cfd-trajcast exporter CONFIG_ROCKETPY.yaml --sortie vol_fige.csv
```

## Depuis Python

```python
from cfd_trajcast.data.configuration import charger_configuration
traj = charger_configuration("CONFIG.yaml").trajectoire.charger()
csv, evenements = traj.vers_csv("vol.csv")
```

Pour aller plus loin : `../01_REPERES.md` (conventions internes),
`../06_ROCKETPY_ET_PERFORMANCE.md`.
