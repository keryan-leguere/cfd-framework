# CARACTERISTIQUE_MODELE — carte d'identité aérodynamique

Ce dossier produit toutes les figures d'une **validation fonctionnelle** du modèle aéro. On y
lit si la fusée que décrit le modèle est stable, si elle s'équilibre, si elle manœuvre et ce
qu'elle permet comme performances.

**L'essentiel sur une feuille A3 recto verso, utilisation et fonctionnement :
[`DOC/CARTE_IDENTITE_A3.pdf`](DOC/CARTE_IDENTITE_A3.pdf).**

```bash
python caracteriser.py                     # tout, grilles complètes (~5 min) → SORTIE/
python caracteriser.py --rapide            # grilles clairsemées, braquages min, nul et max (~1 min)
python caracteriser.py --sections D F      # quelques sections
python caracteriser.py --vehicule autre.yaml --sortie /tmp/carte --jobs 4 --formats png
python caracteriser.py --modele /chemin/MODELE_AERO         # un autre modèle de ce paquet
python caracteriser.py --modele mon_modele.py:calcul_aero   # n'importe quelle fonction df → df
python caracteriser.py --comparer V2=/chemin/MODELE_AERO_V2   # ce modèle, et l'écart de l'autre à lui
python caracteriser.py --controler         # les conventions du modèle seulement
python caracteriser.py --site-seul --servir   # le site servi en local, le modèle derrière
python caracteriser.py --servir-seul       # sert la SORTIE déjà écrite, sans rien recalculer
python caracteriser.py --silencieux        # sans ce que le modèle écrit à l'écran (--verbose : avec)
python caracteriser.py --rapport RAPPORT.json   # le PDF d'un rapport composé dans un site ouvert comme fichier
```

**Le chemin le plus court vers un rapport**, surtout avec un modèle lent : `--site-seul --servir`, choisir (ou
créer) ses figures dans le site, « Ajouter au rapport », puis « Créer le PDF (figures cfd-plot) ». Les
figures de `SORTIE/` ne sont pas nécessaires.

Le module compilé de `PYTHON/` doit être construit au préalable (`bash PYTHON/construire.sh`).
Il faut aussi `cfd-plot`. `cfd-trajcast` est facultatif : sans lui, pas de silhouette.
`cfd-dispersion` est facultatif : sans lui, pas de section I.

## Ce que ce n'est pas

`VALIDATION/` vérifie le **code** : que le Fortran lit bien ses tables, interpole, sature et
applique les formules attendues. Ici, on regarde ce que le code **dit de la fusée**. Le
modèle est appelé **de l'extérieur**, par une seule fonction `calcul_aero(df) → df` à la forme
standard : celle de la surcouche (`PYTHON/2_SURCOUCHE/modele_aero.py`), ou la vôtre. Le dossier
n'importe rien de `VALIDATION/`, ne lit aucune sonde et ne passe aucun argument Fortran.

**Pour brancher un modèle qui ne suit pas ce paquet : [`INTERFACE.md`](INTERFACE.md)**, avec un exemple
complet dans `EXEMPLE_EXTERNE/`. Avant tout calcul, les conventions du modèle (axes, unités,
moments au CDG) sont vérifiées sur ses réponses ; une faute arrête le script et dit laquelle.

## Entrées

**Le modèle** : 19 colonnes en entrée (`Mach`, `Altitude_m`, `alpha_deg`… `xcdg`… `PP3`), 26 en
sortie : les 13 coefficients — 6 statiques (`CA CN CY Cl Cm Cn`), 5 amortissements
(`Clp CYr Cmq CNq Cnr`), 2 amortissements temporels (`Cmap Cnbp`) —, les 6 totaux, les efforts au
CDG et `iDomai`. Noms, unités et signes : `INTERFACE.md`. D'autres coefficients se déclarent par
`modele.coefficients_en_plus` et sont alors montrés comme les autres. La vitesse, la pression
dynamique (atmosphère standard, `Altitude_m` = altitude pression) et les axes aérodynamiques
(`Cx`, `Cz`, finesse) sont calculés ici.

Le modèle de l'exemple est **fictif** et incomplet : son Fortran n'a ni `CYr` ni `CNq`, que la
surcouche rend nuls. Tout ce qui suit est écrit pour un modèle complet. Une grandeur nulle ou
absente n'arrête rien : elle est nommée dans le bilan (« identiquement nul, sans figure »), et le
site la montre grisée.

**`vehicule.yaml`** : ce que le modèle aéro ne sait pas. Chaque section est **facultative**.
Si elle est absente ou incomplète, le script émet un avertissement, saute les figures qui en
dépendent et va au bout. Les avertissements sont repris dans `SORTIE/RESUME.txt`.

| Section | Contenu | Sans elle |
|:--|:--|:--|
| `modele` | `source`, `lref`, `sref`, `domaines`, `hors_domaine`, `verbose`… (INTERFACE.md) | le MODELE_AERO qui contient ce dossier |
| `trajectoire` | un type de cfd-doe (`3DOF_TANGAGE`, `6DOF`…) ou `{efforts: [A, N, m]}` : les figures à faire et les moments à annuler | 6DOF, tout est fait |
| `configurations` | états de masse : masse, CDG (mm, depuis le nez, FRD : `xg_mm` négatif), Ixx/Iyy/Izz, `ipropu`, `pp1` à `pp3` | pas de stabilité au CDG, d'équilibrage ni de dynamique |
| `gouvernes` | butées `dm`, `dn`, `dl` (°) | équilibre non borné, nz max limité par le seul domaine |
| `structure` | `nz_max` admissible (g) | pas d'iso-ligne structurale sur les cartes |
| `propulsion` | poussée (N), durée (s), Isp (s) | pas d'excès de poussée, de Δv ni de Breguet |
| `maquette` | CAO STEP/STL lue avec les conventions **cfd-trajcast** (`unite`, `axe_nez`, `axe_haut`, `longueur_imposee`) ; la pointe avant est posée en x = 0 | figures sans silhouette |
| `etude` | grilles et choix de tracé, voir ci-dessous | valeurs par défaut |
| `comparaison` | d'autres modèles à comparer à celui-ci, voir « Comparer plusieurs modèles » | rien de plus n'est calculé |
| `figures` | `courbes`, `cartes` : les palettes, voir « Couleurs » | les couleurs habituelles |

Une clé inconnue est signalée, jamais ignorée en silence.

### Un modèle bavard, un modèle lent

`modele: {verbose: non}` (ou `--silencieux`) : ce que le modèle écrit ne va plus à l'écran, mais dans
`SORTIE/MODELE.log`. C'est vrai des `print` de Python comme d'un Fortran, d'un C ou d'un exécutable qu'il
appelle. Si un appel échoue, la fin de ce qu'il a écrit est affichée avec l'erreur. `--verbose` remet tout à
l'écran pour une fois.

Chaque section affiche ce qui est fait, **le temps qui lui reste et celui de l'ensemble**. Le script répète
d'abord l'étude avec un modèle fictif, en quelques secondes, pour compter les points et les figures ; il
mesure ensuite la vitesse du vrai modèle. La première estimation est grossière (de l'ordre du double, sur
l'étude complète de l'exemple), puis elle se corrige à chaque section. Hors d'un terminal, une ligne est écrite toutes les 30 s.

### Type de trajectoire

`trajectoire:` prend les types de **cfd-doe** : ils disent quels efforts le simulateur consomme. Un
coefficient qui ne l'est pas n'est pas tracé, ni les figures de la variable qui le pilote (CN : α, CY : β,
Cm : δm, Cn : δn, Cl : δl).

| Type | Efforts | Moments annulés à l'équilibre |
|:--|:--|:--|
| `1DOF` | CA | – |
| `2DOF` | CA, CN | – |
| `3DOF_MASSE_PONCTUELLE` | CA, CN, CY | – |
| `3DOF_TANGAGE` | CA, CN, Cm | Cm |
| `4DOF` | CA, CN, Cm, Cl | Cl, Cm |
| `5DOF` | CA, CN, CY, Cm, Cn | Cm, Cn |
| `6DOF` | tous | Cl, Cm, Cn |

Sans CN ni Cm, pas d'équilibrage, de manœuvrabilité ni de finesse équilibrée. Les sections réduites ou
sautées sont nommées dans le bilan (« Sans objet en 3DOF_TANGAGE : … »).

### Sous chaque figure

Deux lignes en petit, lues dans les tables tracées : le **CDG** où les moments sont réduits, par configuration, puis
**toutes les entrées constantes** (Z, β, braquages, rotations, propulsion…). Les entrées que l'équilibrage calcule
sont nommées à part. Le site, le PDF et le Word portent les mêmes lignes.

### Choisir ses incidences, ses braquages, ses Mach

Chaque grille de `etude` s'écrit `{de: -20, a: 20, pas: 0.5}`, **ou en liste** : celle du calcul, par
exemple.

```yaml
etude:
  alpha: [-10, -5, -2, 0, 2, 5, 10]           # polaires en incidence
  alpha_equilibre: {de: 0, a: 20, pas: 0.5}   # incidences équilibrées : à garder fines
  braquage_polaires: [-15, -5, 0, 5, 15]      # une courbe par δm sur ces polaires
```

| Clé | Règle | Défaut |
|:--|:--|:--|
| `mach`, `alpha`, `beta`, `altitude_carte` | abscisses des courbes et axes des cartes | plages |
| `braquage`, `braquage_dn`, `braquage_dl` | δm, δn, δl ; **bornent aussi la recherche d'équilibre** | δn et δl : ceux de `braquage` |
| `mach_polaires`, `altitudes` | une courbe ou un dossier par valeur | 6 Mach, 4 altitudes |
| `alpha_derapage` | incidences des polaires en β | 0, 5, 10 |
| `alpha_braquage` | incidences des courbes en δm | 0, 5, 10 |
| `alpha_lacet`, `beta_braquage` | incidence et dérapages des courbes en δn et δl | 5 ; 0, 5 |
| `braquage_polaires` | braquages des polaires en α | tous les 5° dans la butée |
| `alpha_equilibre` | incidences équilibrées | celles de `alpha`, ≥ 0 |
| `tolerance_equilibre` | résidu admis sur Cl, Cm, Cn | 1e-6 |
| `altitude_reference` | altitude des figures qui ne la balaient pas (m) | 0 |
| `effet_altitude` | `auto` (si le modèle en dépend), `oui`, `non` | `auto` |
| `pp1`, `pp2`, `pp3` | valeurs balayées des paramètres propulsifs | celles des configurations |
| `alpha_effets` | incidences des courbes en altitude et en PP | 0, 5, 10 |
| `pas_derivee` | demi-largeur (°) des différences centrées : dérivées et marge locale | 0,5 |
| `mach_dispersions`, `n_tirage`, `graine` | section I | 0,8 et 1,5 ; 50 ; 2026 |

Une courbe d'au plus 15 points porte les marqueurs par défaut de cfd-plot, sur les figures et dans le
site. `--rapide` garde telle quelle toute liste d'au plus 9 valeurs.

### Points de vol d'une configuration

```yaml
configurations:
  VIDE:
    points_de_vol:
      - {nom: "Extinction", mach: 1.5, altitude: 3000}   # altitude en m
      - [0.85, 8000]                                     # sans nom : PV2
```

La section J sort alors, pour cette configuration et à ces seuls points, ses polaires en incidence, par braquage et en
dérapage, et son équilibre ; le résumé donne marge à α = 0, incidence et braquage à nz = 1, nz max. Les points sont
repérés **sur les cartes** : une étoile et son nom sur les cartes Mach × altitude, un trait vertical sur les cartes
Mach × α. Un point hors du domaine du modèle, ou hors des grilles des cartes, est signalé dans les avertissements.

### Iso-lignes et échelle des cartes

```yaml
figures:
  isolignes: {nz_eq_max: [1, 2, 5], marge_locale: [1]}   # traits épais, étiquetés de leur valeur
  echelles: {nz_eq_max: [0, 10]}                         # bornes de l'échelle de couleurs
```

Au-delà des bornes, la carte prend la couleur du bord, et la barre le dit (« > 10 »). Le site propose les mêmes
réglages sur chaque carte : iso-lignes, « couleurs calées dessus », bornes, « ajuster aux valeurs montrées », bandes.

### Altitude et paramètres propulsifs

Le script mesure si les coefficients dépendent de l'altitude, à Mach donné. Si oui, il trace leur effet
(`B_POLAIRES/05_…`, `06_…`) et refait l'équilibre, la stabilité et les modes **à chaque altitude**. Sinon,
l'altitude n'agit que par la pression dynamique. `PP1` à `PP3` suivent la même règle : effet tracé dès
que deux valeurs sont connues (`07_…`, `08_…`), sur les seuls coefficients qui changent.

**Repère** de `vehicule.yaml`, des figures et du site : origine au **nez**, axes corps **FRD** — x
vers l'avant, donc négatif le long du corps, y à droite, z vers le bas. C'est aussi celui de
`calcul_aero` ; seule l'unité change, mm dans le YAML, m pour `xcdg`, `ycdg`, `zcdg`.
Un `xg_mm` positif serait devant le nez : la configuration est écartée avec un avertissement.
**Convention de dessin : le nez à gauche**, sur toutes les figures (silhouette, encarts,
diagramme de stabilité, dont l'axe des positions est donc croissant vers la gauche).

**Vocabulaire** : on parle de braquage *en tangage* (δm) et *en lacet* (δn), pas de
« profondeur » ni de « direction ».

## Le site : `SORTIE/CARTE_IDENTITE.html`

Pour **analyser** les résultats plutôt que feuilleter des figures : un seul fichier, à ouvrir dans
un navigateur, sans réseau ni serveur. Il contient les mêmes tables que les figures.

```bash
python caracteriser.py --site-seul     # le site et RESUME.txt, sans tracer de figure (1 à 2 min)
python caracteriser.py --sans-site     # les figures sans le site
python caracteriser.py --servir        # à la fin, sert SORTIE/ sur http://127.0.0.1:8765/
python caracteriser.py --servir-seul   # sert la SORTIE existante (--port N, --sans-navigateur)
```

**Deux façons de l'ouvrir.** Comme fichier (double-clic), il montre ce qui a été calculé, et
garde commentaires et rapport dans le navigateur. **Servi** par `--servir`, il a le modèle
derrière : on y ajoute une valeur de Mach (ou de toute condition) à soi, ou une courbe à entrées
données à la main, et les notes vont dans `SORTIE/ANNOTATIONS.json`. Le serveur n'écoute que
sur 127.0.0.1 (`carac/serveur.py`).

| Page | Ce qu'on y fait |
|:--|:--|
| **Vue d'ensemble** | silhouette avec CDG et foyers, avertissements, chiffres clés par section, identité |
| **Point de vol** | trois curseurs (Mach, altitude, incidence) : tout ce que le modèle dit du point, configuration par configuration, et le foyer et le centre de poussée qui bougent sur la silhouette |
| **Courbes** | **tous les coefficients**, rangés par groupe (statiques, amortissements, amortissements temporels, axes aérodynamiques) : tous côte à côte, ceux d'un groupe, ou un en grand ; condition au choix ou **superposée**, configurations à cocher, **écart** entre les deux, **couleurs** au choix, valeurs au curseur, zoom par glisser ; **figures du rapport de la vue** (seulement celles de la grandeur et des conditions affichées, en vignettes) |
| **Créer une figure** (servi, dans chaque section) | l'abscisse parmi les 19 entrées, une courbe par valeur d'une autre entrée, les configurations, les entrées fixes ; tous les coefficients en ordonnée, grisés s'ils sont nuls. La figure s'ajoute à la section, avec les mêmes commandes que les autres, et se garde avec les notes |
| **Copier, enregistrer** (sous chaque vue) | **copier les valeurs** (à coller dans un tableur), **copier l'image**, CSV, PNG, SVG ; site servi : la même vue **au format cfd-plot**, à copier ou en PNG, SVG, PDF |
| **Calculer d'autres points** (servi) | une valeur de condition de plus (un Mach à 0,87…), calculée sur toute la grille de la famille et ajoutée aux boutons (marquée `*`) ; ou une **courbe à entrées données** : les 19 entrées du modèle pré-remplies avec la vue, à modifier à la main |
| **Notes** | sous chaque vue : un commentaire, des **épingles** posées sur un point du graphique, « Ajouter au rapport » ; page *Commentaires* : toutes les vues annotées, export et import JSON |
| **Rapport** | PDF ou Word : page de garde à remplir (avec la maquette en vue isométrique et sa **mise en plan cotée** : profil, face, dessus, longueur, diamètres, CDG, références), sommaire, une page de transition par section, une vue par page avec son commentaire et ses épingles. Voir « Le rapport : PDF ou Word » |
| **Panneaux** (courbes) | « panneaux » à côté de « superposer » : un panneau par valeur de la condition (quatre réparties par défaut, à cocher), **même échelle verticale** ; la vue part dans le rapport en mosaïque |
| **Couper** (courbes, cartes, contrôle) | « Couper … de … à … » : la vue ne garde que cette plage de l'abscisse (et de l'ordonnée d'une carte) ; « Plages : toutes / plage principale » quand l'équilibre tient sur plusieurs plages d'incidence |
| **À nz = 1** (polaires en facteur de charge) | chaque courbe marquée à nz = 1 et un tableau de ses valeurs par configuration, avec l'écart : le point où l'on compare deux configurations |
| **Cartes** | un panneau par configuration, échelle commune, panneau d'écart, iso-lignes aux valeurs voulues et échelle de couleurs réglable, **points de vol** de la configuration en étoiles ; un clic place les deux **coupes** tracées dessous ; sur les cartes M × Z, **iso-q∞** en tirets (bouton pour les masquer) |
| **Contrôle de l'équilibrage** | par configuration et par Mach, Cm, CN et δm_eq en fonction de α, l'un sous l'autre : chaque passage de Cm par zéro (rond) doit tomber sur la courbe d'équilibre ; tableau de tous les passages |
| **Foyers et CDG**, **pôles** | curseur de Mach sur la silhouette et marges en tableau ; pôles par altitude, amortissement au survol |
| **Dispersions** | faisceau des tirages et bande à ± 2 écarts-types, en valeur ou en **écart au nominal** |

### Le rapport : PDF ou Word

Une vue ajoutée se range d'elle-même dans sa section, à sa place dans le menu. Les flèches déplacent une vue dans sa
section ou une section entière ; une liste la change de section ; « Ajouter ses vues » prend une section d'un coup ;
« Reprendre l'ordre du site » annule les déplacements.

| | Figures | Comment |
|:--|:--|:--|
| **Créer le document Word** (site servi) | **cfd-plot** | écrit `SORTIE/RAPPORT.docx`, fait pour le copier-coller : styles de titre, légendes numérotées, tableaux natifs, figures à 300 ppp |
| **Créer le PDF** (site servi) | **cfd-plot** | `caracteriser.py` écrit `SORTIE/RAPPORT.pdf` lui-même ; le navigateur n'imprime rien |
| **Enregistrer la description** (site ouvert comme fichier) | **cfd-plot** | donne `RAPPORT.json`, puis `python caracteriser.py --rapport RAPPORT.json --format pdf docx` : ni modèle, ni calcul |
| **Imprimer depuis le navigateur** | celles du site | « Enregistrer au format PDF » du navigateur |

Les trois premières voies redessinent chaque vue telle qu'elle est affichée : mêmes courbes, même zoom, mêmes
couleurs, mêmes épingles. Le PDF s'ouvre avec le **volet de navigation** (page de garde, sommaire, chaque
section et ses vues) et un **sommaire cliquable** : chaque ligne mène à sa page. Rien à installer : les signets
et les liens sont ajoutés au fichier écrit par Matplotlib (`carac/navigation_pdf.py`). Imprimé depuis le
navigateur, le sommaire est cliquable aussi ; le volet dépend alors du navigateur. Les trois premières sont à préférer sous Linux : certains Firefox y impriment une feuille blanche
(« received an invalid file descriptor »).

**Word.** Rien à installer : `carac/word.py` écrit le .docx avec la bibliothèque standard de Python. À l'ouverture,
Word propose de mettre à jour les champs : accepter remplit les numéros de page du sommaire. Collé dans un autre
document avec « Utiliser les styles de destination », le texte prend les styles Titre 1, Titre 2 et Légende de
celui-ci, et les figures sont renumérotées à la mise à jour des champs (Ctrl+A, F9).

**Orthographe.** Sous un commentaire et sur la page Rapport, le site propose des corrections : typographie, mots
doublés, accents et fautes courantes du domaine. Ce n'est pas un dictionnaire : le soulignement rouge du navigateur
(dictionnaire français à activer) et le correcteur de Word, qui reçoit un texte déclaré en français, font le reste.
Rien n'est changé sans un clic.

### Couleurs

Beaucoup de courbes superposées se lisent mieux en dégradé. Sous « Couleurs », le site propose neuf palettes
de courbes et quatre de cartes. Le choix est dans l'adresse de la vue, donc gardé dans le rapport ; « garder pour
tout le site » l'étend. Pour les figures de `SORTIE/`, et comme choix de départ du site :

```yaml
figures:
  courbes: viridis   # auto, franche, sobre, viridis, plasma, cividis, bleus, arc, froid_chaud, gris
  cartes: auto       # auto, spectral, viridis, plasma, gris
```

`froid_chaud` met zéro au milieu : elle convient aux braquages et aux incidences signés. La palette des
courbes colore les planches `SUPERPOSITION/`, une teinte par condition.

L'adresse de la page décrit la vue (`#page=famille&f=…&g=CN&par=mach`) : on garde ou on envoie un
lien avec le fichier. Une nouvelle famille de courbes ajoutée dans `carac/figures.py` apparaît
d'elle-même sur le site. Contrat de données : `00_DOC/09_SITE_ANALYSE.md` du paquet.

## Sorties (`SORTIE/`)

Chaque figure est écrite en SVG et en PNG, profil `paper` de **cfd-plot**.

- Les courbes passent par `batch_plot`. Chaque grandeur a un dossier par condition, et une
  planche `SUPERPOSITION/` regroupe les conditions.
- Les cartes passent par `batch_carto`.
- Les planches de synthèse sont dessinées à la main.

On trouve aussi `CARTE_IDENTITE.html`, le site, et `RESUME.txt`, avec les chiffres clés et les
avertissements, `MODELE.log` si le modèle est tu, et `RAPPORT.pdf` s'il a été demandé depuis le site.

| | Section | Figures |
|:--|:--|:--|
| A | Identité | **carte d'identité** : silhouette cotée, CDG, foyer, géométrie, masses, chiffres clés ; **domaine du modèle** : `idomai` le long du Mach par configuration, bornes des paramètres |
| B | Coefficients aérodynamiques | **les 13 coefficients** (et ceux déclarés en plus), avec Cz, Cx, finesse, vs α ; vs β à plusieurs incidences ; vs M (**CA0(M)**) avec zoom transsonique ; cartes M × α de chacun (avec panneau d'écart entre configurations) ; **effets de l'altitude et de PP1 à PP3**, en abscisse et en polaires |
| C | Gouvernes | braquage en tangage : tous les coefficients et ΔCm vs δm (butées hachurées) ; braquage en lacet : tous vs δn, et en roulis vs δl si le modèle le prend ; **polaires en α repliées par δm** (une planche par Mach, une courbe par braquage tous les 5° dans la butée, seulement les grandeurs que δm fait varier — les autres sont nommées dans le bilan) ; carte M × δm de ΔCm |
| D | Stabilité statique | CNα, Cmα, Cmq, Cmδm, CNδm, **foyer x_F(M)**, **marge statique** (calibres) ; stabilité de route : CYβ, Cnβ, Clβ, Cnδn, marge de route ; **centre de poussée derrière le CDG** −ΔX_CP = −(x_CP − x_G)/L (calibres, positif quand l'effort s'applique derrière) et x_CP ; **marge et foyer selon l'incidence**, carte Mach × α de la marge locale ; **diagramme de stabilité** (foyers et CDG le long du corps, silhouette au-dessus ; le foyer de route, point d'application de la force latérale due au dérapage, seulement si la trajectoire consomme la force latérale et le lacet). Silhouette avec CDG et foyer **en encart en haut à droite** des figures de moment et de stabilité |
| E | Équilibrage | δl_eq, δm_eq, δn_eq, CN_eq, Cz_eq, Cx_eq, finesse_eq vs α_eq (butées hachurées) ; les mêmes vs δm_eq ; nz_eq vs δm_eq par altitude ; **polaire équilibrée** Cz_eq(Cx_eq) avec iso-finesses ; carte M × α_eq des braquages avec l'iso-butée ; gains dα/dδm et dnz/dδm ; **équilibre en dérapage** vs β ; **planches de contrôle** `08_CONTROLE/<CONF>/controle_M_<M>` (Cm, CN, δm_eq vs α, passages par zéro) ; `points_equilibres_<CONF>.csv`, `croisements_Cm_<CONF>.csv`, `plages_equilibre_<CONF>.csv` |
| F | Manœuvrabilité | **carte nz_eq max** (M × Z), nz admissible en trait blanc, **iso-q∞ en tirets** (nz max ≈ q∞·S·Cz,max/(m·g₀) : les iso-nz les suivent) ; α_eq max et δm_eq max vs M ; nz_eq max vs M par altitude ; **vol en palier** : cartes α et δm requis ; **toutes les polaires équilibrées en fonction de nz_eq**, par Mach et altitude, arrêtées à la butée, trait vertical à nz = 1, **chaque courbe marquée à nz = 1 avec sa valeur dans un cartouche** à droite |
| G | Stabilité dynamique | oscillation d'incidence (pulsation, amortissement, période ; CNq compris), oscillation de lacet (CYr compris), constante de temps de roulis vs M par altitude ; cartes M × Z ; **lieu des pôles** |
| H | Performances | traînée D₀(M) contre la poussée ; carte d'excès de poussée ; finesse max équilibrée et son α ; **carte de portée de Breguet** ; distance de planée ; Δv de Tsiolkovski |
| I | Dispersions | polaires CA, CN, Cm avec le faisceau des tirages et la bande ±σ de la loi (cfd-dispersion) |
| J | Points de vol | par configuration, à ses `points_de_vol` seulement : polaires en α, par δm, en β ; équilibre en α |

**Lecture des cartes**

- Les niveaux sont ronds (pas de 1, 2, 2,5 ou 5 × 10ⁿ) et **communs aux panneaux**, donc une
  couleur a le même sens partout.
- Une grandeur signée qui change de signe prend une échelle divergente centrée sur 0.
- Une case vide dit toujours pourquoi elle l'est : pointillés pour « hors domaine du modèle »
  (`idomai` 0, ou ceux de `hors_domaine`), croisillons pour « non équilibrable » ou « palier inatteignable ». Le
  sous-titre rappelle la légende.

## La marge statique dépend de l'incidence

La marge « à α = 0 » vient d'une différence centrée à ± 0,5° autour de α = β = 0 : **une seule pente, jamais une
moyenne**. Elle vaut dans le domaine linéaire. Dès que Cm(CN) se courbe (portance du fuselage, tourbillons,
transsonique), la marge et le foyer changent avec α. Trois lectures sont données :

| Grandeur | Définition | Ce qu'elle dit |
|:--|:--|:--|
| marge à α = 0 | −Cmα/CNα en α = 0 | la référence, une valeur par Mach |
| marge locale MS(α) | −(∂Cm/∂α)/(∂CN/∂α) à l'incidence α, braquages tenus | la raideur autour d'un vol à α ; foyer x_F(α) = x_G − L·MS(α) |
| −ΔX_CP | −Cm/CN | où s'applique l'effort total ; se confond avec la marge quand α → 0 (engin symétrique, braquages nuls) |

La marge **à l'équilibre** (section E) est la marge locale prise au point équilibré, braquages d'équilibre compris :
c'est celle qui compte en manœuvre. Le bilan donne la plus faible marge locale et son incidence, et avertit si elle
s'annule. Pas de valeur là où ∂CN/∂α est presque nul : le rapport n'a plus de sens. Un modèle bruité ou à gros pas
de table demande un `etude.pas_derivee` plus large.

## L'équilibrage

À chaque point de vol, le script cherche les braquages δl, δm, δn qui donnent **Cl = 0, Cm = 0 et Cn = 0**
au CDG, sans rotation. Les trois à la fois, pas leur somme : Cl = +0,1 et Cn = −0,1 feraient une somme nulle
et une fusée qui tourne. Seuls les moments que la trajectoire consomme sont annulés.

1. Braquages nuls ; un moment déjà nul ne demande rien à sa gouverne.
2. Gouverne par gouverne, balayage de sa grille et encadrement de la racine **la plus proche du braquage
   nul**, puis resserrement.
3. Newton sur les trois gouvernes ensemble, puisque δn agit aussi sur Cl et δl sur Cn.
4. Le modèle est rappelé à ces braquages : le point n'est équilibré que si chaque moment relu est sous
   `tolerance_equilibre`. Toutes les grandeurs « _eq » sont ces sorties-là.

Un point sans équilibre nomme le moment resté non nul. Si une gouverne est sans effet sur un moment qui
existe (δl ignoré avec un `yg_mm` non nul, par exemple), aucun équilibre n'est possible : un avertissement
le dit. Il faut alors une trajectoire qui ne consomme pas ce moment, ou admettre le résidu.

**Quels `iDomai` exclure ?** Par défaut 0. Si 0 est un domaine valide de votre modèle, donner le ou les
numéros à exclure dans `vehicule.yaml` ; cette liste décide alors seule, tout autre numéro est valide :

```yaml
modele:
  hors_domaine: 9          # ou [9, 99] ; [] pour ne rien exclure
```

Un point exclu n'est jamais un équilibre, même si le modèle y rend des moments nuls : `Equilibre` vaut
`HORS` dans `points_equilibres_<CONF>.csv`, la case est en pointillés sur les cartes, et `RESUME.txt` en
donne le nombre. La même clé vaut pour toutes les sections.

**Axes aérodynamiques.** Cx, Cy_aero et Cz sont calculés à partir de CA, CY et CN corps (FRD) :

    Cx = CA·cos α·cos β − CY·sin β + CN·sin α·cos β
    Cy_aero = CA·cos α·sin β + CY·cos β + CN·sin α·sin β
    Cz = CN·cos α − CA·sin α

Avec de l'incidence ou du dérapage, CA ≠ Cx et CN ≠ Cz. Le facteur de charge est donc pris **en axes
aérodynamiques** : nz = q∞·S·Cz_eq/(m·g₀), de même que la portance des polaires et le vol en palier.

### Plusieurs passages de Cm par zéro

On attend une courbe Cm(α) par braquage qui ne coupe zéro **qu'une fois** : c'est l'α_eq de ce braquage.
Un modèle réel peut la faire repasser par zéro, et cela a toujours une cause physique :

- **Cm(α) non linéaire** : la portance tourbillonnaire du corps croît comme sin²α et avance le centre de
  poussée aux fortes incidences ;
- **décrochage des ailettes**, perte d'efficacité ou **masquage sous le vent** aux fortes incidences :
  l'empennage ne rappelle plus, c'est le *pitch-up* ;
- **déflexion** d'une aile ou d'un canard qui modifie l'incidence vue par l'empennage ;
- **transsonique** : le déplacement des chocs déplace le centre de poussée ;
- **perte d'efficacité des gouvernes** aux fortes incidences ;
- **CDG près du foyer** : une marge statique faible amplifie la moindre non-linéarité ;
- **interaction de jet** : le jet perturbe l'écoulement sur l'arrière-corps.

Plusieurs passages font **plusieurs plages d'α équilibrables** (par exemple 0–10° puis 20–30°), séparées par
une zone sans équilibre. Le script les trouve toutes :

- `RESUME.txt` nomme les courbes à plusieurs zéros et les points de vol à plusieurs plages ;
  `croisements_Cm_<CONF>.csv` donne chaque passage (α, CN, sens), `plages_equilibre_<CONF>.csv` chaque plage ;
- les courbes d'équilibre sont **interrompues** entre deux plages au lieu de les relier ;
- les planches `08_CONTROLE/` superposent Cm, CN et δm_eq en fonction de α : chaque rond (passage par zéro)
  doit tomber sur la courbe d'équilibre ; c'est le contrôle visuel du résultat ;
- `etude.plage_equilibre: principale` ne garde, à chaque point de vol, que la plage qui contient l'incidence
  équilibrée **la plus proche de 0** : la seule qu'on rejoint depuis le vol à incidence nulle sans traverser
  d'incidence non équilibrable. Les autres points sont marqués `hors de la plage principale`, et les cartes
  les hachurent.

**Couper les figures.** `figures.coupes` borne une grandeur sur **toutes** les figures où elle est abscisse ou
condition, par exemple pour ne garder que la première plage :

```yaml
figures:
  coupes:
    alpha: [0, 10]      # α et α_eq
    nz_eq: [0, null]    # null : pas de borne de ce côté
```

Une coupe qu'aucune figure n'utilise est signalée « sans effet ». Le site coupe aussi chaque vue (« Couper »).

**Grandeurs « max dans la butée »** (nz_eq max, α_eq max, finesse max) : le point limite est
interpolé **à la butée exacte**, entre les deux α de la grille qui l'encadrent. Sans cette
interpolation, ces grandeurs avanceraient par marches d'un pas d'α et les iso-lignes seraient
en escalier.

## Comparer plusieurs modèles

Chaque modèle est un dossier du type MODELE_AERO, avec son propre `CARACTERISTIQUE_MODELE/vehicule.yaml`.
Celui d'où l'on lance le script est **la référence** ; on lui déclare les autres dans `vehicule.yaml` :

```yaml
comparaison:
  modeles:
    V2: ../../MODELE_AERO_V2          # relatif à ce YAML ; un dossier, ou un vehicule.yaml
    V3: {dossier: /chemin/V3, configurations: {PLEIN: DECOLLAGE}}   # « PLEIN » s'y appelle DECOLLAGE
  donnees: propres                    # masses, CDG, butées de chacun ; « reference » : celles d'ici
  # reference: "V1"                   # nom de ce modèle-ci dans les légendes
```

ou en ligne de commande, sans toucher au YAML :

```bash
python caracteriser.py --comparer V2=../../MODELE_AERO_V2 V3=/chemin/V3
python caracteriser.py --site-seul --servir --comparer V2=../../MODELE_AERO_V2   # le site seul, servi
python caracteriser.py --sans-comparaison      # ignore la section du YAML
```

**`donnees` change la question posée.** `propres` compare deux fusées, masses et CDG compris : un écart de
Cm ou de marge peut ne venir que du CDG. `reference` ne compare que l'aérodynamique. Ce qui diffère
avant tout calcul est listé en tête des résultats.

**Ce qui est commun** : les grilles (`etude`), le type de trajectoire et les sections de la référence. Les
coefficients d'un modèle qui a d'autres `lref` ou `sref` sont **convertis** aux siens : bruts, ils ne se
comparent pas. Un modèle introuvable, ou qui ne respecte pas la forme standard, est écarté avec un
avertissement ; la référence est produite quand même.

La carte d'identité de la référence est écrite comme d'habitude. S'y ajoute `SORTIE/COMPARAISON/` :

| Fichier | |
|:--|:--|
| `COMPARAISON.html` | le site de comparaison : « ce qui diffère », les plus grands écarts (chacun mène à sa courbe), les chiffres clés en colonnes ; partout, le choix de la configuration et des modèles, et l'**écart à la référence** ; au point de vol, l'écart à côté de chaque valeur |
| `COMPARAISON.txt` | la même synthèse en texte |
| `ECARTS.csv` | par configuration, modèle et grandeur : l'écart le plus grand, sa valeur relative, et le point où il se trouve |
| `<CONF>/<section>/…` | les figures des sections B à H, une courbe par modèle ; à deux modèles, les cartes ont un panneau d'écart |

À savoir en lisant :

- L'écart n'est chiffré qu'aux points que les deux modèles calculent. Ceux qui ne sont équilibrés (ou dans le
  domaine) que chez l'un sont comptés à part : c'est parfois là qu'est la vraie différence.
- Les courbes dont l'abscisse est un résultat (en δm_eq, en nz_eq, polaire équilibrée) sont tracées, pas
  chiffrées : leurs points ne sont pas aux mêmes abscisses.
- L'écart relatif est rapporté à la plus grande valeur de la référence sur la courbe, pas à la valeur locale.
- Les dispersions (section I) se comparent dans le site seulement.
- Les `coefficients_en_plus` ne sont pas convertis : leur définition n'est pas connue.
- Un modèle de plus, c'est un calcul de plus : compter la durée de `--site-seul` par modèle, et les figures.

## Organisation

```
caracteriser.py     le script : options, ordre des sections, résumé, site
vehicule.yaml       données hors aéro de l'exemple (valeurs fictives)
INTERFACE.md        brancher un autre modèle : colonnes, unités, repère, contrôle
EXEMPLE_EXTERNE/    un modèle sans lien avec ce paquet, son adaptateur et son vehicule.yaml
MAQUETTE/Aim9.stl   CAO de l'exemple
DOC/                la feuille A3 (PDF) et sa source HTML
carac/
  vehicule.py       lecture de vehicule.yaml (avertissements, jamais d'erreur)
  trajectoire.py    types de trajectoire : figures utiles, moments à annuler
  modele.py         d'où vient calcul_aero : dossier MODELE_AERO, ou fichier.py:fonction
  aero.py           noms standard ↔ noms courts, appel, point neutre, plans croisés
  contrat.py        le modèle respecte-t-il la forme standard ? (avant tout calcul)
  stabilite.py      dérivées de stabilité, foyers, marges, centre de poussée
  equilibre.py      Cl = Cm = Cn = 0 par δl, δm, δn ; nz, point à la butée, vol en palier, gains
  dynamique.py      modes à deux états (incidence, lacet), roulis
  performances.py   traînée, finesse max, Δv, Breguet, planée
  specs.py          dictionnaires batch_plot / batch_carto, niveaux ronds
  entete.py         titres, sous-titres et légendes en français (crochet batch_plot)
  habillage.py      crochets picklables : domaines, butées, iso-finesses, encart CAO, iso-lignes, pied, points de vol
  parametres.py     le pied des figures : CDG et entrées constantes, lus dans les tables
  silhouette.py     CAO → silhouette de profil et vue isométrique (cfd-trajcast), symboles CDG et foyer
  planches.py       planches dessinées à la main : identité, domaine, diagramme, pôles
  figures.py        l'atelier : une méthode par section
  comparaison.py    d'autres modèles à côté de la référence : chargement, conversion, écarts, site
  site.py           les mêmes tables → le site (silhouette, point de vol, familles, figures par condition)
  serveur.py        les sites servis en local : api/etat, api/calcul (le modèle), api/annotations, api/figure, api/rapport, api/word
  rendu.py          une vue du site redessinée par cfd-plot
  rapport.py        le rapport PDF : garde, sommaire, transitions, une vue par page
  word.py           le même rapport en .docx (bibliothèque standard seule)
  navigation_pdf.py signets et liens du PDF
  silence.py        ce que le modèle écrit, jusqu'aux descripteurs, envoyé au journal
  avancement.py     phases, temps restant, répétition avec un modèle fictif
```

Les tests sont dans `tests/test_caracteristique_modele.py` :

- le branchement : quatorze fautes de convention injectées, chacune attrapée et nommée ; le
  modèle externe de l'exemple, du YAML au site ;
- les modules de calcul sur des cas faits à la main (trois gouvernes couplées à solution connue, foyer et marge,
  mode à deux états, point à la butée, niveaux) ; types de trajectoire, domaine 0, effets d'altitude et de PP ;
- le script en mode rapide sur le vrai modèle, y compris avec un `vehicule.yaml` réduit à une
  masse et un CDG, pour vérifier qu'il va au bout ;
- le site : recette de recalcul, figures rattachées à leurs conditions, serveur (calcul identique
  à `Aero.calculer`, refus des requêtes mal formées, notes écrites et relues). Les scripts du
  site sans DOM ont leurs tests node : `node tests/caracterisation_js/executer.js`.

`00_PLAN.md` est le plan initial. Ce README décrit ce qui est produit.
