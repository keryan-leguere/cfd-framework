# 03_E2E_VOL — du lot de trajectoires au plan de calculs CFD

Chaîne de bout en bout : des CSV de trajectoires jusqu'au fichier de calculs CFD, avec les
figures et les tableaux qui le justifient. Le lot est lu et analysé une fois, puis les parties
3, 1 et 2 sont jouées pour **deux engins** :

| cas | engin | repère |
|---|---|---|
| `CAS_POLAIRE/` | fusée cruciforme (4 ailettes identiques, groupe d'ordre 8) | polaire (αt, φa) |
| `CAS_CARTESIEN/` | un seul plan de symétrie, vertical (groupe d'ordre 2) | cartésien (α, β) |

```bash
bash RUN_E2E.sh                           # ou : python executer_e2e.py
python executer_e2e.py --exemple          # (ré)écrire le lot de démonstration
python executer_e2e.py --etapes 3 5       # rejouer certaines étapes
python executer_e2e.py --cas CAS_POLAIRE  # un seul cas
```

| étape | outil | sortie |
|---|---|---|
| 1 lecture | `cfd-trajcast lot` | `SORTIE/01_LECTURE/` : contrôle du lot, lot à plat |
| 2 analyse | `cfd-trajcast analyser` | `SORTIE/02_ANALYSE/` : phases, incidence vs impulsion, trim, scénarios, 8 figures |
| 3 domaine de vol | `cfd-doe vol` | `SORTIE/<CAS>/03_DOMAINE_VOL/` : masque, couverture, marges, coût, scénarios, 7 figures, `revue.xlsx` |
| 4 partie 1 | `cfd-doe domaine` | `SORTIE/<CAS>/04_PARTIE1/` : sous-domaines sur les plages du lot |
| 5 partie 2 | `cfd-doe remplir` | `SORTIE/<CAS>/05_PARTIE2/` : **toutes** les méthodes de remplissage dans le masque, `plans.csv` (comparaison), `doe.csv` (plan retenu), `doe_<plan>.csv` |
| 6 synthèse | — | `SORTIE/06_SYNTHESE/` : `SYNTHESE.md`, **`CASCADE.xlsx`** (du pavé global au plan retenu, prêt pour un rapport), figure `cascade` |

Chaque étape écrit sa sortie console dans `console.txt`. **Comment lire les figures et quoi
en conclure : [`LIRE_LES_RESULTATS.md`](LIRE_LES_RESULTATS.md).**

## Avec vos propres trajectoires

1. Déposez vos CSV dans `TRAJECTOIRES/`, avec **un fichier par scénario** et plusieurs tirs par
   fichier, mis bout à bout. Le temps repart à chaque tir.
2. Adaptez les noms de colonnes de `LOT.yaml`. Pour qu'une proposition soit construite d'après
   l'en-tête : `cfd-trajcast lot --proposer 'TRAJECTOIRES/*.csv'`.
3. Adaptez, dans chaque cas, `ETUDE.yaml` (trajectoire, symétries de l'engin) et `VOL.yaml`
   (grille de table, bornes de NPR, marge, niveaux de fidélité, plans de remplissage, plan
   retenu). Gardez le cas qui ressemble à votre engin, supprimez l'autre de `CAS` dans
   `executer_e2e.py` ou passez `--cas`.
4. Lancez `bash RUN_E2E.sh`.

## Entrées

- `LOT.yaml` : colonnes, unités, événements. **NPR n'est pas dans les trajectoires** : on n'en
  connaît que les bornes, déclarées dans `VOL.yaml` (`parametres: {NPR: {de: 1, a: 9, n: 5}}`).
  Hypothèse : à chaque point de vol, toute valeur entre le min et le max est également
  possible ; chaque nœud est calculé à chaque niveau.
- `<CAS>/ETUDE.yaml` : partie 1, sans plages. `cfd-doe vol` les tire du lot.
- `<CAS>/VOL.yaml` : partie 3, et la liste des plans de la partie 2 (`plans:`, `retenu:`).

Le lot de démonstration reprend les 24 tirs figés de cfd-trajcast, triés par apogée et
groupés en trois scénarios (`S1_APOGEE_BASSE`, `S2_APOGEE_MOYENNE`, `S3_APOGEE_HAUTE`).
**Valeurs fictives.**

Prérequis, installés dans le même Python : cfd-doe, cfd-trajcast, cfd-plot (figures) et
openpyxl (classeurs). Durée : quelques minutes (la comparaison de toutes les méthodes, deux
cas).
