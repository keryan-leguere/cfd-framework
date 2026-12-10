# CARACTERISTIQUE_MODELE — carte d'identité aérodynamique

Ce dossier produit toutes les figures d'une **validation fonctionnelle** du modèle aéro. On y
lit si la fusée que décrit le modèle est stable, si elle s'équilibre, si elle manœuvre et ce
qu'elle permet comme performances.

```bash
python caracteriser.py                     # tout, grilles complètes (~3 min) → SORTIE/
python caracteriser.py --rapide            # grilles clairsemées : un essai (~1 min)
python caracteriser.py --sections D F      # quelques sections
python caracteriser.py --vehicule autre.yaml --sortie /tmp/carte --jobs 4 --formats png
python caracteriser.py --modele /chemin/MODELE_AERO         # un autre modèle de ce paquet
python caracteriser.py --modele mon_modele.py:calcul_aero   # n'importe quelle fonction df → df
python caracteriser.py --controler         # les conventions du modèle seulement
```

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
sortie (coefficients statiques, amortissements, totaux, efforts au CDG, `iDomai`). Noms, unités
et signes : `INTERFACE.md`. La vitesse, la pression dynamique et les axes aérodynamiques
(`Cx`, `Cz`, finesse) sont calculés ici.

**`vehicule.yaml`** : ce que le modèle aéro ne sait pas. Chaque section est **facultative**.
Si elle est absente ou incomplète, le script émet un avertissement, saute les figures qui en
dépendent et va au bout. Les avertissements sont repris dans `SORTIE/RESUME.txt`.

| Section | Contenu | Sans elle |
|:--|:--|:--|
| `modele` | `source`, `lref`, `sref`… d'un autre modèle (INTERFACE.md) | le MODELE_AERO qui contient ce dossier |
| `configurations` | états de masse : masse, CDG (mm, depuis le nez, FRD : `xg_mm` négatif), Ixx/Iyy/Izz, `ipropu` | pas de stabilité au CDG, d'équilibrage ni de dynamique |
| `gouvernes` | butées `dm`, `dn`, `dl` (°) | équilibre non borné, nz max limité par le seul domaine |
| `structure` | `nz_max` admissible (g) | pas d'iso-ligne structurale sur les cartes |
| `propulsion` | poussée (N), durée (s), Isp (s) | pas d'excès de poussée, de Δv ni de Breguet |
| `maquette` | CAO STEP/STL lue avec les conventions **cfd-trajcast** (`unite`, `axe_nez`, `axe_haut`, `longueur_imposee`) ; la pointe avant est posée en x = 0 | figures sans silhouette |
| `etude` | grilles : Mach, Mach des polaires, altitudes, α, β, braquages, tirages | valeurs par défaut |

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
python caracteriser.py --site-seul     # le site et RESUME.txt, sans tracer de figure (30 s)
python caracteriser.py --sans-site     # les figures sans le site
```

| Page | Ce qu'on y fait |
|:--|:--|
| **Vue d'ensemble** | silhouette avec CDG et foyers, avertissements, chiffres clés par section, identité |
| **Point de vol** | trois curseurs (Mach, altitude, incidence) : tout ce que le modèle dit du point, configuration par configuration, et le foyer et le centre de poussée qui bougent sur la silhouette |
| **Courbes** | toutes les grandeurs d'une famille côte à côte, puis une en grand : condition au choix ou **superposée**, configurations à cocher, **écart** entre les deux, valeurs au curseur, zoom par glisser, tableau de valeurs à copier ou enregistrer (CSV), figure en SVG |
| **Cartes** | un panneau par configuration, échelle commune, panneau d'écart, iso-ligne à la valeur voulue ; un clic place les deux **coupes** tracées dessous |
| **Foyers et CDG**, **pôles** | curseur de Mach sur la silhouette et marges en tableau ; pôles par altitude, amortissement au survol |
| **Dispersions** | faisceau des tirages et bande à ± 2 écarts-types, en valeur ou en **écart au nominal** |

L'adresse de la page décrit la vue (`#page=famille&f=…&g=CN&par=mach`) : on garde ou on envoie un
lien avec le fichier. Une nouvelle famille de courbes ajoutée dans `carac/figures.py` apparaît
d'elle-même sur le site. Contrat de données : `00_DOC/09_SITE_ANALYSE.md` du paquet.

## Sorties (`SORTIE/`)

Chaque figure est écrite en SVG et en PNG, profil `paper` de **cfd-plot**.

- Les courbes passent par `batch_plot`. Chaque grandeur a un dossier par condition, et une
  planche `SUPERPOSITION/` regroupe les conditions.
- Les cartes passent par `batch_carto`.
- Les planches de synthèse sont dessinées à la main.

On trouve aussi `CARTE_IDENTITE.html`, le site, `CARTE_IDENTITE.pdf`, toutes les figures avec un sommaire cliquable, et
`RESUME.txt`, avec les chiffres clés et les avertissements.

| | Section | Figures |
|:--|:--|:--|
| A | Identité | **carte d'identité** : silhouette cotée, CDG, foyer, géométrie, masses, chiffres clés ; **domaine du modèle** : `idomai` le long du Mach par configuration, bornes des paramètres |
| B | Polaires | CA, CN, Cm, Cz, Cx, finesse vs α ; CY, Cn, Cl vs β ; **CA0(M)** avec zoom transsonique ; cartes M × α de CA, CN, Cm (avec panneau d'écart entre configurations) |
| C | Gouvernes | braquage en tangage : Cm, CN, ΔCm vs δm (butées hachurées) ; braquage en lacet : Cn, CY, Cm vs δn ; **polaires en α repliées par δm** (une planche par Mach, une courbe par braquage tous les 5° dans la butée, seulement les grandeurs que δm fait varier — les autres sont nommées dans le bilan) ; carte M × δm de ΔCm |
| D | Stabilité statique | CNα, Cmα, Cmq, Cmδm, CNδm, **foyer x_F(M)**, **marge statique** (calibres) ; stabilité de route : CYβ, Cnβ, Clβ, Cnδn, marge de route ; centre de poussée x_CP(α) ; **diagramme de stabilité** (foyers et CDG le long du corps, silhouette au-dessus). Silhouette avec CDG et foyer **en encart en haut à droite** des figures de moment et de stabilité |
| E | Équilibrage | δm_eq, CN_eq, Cz_eq, Cx_eq, finesse_eq vs α_eq (butées hachurées) ; les mêmes vs δm_eq ; nz_eq vs δm_eq par altitude ; **polaire équilibrée** Cz_eq(Cx_eq) avec iso-finesses ; carte M × α_eq de δm_eq avec l'iso-butée ; gains dα/dδm et dnz/dδm |
| F | Manœuvrabilité | **carte nz_eq max** (M × Z), nz admissible en trait blanc ; α_eq max et δm_eq max vs M ; nz_eq max vs M par altitude ; **vol en palier** : cartes α et δm requis |
| G | Stabilité dynamique | oscillation d'incidence (pulsation, amortissement, période), oscillation de lacet, constante de temps de roulis vs M par altitude ; cartes M × Z ; **lieu des pôles** |
| H | Performances | traînée D₀(M) contre la poussée ; carte d'excès de poussée ; finesse max équilibrée et son α ; **carte de portée de Breguet** ; distance de planée ; Δv de Tsiolkovski |
| I | Dispersions | polaires CA, CN, Cm avec le faisceau des tirages et la bande ±σ de la loi (cfd-dispersion) |

**Lecture des cartes**

- Les niveaux sont ronds (pas de 1, 2, 2,5 ou 5 × 10ⁿ) et **communs aux panneaux**, donc une
  couleur a le même sens partout.
- Une grandeur signée qui change de signe prend une échelle divergente centrée sur 0.
- Une case vide dit toujours pourquoi elle l'est : pointillés pour « hors domaine du modèle »
  (`idomai = 0`), croisillons pour « non équilibrable » ou « palier inatteignable ». Le
  sous-titre rappelle la légende.

**Grandeurs « max dans la butée »** (nz_eq max, α_eq max, finesse max) : le point limite est
interpolé **à la butée exacte**, entre les deux α de la grille qui l'encadrent. Sans cette
interpolation, ces grandeurs avanceraient par marches d'un pas d'α et les iso-lignes seraient
en escalier.

## Organisation

```
caracteriser.py     le script : options, ordre des sections, résumé, rapport PDF
vehicule.yaml       données hors aéro de l'exemple (valeurs fictives)
INTERFACE.md        brancher un autre modèle : colonnes, unités, repère, contrôle
EXEMPLE_EXTERNE/    un modèle sans lien avec ce paquet, son adaptateur et son vehicule.yaml
MAQUETTE/Aim9.stl   CAO de l'exemple
carac/
  vehicule.py       lecture de vehicule.yaml (avertissements, jamais d'erreur)
  modele.py         d'où vient calcul_aero : dossier MODELE_AERO, ou fichier.py:fonction
  aero.py           noms standard ↔ noms courts, appel, point neutre, plans croisés
  contrat.py        le modèle respecte-t-il la forme standard ? (avant tout calcul)
  stabilite.py      dérivées de stabilité, foyers, marges, centre de poussée
  equilibre.py      équilibre en δm, nz, point à la butée, vol en palier, gains
  dynamique.py      modes à deux états (incidence, lacet), roulis
  performances.py   traînée, finesse max, Δv, Breguet, planée
  specs.py          dictionnaires batch_plot / batch_carto, niveaux ronds
  entete.py         titres, sous-titres et légendes en français (crochet batch_plot)
  habillage.py      crochets picklables : domaines, butées, iso-finesses, encart CAO, iso-lignes
  silhouette.py     CAO → silhouette de profil (cfd-trajcast), symboles CDG et foyer
  planches.py       planches dessinées à la main : identité, domaine, diagramme, pôles
  figures.py        l'atelier : une méthode par section
  site.py           les mêmes tables → le site (silhouette, point de vol, familles)
```

Les tests sont dans `tests/test_caracteristique_modele.py` :

- le branchement : quatorze fautes de convention injectées, chacune attrapée et nommée ; le
  modèle externe de l'exemple, du YAML au site ;
- les modules de calcul sur des cas faits à la main (racine d'équilibre, foyer et marge, mode
  à deux états, point à la butée, niveaux) ;
- le script en mode rapide sur le vrai modèle, y compris avec un `vehicule.yaml` réduit à une
  masse et un CDG, pour vérifier qu'il va au bout.

`00_PLAN.md` est le plan initial. Ce README décrit ce qui est produit.
