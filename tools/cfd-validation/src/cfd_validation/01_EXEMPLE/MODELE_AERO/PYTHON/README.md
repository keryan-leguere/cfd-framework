# Encapsulation Python (f2py)

Le code Fortran devient un module Python avec f2py, puis une classe dont on
appelle la phase de calcul sur un point ou sur un DataFrame.

```
PYTHON/
├── construire.sh     sources Fortran → module aerolib*.so (un appel à f2py)
├── modele_f2py.py    ModeleF2py : la mécanique, sans rien du modèle aéro
├── modele_aero.py    ModeleAero : la surcouche propre à ce code (conversions, sorties en plus)
├── exemple_appel.py  paramètres standard, arguments Fortran, une constante qui varie
├── calcul_yaml.py    points de vol d'un fichier YAML → CSV
├── exemple_dispersion.py  tirages hors du modèle, polaires dispersées (batch_plot + hook)
├── exemple_pdv.yaml  points de vol en paramètres standard (calcul_aero) — généré
├── exemple_pdv_elementaire.yaml  le même point en arguments Fortran, avec sondes — généré
└── exemple_pdv_disperse.yaml  une polaire × un lot de 20 tirages, sondes avant/après dispersion
```

## 1. Construire le module

```bash
pip install meson ninja             # seulement si f2py passe par meson (voir plus bas)
bash construire.sh                                      # aerolib.cpython-*.so dans ce dossier
FFLAGS="-O3 -ffast-math" bash construire.sh aerolib_o3  # une autre compilation, sous un autre nom
FC=ifx bash construire.sh aerolib /ailleurs             # autre compilateur, autre dossier
```

Les sources sont **un dossier** : `DOSSIER_SOURCES` (ici `../SOURCES`), dont
tout fichier `*.f *.F *.for *.f90 *.F90` est compilé (`MOTIFS`), et `INCLUDES`
la liste des dossiers des `INCLUDE`. Ajouter un fichier au dossier suffit ; n'y
laisser que le code livré.

C'est un script bash de quelques lignes : un appel à `python -m numpy.f2py -c`,
dans un dossier temporaire. Aucun backend n'est imposé
(`--backend meson` échouait là où meson manque) : f2py prend **distutils** tant
que `numpy.distutils` existe (Python < 3.12), **meson** sinon, et
il faut alors `pip install meson ninja`.

Avec distutils, **sans `FC` ni `FFLAGS`, la commande est la plus simple qui soit** :
`python -m numpy.f2py -c -m NOM SOURCES -I…`, rien d'autre, et numpy.distutils
garde ses options (`-O3 -funroll-loops` pour gfortran, relevées dans le journal).
Imposer `--fcompiler`/`--f77exec`/`--opt` à chaque compilation faisait échouer
l'édition de liens sur une machine où la commande nue passait : ces options ne
sont ajoutées que si on les demande — `FC` donné ajoute `--fcompiler`, `--f77exec`
et `--f90exec`, `FFLAGS` donné passe par `--opt` (en variable d'environnement,
numpy.distutils remplacerait aussi `-fPIC`). Avec meson, `FC` et `FFLAGS` (défaut
`-O2`) passent en variables d'environnement, et le dossier de l'interpréteur
(`CFD_VALIDATION_PYTHON`, `python3` par défaut) passe en tête du `PATH`, là où
pip a installé meson et ninja. Le script refuse un source non ASCII (f2py ne le lit pas : un accent
dans un commentaire suffit) et affiche, une fois le module construit, ce que
f2py a exposé :

```
  cx,cy,cz,cl,cm,cn,ierr = aercal(mach,alpha,beta,xg,yg,zg,ipropu,dm,dn)
  aercfg(biaicx)
  aerini(xref,yref,zref,lref)
  COMMON /aertab/
  …
```

Ces signatures viennent des directives placées après chaque `ENTRY` :

```fortran
      ENTRY AERCAL(MACH, ALPHA, BETA, XG, YG, ZG, IPROPU,
     &             CX, CY, CZ, CL, CM, CN, IERR)
Cf2py intent(in) MACH, ALPHA, BETA, XG, YG, ZG, IPROPU
Cf2py intent(out) CX, CY, CZ, CL, CM, CN, IERR
```

Pour un compilateur Fortran, ce sont des commentaires (ligne qui commence par
`C`) : le code reste compilable tel quel. Une sortie `intent(out)` disparaît
des arguments Python et passe dans le tuple rendu. Les sorties gagnent à être
scalaires : chaque scalaire est une colonne nommée.

Le nom du module est figé dans le binaire : deux compilations à comparer se
construisent sous deux noms (`aerolib_o0`, `aerolib_o3`) et se chargent côte
à côte dans le même processus, chacune avec son propre état Fortran.

### Journal de compilation

Chaque compilation écrit `<NOM>.compilation.log` à côté du module, **aussi en
cas d'échec** (le chemin est rappelé à l'écran) :

```
# Compilation f2py de aerolib — réussie
## Machine          système, distribution, processeur, cœurs, mémoire, jeux SIMD,
                    ce que -march=native désigne (znver2…), travail SLURM s'il y en a un
## Compilateurs     FC (chemin, version, cible), FFLAGS, compilateur C de l'enveloppe
## Python et f2py   interpréteur, numpy, backend, meson/ninja, commande f2py
## Sources          SHA-256 de chaque source et de chaque INCLUDE
## Commandes réelles du compilateur Fortran
                    une ligne par source : les options effectivement passées
## Module           SHA-256 et taille du .so produit
## Sortie complète de f2py
```

La rubrique « commandes réelles » est la seule qui fasse foi : avec meson, le
`buildtype=release` ajoute `-O3` *avant* `FFLAGS` (`… -O3 -O2 …` : c'est le
dernier qui l'emporte, donc `-O2`). Le journal se joint à une preuve de
validation : il dit avec quoi le module validé a été construit, et les SHA-256
permettent de vérifier qu'on parle bien du même.

### Options de compilation pour aller plus vite

Mesuré sur ce modèle (un appel `aercal` depuis Python, Ryzen 7 4700U,
gfortran 13) :

| FFLAGS | µs / appel | validation |
|---|---|---|
| `-O0` | 2,0 | — |
| `-O2` (défaut sous meson) | 1,17 | 100 % |
| `-O3 -march=native` | 0,73 | 100 % (4/4, copie de production) |
| `-O3 -march=native -flto` | 0,74 | — |

Pistes, de la plus sûre à la plus risquée :

1. **`-O3 -march=native`** : le gain mesuré ci-dessus. Le binaire n'est valable
   que sur ce type de processeur (le journal dit lequel) ; pour un cluster
   hétérogène ou un module à livrer, viser un niveau x86-64 commun :
   `-O3 -march=x86-64-v3` (AVX2/FMA, tout x86 depuis ~2015) ou `-v2`.
2. **`-funroll-loops`**, **`-fno-semantic-interposition`** : petits gains
   possibles sur les boucles de recherche dans les tables (`CHERCH`) ; à
   mesurer, sans risque numérique.
3. **Optimisation guidée par profil** : compiler `-O3 -fprofile-generate`,
   lancer la validation (elle balaie tout le domaine), recompiler
   `-O3 -fprofile-use -fprofile-correction`. Les tests de validation servent
   alors de jeu d'entraînement.
4. **`-flto`** : n'apporte rien ici (le gain demanderait l'inlining de `CHERCH`
   et `INTE*D` dans `AERO`, d'un fichier à l'autre, et l'éditeur de liens de f2py
   ne reçoit pas l'option) ; à réessayer sur un code où les sous-programmes
   chauds sont dans des fichiers différents.
5. **`-ffast-math` / `-Ofast`** : réordonne les calculs, donc plus de
   bit-à-bit garanti (la référence de `06_INTEGRATION` en est l'exemple : jusqu'à
   64 ULP sur Cm). Avec gfortran < 13, il lie en plus `crtfastmath.o`, qui passe
   **tout le processus Python** en flush-to-zero : numpy et le reste en sont
   affectés. À réserver à une compilation sous un autre nom, comparée à la
   compilation de référence par la validation.

Au-delà des options : à 0,7 µs, l'appel Fortran ne pèse plus beaucoup devant
l'emballage Python de chaque ligne de DataFrame. Le gain suivant viendrait
d'une `ENTRY` qui prend des tableaux (`intent(in) MACH(N)`, boucle en Fortran)
plutôt que d'options supplémentaires.

Pour mettre au point plutôt que pour aller vite :
`FFLAGS="-O0 -g -fcheck=all -ffpe-trap=invalid,zero,overflow -finit-real=snan -Wall"`
(débordements de tableaux, NaN, variables non initialisées).

## 2. Appeler le modèle

Deux couches, deux fichiers.

**`ModeleF2py`** (`modele_f2py.py`) est générique et ne connaît rien du modèle
aéro. Il charge le module, lit les signatures, appelle les phases et lit les
sondes. **Il ne garde aucune valeur d'argument** : pas de constante cachée dans
l'objet, tout vient du DataFrame. Il ne connaît pas non plus les dispersions ni
les tirages : c'est l'affaire de la surcouche (§ 4), qui peut ne pas en avoir.

1. les arguments de chaque phase sont **lus dans la docstring f2py**
   (`aerolib.aercal.__doc__`), en minuscules, dans l'ordre ;
2. `calcul_elementaire(df)` prend **une colonne par argument**, init puis calcul
   (`modele.colonnes_entree` : `xref, yref, zref, lref, biaicx, mach, … dn`), toutes
   obligatoires sauf les dimensions que f2py déduit ;
3. pour chaque ligne, les phases d'init (`PHASES_INIT`, ici `aerini` puis
   `aercfg`) sont toutes rappelées, dans l'ordre, **si l'un de leurs arguments a
   changé** depuis la dernière init faite sur la bibliothèque, puis la phase de
   calcul, par mots-clés ;
4. la sortie est le DataFrame d'entrée (index et autres colonnes compris),
   augmenté des sorties dans l'ordre de la docstring (`cx … cn, ierr`) puis des
   sondes. `calcul_point(**point)` fait la même chose pour un point.

Une valeur non entière dans une colonne entière (`ipropu = 0.5`) est refusée,
pas tronquée ; une sortie déjà présente en entrée aussi. Les phases d'init
n'ont **pas de code de retour** : une init refusée se lit dans les sorties du
calcul (ici `ierr = 1`).

**`ModeleAero`** (`modele_aero.py`) est la surcouche propre à ce code :

```python
from modele_aero import ModeleAero

modele = ModeleAero()                          # charge aerolib, rien d'autre
brut = modele.calcul_aero_elementaire(df_f)    # arguments Fortran tels quels → sorties + sondes
sortie = modele.calcul_aero(df)                # paramètres standard → sorties + colonnes en plus
```

| Fonction | Entrée | Sortie |
|----------|--------|--------|
| `calcul_aero_elementaire` | les arguments de AERCAL, unités et conventions du Fortran (CDG en m, axes FRD, `ipropu` 0/1) ; ceux des phases d'init facultatifs (`defauts_init()`) | + `cx … cn`, `ierr`, sondes |
| `calcul_aero` | `ModeleAero.PARAMETRES`, l'interface standard, toutes obligatoires (voir ci-dessous) ; arguments d'init facultatifs (`defauts_init()`) ; `n_tirage`, `i_disp` en arguments | + les arguments élémentaires calculés, les sorties, et ce qu'ajoute `completer_sorties` (ci-dessous) |

**Paramètres standard** (`PARAMETRES`, chacun avec son sens dans la classe) :

| Paramètre | Sens | Pris en compte par ce code |
|:--|:--|:--|
| `mach`, `alpha`, `beta` | Mach, incidence, dérapage (°) | tables |
| `altitude` | altitude géopotentielle (m), atmosphère standard | pression dynamique, vitesse : efforts, amortissement |
| `dl`, `dm`, `dn` | braquages en roulis, tangage, lacet (°) | `dm`, `dn` ; `dl` **ignoré** |
| `ipropu` | propulsion 0 éteinte / 1 allumée | table propulsive |
| `pp1`, `pp2`, `pp3` | paramètres propulsifs libres | **ignorés** |
| `p`, `q`, `r`, `alpha_point`, `beta_point` | vitesses angulaires, axes corps FRD (°/s) | amortissement (surcouche) |
| `xg_mm`, `yg_mm`, `zg_mm` | CDG en mm, axes corps **FLU** | transport des moments |

Un paramètre que le code n'utilise pas (`PARAMETRES_IGNORES`) est accepté ; une valeur
non nulle donne un avertissement, puisque le résultat est celui de la valeur nulle.
Le CDG garde le suffixe `_mm` : le Fortran a aussi des `xg, yg, zg`, en mètres et en FRD.

**`i_disp`, `n_tirage`** : `calcul_aero(df, n_tirage, i_disp=…)`. `i_disp = 0` donne le
nominal, et un `n_tirage` donné en même temps est refusé, car contradictoire. `i_disp = 1`
donne le dispersé, avec `n_tirage` obligatoire. Sans `i_disp`, le calcul est dispersé si et
seulement si `n_tirage` est donné. La sortie porte une colonne `i_disp`.

**Ce qu'ajoute `completer_sorties`** :

- **Atmosphère standard et vitesse** : `temperature`, `pression`, `rho`, `son`, `vitesse`,
  `pdyn`.
- **Amortissement** (`amortissement.yaml`, `FICHIER_AMORTISSEMENT`) :
  - les dérivées `clp`, `cmq`, `cmap` (Cm_α̇), `cnr`, `cnbp` (Cn_β̇), interpolées en Mach ;
  - leurs contributions `dcl_amort`, `dcm_amort`, `dcn_amort` ;
  - les coefficients totaux `cl_tot`, `cm_tot`, `cn_tot`.

  Le Fortran n'a pas de dérivées dynamiques : c'est une donnée de la surcouche. Avec
  `FICHIER_AMORTISSEMENT = None`, des vitesses angulaires non nulles sont refusées.
- **Efforts** au CDG, axes corps FRD : `fx`, `fy`, `fz` (N), `mx`, `my`, `mz` (N·m), à
  partir des coefficients totaux, de `SREF` et de `lref`.
- **Domaine** : `idomai` et `domaine` (son nom), lus dans `DOMAINES`, écrits dans la
  classe : 1 subsonique, 2 transsonique, 3 supersonique. Chaque domaine est un intervalle
  `min ≤ x < max` par paramètre, et deux domaines qui se recouvrent sont refusés à la
  construction. `idomai = 0` dans trois cas : hors de `BORNES_PARAMETRES`, dans aucun
  domaine, ou `ierr ≠ 0`.
- `etat` (IERR lisible), `modele`, `version`, `bibliotheque`.

La carte d'identité de la fusée (`../CARACTERISTIQUE_MODELE/`) n'appelle que
`calcul_aero`.

`calcul_aero` = `vers_elementaire` (conversions : unités, signes, valeurs par
défaut) → `calcul_aero_elementaire` → `completer_sorties` (tout ce qu'on veut
retrouver en plus dans le vecteur de sortie). Une colonne en convention Fortran
(`xg`, `yg`, `zg`) mêlée aux paramètres standard est refusée : on passe par l'un
ou par l'autre. **La validation passe par `calcul_aero_elementaire`** : elle
teste le code, pas la surcouche.

**Init par défaut.** Les deux fonctions complètent les arguments des phases
d'init par `ModeleAero.defauts_init()` (`completer_init`) — `defauts_init.yaml`
pour AERINI et AERCFG, le tirage neutre des lois pour AERDSP : une colonne absente, ou
vide sur certaines lignes, prend le défaut ; une valeur donnée prime. Les
arguments de AERCAL restent obligatoires. `ModeleF2py.calcul_elementaire`, le
générique, n'a toujours aucune valeur par défaut : c'est la surcouche du code
qui les connaît.

`ModeleAero.DEFAUTS_CALCUL` donne aussi une valeur à chaque argument de AERCAL
(`mach`, `alpha` … `dn`), **que le modèle n'utilise jamais pour calculer** : un
point de vol s'écrit en entier. C'est le point où une table ne pilote pas
l'argument, repris tel quel par la validation (`tables_modele.DEFAUTS =
ModeleAero.defauts_complets()`) : les valeurs par défaut s'écrivent une fois,
dans le modèle. `modele.defauts` les rend dans l'ordre des colonnes et dit
s'il en manque ; une clé qui n'est pas un argument de la bonne phase (faute de
frappe, argument d'init dans `DEFAUTS_CALCUL`) est refusée à la construction.

**CSV.** Les trois fonctions prennent `csv=` : `modele.calcul_aero(df,
csv="resultats.csv")` rend le DataFrame **et** l'écrit (dossier créé au
besoin, `ecrire_csv`). Les réels sont écrits par `repr`, le plus court texte
qui redonne le même double (`0.8`) : relu exactement (`float_precision=
"round_trip"` avant pandas 3). Un index nommé (`set_index("cas")`) est gardé en
première colonne ; l'index 0, 1, 2… par défaut ne l'est pas.

**L'état Fortran est global au processus.** Les variables `SAVE` d'AERINI sont
les mêmes pour tous les objets construits sur `aerolib`. La dernière init faite
sur chaque bibliothèque est suivie au niveau du module : deux objets, ou deux
lignes, aux `lref` différentes donnent chacun le bon résultat, au prix d'une
réinit à chaque alternance.

**Sondes** (`SONDES = ("probe",)`). Blocs COMMON que le code remplit en
cours de calcul pour la validation : chaque valeur lue dans une table y est
recopiée (`VALID_TAB_CX` …, voir `DOC/01_SOURCES.md` § 8). Avant chaque appel,
leurs variables réelles sont remises à **NaN** ; après l'appel, elles sont
rendues avec les sorties, sous leur nom f2py (`valid_tab_cx`), en colonnes
`float64`. Une sonde que l'appel n'a pas atteinte vaut donc NaN, jamais la
valeur de l'appel précédent. Les variables sont lues dans la docstring f2py du
bloc ; une sonde tableau ou homonyme d'une sortie est refusée.

Les sondes sont **facultatives** — un code pas encore sondé n'a pas de bloc —,
réglées par `sondes=` à la construction :

| `ModeleAero(…, sondes=)` | blocs de `SONDES` |
|---|---|
| `None` (défaut) | lus s'ils existent ; un absent est ignoré avec un avertissement (`modele.sondes_absentes`) |
| `True` | tous exigés : erreur s'il en manque un (c'est ce que fait la validation, `tables_modele.charger_modele`) |
| `False` | aucun lu, aucune colonne `valid_tab_*` |

Les sorties du code n'en dépendent pas. Pour un autre code sans sondes du tout,
`SONDES = ()` dans la sous-classe.

**`lire("bloc.variable")`** rend une copie d'une variable de COMMON (casse
indifférente), avec la forme et l'ordre d'indices du Fortran : `TCX(NM, NA)`
donne `(7, 7)`, `[i, j]` valant `TCX(I+1, J+1)`. C'est là que les tests de
table prennent leurs tables et leurs grilles : telles que le code les voit.

## 3. Points de vol depuis un fichier YAML

```bash
python calcul_yaml.py exemple_pdv.yaml                  # → SORTIE/exemple_pdv.csv (clé « sortie »)
python calcul_yaml.py mes_pdv.yaml --sortie res.csv     # ailleurs
```

```yaml
fonction: calcul_aero              # ou calcul_aero_elementaire (arguments Fortran tels quels)
sortie: SORTIE/exemple_pdv.csv     # relatif au YAML (défaut : <nom du YAML>.csv à côté)
sondes: false                      # true : sorties sondées valid_tab_* dans le CSV (défaut false)
commun: {beta: 0.0, altitude: 0.0, dl: 0.0, dm: 0.0, dn: 0.0, ipropu: 0, pp1: 0.0, pp2: 0.0, pp3: 0.0,
         p: 0.0, q: 0.0, r: 0.0, alpha_point: 0.0, beta_point: 0.0, xg_mm: 1200.0, yg_mm: 0.0, zg_mm: 0.0}
pdv:
  - nom: balayage_alpha            # colonne « bloc » du CSV
    mach: [0.8, 1.2]               # liste
    alpha: {de: 0, a: 10, pas: 2}  # plage avec pas : 0, 2, …, 10 (bornes comprises)
  - nom: balayage_mach
    mach: {de: 0.4, a: 1.8, n: 8}  # plage en n points
    alpha: 5.0                     # scalaire
```

Chaque bloc est le **produit croisé** de ses clés, la dernière variant le plus
vite ; les blocs sont mis bout à bout ; `commun` complète chaque bloc, qui peut
le surcharger. Les noms de clés sont ceux de la fonction appelée. Les
arguments des phases d'init (`xref … lref`, `biaicx`, `bcx … fdcmg`) sont facultatifs
**avec les deux fonctions** : absents, ou absents d'un bloc seulement, ils prennent
`ModeleAero.defauts_init()` sur ces lignes (les deux exemples les laissent en
commentaire).

Les deux exemples sont **générés** depuis la classe, un script chacun —
`OUTILS/generer_yaml_calcul_aero.py` écrit `exemple_pdv.yaml` depuis `PARAMETRES`
/ `DEFAUTS_PARAMETRES`, `OUTILS/generer_yaml_elementaire.py` écrit
`exemple_pdv_elementaire.yaml` depuis les arguments f2py et `DEFAUTS_CALCUL` — et
partent du même point : ils donnent les mêmes coefficients (testé). Après un
changement de la classe :

```bash
python ../OUTILS/generer_yaml_elementaire.py --module aerolib --depuis modele_aero:ModeleAero --ecraser
python ../OUTILS/generer_yaml_calcul_aero.py --module aerolib --depuis modele_aero:ModeleAero --ecraser
```

Sans `--ecraser`, un fichier existant qui diffère n'est pas remplacé (code 1) ;
`--sortie FICHIER` écrit ailleurs.

`sondes: true` ajoute les sorties sondées des COMMON de `ModeleAero.SONDES` que
le code a : un bloc absent (`/PRBDSP/` d'un code sans dispersion) n'est qu'un
avertissement, mais il en faut au moins un (erreur, code 1, sur un code pas
encore sondé) ; `sondes: false` (défaut) ne les
lit pas du tout, ce qui marche sur tout code. Toute autre valeur que
`true`/`false` est refusée. Une plage,
une fonction ou une clé de premier niveau mal écrites sont refusées avec leur
emplacement (`pdv[0].alpha : …`), code 1. Depuis `MODELE_AERO/` : `cmake --build
build -t pdv` (fichier : `-DPDV_YAML=…`).

## 4. Dispersions : tirées hors du modèle, appliquées par AERDSP

Le modèle a une phase d'init de plus, **AERDSP**, qui reçoit des biais et des
facteurs d'échelle **déjà tirés** et les applique à chaque valeur lue dans une
table, juste après sa sonde, avant les incréments et le transport des moments :

| coefficient | arguments | dispersion |
|---|---|---|
| CX, CZ, CM, CN | `bcx, fcx` … `bcn, fcn` | `c' = B + F · c` |
| CY, CL | `fcy`, `fcl` | `c' = F · c` (facteur seul) |
| ΔCX propulsion, ΔCm gouvernes | `fdcxp`, `fdcmg` | `c' = F · c` (facteur seul) |

C'est la convention `lineaire` de cfd-dispersion (`biais + FE · c`). La
valeur lue est sondée dans la table (`valid_tab_*`, COMMON /PROBE/), puis deux
sondes encadrent la dispersion (COMMON /PRBDSP/) : la **nominale** juste avant
(`valid_dsp_<c>_nom`) et la **dispersée** (`valid_dsp_<c>`). Ici nominale et
valeur lue sont égales ; un autre code peut calculer entre les deux, et c'est la
nominale qui sert de référence. Les noms : `ModeleAero.SONDE_NOMINALE` et
`SONDE_DISPERSEE` (`{c}` = le coefficient en minuscules), coefficient par
coefficient par `ModeleAero.sondes_dispersion()` — à adapter aux noms de votre
code.

Tout ce qui touche aux dispersions est dans `modele_aero.py` : `ModeleF2py`, le
générique, n'en sait rien (un test le vérifie).

**Les lois sont dans un YAML**, `lois_dispersion.yaml` (`ModeleAero.FICHIER_LOIS`),
écrit par `OUTILS/generer_yaml_lois.py` et modifié à la main : la convention,
puis une loi par coefficient au format de cfd-dispersion, avec les arguments
Fortran qui en reçoivent le biais (`arg_biais`, `null` : facteur seul) et le
facteur (`arg_fe`), alignés en colonnes :

```yaml
convention: lineaire
lois:
  CX:   {arg_biais: bcx,  arg_fe: fcx,   Biais_Type: 5, Biais_M: 0.0, Biais_ET: 0.01,  FE_Type: 6, FE_M: 1.0, FE_ET: 0.08}
  CY:   {arg_biais: null, arg_fe: fcy,   Biais_Type: 1, Biais_M: 0.0, Biais_ET: 0.0,   FE_Type: 5, FE_M: 1.0, FE_ET: 0.1}
  ...
```

`ET` est une **demi-étendue** (σ = ET/2 en gaussienne). Une `correlation:`
facultative suit la forme de `charger_lois_yaml`. Le fichier est lu sans
cfd-dispersion et vérifié à la construction : arguments d'init existants,
aucun nommé deux fois, `arg_biais: null` seulement avec un biais nul.

**Les valeurs par défaut des arguments d'init sont dans un YAML aussi**,
`defauts_init.yaml` (`FICHIER_DEFAUTS`, mécanisme générique de `ModeleF2py`,
écrit par `OUTILS/generer_yaml_defauts.py`), une section par phase : AERINI et
AERCFG. **AERDSP n'y est pas** : ses valeurs par défaut sont le **tirage neutre**
que cfd-dispersion résout depuis les lois et leur convention (biais 0, facteur
1 en `lineaire`) — rien à écrire à la main selon la convention. cfd-dispersion
est donc requis dès qu'un modèle a des lois ; `FICHIER_LOIS = None` : pas de
dispersion, et plus besoin de lui.

**Appeler avec dispersion** : `n_tirage`, le nombre de tirages, sur les deux calculs.
Les tirages sont faits **hors du modèle** (cfd-dispersion), et chaque ligne de
`df` est rejouée pour chacun — le même tirage à tous les points, ce que
cfd-dispersion appelle un plan croisé :

```python
modele = ModeleAero()
modele.calcul_aero(df)                                   # un tirage, neutre : tirage = 0
modele.calcul_aero(df, n_tirage=300, graine=1)           # 6 points × 300 tirages = 1 800 lignes
modele.calcul_aero(df, n_tirage=300, methode="lhs")      # mc (défaut) | lhs | sobol
modele.calcul_aero_elementaire(df_avec_bcx_fcx…)         # un tirage écrit à la main dans les arguments
plat = modele.vers_cfd_dispersion(sortie)                # au format de cfd-dispersion
cd.valider_lot(plat, modele.lois(), unique_par=("tirage",))
```

Le tirage n'est écrit **qu'une fois**, dans les arguments `bcx … fdcmg` qu'il
remplit, plus son numéro, colonne `tirage` (0 … n−1). `vers_cfd_dispersion`
renomme ces arguments en `<COEFF>_Biais` / `<COEFF>_FE` (`<COEFF>_Biais` = 0 pour
un facteur seul), et ajoute `<COEFF>` (la dispersée) et `<COEFF>_nominal` (la
nominale juste avant la dispersion) pour chaque coefficient dont la sortie a les
deux sondes — `sondes=True` les exige toutes et nomme celles qui manquent (au
lieu d'un `KeyError` plus loin), `sondes=False` n'en ajoute aucune : la forme
que lisent `valider_lot` et les figures `*_par_pdv` de cfd-dispersion. Les lois ne sont
jamais recopiées sur les lignes : `modele.lois()` les donne. Refusés, avec le
message : `n_tirage` non entier ou < 1, `n_tirage` **et** des colonnes `bcx …`
ou `tirage` déjà présentes, `n_tirage` sur un modèle sans lois.

Le COMMON `/PRBDSP/` est une sonde comme une autre : un code qui ne l'a pas
calcule, exemples et YAML compris, avec un avertissement (seul le test 05 de
la validation l'exige).

En YAML, la clé `tirage` (voir `exemple_pdv_disperse.yaml`) :

```yaml
tirage: neutre                                 # le défaut : un tirage neutre, numéro 0
tirage: {n: 20, graine: 2026, methode: lhs}    # n_tirage = 20, croisé avec les points
```

`exemple_dispersion.py` (cible CMake `exemple_dispersion`) montre la chaîne
complète : un point neutre puis dispersé, sondes avant/après ; `calcul_aero(polaire,
n_tirage=50)` sur une polaire en alpha × deux Mach ; `vers_cfd_dispersion` puis
`valider_lot` ; puis `cfd_plot.batch_plot` sur
la polaire **neutre** (les courbes) avec `hook_dispersion_tableau(lot)` en
`on_before_save` (faisceau, enveloppe, ±kσ), et la planche « un panneau par
Mach ». Point à retenir : `serie=` du hook est le **libellé** (`label`) de la
courbe nominale, pas la clé du `configuration_dict` — sinon le hook ne trouve
pas la courbe et laisse la figure nue, sans erreur.

La validation des dispersions (lois tirées, lois appliquées, réponse au bit
près, loi délivrée) est le test 05, `../VALIDATION/05_DISPERSION/`.

## 5. Pour un autre code

1. après chaque `ENTRY` (ou en tête de chaque `SUBROUTINE` appelée de
   l'extérieur), une ligne `Cf2py intent(in)`, et une ligne `Cf2py intent(out)`
   pour la phase de calcul (les phases d'init n'ont pas de code de retour) ;
2. dans `construire.sh`, `DOSSIER_SOURCES` (et au besoin `MOTIFS`, `INCLUDES`) ;
3. une sous-classe, sur le modèle de `ModeleAero`. **Ne pas recopier les noms
   d'arguments à la main** : une fois le module construit,

   ```bash
   python ../OUTILS/generer_classe.py --module moncode           # liste les routines
   python ../OUTILS/generer_classe.py --module moncode --calcul moncal --init monini moncfg \
       --classe ModeleMonCode --nom MONCODE --version 2.1
   python ../OUTILS/generer_yaml_defauts.py --module moncode --calcul moncal --init monini moncfg
   python ../OUTILS/generer_yaml_elementaire.py --module moncode --calcul moncal --init monini moncfg
   python ../OUTILS/generer_yaml_lois.py --module moncode --calcul moncal --init monini mondsp --phase mondsp
   ```

   `generer_classe.py` imprime **le début de la classe d'un seul tenant**, à
   coller en une fois : de la ligne `class ModeleMonCode(ModeleF2py):` jusqu'après
   les défauts — docstring, `BIBLIOTHEQUE`, `DOSSIER`, `PHASES_INIT`,
   `PHASE_CALCUL`, `SONDES` (un COMMON de scalaires réels est proposé en sondes),
   `NOM`, `VERSION`, `PARAMETRES`, `DEFAUTS_PARAMETRES`, puis `FICHIER_DEFAUTS`
   (le YAML des valeurs d'init, que `generer_yaml_defauts.py` écrit : une section
   par phase, une ligne par argument avec son type) et `DEFAUTS_CALCUL` avec
   **une ligne par argument**, dans l'ordre et avec le type que f2py expose. Suivent `BORNES`, le domaine `(min, max)` de chaque
   argument (un argument de calcul sans bornes reçoit `(v, v)` marqué `À
   RENSEIGNER`, un argument d'init reste en commentaire), puis `COMBINAISONS`,
   les valeurs que `--combinaisons` combine par défaut dans la validation. Avec
   `--depuis` une classe qui a des lois de dispersion (le modèle aéro), la ligne
   `FICHIER_LOIS` suit ; sans, rien : un code générique n'a pas de dispersion.
   `generer_yaml_lois.py` écrit le YAML des lois : avec `--depuis`, celles de la
   classe, vérifiées contre le module (chaque argument de la phase des lois en
   reçoit une) ; sans, un squelette — une entrée par argument de `--phase`, loi
   constante neutre, à regrouper en coefficients et à remplir. Tout ce qui est
   généré est **aligné en colonnes** (clés, valeurs, commentaires ; une colonne
   par clé de loi), pour qu'une valeur se change à la main sans chercher. Les méthodes (`vers_elementaire`, `completer_sorties`…) se
   placent dessous ; `--sortie FICHIER` écrit aussi le bloc dans un fichier.
   `generer_yaml_elementaire.py` **écrit** `exemple_pdv_elementaire.yaml`
   (arguments Fortran) ; une fois la classe écrite et ses `PARAMETRES` déclarés,
   `generer_yaml_calcul_aero.py --depuis modele_moncode:ModeleMonCode` **écrit**
   `exemple_pdv.yaml` (pour `calcul_aero`). Un fichier existant qui diffère n'est
   remplacé qu'avec `--ecraser`. Les valeurs à remplir valent 0 ou 0.0 selon le
   type et sont marquées `À RENSEIGNER` (leur nombre est affiché : un 0 oublié
   passe pour une valeur).
   `--depuis modele_moncode:MonCode` part d'une classe existante (ses phases et
   ses valeurs, après une modification du Fortran par exemple) et la **vérifie**
   contre le module : phase absente, clé hors de sa phase, argument sans valeur,
   réel donné à un entier, sondes oubliées — code 1 si quelque chose cloche.
   La liste des COMMON clôt la sortie : ce sont les `lire("bloc.var")` des tables
   de `VALIDATION/tables_modele.py`.
   Une fois les tables déclarées, `generer_libelles.py` imprime le bloc
   `LIBELLES` de `tables_modele.py` (`--tables` pour un autre fichier, `--module`
   pour un autre module) : une clé par axe et par table des déclarations, la
   valeur du bloc existant quand la clé y est déjà, sinon `0` marqué `À
   RENSEIGNER` avec, en commentaire, la description de la table ou le sens de
   l'axe d'après `PARAMETRES`. Les clés qui ne servent plus restent en commentaire.


```python
class MonCode(ModeleF2py):
    BIBLIOTHEQUE = "moncode"
    DOSSIER = Path(__file__).resolve().parent
    PHASES_INIT = ("monini",)          # 0, 1 ou plusieurs, dans l'ordre d'appel
    PHASE_CALCUL = "moncal"
    SONDES = ("probe",)                # COMMON de sondes, s'il y en a

    def calcul_elementaire_moncode(self, df):   # les arguments Fortran tels quels
        return self.calcul_elementaire(df)

    def calcul_moncode(self, df):               # paramètres standard → conversions → sorties en plus
        return self.completer(self.calcul_elementaire(self.convertir(df)))  # convertir, completer : à écrire
```

Limites :
une seule phase de calcul ; pas d'entrée tableau en colonne (refusée, nommée) ;
une sortie tableau devient `nom_1 … nom_n`.
