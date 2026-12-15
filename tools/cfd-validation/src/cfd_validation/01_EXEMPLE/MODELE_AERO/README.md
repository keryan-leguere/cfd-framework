# MODELE_AERO — un code Fortran 77 encapsulé en Python

Un projet organisé comme on aimerait recevoir un code à vérifier : les
sources, la documentation, l'encapsulation Python et la validation qui passe
par elle. Le modèle est **factice** mais a la forme des vrais : Mach, α, β,
CDG, propulsion, braquages et vitesses angulaires en entrée, six coefficients, les efforts
et le domaine de vol en sortie, tables
en dur dans un `BLOCK DATA` (six 2D carrées, six 1D, deux 2D à lecture indirecte dont une
lue seulement au-dessus de Mach 0,8, une 5D en angles polaires au format N/TX/T), initialisation (constantes du calcul), configuration (biais sur CX) puis
dispersions puis calcul par quatre `ENTRY`, une sonde de validation après chaque lecture de table, et une consigne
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
│   ├── 01_SOURCES.md        ce que font les sources, conventions, codes d'erreur
│   └── CARTE_MENTALE_A3.pdf tout le projet sur une page A3 : quoi remplir, quoi lancer
├── PYTHON/                encapsulation, en trois dossiers (voir PYTHON/README.md)
│   ├── construire.sh        sources → module aerolib*.so (un appel à f2py)
│   ├── modele_f2py.py       la mécanique f2py, commune à tous les codes
│   ├── calcul_yaml.py       points de vol d'un YAML → CSV
│   ├── 1_ELEMENTAIRE/       le Fortran tel quel : module, phases, version — jugé par VALIDATION/
│   ├── 2_SURCOUCHE/         grandeurs d'usage : paramètres, sorties, conversions —
│   │                        utilisées par CARACTERISTIQUE_MODELE/
│   └── 3_DONNEES/           valeurs d'init, défauts et domaines du calcul, lois de dispersion
├── VALIDATION/            tests cfd-validation, par l'encapsulation (un répertoire par test)
│   ├── RUN_VALIDATION.sh    lance chaque test dans son répertoire, puis le récapitulatif SORTIE/RECAP.txt
│   ├── recapituler.py
│   ├── tables_modele.py     les tables du modèle, leurs polaires, déclarées une fois pour tous les tests
│   ├── formules_modele.py   les formules du code (dispersion, reconstruction, transport, efforts, domaine)
│   │                        et ses symétries
│   ├── dispersion_modele.py les dispersions à valider : tables, points de vol, tolérances
│   ├── 01_LECTURE_TABLES/   chaque nœud de chaque table, relu par le code
│   ├── 02_BORNES_TABLES/    au-delà des bornes : sature ou extrapole comme demandé ?
│   ├── 03_INTERPOLATION_TABLES/  entre les nœuds : interpolation multilinéaire ? + polaires
│   ├── 04_FORMULES/         le code calcule-t-il ses formules, respecte-t-il ses symétries ?
│   ├── 05_DISPERSION/       lois tirées et appliquées, réponse au tirage au bit près, loi délivrée ;
│   │                        polaires dispersées (faisceau contre la loi, sans verdict)
│   └── 06_INTEGRATION/      CSV d'un autre environnement (REFERENCE/), rejoués et comparés
├── VALIDATION_PRODUCTION/ les mêmes tests sans option pour les fausser (--defaut) : à livrer
├── CARACTERISTIQUE_MODELE/  carte d'identité aéro de la fusée par calcul_aero seul : polaires,
│   │                        stabilité, équilibrage, manœuvrabilité, dynamique, performances
│   ├── caracteriser.py      le script (voir CARACTERISTIQUE_MODELE/README.md)
│   ├── vehicule.yaml        données hors aéro : masses, CDG, inerties, butées, propulsion, CAO
│   └── INTERFACE.md         y brancher un modèle qui ne suit pas ce paquet (EXEMPLE_EXTERNE/)
├── OUTILS/
│   ├── generer_tables.py    régénère SOURCES/aero_tables.f
│   ├── charger_modele.py    charge un modèle depuis n'importe quel script, par son chemin
│   ├── generer_tout.py      pose d'un coup les neuf fichiers d'un nouveau code dans PYTHON/
│   ├── verifier_modele.py   dit ce qui manque ou se contredit dans les trois dossiers
│   ├── generer_classe.py            1_ELEMENTAIRE/modele_aero_elementaire.py
│   ├── generer_yaml_elementaire.py  1_ELEMENTAIRE/exemple_pdv_elementaire.yaml
│   ├── generer_exemple_elementaire.py  1_ELEMENTAIRE/exemple_elementaire.py
│   ├── generer_surcouche.py         2_SURCOUCHE/modele_aero.py (forme standard)
│   ├── generer_yaml_calcul_aero.py  2_SURCOUCHE/exemple_pdv.yaml
│   ├── generer_exemple_surcouche.py  2_SURCOUCHE/exemple_calcul_aero.py
│   ├── generer_yaml_defauts.py      3_DONNEES/defauts_init.yaml
│   ├── generer_yaml_calcul.py       3_DONNEES/defauts_calcul.yaml
│   ├── generer_yaml_lois.py         3_DONNEES/lois_dispersion.yaml
│   ├── generer_libelles.py  bloc LIBELLES de VALIDATION/tables_modele.py, à coller
│   ├── domaines_validite.py  domaines de validité des tables, dans les arguments du calcul (figures)
│   ├── inspecter_modele.py   page HTML autonome : tables, lois, résultats de la dernière validation
│   ├── squelettes.py, gabarits/   ce que partagent les générateurs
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
python 1_ELEMENTAIRE/exemple_elementaire.py             # arguments Fortran → sorties, sondes
python 2_SURCOUCHE/exemple_calcul_aero.py               # paramètres d'usage → CA, CN, efforts…
python calcul_yaml.py 2_SURCOUCHE/exemple_pdv.yaml      # points de vol en YAML → CSV
python calcul_yaml.py 2_SURCOUCHE/exemple_pdv_disperse.yaml   # la même chose, × 20 tirages
python 2_SURCOUCHE/exemple_dispersion.py                # polaires dispersées (cfd-dispersion, cfd-plot)
python ../OUTILS/verifier_modele.py                     # les trois dossiers sont-ils complets ?
cd ../VALIDATION
bash RUN_VALIDATION.sh        # tous les tests, puis « TOUT EST À 100 % » ou non
cd ../VALIDATION_PRODUCTION
bash RUN_VALIDATION.sh        # idem, la copie de production (pas de --defaut)
cd ../CARACTERISTIQUE_MODELE
python caracteriser.py        # carte d'identité de la fusée → SORTIE/CARTE_IDENTITE.html (site) et .pdf
```

`VALIDATION/` est la démonstration : chaque test y a un `--defaut` qui le
fausse exprès, pour montrer à quoi ressemble un échec. `VALIDATION_PRODUCTION/`
est la copie à livrer et à faire tourner pour produire une preuve : mêmes
tables, mêmes tolérances, mêmes verdicts, et aucune option capable de rendre un
test faux (une option inconnue y sort en erreur, code 1, jamais en « non
conforme »).

```python
from modele_aero_elementaire import ModeleAeroElementaire   # PYTHON/1_ELEMENTAIRE
from modele_aero import ModeleAero                          # PYTHON/2_SURCOUCHE

ModeleAeroElementaire().calcul_aero_elementaire(df_f)       # le Fortran tel quel : + sorties, sondes
ModeleAero().calcul_aero(df, csv="res.csv")                 # paramètres, sorties standard, puis elem_*
```

D'un script placé n'importe où, pour un modèle ou plusieurs à la fois :

```python
import sys; sys.path.insert(0, "/chemin/MODELE_AERO/OUTILS")   # ou copier charger_modele.py à côté du script
from charger_modele import charger_modele

v1, v2 = charger_modele("/chemin/MODELE_V1"), charger_modele("lien_vers_V2")
ecart = v2.ModeleAero().calcul_aero(df)["CA"] - v1.ModeleAero().calcul_aero(df)["CA"]
```

Les deux calculent côte à côte même s'ils portent les mêmes noms ; un modèle recompilé ou
modifié est rechargé au prochain `charger_modele`. Détails : `PYTHON/README.md`, § 3.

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

Autres cibles : `exemple`, `exemple_dispersion`, `verifier_modele`, `domaines` (ci-dessous), `inspection` (ci-dessous), `pdv` (points de vol d'un YAML → CSV, `-DPDV_YAML=…`), `lecture`, `bornes`, `interpolation`, `formules`, `dispersion`, `integration` (un test
seul), `verifier_tables`, `tables`. Réglages : `-DPYTHON=…` (défaut
`$CFD_VALIDATION_PYTHON`, sinon le venv actif, sinon `python3`), `-DFC=…`,
`-DFFLAGS=…`, `-DMODELE_NOM=…`, `-DVALIDATION_JOBS=4`,
`-DVALIDATION_OPTIONS="--sans-figures"`. Avec CMake ≥ 3.21, les presets
raccourcissent : `cmake --preset defaut`, `cmake --build --preset validation` ;
le preset `o3` construit `aerolib_o3` (`-O3 -ffast-math`) dans `build-o3/`.

## Inspection

```bash
python OUTILS/inspecter_modele.py      # → SORTIE/INSPECTION/inspection.html (cible CMake « inspection »)
```

Une page HTML d'un seul fichier, à ouvrir dans un navigateur, sans réseau. On y
voit les quinze tables de `VALIDATION/tables_modele.py` en coupes et en grille, les
lois de `PYTHON/3_DONNEES/lois_dispersion.yaml` et leur bande autour de chaque table. Si
`RUN_VALIDATION.sh` est déjà passé, la page reprend aussi ses résultats : les
verdicts, et pour les tests 01 à 03 le détail par table, marqué ≠ quand la
table a changé depuis. `--resultats DOSSIER…` relit d'autres sorties,
`--sans-resultats` n'en relit aucune. Détails : `00_DOC/07_INSPECTION.md` du
paquet.

## Domaines de validité

```bash
python OUTILS/domaines_validite.py     # → SORTIE/DOMAINES/ (cible CMake « domaines »)
```

Tout vient des déclarations de `VALIDATION/tables_modele.py` (grilles, consignes,
`fixes`, `vers_entrees`) et des domaines de `PYTHON/3_DONNEES/defauts_calcul.yaml`
(appelés BORNES). Chaque table est
ramenée aux arguments de AERCAL : directement (`mach` ; `beta` pour DCXB,
tabulée en |β| et donc couverte de −10° à 10°), via un axe (`alpha_rad` →
`alpha`, consignes réorientées), par des axes couplés (`alphat`, `phia` →
`alpha`, `beta`) ou fixée (DCXP à `ipropu` = 1). Les dépendances sont mesurées,
pas supposées ; deux déclarations d'une même sonde sont réunies.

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
ninja`) seulement quand f2py passe par meson (Python ≥ 3.12). Paquets du dépôt :
`cfd-validation`, `cfd-dispersion`, `cfd-atm` (surcouche), `cfd-plot` (figures).
Options pour un module plus rapide (mesurées, et ce qu'elles coûtent) :
`PYTHON/README.md`, « Options de compilation ». Le détail de l'encapsulation et la marche à suivre pour un autre
code sont dans `PYTHON/README.md` ; les sources sont expliquées dans
`DOC/01_SOURCES.md`.

## Validation physique : les figures de post-traitement

Les tests de `VALIDATION/` prouvent que le code fait **ce qu'on a écrit** : il
lit ses tables, interpole, sature et compose les coefficients comme la
spécification le dit. Ils ne disent pas si ce qu'on a écrit est **la bonne
physique**. Une fois le modèle vérifié, il reste à le regarder comme un
aérodynamicien. Ce qui suit est la liste des figures standard, dans l'ordre où
on les fait d'habitude. `CARACTERISTIQUE_MODELE/` en trace la plupart.

Conventions, à fixer une fois pour toutes avant de tracer :

- **Les axes.** Le modèle est en axes corps FRD : x vers l'avant, z vers le bas
  (`DOC/01_SOURCES.md`). Les figures se lisent plus facilement avec les
  coefficients usuels : force normale `CN = −CZ`, force axiale `CA = −CX` si
  `CX` est compté vers l'avant. Il faut vérifier ces signes sur un cas connu
  avant tout le reste.
- **Les moments** se tracent au centre de gravité, pas au point de référence.
  `calcul_aero` le fait déjà : les moments qu'il rend sont transportés au CDG
  demandé.
- **Le calibre** est le diamètre D. Ici `LREF` = 0,2 m est le diamètre.

Les données s'obtiennent avec `ModeleAero.calcul_aero(df)` sur une grille de
points de vol, comme `PYTHON/2_SURCOUCHE/exemple_pdv.yaml`. Les figures se tracent avec
cfd-plot : `batch_plot` pour les polaires, `batch_carto` pour les cartes à deux
paramètres.

### 1. Polaires de base : le modèle a-t-il la bonne forme ?

| Figure | Ce qu'on vérifie |
|---|---|
| `CN(α)` et `Cm(α)` au CDG, une courbe par Mach | Linéarité aux petits α, non-linéarité au-delà de ~10° (portance de corps). `CN(0) = 0` et `Cm(0) = 0` à gouvernes nulles, par symétrie. `CN` est impair en α. |
| `CY(β)`, `Cn(β)` contre `CN(α)`, `Cm(α)` | Pour une fusée axisymétrique (ou à ailerons en croix), le plan latéral doit reproduire le plan longitudinal, au signe près. |
| `CA(M)` à α = 0, propulsion allumée et éteinte | Le pic transsonique (vers M 1 à 1,2), la décroissance en supersonique, et l'écart culot moteur allumé / éteint. C'est la courbe qui fait l'apogée. |
| `CA(α)` par Mach | Une croissance lente avec α, sans saut. |
| `CN_α(M)` | Une croissance en subsonique (≈ 1/√(1 − M²)), un maximum transsonique, puis une décroissance en supersonique. Un saut entre deux nœuds de Mach trahit une table mal construite. |

Une cassure, un saut ou un changement de signe isolé désigne presque toujours
une valeur de table, pas la physique.

### 2. Stabilité statique : la fusée revient-elle face au vent ?

C'est la figure qu'on demande en premier pour une fusée.

- **Les dérivées** `CN_α(M)` et `Cm_α(M)` au CDG, par différences finies autour
  de α = 0 (par exemple α = ±1°). Une fusée est statiquement stable si un α
  positif crée un moment qui le réduit : `Cm_α < 0` avec un moment cabreur
  compté positif. Il faut vérifier ce sens sur la convention du modèle.
- **Le centre de poussée** :

  ```
  x_cp = x_ref − L_ref · Cm_α,ref / CN_α
  ```

  `Cm_α,ref` est pris au point de référence. On le trace contre M, et contre α
  à quelques Mach : il recule en général quand α augmente, avec la portance de
  corps. Le signe est à valider sur un cas connu, par exemple un corps sans
  ailerons, dont le centre de poussée est loin devant.
- **La marge statique en calibres** :

  ```
  MS = (x_cg − x_cp) / D
  ```

  En repère FRD, avec x vers l'avant, elle est positive quand le CDG est devant
  le centre de poussée. On la trace contre M pour **deux CDG au moins** :
  propulseur plein (décollage) et vide (fin de combustion). Le CDG avance
  pendant la combustion, ce qui augmente la marge. Une carte `MS(M, x_cg)` par
  `batch_carto` montre tout le domaine d'un coup.
- **Les critères.** La pratique courante pour une fusée non pilotée est une
  marge d'environ 1,5 à 2 calibres. Trop faible, la fusée est instable ; trop
  forte, elle girouette dans le vent. Le cahier des charges de Planète Sciences
  pour les fusées expérimentales borne aussi `CN_α` et le produit
  `MS × CN_α` ; il faut prendre les valeurs de la version en vigueur. Les
  limites se tracent en traits horizontaux sur la figure `MS(M)`.

### 3. Stabilité dynamique : comment revient-elle, et à quelle vitesse ?

La stabilité statique dit seulement que la fusée revient vers α = 0. La
stabilité dynamique dit **comment** elle y revient : à quelle fréquence, avec
quel amortissement, et si le roulis peut entretenir l'oscillation. Pour une
fusée, elle est aussi importante que la marge statique.

Les dérivées d'amortissement (Clp, Cmq, Cmα̇, Cnr, Cnβ̇) sont cinq tables en Mach du
Fortran (`DOC/01_SOURCES.md` § 5), vérifiées par les tests 01 à 03 comme les autres. Le
Fortran est fictif, donc incomplet. La forme standard de la surcouche compte cinq
amortissements, `Clp, CYr, Cmq, CNq, Cnr`, plus les deux temporels `Cmap, Cnbp`. Ce code n'a
ni `CYr` ni `CNq`, que la surcouche rend nuls, et il lui manque `Cl_δ`, ou le calage des
ailerons, pour une fusée mise en roulis.

Les modes à regarder sont les suivants.

- **L'oscillation d'incidence**, ou mode d'incidence (« short period »), en
  tangage et en lacet. La pulsation propre au CDG s'écrit :

  ```
  ω_n = √( −Cm_α · q · S · D / I_yy )
  ```

  L'amortissement réduit, sous sa forme classique, s'écrit :

  ```
  ζ = [ −(Cm_q + Cm_α̇)·q·S·D² / (2·V·I_yy) + CN_α·q·S / (m·V) ] / (2·ω_n)
  ```

  Cette forme est à adapter à la normalisation des dérivées (D/2V ou D/V).
  On trace `ω_n(t)` (ou la fréquence en Hz) et `ζ(t)` le long du vol, pour le
  CDG plein et vide. ω_n croît avec q, donc avec la vitesse. ζ est souvent
  minimal en altitude, où l'air est peu dense, et au passage transsonique. Un ζ
  trop faible, de l'ordre de 0,05 ou moins, laisse l'incidence osciller
  longtemps après une rafale ou la sortie de rampe. C'est l'amortissement
  minimal le long du vol qui se juge.
- **La réponse à une perturbation.** On simule α(t) après un échelon : la
  sortie de rampe sous vent de travers, ou une rafale au maximum de q. On lit
  l'incidence maximale, le dépassement et le temps de retour à 10 %. C'est la
  figure que comprend un relecteur qui ne lit pas les dérivées.
- **Le roulis et la résonance roulis–tangage.** Une fusée qui roule,
  volontairement (calage des ailerons) ou par défaut (désalignement), a une
  vitesse de roulis stabilisée :

  ```
  p ≈ −Cl_δ·δ·2V / (Cl_p·D)
  ```

  On trace sur une même figure `p(t)` et `ω_n(t)`, en rad/s. Si `p` **croise**
  `ω_n` pendant le vol, l'incidence entre en résonance. Elle peut grossir
  fortement, voire rester bloquée à la fréquence propre (« roll lock-in »).
  C'est une cause classique de vol erratique. On cherche des courbes qui ne se
  croisent pas, ou qui se croisent vite, loin du maximum de q.
- **Le girouettement** (« weathercocking ») : l'angle `atan(W/V)` dont la
  fusée tourne vers le vent en sortie de rampe. On trace la vitesse de sortie
  de rampe contre l'incidence induite par le vent maximal admis. La vitesse
  minimale de sortie de rampe est une exigence des cahiers des charges, à
  reprendre dans la version en vigueur. Une marge statique trop forte aggrave
  le girouettement.
- **La stabilité gyroscopique et l'effet Magnus**, pour une fusée qui roule
  vite seulement : le moment de Magnus `Cn_pα` peut déstabiliser le
  « coning ». Pour une fusée d'amateur qui roule peu, c'est le plus souvent
  négligeable ; il faut le dire plutôt que l'omettre.

### 4. Manœuvrabilité : que peuvent les gouvernes ?

Ce volet concerne les braquages `DM` et `DN`, la table DCMG.

| Figure | Ce qu'on vérifie |
|---|---|
| `ΔCm(δm)` pour plusieurs α et Mach | Linéarité aux petits braquages, saturation aux grands, et perte d'efficacité à forte incidence. |
| `Cm_δ(M)` | L'efficacité de gouverne. Elle chute souvent en transsonique. |
| `Cm_δ / Cm_α` contre M | Le **gain statique** : l'incidence d'équilibre obtenue par degré de braquage. Trop faible, la fusée ne manœuvre pas ; trop fort, le pilotage est hypersensible. |
| `δm_équilibre(α, M)` | La carte d'équilibre : le braquage qui annule `Cm` au CDG pour chaque α. Les zones où aucun braquage n'y suffit sont **non équilibrables**, à hachurer (la colonne `Equilibre` de `batch_carto`). |
| `n/δ` le long du vol | Le facteur de charge par degré de braquage, `q·S·CN_α·(α_éq/δ) / (m·g)`. C'est ce que voit le pilote automatique. |
| `Cm(β)` à `DM`, `DN` fixés | Les couplages : en angles polaires, l'efficacité dépend de l'azimut `φA`. Pour des ailerons en croix, `Cm(φA)` doit avoir la période attendue (90°). |

**Les actionneurs : vitesse de braquage et moment de charnière.** Le modèle
dit combien rapporte un braquage, pas si l'actionneur peut le donner assez vite.
Trois figures dimensionnent l'actionneur.

- **La bande passante** contre la fréquence propre. On trace `ω_n(t)`
  (mode d'incidence, §3) et la bande passante de la boucle de pilotage
  souhaitée. L'actionneur doit être nettement plus rapide que la boucle, qui
  doit elle-même être plus rapide que le mode qu'elle contrôle. La règle
  d'usage est un facteur 3 à 5 à chaque étage : sinon, le retard de
  l'actionneur mange la marge de phase.
- **La vitesse de braquage requise contre la vitesse disponible.**
  L'ordre de grandeur est `δ̇_requis ≈ δ_requis · ω_boucle`, ou bien la
  dérivée de `δm_équilibre(t)` le long d'une manœuvre type. On le compare à la
  vitesse maximale de l'actionneur, en °/s. Un actionneur saturé en vitesse
  retarde la commande, et la boucle peut entrer en cycle limite : la fusée
  oscille avec une amplitude fixe, sans que la marge statique soit en cause.
- **Le moment de charnière** :

  ```
  M_ch = C_h(M, α, δ) · q · S_g · c_g
  ```

  Il se trace le long du vol et culmine en général au maximum de q, au plus
  grand braquage demandé. C'est le couple que l'actionneur doit tenir, et il
  faut aussi en vérifier le signe : un moment qui aide le braquage rend la
  gouverne instable. **Ce modèle n'a pas de table `C_h`** : à ajouter si les
  gouvernes sont actionnées.

### 5. Performances : où va la fusée ?

- **La traînée** : `D = q·S·CA(M)`, puis le coefficient balistique `m/(S·CA)`
  le long du vol.
- **La sensibilité de l'apogée à CA**. On trace l'apogée obtenue avec `CA`
  multiplié par 0,9, 1 et 1,1. Un écart de 10 % sur la traînée transsonique
  coûte souvent plusieurs pour cent d'apogée : c'est la manière la plus directe
  de dire quelle table il faut soigner.
- **La finesse** `CN/CA(α)`, utile si la fusée doit manœuvrer.

### 6. Le long de la trajectoire : le vol reste-t-il dans le modèle ?

Les figures ci-dessus balaient des grilles. Le vol, lui, ne passe que par
quelques points.

- `M(t)`, `α(t)`, `q(t)`, avec `q` calculée par cfd-atm. On y repère le passage
  transsonique et le maximum de pression dynamique.
- `MS(t)`, `CN_α(t)` et `Cm_δ(t)` : la stabilité et l'efficacité **au moment où
  elles servent**. La marge minimale est souvent au décollage ou au passage
  transsonique.
- La trajectoire superposée aux domaines de validité
  (`OUTILS/domaines_validite.py`) : un vol qui sort des grilles vole sur des
  valeurs saturées ou extrapolées, que le rapport de validation ne garantit pas.

### 7. Avec les dispersions

Avec `calcul_aero(df, n_tirage=…)` et cfd-dispersion, on reprend les figures
qui décident :

- l'enveloppe de `MS(M)`, minimum et maximum sur les tirages, contre le critère
  de stabilité. La question est la probabilité que la marge passe sous la
  limite ;
- la dispersion de `CA(M)`, et donc celle de l'apogée et du point de chute ;
- l'enveloppe de `Cm_δ(M)` : l'efficacité minimale garantie des gouvernes.

`PYTHON/2_SURCOUCHE/exemple_dispersion.py` montre comment décorer une polaire par le
faisceau des tirages (`hook_dispersion_tableau`).

### 8. Comparaisons croisées : la validation proprement dite

Une figure n'est une validation que si une autre source y figure. Les
superpositions classiques sont les suivantes :

- en subsonique, `CN_α` et `x_cp` contre la méthode de **Barrowman**, qui
  donne la référence des fusées d'amateur ;
- `CA(M)` et `CN_α(M)` contre une méthode semi-empirique (Missile DATCOM,
  RASAero, OpenRocket) sur tout le domaine de Mach ;
- quelques points contre la **CFD** de référence, ou contre la soufflerie et le
  vol quand on en a. L'écart se donne en valeur, et en marge statique pour
  `x_cp`.

L'écart accepté se décide **avant** de tracer et s'écrit, avec sa
justification, comme une tolérance de `VALIDATION/`. Par exemple : x_cp à
0,25 calibre près de Barrowman en subsonique.
