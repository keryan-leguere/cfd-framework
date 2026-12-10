# Modèle aéro : les sources

Un modèle aérodynamique **factice** en Fortran 77, écrit comme les codes qu'on
reçoit vraiment : tables en dur, `COMMON`, `BLOCK DATA`, un sous-programme à
trois points d'entrée `ENTRY`. Il sert de banc d'essai à `cfd-validation` ; ses
valeurs n'ont aucune prétention physique au-delà des signes et des symétries.

## 1. Ce que fait le modèle

À partir d'un point de vol, il rend les six coefficients aérodynamiques au
centre de gravité, les efforts qui en découlent et le domaine de vol du point.

Les constantes du calcul sont données une fois, à l'initialisation :

| Entrée de `AERINI`   | Sens                                            | Unité |
|----------------------|-------------------------------------------------|-------|
| `XREF, YREF, ZREF`   | point de référence des moments des tables, FRD  | m     |
| `LREF`               | longueur de référence des moments               | m     |
| `SREF`               | surface de référence des efforts                | m²    |

| Entrée de `AERCFG`   | Sens                                            | Unité |
|----------------------|-------------------------------------------------|-------|
| `BIAICX`             | biais additif sur `CX` (0 si `AERCFG` n'est jamais appelée) | – |

| Entrées de `AERDSP` | Sens (défaut : tirage neutre)                          | Unité |
|---------------------|--------------------------------------------------------|-------|
| `BCX, BCZ, BCM, BCN` | biais de CX, CZ, CM, CN lus dans les tables (0)        | –     |
| `FCX, FCY, FCZ, FCL, FCM, FCN` | facteurs d'échelle des six coefficients lus (1) | – |
| `FDCXP, FDCMG`      | facteurs de l'incrément propulsif et des gouvernes (1) | –     |

Biais et facteurs sont **tirés hors du modèle** (cfd-dispersion) ; `AERDSP` les
garde en `SAVE` et `AERCAL` applique `c' = B + F · c` à chaque valeur lue dans
une table (CY, CL, ΔCX propulsion et ΔCm gouvernes : facteur seul).

Aucune de ces phases n'a de code de retour. Puis, à chaque point :

| Entrée de `AERCAL` | Sens                                     | Unité |
|--------------|------------------------------------------|-------|
| `MACH`       | nombre de Mach                           | –     |
| `ALPHA`      | incidence                                | deg   |
| `BETA`       | dérapage                                 | deg   |
| `XG, YG, ZG` | centre de gravité, axes corps FRD        | m     |
| `IPROPU`     | propulsion : 0 éteinte, 1 allumée        | –     |
| `DM, DN`     | braquages des gouvernes, tangage et lacet | deg   |
| `P, Q, R`    | vitesses de roulis, tangage, lacet, axes corps FRD | deg/s |
| `ALPHAP, BETAP` | dérivées de l'incidence et du dérapage | deg/s |
| `VIT`        | vitesse par rapport à l'air              | m/s   |
| `PDYN`       | pression dynamique                       | Pa    |

| Sortie de `AERCAL` | Sens                                              |
|--------------------|---------------------------------------------------|
| `CX`               | force axiale (négative : traînée)                 |
| `CY`               | force latérale                                    |
| `CZ`               | force normale (négative : portance vers le haut)  |
| `CL`               | moment de roulis au CDG, **statique**             |
| `CM`               | moment de tangage au CDG, **statique**            |
| `CN`               | moment de lacet au CDG, **statique**              |
| `CLP`, `CMQ`, `CMAP`, `CNR`, `CNBP` | dérivées d'amortissement (1/rad), § 5   |
| `FX, FY, FZ`       | forces, axes corps FRD (N)                        |
| `MX, MY, MZ`       | moments au CDG, **amortissement compris** (N·m)   |
| `IDOMAI`           | domaine de vol (§ 5)                              |
| `IERR`             | code de retour (§ 6)                              |

Toutes les sorties sont **scalaires** : chacune devient une colonne nommée
côté Python (`PYTHON/README.md`).

Repère corps FRD : x vers l'avant, y vers la droite, z vers le bas. Les
moments sont adimensionnés par la longueur de référence `LREF` (0,2 m, le
diamètre, pour les tables livrées).

## 2. Les fichiers

```
SOURCES/
├── aero_dim.inc     dimensions (PARAMETER), COMMON /AERTAB/ et /AERTB5/ des tables
├── aero_probe.inc   COMMON /PROBE/ et /PRBDSP/ : les sondes VALID_TAB_* et VALID_DSP_*
├── aero_tables.f    BLOCK DATA AERTBD : toutes les valeurs, en dur (généré)
├── aero_interp.f    CHERCH, INTE1D, INTE2D, INTETX : recherche de maille, interpolation
└── aero_modele.f    SUBROUTINE AERO, ENTRY AERINI, AERCFG, AERDSP, AERCAL ; fonctions CROISS, CROISL, IDOMF
```

Graphe d'appel :

```
AERINI ──► CROISS, CROISL               (contrôle des grilles, et du format N/TX/T)
AERCFG                                  (biais sur CX, gardé en SAVE)
AERDSP                                  (biais et facteurs des dispersions, gardés en SAVE)
AERCAL ──► INTE2D ──► CHERCH            (6 coefficients, 2 tables chacun en x/y)
       ├─► INTE1D ──► CHERCH            (propulsion, si IPROPU = 1)
       ├─► INTETX ──► CHERCH ×5         (gouvernes, 5D au format N/TX/T, en angles polaires)
       ├─► INTE1D ──► CHERCH            (5 dérivées d'amortissement)
       └─► IDOMF                        (domaine de vol, si IERR = 0)
              tables lues dans COMMON /AERTAB/ et /AERTB5/, remplies par BLOCK DATA AERTBD
              chaque valeur lue recopiée dans COMMON /PROBE/ (VALID_TAB_<TABLE>),
              puis dispersée et recopiée dans COMMON /PRBDSP/ (VALID_DSP_<TABLE>)
```

`aero_dim.inc` est la seule déclaration des tables : modèle et `BLOCK DATA`
l'incluent tous deux, si bien que le `COMMON` ne peut pas diverger d'une unité
à l'autre.

## 3. Quatre phases, un seul sous-programme

```fortran
      CALL AERINI(XREF, YREF, ZREF, LREF, SREF)            ! une fois
      CALL AERCFG(BIAICX)                                  ! une fois (facultatif)
      CALL AERDSP(BCX, FCX, FCY, BCZ, FCZ, FCL,            ! par tirage (facultatif)
     &            BCM, FCM, BCN, FCN, FDCXP, FDCMG)
      CALL AERCAL(MACH, ALPHA, BETA, XG, YG, ZG, IPROPU, DM, DN,   ! à chaque point
     &            P, Q, R, ALPHAP, BETAP, VIT, PDYN,
     &            CX, CY, CZ, CL, CM, CN, CLP, CMQ, CMAP, CNR, CNBP,
     &            FX, FY, FZ, MX, MY, MZ, IDOMAI, IERR)
```

`AERINI`, `AERCFG`, `AERDSP` et `AERCAL` sont quatre `ENTRY` de `SUBROUTINE AERO`. Ils partagent les
variables locales de `AERO`, et ce qui est en `SAVE` survit d'un appel à
l'autre : c'est ce qui lie les phases.

- **Initialisation (`AERINI`)** : reçoit les constantes du calcul (point de
  référence des moments, `LREF`, `SREF`), vérifie que les grilles sont
  strictement croissantes (`CROISS`) et que `LREF` et `SREF` sont positives, garde les constantes en
  `SAVE` (`SXREF`, `SYREF`, `SZREF`, `SLREF`, `SSREF`, `ULREF = 1/LREF`), puis lève le drapeau
  `INIT`. Un second appel remplace les constantes : c'est ce qui permet de les
  changer sans toucher aux sources ni recompiler. **Pas de code de retour** :
  une grille non croissante, `LREF ≤ 0` ou `SREF ≤ 0` laisse `INIT` faux, et c'est
  `AERCAL` qui le dit (`IERR = 1`).
- **Configuration (`AERCFG`)** : garde le biais sur `CX` en `SAVE` (`SBIACX`,
  0 par `DATA` tant qu'elle n'est pas appelée). Indépendante de `AERINI` :
  une réinitialisation ne remet pas le biais à zéro. Pas de code de retour.
- **Dispersions (`AERDSP`)** : garde en `SAVE` les biais et facteurs d'un
  tirage fait hors du modèle (`SBCX` … `SFDCMG`). Leur `DATA` est le tirage
  neutre (B = 0, F = 1) : tant qu'elle n'est pas appelée, rien n'est dispersé.
  Indépendante des deux autres phases. Pas de code de retour.
- **Calcul (`AERCAL`)** : refuse de calculer si `INIT` est faux (`IERR = 1`),
  si `IPROPU` n'est ni 0 ni 1 (`IERR = 3`) ou si `VIT ≤ 0` (`IERR = 4`) — toutes les
  sorties valent alors 0.
  Sinon, dans l'ordre :
  1. interpolation des six coefficients au point de référence, chacun
     dispersé juste après sa sonde : `c' = B + F · c` ;
  2. ajout de l'incrément propulsif (dispersé : `F · ΔCX`) à `CX` si `IPROPU = 1` ;
  3. ajout du biais de configuration à `CX` (après les sondes : il ne change
     aucune lecture de table) ;
  4. angles polaires (alphaT, phiA) depuis (α, β), lecture de la table des
     gouvernes et ajout de son incrément (dispersé : `F · ΔCm`) à `CM` ;
  5. transport des moments au CDG (§ 5) : `CL`, `CM`, `CN` sont alors définitifs ;
  6. lecture des dérivées d'amortissement et efforts dimensionnels (§ 5) ;
  7. code de retour et domaine de vol (§ 5).

  Chaque valeur lue dans une table est recopiée dans sa sonde (§ 8) **avant**
  les étapes qui la transforment.

  `AERCAL` n'a pas de mémoire : deux appels identiques rendent la même chose,
  quoi qu'on ait calculé entre les deux.

L'appel direct `CALL AERO` n'a pas d'objet et l'écrit.

`EXTERNAL AERTBD` dans `AERO` n'est pas décoratif : quand le modèle est pris
dans une bibliothèque statique (`libaero.a`), l'éditeur de liens n'extrait un
`BLOCK DATA` que si quelque chose le référence. Sans cette ligne, les tables
restent à zéro, sans erreur ni avertissement.

## 4. Les tables

Les tables 2D sont **carrées**, 7 × 7, coefficients au point de référence des
moments ; la 5D des gouvernes ne l'est pas, exprès (§4.5).
Les tables livrées ont été établies en `(1,2 ; 0 ; 0) m` avec `LREF = 0,2 m` :
ce sont les valeurs de `PYTHON/3_DONNEES/defauts_init.yaml`, pas des constantes
du Fortran.

| Table | Dépend de      | Grille 2           |
|-------|----------------|--------------------|
| `TCX` | Mach, α        | `TALPHA`           |
| `TCZ` | Mach, α        | `TALPHA`           |
| `TCM` | Mach, α        | `TALPHA`           |
| `TCY` | Mach, β        | `TBETA`            |
| `TCL` | Mach, β        | `TBETA`            |
| `TCN` | Mach, β        | `TBETA`            |
| `TDCXP` | Mach seul    | grille `TMACHP` propre |
| `TDCMG` | Mach, alphaT, phiA, DM, DN | 5D, 6 × 5 × 5 × 7 × 5, format N/TX/T (§4.5) |
| `TDCZR` | Mach, α **en radians** | `TALFR` (§4.4) |
| `TDCXB` | Mach, **\|β\|** | `TABETA` (§4.4) ; lue seulement pour Mach > 0,8 (§4.6) |
| `TCLP`, `TCMQ`, `TCMAP`, `TCNR`, `TCNBP` | Mach seul | `TMACHA` : dérivées d'amortissement, par radian (§5) |

| Grille   | Valeurs                                       |
|----------|-----------------------------------------------|
| `TMACH`  | 0,3 0,6 0,8 0,95 1,1 1,5 2,0                  |
| `TALPHA` | −20 −10 −5 0 5 10 20 (deg)                    |
| `TBETA`  | −10 −5 −2 0 2 5 10 (deg)                      |
| `TMACHP` | 0,4 0,6 0,8 1,0 1,2 1,5 1,8                   |
| `TALFR`  | −0,35 −0,17 −0,09 0 0,09 0,17 0,35 (**rad**)  |
| `TABETA` | 0 1 2 4 6 8 10 (deg), valeur absolue de β     |
| `TMACHA` | 0,3 0,8 1,0 1,2 2,0 |

La grille propulsive est **plus étroite** que la grille aéro, exprès : entre
Mach 0,3 et 0,4, le point est dans les tables aéro mais hors de la table
propulsive, et le diagnostic `IERR = 2` dépend alors de `IPROPU`.

Rangement mémoire : `TCX(I,J)`, `I` sur Mach, `J` sur α — l'ordre Fortran, un
`DATA` par colonne d'α dans `aero_tables.f`. Pour la table 5D, un `DATA` par
tranche (phiA, DM, DN), soit 30 valeurs (6 Mach × 5 alphaT), Mach le plus rapide.

**Table des gouvernes, en angles polaires.** Elle n'est pas tabulée sur les
entrées du modèle mais sur l'incidence totale et l'azimut, que `AERCAL`
calcule :

```
cos(alphaT) = cos(α)·cos(β)            phiA = atan2(sin β, sin α·cos β)
```

À alphaT = 0, phiA n'est pas défini (atan2(0, 0) rend 0) : la table y est donc
**indépendante de phiA**, par construction (tout terme en phiA est multiplié
par sin alphaT). Une table qui ne le serait pas donnerait, à incidence nulle, un
incrément qui dépend d'un angle que le code ne voit pas.

Les valeurs viennent de formules simples (bosse transsonique centrée sur
Mach 1, termes en sin α et sin α·|sin α|, coefficients latéraux impairs en β),
arrondies à 4 décimales. `aero_tables.f` est **généré** par
`OUTILS/generer_tables.py` et versionné : c'est lui qui fait foi pour le
code. `python OUTILS/generer_tables.py --verifier` échoue si le fichier ne
correspond plus au script.

### 4.4 Deux cas pratiques : une table en radians, une table en |β|

Deux tables ne sont pas lues sur les entrées telles qu'`AERCAL` les reçoit.
C'est fréquent dans un vrai code, et c'est à la **déclaration** de la table
(`VALIDATION/tables_modele.py`) de dire comment on passe de ses axes aux
entrées : `vers_entrees`.

**`TDCZR` — incrément de CZ de la voilure, tabulé en radians.** Table reprise
d'un autre code, grille d'incidence en radians, alors qu'`AERCAL` reçoit α en
degrés. Le code convertit avant la lecture :

```fortran
      ARAD = ALPHA / DEG
      DCZR = INTE2D(TMACH, NM, ISATU, TALFR, NAR, IEXTR, TDCZR, NM,
     &              MACH, ARAD, IS)
```

La déclaration fait la conversion **inverse**, pour que le test appelle le code
avec l'α en degrés qui retombe sur chaque nœud en radians :

```python
def radians_vers_degres(df):
    return {"alpha": np.degrees(df["alpha_rad"].to_numpy())}

TableReference("DCZR", lire("aertab.tdczr"),
               {"mach": lire("aertab.tmach"), "alpha_rad": lire("aertab.talfr")},
               sonde="valid_tab_dczr", vers_entrees=radians_vers_degres,
               bornes={"mach": "sature", "alpha_rad": "extrapole"},
               rtol=1e-12, atol=1e-15, justification="…")
```

- L'axe s'appelle `alpha_rad`, **pas** `alpha` : une colonne nommée comme une
  entrée y est injectée telle quelle, donc des radians dans une entrée en degrés.
- Dans l'autre sens (table en degrés, code en radians), la formule s'inverse :
  `{"alpha_rad": np.radians(df["alpha"])}`.
- **Tolérance.** Degrés → radians ne fait pas toujours l'aller-retour au bit
  près : sur [−0,35 ; 0,35] rad, ~9 % des angles ratent d'1 ULP. Les 7 nœuds
  passent, par chance, mais les tests des bornes et d'interpolation, qui tombent
  entre les nœuds, voient 1 à 2 ULP sur la valeur lue. D'où `rtol = 1e-12`,
  déclaré et justifié, comme pour la table 5D.
- **Bornes.** La consigne se déclare sur l'axe de la table, dans ses unités
  (`alpha_rad`). L'écart hors bornes est une fraction de l'étendue (10 %) : il ne
  dépend pas de l'unité.

**`TDCXB` — incrément de CX en dérapage, tabulé en |β|.** La traînée de
dérapage est paire en β : on ne tabule que |β| ≥ 0, et le code lit
`ABS(BETA)`. La table se déclare **une fois**, l'axe nommé comme l'entrée
(`beta`) et déclaré en valeur absolue :

```python
TableReference("DCXB", lire("aertab.tdcxb"),
               {"mach": lire("aertab.tmach"), "beta": lire("aertab.tabeta")},
               sonde="valid_tab_dcxb", absolus=("beta",),
               bornes={"mach": "sature", "beta": "extrapole"})
```

Chaque point est alors joué **des deux côtés**, `beta = +|β|` et `beta = −|β|`
(`0.0 − x` : pas de −0 ; un nœud nul n'a pas de miroir), et les résultats
portent une colonne `miroir` (`+`, `−beta`) ; l'oracle reste la table en |β|.
Plusieurs angles en valeur absolue — une table en (|α|, |β|, |δm|) —
s'écrivent `absolus=("alpha", "beta", "dm")` : toutes les combinaisons de signes
sont jouées (`+`, `−alpha`, `−beta`, `−alpha −beta`, …).

- Aucune tolérance : `ABS` est exact, le bit près reste dû.
- **Bornes.** Sous |β| = 0, rien : la grille commence à 0, le côté min est
  `inatteignable` sans qu'on ait à le déclarer (non testé, dit dans le rapport).
  Au-delà de 10°, `extrapole`, vérifié à β = +11° **et** à β = −11°. Une grille
  en |x| qui commence plus haut (|β| ≥ 2) garde une face min, entre 0 et le
  premier nœud, jouée elle aussi des deux côtés.
- **Polaires.** Le long de β, la polaire va de −11° à +11° : la moitié négative
  est teintée « Miroir : lue en |β| », les nœuds y sont reportés en points
  creux, l'axe de symétrie tracé en 0. Un code qui oublie `ABS` y montre une
  courbe qui n'est pas le reflet de l'autre moitié.

Le principe vaut pour toute table construite sur une variable repliée par
une valeur absolue. Un repliement d'une autre forme (un angle ramené dans un
secteur) se déclare encore une fois par **branche**, chacune avec son
`vers_entrees`.

**Preuve.** `tests/test_modele_aero.py::test_lecture_indirecte_faute_detectee`
compile deux variantes fautives du Fortran. Avec `BETA` lu au lieu de
`ABS(BETA)`, `DCXB` échoue **du seul côté `−beta`** — le rapport le dit, « le
résultat dépend du côté joué », échecs par côté à l'appui. Avec l'angle lu en
degrés dans la table en radians, seule `DCZR` échoue. Les tests 2 et 3 et le
test d'intégration échouent aussi, chacun sur sa table.

### 4.5 Une table au format N/TX/T : les gouvernes

C'est le format du code réel que cet exemple imite : une table à N paramètres
se décrit en **trois** tableaux, au lieu d'une grille nommée par axe.

```fortran
      INTEGER NTDCMG(5)                    ! NT(K) : nombre de points du paramètre K
      DOUBLE PRECISION TXDCMG(5, NXGMAX)   ! TX(K, J) : J-ième point du paramètre K
      DOUBLE PRECISION TDCMG(NMG, NAT, NPH, NDM, NDN)   ! les valeurs, dimensions exactes
      DATA NTDCMG / 6, 5, 5, 7, 5 /
      DATA (TXDCMG(1,J),J=1,6) / 0.3D0, 0.6D0, 0.8D0, 1.0D0, 1.5D0, 2.0D0 /
      ...
```

- **Le paramètre est le premier indice** de `TX` : la ligne `K` porte la grille
  du paramètre `K`, remplie jusqu'à `NT(K)`, le reste inutilisé (`NXGMAX` = 7,
  le plus long : DM). En mémoire, deux points d'un même paramètre sont donc
  espacés de 5 : `INTETX` recopie la ligne dans un vecteur avant `CHERCH`.
- **Les valeurs sont aux dimensions exactes** : `TDCMG(6, 5, 5, 7, 5)`, premier
  indice le plus rapide. `INTETX` les voit en 1D et calcule l'index à partir de
  `NT` (Fortran 77 n'admet pas `NT(K)` dans une borne de dimension).
- **Non carrée, exprès** : 6 Mach, 5 alphaT, 5 phiA, 7 DM, 5 DN, 5 250 nœuds. Une
  transposition, un pas d'index faux ou une grille lue en colonne au lieu de la
  ligne donnent des valeurs fausses ; sur une table carrée, certains passeraient.
- **AERINI vérifie le format** : `NTDCMG` égal aux dimensions déclarées, au plus
  `NXGMAX`, et chaque ligne de `TXDCMG` strictement croissante sur ses `NT(K)`
  points (`CROISL`). Sinon, le modèle reste non initialisé (`IERR = 1`).

`INTETX(ND, NT, TX, LDX, IEXT, TAB, V, ISAT)` est générique : `ND` ≤ 6
paramètres, `LDX` la première dimension déclarée de `TX`. La même routine lit
toute autre table du même format.

Côté validation, `TableReference.depuis_ntx` lit les trois tableaux du COMMON et
rend la table, grilles comprises ; seuls les noms des paramètres restent à
donner, dans l'ordre de `K` :

```python
TableReference.depuis_ntx("DCMG", lire("aertb5.ntdcmg"), lire("aertb5.txdcmg"), lire("aertb5.tdcmg"),
                          axes=("mach", "alphat", "phia", "dm", "dn"), sonde="valid_tab_dcmg", ...)
```

**Preuve.** `test_lecture_indirecte_faute_detectee` compile deux fautes de
`INTETX` : le pas d'index pris sur `LDX` au lieu de `NT(K)`, et la grille lue en
`TX(J, K)`. Dans les deux cas, seule `DCMG` échoue au test de lecture.

### 4.6 Une table lue sous condition : DCXB au-dessus de Mach 0,8

Une table ne vaut parfois que sur une partie du domaine. L'incrément de
traînée en dérapage est ici transsonique : `AERCAL` ne lit `TDCXB` que pour
`MACH > MDCXB` (0,8, `aero_dim.inc`) ; en dessous, l'incrément est nul et la
sonde `VALID_TAB_DCXB` n'est pas écrite (elle reste NaN).

```fortran
      IF (MACH .GT. MDCXB) THEN
         DCXB = INTE2D(TMACH, NM, ISATU, TABETA, NBA, IEXTR, TDCXB, NM,
     &                 MACH, ABS(BETA), IS)
         VALID_TAB_DCXB = DCXB
         ...
      END IF
```

La déclaration le dit, comme `fixes` dit qu'une table n'est lue que propulsion
allumée :

```python
TableReference("DCXB", ..., conditions={"mach": "> 0.8"})
```

Les nœuds de Mach 0,3, 0,6 et 0,8 sont appelés mais **pas jugés** : les trois
tests de table les comptent « hors condition », la face Mach− du test des
bornes est « hors condition » (non testée), et les polaires hachurent la zone
où la table n'est pas lue. Ce que le code fait hors de la condition n'est pas
l'affaire des tests de table — c'est celle des formules (test 04), dont la
reconstruction de CX n'ajoute `ΔCX_β` qu'au-dessus de Mach 0,8 : un code qui
lirait la table dès Mach 0,5 passe les tests 01 à 03 et échoue à la formule de
CX (`test_formules_faute_fortran_detectee`, faute « condition »).

## 5. Interpolation et transport

**Interpolation** (`aero_interp.f`). `CHERCH` trouve la maille `[XT(I),
XT(I+1)]` qui contient `X` et le poids `T ∈ [0, 1]` (hors grille : voir plus bas). `INTE2D` est bilinéaire :

```
V = (1−T)(1−U)·V(I,J) + T(1−U)·V(I+1,J) + (1−T)U·V(I,J+1) + TU·V(I+1,J+1)
```

Écrite ainsi (et non `V(I) + T·(V(I+1) − V(I))`), elle rend **au bit près** la
valeur de la table sur un nœud, aux deux bords compris : les poids valent
exactement 0 ou 1. On peut donc exiger l'égalité exacte entre une sortie
calculée sur un nœud et la table (lisible depuis Python : `aerolib.aertab.tcx`).

**Hors des grilles**, chaque axe suit sa **consigne**, passée à `CHERCH` par
`INTE1D` / `INTE2D` / `INTETX` (constantes `ISATU`, `IEXTR` de `aero_dim.inc`) :

- `ISATU` : saturation — `T` borné à 0 ou 1, la valeur au bord de la grille ;
- `IEXTR` : extrapolation linéaire — `T` laissé hors de [0, 1], la dernière
  maille prolongée par la même formule `(1−T)·V(I) + T·V(I+1)`.

| Axe                         | Consigne                                         |
|-----------------------------|--------------------------------------------------|
| Mach (toutes les tables)    | saturation                                       |
| α (CX, CZ, CM), β (CY, CL, CN) | extrapolation linéaire                        |
| alphaT (gouvernes)          | extrapolation au-delà de 20° ; jamais sous 0 (acos) |
| phiA (gouvernes)            | saturation, jamais atteinte (atan2 ∈ [−180, 180]) |
| DM, DN (gouvernes)          | saturation                                       |
| Mach de la propulsion et de l'amortissement | saturation                       |

Dans les deux cas `IERR = 2` : les coefficients sont calculés, c'est à
l'appelant de décider s'il les garde. Ces consignes sont celles que vérifie le
test des bornes (`VALIDATION/02_BORNES_TABLES/`), déclarées dans
`VALIDATION/tables_modele.py`.

**Transport des moments** du point de référence R au CDG G :

```
M(G) = M(R) + (R − G) × F          r = (R − G) / LREF

Cl(G) = Cl(R) + ry·CZ − rz·CY
Cm(G) = Cm(R) + rz·CX − rx·CZ
Cn(G) = Cn(R) + rx·CY − ry·CX
```

Les forces ne dépendent pas du CDG. L'incrément propulsif et le biais sont ajoutés à `CX`
**avant** le transport : il entre dans `Cm` et `Cn` dès que `ZG` ou `YG` ne
sont pas nuls.

**Amortissement.** Cinq dérivées tabulées en Mach, appliquées aux vitesses angulaires
réduites `x* = x · LREF / (2 VIT)`, `x` en rad/s :

```
ΔCl = Clp·p*        ΔCm = Cmq·q* + Cmα̇·α̇*        ΔCn = Cnr·r* + Cnβ̇·β̇*
```

Les cinq dérivées sortent telles que lues (`CLP` … `CNBP`). Les incréments ΔCl, ΔCm, ΔCn
n'entrent **pas** dans `CL`, `CM`, `CN`, qui restent statiques, seulement dans les moments
dimensionnels.

**Efforts** au CDG, axes corps FRD :

```
(FX, FY, FZ) = PDYN · SREF · (CX, CY, CZ)
MX = PDYN · SREF · LREF · (CL + ΔCl)        de même MY avec ΔCm, MZ avec ΔCn
```

`VIT` et `PDYN` sont des entrées : le Fortran n'a pas d'atmosphère. Sur un vol réel, elles
viennent de l'altitude et du Mach (cfd-atm, dans la surcouche Python).

**Domaine de vol** (`IDOMF`) :

| `IDOMAI` | Domaine      | Condition            |
|----------|--------------|----------------------|
| 0        | hors domaine | hors des bornes ci-dessous, ou `IERR ≠ 0` |
| 1        | subsonique   | Mach < 0,8           |
| 2        | transsonique | 0,8 ≤ Mach < 1,2     |
| 3        | supersonique | 1,2 ≤ Mach           |

Bornes, comprises : Mach [0,3 ; 2], α ±20°, β ±10°, `XG` [1 ; 1,4] m, `YG` et `ZG`
±0,05 m, `DM` et `DN` ±20°, `P`, `Q`, `R` ±360 °/s, `ALPHAP` et `BETAP` ±180 °/s.

## 6. Codes de retour

| `IERR` | Phase    | Sens                                      | Sorties       |
|--------|----------|-------------------------------------------|---------------|
| 0      | `AERCAL` | nominal                                   | calculés      |
| 1      | `AERCAL` | non initialisé : `AERINI` pas appelée, ou refusée (grille non strictement croissante, `LREF ≤ 0`, `SREF ≤ 0`) | 0 |
| 2      | `AERCAL` | point hors d'une table : saturé ou extrapolé selon l'axe | calculés |
| 3      | `AERCAL` | `IPROPU` ni 0 ni 1                        | 0             |
| 4      | `AERCAL` | `VIT ≤ 0` : vitesses réduites impossibles | 0             |

## 7. Directives f2py

Après chaque `ENTRY`, une ou deux lignes disent à f2py quels arguments sont
des entrées et lesquels des sorties ; les phases d'init n'ont que des entrées :

```fortran
      ENTRY AERINI(XREF, YREF, ZREF, LREF, SREF)
Cf2py intent(in) XREF, YREF, ZREF, LREF, SREF
      ...
      ENTRY AERCFG(BIAICX)
Cf2py intent(in) BIAICX
```

Elles commencent par `C` : pour un compilateur Fortran ce sont des
commentaires, le code reste compilable tel quel. f2py en tire une fonction
Python par point d'entrée, `aerini(xref, yref, zref, lref, sref)`, `aercfg(biaicx)` et
`aerdsp(bcx, fcx, …, fdcmg)`, `cx, …, idomai, ierr = aercal(mach, …, pdyn)`,
et expose chaque `COMMON` comme un attribut : `aerolib.aertab`, `aerolib.aertb5`,
`aerolib.probe`, `aerolib.prbdsp`. La suite est dans
`PYTHON/README.md`.

Deux contraintes de f2py sur les sources : **ASCII pur** (un accent dans un
commentaire fait échouer la lecture — `construire.sh` le signale avant), et
des noms qui ne diffèrent pas que par la casse (f2py met tout en minuscules).

## 8. Sondes de validation

`aero_probe.inc` déclare un `COMMON /PROBE/` avec une variable par table :
`VALID_TAB_CX`, `VALID_TAB_CZ`, `VALID_TAB_CM`, `VALID_TAB_CY`, `VALID_TAB_CL`,
`VALID_TAB_CN`, `VALID_TAB_DCXP`, `VALID_TAB_DCMG`, `VALID_TAB_DCZR`,
`VALID_TAB_DCXB`, puis `VALID_TAB_CLP`, `VALID_TAB_CMQ`, `VALID_TAB_CMAP`,
`VALID_TAB_CNR`, `VALID_TAB_CNBP` pour l'amortissement. `AERCAL` y recopie la
valeur interpolée **juste après** chaque lecture de table, avant que le code ne
la transforme. Celles de `TDCZR` et `TDCXB` valent l'incrément lu, avant qu'il
s'ajoute à CZ et à CX :

```fortran
      CX = INTE2D(TMACH, NM, ISATU, TALPHA, NA, IEXTR, TCX, NM,
     &            MACH, ALPHA, IS)
      VALID_TAB_CX = CX
```

C'est ce que lit le test de lecture de table (`VALIDATION/01_LECTURE_TABLES/`,
`00_DOC/03_LECTURE_TABLES.md` de cfd-validation) : sur un nœud, la sonde doit
valoir la table. La sortie `CX`, elle, reçoit ensuite l'incrément propulsif,
et `CM` les gouvernes et le report des moments.

Une sonde n'est écrite que si sa table est lue : `VALID_TAB_DCXP` seulement
quand `IPROPU = 1`, et aucune quand `AERCAL` sort en erreur (`IERR` 1, 3 ou 4).
Le Fortran ne la remet pas à zéro ; c'est l'appelant qui le fait avant chaque
appel (`ModeleF2py` la met à NaN), pour qu'une sonde non atteinte ne garde
pas la valeur de l'appel précédent.

**Sondes de dispersion.** `COMMON /PRBDSP/` encadre la dispersion de chacune
des huit valeurs dispersées (`DCZR`, `DCXB` et les dérivées d'amortissement ne le sont pas) :
`VALID_DSP_<TABLE>_NOM`, la valeur **nominale** juste avant, puis
`VALID_DSP_<TABLE> = B + F · nominale`, la valeur **dispersée** :

```fortran
      VALID_TAB_CX = CX
      VALID_DSP_CX_NOM = CX
      CX = SBCX + SFCX * CX
      VALID_DSP_CX = CX
```

Ici la nominale est la valeur lue. Dans un autre code, un calcul peut
s'intercaler entre la table et la dispersion (une correction, un facteur
d'échelle) : c'est pourquoi la nominale a sa propre sonde, posée **juste
avant** la dispersion, et c'est elle que prend le test 05
(`VALIDATION/05_DISPERSION/`). À chaque appel, `VALID_DSP` doit valoir
`B + F · VALID_DSP_NOM` au bit près, et les (B, F) qu'on en identifie doivent
suivre les lois tirées. Le test 04 reconstruit les coefficients à partir des
`VALID_DSP_*`. D'autres noms se déclarent dans `ModeleAeroElementaire` :
`Dispersions(fichier, sonde_nominale="valid_dsp_{c}_nom", sonde_dispersee="valid_dsp_{c}")`.
