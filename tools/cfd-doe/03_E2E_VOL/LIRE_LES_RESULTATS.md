# Lire les résultats de la chaîne E2E

Ce document accompagne `executer_e2e.py`. Il explique, sortie par sortie, **ce qui est tracé**,
**comment le lire** et **quoi en conclure**, avec les signaux qui doivent alerter. Les valeurs
citées entre parenthèses sont celles du lot de démonstration (24 tirs en 3 scénarios) ; les
vôtres seront différentes, la lecture reste la même.

Le lot est lu et analysé une fois (étapes 1 et 2). Les étapes 3 à 5 sont ensuite jouées pour
**deux engins** sur le même lot, chacun dans `SORTIE/<CAS>/` :

| cas | engin | repère | groupe de symétrie |
|---|---|---|---|
| `CAS_POLAIRE` | fusée cruciforme, 4 ailettes identiques | polaire (αt, φa) | ordre 8 |
| `CAS_CARTESIEN` | un seul plan de symétrie, **vertical** (miroir gauche-droite, comme un avion) | cartésien (α, β) | ordre 2 |

La comparaison des deux montre ce que valent les symétries : à lot identique, le cas cartésien
garde plus de nœuds, puisqu'un seul miroir ne replie que β, δn et δl.

La question de fond est toujours la même : **quels points de vol la table aérodynamique doit-elle
contenir pour que le simulateur ne sorte jamais de sa table — et à quel coût CFD ?**

---

## 0. Vocabulaire

| terme | sens |
|---|---|
| **scénario** | un fichier CSV : une famille de tirs (une mission, une plage de conditions de lancement…) |
| **tir** | une trajectoire. Dans un fichier, les tirs sont mis bout à bout ; un nouveau tir commence là où le temps recule |
| **instant** | une ligne d'un tir : (Mach, altitude, α, β, φa, δl, δm, δn, …) à un temps t |
| **dt** | le temps que « pèse » un instant : la moitié de l'intervalle avec chacun de ses voisins. La somme des dt d'un tir vaut sa durée |
| **q̄** | pression dynamique ½·γ·p(h)·M², calculée avec l'atmosphère standard depuis l'altitude |
| **impulsion q̄·dt** | le poids d'un instant dans la trajectoire. Une erreur ΔC sur un coefficient produit une force ΔC·q̄·S, et son effet sur la trajectoire s'accumule comme ∫ ΔC·q̄·dt. Un instant à faible q̄ pèse peu, même s'il dure longtemps |
| **αt, φa** | incidence totale et roulis aérodynamique : le repère polaire, naturel pour un engin cruciforme |
| **grille** | les niveaux de la future table (Mach, αt, φa, δmB, δnB, δl) |
| **cellule** | un pavé de la grille entre deux niveaux consécutifs de chaque axe. Le simulateur **interpole** dans la cellule qui contient l'instant, à partir de ses sommets |
| **nœud** | un point de la grille = un calcul CFD (multiplié par les niveaux des paramètres croisés) |
| **paramètre croisé** | une variable qui ne vient pas de la trajectoire (ici **NPR**) : on n'en connaît que les bornes, et chaque nœud est calculé à **chacun** de ses niveaux (voir ci-dessous) |
| **replier** | ramener un point sur son représentant par les symétries de l'engin (partie 1) : un seul calcul sert à tous les points symétriques |
| **masque** | l'ensemble des nœuds, repliés, à calculer. C'est ce que la partie 2 lit |
| **couvert** | un instant est couvert si **tous** les sommets de sa cellule sont dans le domaine : le simulateur l'interpole sans extrapoler |
| **tirs non vus** | des tirs retirés du lot avant de construire le domaine, puis rejoués dessus. C'est la seule mesure honnête de ce que deviendra un tir futur |

### NPR : un paramètre qu'on ne lit pas dans les trajectoires

Les CSV ne contiennent **pas** de colonne NPR. On ne connaît que son intervalle, déclaré dans
`VOL.yaml` :

```yaml
parametres:
  NPR: {de: 1, a: 9, n: 5}     # 5 niveaux réguliers : 1, 3, 5, 7, 9
```

**Hypothèse** : à chaque point de vol, toute valeur de NPR entre le minimum et le maximum est
également possible (loi uniforme). Rien ne permet donc de retirer un niveau à un point de vol :
chaque nœud du masque est calculé à **chacun** des niveaux, et chaque niveau pèse autant dans
les poids. Concrètement, tous les comptes de nœuds sont multipliés par 5, et la couverture,
les marges et les scénarios ne dépendent pas de NPR.

Si un jour la trajectoire fournit NPR (ou une loi plus fine), il redevient un axe lu dans le
lot (`autres: {NPR: axe}` dans `LOT.yaml`) et le domaine se resserre sur les NPR réellement
rencontrés.

---

## 1. `01_LECTURE` — le lot a-t-il été lu comme vous le pensez ?

`console.txt` : nombre de fichiers, de scénarios et de tirs, plages de chaque grandeur,
événements, constats. **À vérifier avant toute autre lecture :**

- **Le nombre de tirs par scénario** est-il celui attendu ? Un tir de trop ou de moins veut dire
  que le temps ne repart pas à zéro entre deux tirs, ou recule à l'intérieur d'un tir (deux tirs
  fusionnés, ou un tir coupé en deux). Le découpage se fait sur un **recul** du temps : un tir
  qui commence au temps où le précédent s'arrête n'est pas détecté.
- **Les plages** : un Mach de 400, une altitude en km lue comme des mètres ou des angles en
  radians lus comme des degrés se voient ici. Les unités se règlent dans `LOT.yaml`
  (`unites:`).
- **Le contrôle de φa** : l'écart entre la colonne lue et φa recalculé depuis (α, β). Un écart
  de l'ordre du degré ou plus signale une autre convention de signe ou d'origine. φa n'est
  contrôlé que là où αt > 0,5°, car il n'y est pas défini.
- **Les instants retirés** (valeur manquante) sont comptés : quelques-uns ne gênent pas,
  beaucoup trahissent une colonne mal nommée.

`lot.csv` est le lot tel que la chaîne l'a compris, à plat : relisez-le en cas de doute.

---

## 2. `02_ANALYSE` — à quoi ressemblent les trajectoires ?

Cette étape ne décide rien : elle décrit le lot, pour que les choix de l'étape 3 (grille, poids,
marge) soient faits en connaissance de cause.

### `01_historiques` — l'évolution dans le temps

Chaque tir en gris, la médiane en noir, la bande 5–95 % en bleu, les événements en pointillés.

- **Bande étroite** : les tirs se ressemblent, et le domaine sera mince. **Bande large** : la
  dispersion pèse, et le domaine sera plus gros.
- La médiane et la bande s'arrêtent quand le tir le plus court se termine. Au-delà, il ne reste
  que les tirs longs, et une statistique n'aurait plus de sens.
- **À repérer** : les pics brefs (ici, αt et braquages dans la première seconde, au départ du
  rail), qui créeront à eux seuls des cellules isolées ; et les paliers, comme αt plafonné à
  12°, qui trahissent une butée du pilote ou une saturation des gouvernes.

### `02_mach_altitude` — l'enveloppe de vol

Les trajectoires en gris fin dans le plan Mach–altitude, sur un **fond en quatre classes
d'impulsion**, et des **iso-q̄** en tirets (en kPa).

**Le critère du fond.** Le plan est découpé en cellules (40 × 40). Chaque cellule reçoit
l'impulsion q̄·dt de tous les instants qui y tombent, puis les cellules sont **classées de la
plus lourde à la plus légère** et cumulées :

| couleur | contenu |
|---|---|
| bleu foncé | le plus petit ensemble de cellules qui porte **50 %** de l'impulsion totale du lot |
| bleu moyen | les cellules suivantes, jusqu'à **90 %** |
| bleu clair | jusqu'à **99 %** |
| gris très clair | le **dernier 1 %** |

Ce n'est donc **pas** une échelle de q̄ : c'est un classement **relatif au lot**. Les deux
questions de la lecture ont leur réponse :

- *Sur quel critère ?* Sur la part de l'impulsion cumulée, la grandeur qui dit combien une
  erreur de coefficient à cet endroit déplace la trajectoire (∫ ΔC·q̄·dt). Une cellule peut
  avoir un q̄ fort et peser peu (le lot ne fait qu'y passer), ou un q̄ modéré et peser lourd (il
  y reste longtemps).
- *Et si q̄ est fort partout ?* Le classement reste lisible : il y a toujours une moitié de
  l'impulsion concentrée quelque part. Pour savoir si ce « peu important » est **absolument**
  faible, lisez les **iso-q̄** : une zone claire traversée par l'iso 50 kPa n'est pas
  négligeable dans l'absolu, elle l'est seulement face au reste du lot.

Ce sont les mêmes seuils que les niveaux de fidélité de l'étape 3 (« fin » = 99 % de
l'impulsion) : le bleu de cette figure annonce donc où sera le niveau fin. C'est la figure à
mettre en tête d'un livrable pour situer le domaine de vol.

### `03_incidence_mach` — où sont les fortes incidences ?

αt contre Mach, un panneau par phase, sur le même fond de classes d'impulsion (calculé sur
tout le lot, pour que les couleurs se comparent d'un panneau à l'autre ; le titre de chaque
panneau donne sa part du temps et de l'impulsion). **Le constat typique** : les grands αt
tombent dans le gris (dernier 1 % de l'impulsion : départ lent, ou très haute altitude) ; là où
l'impulsion se concentre, l'incidence reste petite. Pour une table, cela veut dire que la précision est nécessaire aux petits angles et
qu'un maillage grossier peut suffire aux grands.

### `04_plan_alpha_beta` — le plan (α, β)

Forme du nuage : une ligne (β ≈ 0 : vol plan), une croix (pilotage séparé en tangage et en
lacet), un disque (roulis libre). Un nuage symétrique annonce que le repliement par les
symétries (étape 3) divisera beaucoup ; un nuage d'un seul côté, qu'il divisera moins.

### `05_trim` — les braquages sont-ils liés à l'incidence ?

δm contre α et δn contre β, avec la droite des moindres carrés, et dans le rapport la pente, le
résidu et R². **R² proche de 1** (ici 0,998) : l'engin vole trimé et les braquages ne sont pas
indépendants des angles. Le domaine visité est alors une **diagonale** du pavé (α, δm), et c'est
précisément ce que la description par cellules exploite et que la description par pavés gaspille.
Un **résidu maximal grand** devant le résidu rms (ici 17° contre 0,3°) désigne quelques instants
hors trim, en général les transitoires.

### `06_temps_impulsion` — temps contre impulsion, par tranche d'αt

Pour chaque tranche d'incidence, la part du temps (bleu) et la part de l'impulsion q̄·dt
(orange), sur une échelle logarithmique. **C'est la figure qui justifie la pondération.** Ici,
le vol passe 25 % de son temps au-delà de 10° d'incidence, mais cela ne représente que 0,5 % de
l'impulsion. Une table moins précise à grand αt dégrade donc très peu la trajectoire. Quand
l'orange est très en dessous du bleu dans les hautes tranches, la pondération `impulsion` est
la bonne.

### `07_acp` — la dimension du lot

La part de variance expliquée par chaque composante principale, calculée sur les grandeurs du
domaine pondérées par le temps. Si **2 ou 3 composantes** portent 95 % de la variance, le lot
est un tube dans l'espace des variables : les cellules visitées seront très peu nombreuses.
Avec 5 composantes ou plus (c'est le cas ici, car δl oscille indépendamment du reste), le lot
est plus épais et le domaine plus gros. **Ce n'est pas une anomalie** : cela dit seulement
quelles variables ajoutent de la dispersion.

### `08_scenarios` — les scénarios côte à côte

L'enveloppe Mach–altitude (un trait par tir) et αt(Mach), une couleur par scénario ; la légende
donne la part d'impulsion de chacun. Deux scénarios **superposés** demandent le même domaine,
alors que des scénarios **disjoints** en demandent chacun un morceau. La figure `07_scenarios`
de l'étape 3 chiffre cet écart.

---

## 3. `<CAS>/03_DOMAINE_VOL` — le domaine à calculer

Les valeurs citées ici sont celles de `CAS_POLAIRE` ; `CAS_CARTESIEN` se lit de la même façon.
`console.txt` en est le résumé, et `revue.xlsx` la version à faire relire (une feuille par
tableau). Les CSV portent les mêmes chiffres.

### En-tête du rapport

- **étude / symétries** : le groupe de symétrie de la partie 1 (ici d'ordre 8 : cruciforme en
  polaire) et le fait que chaque instant est **replié** avant d'être compté.
- **plages tirées du lot** : les bornes de la partie 1 sont celles du lot, arrondies au pas de
  la grille. Si elles vous surprennent, revenez à l'étape 1.
- **notes sur les sommets** :
  - *sans image dans les sous-domaines* : des sommets de cellules au bord, hors des plages, qui
    sont abandonnés. Il n'y en a que quelques dizaines, ce qui est normal ;
  - *repliés entre les niveaux* : sur l'axe αt = 0, φa n'est qu'une convention. Un sommet replié
    y tombe entre deux nœuds, et ce sont ces deux nœuds qui sont calculés à sa place.

### Tableau « Nœuds à calculer » et figure `01_noeuds`

La même question, combien de calculs, posée avec des descriptions du domaine de plus en plus
fines. L'échelle est logarithmique : **chaque graduation est un facteur 10**.

| ligne | ce qu'elle compte | ce qu'elle apprend |
|---|---|---|
| pavé cartésien, sans symétrie | α, β, δm, δn, δl sur toutes les plages du lot, au pas de la grille, × Mach × NPR | le factoriel « naïf » qu'on lancerait sans rien savoir : **le point de départ de la cascade** (§6) |
| pavé global | toute la grille de travail | la référence des pourcentages (100 %). En polaire elle est plus petite que le pavé cartésien (φa sur un secteur seulement) ; en cartésien les deux sont égales |
| sous-domaines de la partie 1 | le pavé réduit par les symétries | le gain des symétries seules (÷ 2 ici, et non ÷ 8 : une grande partie des nœuds se trouve sur des plans de symétrie, qu'il faut calculer) |
| pavés par bande de Mach | un pavé englobant par bande | ce que donnerait une approche classique « plages par Mach » |
| cellules visitées | les sommets des cellules où le lot passe | le cœur de la méthode : **0,2 %** du pavé |
| + marge | ces cellules élargies d'une cellule sur certains axes | la sécurité pour les tirs futurs |
| 99 %, 99,9 % du poids | les cellules qui portent cette part de l'impulsion | ce qu'on économiserait en acceptant de ne pas couvrir les instants qui pèsent le moins |
| niveau « fin », « grossier » | les niveaux de fidélité déclarés | voir plus bas |
| masque | les sommets **repliés** et dédoublonnés | **ce que la partie 2 calculera** |

Le masque compte moins de nœuds que « cellules + marge » : un sommet et son symétrique ne font
qu'un calcul, et les sommets sur l'axe ou hors des plages sont traités à part (voir les notes).
Toutes les lignes incluent les 5 niveaux de NPR croisés.

**Conclusion à en tirer** : l'écart entre « pavés par bande » et « masque » (ici × 37) est
l'économie que la trajectoire apporte. Si cet écart est faible, le lot remplit presque tout le
pavé, et la description par cellules n'apporte rien de plus que des plages bien choisies.

### `03_occupation` — où le lot passe-t-il ?

Une vignette par cellule de Mach (les plus lourdes d'abord, avec leur part d'impulsion dans le
titre), dans le plan (αt, φa). Chaque cellule visitée est teintée par sa part d'impulsion, en
échelle log et projetée sur les autres axes. Les points gris sont les instants repliés, les
points vermillon les nœuds du domaine.

- φa ne va que de 0 à 45° : c'est le **secteur** du cruciforme, où tout est replié. Les autres
  secteurs s'en déduisent par symétrie et ne sont pas calculés.
- Les cellules **foncées** portent l'impulsion : c'est là que la table doit être juste
  (ici, Mach 3–4, αt < 2,5°).
- Une cellule **claire et isolée** est un passage bref (souvent un transitoire). Elle coûte
  autant de nœuds qu'une cellule foncée pour très peu d'impulsion : c'est elle que les niveaux
  HDR permettent d'écarter.
- Si les nœuds vermillon forment de **longues rangées vides de points gris**, la marge est large
  sur cet axe ; voyez `04_marges` avant de la réduire.

### Couverture de tirs non vus et figure `02_couverture`

On retire une partie des tirs (ici 6 sur 24), on construit le domaine sur les autres, puis on
rejoue les tirs retirés. L'expérience est refaite pour plusieurs effectifs et plusieurs tirages.

- **À gauche** : la part des instants (et du temps, et de l'impulsion) des tirs non vus que le
  domaine couvre. La bande montre le **pire tirage**.
- **À droite** : le nombre de nœuds du domaine appris, et en pointillé celui du lot entier.

**Comment conclure :**

- **La courbe monte encore** au dernier effectif (c'est le cas ici : +1,3 point de 13 à 18
  tirs) : le lot est **trop petit** pour fixer le domaine. Un tir futur a de bonnes chances de
  sortir de la table. Il faut ajouter des tirs (dispersions, scénarios) ou élargir la marge.
- **La courbe est plate** : le lot a « tout vu ». Ajouter des tirs de la même famille ne change
  plus le domaine.
- **Couverture d'impulsion > couverture d'instants** : les instants manqués pèsent peu (bas q̄),
  ce qui est bon signe. L'inverse est un **signal d'alarme** : les tirs futurs sortiraient de la
  table là où l'aérodynamique compte.
- Les nœuds à droite qui montent encore vers la ligne pointillée disent la même chose que la
  courbe de gauche : chaque nouveau tir ajoute encore du domaine.

### Tableau et figure `07_scenarios` — un scénario nouveau sortira-t-il de la table ?

Chaque scénario est tenu à l'écart **en entier**, puis rejoué sur le domaine appris sur tous les
autres. Le test est plus sévère que la couverture de tirs non vus, car un scénario n'est pas un
tirage au hasard : c'est une famille de conditions que les autres n'ont peut-être pas
rencontrées.

- **À gauche** : la part de ses instants (bleu) et de son impulsion (orange) que le domaine des
  autres couvre.
- **À droite** : les **nœuds en propre**, ceux que lui seul demande (le domaine du lot entier,
  moins celui appris sans lui).

**Comment conclure :**

- Un scénario **bien couvert et sans nœuds en propre** est redondant avec les autres. Il ne coûte
  rien et n'apporte rien au domaine.
- Un scénario **mal couvert avec beaucoup de nœuds en propre** élargit le domaine à lui seul
  (ici `S1_APOGEE_BASSE` : 19 190 nœuds en propre). C'est sur sa famille de conditions qu'un
  scénario futur risque le plus de sortir de la table.
- **L'impulsion couverte compte plus que les instants** : `S3_APOGEE_HAUTE` n'a que 93,6 % de
  ses instants couverts mais 96,7 % de son impulsion, car ses instants manqués sont au départ, à
  faible q̄. À l'inverse, `S1_APOGEE_BASSE` perd plus d'impulsion (94,6 %) que d'instants.
- **Pour une mission nouvelle**, demandez-vous de quel scénario elle se rapproche : sa
  couverture dans ce tableau donne un ordre de grandeur de ce qu'elle trouvera dans la table.

### Tableau « Choix de la marge » et figure `04_marges`

Plusieurs marges candidates (aucune, celle déclarée, la même avec les diagonales, le double),
toutes évaluées **sur les mêmes tirages** de tirs non vus. En abscisse, le coût en nœuds (log) ;
en ordonnée, la couverture moyenne, avec un trait qui descend jusqu'au pire tirage.

- **On cherche le coude** : la marge au-delà de laquelle doubler les nœuds n'apporte presque
  plus de couverture. Ici, passer d'« aucune » à « ±1 » double les nœuds et gagne 1,3 point ;
  passer à « ±2 » coûte encore +40 % pour 0,2 point.
- Si **aucune marge** ne fait monter la couverture, les instants manqués ne sont pas au bord des
  cellules visitées mais dans des régions que le lot n'a jamais vues. Il faut alors plus de tirs,
  pas plus de marge.
- Les chiffres de ce tableau et ceux de la couverture diffèrent légèrement : ce ne sont pas les
  mêmes tirages.

### `05_hors_domaine` — qui est manqué, et où ?

Le nuage αt(Mach) du lot en gris. En noir, les instants **du lot** que le domaine ne couvre pas :
il ne doit y en avoir **aucun**, et le rapport le confirme par « tout instant du lot est
interpolé sans extrapolation ». En vermillon, les instants de tirs non vus que le domaine appris
sans eux manque. `hors_domaine.csv` les nomme un par un (tir, instant, valeurs, cause).

- Des manqués **à bas Mach et grand αt** (au départ) : ils sont attendus, car ce sont des
  transitoires de faible q̄, propres à chaque tir.
- Des manqués **au cœur du vol** (Mach élevé, petit αt) : il y a un **trou** dans le domaine, là
  où l'aérodynamique compte. Il faut plus de tirs ou une marge sur l'axe concerné.
- Un seul instant vermillon isolé en plein nuage gris : le tir non vu est passé par une cellule
  voisine que personne d'autre n'a visitée. C'est le cas typique qu'une marge corrige.

### `06_masque` — les niveaux de fidélité

Les nœuds du masque projetés sur (Mach, αt), dont la taille dit combien de nœuds se cachent
derrière la projection (autres angles, braquages, NPR). La couleur donne le niveau de fidélité.

- **« fin »** (99 % de l'impulsion + marge) : les nœuds à calculer avec le maillage le plus fin,
  car ils portent presque toute la trajectoire.
- **« grossier »** (tout le reste du lot) : le niveau fin, plus les régions de faible poids (ici
  les grands αt à bas Mach). Un maillage plus léger y suffit.
- **Lecture attendue** : le niveau fin couvre le cœur de l'impulsion (Mach 2–4,7, petits αt), et
  le grossier n'ajoute que les bords. Si le grossier ajoute beaucoup au cœur, le seuil du niveau
  fin est trop bas.

### Tableau « Coût du masque en équivalents configuration complète »

Un nœud fixé par une symétrie se calcule sur une **partie** du maillage : un demi-maillage s'il
est sur un plan de symétrie, un secteur 1/4 ou 1/8 sur l'axe. Un nœud compte 1 s'il demande la
configuration complète, ½ pour un demi, 1/k pour un secteur. La colonne **équivalents** est donc
le coût CFD réel en unités de « calcul complet ».

Ici, le gain est faible (72 674 équivalents pour 74 150 nœuds), car δl ≠ 0 brise presque toutes
les symétries. Pour un engin non braqué en roulis, le gain serait bien plus fort.

### Cellules les plus lourdes (en mode `-v`)

Les dix cellules qui portent le plus d'impulsion. C'est **là que la table doit être la plus
juste**, et là qu'il faut concentrer la validation CFD (convergence en maillage, comparaison à
l'essai).

### Verdict (bas du rapport)

- « *tout instant du lot est interpolé sans extrapolation* » : **condition nécessaire**. Si elle
  n'est pas remplie, le rapport nomme les instants fautifs.
- « *la couverture monte encore …* » : voir `02_couverture`.

---

## 4. `<CAS>/04_PARTIE1` — les sous-domaines de l'étude

La partie 1 rejouée sur les plages tirées du lot (`ETUDE_LOT.yaml`). Les deux figures montrent
quelle part de l'espace (α, β) et des braquages est **calculée** (en bleu) et quelle part est
**déduite par symétrie** (hachurée en gris), avec les plans de symétrie en tirets.

Elle sert à **situer** le domaine de vol : le masque est inclus dans les sous-domaines calculés.
`console.txt` (en mode `-v`) déroule la démarche : trajectoire → repère → groupe → arbre de
découpage → sous-domaines.

---

## 5. `<CAS>/05_PARTIE2` — toutes les méthodes de remplissage dans le masque

Calculer tout le masque (74 150 nœuds en polaire, 32 610 rien que pour le niveau fin) n'est
pas un plan réaliste. La partie 2 **remplit** donc le masque avec chacune des méthodes de
cfd-doe, toutes déclarées dans `VOL.yaml` (`plans:`), et les compare. Chaque méthode ne place
ses points **que dans le masque** :

- les plans structurés (étoile, décomposition, composite, Box-Behnken, grille creuse) sont
  construits, à chaque Mach, dans la boîte des nœuds du masque à ce Mach ; un point qui n'y
  tombe pas sur un nœud admis est ramené au nœud du masque le plus proche (« *n point(s)
  ramené(s)* » dans les avertissements) ;
- les plans tirés (LHS, Halton, Sobol) tirent dans les cellules du masque ;
- le krigeage, l'adaptatif et le multi-fidélité choisissent leurs points parmi des candidats
  tirés, eux aussi, dans les cellules du masque.

Les points tirés ne tombent donc **pas** sur les nœuds de la grille : un métamodèle n'en a pas
besoin, il prédit ensuite la table nœud par nœud. NPR y est tiré **continûment** entre ses
bornes (`NPR = 1,04`, `2,71`…), ce qui est exactement l'hypothèse uniforme ; les plans
factoriels et structurés, eux, restent sur ses niveaux.

### Tableau « Comparaison des plans » (`plans.csv`, figure `comparaison_plans`)

Une ligne par plan :

| colonne | sens |
|---|---|
| calcul | les calculs qui construisent la table |
| contrôle | calculs d'une décomposition où plusieurs effets sont actifs à la fois : on y compare le calcul à la somme reconstruite, donc on **mesure** l'erreur d'additivité |
| test | calculs mis de côté pour mesurer l'erreur d'un métamodèle (optimiste : ils évitent les bords) |
| précision | **exacte** (chaque nœud est un calcul), **si additive** (exacte tant que les effets s'ajoutent, vérifié aux contrôles), **approchée** (prédiction d'un métamodèle, vérifiée aux tests) |
| par Mach | le nombre de calculs au Mach le moins et le plus chargé |
| avertissements | ce qui fragilise le plan : points ramenés, polynôme sous-déterminé à certains Mach, sous-domaines non échantillonnés… |

**Comment choisir.** Le factoriel du masque est la seule méthode sans hypothèse : c'est la
référence, pas une option. Ensuite :

- **étoile / décomposition d'ordre 1** : les moins chères, mais elles supposent que les effets
  (angles, braquages) s'ajoutent. À garder si les contrôles d'ordre 1 le confirment ;
- **composite, Box-Behnken** : un polynôme de degré 2 par Mach. À écarter quand l'avertissement
  dit que beaucoup de points ont été ramenés ou que le polynôme est sous-déterminé : le masque
  est trop étroit pour leur forme ;
- **grille creuse** : un bon compromis quand les interactions sont d'ordre faible ;
- **LHS, Halton, Sobol** : métamodèle sur des points bien répartis, sans hypothèse de forme ;
- **krigeage** (retenu ici) : place chaque point là où la variance est la plus grande, compte
  tenu de **toutes les images par symétrie** des points déjà placés ; il couvre le masque avec
  le moins de calculs pour une précision donnée ;
- **adaptatif** : le premier lot seulement ; les suivants dépendent des résultats CFD ;
- **multi-fidélité** : beaucoup de calculs bon marché (basse fidélité) et quelques calculs
  fins (haute fidélité) ; la colonne BF/HF de `plans.csv` donne la répartition.

Le nombre de points des plans tirés suit une **règle du pouce** (`regle:` dans `VOL.yaml`,
points par dimension et par Mach) : il ne grandit pas avec le volume du masque, c'est à vous de
l'ajuster.

### Fichiers

- **`doe.csv`** (séparé par des tabulations) : le plan **retenu** (`retenu:` dans `VOL.yaml`),
  un calcul par ligne : identifiant, rôle (calcul / contrôle / test), sous-domaine, Mach, NPR,
  variables du repère de calcul et, en polaire, leur traduction dans le repère du code (alpha,
  beta, DM, DN). C'est le fichier à transmettre au lancement CFD.
- **`doe_<plan>.csv`** : chacun des autres plans, au même format, pour changer d'avis sans
  relancer la chaîne.
- `console.txt` : le tableau de comparaison et, en mode `-v`, la démarche de chaque plan.
- Figures : `plan_<nom>` (les points du plan dans chaque plan de projection ; le fond montre
  les sous-domaines de la partie 1, **pas le masque**, mais les points sont bien dans le
  masque), `comparaison_plans`, `comparaison_calculs`.

Après les calculs, la table se reconstruit à partir des résultats (`cfd-doe` :
`engine/reconstruction.py`), puis se complète par symétrie avec `01_EXEMPLE/completer_table.py`.
Les nœuds hors du masque restent vides, et c'est voulu : aucun instant du lot n'en a besoin.

---

## 6. `06_SYNTHESE` — la cascade, de 165 millions à quelques centaines de calculs

- **`SYNTHESE.md`** : les chiffres clés relus dans les CSV des étapes 2, 3 et 5, pour les deux
  cas, et la liste des figures avec une légende d'une ligne. C'est le point de départ d'un
  livrable : chaque chiffre renvoie à la figure qui le montre.
- **`CASCADE.xlsx`** : le tableau prêt pour le rapport.
  - Feuille **Comparaison des cas** : une ligne par étape, et pour chaque cas les calculs et le
    facteur de réduction depuis le pavé global. C'est le tableau à coller dans le rapport.
  - Une feuille **Cascade <cas>** : pour chaque étape, l'**hypothèse** qui justifie la
    réduction, les calculs et leur répartition (calcul, contrôle, test), la variation par
    rapport à l'étape précédente, le facteur et la part du pavé global, la précision de la
    table et le coût en équivalents configuration complète. Puis, à part, les variantes de
    comparaison (pavés par bande, cœurs à 99 % et 99,9 % de l'impulsion).
  - Feuille **Notes** : les définitions et les fichiers d'où chaque chiffre est relu.
- **`FIGURES/cascade`** : la même cascade en barres, échelle logarithmique.

La cascade se lit de haut en bas :

| n° | étape | hypothèse |
|---|---|---|
| 1 | pavé global, factoriel complet | aucune |
| 2 | symétries de l'engin (partie 1) | les coefficients d'un point symétrique se déduisent par changement de signe |
| 3 | domaine de vol | seules les cellules où passe le lot sont utiles |
| 4 | marge | un tir futur peut sortir d'une cellule (la ligne **augmente**) |
| 5 | masque | sommets repliés par les symétries : le factoriel « tout calculer » du domaine de vol |
| 6 | niveau fin | le cœur du domaine, pour la haute fidélité |
| 7.x | chaque méthode de remplissage | celle de la méthode (colonne Hypothèse, et précision) |

Les étapes 1 à 6 sont **exactes** : aucune ne dégrade la table pour le lot. Seule l'étape 7
introduit une hypothèse sur la forme des coefficients ; c'est là que le choix se discute, et
que les contrôles et tests prendront leur sens une fois les calculs faits.

---

## 7. Arbre de décision

```
Le lot est-il bien lu ?  (01 : tirs par scénario, plages, φa)
 └─ non → corriger LOT.yaml (colonnes, unités)
Tout instant du lot est-il couvert ?  (verdict de l'étape 3)
 └─ non → regarder hors_domaine.csv (souvent : plages de la partie 1 trop étroites)
La couverture de tirs non vus est-elle plate ?  (02_couverture)
 ├─ non, et les manqués sont au cœur du vol → plus de tirs
 └─ non, et les manqués sont des transitoires à bas q̄ → accepter, ou marge sur αt
Un scénario a-t-il beaucoup de nœuds en propre ?  (07_scenarios)
 └─ oui → une mission proche de lui risque de sortir de la table : l'enrichir
La marge retenue est-elle au coude ?  (04_marges)
 └─ non → changer `marge:` dans VOL.yaml
Quelle méthode de remplissage ?  (05_PARTIE2/plans.csv, CASCADE.xlsx)
 ├─ effets additifs plausibles → étoile / décomposition, contrôles à vérifier après calcul
 ├─ avertissements « ramenés » ou « sous-déterminé » → écarter ce plan structuré
 └─ sinon → krigeage ou LHS ; ajuster `regle:` (points par dimension) dans VOL.yaml
Le coût est-il acceptable ?  (CASCADE.xlsx)
 ├─ trop cher → pas de grille plus grossier, niveau « fin » plus étroit, autre `retenu:`
 └─ oui → lancer <CAS>/05_PARTIE2/doe.csv
```

---

## 8. Ce que la chaîne ne dit pas

- **Elle ne dit rien de la précision de l'interpolation entre les nœuds** : un nœud tous les
  2,5° est un choix de grille, à justifier par ailleurs (convergence de la table, sensibilité
  du simulateur).
- **NPR est croisé, pas tiré de la trajectoire** : on n'en connaît que les bornes, et chaque
  point de vol est calculé à chacun des niveaux (hypothèse uniforme, §0). Si le NPR réel d'un
  point de vol était connu, restreindre ces niveaux serait une économie supplémentaire, que la
  chaîne ne fait pas.
- **Les métamodèles ne sont pas encore validés** : leur précision ne se mesure qu'aux points de
  contrôle et de test, **après** les calculs. La cascade compte des calculs, elle ne garantit
  pas la précision de la table reconstruite.
- **La couverture de tirs non vus suppose que les tirs futurs ressemblent au lot.** Une
  mission hors des scénarios fournis n'est garantie par rien. Le tableau par scénario donne
  seulement une idée de la sensibilité.
