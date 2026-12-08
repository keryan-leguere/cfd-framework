# `lot` et `analyser` — un lot de tirs, par ses conditions de vol

Un **lot**, ce sont des dizaines ou centaines de trajectoires (dispersions, scénarios)
décrites par leurs **conditions de vol** seulement — temps, Mach, altitude, incidence,
dérapage, braquages, colonnes libres — sans position ni attitude. `lot` les lit et les
contrôle ; `analyser` en tire tableaux et figures de livrable. C'est aussi l'entrée de
`cfd-doe vol`.

Seul le cœur du paquet est nécessaire (`pip install -e .`, pas l'extra `[rendu]`) ; les
figures demandent cfd-plot.

## `cfd-trajcast lot` : lire, contrôler, résumer

```
cfd-trajcast lot LOT.yaml [--csv F.csv]
cfd-trajcast lot --proposer 'DOSSIER/*.csv'
```

| Argument / option | Effet |
|---|---|
| `ENTREE` | un YAML avec une section `lot:` ; avec `--proposer`, un CSV ou un motif glob |
| `--proposer` | deviner la section `lot:` d'après l'en-tête du premier CSV et l'imprimer |
| `--csv` | écrire le lot tel que compris, à plat : une ligne par instant, avec scénario, tir, phase, grandeurs calculées |

Mettre le motif entre apostrophes pour que le shell ne le développe pas.

**Démarrer sur des fichiers à soi :**

```bash
cfd-trajcast lot --proposer 'TRAJECTOIRES/*.csv'   # copier le bloc lot: imprimé dans LOT.yaml
cfd-trajcast lot LOT.yaml                                    # contrôles et résumé
cfd-trajcast lot LOT.yaml --csv LOT_A_PLAT.csv               # ce qui a été compris
```

La proposition reconnaît les noms usuels (`time`, `Mach`, `alpha`…) et met les colonnes
inconnues en `info` : passer en `axe` celles qui font le domaine, puis ajouter les
événements et les phases.

Le rapport : fichiers, tirs et instants lus (et retirés, s'il y a des valeurs
manquantes), durée par tir, part de chaque phase, plage de chaque grandeur avec sa
colonne source, événements trouvés par tir, constats. Calculé à la lecture : dt, incidence
totale αt, roulis aérodynamique φa (comparé au `phia` lu s'il est fourni), pression
dynamique q̄ (atmosphère standard).

Code 0 : lot lisible. 1 : entrée illisible (colonne absente, temps non croissant…).
2 : contrôle en erreur (φa lu incohérent avec α et β, par exemple).

## `cfd-trajcast analyser` : tableaux et figures de livrable

```
cfd-trajcast analyser LOT.yaml [--sortie DOSSIER] [--formats svg pdf png] [--sans-figures] [-v]
```

| Option | Défaut | Effet |
|---|---|---|
| `--sortie` | `ANALYSE_<nom du YAML>` | dossier des tableaux et des figures |
| `--formats` | `svg pdf` | formats des figures, **séparés par des espaces** : `pdf`, `svg`, `png` |
| `--sans-figures` | — | tableaux seulement (pas besoin de cfd-plot) |
| `-v`, `--verbose` | — | rapport détaillé : plages et une ligne par tir |

```bash
cfd-trajcast analyser LOT.yaml                         # tableaux + figures SVG et PDF
cfd-trajcast analyser LOT.yaml --formats png -v        # PNG, rapport détaillé
cfd-trajcast analyser LOT.yaml --sans-figures --sortie /tmp/analyse
```

Écrit `lot_conditions.csv`, `plages.csv`, `par_phase.csv`, `par_tir.csv`,
`par_scenario.csv` (deux scénarios au moins), `tranches_alphat.csv`, et dans `FIGURES/` :
historiques, Mach–altitude et incidence–Mach (fond classé par impulsion q̄·dt, iso-q̄),
plan α–β, trim (avec braquages), temps et impulsion, ACP, scénarios. Les figures n'ont pas
de titre : le terminal imprime une légende proposée pour chacune.

## La section `lot:` en bref

```yaml
lot:
  fichiers: TRAJECTOIRES/*.csv      # motif glob, ou liste de motifs
  # tirs_concatenes: true           # plusieurs tirs par fichier : un tir commence où le temps recule
  # colonne_tir: run_id             # … ou une colonne qui distingue les tirs (exclusif)
  colonnes:                         # rôle → nom de colonne ; t, mach, altitude, alpha, beta obligatoires
    t: time
    mach: Mach
    altitude: Altitude
    alpha: alpha
    beta: beta
    # phia: phi                     # facultatif, contrôlé contre φa(α, β)
    # DL: dl                        # braquages facultatifs : DL, DM, DN
  unites: {t: s, altitude: m, angle: deg}
  autres: {NPR: info}               # colonnes libres : axe (domaine de cfd-doe) ou info
  evenements:                       # une seule des trois formes
    seuils:
      - {nom: Fin de propulsion, maximum: mach}
  phases: [propulsé, balistique]    # n événements → n + 1 phases
  # jusqu_a: Apogée                 # couper chaque tir à cet événement
  # tolerance_phia: 0.5             # ° d'écart toléré sur φa
```

Exemple complet et commenté : `01_EXEMPLE/LOT.yaml` (24 tirs).

## Depuis Python

```python
from cfd_trajcast.data.lot import Lot
from cfd_trajcast.engine.analyse_lot import analyser
lot = Lot.depuis_yaml("LOT.yaml")
df = lot.vers_dataframe()            # le lot à plat
analyse = analyser(lot)
```

Pour aller plus loin : `../11_LOTS_DE_TRAJECTOIRES.md` (toutes les clés, les calculs, la
lecture des figures).
