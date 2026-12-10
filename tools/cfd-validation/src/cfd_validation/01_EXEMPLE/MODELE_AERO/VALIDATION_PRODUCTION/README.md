# Validation du modèle aéro

Ce dossier est la **campagne de validation livrée** du modèle aéro
(`../SOURCES/`, encapsulé en Python dans `../PYTHON/1_ELEMENTAIRE/`). Ses six tests appellent
le code Fortran compilé tel quel. Chacun produit des pièces traçables : rapport
complet, CSV, figures, `resume.json` et empreintes SHA-256. Une campagne se
termine par un récapitulatif, conforme ou non, test par test.

Aucune option ne fausse un test : ce qui est vérifié est exactement ce que
déclarent les fichiers de ce dossier.

## Ce que la campagne établit

| Test | Identifiant | La question |
|---|---|---|
| `01_LECTURE_TABLES/` | VAL-TAB-01 | Appelé sur chaque nœud de chaque table, le code rend-il la valeur de la table ? |
| `02_BORNES_TABLES/` | VAL-TAB-02 | Au-delà des bornes, sature-t-il ou extrapole-t-il comme le veut chaque axe ? |
| `03_INTERPOLATION_TABLES/` | VAL-TAB-03 | Entre les nœuds, rend-il l'interpolation multilinéaire de la table ? Il trace aussi les polaires. |
| `04_FORMULES/` | VAL-FOR-04 | Calcule-t-il ses formules (dispersion, reconstruction, transport des moments, amortissement, efforts, domaine de vol) et respecte-t-il ses symétries ? |
| `05_DISPERSION/` | VAL-DSP-05 | Les biais et facteurs tirés suivent-ils les lois du modèle, et le code les applique-t-il comme prévu ? |
| `06_INTEGRATION/` | VAL-INT-06 | Redonne-t-il, cas par cas, les résultats obtenus dans un autre environnement (`REFERENCE/*.csv`) ? |

Les tests 01 à 03 lisent ce que le code a réellement lu grâce aux **sondes** :
une copie de chaque valeur lue dans une table (COMMON `/PROBE/`) et de chaque
valeur dispersée (COMMON `/PRBDSP/`). Le test 04 juge ce que le code fait de
ces valeurs. Le test 06 juge le résultat final, tel qu'un utilisateur le voit.

## Prérequis

- Python ≥ 3.9 avec `cfd-validation` installé (`pip install -e tools/cfd-validation`).
- Pour le test 05, `cfd-dispersion` ; pour les figures, `cfd-plot`.
- Un compilateur Fortran (gfortran) et `numpy.f2py`, pour construire le module, une fois :

  ```bash
  cd ../PYTHON && bash construire.sh       # écrit aerolib*.so et aerolib.compilation.log
  ```

`aerolib.compilation.log` garde la trace de la construction : machine,
compilateur, options réellement passées, SHA-256 des sources et du module.

## Lancer la campagne

```bash
bash RUN_VALIDATION.sh                   # les six tests, puis le récapitulatif
bash RUN_VALIDATION.sh --sans-figures    # une option est transmise à chaque test
```

Depuis `MODELE_AERO/`, `cmake -B build && cmake --build build -t validation_production`
fait la même chose et construit le module s'il manque.

`CFD_VALIDATION_PYTHON` choisit l'interpréteur (`python3` par défaut). Un test
se lance aussi seul, depuis son répertoire ; ses options sont dans son README :

```bash
cd 01_LECTURE_TABLES && python 01_lecture_tables.py --combinaisons
```

## Lire le résultat

```
==============================================================================
RÉCAPITULATIF DE LA VALIDATION — 2026-12-01T10:12:44+00:00 (UTC)
==============================================================================
Test                     Verdict       Détail                   Conformes
------------------------------------------------------------------------------
01_LECTURE_TABLES        CONFORME      15/15 tables, 43975 appels    100 %
02_BORNES_TABLES         CONFORME      15/15 tables, 41229 appels    100 %
03_INTERPOLATION_TABLES  CONFORME      15/15 tables, 426723 appels    100 %
04_FORMULES              CONFORME      50/50 contrôles, 2000 points    100 %
05_DISPERSION            CONFORME      6/6 contrôles, 2000 points    100 %
06_INTEGRATION           CONFORME      19/19 sorties, 1208 lignes    100 %
------------------------------------------------------------------------------
6/6 tests conformes — TOUT EST À 100 %
==============================================================================
```

- Le pourcentage est la part des valeurs conformes. Il n'est **jamais arrondi à
  100 %** tant qu'une seule valeur manque.
- « Appels » compte les valeurs jugées. Un point hors de la condition de
  lecture d'une table (voir plus bas) est appelé, mais il n'est pas jugé et ne
  compte pas ici.
- Code de retour de chaque test : **0** conforme, **2** non conforme, **1**
  erreur (module absent, option inconnue, fichier illisible). Une erreur ne peut
  donc jamais être lue comme un verdict.
- `RUN_VALIDATION.sh` rend 0 si les six tests sont conformes, 1 sinon.

Où sont les pièces :

```
VALIDATION_PRODUCTION/
├── SORTIE/RECAP.txt                        le récapitulatif ci-dessus
└── <TEST>/SORTIE/
    ├── RUN_VALIDATION.txt                  la sortie terminal du test
    └── RUN_VALIDATION/                     ses pièces
        ├── <test>.log                      le rapport complet, puis le SHA-256 de chaque autre pièce
        ├── resume.json                     verdict et chiffres, lus par recapituler.py
        ├── RESULTATS/*.csv                 une ligne par appel : entrées, valeur attendue, valeur du code, écart, ULP, statut
        └── FIGURES/ (ou POLAIRES/)         les figures, en SVG
```

Un test lancé à la main écrit ses pièces dans `<TEST>/SORTIE/<scénario>/`, ou
dans le dossier passé par `--sortie`.

## Ce qui est déclaré, et où

Les tests n'écrivent ni une valeur de table ni une tolérance. Tout ce qu'ils
vérifient est déclaré une fois, dans quatre fichiers :

| Fichier | Ce qu'il déclare |
|---|---|
| `tables_modele.py` | Les tables (15 tables, une déclaration chacune). Pour chacune : valeurs et grilles **lues dans le COMMON** du code, sonde, passage des colonnes aux entrées du modèle, consigne hors bornes par axe, conditions de lecture, tolérance et sa justification. S'y ajoutent les polaires à tracer et les libellés des figures. |
| `formules_modele.py` | Les formules et les symétries que le code doit respecter (test 04). |
| `dispersion_modele.py` | Les points de vol, les tables dispersées, la taille du lot et du faisceau des polaires du test 05. Les lois n'y sont pas recopiées : elles viennent de `../PYTHON/3_DONNEES/lois_dispersion.yaml`. |
| `06_INTEGRATION/REFERENCE/` | Les résultats de l'autre environnement, un CSV par campagne. |

Les **valeurs par défaut** des arguments ne s'écrivent pas ici. Elles servent
d'entrée quand une table ne pilote pas un argument, et viennent de `../PYTHON/3_DONNEES/` :

- `defauts_init.yaml` pour les phases d'initialisation ;
- le tirage neutre des lois pour les dispersions ;
- `defauts_calcul.yaml` pour le calcul.

Un modèle à qui il manque une valeur est refusé avant le premier appel
(code 1).

Trois façons de déclarer une table méritent d'être connues. Elles sont
détaillées dans `../DOC/01_SOURCES.md` §4.4 à 4.6.

- **Lecture indirecte.** DCZR est tabulée en radians, alors que le code reçoit
  des degrés : `vers_entrees` refait le passage inverse de celui du code. DCXB
  est tabulée en |β| : `absolus=("beta",)` la fait jouer en β > 0 et en β < 0,
  et ses polaires vont de −11° à 11°, la moitié négative marquée « Miroir ».
- **Format N/TX/T.** La table 5D des gouvernes, DCMG, est stockée en trois
  tableaux :
  - `NTDCMG(5)`, le nombre de points de chaque paramètre ;
  - `TXDCMG(5, 7)`, les grilles, le paramètre en premier indice ;
  - `TDCMG(6, 5, 5, 7, 5)`, les valeurs.

  `TableReference.depuis_ntx` en tire grilles et valeurs.
- **Lecture sous condition.** DCXB n'est lue qu'au-dessus de Mach 0,8, ce que
  déclare `conditions={"mach": "> 0.8"}`. Ses nœuds à Mach 0,3, 0,6 et 0,8 sont
  appelés mais pas jugés, et le rapport les compte « hors condition ». C'est la
  formule de CX (test 04) qui vérifie que le code n'ajoute rien en dessous.

## Pour un autre code

On garde la structure et les scripts, et on réécrit les fichiers de
déclaration :

1. `tables_modele.py` : `declarer_tables`, `POLAIRES`, `LIBELLES`. Les grilles
   et les valeurs se lisent dans le COMMON (`modele.lire("bloc.variable")`),
   jamais recopiées.
2. `formules_modele.py` : une `Formule` par relation de la spécification, une
   `Symetrie` par symétrie.
3. `dispersion_modele.py` : `POINTS_DE_VOL` et `TABLES`.
4. `06_INTEGRATION/REFERENCE/` : les CSV de l'autre environnement. Les alias
   d'en-têtes (`ALIAS`) et les tolérances sont dans `06_integration.py`.

Les mécanismes sont décrits dans `cfd-validation/00_DOC/` : `03_LECTURE_TABLES.md`,
`04_BORNES_TABLES.md`, `05_INTERPOLATION_TABLES.md`, `06_FORMULES.md`.

## Synchronisation avec la démonstration

`../VALIDATION/` contient les mêmes tests, plus une option `--defaut` par test
qui le fausse exprès pour montrer à quoi ressemble un échec. Ce dossier-ci en
est la copie de livraison. Toute modification de l'un se reporte dans l'autre.

Les tests de `cfd-validation` vérifient que :

- les deux `tables_modele.py` déclarent les mêmes tables ;
- `formules_modele.py`, `dispersion_modele.py`, `recapituler.py` et les CSV de `REFERENCE/` sont identiques octet pour octet ;
- les deux `RUN_VALIDATION.sh` ne diffèrent que par leurs commentaires ;
- aucun script d'ici n'accepte `--defaut`.
