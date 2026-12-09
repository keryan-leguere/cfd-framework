# CARACTERISTIQUE_MODELE — carte d'identité aérodynamique

Ce dossier produit toutes les figures d'une **validation fonctionnelle** du modèle aéro. On y
lit si la fusée que décrit le modèle est stable, si elle s'équilibre, si elle manœuvre et ce
qu'elle permet comme performances.

```bash
python caracteriser.py                     # tout, grilles complètes (~3 min) → SORTIE/
python caracteriser.py --rapide            # grilles clairsemées : un essai (~1 min)
python caracteriser.py --sections D F      # quelques sections
python caracteriser.py --vehicule autre.yaml --sortie /tmp/carte --jobs 4 --formats png
```

Le module compilé de `PYTHON/` doit être construit au préalable (`bash PYTHON/construire.sh`).
Il faut aussi `cfd-plot`. `cfd-trajcast` est facultatif : sans lui, pas de silhouette.
`cfd-dispersion` est facultatif : sans lui, pas de section I.

## Ce que ce n'est pas

`VALIDATION/` vérifie le **code** : que le Fortran lit bien ses tables, interpole, sature et
applique les formules attendues. Ici, on regarde ce que le code **dit de la fusée**. Le
modèle est appelé **de l'extérieur**, uniquement par la surcouche standard
`ModeleAero.calcul_aero` (`PYTHON/modele_aero.py`). Le dossier n'importe rien de
`VALIDATION/`, ne lit aucune sonde et ne passe aucun argument Fortran.

## Entrées

**Le modèle** : les paramètres standard de `calcul_aero`.

- Point de vol et attitude : `mach`, `altitude`, `alpha`, `beta`.
- Braquages et propulsion : `dl`, `dm`, `dn`, `ipropu`, `pp1`–`pp3`.
- Vitesses angulaires : `p`, `q`, `r`, `alpha_point`, `beta_point`.
- Centre de gravité : `xg_mm`, `yg_mm`, `zg_mm`.

Les dispersions passent par `i_disp` et `n_tirage`. En sortie :

- les coefficients ;
- les efforts au CDG (`fx`…`mz`) ;
- l'atmosphère standard et la pression dynamique ;
- l'amortissement ;
- `idomai`, le domaine du point.

`PYTHON/README.md` donne le détail.

**`vehicule.yaml`** : ce que le modèle aéro ne sait pas. Chaque section est **facultative**.
Si elle est absente ou incomplète, le script émet un avertissement, saute les figures qui en
dépendent et va au bout. Les avertissements sont repris dans `SORTIE/RESUME.txt`.

| Section | Contenu | Sans elle |
|:--|:--|:--|
| `configurations` | états de masse : masse, CDG (mm, depuis le culot, vers le nez), Ixx/Iyy/Izz, `ipropu` | pas de stabilité au CDG, d'équilibrage ni de dynamique |
| `gouvernes` | butées `dm`, `dn`, `dl` (°) | équilibre non borné, nz max limité par le seul domaine |
| `structure` | `nz_max` admissible (g) | pas d'iso-ligne structurale sur les cartes |
| `propulsion` | poussée (N), durée (s), Isp (s) | pas d'excès de poussée, de Δv ni de Breguet |
| `maquette` | CAO STEP/STL lue avec les conventions **cfd-trajcast** (`unite`, `axe_nez`, `axe_haut`, `origine`, `longueur_imposee`) + `x_modele` | figures sans silhouette |
| `etude` | grilles : Mach, Mach des polaires, altitudes, α, β, braquages, tirages | valeurs par défaut |

**Repère** : axes corps, x vers le **nez**, origine au **culot**. La silhouette de la CAO est
recalée sur ce repère, ce qui place le CDG et le foyer au bon endroit sur le dessin.
**Convention de dessin : le nez à gauche**, sur toutes les figures (silhouette, encarts,
diagramme de stabilité, dont l'axe des positions est donc croissant vers la gauche).

**Vocabulaire** : on parle de braquage *en tangage* (δm) et *en lacet* (δn), pas de
« profondeur » ni de « direction ».

## Sorties (`SORTIE/`)

Chaque figure est écrite en SVG et en PNG, profil `paper` de **cfd-plot**.

- Les courbes passent par `batch_plot`. Chaque grandeur a un dossier par condition, et une
  planche `SUPERPOSITION/` regroupe les conditions.
- Les cartes passent par `batch_carto`.
- Les planches de synthèse sont dessinées à la main.

On trouve aussi `CARTE_IDENTITE.pdf`, toutes les figures avec un sommaire cliquable, et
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
MAQUETTE/Aim9.stl   CAO de l'exemple
carac/
  vehicule.py       lecture de vehicule.yaml (avertissements, jamais d'erreur)
  aero.py           appels de calcul_aero : point neutre, plans croisés, dérivées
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
```

Les tests sont dans `tests/test_caracteristique_modele.py` :

- les modules de calcul sur des cas faits à la main (racine d'équilibre, foyer et marge, mode
  à deux états, point à la butée, niveaux) ;
- le script en mode rapide sur le vrai modèle, y compris avec un `vehicule.yaml` réduit à une
  masse et un CDG, pour vérifier qu'il va au bout.

`00_PLAN.md` est le plan initial. Ce README décrit ce qui est produit.
