# Partie 3 : le domaine à calculer quand on connaît les trajectoires

> Rapport d'étude préalable (2026-11-29), écrit **avant tout code**, comme
> `02_REMPLISSAGE.md` l'a été pour la partie 2. Il fait l'état des lieux des paquets frères,
> explique ce qu'une trajectoire *temporelle* apporte de plus que ses bornes, chiffre les
> méthodes sur un lot de 200 tirs et propose une architecture pour `cfd-doe`.

Les parties 1 et 2 partent de bornes : `alpha: [-20, 20]`, `DM: [-20, 20]`… La partie 1 en
retire ce que les symétries permettent de déduire, la partie 2 remplit le reste. Une fois qu'on
dispose de trajectoires simulées (RocketPy, Monte-Carlo), prendre le min et le max de chaque
variable sur le lot **ramène exactement à la partie 1**. On n'aurait alors rien appris des
trajectoires.

Une trajectoire donne pourtant beaucoup plus que des bornes : **quelles combinaisons** de
variables se produisent ensemble, **combien de temps** on y reste, et **à quelle pression
dynamique**. Ce document montre que sur un lot réaliste, le domaine réellement parcouru occupe
**0,2 % du pavé** en dimension 5, et qu'on peut le couvrir à 99,9 % sans extrapoler.

## Sommaire

1. [État des lieux : ce que les paquets frères font déjà](#1-état-des-lieux--ce-que-les-paquets-frères-font-déjà)
2. [Ce que la trajectoire temporelle apporte](#2-ce-que-la-trajectoire-temporelle-apporte)
3. [Six façons de décrire le domaine, de la plus grossière à la plus fine](#3-six-façons-de-décrire-le-domaine-de-la-plus-grossière-à-la-plus-fine)
4. [Les chiffres sur un lot de 200 tirs](#4-les-chiffres-sur-un-lot-de-200-tirs)
5. [Le cas de la fusée étudiante sous RocketPy](#5-le-cas-de-la-fusée-étudiante-sous-rocketpy)
6. [Architecture proposée pour `cfd-doe` partie 3](#6-architecture-proposée-pour-cfd-doe-partie-3)
7. [Décisions à prendre](#7-décisions-à-prendre)
8. [Sources](#8-sources)

---

## 1. État des lieux : ce que les paquets frères font déjà

Deux paquets du dépôt touchent à la trajectoire. **Ils ne font pas la même chose** et la partie 3
a besoin des deux.

### 1.1 `tools/cfd-traj` : du lot dispersé au plan CFD

C'est déjà, en grande partie, une « partie 3 » écrite indépendamment de `cfd-doe`. Entrée : un CSV
par tir avec huit colonnes obligatoires `time, Mach, Altitude, alpha, beta, dl, dm, dn`, plus
autant de colonnes de paramètres qu'on veut. Cinq étapes (`00_DOC/01_METHODE.md`) :

| Étape | Ce qu'elle fait | Équivalent dans `cfd-doe` |
|:---|:---|:---|
| Adimensionnement | altitude → Reynolds (via `cfd-atm`), (α, β) → (α_tot, φ) | (αt, φa) oui ; **Reynolds non** |
| Enveloppe conditionnelle | Mach découpé en bandes ; dans chaque bande, quantiles 0,1 %/99,9 % + marge absolue | **absent** |
| Symétries | 5 groupes de Schoenflies (`Cinfv`, `C4v`, `C4`, `Cs`, `C1`), repliement de φ seul, configuration de maillage par cas (secteur, demi, complet) | plus complet dans `cfd-doe` (strates, braquages en repère mixte, types de trajectoire) ; **coût de maillage absent** |
| Plan | grille anisotrope par bande + coins, ou LHS rejeté sur le nuage (test de support : *k* voisins dans une boule) | partie 2, beaucoup plus riche |
| Couverture | rejoue chaque instant de chaque tir et **nomme** les points hors domaine | **absent** |

Ce que `cfd-traj` apporte en plus de `cfd-doe` :

- **la lecture d'un lot** de trajectoires, tolérante (longueurs différentes, trous, colonnes
  quelconques), avec détection automatique du rôle des colonnes (`inspecter --proposer`) ;
- **le Mach comme variable de conditionnement** : les autres bornes dépendent de la bande ;
- **le Reynolds** à la place de l'altitude ;
- **le contrôle de couverture**, un vrai livrable de revue ;
- **le coût en équivalents configuration complète** (un cas en demi-maillage coûte ½) ;
- le classeur Excel de revue, et un générateur de lots synthétiques (`cfd-traj generer`).

Ses limites, qui justifient de faire mieux dans `cfd-doe` :

- **Les braquages sont exclus de l'analyse.** `dl, dm, dn` reçoivent une plage *mécanique*
  déclarée, la même dans toutes les bandes (`engine/envelope.py`). C'est un choix prudent :
  bâtir la base sur les braquages vus par la trajectoire rendrait la base circulaire. Mais c'est
  précisément la corrélation la plus forte du problème qui est perdue : en vol trimé,
  δm ≈ −k·α (§2.2).
- **Le domaine reste un pavé par bande.** La doc le dit elle-même (§4, « ce que le
  conditionnement ne supprime pas ») : les coins de bande tombent hors du nuage. Le rejet LHS
  corrige l'intérieur, pas les coins, qui sont conservés volontairement.
- **Pas de pondération** : un instant à αt = 30° à l'apogée (pression dynamique nulle) pèse
  autant qu'un instant à αt = 30° en plein propulsé.
- **Le repliement ne concerne que φ.** Il ne replie pas les braquages avec, ce que la règle de
  rotation du repère mixte (`01_BASE_AERO.md` §4) impose de faire dès qu'on les garde.
- **Pas de RocketPy** : il faut d'abord produire les huit colonnes, donc calculer α et β depuis
  l'attitude et le vent, ce que `cfd-traj` ne sait pas faire.

### 1.2 `tools/cfd-trajcast` : lire une vraie trajectoire 6DOF

`cfd-trajcast` sert à faire des vidéos, mais sa couche `data/` fait exactement le travail
d'entrée qui manque à `cfd-traj` :

- **`data/rocketpy_.py`** lit un `rocketpy.Flight` *par accès aux attributs*, sans importer
  RocketPy : `solution` (position, vitesse, quaternion, vitesses angulaires `w1, w2, w3`),
  conventions vérifiées sur un vol réel (ENU, z au-dessus du niveau de la mer, corps RocketPy
  `z` vers le nez ramené en FRD), événements (sortie de rampe, fin de combustion, apogée,
  parachutes), grandeurs `Flight` échantillonnées (`mach_number`, `dynamic_pressure`,
  `angle_of_attack`, `stability_margin`…), le tout **mis en cache disque** ;
- **`data/trajectoire.py`** lit aussi des CSV en conventions déclarées (ENU/NED, quaternion ou
  12 séquences d'Euler, FRD/FLU) ;
- **`core/reperes_locaux.angles_aero`** calcule α = atan2(w, u) et β = asin(v/V) depuis la
  vitesse **air** (vitesse sol − vent, `data/vent.py`) ;
- **`core/atmosphere.py`** : ISA, Mach, pression, masse volumique.

Il ne fait **aucune** analyse de domaine. Il n'a pas non plus de braquages : une fusée RocketPy
est passive.

### 1.3 Le bilan

```
 RocketPy / CSV 6DOF ──► [cfd-trajcast data/] ──► (t, M, h, α, β, p, q, r, q̄, phases)
                                                         │
                                      [cfd-traj]  bandes de Mach, Re, couverture
                                                         │
                                      [cfd-doe 1]  symétries, strates, repère mixte
                                                         │
                                      ► à écrire : domaine visité, pondéré, replié ◄
                                                         │
                                      [cfd-doe 2]  plans, reconstruction des tables
```

Rien de tout cela n'est réutilisable tel quel, car les trois paquets ne partagent ni les
conventions ni les objets. Mais **toutes les briques difficiles existent** : les conventions
RocketPy vérifiées, le repliement exact par strates, le contrôle de couverture.

---

## 2. Ce que la trajectoire temporelle apporte

Un lot de trajectoires est un nuage de points datés dans l'espace (M, Re, αt, φa, δ…, p, q, r).
Cinq informations s'y trouvent que des bornes perdent.

### 2.1 Le nuage est un tube, pas un volume

Le long d'une trajectoire, presque tout est fonction du temps : Mach, altitude, Reynolds,
poussée, masse. Un lot dispersé forme un **tube** autour du vol nominal, de dimension intrinsèque
faible (2 à 3 composantes principales portent 95 % de la variance, d'après le diagnostic ACP de
`cfd-traj`). En dimension 5, le pavé qui contient ce tube est surtout vide.

### 2.2 Les braquages suivent l'incidence

Un engin piloté vole **trimé** : le braquage de tangage compense l'incidence (Cm = 0). Sur le
lot de démonstration, δm = −0,998·α à 0,2° près, δn = −1,09·β à 0,03° près. En vol stabilisé, le
plan (α, δm) se réduit donc à une **bande autour d'une droite**. Le pavé [−20, 20]² en contient
surtout les coins (α = 20°, δm = +20°), qui sont des cas non trimables qu'aucune trajectoire
n'atteint.

> **Le piège de la circularité.** La loi de trim dépend des coefficients que la CFD doit
> justement fournir. Si la base aéro change, la loi δm(α) change, et la bande se déplace. D'où la
> boucle du §3.6 et la **marge transverse** à la bande, qu'il faut régler en connaissance de
> cause. C'est pour cette raison que `cfd-traj` a renoncé aux braquages. Le bon compromis est
> de garder la bande avec une marge explicite, pas de revenir au pavé.

### 2.3 L'incidence dépend du Mach, et de la phase

Sur le lot de démonstration, αt monte jusqu'à 38° sous Mach 0,8 (sortie de rampe, fin de vol),
reste sous 9° en transsonique et sous 12° au-delà. Le Mach est la variable qui structure tout,
d'où les bandes de `cfd-traj`. Les **événements** (`cfd-trajcast` les lit) découpent encore plus
naturellement le vol : rampe, propulsé, balistique, apogée. Chaque phase a son domaine.

### 2.4 Le temps passé et la pression dynamique disent ce qui compte

Tous les instants ne se valent pas :

- le **temps passé** dans une région dit combien de fois le simulateur la consultera ;
- la **pression dynamique** q̄ dit quel effort l'erreur de coefficient y produit : un effort
  vaut q̄·S·C, donc une erreur δC coûte q̄·S·δC ;
- l'**impulsion aérodynamique** q̄·dt combine les deux : c'est, au premier ordre, ce que l'erreur
  de coefficient injecte dans la trajectoire.

Sur le lot : 25,7 % du temps se passe à αt > 10°, mais ce temps ne porte que 0,4 % de l'impulsion
aéro. Au-dessus de 15° : 0,2 % du temps, **0,005 % de l'impulsion**. Les fortes incidences se
produisent là où la fusée va lentement : rampe, apogée.

### 2.5 La sensibilité dit ce qui compte *pour la grandeur qu'on vise*

On peut aller plus loin que q̄ : la dérivée d'une grandeur d'intérêt (apogée, point d'impact,
marge de stabilité minimale) par rapport à chaque coefficient, **à chaque instant**. Elle se
calcule par adjoint pour le coût d'une trajectoire (thèse de Stanford citée en §8), ou plus
simplement par différences finies : on perturbe CN de 1 % dans une fenêtre de Mach et on relance
le tir. Une région où l'apogée est insensible au coefficient peut se contenter d'un calcul
grossier, même si on y passe beaucoup de temps.

---

## 3. Six façons de décrire le domaine, de la plus grossière à la plus fine

### 3.1 Le pavé global (partie 1)

Min/max de chaque variable sur le lot, ou plage déclarée. Simple, sûr, et **cent fois trop
grand** en dimension 5. C'est le bon choix tant qu'on n'a pas de trajectoires, et il reste la
référence pour comparer les autres.

### 3.2 Les pavés conditionnels par bande de Mach (`cfd-traj`)

Un pavé par bande, sur des quantiles + marge. Il retire la corrélation dominante (Mach ↔
incidence) mais garde des coins hors nuage à l'intérieur de chaque bande. Gain mesuré : ×3,5
(§4.1). Il a l'avantage d'être **lisible en revue** : une dizaine de lignes de tableau.

### 3.3 Les cellules visitées de la grille de table (recommandé)

On choisit d'abord la **grille de la table** que lira le simulateur : niveaux de Mach resserrés
en transsonique, pas de 2,5° sur les angles, par exemple. Chaque instant de chaque tir tombe dans
une cellule de cette grille. Le domaine à calculer est **l'ensemble des sommets des cellules
visitées**.

Pourquoi c'est la bonne brique :

- **C'est exactement ce dont le simulateur a besoin.** Une interpolation multilinéaire dans une
  cellule n'utilise que ses 2ⁿ sommets. Si tous les sommets des cellules visitées sont calculés,
  **aucun point du lot n'est extrapolé**. C'est un théorème, pas une statistique.
- **Les coins de pavé disparaissent** : une cellule non visitée ne coûte rien.
- **Pas de paramètre de forme** : pas de rayon de boule, pas de largeur de noyau. La seule
  décision est la grille, qu'il faut prendre de toute façon pour la table.
- **Ça se combine avec les symétries** : on replie chaque point de trajectoire dans le domaine
  fondamental (`Contexte.replier` de la partie 2) *avant* de compter les cellules. Les gains se
  multiplient.
- **Ça se combine avec la partie 2** : les nœuds visités sont un masque. Une grille filtre ses
  nœuds par le masque, un plan tiré échantillonne dans les cellules visitées, le krigeage
  restreint ses candidats.

Le revers : un tir **non vu** peut passer par une cellule voisine non calculée. D'où la
marge (§4.2) : on mesure le risque en tenant des tirs à l'écart, puis on dilate le masque là où
c'est nécessaire.

La littérature dispose d'estimateurs de support plus élaborés : enveloppe convexe (mauvaise, le
tube n'est pas convexe), α-shapes, boule autour des *k* plus proches voisins (le test de rejet de
`cfd-traj`), SVM à une classe. Aucun ne donne la garantie de non-extrapolation de la grille, et
tous ajoutent un paramètre à justifier.

### 3.4 Les régions de plus haute densité (HDR), pondérées par le temps ou par q̄·dt

Les cellules visitées sont triées par poids décroissant (temps passé, ou impulsion aéro q̄·dt),
et on garde les premières jusqu'à 99 % ou 99,9 % du poids. C'est la version discrète des
*highest density regions* des statisticiens : l'ensemble de plus petit volume qui contient une
probabilité donnée.

Avec q̄·dt, on calcule finement là où l'erreur pèse, et on laisse au reste une valeur
**grossière mais présente** : la partie 1 sur une grille lâche, ou la méthode semi-empirique
(Barrowman, DATCOM) que RocketPy utilise déjà. Le domaine n'a plus une frontière unique mais des
**niveaux de fidélité** : cœur fin, couronne grossière, extérieur semi-empirique. La partie 2
sait déjà faire de la multi-fidélité.

> **Attention à ce que la pondération ne justifie pas.** Un point rare à fort q̄ (rafale
> transverse en plein propulsé) pèse peu en temps et beaucoup en effort. Un point à fort αt et
> q̄ nul (apogée) ne pèse rien, sauf si c'est là qu'on éjecte le parachute et que l'attitude
> compte. Pondérer, c'est choisir une grandeur d'intérêt. Il faut la nommer dans l'étude.

### 3.5 La pondération par sensibilité (axée sur un objectif)

On remplace le poids q̄·dt par |∂J/∂C(x)|, la sensibilité d'une grandeur d'intérêt J aux
coefficients au point x. Les travaux récents (§8 : Stanford ; arXiv 2509.04651 ; Sandia) montrent
un facteur 3 à 4 en précision à budget égal par rapport à un échantillonnage guidé par la seule
incertitude du métamodèle. C'est l'étape la plus coûteuse à mettre en œuvre. Pour une fusée
étudiante, q̄·dt en est une bonne approximation au premier ordre.

### 3.6 La boucle : base → trajectoires → domaine → base

Les trajectoires qui définissent le domaine ont été calculées avec une aéro **provisoire**
(Barrowman dans RocketPy). Quand la base CFD la remplace, les trajectoires bougent, et le domaine
aussi. La procédure robuste est un point fixe :

```
 aéro v0 (semi-empirique) ─► lot Monte-Carlo ─► domaine D0 ─► CFD sur D0 ─► aéro v1
        ▲                                                                       │
        └──────────── lot avec aéro v1 ─► couverture de D0 ? ◄──────────────────┘
                         non : D1 = D0 ∪ cellules nouvelles, on calcule la différence
```

La couverture du §4.2 sert de critère d'arrêt. En général, une ou deux itérations suffisent, car
le tube bouge peu quand l'aéro change de quelques pourcents. Seuls les points nouveaux sont
calculés à chaque itération.

---

## 4. Les chiffres sur un lot de 200 tirs

Lot synthétique `cfd-traj generer --n-tirs 200` (graine 12345) : 76 623 instants, Mach 0,1 à 4,6,
apogée moyenne 45 km, braquages issus d'un autopilote simplifié. **Ce n'est pas une fusée
étudiante** (§5), mais c'est un engin piloté. Il exerce donc la corrélation de trim, absente
d'une fusée passive. Grille de table : 18 niveaux de Mach (resserrés autour de Mach 1), pas de
2,5° sur α, β, δm, δn, δl. Les figures sont **sans symétrie** : le repliement cruciforme les
divise encore d'un facteur proche de 8, de la même façon pour toutes les méthodes.

Scripts : `00_DOC/03_DEMO/occupation_cellules.py` et `generalisation_marges.py`.

### 4.1 Nombre de nœuds de table

| Espace | Pavé global (partie 1) | Pavés par bande (`cfd-traj`) | Cellules visitées | 99 % du temps |
|:---|---:|---:|---:|---:|
| (M, α, β) | 10 602 | 3 451 (33 %) | 1 106 (10 %) | 349 (3,3 %) |
| (M, α, β, δm, δn) | 3 063 978 | 866 943 (28 %) | **7 759 (0,25 %)** | 2 262 (0,07 %) |
| + δl | 15 319 890 | 4 334 715 (28 %) | 27 843 (0,18 %) | 11 638 (0,08 %) |

Lecture :

- les pavés par bande gagnent un facteur constant d'environ 3,5, **quelle que soit la
  dimension** : ils retirent la corrélation avec le Mach et aucune autre ;
- les cellules visitées gagnent **d'autant plus que la dimension croît** : ×10 en 3D, ×400 en
  5D. Chaque dimension corrélée ajoutée multiplie le pavé par son nombre de niveaux, et le tube
  presque pas. C'est l'effet du trim (§2.2) ;
- le synthétique exagère le trim (δm = −α presque exactement). Sur un vrai autopilote avec retard
  et saturation, la bande s'élargit, mais on reste à des ordres de grandeur du pavé.

### 4.2 Généralisation : couvrir les tirs qu'on n'a pas encore vus

Le domaine est construit sur *n* tirs, puis on mesure la part des instants de 50 **autres** tirs
qui tombent dans une cellule calculée (5 tirages, espace (M, α, β, δm, δn)) :

| Tirs appris | Nœuds | Couverture des tirs inconnus | Dilaté d'une cellule (toutes directions) | Couverture |
|---:|---:|---:|---:|---:|
| 25 | 3 681 | 98,74 % | 41 803 | 99,85 % |
| 50 | 4 718 | 99,33 % | 49 145 | 99,94 % |
| 100 | 6 254 | 99,51 % | 60 329 | 99,97 % |
| 150 | 7 090 | 99,65 % | 64 580 | 99,98 % |

Deux conclusions :

- **Le domaine converge vite avec le nombre de tirs** : 50 tirs donnent déjà 99,3 %. La
  couverture est un *indicateur de convergence du lot* : tant qu'elle monte, le Monte-Carlo est
  trop petit pour définir le domaine.
- **La dilatation isotrope coûte cher** (×9 nœuds en 5D, car une cellule a 3⁵ − 1 = 242
  voisines) pour gagner 0,3 point.

### 4.3 Marge sélective

Sur 150 tirs appris :

| Dilatation | Nœuds | Couverture |
|:---|---:|---:|
| aucune | 7 090 | 99,65 % |
| ±1 cellule en Mach seul | 9 475 | 99,76 % |
| ±1 cellule en α et β | 17 405 | 99,78 % |
| ±1 cellule sur chaque axe, sans diagonales | 23 047 | 99,88 % |
| ±1 cellule dans toutes les directions | 64 580 | 99,98 % |

La marge doit être **choisie par axe**, et la couverture sur des tirs tenus à l'écart sert à
la choisir. Dilater en α, β (la dispersion des rafales) et le long de la bande de trim est plus
rentable que de dilater partout.

### 4.4 Pondération

| Poids | 99 % du poids | 99,9 % du poids |
|:---|---:|---:|
| temps passé | 2 262 nœuds | 6 700 nœuds |
| impulsion aéro q̄·dt | **1 173 nœuds** | 2 455 nœuds |

À 99,9 % de l'impulsion aérodynamique, **2 455 nœuds** (0,08 % du pavé, avant symétrie)
portent l'essentiel de ce que la trajectoire doit à l'aérodynamique. Le reste peut venir d'un
niveau de fidélité inférieur.

---

## 5. Le cas de la fusée étudiante sous RocketPy

Une fusée de club change la donne sur plusieurs points.

**Pas de braquages.** Les ailettes sont fixes. L'espace se réduit à (M, Re, αt, φa) et
éventuellement aux vitesses angulaires. Le facteur ×400 du §4.1 vient surtout du trim, il sera
plus modeste ici. Le gain par rapport au pavé tient alors à la forte corrélation Mach ↔ αt ↔
phase.

**Le vent fait l'incidence.** Sans pilotage, αt vient de la dérive de vent et de la
réponse à la rafale. Il est maximal en **sortie de rampe** (vitesse faible, vent latéral
entier) et à l'**apogée** (vitesse air tend vers zéro, αt tend vers 90° et plus). Dans les deux
cas, q̄ est faible. La pondération par q̄·dt (§3.4) est donc ici le levier principal : elle
évite de calculer finement des incidences de 40° qui n'agissent presque pas sur la trajectoire.

**Les phases sont nettes.** Rampe → propulsé → balistique → apogée → parachutes. La descente sous
parachute n'est pas un domaine CFD de la fusée. Le domaine utile s'arrête à l'éjection de
l'extracteur, et `cfd-trajcast` lit déjà les événements de RocketPy.

**Le roulis compte.** Le modèle de l'association a des ailettes vrillées (`cant_angle`), donc un
roulis entretenu p. Avec p ≠ 0, l'écoulement perd son plan de symétrie : effet Magnus, couplages
tangage-lacet. Deux options :

- garder des tables statiques (p = 0) et traiter p par des **dérivées dynamiques** (Clp, Cmq),
  ce que fait RocketPy ;
- ou mettre p̂ = pD/2V dans le domaine, et le repliement devient moins favorable, car une
  rotation de roulis n'est plus une symétrie *miroir*.

Il faut regarder les p̂ réels du lot avant de choisir. `w1, w2, w3` sont déjà lus par
`cfd-trajcast` (attention, ils sont en axes corps RocketPy, avec `w3` = roulis).

**Le Monte-Carlo existe dans RocketPy.** Les classes `Stochastic*` (`StochasticEnvironment`,
`StochasticRocket`, `StochasticSolidMotor`…) dispersent les entrées. Le vent est l'entrée qui
fait le domaine. Il faut donc des profils de vent réalistes (réanalyses, ou au moins
plusieurs profils dispersés en force et en direction), et non une atmosphère standard sans
vent. Un lot de 200 à 500 tirs suffit à faire converger le domaine (§4.2), loin des milliers
qu'exige une statistique d'impact.

**La boucle du §3.6 est naturelle.** L'aéro v0 est le Barrowman interne de RocketPy, l'aéro v1
est la base CFD, réinjectée dans RocketPy (`power_off_drag` en fonction du Mach, ou
`GenericSurface` pour des coefficients complets selon la version). Vérifier ensuite que le lot
v1 reste couvert.

---

## 6. Architecture proposée pour `cfd-doe` partie 3

Commande :

```bash
cfd-doe vol VOL.yaml [-v] [--figures DIR] [--sortie DIR]
```

Le fichier `VOL.yaml` ressemble à celui-ci :

```yaml
etude: ETUDE_FUSEE.yaml          # la partie 1 : géométrie, symétries, repère
lot:
  source: rocketpy               # ou csv
  script: vol_monte_carlo.py     # renvoie une liste de Flight
  fonction: simuler_lot
  jusqu_a: Extracteur            # événement de fin de domaine utile
grille:                          # la grille de la future table
  mach: [0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.5, 2.0]
  alphat: {pas: 2.5}
  phia: {pas: 15}
poids: impulsion                 # temps | impulsion | uniforme
niveaux:                         # fidélité par part du poids
  fin: 0.99
  grossier: 0.999                # le reste : semi-empirique
marge:
  alphat: 1                      # cellules
  mach: 1
validation:
  tirs_tenus_a_l_ecart: 0.25     # couverture mesurée sur 25 % des tirs
```

Couches, en suivant la règle du paquet (`tests/test_architecture.py`) :

| Module | Rôle | Reprend |
|:---|:---|:---|
| `data/lot.py` | lire un lot (CSV ou `Flight` RocketPy) → tableaux (t, M, h, α, β, p, q, r, tir, phase) | conventions de `cfd-trajcast/data/rocketpy_.py` et `core/reperes_locaux.angles_aero` |
| `core/occupation.py` | NumPy pur : indices de cellule, sommets, dilatation par axe, poids, HDR | nouveau |
| `engine/domaine_vol.py` | repliement de chaque point (`Contexte.replier`) → occupation → masque de nœuds par niveau | `engine/reduction.py`, `engine/remplissage.py` |
| `engine/couverture.py` | rejeu, tirs tenus à l'écart, liste nommée des points hors domaine | idée et sorties de `cfd-traj/engine/coverage.py` |
| `report/vol.py`, `report/figures_vol.py` | Rich FR ; figures : nuage replié sur la grille, cellules par niveau, couverture vs nombre de tirs | `report/figures_domaine.py` |

Intégration à la partie 2 : un plan de `REMPLISSAGE.yaml` reçoit une clé `masque: SORTIE/masque.csv`.
Les plans à grille filtrent leurs nœuds par le masque (comme ils filtrent déjà par
sous-domaine). Les plans tirés tirent dans les cellules masquées, pondérées. Le krigeage restreint
ses candidats au masque. La reconstruction laisse NaN hors masque, ou y met le niveau inférieur.

Deux points d'attention :

- **Replier avant de compter.** Un point (α = −5°, φa = 180°) d'une fusée cruciforme est le même
  calcul que (α = 5°, φa = 0°). Compter les cellules sans replier, c'est payer huit fois le
  même tube.
- **Le Mach reste par tranches** (`02_REMPLISSAGE.md` §2.1). L'occupation se calcule par niveau
  de Mach, et la table finale reste « une table par Mach », masquée.

Jalons proposés, chacun clos par un contrôle qualitatif comme dans `cfd-trajcast` :

1. **V1** : lecture d'un lot CSV aux colonnes de `cfd-traj` + occupation + couverture, sans
   repliement. Valide les chiffres de §4 dans le paquet.
2. **V2** : repliement par la partie 1, masque exporté, `remplir --masque`.
3. **V3** : lecture RocketPy (un `Flight` puis une liste), vent, événements, poids q̄·dt.
4. **V4** : niveaux de fidélité et boucle de point fixe (couverture d'un lot v1 par le domaine v0).
5. **V5** (optionnel) : sensibilités par différences finies sur la grandeur d'intérêt.

---

## 7. Décisions à prendre

1. **Que faire de `cfd-traj` ?** L'absorber dans `cfd-doe` (une seule théorie des symétries,
   celle de la partie 1, plus rigoureuse) ou le garder et en faire un fournisseur d'entrée.
   Recommandation : **absorber les idées, pas le code**. Les deux paquets ont des conventions
   de symétrie différentes (groupes de Schoenflies sur φ seul contre strates avec braquages), et
   en garder deux garantit qu'elles divergeront.
2. **Dépendre de `cfd-trajcast` ?** Non : il tire PyVista, imageio et les autres dépendances
   vidéo. Recopier la lecture RocketPy (≈ 150 lignes, conventions testées) et le calcul de α, β,
   en citant la source, et garder un test croisé qui compare les deux sur le même `Flight`.
3. **Quelle grandeur pondère ?** q̄·dt par défaut pour une fusée passive. Pour un engin piloté,
   discuter avec qui exploite la base : précision de l'impact, stabilité, charges.
4. **Garder les braquages vus par la trajectoire, ou une plage mécanique ?** Sans objet pour
   la fusée de l'association. Pour un engin piloté : bande de trim + marge transverse déclarée,
   et la boucle §3.6 pour lever la circularité.
5. **Reynolds dans le domaine ?** Pour une fusée qui monte à quelques kilomètres, Re varie
   d'un facteur 2 à 3 à Mach donné. Un facteur discret (2 niveaux) suffit en général, comme le
   fait `cfd-traj`.

---

## 8. Sources

- Ghoreyshi, Badcock, Da Ronch *et al.*, « Framework for establishing the limits of tabular
  aerodynamic models for flight dynamics analysis », *J. Aircraft* 48(1), 2011 — tables CFD
  rejouées contre des manœuvres instationnaires
  ([Southampton](https://eprints.soton.ac.uk/353670/), [QUB](https://pure.qub.ac.uk/en/publications/framework-for-establishing-limits-of-tabular-aerodynamic-models-f/)) ;
  suite par McCracken *et al.* ([eprints 356047](https://eprints.soton.ac.uk/356047)).
- Plan d'expériences adaptatif sur l'enveloppe de vol (Mach, α)
  ([Southampton 400948](https://eprints.soton.ac.uk/400948/)).
- Bases aérodynamiques probabilistes multi-fidélité et échantillonnage guidé par la sensibilité
  adjointe de la trajectoire, facteur 3 à 4 en précision à budget égal (thèse de Stanford,
  [purl pj715dp0071](https://purl.stanford.edu/pj715dp0071)).
- Raffinement de substitut axé sur la grandeur d'intérêt, trajectoires hypersoniques
  ([arXiv 2509.04651](https://arxiv.org/html/2509.04651v2)) ; sensibilités hyper-différentielles
  pour choisir où échantillonner (Hart *et al.*, Sandia,
  [arXiv 2202.03312](https://ar5iv.labs.arxiv.org/html/2202.03312)).
- Base aéro Orion : un vol nominal ne parcourt qu'un couloir étroit de la base, les dispersions
  imposent une couverture plus large, des dizaines de milliers de calculs CFD
  ([NTRS 20110013645](https://ntrs.nasa.gov/api/citations/20110013645/downloads/20110013645.pdf)).
- Base CFD automatisée Cart3D/Overflow, points Navier-Stokes au Reynolds de vol le long d'une
  trajectoire (Chaderjian, Rogers, Aftosmis, Pandya,
  [NTRS 20030066152](https://ntrs.nasa.gov/api/citations/20030066152/downloads/20030066152.pdf)).
- Régions de plus haute densité et ensembles de niveau d'un estimateur à noyau : l'ensemble de
  volume minimal à probabilité donnée (Doss & Weng, [NSF PAR](https://par.nsf.gov/servlets/purl/10094665)) ;
  garanties à taille finie par prédiction conforme (Lei *et al.*, [arXiv 1111.1418](https://arxiv.org/pdf/1111.1418.pdf)).
- RocketPy, analyses Monte-Carlo et classes `Stochastic*`
  ([documentation](https://rocketpyalpha.readthedocs.io/en/latest/notebooks/dispersion_analysis/dispersion_analysis.html),
  [SciPy Proceedings](https://proceedings.scipy.org/articles/majora-212e5952-020)).
- Dans ce dépôt : `tools/cfd-traj/00_DOC/01_METHODE.md` et `04_SYMETRIES.md` ;
  `tools/cfd-trajcast/src/cfd_trajcast/data/rocketpy_.py` et `core/reperes_locaux.py`.
