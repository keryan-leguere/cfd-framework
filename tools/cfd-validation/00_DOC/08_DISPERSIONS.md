# 08 — Dispersions : les tirages d'un modèle, et leur test

Un modèle dispersé calcule, pour chaque coefficient, `c' = B + F · c` : un
biais et un facteur d'échelle tirés d'une loi. Le code ne tire rien, il reçoit
`B` et `F` en arguments. Restent trois questions : d'où viennent les valeurs,
qui les pose dans les arguments, et comment prouver que le code en fait ce qu'il
doit. Les deux premières sont l'affaire de `Dispersions`, la troisième de
`valider_dispersion`. Les tirages eux-mêmes sont ceux de `cfd-dispersion`
(OpenTURNS), importé seulement quand il faut tirer.

## 1. Le fichier des lois

```yaml
convention: lineaire            # la relation que le code applique (CONVENTIONS de cfd-dispersion)
lois:
  CX: {arg_biais: bcx,  arg_fe: fcx, Biais_Type: 5, Biais_M: 0.0, Biais_ET: 0.01, FE_Type: 6, FE_M: 1.0, FE_ET: 0.08}
  CY: {arg_biais: null, arg_fe: fcy, Biais_Type: 1, Biais_M: 0.0, Biais_ET: 0.0,  FE_Type: 4, FE_M: 1.0, FE_ET: 0.10}
correlation:                    # facultatif
  CX, CZ: 0.6
```

Les six clés `Biais_*` et `FE_*` sont celles de `cfd-dispersion`. `arg_biais` et
`arg_fe` nomment les arguments du code qui reçoivent chaque composante ;
`arg_biais: null` dit que le code n'a qu'un facteur pour ce coefficient.

**`ET` est une demi-étendue, pas un écart-type** : `σ = ET/2` pour les lois
gaussiennes. C'est l'erreur la plus coûteuse du modèle, et rien ne la montre sur
une courbe ; les contrôles C1, C2 et C5 sont là pour elle.

Refusés, avec le nom de la ligne fautive : une loi sans `arg_biais` ou `arg_fe`, un
argument donné à deux lois, un biais demandé là où le code n'en a pas, une clé
inconnue.

## 2. `Dispersions`

```python
from cfd_validation import Dispersions

DISPERSIONS = Dispersions("lois_dispersion.yaml")
```

| Appel | Ce qu'il fait |
|---|---|
| `completer(defauts)` | ajoute le tirage neutre aux valeurs d'init ; refuse un argument écrit des deux côtés |
| `croiser(df, 300, graine=1)` | chaque ligne de `df` × 300 tirages, le même lot à toutes les lignes, numéro dans `tirage` |
| `croiser(df)` | un tirage neutre, numéro 0 |
| `vers_cfd_dispersion(sortie)` | `bcx`, `fcx` → `CX_Biais`, `CX_FE` ; `CX`, `CX_nominal` pris sur les sondes |
| `correspondance`, `arguments`, `sondes` | ce que dit le fichier, sans `cfd-dispersion` |
| `lois()` | le jeu de lois de `cfd-dispersion` |

`Dispersions(None)` est un modèle sans dispersion : rien n'est ajouté nulle part,
et demander un tirage est une erreur. L'encapsulation s'écrit donc pareil dans
les deux cas, en deux lignes :

```python
@classmethod
def defauts_init(cls):
    return cls.DISPERSIONS.completer(super().defauts_init())

def calcul_aero_elementaire(self, entrees, n_tirage=None, *, graine=None, methode="mc", csv=None):
    df = self.DISPERSIONS.croiser(entrees, n_tirage, graine=graine, methode=methode)
    return self.calcul_elementaire(self.completer_init(df), csv=csv)
```

Le tirage neutre n'est écrit nulle part : il dépend de la convention (`F = 1` en
`lineaire`, `F = 0` en `pourcentage`), et `cfd-dispersion` le résout.

## 3. Les deux sondes

Le code encadre chaque dispersion de deux sondes : la valeur **nominale** juste
avant, la valeur **dispersée** juste après.

```fortran
      VALID_DSP_CX_NOM = CX
      CX = SBCX + SFCX * CX
      VALID_DSP_CX = CX
```

La nominale n'est pas forcément la valeur lue dans la table, un calcul peut
s'intercaler : c'est elle la référence du test. D'autres noms se déclarent une
fois, `Dispersions(fichier, sonde_nominale="nom_{c}", sonde_dispersee="dsp_{c}")`,
où `{c}` est le coefficient en minuscules. Une sonde que le code ne rend pas est
une erreur qui la nomme et liste celles qu'il rend.

## 4. Le test

```python
res = valider_dispersion(
    DISPERSIONS, evaluer=modele.calcul_aero_elementaire,
    points_de_vol={"P1": {"mach": 0.8, "alpha": 4.0, ...}, "P2": {...}},
    n_tirages=500, graine=2026,
    tables=declarer_tables(modele), defauts=DEFAUTS,     # facultatifs : les polaires dispersées
    sortie="DISPERSION",
)
```

| | Contrôle | Ce qu'il compare |
|---|---|---|
| C1 | lois tirées | les (B, F) du lot contre les lois : support, moyenne, écart-type, forme |
| C2 | lois appliquées | les (B, F) que le code applique **vraiment**, identifiés sur ses sondes, contre les lois |
| C3 | identifiés = tirés | ces (B, F) contre ceux qu'on a tirés |
| C4 | réponse au tirage | `dispersée = B + F · nominale` à chaque appel, au bit près |
| C5 | loi délivrée | à chaque point de vol, la dispersée contre la loi combinée exacte |
| C6 | neutre, nominal | le tirage neutre ne change aucune sortie ; la nominale ne dépend pas du tirage |

C1, C2 et C5 sont statistiques : le risque de rejet à tort (`alpha`, 5 %) est
corrigé pour le nombre de tests (Šidák).

Ce que chaque faute fait tomber, éprouvé sur `MODELE_AERO` (simulée par
`--defaut`, ou écrite dans le Fortran et recompilée) :

| Faute | Contrôles en échec |
|---|---|
| ET pris pour un écart-type au tirage | C1, C2, C5 |
| biais appliqué avant le facteur, `F·(B + c)` | C2, C3, C4 |
| le facteur de CL branché sur CY | C2, C3, C4, C5 |
| dispersion appliquée avant la sonde nominale | C2, C3, C4, C6 |

**Choisir les points de vol.** Il en faut au moins deux, où chaque coefficient
dispersé est lu, non nul, et différent d'un point à l'autre : sinon `B` et `F` ne
se séparent pas. Un mauvais choix est refusé, avec le coefficient et la raison.

**Compilation en FMA** (`-march=native`) : `B + F·c` y est arrondi une fois au lieu
de deux, le dernier bit change. Déclarer alors `rtol=2.3e-16` (1 ULP) et le
justifier.

## 5. Les polaires dispersées

Avec `tables=` et `defauts=`, les polaires du test d'interpolation
(`05_INTERPOLATION_TABLES.md`) de chaque table dispersée sont redessinées avec le
faisceau des premiers tirages du lot (`n_polaires`, 50 par défaut) et la bande
±1, 2, 3σ de la loi. Elles ne portent **pas de verdict** ; leurs chiffres (valeurs
hors du support exact, part dans ±1σ et ±2σ contre la part attendue) sont dans
`RESULTATS/polaires_faisceaux.csv`.

## 6. Pièces

`RESULTATS/` (`tirages.csv`, `appels.csv`, `identifies.csv`, un CSV par contrôle,
`polaires_faisceaux.csv`), `FIGURES/` (lois, loi délivrée, histogrammes,
`POLAIRES/`), `resume.json`, et `dispersion.log`, le rapport complet, écrit en
dernier avec le SHA-256 de chaque autre pièce.

Couches : `data/dispersion.py` (lecture du fichier), `engine/dispersion.py`
(`Dispersions`), `engine/controle_dispersion.py` (C1 à C6),
`engine/polaires_dispersion.py`, `report/dispersion.py`,
`report/figures_dispersion.py`, `report/figures_polaires_dispersion.py`, façade
`dispersion.py`. Tests : `tests/test_dispersion.py` (faux code, sans Fortran),
`tests/test_modele_aero.py` (le Fortran compilé, fautes comprises).
