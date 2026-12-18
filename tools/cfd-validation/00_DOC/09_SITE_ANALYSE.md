# Le site d'analyse des résultats

`ecrire_caracterisation(donnees, "CARTE_IDENTITE.html")` écrit **un seul fichier HTML**, sans
dépendance ni réseau, où l'on explore les résultats d'un modèle. C'est le pendant de la page
d'inspection (`07_INSPECTION.md`), qui montre, elle, les **tables** du code et les contrôles de
la validation. Rien n'est jugé ici : le site montre.

Sur l'exemple : `python CARACTERISTIQUE_MODELE/caracteriser.py --site-seul`. Le mode d'emploi des
pages est dans `CARACTERISTIQUE_MODELE/README.md` ; ce qui suit est pour qui veut l'alimenter.

## 1. Les données

Un dictionnaire ; `titre` et `familles` sont obligatoires, le reste apparaît s'il est donné.

| Clé | Contenu |
|:--|:--|
| `titre`, `sous_titre`, `date` | l'en-tête ; `date` fixée, le fichier est reproductible octet pour octet |
| `configurations` | `nom`, `libelle`, `xg` (m, depuis le nez, x vers l'avant) : une couleur ou un trait chacune |
| `sections` | `cle`, `titre` : les groupes du menu |
| `familles` | les courbes et les cartes (ci-dessous) |
| `chiffres`, `identite`, `avertissements` | la vue d'ensemble |
| `silhouette` | une image en `data:` et son cadre `x0, x1, z0, z1` en mètres |
| `isometrie` | une image en `data:`, facultative : la maquette sur la page de garde du rapport |
| `plans` | une image en `data:`, facultative : la mise en plan cotée (profil, face, dessus, CDG, tableau de cotes) sous l'isométrie de la page de garde |
| `plage_principale` | vrai quand `etude.plage_equilibre: principale` : la vue de contrôle le rappelle dans sa légende des zones grisées |
| `domaines` | `mach`, `idomai`, `noms`, `hors` (numéros hors domaine, en gris) : bandes de régime derrière les courbes en Mach |
| `point` | la page « Point de vol » : tables, grandeurs, curseurs |

## 2. Une famille

```python
{"id": "B_POLAIRES/01_INCIDENCE", "section": "B_POLAIRES", "titre": "Polaires en incidence",
 "genre": "courbes",                       # ou "carte" (avec "y"), "poles", "diagramme", "controle"
 "x": {"col": "alpha", "nom": "Incidence", "symbole": r"$\alpha$", "unite": "°"},
 "dims": [{"col": "mach", "symbole": "$M$", "unite": "-"}],     # ce qu'on fixe ou superpose
 "grandeurs": [{"cle": "CN", "col": "CN", "nom": "Coefficient de force normale",
                "symbole": "$C_N$", "unite": "-", "reperes": [[0.5, "butée"]]}],
 "sources": [{"conf": "PLEIN", "col": {"alpha": [...], "mach": [...], "CN": [...]}}]}
```

- Les colonnes d'une source ont toutes la même longueur : c'est la table telle quelle. La page
  filtre, met en grille et interpole elle-même.
- Une valeur absente (`NaN`) reste un trou : une courbe s'y coupe, une maille de carte dont un coin
  manque n'est pas peinte. Rien n'est extrapolé.
- Facultatif : `tirages` (mêmes colonnes plus `tirage`, pour un faisceau dispersé), `iso_finesse`,
  `domaines`, `butee_x`, `butees_y`, `reperes_x` (`[[1.0, "nz = 1"]]` : traits verticaux), `manquant` et `non_equilibre` (légendes des zones hachurées).
- `valeur_x` (`[1.0, "nz = 1"]`) : chaque courbe est marquée au premier passage de l'abscisse par cette valeur
  (`CFDI.premierPassage`), et un tableau « À nz = 1 » donne la valeur lue par configuration, avec l'écart.
- `iso_q` (cartes) : un second champ, `{x, y, z, niveaux, textes}`, tracé en iso-lignes tiretées étiquetées
  (`champs` de `30_carte`) ; sur les cartes M × Z, la pression dynamique q∞.
- Une ligne entièrement vide dans une source (abscisse `NaN`) **rompt** la courbe : `equilibre.rompre` l'insère
  entre deux plages d'équilibre, et la famille est tracée dans l'ordre de la table. `CFDI.troncons` en tire les
  tronçons, `CFDI.tronconPrincipal` celui qui contient l'abscisse la plus proche de 0.
- Genre `controle` : `polaires` (Cm, CN par braquage, en fonction de α), `equilibre` (`{conf, col: {mach, alpha,
  dm_eq, CN_eq, Equilibre}}`) et `croisements` (`{conf, col: {mach, dm, alpha, CN, sens}}`) : la vue
  « Contrôle de l'équilibrage », trois graphiques l'un sous l'autre et le tableau des passages par zéro.

Une courbe d'au plus 15 points (`CFDI.POINTS_MARQUES`) porte un rond blanc à chacun, comme les figures. Une
table du point de vol a un à trois axes ; le troisième est l'altitude, quand le modèle en dépend
(`CFDI.lireTable`).
- Une grandeur peut porter `groupe` (les boutons sont rangés par groupe : « Coefficients
  statiques », « Amortissements »…) et `vide` (« identiquement nul », « aucune valeur ») : elle
  reste choisissable, grisée, et le motif est affiché.
- `fichiers` : par grandeur, les figures du rapport qui la montrent, chacune avec les conditions
  qu'elle montre : `{"chemin": "B_POLAIRES/…/M_0.95/CN_vs_alpha.svg", "cond": {"mach": 0.95},
  "superpose": false, "zoom": false}`, chemin relatif au fichier du site. La page ne montre que
  celles de la grandeur et des conditions affichées, comparées au centième, comme les dossiers de
  `batch_plot` les arrondissent ; une planche superposée n'a pas la condition qu'elle superpose.
- `recette: true`, et `recette` sur chaque source (les entrées du modèle constantes dans sa table,
  `{"xcdg": -3.65, "ipropu": 1, …}`) : la famille sort directement du modèle et peut être
  recalculée à d'autres points quand le site est servi (§ 4).
- Une famille de genre inconnu, déclarée deux fois ou aux colonnes inégales est refusée.

Les nombres sont écrits avec sept chiffres significatifs : assez pour lire, pas pour valider. Les
tests de `VALIDATION/` travaillent, eux, sur les valeurs exactes.

Facultatifs : `pied` d'une famille (`{communes, equilibre, sources: [{conf, nom, cdg, propres}], roles}`), écrit en petit
sous chaque vue ; `points_de_vol` d'une configuration (`[{nom, mach, altitude}]`), montrés sur les cartes ; `noms` d'une
condition, quand ses valeurs sont des rangs (les points de vol) ; `echelle: [bas, haut]` d'une grandeur de carte.

## 3. Comment c'est fait

`report/caracterisation.py` assemble `report/caracterisation_web/` : gabarit, style et scripts
`10_donnees` (tables, figures de la vue), `20_courbes`, `25_pied` (CDG et entrées constantes), `30_carte` (bandes, iso-lignes, échelle, points de vol),
`40_silhouette`, `50_notes` (commentaires, épingles, rapport, calculs ajoutés), `55_orthographe` (corrections proposées), `60_rapport` (le
document imprimable, rangé par section), `70_calcul` (requêtes au modèle), sans DOM et testés sous node
(`node tests/caracterisation_js/executer.js`), puis `90_main` (interface). Ils réutilisent deux
scripts de la page d'inspection, sur le même espace de noms `CFDI`. Aucun module ES : Firefox les
refuse sur une page `file://`.

**L'adresse de la vue**, en plus de `page`, `f`, `g`, `par`, `d.<col>`, `pal`, `pac` :

| Clé | Effet |
|:--|:--|
| `cde`, `ca` | coupe de l'abscisse (courbes, cartes, contrôle) : seules les valeurs dans [`cde`, `ca`] restent |
| `cyde`, `cya` | coupe de l'ordonnée d'une carte ; une coupe qui laisse moins de deux nœuds est refusée et le dit |
| `pp=1` | plage principale seulement, quand la famille est rompue en plusieurs plages |
| `pan=<col>`, `v.<col>=…` | un panneau par valeur de `<col>` (quatre réparties par défaut ; `v.<col>`, liste séparée par des virgules, les choisit), même échelle verticale ; le rapport en fait une mosaïque |
| `q=0` | masque les iso-q∞ d'une carte |
| `iso=1;2`, `isoc=1` | iso-lignes d'une carte ; `isoc` en fait des limites de bandes |
| `ecb`, `ech`, `eca=1`, `bandes` | bas et haut de l'échelle de couleurs, ajustement aux valeurs montrées, nombre de bandes |
| `pv=0` | masque les points de vol |

## 4. Ce que l'utilisateur ajoute

**L'état utilisateur** est un objet JSON à part des données : `{version: 1, modifie, vues, rapport,
ajouts, creations, palettes}`. `vues` est indexé par la *clé de la vue* : le hash sans le cadrage (`zx`, `zy`, `cx`, `cy`,
`iso`, l'échelle de couleurs, les points de vol), clés triées. Un commentaire suit donc la vue (grandeur, conditions, configurations) quel
que soit le zoom. Chaque vue a un `commentaire` et des `epingles` `{id, x, y, texte}` en unités des
données, dessinées en pastilles numérotées sur les courbes et les cartes. L'état est gardé dans le
`localStorage` du navigateur. Si le site est servi, il est aussi gardé dans `ANNOTATIONS.json`, à
côté du site. À l'ouverture, la version la plus récente l'emporte. L'export et l'import JSON
fusionnent vue par vue.

**Le rapport PDF** : `rapport.garde` (titre, sous-titre, auteur, référence, date, résumé) et
`rapport.elements` (`{cle, hash, titre, section}`), regroupés par section ; `rapport.sections` garde l'ordre choisi à la main (vide : celui du site). Le document est la page de garde (bandeau, vue isométrique de la maquette, mise en plan cotée, informations), le sommaire,
puis une page de transition par section, dans l'ordre des `sections` des données, et une vue par
page. Chaque vue est rendue par l'interface elle-même, à la largeur d'une page A4, sans ses
commandes, avec son commentaire et ses épingles. Les entrées du sommaire sont des ancres (`#rapport-<i>` vers la transition, `#rapport-<i>-<j>` vers la vue) : le PDF imprimé les garde comme liens internes. Pour « Imprimer depuis le navigateur », c'est lui qui imprime (`@page A4`,
« Enregistrer au format PDF ») : rien à installer, et le PDF montre ce qu'on a regardé.
Le rapport prend la place du site jusqu'à « Revenir au site » : l'effacer sur `afterprint` donnait un
PDF sans rapport quand la boîte d'impression du système (« Print to PDF ») relisait la page ensuite.

**Le même rapport sans le navigateur.** `80_description.js` décrit chaque vue en données : `{titre, sous,
blocs}`, où un bloc est une `courbes`, une `carte`, une `mosaique`, une `silhouette`, un `tableau` ou un `texte`,
avec ses étendues, ses couleurs et ses épingles. Le rapport entier est `{version: 1, garde, isometrie, silhouette, sections:
[{titre, legende, vues}]}`. `carac/rendu.py` redessine ces blocs avec cfd-plot et `carac/rapport.py` en fait un
PDF. Le moteur du site n'a donc pas à connaître Matplotlib, ni l'inverse.

**Les figures créées** (`creations`, `75_creer.js`) : `{id, section, titre, x, dims, grandeurs, sources}`, la forme
d'une famille. Elles sont calculées par `api/calcul`, puis gardées avec leurs valeurs : elles restent lisibles quand
le site est rouvert comme simple fichier.

**Les palettes** (`report/palettes.py`, injectées dans la page) : `pal=` pour les courbes et `pac=` pour les cartes dans
l'adresse ; `palettes` dans l'état pour tout le site. La clé d'entrée facultative `palettes: {"defaut": {"courbes",
"cartes"}}` donne le choix de départ.

**Les calculs.** Un navigateur ne peut pas appeler le modèle. `caracteriser.py --servir` sert le
dossier sur `http://127.0.0.1:<port>/`, avec ces adresses (`carac/serveur.py`) :

| Adresse | |
|:--|:--|
| `GET api/etat` | les 19 entrées du modèle (nom, symbole, unité, défaut, bornes), les configurations, les coefficients, les `grandeurs` qu'une figure créée peut montrer, `max_points` |
| `POST api/calcul` | `{conf, fixes, points: {col: [..]}, colonnes}` → `{colonnes: {col: [..]}}`, une valeur par point ; `x_cp` et `dCm_dm` calculés à la demande |
| `GET`/`POST api/annotations` | l'état utilisateur, écrit de façon atomique |
| `POST api/figure` | une vue décrite et un `format` (svg, png, pdf) → l'image dessinée par cfd-plot |
| `POST api/rapport` | le rapport décrit → `RAPPORT.pdf` à côté du site ; rend `{fichier, adresse, pages}` |
| `POST api/word` | le même → `RAPPORT.docx` ; rend `{fichier, adresse, figures}` |

Le point d'un calcul est pris dans cet ordre : le neutre du modèle, la configuration (CDG,
propulsion), `fixes`, puis `points`. Une **valeur ajoutée** (un Mach à 0,87) est calculée sur toute
la grille de la famille, abscisse et autres conditions, pour chaque configuration avec sa `recette`.
Elle est versée dans les sources comme si elle avait été calculée d'abord. Une **courbe à entrées
données** balaie l'abscisse de la famille, avec les 19 entrées saisies. Les deux sont gardées
dans `ajouts` et rejouées à l'ouverture.

Le serveur n'écoute que sur 127.0.0.1. Un `POST` exige `Content-Type: application/json` : une page
d'un autre site ne peut l'envoyer sans requête CORS préalable, à laquelle il ne répond pas. Les
appels du modèle sont faits un par un, car un module f2py n'est pas réentrant. Une requête mal
formée reçoit un 400 qui dit pourquoi.

## 5. Comparer plusieurs modèles

La clé `comparaison` change le site en site de comparaison. Sans elle, rien ne change. Une configuration y
est un couple (configuration de masse, modèle) :

```python
"configurations": [{"nom": "PLEIN · V2", "libelle": "V2", "etat": "PLEIN", "modele": "V2", "xg": -3.6}, …],
"comparaison": {"reference": "V1", "modeles": ["V1", "V2"], "donnees": "propres",
                "etats": [{"nom": "PLEIN", "libelle": "Décollage"}],
                "differences": [{"libelle", "valeurs": [une par modèle], "differe"}],
                "chiffres": [{"section", "libelle", "valeurs"}],
                "ecarts": [{"etat", "modele", "famille", "grandeur", "max", "relatif", "identique",
                            "reference", "valeur", "ou", "d": {conditions de la vue}}],
                "seuls": [{"configuration", "modele", "id", "communs", "seule_reference", "seul_modele"}]}
```

On regarde **une configuration de masse à la fois** (`etat=` dans l'adresse) : la couleur et le trait portent
alors le modèle (`mod=` pour en choisir quelques-uns). « Écart à la référence » trace chaque autre modèle
moins la référence, à toute vue dont l'abscisse est commune ; `sans_ecart` sur une famille le retire.
Une iso-ligne remarquable (`isos`) porte en troisième le modèle dont c'est la limite.

`liens` (`[{"texte", "href"}]`) ajoute des liens en tête du menu : la carte d'identité et la comparaison se
renvoient l'une à l'autre. Servies ensemble, chacune a ses adresses : `api/…` pour la première,
`COMPARAISON/api/…` pour la seconde, où `conf` dit quel modèle appeler, et ses propres `ANNOTATIONS.json`.
