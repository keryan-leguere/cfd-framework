# Encapsulation Python (f2py)

Le code Fortran devient un module Python avec f2py, puis un modèle qu'on appelle
sur un DataFrame. Trois dossiers, un par question :

```
PYTHON/
├── construire.sh      sources Fortran → module aerolib*.so (un appel à f2py)
├── modele_f2py.py     la mécanique f2py, commune à tous les codes : ne se touche pas
├── calcul_yaml.py     points de vol d'un YAML → CSV, par l'une ou l'autre des deux couches
│
├── 1_ELEMENTAIRE/     LE FORTRAN TEL QUEL — ce que juge VALIDATION/
│   ├── modele_aero_elementaire.py     module, phases ENTRY, version, fichiers de données
│   ├── exemple_elementaire.py
│   └── exemple_pdv_elementaire.yaml   points de vol en arguments Fortran
│
├── 2_SURCOUCHE/       LES GRANDEURS D'USAGE — ce qu'utilise CARACTERISTIQUE_MODELE/
│   ├── modele_aero.py                 la forme standard : 19 paramètres, 26 sorties
│   ├── exemple_calcul_aero.py
│   ├── exemple_dispersion.py          tirages, polaires en faisceau (batch_plot)
│   ├── exemple_pdv.yaml               points de vol en paramètres d'usage
│   └── exemple_pdv_disperse.yaml      une polaire × 20 tirages, sondes comprises
│
└── 3_DONNEES/         LES VALEURS — rien d'autre que des nombres
    ├── defauts_init.yaml              valeurs par défaut des phases d'init
    ├── defauts_calcul.yaml            défaut, domaine, combinaisons des arguments du calcul
    └── lois_dispersion.yaml           lois des dispersions
```

Chaque couche n'appelle que celle du dessus : `2_SURCOUCHE` → `1_ELEMENTAIRE` →
`modele_f2py.py` → le module compilé. La physique est dans le Fortran (tables,
amortissement, efforts, domaine de vol) ; l'atmosphère vient de **cfd-atm**, la gestion
des tirages de **cfd-validation** (`Dispersions`) et de **cfd-dispersion**.

| Paquet | Demandé par |
|---|---|
| numpy, pandas, pyyaml | partout |
| cfd-validation | `1_ELEMENTAIRE` (`Dispersions`) et `VALIDATION/` |
| cfd-dispersion | un modèle qui a des lois ; pas avec `Dispersions(None)` |
| cfd-atm | `2_SURCOUCHE` |
| cfd-plot | `exemple_dispersion.py` et les figures |

Pour brancher un autre code : § 6.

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
  cx,cy,cz,cl,cm,cn,fx,fy,fz,mx,my,mz,idomai,ierr = aercal(mach,alpha,beta,…,vit,pdyn)
  aercfg(biaicx)
  aerdsp(bcx,fcx,fcy,…,fdcmg)
  aerini(xref,yref,zref,lref,sref)
  COMMON /aertab/
  …
```

Ces signatures viennent des directives placées après chaque `ENTRY` :

```fortran
      ENTRY MONCAL(MACH, ALPHA, IPROPU, CX, CZ, IERR)
Cf2py intent(in) MACH, ALPHA, IPROPU
Cf2py intent(out) CX, CZ, IERR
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

Ordres de grandeur, mesurés sur une version antérieure du modèle, sans
amortissement ni efforts (un appel `aercal` depuis Python, Ryzen 7 4700U,
gfortran 13) :

| FFLAGS | µs / appel | validation |
|---|---|---|
| `-O0` | 2,0 | — |
| `-O2` (défaut sous meson) | 1,17 | 100 % |
| `-O3 -march=native` | 0,73 | 100 % |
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

## 2. `1_ELEMENTAIRE` : le Fortran tel quel

```python
import sys; sys.path.insert(0, "PYTHON/1_ELEMENTAIRE")
from modele_aero_elementaire import ModeleAeroElementaire

modele = ModeleAeroElementaire()
modele.calcul_aero_elementaire(df)                           # un tirage neutre
modele.calcul_aero_elementaire(df, n_tirage=300, graine=1)   # chaque ligne × 300 tirages
```

`df` a une colonne par argument de AERCAL, dans les unités et conventions du Fortran
(CDG en m, axes FRD). On récupère `df`, plus les sorties (`cx … ierr`) et les sondes.

Le fichier ne fait que **configurer** :

| Ligne | Ce qu'elle dit |
|---|---|
| `NOM`, `VERSION` | repris dans les rapports et dans l'affichage des calculs |
| `BIBLIOTHEQUE`, `DOSSIER` | le module de `construire.sh`, et où le chercher |
| `PHASES_INIT` | les ENTRY d'initialisation, dans l'ordre d'appel (0, 1 ou plusieurs) |
| `PHASE_CALCUL` | l'ENTRY du calcul, une seule |
| `SONDES` | les COMMON de sondes ; `()` si le code n'en a pas |
| `FICHIER_DEFAUTS`, `FICHIER_CALCUL` | deux YAML de `3_DONNEES/` |
| `DISPERSIONS` | `Dispersions(<lois.yaml>)`, ou `Dispersions(None)` sans dispersion |

**Les arguments d'init sont facultatifs** : une colonne absente, ou vide sur certaines
lignes, prend `defauts_init.yaml` ; une valeur donnée prime. **Ceux du calcul sont
obligatoires** : un point de vol s'écrit en entier.

Ce que fait la mécanique (`modele_f2py.py`) :

- les arguments sont **lus dans la docstring f2py**, jamais recopiés à la main ;
- les phases d'init sont toutes rappelées, dans l'ordre, dès que l'un de leurs arguments
  change d'une ligne à l'autre. Les variables `SAVE` étant communes à tout le processus,
  la dernière init est suivie par bibliothèque : deux objets aux `lref` différentes
  donnent chacun le bon résultat ;
- une valeur non entière dans une colonne entière (`ipropu = 0.5`) est refusée, pas
  tronquée ; une sortie déjà présente en entrée aussi ;
- une init refusée n'a pas de code de retour : elle se lit dans le calcul (`ierr = 1`) ;
- `csv=` écrit aussi le résultat (réels au plus court texte qui redonne le même double).

**Sondes.** Les variables réelles des COMMON de `SONDES` sont remises à NaN avant chaque
appel et rendues en colonnes après : une sonde non atteinte vaut NaN, jamais la valeur
de l'appel précédent. Elles sont facultatives :

| `sondes=` à la construction | Effet |
|---|---|
| `None` (défaut) | lues si elles existent, avertissement sinon |
| `True` | toutes exigées — ce que fait la validation |
| `False` | aucune lue |

**`modele.lire("aertab.tcx")`** rend une copie d'une variable de COMMON, dans la forme
et l'ordre d'indices du Fortran : c'est là que la validation prend les tables.

## 3. `2_SURCOUCHE` : les grandeurs d'usage

```python
import sys; sys.path.insert(0, "PYTHON/2_SURCOUCHE")
from modele_aero import ModeleAero

modele = ModeleAero()
modele.calcul_aero(df)                                       # nominal
modele.calcul_aero(df, n_tirage=300, graine=1)               # dispersé
modele.calcul_aero(df, csv="resultats.csv")                  # et en fichier
modele.calcul_aero(df, verbose=False)                        # sans affichage
```

**La forme est la même pour tous les codes**, quel que soit le Fortran dessous. Repère : axes corps
FRD (x vers l'avant, y à droite, z vers le bas), origine **au nez**.

| Paramètres | Unité |
|---|---|
| `Mach`, `Altitude_m` | –, m (atmosphère standard) |
| `alpha_deg`, `beta_deg` | ° |
| `DL`, `DM`, `DN` | ° — braquages en roulis, en tangage, en lacet |
| `P_deg`, `Q_deg`, `R_deg`, `alpha_point`, `beta_point` | °/s |
| `xcdg`, `ycdg`, `zcdg` | m depuis le nez ; `xcdg` < 0 |
| `iPropu`, `PP1`, `PP2`, `PP3` | – |

| Sorties | |
|---|---|
| `CA CN CY Cl Cm Cn` | statiques ; `CA = −CX`, `CN = −CZ` ; moments **au CDG** |
| `Clp CYr Cmq CNq Cnr` | amortissement (1/rad, vitesse réduite par L/2V) : roulis par P, force latérale et lacet par R, force normale et tangage par Q |
| `Cmap Cnbp` | amortissement temporel, en `alpha_point` et `beta_point` |
| `CA_tot CN_tot CY_tot Cl_tot Cm_tot Cn_tot` | avec l'amortissement |
| `Fx Fy Fz Mx My Mz` | efforts au CDG, axes FRD (N, N·m), avec les totaux |
| `iDomai` | domaine de vol, 0 hors domaine |

Colonnes rendues, dans l'ordre :

| # | Colonnes | Exemple |
|---|---|---|
| 1 | les paramètres d'entrée (toutes les colonnes de `df`) | `Mach`, `Altitude_m`, `xcdg` |
| | puis `tirage` et `i_disp` (0 nominal, 1 dispersé) | |
| 2 | les 26 sorties | `CA`, `CN`, `Cm`, `Cm_tot`, `Fx`, `iDomai` |
| 3 | les entrées élémentaires, préfixées `elem_` | `elem_xg`, `elem_vit`, `elem_bcx` |
| 4 | les sorties élémentaires et les sondes, préfixées `elem_` | `elem_cx`, `elem_ierr`, `elem_valid_tab_cx` |

Ce qui est propre au code tient en quelques lignes, au-dessus d'un bas de fichier commun à tous :

| Morceau | Contenu |
|---|---|
| `X_NEZ` | abscisse du nez dans le repère du Fortran (m) : ici 4,9, l'origine étant au culot |
| `PARAMETRES` | références et bornes du code ; elles ne servent pas à calculer (noms et ordre fixes) |
| `PARAMETRES_IGNORES`, `SORTIES_NULLES` | ce que ce code ne prend pas, ou ne modélise pas |
| `DOMAINES`, `ETATS` | `iDomai` et le code d'erreur, en clair, pour l'affichage |
| `vers_elementaire` | paramètres → arguments du Fortran : unités, axes, atmosphère |
| `vers_sorties` | sorties du Fortran → sorties standard : noms et signes |

Une sortie oubliée dans `SORTIES`, ou un argument oublié dans `vers_elementaire`, est
signalée par `OUTILS/verifier_modele.py`.

Rien n'est modélisé ici. `Cl`, `Cm`, `Cn` sont les moments **statiques** rendus par AERCAL ; les
efforts `Fx … Mz` sont calculés par le Fortran avec l'amortissement, et les `_tot` s'en déduisent
(`mx / (pdyn · sref · lref)`…). Ce Fortran (fictif, donc incomplet) n'a pas les amortissements
en force `CYr` et `CNq` : ils sont rendus **nuls**, ce que supposent ses efforts, et l'affichage le
rappelle. Un vrai code les calcule et les ajoute à `CY_tot` et `CN_tot`. Un paramètre
que le code n'utilise pas (`DL`, `PP1` à `PP3`) est accepté ; une valeur non nulle donne un
avertissement, comme un `xcdg` positif (CDG devant le nez).

Pour une autre atmosphère : `ATMOSPHERE = AtmosphereModel.isa_offset(10.0)`.

### L'affichage d'un calcul

Les deux couches affichent ce qu'elles font : nom et version du modèle en tête (une fois par
modèle), ce qui varie et ce qui est fixe, le nombre de calculs, une barre d'avancement, puis le
temps et le compte des domaines et des codes d'erreur. `verbose=False` les rend muettes, à la
construction (pour tous les appels) ou à l'appel. Dans un fichier ou un tube, la barre disparaît
et le reste s'écrit en clair. `calcul_yaml.py` a l'option `--silencieux`.

### L'appeler d'un autre dossier : `OUTILS/charger_modele.py`

```python
import sys; sys.path.insert(0, "/chemin/MODELE_AERO/OUTILS")   # ou copier charger_modele.py à côté du script
from charger_modele import charger_modele

m = charger_modele("/chemin/MODELE_AERO")      # réel, relatif, ~ ou lien symbolique
df = m.ModeleAero().calcul_aero(points)        # et m.ModeleAeroElementaire, m.ErreurModele
```

| Situation | Ce qui se passe |
|---|---|
| même dossier rappelé, rien de changé | le même objet, sans rien recharger |
| `.py`, YAML ou module compilé modifié | tout est rechargé, même retouché dans la seconde |
| objet construit avant la modification | garde son code et son Fortran ; les YAML d'init et de lois, eux, sont relus à chaque calcul |
| lien redirigé vers un autre dossier | l'autre modèle |
| deux modèles aux mêmes noms (`ModeleAero`, `aerolib`) | chacun ses classes, ses données et son état Fortran |
| le script a déjà un module `modele_aero` | il le garde, le modèle chargé n'y touche pas |
| dossier faux, lien cassé, module non construit | une erreur qui dit quoi et où |

`python OUTILS/charger_modele.py CHEMIN` dit ce qui serait chargé, et d'où.

## 4. `3_DONNEES` : les valeurs

**`defauts_init.yaml`** — une section par phase d'init, `argument: valeur`. La phase des
dispersions n'y est pas : ses valeurs par défaut sont le **tirage neutre** que
cfd-dispersion déduit des lois et de leur convention.

**`defauts_calcul.yaml`** — une ligne par argument du calcul :

```yaml
mach:  {defaut: 0.8, min: 0.3,   max: 2.0}
alpha: {defaut: 0.0, min: -20.0, max: 20.0,  combinaisons: [-5.0, 0.0, 5.0]}
q:     {defaut: 0.0, min: -360.0, max: 360.0, combinaisons: non}
```

`defaut` : la valeur de l'argument dans la validation quand aucune table ne le pilote.
`min`, `max` : son domaine, d'où viennent les points du test 04. `combinaisons` : ses
valeurs pour `--combinaisons` ; `non` : jamais discrétisé par `--combinaisons N`.

**`lois_dispersion.yaml`** — la convention, puis une loi par coefficient au format de
cfd-dispersion, avec les arguments Fortran qui en reçoivent le biais et le facteur :

```yaml
convention: lineaire          # c' = B + F · c
lois:
  CX: {arg_biais: bcx,  arg_fe: fcx, Biais_Type: 5, Biais_M: 0.0, Biais_ET: 0.01, FE_Type: 6, FE_M: 1.0, FE_ET: 0.08}
  CY: {arg_biais: null, arg_fe: fcy, Biais_Type: 1, Biais_M: 0.0, Biais_ET: 0.0,  FE_Type: 5, FE_M: 1.0, FE_ET: 0.1}
```

`ET` est une **demi-étendue** (σ = ET/2 en gaussienne). `arg_biais: null` : facteur seul.

## 5. Dispersions

Les biais et facteurs sont **tirés hors du modèle** et passés à AERDSP, qui les applique
à chaque valeur lue, avant les incréments et le transport des moments. Les scripts d'ici
ne portent que la configuration (une ligne, `DISPERSIONS`) ; lire les lois, tirer,
croiser et renommer est fait par `cfd_validation.Dispersions`.

```python
sortie = modele.calcul_aero(df, n_tirage=300, graine=1, methode="lhs")   # mc | lhs | sobol
plat = modele.vers_cfd_dispersion(sortie)                                # CX_Biais, CX_FE, CX, CX_nominal…
cd.valider_lot(plat, ModeleAeroElementaire.DISPERSIONS.lois(), unique_par=("tirage",))
```

- Le même tirage sert à toutes les lignes de `df` : 6 points × 300 tirages = 1 800 lignes,
  numérotées dans `tirage`.
- Un tirage écrit à la main se donne directement dans `bcx … fdcmg`, sans `n_tirage`.
- Deux sondes encadrent chaque dispersion : `valid_dsp_<c>_nom` juste avant,
  `valid_dsp_<c>` juste après. D'autres noms se déclarent à la construction :
  `Dispersions(fichier, sonde_nominale="…{c}…", sonde_dispersee="…{c}…")`.
- Un code sans le COMMON `/PRBDSP/` calcule normalement, avec un avertissement ; seul le
  test 05 de la validation l'exige.

`2_SURCOUCHE/exemple_dispersion.py` va du lot de tirages aux polaires en faisceau. À
retenir : `serie=` du hook de cfd-dispersion est le **libellé** de la courbe nominale,
pas la clé du `configuration_dict`.

### Points de vol dans un YAML

```bash
python calcul_yaml.py 2_SURCOUCHE/exemple_pdv.yaml                # → 2_SURCOUCHE/SORTIE/exemple_pdv.csv
python calcul_yaml.py 1_ELEMENTAIRE/exemple_pdv_elementaire.yaml
python calcul_yaml.py mes_pdv.yaml --sortie res.csv
```

```yaml
fonction: calcul_aero              # ou calcul_aero_elementaire
sortie: SORTIE/mes_pdv.csv         # relatif au YAML
sondes: false                      # true : les valid_tab_* et valid_dsp_* en plus
tirage: {n: 20, graine: 2026}      # facultatif ; absent : un tirage neutre
commun: {beta_deg: 0.0, Altitude_m: 0.0}  # … et les autres paramètres
pdv:
  - nom: balayage_alpha            # colonne « bloc » du CSV
    Mach: [0.8, 1.2]                   # liste
    alpha_deg: {de: 0, a: 10, pas: 2}  # plage, bornes comprises ; ou {de, a, n}
```

Chaque bloc est le produit croisé de ses clés, la dernière variant le plus vite ;
`commun` complète chaque bloc. Une clé mal écrite est refusée avec son emplacement
(`pdv[0].alpha_deg : …`), code 1.

## 6. Brancher un autre code

Presque tout se génère ; il reste des nombres à écrire.

**a. Le Fortran.** Après chaque `ENTRY` (ou en tête de chaque `SUBROUTINE` appelée), une
ligne `Cf2py intent(in)`, et `Cf2py intent(out)` pour les sorties du calcul. Sources en
ASCII, dans `SOURCES/`. Puis `bash construire.sh moncode`.

**b. Les neuf fichiers, d'un coup.**

```bash
python ../OUTILS/generer_tout.py --module moncode              # liste les routines du module
python ../OUTILS/generer_tout.py --module moncode --calcul moncal \
    --init monini mondsp --lois mondsp --nom MONCODE --version 2.1 --ecraser
```

`--lois` : la phase qui reçoit biais et facteurs ; ne pas la donner si le code n'a pas de
dispersion. À ce stade, `calcul_aero` tourne déjà, sous la forme standard.

**c. Les valeurs.** Remplacer les marques `À RENSEIGNER` de `3_DONNEES/`. Puis :

```bash
python ../OUTILS/verifier_modele.py          # ce qui manque ou se contredit ; code 0 quand tout est bon
python ../OUTILS/generer_yaml_elementaire.py --ecraser
python ../OUTILS/generer_exemple_elementaire.py --ecraser
```

La validation peut commencer (`../VALIDATION/README.md`) : elle n'a pas besoin de la suite.

**d. La surcouche.** Elle a déjà les 19 paramètres et les 26 sorties standard. Les arguments et
sorties du Fortran reconnus à leur nom (`alpha`, `xg`, `pdyn`, `cx`, `mz`…) sont reliés ; un argument
non reconnu vaut 0, une sortie non reconnue NaN, et chacun porte `À RENSEIGNER`. Dans
`2_SURCOUCHE/modele_aero.py`, il reste à donner `X_NEZ`, les domaines et les codes d'erreur, et à
**relire chaque ligne** de `vers_elementaire` et `vers_sorties` : un nom reconnu ne prouve ni
l'unité ni le signe. Puis :

```bash
python ../OUTILS/verifier_modele.py                              # arguments, bornes, sorties
python ../CARACTERISTIQUE_MODELE/caracteriser.py --controler     # axes, unités, moments au CDG
python ../OUTILS/generer_yaml_calcul_aero.py --ecraser
python ../OUTILS/generer_exemple_surcouche.py --ecraser
```

| Fichier | Outil qui l'écrit | À la main |
|---|---|---|
| `1_ELEMENTAIRE/modele_aero_elementaire.py` | `generer_classe.py` | rien |
| `1_ELEMENTAIRE/exemple_pdv_elementaire.yaml` | `generer_yaml_elementaire.py` | rien |
| `1_ELEMENTAIRE/exemple_elementaire.py` | `generer_exemple_elementaire.py` | rien |
| `2_SURCOUCHE/modele_aero.py` | `generer_surcouche.py` | le nez, les domaines, une relecture |
| `2_SURCOUCHE/exemple_pdv.yaml` | `generer_yaml_calcul_aero.py` | rien |
| `2_SURCOUCHE/exemple_calcul_aero.py` | `generer_exemple_surcouche.py` | rien |
| `3_DONNEES/defauts_init.yaml` | `generer_yaml_defauts.py` | les valeurs |
| `3_DONNEES/defauts_calcul.yaml` | `generer_yaml_calcul.py` | défauts et domaines |
| `3_DONNEES/lois_dispersion.yaml` | `generer_yaml_lois.py` | les lois |

Sans option, ces outils relisent le modèle en place et réécrivent le fichier à
l'identique. Un fichier existant qui diffère n'est remplacé qu'avec `--ecraser`.

Limites : une seule phase de calcul ; pas d'argument tableau en colonne (refusé, nommé) ;
une sortie tableau devient `nom_1 … nom_n`.
