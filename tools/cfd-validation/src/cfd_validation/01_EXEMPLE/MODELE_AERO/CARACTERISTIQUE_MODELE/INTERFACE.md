# Brancher un modèle aéro sur la carte d'identité

`CARACTERISTIQUE_MODELE` ne connaît du modèle qu'**une fonction** :

```python
def calcul_aero(df: pandas.DataFrame) -> pandas.DataFrame
```

Un tableau de points de vol entre, un tableau de résultats sort. Peu importe ce qu'il y a
derrière : le Fortran de ce paquet, un autre code, une table Excel, un réseau de neurones.
Tout le reste (équilibrage, stabilité, performances, figures, site) est calculé ici à partir
de ces colonnes.

```
vehicule.yaml ──► CDG, masses, butées ─┐
                                       ├─► points de vol ─► calcul_aero(df) ─► coefficients ─► figures, site
grilles Mach, α, δm, altitude ─────────┘      (19 colonnes)                    (26 colonnes)
```

## En trois étapes

**1. Écrire l'adaptateur** `mon_modele.py`. Partir de `EXEMPLE_EXTERNE/mon_modele.py`, un cas
complet : modèle en radians, positions en mm depuis le culot, moments au culot.

```python
def calcul_aero(df):
    brut = mon_code(mach=df["Mach"], alpha=np.radians(df["alpha_deg"]), ...)    # vos entrées, vos unités
    return pd.DataFrame({"CA": -brut.cx, "CN": -brut.cz, ..., "iDomai": ...}, index=df.index)
```

**2. Le déclarer** dans `vehicule.yaml` :

```yaml
modele:
  source: mon_modele.py:calcul_aero   # fichier (relatif au YAML) : fonction
  lref: 0.2                           # m, celle des coefficients de moment
  sref: 0.0314159                     # m²
  nom: "Mon modèle"                   # facultatif, comme ce qui suit
  version: "3.2"
  xref: -3.7                          # m depuis le nez : point de référence des moments (affiché)
  domaines: {1: subsonique, 2: transsonique, 3: supersonique}    # noms des iDomai
  hors_domaine: 0        # numéro(s) de iDomai à exclure de l'équilibrage ; 9, [9, 99], ou [] pour aucun
  verbose: non           # ce que le modèle écrit va dans SORTIE/MODELE.log, pas à l'écran (défaut : oui)
```

**3. Contrôler, puis lancer** :

```bash
python caracteriser.py --controler     # les conventions seules, une seconde
python caracteriser.py --site-seul     # le site
python caracteriser.py                 # tout
```

Pour un autre **MODELE_AERO de ce paquet**, il n'y a rien à écrire ni à déclarer :
`python caracteriser.py --modele /chemin/MODELE_AERO` (chemin réel ou lien). `lref`, `sref`,
version, bornes, domaines et lois y sont lus. `--modele` accepte aussi
`mon_modele.py:calcul_aero` et l'emporte alors sur `source` ; `lref` et `sref` restent dans le YAML.

## Le repère

Axes corps **FRD**, origine **au nez** :

| Axe | Vers | Donc |
|:--|:--|:--|
| x | l'avant | `xcdg` est **négatif** : le CDG est derrière le nez |
| y | la droite | `CY` et `Fy` positifs à droite |
| z | le bas | `Fz` est négatif quand la fusée porte vers le haut (`CN` > 0) |

**Tous les moments sont au CDG** `(xcdg, ycdg, zcdg)` de la ligne, pas au nez ni au point de
référence des tables. C'est l'adaptateur qui les transporte. Si votre modèle les donne en un
point R :

```
Cl(G) = Cl(R) − [ (yG − yR)·CZ − (zG − zR)·CY ] / L        CZ = −CN,  CX = −CA
Cm(G) = Cm(R) − [ (zG − zR)·CX − (xG − xR)·CZ ] / L
Cn(G) = Cn(R) − [ (xG − xR)·CY − (yG − yR)·CX ] / L
```

## Ce que la fonction reçoit

Dix-neuf colonnes, toujours toutes là, sans valeur manquante.

| Colonne | Sens | Unité |
|:--|:--|:--|
| `Mach` | nombre de Mach | – |
| `Altitude_m` | altitude pression, géopotentielle en atmosphère standard | m |
| `alpha_deg`, `beta_deg` | incidence, dérapage | ° |
| `DL`, `DM`, `DN` | braquages en roulis, en tangage, en lacet | ° |
| `P_deg`, `Q_deg`, `R_deg` | vitesses de roulis, de tangage, de lacet | °/s |
| `alpha_point`, `beta_point` | dérivées de l'incidence et du dérapage | °/s |
| `xcdg`, `ycdg`, `zcdg` | CDG depuis le nez, axes FRD | m |
| `iPropu` | propulsion : 0 éteinte, 1 allumée | – |
| `PP1`, `PP2`, `PP3` | paramètres propulsifs libres : `pp1` à `pp3` de la configuration, ou balayés par `etude.pp1`… | – |

Un paramètre que votre modèle n'a pas s'ignore, tout simplement.

## Ce qu'elle doit rendre

| Colonnes | Sens | |
|:--|:--|:--|
| `CA`, `CN`, `CY` | forces **statiques** : axiale vers l'arrière, normale vers le haut, latérale à droite | requises |
| `Cl`, `Cm`, `Cn` | moments **statiques** au CDG, rapportés à `lref` | requises |
| `Clp`, `CYr`, `Cmq`, `CNq`, `Cnr` | les 5 amortissements, par vitesse réduite (`P·L/2V`, `Q·L/2V`, `R·L/2V`, en rad) : roulis par P ; force latérale et lacet par R ; force normale et tangage par Q | requises |
| `Cmap`, `Cnbp` | amortissement temporel, par `alpha_point·L/2V` et `beta_point·L/2V` en rad | requises |
| `iDomai` | domaine de vol, entier ; **0 : hors domaine**, sauf si `hors_domaine` donne d'autres numéros, ou si `domaines` nomme le 0 | requise |
| `CA_tot` … `Cn_tot` | coefficients totaux : statique + amortissement | contrôle |
| `Fx` … `Mz` | efforts au CDG, axes FRD (N, N·m), avec les totaux | contrôle |

- **Requises** : sans elles, erreur qui les nomme. Un modèle sans amortissement rend 0.
- **Contrôle** : elles ne servent qu'à vérifier les conventions. Absentes, la carte se fait quand
  même ; ce qu'elles auraient vérifié est signalé « non vérifiable ».
- Toute autre colonne est ignorée, sauf celles déclarées en plus (ci-dessous). Les colonnes
  d'entrée peuvent être rendues aussi (la surcouche le fait) : elles prouvent alors que l'ordre
  des lignes est le bon.

**Un coefficient de plus.** Un modèle qui rend d'autres coefficients (un `CYp`, un `Clb` à part…)
les déclare dans `vehicule.yaml` :

```yaml
modele:
  source: mon_modele.py:calcul_aero
  coefficients_en_plus: [CYp, Clr]
```

Ils deviennent alors requis, et la section B, la section C et le site les montrent comme les
treize autres. Un nom déjà dans la forme standard est refusé.

**Une ligne rendue par ligne reçue, dans le même ordre.** Un point hors domaine se rend aussi,
avec un `iDomai` hors domaine, 0 par défaut (ses coefficients peuvent valoir NaN) : il devient une zone hachurée. Forme et
ordre sont vérifiés à chaque appel.

**Dispersions** (section I) : si la fonction accepte `n_tirage` (et `graine`), elle est appelée avec.
Elle rend alors toutes les lignes pour le premier tirage, puis toutes pour le suivant…, avec une
colonne `tirage`. Sans cet argument, la section est sautée.

## Le contrôle des conventions

Une convention mal comprise ne plante pas : elle dessine une fusée plausible et fausse. Avant
tout calcul, `carac/contrat.py` appelle donc le modèle sur quelques points, déplace une entrée à
la fois, et compare la réponse à ce qu'impose la mécanique.

| Ce qui est vérifié | Attrape |
|:--|:--|
| `Fx = −q·S·CA_tot`, `Fy = q·S·CY_tot`, `Fz = −q·S·CN_tot`, `M = q·S·L·C_tot` | signes et axes, mauvais `sref` ou `lref`, autre atmosphère |
| CDG avancé de δ : `ΔCm = −(δ/L)·CN`, `ΔCn = −(δ/L)·CY` ; de même en y et en z | moments non transportés, mm pour m, axe inversé |
| `Cm_tot − Cm = Cmq·Q·L/2V`, et les six autres | °/s pour rad/s, L/V pour L/2V, rotation oubliée |
| totaux = statiques sans rotation | statique et total confondus |
| mêmes points dans un autre ordre | lignes triées, état gardé d'un point au suivant |
| signes de CA, CNα, CYβ, Clp, Cmq, Cnr | indicatif |
| **position du foyer et des gouvernes, en m du nez** | à lire : est-ce bien sur votre fusée ? |

Une relation non tenue est une **faute**, avec l'erreur probable (« obtenu = 1000 × attendu :
position lue en m au lieu de mm »). Le script s'arrête alors, code 2, sans rien tracer ;
`--passer-outre` continue, et le note dans le résumé.

L'écart admis est relatif, `1e-4` de la plus grande valeur attendue. `--tolerance T` le change
(noté dans le résumé). Avant d'élargir, regardez le rapport affiché : un écart **constant** d'un
point à l'autre (« obtenu = 1,001 × attendu ») n'est pas un arrondi mais une référence qui
diffère, le plus souvent `sref` ou `lref` arrondis d'un côté seulement. Le script calcule q avec
l'atmosphère standard, `Altitude_m` étant l'altitude pression (géopotentielle en atmosphère
standard). Un modèle qui calcule q autrement s'en écarte d'une quantité qui varie avec
l'altitude.

Ce que le contrôle **ne peut pas voir** : un modèle cohérent mais faux. Un moment donné avec le
mauvais signe au point de référence, puis bien transporté, respecte toutes les relations ; seule la
position du foyer le trahit. D'où la dernière ligne du tableau, à lire vraiment.

## Où c'est dans le code

| Fichier | Rôle |
|:--|:--|
| `carac/modele.py` | charge le modèle, donne la liste des colonnes (`ENTREES`, `SORTIES_REQUISES`…) |
| `carac/aero.py` | `NOMS`, la seule table entre les noms standard et les noms courts (`mach`, `dm`…) ; l'appel |
| `carac/contrat.py` | les contrôles ci-dessus |

Calculés ici, jamais demandés au modèle : la vitesse et la pression dynamique (atmosphère
standard, cfd-atm), `Cx`, `Cy_aero`, `Cz` et la finesse (repère aérodynamique, avec α **et** β, à partir
de `CA`, `CY`, `CN`). Le facteur de charge vient de `Cz` : nz = q·S·Cz/(m·g₀).
