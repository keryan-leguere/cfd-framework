# Inspection du modèle — la page HTML

L'inspection n'est **pas un contrôle** : rien n'y est jugé. C'est le support
pour *voir* ce que les contrôles vérifient : chaque table déclarée, ses
consignes, ses conditions de lecture, ses lois de dispersion, et ce que les
tests déjà passés en ont dit.

Le livrable officiel (rapport sur gabarit imposé) viendra à part. Il reposera
sur les mêmes pièces que l'inspection.

## 1. Produire la page

```python
from cfd_validation import ecrire_inspection

ecrire_inspection(
    declarer_tables(modele),                    # les TableReference des tests de table
    "SORTIE/INSPECTION/inspection.html",
    lois="PYTHON/3_DONNEES/lois_dispersion.yaml",  # facultatif
    libelles=LIBELLES,                          # facultatif, mathtext accepté
    verifications=[                             # facultatif : dossiers de sortie de contrôles
        "VALIDATION/01_LECTURE_TABLES/SORTIE/RUN_VALIDATION",
        "VALIDATION/02_BORNES_TABLES/SORTIE/RUN_VALIDATION",
        "VALIDATION/03_INTERPOLATION_TABLES/SORTIE/RUN_VALIDATION",
    ],
    metadonnees={"code": "…", "module": "…"},
)
```

Sur l'exemple : `python OUTILS/inspecter_modele.py`, ou la cible CMake
`inspection`. Le script relit par défaut la dernière campagne
(`VALIDATION/<TEST>/SORTIE/RUN_VALIDATION`), si elle existe.

La page est **un seul fichier**. Le gabarit, le style, les scripts et les
données y sont inlinés. Elle n'a besoin ni de réseau ni de serveur, et
s'ouvre en `file://` dans Firefox comme dans Chrome. On la copie seule sur un
poste isolé. Les scripts sont classiques (pas de modules ES) : Firefox refuse
`import` en `file://`.

`date=` fixe la date affichée et rend le fichier reproductible octet pour
octet (testé).

## 2. Ce que la page montre

**Vue d'ensemble.** Elle contient l'identification du code, les contrôles
relus (verdict, date, dossier) et un tableau de toutes les tables. Pour
chaque table, ce tableau donne :

- les axes et leur nombre de nœuds ;
- l'étendue des valeurs ;
- les conditions de lecture et les entrées fixées ;
- la loi de dispersion ;
- les badges des contrôles ;
- le nombre de nœuds « à regarder ».

**Une table, trois onglets.**

- **Coupe** : la table le long d'un axe au choix, une courbe par nœud d'un
  second axe, les autres axes fixés.
  - Les axes fixés se règlent par un curseur sur les nœuds, ou par une valeur
    libre. Une valeur libre entre deux nœuds est interpolée, et les points
    deviennent creux.
  - Au-delà des bornes (±10 % de l'étendue), la consigne déclarée est
    appliquée : zone grise « Saturé » / « Extrapolé », courbe en tirets.
    Un côté `inatteignable` ou non déclaré n'est pas prolongé : la page
    n'invente pas ce que le code ferait.
  - Un axe en valeur absolue (`absolus`) est montré des deux côtés, la moitié
    négative teintée « Miroir : lue en |β| ».
  - Une condition de lecture sur l'abscisse (`mach > 0.8`) hachure la zone où
    le code ne lit pas la table. Sur l'axe des courbes, elle estompe les
    courbes non lues, marquées « (non lue) » dans la légende. Sur un axe fixé,
    elle déclenche un avertissement.
  - Avec une loi, une bande de dispersion au choix : ±1σ, ±2σ, ±3σ ou support.
  - Le survol d'un point donne ses coordonnées et sa valeur exacte (le plus
    court qui la relise). Les valeurs aux nœuds se copient en TSV.
- **Grille** : la table en tableau numérique coloré (lignes × colonnes au
  choix, les autres axes sur des nœuds).
  - Les couleurs sont centrées sur 0 quand la table change de signe.
  - Un cadre orange marque un nœud à regarder, un cadre rouge une lecture en
    échec.
  - Un clic ouvre la coupe à ce nœud.
- **Détails** :
  - les axes (dans l'ordre des indices Fortran), leurs pas, leurs consignes et
    leurs grilles ;
  - la sonde, la relation `vers_entrees` (nom et première ligne de sa
    docstring), les entrées fixées ;
  - la tolérance et sa justification ;
  - l'empreinte SHA-256 ;
  - les nœuds à regarder ;
  - le détail de chaque contrôle : nœuds en échec de la lecture, faces des
    bornes (consigne contre comportement observé), groupes de l'interpolation.

**Lois de dispersion.** Pour chaque coefficient :

- la table de ses deux composantes (type, M, ET, σ déclaré = ET/2, σ de la loi
  elle-même, support) ;
- le facteur effectivement appliqué selon la convention ;
- les deux densités, avec les traits ±kσ.

**L'état de la vue est dans l'URL** (`#page=table&t=DCMG&x=alphat&p.dm=10`).
Un lien montre exactement ce qu'on a regardé, et une vue se capture en
navigateur sans tête :

```bash
google-chrome --headless=new --window-size=1500,1000 --virtual-time-budget=3000 \
  --screenshot=vue.png "file://$PWD/inspection.html#page=table&t=CX&bande=2"
```

## 3. Ce qui est calculé, et où

| Où | Quoi |
|---|---|
| `core/lois.py` (math, NumPy) | Les six familles : moments, support, densité, et le facteur `a + b·FE` de chaque convention |
| `core/singularites.py` | Les nœuds à regarder (§4) |
| `data/lois.py` | La table de lois (dict ou YAML `{convention, lois}`), vérifiée, sans cfd-dispersion |
| `data/verifications.py` | La relecture des `resume.json` et des CSV de résultats |
| `engine/inspection.py` | Le dictionnaire que lit la page (JSON strict, NaN → `null`, ±∞ → ±1.797e308) |
| `report/inspection.py` | L'assemblage HTML ; mathtext → HTML (`$\alpha_T$` → α<sub>T</sub>) |
| `report/inspection_web/js/` | `00`–`40` sans DOM (testés sous node), `90_main.js` l'interface |

La page ne recalcule que ce qui dépend du regard :

- une coupe ;
- une valeur entre deux nœuds ;
- la bande à une abscisse.

**L'interpolation de la page est celle de l'oracle des tests de bornes**
(`core/bornes.interpoler`) : Σ Π (1 − t | t)·V sur les 2ᵈ coins, t borné du
côté `sature`. Elle est comparée à l'oracle sur 400 points tirés en 3D,
consignes mixtes comprises (rtol 1e-13), et rend les nœuds au bit près
(`test_interpolation_js_contre_oracle`). Une seule différence, voulue : un
coin de poids nul ne propage pas son NaN dans la page, alors que l'oracle le
propage.

**La bande de dispersion** du coefficient c′ = B + F·c suppose biais et
facteur indépendants :

- moyenne : μ_B + μ_F·c ;
- écart-type : σ = √(σ_B² + σ_F²·c²) ;
- support : [B_min + min(F_min·c, F_max·c), B_max + max(…)].

Le support est infini dès qu'une composante est gaussienne non tronquée. Une
corrélation déclarée dans le YAML est relevée, mais pas montrée. La page le
dit.

**σ déclaré et σ de la loi.** `ET` est une demi-étendue : σ = ET/2 est celui
de la gaussienne déclarée. Pour les types 5 et 6, tronqués à ±3σ et ±2σ,
l'écart-type réel est plus petit, `σ·√(1 − 2kφ(k)/(2Φ(k) − 1))`. La table des
lois donne les deux. Ce sont le second et le support que la bande utilise.
Moments, support et densité sont comparés à OpenTURNS (`TruncatedNormal`,
`Uniform`, `Normal`) quand cfd-dispersion est installé
(`test_composante_contre_openturns`).

## 4. Les nœuds « à regarder »

Ce n'est pas un verdict. C'est une liste classée, qui fait remonter une faute
de saisie : `3.478` pour `0.3478`, un signe perdu.

- **Résidu.** Le long d'un axe, chaque nœud intérieur est comparé à la droite
  de ses deux voisins (grille non uniforme prise en compte). Il est rapporté
  au résidu médian de la table selon cet axe, avec un plancher de 1e-4 ×
  l'étendue des valeurs. Sans ce plancher, une table linéaire, ou nulle sur
  des plans entiers comme un incrément de gouverne, ferait crier chaque
  arrondi.
- **Minimum sur les axes.** Une faute écarte le nœud dans *toutes* les
  directions. Une vraie raideur, comme le pic transsonique d'un CX, ne
  l'écarte que selon Mach et reste régulière selon alpha. Le score est le plus
  petit des scores des axes où le nœud est intérieur. Le seuil par défaut est
  10 (`seuil_singularites=`).

Mesures sur les dix tables aérodynamiques de MODELE_AERO (hors amortissement), avec un nœud fauté tiré au hasard :

| | |
|---|---|
| Faux positifs sur les tables saines | 1 (DCXB, score 10.7) |
| Valeur ×10 trouvée | 8 fois sur 10 |
| Signe perdu trouvé | 8 fois sur 10 |
| Décalage de 10 % de l'étendue trouvé | 3 fois sur 10 |

Les premiers essais, avec un score par axe sans minimum, signalaient des
centaines de nœuds de DCMG (320 pour l'un d'eux) et la bosse en Mach de chaque
coefficient.

**Angle mort.** Un nœud au bord d'un axe n'est jugé que par les autres axes.
Un coin, au bord de tous, ne l'est jamais. Un résidu extrapolé depuis les
deux voisins intérieurs a été essayé : sa dispersion naturelle relève
l'échelle, et il fait perdre plus de fautes qu'il n'en trouve.

## 5. Résultats des contrôles

Tout `resume.json` est accepté. Un contrôle sans détail par table (formules,
dispersion, intégration) donne son verdict seul. Les trois tests de table sont
reconnus à leur contenu (`faces`, `groupes`, `identiques`), pas à leur
identifiant, que chaque projet choisit.

- **Lecture** : les nœuds en échec sont relus dans `RESULTATS/<TABLE>.csv`.
  La colonne `noeud` donne le rang du nœud dans l'ordre Fortran. La page en
  garde un par nœud (le plus grand écart) et le nombre d'appels en échec, à
  concurrence de 200 nœuds.
- **Bornes** : pour chaque face, la consigne, le comportement observé, les
  points et les échecs.
- **Interpolation** : pour chaque groupe, le comportement observé et les
  mailles en échec.

**Version de la table.** Chaque table jugée porte l'empreinte `sha256_table`
du contenu jugé. La page la compare à celle de la table qu'elle montre (même
fonction, `engine/environnement.empreinte_table`). Des résultats obtenus sur
une autre version sont montrés, marqués ≠, avec un avertissement en vue
d'ensemble. Un écart d'un ULP suffit (testé). Une table jugée mais absente des
déclarations est nommée : sur l'exemple, `DCXB_NEG`, avant que DCXB passe en
`absolus`.

## 6. Sûreté du fichier

Les données sont intégrées en JSON dans `<script type="application/json">`,
chaque `<` écrit `<`. Une description contenant `</script>` ou `<!--` ne
peut donc pas fermer la balise. Un script qui contiendrait `</script` est
refusé à l'assemblage. Tout texte venu des déclarations est échappé avant
d'entrer dans le DOM. Ce que vérifient les tests :

- la page ne référence aucune ressource réseau (`src`/`href` en `http`) ;
- tous les scripts du dossier sont inlinés (`test_scripts_tous_inlines`).

## 7. Tests

- `tests/test_inspection.py` : lois (contre OpenTURNS), relecture des lois,
  nœuds à regarder (fautes trouvées, raideur selon un seul axe ignorée,
  angle mort), modèle JSON, relecture d'une vraie campagne (les trois tests de
  table sur un code factice qui lit faux un nœud), page (sûreté,
  reproductibilité), suite JS sous node et comparaison à l'oracle.
- `tests/inspection_js/executer.js` : `node tests/inspection_js/executer.js`
  (formatage, indices Fortran, interpolation et consignes, graduations, bande,
  SVG sans NaN et texte échappé).
- `tests/test_modele_aero.py::test_inspection_du_modele` : le script sur le
  Fortran compilé (quinze tables, 5 250 nœuds de DCMG, huit lois rattachées).
