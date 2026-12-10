# 01 — Lecture des tables (VAL-TAB-01)

**La question.** Appelé sur chaque nœud de chaque table, le code rend-il la
valeur de la table ?

Sur un nœud, les poids d'interpolation valent exactement 0 ou 1 : le code doit
y rendre la valeur de la table **au bit près**. La valeur que le code a lue est
celle de sa sonde (`valid_tab_<table>`, COMMON `/PROBE/`), écrite juste après
la lecture. L'oracle est la table elle-même, lue dans le COMMON que remplit le
`BLOCK DATA` ; il n'existe aucune autre copie des valeurs.

```bash
python 01_lecture_tables.py                        # chaque nœud, les autres entrées aux défauts
python 01_lecture_tables.py --combinaisons         # + chaque nœud rejoué pour les combinaisons déclarées
python 01_lecture_tables.py --combinaisons 3       # chaque entrée bornée en 3 valeurs
python 01_lecture_tables.py --combinaisons alpha=5 dm=0   # les mêmes, alpha en 5 valeurs, sans dm
python 01_lecture_tables.py --sans-figures --sortie /tmp/L01
```

## Les tables

Elles sont toutes déclarées dans `../tables_modele.py` : 15 tables, une déclaration chacune.

| Table | Ce qu'elle exerce |
|---|---|
| CX, CZ, CM (mach, alpha) ; CY, CL, CN (mach, beta) | Le cas direct : chaque axe est une entrée du modèle. Identité bit pour bit. |
| CLP, CMQ, CMAP, CNR, CNBP (mach) | Dérivées d'amortissement, 1D, sur une grille de Mach propre. Cas direct. |
| DCXP (mach) | Lue propulsion allumée seulement : `fixes={"ipropu": 1}`. |
| DCZR (mach, alpha_rad) | Tabulée en radians, appelée en degrés : `vers_entrees` convertit. La tolérance est déclarée (1 ULP d'angle sur environ 9 % des allers-retours). |
| DCXB (mach, beta) | Tabulée en \|β\| : `absolus=("beta",)`, chaque nœud joué en β > 0 et en β < 0 (colonne `miroir`). Lue seulement au-dessus de Mach 0,8 : `conditions={"mach": "> 0.8"}`. |
| DCMG (mach, alphat, phia, dm, dn) | 5D, 6 × 5 × 5 × 7 × 5 nœuds, au format N/TX/T (`TableReference.depuis_ntx`). Ses axes polaires ne sont pas des entrées : (alphaT, phiA) → (α, β), avec une tolérance déclarée. |

**Hors condition.** Les nœuds de DCXB à Mach 0,3, 0,6 et 0,8 (21, 39 avec leurs
miroirs en −β) sont appelés mais pas jugés. Le rapport le dit : « DCXB : lue si
mach > 0.8 — 39 nœuds hors condition, appelés mais non jugés ».

**Combinaisons.** Une lecture de table ne doit dépendre que des axes de la
table. Avec `--combinaisons`, chaque nœud est rejoué pour le produit des
valeurs des autres entrées (`../../PYTHON/3_DONNEES/defauts_calcul.yaml`, clé
`combinaisons`). En cas d'échec, le rapport nomme l'entrée dont il
dépend (« dépend de ipropu »), ou « lecture fausse » si l'échec ne dépend
d'aucune.

## Lire le rapport

- §1 identification : le module (SHA-256), l'environnement et chaque table
  (forme, nombre de nœuds, empreinte du contenu) ;
- §2 spécification : les défauts, le passage des axes aux entrées, `fixes` et
  conditions, et le critère de chaque table avec sa justification ;
- §3 résultats par table : appels jugés, identiques, tolérés, échecs, plus
  grand écart en valeur et en ULP ;
- §4 en cas d'échec : les nœuds fautifs, et la dépendance éventuelle.

## Pièces (`SORTIE/<scénario>/`)

- `lecture_tables.log` : le rapport complet, puis le SHA-256 de chaque autre pièce ;
- `resume.json` ;
- `TABLES/<TABLE>.csv` : chaque table à plat, un nœud par ligne ;
- `RESULTATS/<TABLE>.csv` : un appel par ligne, avec `valeur_TAB`, `valeur_CODE`, `ecart`, `ulp`, `statut` et `conforme` ;
- `FIGURES/synthese_tables_*.svg` : une case par table. En bleu les valeurs de la table, en croix vermillon celles du code ; un anneau marque un écart.

Code de retour : 0 conforme, 2 non conforme, 1 erreur. Mécanisme :
`cfd-validation/00_DOC/03_LECTURE_TABLES.md`.
