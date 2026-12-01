# MODELE_AERO — un code Fortran 77 encapsulé en Python

Un projet organisé comme on aimerait recevoir un code à vérifier : les
sources, la documentation, l'encapsulation Python et la validation qui passe
par elle. Le modèle est **factice** mais a la forme des vrais : Mach, α, β,
CDG, propulsion et braquages en entrée, six coefficients en sortie, tables
en dur dans un `BLOCK DATA` (six 2D carrées, une 1D, deux 2D à lecture indirecte dont une
lue seulement au-dessus de Mach 0,8, une 5D en angles polaires au format N/TX/T), initialisation (constantes du calcul), configuration (biais sur CX) puis
calcul par trois `ENTRY`, une sonde de validation après chaque lecture de table, et une consigne
hors grille par axe (saturation en Mach, extrapolation linéaire en α et β).

```
MODELE_AERO/
├── SOURCES/               le code livré (Fortran 77, format fixe, ASCII)
│   ├── aero_dim.inc         dimensions et COMMON des tables
│   ├── aero_probe.inc       COMMON /PROBE/ et /PRBDSP/ : sondes avant et après dispersion
│   ├── aero_tables.f        BLOCK DATA : les tables en dur (généré)
│   ├── aero_interp.f        interpolation 1D / 2D / ND (format N/TX/T), consigne hors grille par axe
│   └── aero_modele.f        AERO : ENTRY AERINI (init), AERCFG (biais sur CX), AERDSP (dispersions), AERCAL
├── DOC/
│   └── 01_SOURCES.md        ce que font les sources, conventions, codes d'erreur
├── PYTHON/                encapsulation f2py (voir PYTHON/README.md)
│   ├── construire.sh        sources → module aerolib*.so (un appel à f2py)
│   ├── modele_f2py.py       classe générique ModeleF2py
│   ├── modele_aero.py       ModeleAero : ce qui est propre à ce code
│   ├── exemple_appel.py
│   ├── exemple_dispersion.py  tirages hors du modèle (cfd-dispersion), polaires en faisceau (batch_plot)
│   ├── calcul_yaml.py       points de vol d'un fichier YAML → CSV (clé « tirage » : dispersions)
│   ├── defauts_init.yaml    valeurs par défaut des arguments d'init, une section par phase
│   ├── lois_dispersion.yaml lois de dispersion et arguments de AERDSP qu'elles remplissent
│   └── exemple_pdv*.yaml
├── VALIDATION/            tests cfd-validation, par l'encapsulation (un répertoire par test)
│   ├── RUN_VALIDATION.sh    lance chaque test dans son répertoire, puis le récapitulatif SORTIE/RECAP.txt
│   ├── recapituler.py
│   ├── tables_modele.py     les tables du modèle, leurs polaires, déclarées une fois pour tous les tests
│   ├── formules_modele.py   les formules du code (dispersion, reconstruction, transport) et ses symétries
│   ├── dispersion_modele.py les dispersions à valider (lois reprises de la classe, sondes, points de vol)
│   ├── controle_dispersion.py  les six contrôles du test 06
│   ├── 01_LECTURE_TABLES/   chaque nœud de chaque table, relu par le code
│   ├── 02_BORNES_TABLES/    au-delà des bornes : sature ou extrapole comme demandé ?
│   ├── 03_INTERPOLATION_TABLES/  entre les nœuds : interpolation multilinéaire ? + polaires
│   ├── 04_FORMULES/         le code calcule-t-il ses formules, respecte-t-il ses symétries ?
│   ├── 05_INTEGRATION/      CSV d'un autre environnement (REFERENCE/), rejoués et comparés
│   └── 06_DISPERSION/       lois tirées et appliquées, réponse au tirage au bit près, loi délivrée
├── VALIDATION_PRODUCTION/ les mêmes tests sans option pour les fausser (--defaut) : à livrer
├── OUTILS/
│   ├── generer_tables.py    régénère SOURCES/aero_tables.f
│   ├── generer_classe.py  début de la classe d'un seul tenant (jusqu'aux défauts), et sa vérification
│   ├── generer_yaml_defauts.py      écrit PYTHON/defauts_init.yaml (valeurs d'init, par phase)
│   ├── generer_yaml_lois.py         écrit PYTHON/lois_dispersion.yaml (lois, arguments de AERDSP)
│   ├── generer_yaml_elementaire.py  écrit PYTHON/exemple_pdv_elementaire.yaml (arguments Fortran)
│   ├── generer_yaml_calcul_aero.py  écrit PYTHON/exemple_pdv.yaml (paramètres de calcul_aero)
│   ├── generer_libelles.py  bloc LIBELLES de VALIDATION/tables_modele.py, à coller
│   ├── domaines_validite.py  domaines de validité des tables, dans les arguments du calcul (figures)
│   ├── squelettes.py      ce que partagent les générateurs (classe, YAML, alignement)
│   └── nettoyer.cmake       efface les sorties (cibles nettoyer, nettoyer_tout)
├── CMakeLists.txt         les commandes de base en un point d'entrée (facultatif)
├── cmake.sh               une cible CMake en une commande (configure build/ au besoin)
├── CMakePresets.json
└── gitignore.exemple      un .gitignore complet pour ce genre de projet (à renommer)
```

## En quelques commandes

```bash
cd PYTHON
bash construire.sh            # gfortran + f2py → aerolib*.so + aerolib.compilation.log
python exemple_appel.py       # un point, un DataFrame de 180 cas
python calcul_yaml.py exemple_pdv.yaml   # points de vol en YAML → SORTIE/exemple_pdv.csv
python calcul_yaml.py exemple_pdv_disperse.yaml   # la même chose, × 20 tirages des dispersions
python exemple_dispersion.py  # tirage hors du modèle, polaires dispersées (cfd-dispersion + cfd-plot)
cd ../VALIDATION
bash RUN_VALIDATION.sh        # tous les tests, puis « TOUT EST À 100 % » ou non
cd ../VALIDATION_PRODUCTION
bash RUN_VALIDATION.sh        # idem, la copie de production (pas de --defaut)
```

`VALIDATION/` est la démonstration : chaque test y a un `--defaut` qui le
fausse exprès, pour montrer à quoi ressemble un échec. `VALIDATION_PRODUCTION/`
est la copie à livrer et à faire tourner pour produire une preuve : mêmes
tables, mêmes tolérances, mêmes verdicts, et aucune option capable de rendre un
test faux (une option inconnue y sort en erreur, code 1, jamais en « non
conforme »).

```python
from modele_aero import ModeleAero

modele = ModeleAero()                      # charge aerolib
sortie = modele.calcul_aero(df, csv="res.csv")  # paramètres standard (csv= : aussi en fichier) → + cx … cn, ierr, sondes, etat, modele…
brut = modele.calcul_aero_elementaire(df_f)  # xref … lref, biaicx, mach … dn (le Fortran tel quel) → + sorties, sondes
```

## Avec CMake

Les mêmes commandes, avec les dépendances en plus : le module est reconstruit
quand une source change, et la validation le construit d'abord. CMake ne
compile rien lui-même, il appelle les scripts ci-dessus, qui restent
utilisables sans lui.

```bash
cmake -B build                       # une fois : choisit Python, vérifie gfortran, numpy (meson, ninja si besoin)
cmake --build build                  # construit PYTHON/aerolib*.so
cmake --build build -t validation    # les six tests, puis SORTIE/RECAP.txt
cmake --build build -t validation_production   # idem avec VALIDATION_PRODUCTION/
cmake --build build -t nettoyer      # efface SORTIE/ et __pycache__/ (nettoyer_tout : et les *.so)
cmake --build build -t aide          # toutes les cibles et les réglages
ctest --test-dir build               # construit, puis un test ctest par test de validation
```

`cmake --build build …` sans le `cmake -B build` d'abord, ou lancé depuis un
autre dossier que celui-ci, donne « build is not a directory ». `cmake.sh` fait
les deux étapes et marche depuis n'importe où :

```bash
bash cmake.sh                        # configure build/ s'il manque, construit le module
bash cmake.sh validation             # n'importe quelle cible, ou plusieurs
```

Les réglages restent ceux de `build/` : `cmake -B build -DFFLAGS="-O3 -march=native"`
une fois, puis `bash cmake.sh` comme d'habitude.

**Par défaut, CMake ne passe ni `FC` ni `FFLAGS`** : `cmake --build build` lance
exactement la même commande que `bash PYTHON/construire.sh` à la main, et f2py
garde ses options (sous numpy.distutils, pour gfortran : `-Wall -g -ffixed-form
-fno-second-underscore -fPIC -O3 -funroll-loops`, affichées à la fin de la
compilation et écrites au journal, « options réelles »). Donner `-DFC=…` ou
`-DFFLAGS=…` ajoute à f2py `--fcompiler/--f77exec/--f90exec` ou `--opt`, ce qui
a déjà fait échouer l'édition de liens sur une machine où la commande nue passe.
Un `build/` configuré avant ce changement garde en cache `FC=gfortran` et
`FFLAGS=-O2` : le reconfigurer avec `cmake -B build -DFC= -DFFLAGS=` (ou effacer
`build/`).

Autres cibles : `exemple`, `domaines` (ci-dessous), `pdv` (points de vol d'un YAML → CSV, `-DPDV_YAML=…`), `lecture`, `bornes`, `interpolation`, `formules`, `integration` (un test
seul), `verifier_tables`, `tables`. Réglages : `-DPYTHON=…` (défaut
`$CFD_VALIDATION_PYTHON`, sinon le venv actif, sinon `python3`), `-DFC=…`,
`-DFFLAGS=…`, `-DMODELE_NOM=…`, `-DVALIDATION_JOBS=4`,
`-DVALIDATION_OPTIONS="--sans-figures"`. Avec CMake ≥ 3.21, les presets
raccourcissent : `cmake --preset defaut`, `cmake --build --preset validation` ;
le preset `o3` construit `aerolib_o3` (`-O3 -ffast-math`) dans `build-o3/`.

## Domaines de validité

```bash
python OUTILS/domaines_validite.py     # → SORTIE/DOMAINES/ (cible CMake « domaines »)
```

Tout vient des déclarations de `VALIDATION/tables_modele.py` (grilles, consignes,
`fixes`, `vers_entrees`) et des `BORNES` de `ModeleAero`. Chaque table est
ramenée aux arguments de AERCAL : directement (`mach`), via un axe (`alpha_rad` →
`alpha`, `abeta` → `beta`, consignes réorientées), par des axes couplés
(`alphat`, `phia` → `alpha`, `beta`) ou fixée (DCXP à `ipropu` = 1). Les
dépendances sont mesurées, pas supposées ; DCXB et DCXB_NEG, deux moitiés d'une
même sonde, sont réunies.

- Terminal et `domaines.csv` : par argument, les BORNES, le **domaine commun**
  (toutes les tables dans leur grille) et les tables qui le limitent — ici Mach
  [0.4, 1.8], par DCXP, quand les BORNES vont de 0.3 à 2.
- `01_synthese.svg` : un bandeau par argument.
- `02_remplissage_<arg>.svg` : une ligne par table (grille, nœuds, consigne
  hachurée au-delà), l'histogramme des nœuds dessous.
- `03_plan_alpha_beta.svg` : la grille polaire de DCMG dans le plan (α, β). Le
  domaine commun 1D ne suffit pas pour une table couplée : α et β sont chacun dans
  la grille, pas leur produit — les coins du rectangle (~4 %) sont hors de αT ≤ 20°,
  hachurés et chiffrés.

Une table lue sous condition (DCXB, Mach > 0,8) ne couvre l'argument qu'au-delà
de la condition, et ce côté ne limite pas le domaine commun : en dessous, le code
ne lit pas la table, il ne sature ni n'extrapole. Le rapport le dit, et la figure
de remplissage hachure ce côté « hors condition ».

`gitignore.exemple` ne s'applique pas tel quel : le copier en `.gitignore` à la
racine d'un projet du même genre.

Prérequis : `gfortran`, numpy ≥ 1.26 ; `meson` et `ninja` (`pip install meson
ninja`) seulement quand f2py passe par meson (Python ≥ 3.12).
Options pour un module plus rapide (mesurées, et ce qu'elles coûtent) :
`PYTHON/README.md`, « Options de compilation ». Le détail de l'encapsulation et la marche à suivre pour un autre
code sont dans `PYTHON/README.md` ; les sources sont expliquées dans
`DOC/01_SOURCES.md`.
