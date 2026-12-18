# CARACTERISTIQUE_MODELE — plan

> Plan initial, gardé pour mémoire. Les noms des paramètres et des sorties ont changé depuis :
> la forme en vigueur est dans `INTERFACE.md`.

> Plan initial, gardé pour mémoire. Depuis, l'amortissement, les efforts et le domaine de vol
> sont passés de la surcouche au Fortran, la surcouche est dans `PYTHON/2_SURCOUCHE/`, et
> `vehicule.yaml` est en FRD, origine au nez. Ce qui est produit est décrit dans `README.md`.

La **carte d'identité aérodynamique** de la fusée : un script qui appelle le modèle
aéro *depuis l'extérieur* (la surcouche `calcul_aero` de `PYTHON/modele_aero.py`,
rien d'autre) et produit toutes les figures d'une validation **fonctionnelle** : le
modèle donne-t-il une fusée qui vole, qui est stable, qui s'équilibre, qui manœuvre ?

Ce n'est **pas** la validation du code (`VALIDATION/`, qui vérifie que le Fortran lit
bien ses tables) : aucun import de `VALIDATION/`, aucune sonde, aucun argument Fortran.
Le script ne connaît que les paramètres standard et les sorties de `calcul_aero`.

## 1. La surcouche `calcul_aero` (PYTHON/modele_aero.py)

### Entrées standard (`PARAMETRES`, toutes obligatoires)

| Paramètre | Sens | Unité | Pris en compte par ce modèle |
|:--|:--|:--|:--|
| `mach` | nombre de Mach | – | tables (Fortran) |
| `altitude` | altitude géopotentielle, atmosphère standard (ISA) | m | pression dynamique, vitesse (efforts, amortissement) |
| `alpha`, `beta` | incidence, dérapage | ° | tables |
| `dl`, `dm`, `dn` | braquages roulis, tangage, lacet | ° | `dm`, `dn` : table des gouvernes ; `dl` : **ignoré** (avertissement si ≠ 0) |
| `ipropu` | propulsion 0 éteinte / 1 allumée | – | table propulsive |
| `pp1`, `pp2`, `pp3` | paramètres propulsifs libres | – | **ignorés** (avertissement si ≠ 0) |
| `p`, `q`, `r` | vitesses angulaires, axes corps FRD | °/s | amortissement (surcouche) |
| `alpha_point`, `beta_point` | dérivées de l'incidence et du dérapage | °/s | amortissement (surcouche) |
| `xg_mm`, `yg_mm`, `zg_mm` | CDG, axes corps **FLU**, en mm | mm | transport des moments (Fortran) |

`xg`, `yg`, `zg` gardent le suffixe `_mm` : le Fortran a lui aussi des `xg, yg, zg`, en
mètres et en **FRD** ; deux colonnes de même nom et de sens différents seraient un piège
(la surcouche refuse d'ailleurs `xg`, `yg`, `zg` dans les paramètres standard).

Plus deux entrées de lot, en arguments de `calcul_aero(df, n_tirage, *, i_disp)` :
`i_disp` (0 nominal, 1 dispersé) et `n_tirage` (nombre de tirages des lois).

### Sorties ajoutées par la surcouche (`completer_sorties`)

- **Atmosphère et vitesse** : `temperature` (K), `pression` (Pa), `rho` (kg/m³),
  `son` (m/s), `vitesse` (m/s), `pdyn` (Pa).
- **Amortissement** (`amortissement.yaml`, `FICHIER_AMORTISSEMENT`) : `clp`, `cmq`,
  `cmap` (Cm_α̇), `cnr`, `cnbp` (Cn_β̇) interpolés en Mach ; leurs contributions
  `dcl_amort`, `dcm_amort`, `dcn_amort` ; les coefficients totaux `cl_tot`, `cm_tot`,
  `cn_tot` (= Fortran + amortissement). Le Fortran n'a pas de dérivées dynamiques : elles
  sont une donnée de la surcouche, déclarée comme telle.
- **Efforts dimensionnels**, axes corps FRD, au CDG : `fx`, `fy`, `fz` (N),
  `mx`, `my`, `mz` (N·m) — à partir des coefficients totaux, `Sref` et `Lref`.
- **Domaine** : `idomai` (entier) et `domaine` (son nom), lus dans `DOMAINES` (écrits
  dans la classe) : 1 subsonique, 2 transsonique, 3 supersonique ; **0 hors domaine**
  (un paramètre hors de `BORNES_PARAMETRES`, ou `ierr ≠ 0`).

`calcul_aero_elementaire` (ce qu'appelle la validation) ne change pas.

## 2. Données hors aéro (`vehicule.yaml`)

Déclarées à part, chacune **facultative** : une section absente ou incomplète est
annoncée par un avertissement et les figures qui en dépendent sont sautées — le script
va au bout.

| Section | Contenu | Sert à |
|:--|:--|:--|
| `configurations` | états de masse : masse, CDG (mm FLU), inerties Ixx/Iyy/Izz, `ipropu` | stabilité, équilibrage, manœuvrabilité, dynamique |
| `gouvernes` | butées `dm`, `dn`, `dl` (°) | braquage à l'équilibre, nz max |
| `structure` | facteur de charge admissible `nz_max` | cartes de manœuvrabilité |
| `propulsion` | poussée, durée, Isp | performances (Δv, Breguet, excès de poussée) |
| `maquette` | CAO (STEP/STL), conventions **cfd-trajcast** (`axe_nez`, `axe_haut`, `unite`, `origine`, `longueur_imposee`) + `x_modele` | silhouette avec CDG et foyer |
| `etude` | grilles : Mach, altitudes, α, β, braquages | toutes les figures |

## 3. Catalogue des figures

Toutes par **cfd-plot** (`batch_plot`, `batch_carto`, `plot_domains`, `ZoomSpec`,
`FoldSpec`, crochets `on_before_save` picklables). SVG + PNG, profil `paper`.

### A. Identité
1. **Carte d'identité** (une planche) : silhouette CAO cotée, CDG de chaque configuration,
   foyer, tableau des chiffres clés (Lref, Sref, masses, CA0, CNα, marges, nz max…).
2. **Domaine** : `idomai` en fonction du Mach (bandes `plot_domains`), boîte de validité.

### B. Coefficients statiques (polaires)
3. CA, CN, Cm vs α par Mach (un fichier par Mach + planche superposée par Mach).
4. CY, Cn, Cl vs β par Mach.
5. **CA0** vs Mach, propulsion éteinte / allumée, bandes de régime, zoom transsonique.
6. Polaire équilibrée Cz–Cx (axes aérodynamiques) avec iso-finesses.
7. Cartes Mach × α de CN, CA, Cm.

### C. Gouvernes
8. ΔCm(δm) par Mach ; efficacité Cm_δm vs Mach ; Cn(δn) — efficacité en lacet.
9. Cartes Mach × δm de Cm (α = 0).

### D. Stabilité statique (silhouette en haut à droite)
10. Cm(α) au CDG de chaque configuration, par Mach.
11. CNα, Cmα vs Mach ; **foyer x_F(M)** avec les CDG ; **marge statique** (calibres) vs Mach.
12. Centre de poussée XCP(α) par Mach.
13. Stabilité de route : Cnβ, CYβ, foyer latéral, marge de route ; effet dièdre Clβ.

### E. Équilibrage (par configuration)
14. δm_eq(α_eq), avec butées : la zone hors butée hachurée.
15. α_eq, CN_eq, Cz_eq, Cx_eq, finesse_eq, nz_eq — par Mach, planche « fold y ».
16. Gain de pilotage dα_eq/dδm et dnz/dδm vs Mach.

### F. Manœuvrabilité
17. **Carte nz_eq max** (Mach × altitude), une vignette par configuration + Δ ; zone où
    l'équilibre n'est pas atteint (butée ou domaine) hachurée « non équilibrable ».
18. Carte α_eq max ; nz max vs Mach à quelques altitudes, nz admissible en trait.
19. Vol en palier (nz = 1) : α et δm requis, carte Mach × altitude.

### G. Stabilité dynamique (inerties)
20. Oscillation d'incidence (mode court) : pulsation propre, amortissement, période ;
    mode de lacet ; constante de temps de roulis — vs Mach, par altitude.
21. Lieu des pôles (plan complexe), coloré par Mach.
22. Cartes Mach × altitude de la pulsation et de l'amortissement.

### H. Performances simples
23. Traînée D(M) aux altitudes, contre la poussée ; excès de poussée (T−D)/(m g).
24. Finesse max et α de finesse max vs Mach.
25. Bilan : Δv de Tsiolkovsky (idéal), portée Breguet de croisière propulsée, distance de
    planée depuis l'altitude à finesse max.

### I. Dispersions (`i_disp = 1`)
26. CA0(M) et Cm(α) avec la bande de dispersion (cfd-dispersion, `hook_dispersion_tableau`).

### J. Synthèse
27. Rapport PDF unique (`cfd_plot.pdf_report`) avec sommaire, et `RESUME.txt`.

## 4. Contrôles

- Chaque figure relue à l'image (pas seulement « le fichier existe ») ; les cartes en
  priorité : niveaux partagés, iso-lignes lisibles, zones hachurées, pas de trou non dit.
- Un test (`tests/test_caracteristique_modele.py`) lance le script en mode rapide et
  vérifie les grandeurs dérivées sur des cas analytiques (foyer, marge, équilibre, pôles).

## 5. Compléments suggérés

- Animation de la polaire équilibrée en fonction du Mach (`cfd_plot.anim`).
- Diagramme d'enveloppe de vol à partir d'un lot de trajectoires (cfd-trajcast `lot`) en
  surimpression sur les cartes de nz max.
- Sensibilité : tornado des coefficients au point de design (±1 σ des lois de dispersion).
- Comparaison à une méthode semi-empirique (DATCOM / Barrowman) en deuxième configuration de
  `configuration_dict` → panneau Δ des cartes.

## 6. Comparer plusieurs modèles

Objectif : mettre côte à côte ce modèle (**la référence**) et d'autres dossiers du type MODELE_AERO,
chacun avec son propre `CARACTERISTIQUE_MODELE/vehicule.yaml`. Sans modèle ajouté, rien ne change :
ni les fichiers écrits, ni leur contenu, ni la durée.

### 6.1 Déclarer

```yaml
comparaison:
  modeles:
    V2: /chemin/MODELE_AERO_V2                # un dossier, un vehicule.yaml, ou {dossier, vehicule, configurations}
  donnees: propres                            # masses, CDG, butées… de chaque modèle ; « reference » : celles d'ici
```

En ligne de commande : `--comparer [NOM=]DOSSIER …` (remplace la liste du YAML), `--sans-comparaison`.

### 6.2 Ce qui est commun, ce qui est propre

| Commun, pris à la référence | Propre à chaque modèle |
|:--|:--|
| grilles (`etude`), type de trajectoire, sections | `calcul_aero`, domaines, dispersions |
| **lref et sref des coefficients** : ceux des autres sont convertis | masses, CDG, inerties, butées, propulsion (`donnees: propres`) |

- Deux modèles qui n'ont pas les mêmes références donnent des coefficients incomparables tels quels :
  la conversion est un préalable, pas une option. Efforts, nz et braquages d'équilibre n'en dépendent pas.
- Les configurations se correspondent par leur nom (`configurations: {PLEIN: DECOLLAGE}` sinon).
- Des masses ou un CDG différents se mélangent à l'écart aérodynamique : le dire, les lister.

### 6.3 Calculer et tracer

Un `Atelier` complet par (configuration × modèle), celui qui sert déjà : mêmes équations, même
équilibrage, son domaine et ses butées à lui. `Atelier` note chaque famille de courbes ou de cartes ; la
comparaison réunit celles de même nom, une source par modèle, et les confie au même `batch_plot`. Les cartes
à deux modèles ont leur panneau d'écart.

Sorties : `SORTIE/COMPARAISON/COMPARAISON.html`, `<CONF>/<section>/…`, `ECARTS.csv`, `COMPARAISON.txt`.

### 6.4 Chiffrer

Par grandeur, sur les points communs : écart max et où, écart relatif, écart type. Les familles dont
l'abscisse est un résultat (δm_eq, nz_eq…) n'ont pas de points communs : tracées, pas chiffrées. Les
points équilibrés chez un seul modèle sont comptés.

### 6.5 Le site

Même moteur : sources « configuration × modèle », choix de la configuration et des modèles, écart à la
référence, cartes d'écart, point de vol avec écarts, données qui diffèrent. `--servir` appelle le bon modèle.

### 6.6 Vérifier

1. Un modèle comparé à sa propre copie : tous les écarts nuls.
2. Le même modèle réécrit avec d'autres lref et sref : écarts nuls après conversion.
3. Une faute connue (CN + 10 %) : retrouvée, bonne grandeur, bon ordre.
4. Deux modules Fortran du même nom chargés ensemble : chacun ses valeurs.
5. Modèle absent ou non conforme : avertissement, la référence est produite quand même.
6. Sans comparaison : sorties identiques, octet pour octet, à celles d'avant.
7. Le tout aussi sous Python 3.9 et Matplotlib 3.5.2 ; site regardé sous Firefox et Chrome.

## 7. Sortie du modèle, temps restant, rapport sans navigateur, figures à soi

Usage visé : `caracteriser.py --site-seul --servir`, choisir et créer ses figures dans le site, exporter le PDF.

### 7.1 Faire taire le modèle (`carac/silence.py`)
`modele.verbose: non` dans vehicule.yaml, ou `--silencieux` (`--verbose` l'emporte). `contextlib.redirect_stdout`
n'attrape que les `print` de Python : un Fortran, un C ou un exécutable appelé écrivent sur le descripteur 1.
On redirige donc les descripteurs 1 et 2 pendant l'appel (import compris), et on vide les tampons avant de les
rendre. Si l'appel échoue, la fin de ce qu'il a écrit est donnée avec l'erreur.

### 7.2 Temps restant (`carac/avancement.py`)
Par section : ce qui est fait (points calculés, figures tracées), ce qui reste, le temps. La prévision vient d'une
**répétition** : les mêmes sections avec un modèle fictif, sans tracer, en quelques secondes. Elle donne le nombre
de points et de figures sans historique à tenir ; la cadence est mesurée sur le vrai modèle. Un gros appel d'un
modèle lent est découpé : sans cela, rien ne bouge pendant plusieurs minutes.

### 7.3 Le PDF sans le navigateur (`carac/rendu.py`, `carac/rapport.py`)
Le site décrit ses vues en données (`80_description.js`) ; Python les redessine avec cfd-plot et écrit le PDF avec
Matplotlib. `POST api/figure` (une vue, svg/png/pdf) et `POST api/rapport` (→ `SORTIE/RAPPORT.pdf`) quand le site
est servi ; sinon `RAPPORT.json` puis `--rapport`. L'impression du navigateur reste, avec les figures du site.

### 7.4 « Créer une figure » dans chaque section qui a des courbes
Ordonnée : tous les coefficients par groupe, grisés s'ils sont nuls. Abscisse : une des 19 entrées. Une courbe par
valeur d'une autre entrée (deux au plus), les autres entrées fixes, une ou plusieurs configurations. Une figure
créée est une famille comme les autres (écart, commentaire, rapport, valeurs), gardée avec les notes.

### 7.5 Copier, palettes
Sous chaque vue : copier les valeurs, copier l'image, CSV, SVG, PNG, figure cfd-plot — légende et titre compris,
cartes aussi. Palettes de courbes et de cartes (`report/palettes.py`, une seule source pour le site et les figures),
gardées dans l'adresse de la vue donc dans le rapport ; les figures de SORTIE/ suivent `figures:` de vehicule.yaml.

### 7.6 Vérifier
Python 3.12 et 3.9 / Matplotlib 3.5.2 ; un Fortran bavard, un `print`, un exécutable ; site regardé sous Firefox et
Chrome ; PDF regardé page à page ; sans option nouvelle, figures identiques à celles d'avant.

## 8. Équilibrage à plusieurs plages, facteur de charge aérodynamique, panneaux, page de garde

### 8.1 Axes aérodynamiques et facteur de charge (correction)
`Cx`, `Cz` étaient calculés dans le plan d'incidence seul (β ignoré dans `Cx`). Ils deviennent les coefficients
du **repère aérodynamique** (x_a selon la vitesse, z_a dans le plan de symétrie de la vitesse), avec α et β :

    Cx = CA·cosα·cosβ − CY·sinβ + CN·sinα·cosβ      (traînée, > 0 vers l'arrière)
    Cy = CA·cosα·sinβ + CY·cosβ + CN·sinα·sinβ      (force latérale aérodynamique, colonne `Cy_aero`)
    Cz = CN·cosα − CA·sinα                          (portance, > 0 vers le haut)

et `nz = Fz_aéro/(m·g0) = q·S·Cz/(m·g0)` partout : `nz_eq`, `nz_eq_max` (le max de **Cz_eq**), le palier
(`Cz_requis = m·g0/(q·S)`), le gain dnz/dδm, la page « point de vol ». La poussée n'entre pas dans nz
(facteur de charge aérodynamique), dit dans les notes. Test : formules contre une rotation de repère explicite,
`nz = 1` au palier relu par le modèle.

### 8.2 Plusieurs incidences d'équilibre : plages, ruptures, coupe
- `equilibre.plages(eq)` : les intervalles d'α **tenus** (équilibre, dans les butées, dans le domaine) par
  (configuration, Mach, altitude) ; bilan « M 0,95 : 0 à 10°, puis 20 à 30° » et `plages_equilibre_<CONF>.csv`.
- Les courbes dont l'abscisse est un résultat (δm_eq, Cx_eq, nz_eq) sont tracées **dans l'ordre de α** et
  **coupées** entre deux plages (`equilibre.rompre`, ligne NaN) : jamais un trait à travers une zone sans équilibre.
  cfd-plot : clé `keep_order` d'une configuration de `batch_plot` (ordre de la table, pas de tri par abscisse).
- `etude.plage_equilibre: toutes | principale` : « principale » = la plage qui contient l'α tenu le plus proche
  de 0, la seule qu'une fusée rejoint sans traverser de zone non équilibrable. Les autres points deviennent
  `Equilibre = NON` (blocage « hors de la plage principale ») : nz max, palier, finesse max en découlent.
- `figures.coupes: {alpha: [de, a], nz_eq: [null, 8], …}` : toute famille (courbes, cartes, site) dont cette
  colonne est l'abscisse, un axe de carte ou une condition est coupée à ces bornes. Figures seulement.
- Site : « Couper » (bornes tapées, `cx=a,b`, aussi `cy` sur les cartes) et, sur une famille d'équilibre en α,
  « Plage principale ». Les données hors coupe disparaissent (valeurs, CSV, rapport), à la différence du zoom.

### 8.3 Iso-q∞ sur les cartes Mach × altitude
nz_eq,max = q∞·S·Cz_max/(m·g0) et Cz_max varie peu avec le Mach : les iso-nz suivent les iso-q∞. Crochet
`habillage.IsoPression` (fines lignes grises tiretées étiquetées « q = 50 kPa ») sur les cartes nz max, palier,
Breguet ; le site les trace aussi (`iso_q` de la famille, rendu cfd-plot compris).

### 8.4 Planche de contrôle de l'équilibre (`E_EQUILIBRE/08_CONTROLE`)
Par configuration et Mach, trois panneaux superposés, abscisse α commune :
1. Cm(α) pour chaque δm de `braquage_polaires`, trait Cm = 0, **chaque passage par zéro marqué** ;
2. CN(α) pour ces δm et CN_eq(α) en trait épais : les marques (α_k, CN(α_k, δm_k)) tombent sur CN_eq ;
3. δm_eq(α), butées, et les marques (α_k, δm_k) : elles tombent sur la courbe — le contrôle visuel.
Traits verticaux (`cfd_plot.add_reference_lines`) aux α_k à travers les trois panneaux ; plages sans
équilibre grisées. `equilibre.croisements` (interpolation linéaire des changements de signe) est testé.
Site : genre `controle`, mêmes trois graphiques (configuration, Mach), au rapport comme une mosaïque.

### 8.5 Polaires en nz_eq : le point nz = 1
Section F, `05_EN_FACTEUR_DE_CHARGE` : à nz = 1, chaque courbe est marquée et sa valeur écrite, et un
cartouche « à nz = 1 » donne la valeur par courbe (comparaison de configurations). Crochet
`habillage.ValeurA`, et dans le site un tableau « à nz = 1 » sous la courbe et les points marqués.

### 8.6 Panneaux dans le site, puis dans le rapport
Vue courbes : une condition « en panneaux » (`pan=mach`, valeurs `v.mach=…`, quatre réparties par défaut),
l'autre superposée (`par=dm`) : une mosaïque, même échelle y. Le rapport (navigateur et PDF cfd-plot) la
reprend telle quelle (bloc `mosaique`).

### 8.7 Page de garde
`site.image_plans` : planche trois vues (profil, dessus, face) et isométrie de la CAO, cotée (longueur hors
tout, diamètre du corps, envergure), CDG des configurations sur le profil. Sur la garde du PDF (rapport.py) et
de l'impression navigateur (`plans` dans les données ; l'isométrie seule si absente).

### 8.8 Vérifier
Tests unitaires (repère aéro, nz, plages, rupture, croisements, coupes, keep_order, IsoPression, ValeurA,
plans), tests JS (panneaux, coupe, plage principale, croisements), suite complète ; un modèle externe à
pitch-up (deux plages) lancé de bout en bout et ses figures regardées ; site regardé sous Chrome headless ;
PDF regardé ; A3, README, INTERFACE, 09_SITE_ANALYSE mis à jour.

**État (2026-12-17) : fait.** Vérifié : suites Python et JS (45/45), cfd-plot, ruff ; mypy sans erreur nouvelle
(hors `import-untyped` de `cfd_validation`, déjà présent ailleurs dans le dossier). Le modèle à pitch-up a révélé
un défaut, corrigé et couvert par un test de bout en bout (`test_pitch_up_deux_plages_plage_principale_de_bout_en_bout`) :
les plages écartées étaient rangées dans `DataFrame.attrs`, que `pd.concat` compare ; elles sont maintenant
gardées par l'atelier.

## 9. Point d'application, marge en incidence, points de vol, iso-lignes, Word (2026-12-18)

Ordre de travail : 9.1 → 9.9 ; chaque point avec ses tests, puis contrôle visuel des figures, du site, du PDF et du Word.
Règle inchangée : une clé absente de `vehicule.yaml` = comportement d'avant ; une donnée fausse = avertissement, jamais un arrêt.

### 9.1 « rgb(…) is not a valid value for color »
Le site décrit ses couleurs en CSS ; `rendu.py` ne les convertissait que pour les points et les cartes. Un seul
convertisseur (`rgb()`, `rgba()`, `#rgb`, noms), appliqué à **toutes** les couleurs, repli gris si illisible.

### 9.2 Pied de figure : point d'application et entrées constantes
`carac/parametres.py` lit dans les tables de chaque famille les entrées du modèle qui ne bougent pas (19 entrées) et
compose deux lignes en petit, sous le cadre (crochet `habillage.Pied`, courbes et cartes ; planches faites à la main) :
« Moments réduits au CDG : x_G = −3 650 mm (Décollage)… » sur toute figure de moment, et « Entrées constantes : … ».
Les mêmes textes vont au site, au PDF et au Word. Une table sans les 19 entrées (dérivées) les reçoit de l'atelier.

### 9.3 Centre de poussée en calibres
`mdx_cp = −(x_CP − x_G)/L_ref` (= −Cm/CN), positif quand la poussée s'applique derrière le CDG ; première grandeur
de la famille, x_CP en m gardé à côté.

### 9.4 Marge statique et foyer **en incidence**
Avant : une différence centrée à α = 0 seulement (± 0,5°), une valeur par Mach, aucune moyenne. Elle reste la valeur
de référence (domaine linéaire), désormais nommée « à α = 0 ». En plus :
- locale : `−(∂Cm/∂α)/(∂CN/∂α)` à chaque α, braquage fixé (point neutre manche bloqué) → `x_F(α)`, marge(α), carte Mach × α ;
- à l'équilibre : la même pente prise au point équilibré (δ maintenus) ;
- bilan : marge à α = 0, minimum local et où, avertissement si elle s'annule en incidence.
`etude.pas_derivee` (défaut 0,5°) : demi-largeur de la différence centrée. Pas de valeur où ∂CN/∂α ≈ 0.

### 9.5 Points de vol d'une configuration
`configurations.<C>.points_de_vol: [{nom, mach, altitude}]` → section J : polaires en α, en δm, équilibre en α, à ce
point seulement ; table des chiffres clés. Repérés sur les cartes Mach × altitude (symbole et nom) et Mach × α (trait).

### 9.6 Iso-lignes et échelle des cartes
`figures.isolignes: {nz_eq_max: [2, 5]}` et `figures.echelles: {nz_eq_max: [0, 10]}`. Site : liste d'iso-lignes,
bornes et nombre de bandes de l'échelle, « ajuster à la vue ».

### 9.7 Rapport par section
Le panier est rangé par section dès l'ajout ; ↑↓ dans la section, et sections déplaçables.

### 9.8 Orthographe
Hors ligne : correcteur du navigateur (`spellcheck`, `lang=fr`), correcteur de Word (langue fr-FR dans le document), et
un relecteur intégré (typographie, accents et fautes courantes du domaine) qui **propose**, sans rien changer seul.

### 9.9 Export Word
`carac/word.py` : .docx écrit avec la bibliothèque standard (`zipfile`, XML) — ni python-docx ni wheel ; docx2python ne
fait que lire. Styles Titre 1/2, Légende, Normal ; tableaux natifs ; figures 300 dpi ; légendes numérotées (champ SEQ) ;
sommaire (champ TOC) ; en-tête et pied. `POST api/word`, `--rapport X.json --format docx`.

État au 2026-12-18 : §9 fait en entier, testé (`tests/test_caracteristique_modele.py`, `tests/caracterisation_js/`).
