# Lots de trajectoires : lecture et analyse

Un **lot** est un ensemble de trajectoires décrites par leurs **conditions de vol** seulement
(temps, Mach, altitude, incidence, dérapage, roulis aérodynamique, braquages, colonnes libres),
sans position ni attitude. Le rendu vidéo ne s'en sert pas : il garde sa règle (une
`Trajectoire` sans attitude est refusée). Le lot est l'entrée de l'analyse ci-dessous et de la
partie 3 de cfd-doe (`cfd-doe vol`), qui importe `cfd_trajcast.data.lot`.

Le lot ne demande que le cœur du paquet : `pip install -e .` suffit, l'extra `[rendu]` n'est
pas nécessaire. Les figures demandent cfd-plot.

```bash
cfd-trajcast lot LOT.yaml [--csv LOT_A_PLAT.csv]     # lire, contrôler, résumer
cfd-trajcast lot --proposer 'TRAJECTOIRES/*.csv'     # deviner la section lot: d'après l'en-tête
cfd-trajcast analyser LOT.yaml [-v] [--sortie DIR] [--formats svg pdf png] [--sans-figures]
```

Codes de retour : 0 lot lisible, 1 entrée illisible, 2 contrôle en erreur (φa incohérent, par
exemple). Le lot d'exemple est dans `src/cfd_trajcast/01_EXEMPLE/LOT.yaml` : 24 tirs figés, un
par fichier.

## 1. Section `lot:`

Elle se place dans un YAML à elle seule, ou dans un fichier plus grand (cfd-doe la lit depuis
`VOL.yaml`). Les chemins sont relatifs au YAML, et une clé inconnue est refusée.

```yaml
lot:
  fichiers: TRAJECTOIRES/*.csv        # motif glob, ou liste de motifs
  tirs_concatenes: true               # plusieurs tirs par fichier, mis bout à bout
  # colonne_tir: run_id               # … ou une colonne qui les distingue (exclusif)
  colonnes:                           # rôle → nom de la colonne dans le CSV
    t: time
    mach: Mach
    altitude: Altitude
    alpha: alpha
    beta: beta
    phia: phi                         # facultatif : contrôlé contre φa(α, β)
    DL: dl                            # braquages : facultatifs
    DM: dm
    DN: dn
  unites: {t: s, altitude: m, angle: deg}
  autres: {NPR: info, PARA1: info}    # colonnes libres : axe ou info
  evenements:                         # facultatif, une seule des trois formes
    seuils:
      - {nom: Fin de propulsion, maximum: mach}
      - {nom: Séparation, condition: "NPR < 1.05"}
    # fichier: evenements.csv         # colonnes tir, t, nom (ou t, nom : tous les tirs)
    # colonne: phase                  # libellé de phase à chaque instant
  phases: [propulsé, balistique]      # facultatif : noms des phases entre événements
  jusqu_a: null                       # événement qui clôt le domaine utile
  tolerance_phia: 0.5                 # écart toléré entre φa lu et φa(α, β), en degrés
```

| clé | rôle |
|---|---|
| `fichiers` | Les CSV (séparateur deviné). Obligatoire. |
| `tirs_concatenes` | Un fichier contient plusieurs tirs écrits l'un après l'autre, chacun avec son temps croissant. **Un nouveau tir commence là où le temps recule.** Un temps manquant ne coupe pas. Tirs nommés `<fichier>:001`, `:002`… |
| `colonne_tir` | Autre manière de séparer les tirs d'un fichier : une colonne d'identifiant. Exclusif avec `tirs_concatenes`. |
| `colonnes` | Rôles canoniques. **Obligatoires** : `t`, `mach`, `altitude`, `alpha`, `beta`. Facultatifs : `phia`, `DL`, `DM`, `DN`. |
| `unites` | `t` : s, ms, min ; `altitude` : m, km, mm, ft ; `angle` : deg, rad. En interne, tout est en s, m et degrés. |
| `autres` | Colonnes libres. `axe` : la colonne compte dans le domaine de cfd-doe (elle doit alors figurer dans la grille de `VOL.yaml`). `info` : elle sert aux figures et aux tableaux seulement. Une colonne numérique non déclarée est gardée en `info`, avec un constat. **Un paramètre qui ne vient pas de la trajectoire (NPR) se déclare `info` ici, puis se croise dans `VOL.yaml` (`parametres:`).** |
| `evenements` | `seuils` : premier passage d'une `condition` (`<`, `<=`, `>`, `>=`, `==`, `!=` contre un nombre), ou `maximum`/`minimum` d'une colonne, ignoré s'il tombe au premier ou au dernier instant. `fichier` : un CSV d'événements. `colonne` : une colonne de libellés de phase. |
| `phases` | Noms des intervalles entre événements, dans l'ordre (n événements donnent n + 1 phases). |
| `jusqu_a` | Coupe chaque tir à cet événement. Un tir qui ne l'atteint pas est gardé entier, avec une alerte. |
| `tolerance_phia` | Écart maximal entre `phia` lu et φa(α, β), au-delà duquel le contrôle est en erreur (code 2). |

**Scénarios.** Un fichier qui regroupe plusieurs tirs (`tirs_concatenes` ou `colonne_tir`) est
un **scénario**, qui porte le nom du fichier sans extension. Avec un tir par fichier, le lot n'a
pas de scénarios. `Lot.scenarios` donne le scénario de chaque tir, `noms_scenarios` la liste
dans l'ordre des fichiers.

## 2. Ce que la lecture calcule et contrôle

- **dt** : la moitié de l'intervalle avec chacun des voisins. La somme sur un tir vaut sa durée.
- **αt** = acos(cos α · cos β) ; **φa** = atan2(sin β, sin α · cos β) mod 360. C'est la convention
  de `cfd_doe.core.angles`, et un test la vérifie. Si `phia` est fourni, il est comparé à cette
  valeur là où αt > 0,5°.
- **q̄** = ½ · γ · p(h) · M², avec l'atmosphère standard. **Pas de Reynolds** : l'altitude reste
  la variable.
- **Instants retirés** : une valeur manquante ou non numérique sur un rôle retire l'instant, et
  le retrait est compté. Un tir de moins de deux instants est ignoré.
- **Temps** : strictement croissant dans chaque tir, sinon c'est une erreur, qui nomme les deux
  instants. Si le temps recule sans `tirs_concatenes`, le message propose l'option.

`--csv` écrit le lot tel qu'il a été compris, à plat : une ligne par instant, avec le scénario,
le tir, la phase, les rôles, les grandeurs calculées et les colonnes libres.

## 3. `cfd-trajcast analyser`

Rapport Rich, tableaux CSV et figures, dans `ANALYSE_<YAML>/` ou le dossier de `--sortie`.

| sortie | contenu |
|---|---|
| `lot_conditions.csv` | le lot à plat |
| `plages.csv` | min, quantiles 0,1 % et 99,9 %, max de chaque grandeur |
| `par_phase.csv` | temps, part du temps et de l'impulsion q̄·dt, plages, par phase |
| `par_tir.csv` | durée, maxima, et où se trouve l'αt maximal, par tir |
| `par_scenario.csv` | tirs, durée moyenne, maxima, αt q99, part du temps et de l'impulsion, par scénario (s'il y en a au moins deux) |
| `tranches_alphat.csv` | temps et impulsion par tranche d'αt (0 / 2,5 / 5 / 10 / 15 / 20°) |

Figures (SVG et PDF par défaut, titres absents car la légende proposée est imprimée) :
`01_historiques`, `02_mach_altitude`, `03_incidence_mach`, `04_plan_alpha_beta`, `05_trim`
(si des braquages sont fournis), `06_temps_impulsion`, `07_acp`, `08_scenarios` (au moins deux
scénarios).

`02_mach_altitude` et `03_incidence_mach` ne colorent **pas** par q̄ : leur fond classe les
cellules (40 × 40) par impulsion q̄·dt décroissante et les cumule — le plus petit ensemble qui
porte 50 % de l'impulsion du lot, puis 90 %, 99 %, et le dernier 1 % (`classes_impulsion`,
seuils `NIVEAUX_IMPULSION`). Le classement est relatif au lot, donc lisible même si q̄ est fort
partout ; des iso-q̄ en tirets (kPa) donnent l'échelle absolue. Les seuils sont ceux des niveaux
de fidélité de `cfd-doe vol`.

Lecture et interprétation de chaque figure : `tools/cfd-doe/03_E2E_VOL/LIRE_LES_RESULTATS.md` §2.
