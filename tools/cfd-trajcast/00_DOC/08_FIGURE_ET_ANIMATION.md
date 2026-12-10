# Vue d'ensemble : figure paper, animation sans rendu, NED local

La vue d'ensemble existe sous quatre formes, de la plus légère à la plus lourde :

| Sortie | Commande | Dépendances | Pour |
|---|---|---|---|
| **Figure paper** (PDF, SVG, PNG net en 4K) | `cfd-trajcast ensemble CONFIG` | Matplotlib + cfd-plot | un article, un rapport |
| Schéma SVG maison | `… ensemble CONFIG --schema` | aucune | quand cfd-plot manque (repli automatique) |
| **Vidéo sans rendu 3D** (figure animée) | `… ensemble CONFIG --video --sans-rendu` | Matplotlib + cfd-plot + ffmpeg | une machine sans GPU ni OpenGL |
| Vidéo rendue (PyVista) | `… ensemble CONFIG --video` | VTK + EGL ou X | une présentation |

Depuis Python : `VueEnsemble.figure(base)`, `.svg(chemin)`, `.animer(chemin)`, `.rendre(chemin)`.
`01_EXEMPLE/vue_ensemble.py` (`--sans-rendu`) les montre toutes.

## 1. Repère : NED classique ou NED local

`vues.<nom>.repere` (vue `mode: ensemble`) :

- `ned` : NED classique, origine de la trajectoire. Un vol qui part de 1 500 m
  d'altitude commence à Bas = −1 500 m.
- `ned_local` (défaut) : le **même** NED, origine **verticale** au point de départ : Bas = 0 au
  départ. Nord et Est ne sont pas décalés. L'axe s'intitule « Bas local (m) ».

Dans les deux cas, les figures restent en NED classique : axes Nord, Est, Bas, Bas
positif vers le sol, donc des valeurs négatives au-dessus du sol. Le repère vaut pour les
quatre sorties : `core/camera.origine_ensemble` donne le décalage et
`boite_ensemble(…, origine=)` en tient compte.

**Plan horizontal** (`vues.<nom>.plan`). C'est le plancher de la boîte : il en couvre toute la
base et porte la trace horizontale du vol. `auto` (défaut) le pose au point le plus bas du
vol, soit Bas = 0 en NED local pour un vol qui part du sol. `sol` le pose à
`style.sol.altitude`, et un nombre à cette cote de l'axe Bas. Il ne passe jamais au-dessus
du vol. Les bornes de la boîte suivent le vol à 5 % près au lieu d'être arrondies à la
graduation suivante, ce qui laissait jusqu'à un pas de vide de chaque côté.

La maquette agrandie autour de son centre passerait sous ce plan au départ. Elle glisse
donc le long de son axe, juste assez pour y poser son culot (`core/camera.glisser_sur_plan`),
et revient exactement sur le vol dès qu'elle a pris assez de hauteur.

## 2. Figure paper

```bash
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml                       # 12 cm, pdf + svg + png
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --largeur-cm 8.5 --formats pdf --projection persp
```

Ce qui la rend publiable :

- **Le style `paper` de cfd-plot** : TeX Gyre Termes, cadre et graduations noirs,
  graduations rentrantes. Elle se lit comme les autres figures du rapport.
- **Proportions vraies.** La boîte est proportionnelle aux étendues
  (`cfd_plot.true_proportions`) et aucun axe n'est étiré. Un vol de 7 km de haut pour 2 km
  de portée donne une figure haute.
- **Projection orthographique** par défaut : une distance se lit pareil au premier plan
  et au fond. `--projection persp` reprend la perspective de la vidéo (angle `champ`).
- **Image non miroir.** Tracé en x = Est, y = Nord, z = Bas avec l'axe z inversé : le
  trièdre affiché (Est, Nord, Haut) est direct. Avec Nord en x, l'image serait le miroir
  du vol, et un virage à droite s'y lirait à gauche
  (`tests/test_figure_ensemble.py::test_image_non_miroir`).
- **La boîte d'abord.** Textes et légende ont une taille fixe, en points ; la boîte prend
  tout le reste. La légende va à droite d'un vol haut et dessous, sur plusieurs colonnes,
  pour un vol long : du côté qui laisse la plus grande boîte. `--largeur-cm` est la largeur
  du fichier, légende comprise. La hauteur suit le vol, jusqu'à `--hauteur-max-cm`
  (défaut : 1,7 fois la largeur) ; au-delà, c'est la figure qui devient plus étroite.
- **Graduations posées par le paquet** (`engine/artistes_ensemble.Graduations`). Matplotlib
  écarte nombres et titres en proportion des côtés de la boîte : sur un vol long, « Bas (m) »
  partait à plusieurs centimètres de son axe et les nombres se chevauchaient. Ils sont
  maintenant mesurés et posés à distance fixe de l'arête. Les nombres sont en français :
  espace fine pour les milliers, vrai signe moins, virgule décimale.
- **PNG net en plein écran 4K.** La résolution est d'au moins 600 points par pouce, et
  monte (1 200 au plus) jusqu'à ce que l'image atteigne 3 840 × 2 160 dans un sens. À
  300 ppp, une figure de 14 cm faisait 1 640 pixels, flous une fois agrandis. Pour un
  document, préférez le PDF ou le SVG.
- **Événements.** Couleur Okabe-Ito et forme de marqueur propres à chacun : la figure
  se lit aussi en noir et blanc. Ils sont nommés dans la légende avec leur instant
  (« Apogée (40,6 s) »), au lieu d'étiquettes flottantes qui se chevauchent. Le marqueur est
  petit et posé **à côté** du vol, relié par un trait fin, là où il ne couvre ni la maquette
  ni un autre marqueur (`engine/etiquettes.placer`). Un fil à plomb pointillé relie le vol
  au plan horizontal.
- **Maquette.** Agrandie (facteur dans la légende), ombrée en gris (Lambert à deux faces :
  l'orientation des faces d'un STL n'est pas garantie). Par défaut, elle est posée aux
  événements, sauf deux poses à moins d'une maquette l'une de l'autre (Mach 1 et fin de
  propulsion).
- **Pas de titre.** Il appartient à la légende de l'article. Le rapport terminal propose
  le texte de cette légende (repère, poses, agrandissement, projection).

Aucun glyphe ne manque : les tests font des avertissements Matplotlib des erreurs.

## 3. Vidéo sans rendu 3D

```bash
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --video --sans-rendu --apercu   # 540p, 15 ips
cfd-trajcast ensemble CONFIG_ENSEMBLE.yaml --video --sans-rendu --duree 20
```

C'est la figure elle-même, animée par `cfd_plot.anim` :

- la trajectoire se trace au fil du vol, le reste en gris clair ;
- la maquette la parcourt avec son attitude ;
- les marqueurs des événements apparaissent quand ils sont atteints ;
- un panneau à droite donne l'instant, l'altitude, la vitesse et la liste des événements,
  grisés tant qu'ils ne sont pas passés.

Cadence, durée ou vitesse et **ralentis** viennent de la section `video`, comme pour la
vidéo rendue (`core/temps.instants_de_vol`) ; `--ips N` impose la cadence.

**Format automatique** (`resolution: auto`, le défaut de la vue `ensemble`) : l'image
tient dans `video.resolution` et s'ajuste à son contenu, mesuré une fois avant la première
image. Un vol haut garde la hauteur et perd de la largeur : le vol de référence (7 km de
haut, 2 km de portée) donne 906 × 1080 au lieu d'un 1920 × 1080 aux deux tiers vide. Un vol
long garde la largeur et perd de la hauteur (la moitié au plus). `resolution: video` (ou un format imposé) reprend la mise en page fixe.

**Processus** : `-j` (défaut −2, tous les cœurs sauf un). Chaque image ne dépend que de son
instant ; l'animation se fabrique par tronçons dans des processus séparés, recollés sans
réencodage, la seconde de pause finale ajoutée au dernier tronçon seulement.

## 3 bis. Vidéo rendue (PyVista) : décor 2D et suréchantillonnage

La vue d'ensemble rendue ne doit plus rien au texte de VTK, qui écrivait « -8000 » dans
une police fixe et, avant VTK 9.6, en texte 3D flou. `engine/decor_ensemble.py` projette
la boîte graduée avec la caméra du rendu (`CameraEcran`) et dessine en 2D, à la
française (vrai moins, espace fine, virgule) : graduations sur les arêtes de la
silhouette, titres d'axes le long de l'arête (de bas en haut pour la verticale),
un point discret par événement et son étiquette à côté, reliée par un trait fin et placée
hors de la silhouette de la maquette, et la note « Maquette agrandie × N ». Un axe trop
court pour quatre graduations reçoit des graduations intermédiaires (`valeurs_graduees`).

La scène est rendue **suréchantillonnée** — ×2 en 1080p, ×3 en 540p, ×4 en dessous —,
décor posé à cette taille puis moyenné par blocs : traits et textes anticrénelés, quel
que soit `style.antialiasing` (la scène est légère). Les épaisseurs de trait et les corps
de texte sont proportionnels à la taille de l'image (`unite`).

Format automatique et télémétrie : comme l'animation, la vue d'ensemble seule prend la
largeur que demande le vol, ou la hauteur s'il est long (`taille_naturelle`) ; la bande de télémétrie fait la moitié
de la hauteur en largeur, à droite. Pas de logo dans la vue d'ensemble seule
(`VueEnsemble.rendre(..., logo=True)` le remet) ; le titre de l'étude rétrécit pour tenir
dans la vue au lieu de déborder sur la télémétrie.

Ni OpenGL ni GPU : c'est la sortie à utiliser quand `cfd-trajcast diagnostic` ne trouve
aucune fenêtre de rendu. Les images vont directement de Matplotlib à ffmpeg, sans PNG
intermédiaire (`cfd_plot.anim.Mp4Stream`). ffmpeg est cherché dans
`$CFD_PLOT_FFMPEG`, puis sur le `PATH`, puis dans la roue `imageio-ffmpeg`, qui est déjà
une dépendance de cfd-trajcast. Comptez environ 70 ms par image en 540p sur un portable et
par processus.

## 4. Dépendance à cfd-plot

`engine/figure_ensemble.py` est le seul module qui importe cfd-plot
(règle vérifiée dans `tests/test_architecture.py`). Sans cfd-plot, la figure et
l'animation lèvent `ErreurFigure` avec la commande d'installation, et
`cfd-trajcast ensemble` se replie sur le schéma SVG maison en le signalant.
