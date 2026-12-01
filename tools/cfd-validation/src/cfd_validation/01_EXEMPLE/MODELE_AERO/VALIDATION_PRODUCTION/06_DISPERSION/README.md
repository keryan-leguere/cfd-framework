# 06 — Dispersions (VAL-DSP-06)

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

La valeur est sondée **avant** dispersion (`valid_tab_*`, COMMON `/PROBE/`) et
**après** (`valid_dsp_*`, COMMON `/PRBDSP/`).

```bash
python 06_dispersion.py                   # 500 tirages × 4 points de vol = 2 000 appels
python 06_dispersion.py --tirages 2000    # un plus gros lot
python 06_dispersion.py --graine 7        # un autre lot
python 06_dispersion.py --jobs 4          # figures sur 4 processus
python 06_dispersion.py --sans-figures    # quelques secondes
```

Il faut cfd-dispersion (`pip install -e tools/cfd-dispersion`) et, pour les
figures, cfd-plot.

## Les six contrôles

| | Contrôle | Ce qu'il juge |
|---|---|---|
| C1 | lois tirées | Les (B, F) du lot suivent les lois du modèle : support, moyenne, écart-type, forme (Kolmogorov–Smirnov). Correction de Šidák sur les 16 composantes. |
| C2 | lois appliquées | Les (B, F) que le code applique **vraiment**, identifiés tirage par tirage par moindres carrés de `valid_dsp = B + F·valid_tab` sur les points de vol, suivent les lois du modèle. |
| C3 | identifiés = tirés | Ces (B, F) identifiés sont ceux qu'on a passés (écart relatif ≤ 1e-9). |
| C4 | réponse | À chaque appel, `valid_dsp = B + F·valid_tab`, au bit près. |
| C5 | loi délivrée | À chaque point de vol, la valeur dispersée suit la loi **combinée** de B + F·nominal (exacte, OpenTURNS). Correction de Šidák sur points × coefficients. |
| C6 | neutre | Le tirage neutre ne change aucune sortie, sondes comprises, et la valeur lue dans la table ne dépend pas du tirage. |

C1 juge le tirage, C4 le code ; C2, C3 et C5 jugent la chaîne entière.

## Ce qu'on règle : `../dispersion_modele.py`

Les lois ne sont **pas recopiées** : `DICT_LAW`, `CONVENTION` et `DISPERSION`
(les arguments d'AERDSP que remplit chaque loi) sont lus dans le YAML du modèle.
On déclare :

| Nom | Rôle |
|---|---|
| `SONDES` | coefficient → (sonde de la table, sonde après dispersion), lues après le calcul |
| `POINTS_DE_VOL` | où appeler ; chaque coefficient doit y être lu, non nul, et changer d'un point à l'autre |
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

## Pièces (`SORTIE/<scénario>/`)

- `dispersion.log` : le rapport complet, puis le SHA-256 des autres pièces ;
- `resume.json` ;
- `RESULTATS/` :
  - `tirages.csv` : le lot ;
  - `appels.csv` : chaque appel, avec les sondes avant et après ;
  - `identifies.csv` : les (B, F) identifiés ;
  - `C1_…` à `C6_….csv` : le détail de chaque contrôle ;
- `FIGURES/` :
  - `01_lois.svg` : chaque composante, tirée (C1) et appliquée (C2) ;
  - `02_loi_delivree.svg` : chaque coefficient à chaque point de vol (C5) ;
  - `HISTOGRAMMES/` : biais, facteur et valeur obtenue sur tout le lot, chacun contre sa loi ;
  - `TIRAGES/` : deux tirages détaillés.

Code de retour : 0 conforme, 2 non conforme, 1 erreur.
