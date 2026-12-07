# Partie 3 — le domaine à calculer depuis un lot de trajectoires

`cfd-doe vol VOL.yaml` part d'un lot de trajectoires (lu par cfd-trajcast, section `lot:`,
voir `tools/cfd-trajcast/00_DOC/11_LOTS_DE_TRAJECTOIRES.md`) et rend les **nœuds de la grille
de table à calculer** : les sommets des cellules que le lot visite, élargis d'une marge,
repliés par les symétries de la partie 1. Ce masque est ensuite rempli par la partie 2
(`REMPLISSAGE_VOL.yaml` généré, à passer à `cfd-doe remplir`).

Théorie et chiffres : `03_DOMAINE_TRAJECTOIRES.md`. Chaîne complète et lecture de chaque
sortie : `../03_E2E_VOL/` (`LIRE_LES_RESULTATS.md`). Installation : `pip install -e ../cfd-trajcast`
(extra `[vol]`), plus cfd-plot pour les figures et openpyxl (`[revue]`) pour le classeur.

```bash
cfd-doe vol VOL.yaml [-v] [--sortie DIR] [--figures [DIR]] [--formats svg pdf png] [--revue [FICHIER]]
```

## Clés de `VOL.yaml`

La référence commentée de toutes les clés est la docstring de `src/cfd_doe/data/vol.py`. En bref :

| clé | rôle |
|---|---|
| `lot` | YAML contenant une section `lot:` (ou la section en ligne) |
| `etude` | étude de la partie 1 (trajectoire, géométrie, repère). Les plages absentes sont **tirées du lot**. Sans étude, aucun repliement |
| `grille` | niveaux de la table, par axe : liste, `{pas}` (bornes tirées du lot) ou `{pas, de, a}`. Une colonne `axe` du lot doit y figurer |
| `parametres` | **paramètres croisés** (NPR…) : ils ne viennent pas de la trajectoire, on n'en connaît que les bornes. Niveaux en liste, `{de, a, n}` (n niveaux réguliers, bornes comprises) ou `{de, a, pas}`. Hypothèse uniforme : chaque nœud est calculé à chacun des niveaux, chaque niveau pèse autant |
| `poids` | `temps`, `impulsion` (q̄·dt) ou `uniforme` |
| `hdr` | parts du poids comparées dans le rapport |
| `fidelite` | niveaux du masque, du plus étroit au plus large : part du poids ou `tout`. Chaque niveau donne un plan factoriel de la partie 2 |
| `marge`, `diagonales` | cellules ajoutées par axe, en croix ou dans toutes les directions |
| `bandes` | comparaison avec des pavés par bande de Mach |
| `validation` | couverture de tirs non vus : part tenue à l'écart, nombre de tirages, graine, effectifs |
| `plans` | plans de la partie 2 **ajoutés** aux factoriels des niveaux (toute méthode de `cfd-doe remplir` : étoile, décomposition, composite, Box-Behnken, grille creuse, LHS, Halton, Sobol, krigeage, adaptatif, multi-fidélité). Ils ne placent leurs points que dans le masque |
| `retenu` | le plan écrit dans `doe.csv` (un plan de `plans` ou un niveau) ; par défaut le niveau le plus large |
| `sortie` | dossier de sortie |

## Sorties

`masque.csv` (nœuds repliés avec leur sous-domaine, leur niveau et leur maillage), `REMPLISSAGE_VOL.yaml`,
`cellules.csv`, `comparaison.csv`, `couverture.csv`, `marges.csv`, `cout.csv`,
`scenarios.csv` (chaque scénario tenu à l'écart), `hors_domaine.csv` (instants manqués,
nommés), `revue.xlsx`, et les figures `01_noeuds` à `07_scenarios`.

La première ligne de `comparaison.csv`, **pavé cartésien, sans symétrie**, compte α, β, δm, δn,
δl (les variables actives) sur toutes les plages du lot, au pas de la grille, × Mach × paramètres
croisés : le factoriel qu'on lancerait sans rien savoir. C'est le point de départ de la
**cascade** (`cfd_doe.engine.cascade`), qui relit `comparaison.csv`, `cout.csv` et le `plans.csv`
de `cfd-doe remplir` pour aligner, étape par étape et avec l'hypothèse de chacune : pavé global →
symétries → cellules visitées → marge → masque → niveau fin → chaque méthode de remplissage ;
`cfd_doe.report.cascade` l'écrit en classeur (`CASCADE.xlsx`, extra `[revue]`) et en figure.

`cfd-doe remplir` écrit `plans.csv` (un plan par ligne : calcul, contrôle, test, total, BF/HF,
calculs par Mach, précision, hypothèse, avertissements). Sous un masque, les plans structurés
sont construits à chaque Mach dans la boîte des nœuds du masque, leurs points non admis
ramenés au nœud du masque le plus proche (compté dans les avertissements).

**Garantie testée** : tout instant du lot, une fois replié, tombe dans une cellule dont tous
les sommets sont dans le masque, ce qui exclut toute extrapolation (`tests/test_domaine_vol.py`).
