# 05 — Dispersions (VAL-DSP-05)

**La question.** Les biais et facteurs d'échelle tirés suivent-ils les lois du
modèle, et le code les applique-t-il comme prévu ?

Le modèle reçoit, par sa phase d'initialisation AERDSP, des biais `B` et des
facteurs `F` **tirés hors de lui** par cfd-dispersion, selon les lois de
`../../PYTHON/lois_dispersion.yaml`. Il les applique à chaque valeur lue dans
une table, en convention linéaire :

```
c' = B + F · c       CX, CZ, CM, CN : biais et facteur
c' = F · c           CY, CL, ΔCX propulsion, ΔCm gouvernes : facteur seul
```

Deux sondes encadrent la dispersion de chaque coefficient (COMMON /PRBDSP/) :
la **nominale**, juste avant (`valid_dsp_<c>_nom`), puis la **dispersée**
(`valid_dsp_<c>`). La nominale n'est pas forcément la valeur lue dans la table
(`valid_tab_*`) : un calcul peut s'intercaler entre la lecture et la
dispersion, et c'est la nominale qui sert de référence. Ici les deux sont
égales ; un code où elles diffèrent reste conforme
(`test_modele_aero.py::test_dispersion_calcul_entre_table_et_dispersion`).
Les noms viennent de `ModeleAero.SONDE_NOMINALE` / `SONDE_DISPERSEE` ; une
sonde que le code ne rend pas est refusée en tête du test, nommée, avec la
liste des sondes présentes (code 1).

```bash
python 05_dispersion.py                   # 500 tirages × 4 points de vol = 2 000 appels
python 05_dispersion.py --tirages 2000    # un plus gros lot
python 05_dispersion.py --graine 7        # un autre lot
python 05_dispersion.py --jobs 1          # figures sur 1 processus (défaut : tous)
python 05_dispersion.py --polaires 100    # faisceaux de 100 tirages sur les polaires
python 05_dispersion.py --sans-polaires   # ni polaires ni leurs chiffres (~30 s de moins)
python 05_dispersion.py --sans-figures    # quelques secondes, sans les polaires
```

Il faut cfd-dispersion (`pip install -e tools/cfd-dispersion`) et, pour les
figures, cfd-plot.

## Les six contrôles

| | Contrôle | Ce qu'il juge |
|---|---|---|
| C1 | lois tirées | Les (B, F) du lot suivent les lois du modèle : support, moyenne, écart-type, forme (Kolmogorov–Smirnov). Correction de Šidák sur les 16 composantes. |
| C2 | lois appliquées | Les (B, F) que le code applique **vraiment**, identifiés tirage par tirage par moindres carrés de `dispersée = B + F·nominale` sur les points de vol, suivent les lois du modèle. |
| C3 | identifiés = tirés | Ces (B, F) identifiés sont ceux qu'on a passés (écart relatif ≤ 1e-9). |
| C4 | réponse | À chaque appel, `dispersée = B + F·nominale`, au bit près. |
| C5 | loi délivrée | À chaque point de vol, la valeur dispersée suit la loi **combinée** de B + F·nominale (exacte, OpenTURNS). Correction de Šidák sur points × coefficients. |
| C6 | neutre | Le tirage neutre ne change aucune sortie, sondes comprises, et la nominale ne dépend pas du tirage. |

C1 juge le tirage, C4 le code ; C2, C3 et C5 jugent la chaîne entière.

## Ce qu'on règle : `../dispersion_modele.py`

Les lois ne sont **pas recopiées** : `DICT_LAW`, `CONVENTION` et `DISPERSION`
(les arguments d'AERDSP que remplit chaque loi) sont lus dans le YAML du modèle.
On déclare :

| Nom | Rôle |
|---|---|
| `SONDES` | coefficient → (sonde nominale juste avant la dispersion, sonde dispersée), lues après le calcul ; par défaut `ModeleAero.sondes_dispersion()` |
| `TABLES` | coefficient → table déclarée que sa loi disperse (ses polaires reçoivent le faisceau) |
| `POINTS_DE_VOL` | où appeler ; chaque coefficient doit y être lu, non nul, et changer d'un point à l'autre |
| `N_POLAIRES` | tirages par faisceau des polaires dispersées (50, `--polaires`) |
| `N_TIRAGES`, `GRAINE`, `METHODE` | le lot : 500 tirages Monte-Carlo, graine 2026 |
| `ALPHA` | risque global des contrôles statistiques (0,05), corrigé par Šidák |
| `REPONSE` | tolérance du contrôle C4 : au bit près, justifiée |
| `IDENTIFICATION_RTOL` | écart toléré entre (B, F) identifiés et tirés |

Des points de vol qui ne permettent pas d'identifier B et F sont refusés avant
tout calcul (code 1), avec la raison : sonde non atteinte, valeur nulle
partout, ou valeur identique à tous les points.

**Risque statistique.** Les contrôles C1, C2 et C5 sont des tests d'hypothèse
au risque global de 5 %. Un lot parfaitement conforme est donc rejeté environ
une fois sur vingt. Le lot livré, à graine fixe, est conforme. Un rejet avec
une autre graine se confirme sur un plus gros lot (`--tirages 2000`) avant
d'être tenu pour un défaut.

## Polaires dispersées (qualitatif, sans verdict)

Les six contrôles jugent la dispersion en quatre points de vol. Les polaires
la montrent **sur tout le domaine des tables** : ce sont celles du test 03
(`tables_modele.POLAIRES`, mêmes abscisses, mêmes conditions, mêmes zones hors
bornes), pour chaque table dispersée, avec par-dessus :

- le **faisceau** des `N_POLAIRES` premiers tirages du lot (50 par défaut,
  `--polaires N`), une courbe du code par tirage ;
- la **loi** à chaque abscisse, calculée sur la valeur du tirage neutre :
  l'enveloppe min – max de `B + F·c` (fond teinté, l'étendue à ±kσ pour une
  gaussienne non tronquée) et les courbes ±1σ, ±2σ, ±3σ étiquetées sur la
  courbe, placées là où la bande est la plus large ;
- la loi en toutes lettres en tête de légende (`CX' = B + F·CX — B : …`) ;
- en **rouge**, les tirages qui sortent du support de la loi. Aucun ne le peut :
  une seule courbe rouge est une faute (avec `--defaut lois`, ET doublé, la polaire CX(α)
  en compte 29, toutes conditions ; l'option n'existe qu'en démonstration).

Ce qu'on y lit : le faisceau remplit la bande sans la déborder, il se resserre
là où un facteur seul agit sur une valeur faible (CY à β = 0, ΔCm à δm = 0, où
la figure le dit plutôt que d'empiler les étiquettes), et rien ne change à la
traversée d'une borne de table. DCZR et DCXB ne sont pas dispersées et n'ont pas
de polaire. Ces figures ne portent pas de verdict.

Le rapport ajoute un tableau par polaire (`RESULTATS/polaires_faisceaux.csv`) :
valeurs hors support (attendu : 0), |z| max et part des valeurs à ±1σ et ±2σ,
contre la part que la loi donne aux mêmes points. Les points d'une même courbe
partagent leur tirage, donc l'effectif réel est le nombre de tirages : quelques
points d'écart ne signifient rien.

## Pièces (`SORTIE/<scénario>/`)

- `dispersion.log` : le rapport complet, puis le SHA-256 des autres pièces ;
- `resume.json` ;
- `RESULTATS/` :
  - `tirages.csv` : le lot ;
  - `appels.csv` : chaque appel, avec les sondes avant et après ;
  - `identifies.csv` : les (B, F) identifiés ;
  - `C1_…` à `C6_….csv` : le détail de chaque contrôle ;
  - `polaires_faisceaux.csv` : une ligne par polaire dispersée (indicatif) ;
- `FIGURES/` :
  - `01_lois.svg` : chaque composante, tirée (C1) et appliquée (C2) ;
  - `02_loi_delivree.svg` : chaque coefficient à chaque point de vol (C5) ;
  - `HISTOGRAMMES/` : biais, facteur et valeur obtenue sur tout le lot, chacun contre sa loi ;
  - `TIRAGES/` : deux tirages détaillés ;
  - `POLAIRES/` : les polaires du test 03 avec faisceau et loi.

Code de retour : 0 conforme, 2 non conforme, 1 erreur.
