# 05 — Dispersions : les bonnes lois, et le modèle qui y répond

Le modèle reçoit, par sa phase d'init AERDSP, des biais et des facteurs
d'échelle **tirés hors de lui** (cfd-dispersion, lois de `PYTHON/lois_dispersion.yaml`).
Il les applique à chaque valeur lue dans une table, en convention linéaire :

```
c' = B + F · c          CX, CZ, CM, CN : biais et facteur
c' = F · c              CY, CL, ΔCX propulsion, ΔCm gouvernes : facteur seul
```

Deux sondes encadrent la dispersion de chaque coefficient (COMMON /PRBDSP/) :
la **nominale**, juste avant (`valid_dsp_<c>_nom`), puis la **dispersée**
(`valid_dsp_<c>`). La nominale n'est pas forcément la valeur lue dans la table
(`valid_tab_*`) : un calcul peut s'intercaler entre la lecture et la
dispersion, et c'est la nominale qui sert de référence. Ici les deux sont
égales ; un code où elles diffèrent reste conforme
(`test_modele_aero.py::test_dispersion_calcul_entre_table_et_dispersion`).
Les noms viennent de `ModeleAero.SONDE_NOMINALE` / `SONDE_DISPERSEE` ; une
sonde que le code ne rend pas est refusée en tête du test, nommée, avec la
liste des sondes présentes (code 1).

Le test répond à deux questions :
les lois de construction sont-elles les bonnes, et l'appel au modèle y
répond-il ?

```bash
python 05_dispersion.py                    # 500 tirages × 4 points de vol = 2 000 appels
python 05_dispersion.py --tirages 2000     # un plus gros lot
python 05_dispersion.py --graine 7         # un autre lot, même verdict attendu
python 05_dispersion.py --jobs 1           # figures sur 1 processus (défaut : tous)
python 05_dispersion.py --polaires 100     # faisceaux de 100 tirages sur les polaires
python 05_dispersion.py --sans-polaires    # ni polaires ni leurs chiffres (~30 s de moins)
python 05_dispersion.py --sans-figures     # ~2 s, sans les polaires
python 05_dispersion.py --defaut lois      # démonstration : ET pris pour un écart-type au tirage
python 05_dispersion.py --defaut modele    # démonstration : CZ dispersé en F·(B + c)
```

Code de retour : 0 conforme, 2 non conforme, 1 erreur. Nécessite cfd-dispersion
(`pip install -e tools/cfd-dispersion`) et, pour les figures, cfd-plot.

## Ce qu'on règle : `../dispersion_modele.py`

Un seul fichier, et **aucune loi recopiée** : `DICT_LAW`, `CONVENTION` et
`DISPERSION` (lois, convention, arguments de AERDSP) sont lus dans le YAML des
lois du modèle (`ModeleAero.lire_lois()`). On y déclare :

| nom | rôle |
|---|---|
| `SONDES` | coefficient → (sonde nominale juste avant la dispersion, sonde dispersée), lues après le calcul ; par défaut `ModeleAero.sondes_dispersion()` |
| `TABLES` | coefficient → table déclarée que sa loi disperse (ses polaires reçoivent le faisceau) |
| `POINTS_DE_VOL` | où appeler : chaque coefficient y doit être lu, non nul, et changer d'un point à l'autre |
| `N_POLAIRES` | tirages par faisceau des polaires dispersées (`--polaires`) |
| `N_TIRAGES`, `GRAINE`, `METHODE` | le lot (Monte-Carlo : le test de forme suppose un échantillon i.i.d.) |
| `ALPHA` | risque global des contrôles statistiques, corrigé (Šidák) |
| `REPONSE` | tolérance du contrôle appel par appel — au bit près par défaut, justifiée |
| `IDENTIFICATION_RTOL` | écart toléré entre (B, F) identifiés et tirés |

Des points de vol qui ne permettent pas d'identifier B et F (sonde non
atteinte, valeur nulle partout, même valeur à tous les points) sont refusés
avant tout calcul, avec la raison (code 1).

## Les six contrôles

| | contrôle | ce qu'il juge |
|---|---|---|
| C1 | lois tirées | les (B, F) du lot suivent les lois du modèle : support, moyenne, écart-type, forme (Kolmogorov–Smirnov), Šidák sur les 16 composantes |
| C2 | lois appliquées | les (B, F) que le code applique **vraiment**, identifiés par moindres carrés de `dispersée = B + F·nominale` sur les points de vol, tirage par tirage, suivent les lois du modèle |
| C3 | identifiés = tirés | ces (B, F) identifiés sont ceux qu'on a passés (écart relatif ≤ 1e-9) |
| C4 | réponse au tirage | à chaque appel, `dispersée = B + F·nominale`, au bit près |
| C5 | loi délivrée | à chaque point de vol, l'échantillon de la dispersée suit la loi **combinée** de B + F·nominale (exacte, OpenTURNS), Šidák sur points × coefficients |
| C6 | neutre, nominal stable | le tirage neutre ne change aucune sortie (sondes comprises) ; la nominale ne dépend pas du tirage |

C1 juge le tirage, C4 le code, C2, C3 et C5 la chaîne entière. Ce que chaque
faute fait tomber, vérifié par les tests du paquet :

| faute | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|
| `ET` pris pour un écart-type au tirage (`--defaut lois`) | ✗ | ✗ | | | ✗ | |
| B appliqué après F, `F·(B + c)` (`--defaut modele`) | | ✗ | ✗ | ✗ | | |
| argument d'AERDSP branché sur un autre coefficient (Fortran) | | ✗ | ✗ | ✗ | ✗ | |
| dispersion appliquée avant la sonde nominale (Fortran) | | ✗ | ✗ | ✗ | | ✗ |
| un calcul entre la table et la nominale (Fortran, CY × 1,5) | | | | | | |

## Polaires dispersées (qualitatif, sans verdict)

Les six contrôles jugent la dispersion en quatre points de vol. Les polaires
la montrent **sur tout le domaine des tables** : ce sont celles du test 03
(`tables_modele.POLAIRES`, mêmes abscisses, mêmes conditions, mêmes zones hors
bornes), pour chaque table dispersée, avec par-dessus :

- le **faisceau** des `N_POLAIRES` premiers tirages du lot (50 par défaut,
  `--polaires N`), une courbe du code par tirage ;
- la **loi** à chaque abscisse, calculée sur la valeur du tirage neutre :
  l'enveloppe min – max de `B + F·c` (fond teinté, l'étendue à ±kσ pour une
  gaussienne non tronquée) et les courbes ±1σ, ±2σ, ±3σ étiquetées sur la
  courbe, placées là où la bande est la plus large ;
- la loi en toutes lettres en tête de légende (`CX' = B + F·CX — B : …`) ;
- en **rouge**, les tirages qui sortent du support de la loi. Aucun ne le peut :
  une seule courbe rouge est une faute (avec `--defaut lois`, ET doublé, la polaire CX(α)
  en compte 29, toutes conditions).

Ce qu'on y lit : le faisceau remplit la bande sans la déborder, il se resserre
là où un facteur seul agit sur une valeur faible (CY à β = 0, ΔCm à δm = 0, où
la figure le dit plutôt que d'empiler les étiquettes), et rien ne change à la
traversée d'une borne de table. DCZR et DCXB ne sont pas dispersées et n'ont pas
de polaire. Ces figures ne portent pas de verdict.

Le rapport ajoute un tableau par polaire (`RESULTATS/polaires_faisceaux.csv`) :
valeurs hors support (attendu : 0), |z| max et part des valeurs à ±1σ et ±2σ,
contre la part que la loi donne aux mêmes points. Les points d'une même courbe
partagent leur tirage, donc l'effectif réel est le nombre de tirages : quelques
points d'écart ne signifient rien.

## Pièces

```
SORTIE/<scénario>/
├── dispersion.log        le rapport du terminal, puis le SHA-256 de chaque autre pièce
├── resume.json           verdict et controles[] (lu par ../recapituler.py)
├── RESULTATS/
│   ├── tirages.csv       le lot : <coeff>_Biais, <coeff>_FE par tirage
│   ├── appels.csv        chaque appel : entrées, sorties, sondes avant/après
│   ├── identifies.csv    (B, F) identifiés sur les sondes, et le résidu de l'identification
│   ├── C1_… à C6_….csv   le détail de chaque contrôle
│   └── polaires_faisceaux.csv   une ligne par polaire dispersée (indicatif)
└── FIGURES/
    ├── 01_lois.svg       damier : chaque composante, tirée (C1) et appliquée (C2)
    ├── 02_loi_delivree.svg  damier : chaque coefficient à chaque point de vol (C5)
    ├── HISTOGRAMMES/PDV_<P>/<COEFF>.svg   biais, facteur et valeur obtenue sur tout le lot,
    │                                       chacun contre sa loi (la combinée pour le dernier)
    ├── TIRAGES/PDV_<P>/tirage_00N/        deux tirages détaillés : la valeur tirée sur sa loi,
    │                                       et l'accord modèle = calcul
    └── POLAIRES/<TABLE>/POLAIRE_<AXE>/    les polaires du test 03 avec faisceau et loi : une
                                            figure par condition, COTE_A_COTE/ par planche
```

Les figures viennent de cfd-dispersion (`figures_histogramme_par_pdv`,
`figures_tirage_par_pdv`, `figure_synthese`), sur un tableau plat où
`<coeff>` est la sonde après dispersion et `<coeff>_nominal` celle de la table. Les polaires viennent de
`../polaires_dispersion.py` : `cfd_validation.tracer_polaires` (l'habillage du test 03)
plus le crochet `hook_dispersion_tableau` de cfd-dispersion, passé par `crochets=`.
