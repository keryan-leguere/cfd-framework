# Test de lecture de table

## 1. La question

Un code aérodynamique tabulé fait d'abord une chose : **lire ses tables**.
Avant de juger une interpolation, un report de moments ou une logique de
domaine, il faut établir que, posé sur un nœud, le code rend la valeur qui est
dans la table. Ce test l'établit pour toutes les tables, à toutes les
dimensions, nœud par nœud.

Ce qu'il détecte :
- une table **transposée** (indices permutés dans l'appel) ;
- une **grille décalée** (une grille pour une autre) ;
- une **mauvaise table** (CY lue à la place de CN) ;
- une valeur **altérée** dans le source ;
- une lecture qui **dépend d'une entrée** qu'elle ne devrait pas regarder ;
- une table que le code **ne lit jamais** dans les conditions déclarées.

Ce qu'il ne détecte pas : une erreur d'interpolation **entre** les nœuds. Sur
un nœud, les poids d'interpolation valent 0 ou 1, et c'est ce qui rend la
réponse exacte. L'entre-nœuds est un autre test.

## 2. L'oracle et la sonde

**L'oracle est la table elle-même**, lue là où le code la lit : dans le
`COMMON` que remplit le `BLOCK DATA`, exposé par f2py (`modele.lire("aertab.tcx")`).
Pas de copie dans un fichier à part, qui pourrait diverger du code testé.

**La sonde** est la valeur que le code a lue, recopiée juste après la lecture,
avant toute transformation (incrément propulsif, gouvernes, report des
moments au CDG) :

```fortran
      CX = INTE2D(TMACH, NM, ISATU, TALPHA, NA, IEXTR, TCX, NM,
     &            MACH, ALPHA, IS)
      VALID_TAB_CX = CX
```

Les sondes vivent dans un `COMMON /PROBE/` (`aero_probe.inc`). Comparer la
sortie finale ne suffirait pas : `CX` reçoit ensuite l'incrément propulsif et
`CM` les gouvernes et le report des moments, si bien qu'une sortie juste peut
cacher une lecture fausse compensée ailleurs.

Côté Python, `ModeleF2py` (attribut `SONDES = ("probe",)`) remet chaque sonde
à **NaN avant chaque appel**, puis la rend comme une colonne de plus. Une
table que l'appel n'a pas lue donne donc NaN, pas la valeur de l'appel
précédent. Le test classe ce cas en échec (« sonde non atteinte »), jamais en
lecture juste.

## 3. Déclarer une table

```python
TableReference(
    "CX",                                          # nom (rapport, fichiers)
    modele.lire("aertab.tcx"),                     # valeurs, telles que le code les voit
    {"mach": modele.lire("aertab.tmach"),          # colonnes et grilles,
     "alpha": modele.lire("aertab.talpha")},       #   dans l'ordre des indices Fortran
    sonde="valid_tab_cx",
)
```

**Orientation.** Les axes se déclarent dans l'ordre des indices du Fortran :
`TCX(NM, NA)` → `(mach, alpha)`. f2py rend un tableau de même forme. La forme
est vérifiée : chaque axe doit avoir la taille de sa grille, et en cas d'écart
le message propose l'ordre qui irait. Sur une table **carrée**, la forme ne
peut pas trancher : (alpha, mach) passe la vérification et désigne la
transposée. C'est alors le test qui le révèle, les valeurs ne correspondant
plus.

**Ordre de lecture.** Les nœuds sont parcourus dans l'ordre mémoire du
Fortran, premier indice le plus rapide, qui est celui des `DATA`. La k-ième
valeur listée dans le source est le k-ième point de la figure et du CSV.

### Table au format N/TX/T

Certains codes ne nomment pas une grille par axe : une table à n paramètres y
tient en trois tableaux.

| Tableau | Contenu |
|---|---|
| `NT(n)` | le nombre de points de chaque paramètre |
| `TX(n, NMAX)` | les grilles, **le paramètre en premier indice** : `TX(K, J)` est le J-ième point du paramètre K, la ligne remplie jusqu'à `NT(K)` |
| `T(N1, …, Nn)` | les valeurs, premier indice selon le premier paramètre |

```fortran
      INTEGER NTCM(5)
      DOUBLE PRECISION TXCM(5, 12), TCM(12, N2, N3, N4, N5)
      DATA NTCM / 12, ... /
      DATA (TXCM(1,J),J=1,12) / ... /      ! les 12 points du premier paramètre
```

`TableReference.depuis_ntx` en tire grilles et valeurs ; il ne reste qu'à
nommer les paramètres, dans l'ordre de K :

```python
TableReference.depuis_ntx(
    "CM", modele.lire("bloc.ntcm"), modele.lire("bloc.txcm"), modele.lire("bloc.tcm"),
    axes=("mach", "alpha", "beta", "dm", "dn"),
    sonde="valid_tab_cm",                          # le reste comme TableReference
)
```

La grille du paramètre K est `TX[K, :NT[K]]` ; les valeurs sont
`T[:NT[0], …, :NT[n−1]]`, ce qui accepte aussi un `T` dimensionné plus grand
que la table. Un nombre de paramètres qui diffère entre `NT`, `TX`, `T` et
`axes`, ou un `NT(K)` qui dépasse `TX` ou `T`, est refusé et nommé ; une grille
lue de travers (une colonne de `TX` au lieu d'une ligne) n'est pas strictement
croissante, et `TableReference` la refuse. Exemple réel : DCMG du modèle aéro
(`MODELE_AERO/DOC/01_SOURCES.md` §4.5).

## 4. Des colonnes de la table aux entrées du modèle

`defauts` donne la valeur de **chaque** entrée du modèle ; ses clés sont la
liste des entrées. Pour chaque nœud, le point injecté est construit ainsi :

1. les `defauts` ;
2. les `fixes` de la table (`{"ipropu": 1}` : une table de propulsion n'est
   lue que propulsion allumée) ;
3. les colonnes de la table :
   - **directement**, quand une colonne porte le nom d'une entrée ;
   - sinon par **`vers_entrees`**, la relation inverse de celle du code.

Une colonne qui n'est pas une entrée, sans `vers_entrees`, est refusée et
nommée.

**Conditions de lecture.** Une table que le code ne lit que sur une plage
d'entrée se déclare avec `conditions`, le pendant de `fixes` pour une plage :

```python
TableReference("DCXB", ..., conditions={"mach": "> 0.8"})          # lue au-dessus de Mach 0.8
TableReference("T", ..., conditions={"mach": ["> 0.8", "<= 1.5"]}) # plusieurs : ET
```

Une condition compare une **entrée du modèle** à un nombre (`>`, `>=`, `<`,
`<=`, `==`, `!=`) ; elle se juge sur le point injecté, après les étapes 1 à 3.
Un point qui n'y satisfait pas est **appelé mais pas jugé** : il ne compte ni
comme conforme ni comme échec, il est compté « hors condition » dans le
rapport et dans `resume.json` (`conditions`, `hors_condition`). Ce que le code
rend hors de la condition (NaN, zéro, autre chose) n'est pas l'affaire du test
de lecture : c'est celle des formules qui l'emploient.

Les trois tests de table appliquent la même règle : un nœud, un point de face
ou un point de maille hors condition n'est pas jugé ; une face des bornes dont
aucun point n'y satisfait est « hors condition », non testée, comme une face
`inatteignable` ; les polaires hachurent la partie de l'abscisse hors condition
et ne tracent pas une courbe qui y est tout entière. Une condition sur une
entrée que la table ne pilote pas doit être vraie à sa valeur injectée : sinon
aucun point ne serait lu, et la déclaration est refusée — fixer l'entrée dans
`fixes`.

```python
# Table en (mach, alphat, phia, dm, dn) ; le code calcule
#   cos(alphaT) = cos(alpha)·cos(beta),  phiA = atan2(sin(beta), sin(alpha)·cos(beta))
def polaire_vers_cartesien(df):
    at, phi = np.radians(df["alphat"]), np.radians(df["phia"])
    return {"alpha": np.degrees(np.arctan(np.tan(at) * np.cos(phi))),
            "beta":  np.degrees(np.arcsin(np.sin(at) * np.sin(phi)))}

# Variante simple : table en (mach, alphat), sans azimut
vers_entrees=lambda df: {"alpha": df["alphat"], "beta": 0.0}
```

Un aller-retour par des fonctions transcendantes ne retombe pas au bit près
sur le nœud. La table 5D de l'exemple sort à 13 ULP au plus, et sa tolérance
(`rtol=1e-12`) est déclarée **avec sa justification**. Le rapport distingue
toujours une tolérance par défaut d'une tolérance déclarée.

### Tables en valeur absolue

Beaucoup de tables sont tabulées en **valeur absolue** d'un angle : la traînée
de dérapage est paire en β, on ne tabule que |β| ≥ 0 et le code lit
`ABS(BETA)`. Une déclaration qui n'injecterait que `beta = |β|` ne verrait que
la moitié du domaine : un code qui oublie `ABS` la passerait sans un écart.
`absolus` le déclare, **une seule fois** :

```python
TableReference("DCXB", tdcxb, {"mach": tmach, "beta": tabeta}, sonde="valid_tab_dcxb",
               absolus=("beta",))                                  # le code lit ABS(BETA)
TableReference("T", t, {"mach": m, "alpha": a, "beta": b, "dm": d}, sonde="s",
               absolus=("alpha", "beta", "dm"))                    # plusieurs angles en |x|
```

- L'axe porte le nom de l'entrée (`beta`, pas `abeta`) et sa grille est en |x| :
  des nœuds ≥ 0, sinon la déclaration est refusée.
- Chaque point est joué pour **chaque combinaison de signes** des axes
  absolus : `+`, `−alpha`, `−beta`, `−alpha −beta`, … Le signe est appliqué à la
  colonne de l'axe avant l'injection (directe ou par `vers_entrees`, qui reçoit
  donc la valeur signée) ; l'oracle reste la table en |x|. `0.0 − x` : jamais de
  −0, et un nœud nul n'a pas de miroir (c'est le même point).
- Les résultats portent une colonne `miroir` ; les axes y gardent leur
  coordonnée de table (|x|), l'entrée signée est dans la colonne de l'entrée
  injectée quand elle diffère de l'axe — ou se lit dans `miroir`.
- Le rapport dit « tabulée en |beta| — chaque nœud joué de chaque côté » et,
  en cas d'échec, compte les échecs **par côté** : des échecs du seul côté
  `−beta` (« le résultat dépend du côté joué ») sont la signature d'un `ABS`
  oublié. `resume.json` porte la même chose sous `miroirs`.
- Côté min, une grille qui commence à 0 est `inatteignable` sans avoir à le
  déclarer (|x| < 0 n'existe pas) ; `bornes={"beta": "extrapole"}` vaut alors
  pour le côté max. Une grille en |x| qui commence plus haut (|β| ≥ 2) garde sa
  face min, entre 0 et le premier nœud, jouée des deux côtés.
- Les **polaires** dont l'abscisse est un axe absolu vont de `−max` à `+max` :
  la moitié négative est teintée « Miroir : lue en |β| », les nœuds y sont
  reportés en points creux, l'axe de symétrie tracé en 0
  (`05_INTERPOLATION_TABLES.md` §5).

**Valeur absolue et changement d'unité.** Table en |β| **degrés**, code qui
reçoit β en **radians** : les deux mécanismes se composent. L'axe prend un nom
à lui (`beta_deg` ; nommé `beta`, il serait injecté tel quel, des degrés dans
une entrée en radians), c'est lui qui est déclaré absolu, et `vers_entrees`
convertit la valeur **déjà signée** — `radians(−x) = −radians(x)` au bit près :

```python
TableReference("DCXB", tdcxb, {"mach": tmach, "beta_deg": tabeta}, sonde="valid_tab_dcxb",
               absolus=("beta_deg",),
               vers_entrees=lambda df: {"beta": np.radians(df["beta_deg"].to_numpy())},
               bornes={"mach": "sature", "beta_deg": "extrapole"},
               rtol=1e-12, atol=1e-15, justification="aller-retour degrés → radians → degrés …")
```

Plusieurs angles : un axe `*_deg` par angle, tous dans `absolus`, une seule
fonction `vers_entrees` qui les convertit tous. La tolérance couvre
l'aller-retour degrés → radians → degrés, qui rate parfois le nœud d'1 ULP
(comme DCZR). Exemple complet, vérifié sur le Fortran compilé :
`declarer_dcxb_radians` dans `VALIDATION/tables_modele.py`.

Un repliement qui n'est pas une valeur absolue (un angle ramené dans un
secteur, φ modulo 90°) se déclare encore une fois par branche, chacune avec son
`vers_entrees`.

**Piège de l'axe singulier.** À alphaT = 0, phiA n'est pas défini : le code y
calcule phiA = 0 quel que soit le nœud. La table doit donc y être
indépendante de phiA. La table de l'exemple est générée ainsi, et le test le
vérifie de fait : un nœud (alphaT = 0, phiA = 90) relit la valeur en phiA = 0.

## 5. Combinaisons : la lecture dépend-elle d'autre chose ?

```python
combinaisons={"alpha": [-5, 0, 5], "beta": [-5, 0, 5], "xg": [1.0, 1.4], "ipropu": [0, 1]}
```

Chaque nœud est rejoué pour toutes les combinaisons des entrées que la table
**ne pilote pas** et qui ne sont **pas fixées**. Les autres sont ignorées et
le rapport le dit. La combinaison 0 est toujours celle des défauts. Pour CX
sur (mach, alpha), on combine donc beta, xg et ipropu, et alpha est ignoré.
La lecture de CX ne doit dépendre d'aucune de ces entrées.

**Attribution.** Hors combinaison 0, le plan est un produit complet : une
entrée sans effet a le même taux d'échec pour chacune de ses valeurs. Le
rapport nomme celle dont le taux varie :

```
La lecture dépend de ipropu (échecs par valeur)  ipropu=0 : 0/882  ipropu=1 : 882/882
```

C'est ce qu'il affiche quand la sonde de CX est placée *après* l'incrément
propulsif : faute invisible aux défauts (`ipropu = 0`), révélée seulement
par les combinaisons. Quand le taux est le même partout, le rapport conclut
« lecture fausse, pas dépendance à une autre entrée ». La combinaison 0
est écartée de ce calcul : une valeur par défaut absente des valeurs combinées
(`xg = 1.2` contre `{1.0, 1.4}`) n'y apparaîtrait qu'une fois et prendrait un
taux à elle sans rien dire de l'entrée. Le journal liste en plus les échecs
par combinaison (les 12 premières).

**Éprouvé sur le vrai code** : trois fautes injectées dans le Fortran, chacune
dans une copie compilée à part.

| Faute injectée | Défauts seuls | Avec combinaisons |
|----------------|---------------|-------------------|
| CY lue avec la grille d'alpha au lieu de celle de beta | CY non conforme, 42/49 (justes : β = 0, où les deux grilles coïncident) | idem, « lecture fausse » |
| sonde de CX écrite après l'incrément propulsif | **conforme** | CX non conforme, « dépend de ipropu » |
| DM et DN permutés à l'appel de la table 5D (grille 5⁵ de l'époque) | DCMG non conforme, 2 500/3 125 (justes : DM = DN) | idem, « lecture fausse » |

Coût : le produit des valeurs, multiplié par le nombre de nœuds. Le rapport
l'annonce (« Comb. », « Appels »).

**Les valeurs viennent de la classe du modèle.** Dans l'exemple, rien n'est
déclaré dans le script de test : `ModeleAero.BORNES` donne le domaine
`(min, max)` de chaque argument, des bornes entières désignant un argument
entier, et `ModeleAero.COMBINAISONS` les valeurs combinées par défaut, en
nombre libre par argument. Les deux sont vérifiées à la construction du modèle
(argument inconnu, min > max, défaut ou valeur hors bornes, réel pour un
entier). L'option de `01_lecture_tables.py` les lit :

| Appel | Valeurs combinées |
|-------|-------------------|
| `--combinaisons` | `COMBINAISONS` de la classe |
| `--combinaisons 3` | chaque argument de `BORNES` en 3 valeurs régulières, bornes comprises : alpha dans [−20, 20] donne −20, 0, 20 ; `ipropu` dans (0, 1) donne 0, 1 |
| `--combinaisons alpha=5 dm=0` | `COMBINAISONS`, alpha en 5 valeurs, sans dm |
| `--combinaisons 3 ipropu=0` | tout en 3 valeurs, sauf ipropu, retiré |

Le dossier de sortie suit le choix (`SORTIE/combinaisons_3_alpha5`), et l'en-tête
du rapport liste les valeurs. Une spécification mal écrite sort en 1, jamais en
2 (« non conforme »). Avec `--combinaisons 3` sur l'exemple : 874 719 appels jugés,
CX rejouée pour 3⁶ × 2 = 1 458 combinaisons, conforme, environ une minute.

Un niveau impair garde le défaut dans le produit, ce qui permet l'attribution.
Exemple : la sonde de CN est posée après l'effet de la gouverne de direction,
`CN + 0,1·DN`. Défauts (`dn = 0`) et `COMBINAISONS` (sans dn) ne voient rien ;
`--combinaisons dn=3` trouve la faute, sur CN seule, et l'attribue à dn. Avec
`dn=2` (−20, 20), tout échoue de la même façon : la faute est trouvée, mais le
rapport conclut « lecture fausse » au lieu de l'attribuer à dn.

## 6. Critère

`|code − table| ≤ atol + rtol·|table|`, la table étant l'oracle. Par défaut,
`rtol = atol = 0` : **identité bit pour bit**, justifiée par les poids
d'interpolation exacts sur un nœud. Une sonde NaN contre une valeur finie est
`NON_FINI`, d'écart infini. Mesures par appel : écart signé, ULP, marge
(écart en unités de tolérance), statut. Ce sont les mêmes fonctions que le test
d'intégration (`core/ecarts.py`).

## 7. Pièces

| Pièce | Contenu |
|-------|---------|
| `lecture_tables.log` | Le rapport complet, écrit en dernier, avec le SHA-256 de chaque autre pièce. Identification (versions, empreinte du contenu de chaque table), spécification, résultats, **tous** les points en échec, verdict. |
| `resume.json` | Le même, en types JSON. |
| `TABLES/<NOM>.csv` | La table de référence à plat : colonnes des axes, `valeur`, en ordre de lecture. |
| `RESULTATS/<NOM>.csv` | Un appel par ligne : `noeud`, `combinaison`, colonnes de la table, entrées injectées, `valeur_TAB`, `valeur_CODE`, `ecart`, `ulp`, `marge`, `statut`, `conforme`. Chaque réel au plus court qui redonne le même double (`0.3`, pas `0.29999999999999999` — le même nombre) : lisible et relu au bit près. |
| `FIGURES/synthese_tables*.svg` | Un panneau par table, six par page. SVG seul par défaut (`formats=("png", "pdf")` pour d'autres). |

Les coordonnées d'un point en échec tiennent dans **une** colonne
(`mach=0.95  alpha=5`) : le rapport garde la même largeur en 2D qu'en 5D.

## 8. Lire la figure

- **x** : rang du nœud dans l'ordre de lecture ; **y** : la grandeur.
- **Points bleus** : la table. **Croix vermillon** : le code, pour toutes les
  combinaisons, au rang de leur nœud. Les croix sont toujours **au-dessus**,
  plus petites que les points : chacune garde un liseré bleu, si bien qu'on
  voit les deux même quand ils coïncident, et une croix sans liseré s'écarte.
  Une lecture invariante pose la même croix à chaque combinaison : seuls les
  couples (nœud, valeur lue) distincts sont tracés.
- **Traits verticaux** : changements de l'axe le plus lent (le dernier),
  étiquetés en tête par sa valeur. En 2D, ce sont les colonnes de la table ; en
  5D, les grands blocs, à l'intérieur desquels on devine les suivants.
- **Cercle noir** : hors tolérance. **Triangle au pied** : sonde non atteinte.
- Au-delà de 2 000 marqueurs, le nuage est tramé (une image dans le SVG) pour
  que le fichier reste léger ; axes et texte restent vectoriels. Les cercles
  « hors tolérance » rapetissent quand ils sont des milliers, pour ne pas
  former une tache.

## 9. API

```python
from cfd_validation import TableReference, valider_lecture_tables

res = valider_lecture_tables(
    tables, evaluer=modele.calcul_aero_elementaire, defauts=DEFAUTS,
    combinaisons=None, identifiant="VAL-TAB-01", metadonnees={...},
    sortie="LECTURE_TABLES", figures=True, nettoyer=False,
)
res.conforme, res.verdict, res.tables[0].echecs()
```

`evaluer` est n'importe quelle fonction `DataFrame → DataFrame` : une ligne
par point, colonnes = les entrées, rendue dans le même ordre avec les colonnes
de sonde. Le test ne sait rien de f2py. `relire_tables` fait le même calcul
sans rien afficher ni écrire.

Exemple complet : `src/cfd_validation/01_EXEMPLE/MODELE_AERO/VALIDATION/01_LECTURE_TABLES/01_lecture_tables.py`,
lancé avec les autres tests par `VALIDATION/RUN_VALIDATION.sh`, qui écrit le
récapitulatif `SORTIE/RECAP.txt`.
