# 03_E2E_VOL — du lot de trajectoires au plan de calculs CFD

Chaîne de bout en bout : des CSV de trajectoires jusqu'au fichier de calculs CFD, avec les
figures et les tableaux qui le justifient.

```bash
bash RUN_E2E.sh                       # ou : python executer_e2e.py
python executer_e2e.py --exemple      # (ré)écrire le lot de démonstration
python executer_e2e.py --etapes 3 5   # rejouer certaines étapes
```

| étape | outil | sortie |
|---|---|---|
| 1 lecture | `cfd-trajcast lot` | `SORTIE/01_LECTURE/` : contrôle du lot, lot à plat |
| 2 analyse | `cfd-trajcast analyser` | `SORTIE/02_ANALYSE/` : phases, incidence vs impulsion, trim, scénarios, 8 figures |
| 3 domaine de vol | `cfd-doe vol` | `SORTIE/03_DOMAINE_VOL/` : masque, couverture, marges, coût, scénarios, 7 figures, `revue.xlsx` |
| 4 partie 1 | `cfd-doe domaine` | `SORTIE/04_PARTIE1/` : sous-domaines sur les plages du lot |
| 5 partie 2 | `cfd-doe remplir` | `SORTIE/05_PARTIE2/doe.csv` (tout le masque), `NIVEAU_FIN/doe.csv` |
| 6 synthèse | — | `SORTIE/06_SYNTHESE/SYNTHESE.md` |

Chaque étape écrit sa sortie console dans `console.txt`. **Comment lire les figures et quoi
en conclure : [`LIRE_LES_RESULTATS.md`](LIRE_LES_RESULTATS.md).**

## Avec vos propres trajectoires

1. Déposez vos CSV dans `TRAJECTOIRES/`, avec **un fichier par scénario** et plusieurs tirs par
   fichier, mis bout à bout. Le temps repart à chaque tir.
2. Adaptez les noms de colonnes de `LOT.yaml`. Pour qu'une proposition soit construite d'après
   l'en-tête : `cfd-trajcast lot --proposer 'TRAJECTOIRES/*.csv'`.
3. Adaptez `ETUDE.yaml` (trajectoire, symétries de l'engin) et `VOL.yaml` (grille de table,
   niveaux de NPR, marge, niveaux de fidélité).
4. Lancez `bash RUN_E2E.sh`.

## Entrées

- `LOT.yaml` : colonnes, unités, événements. NPR y est en `info`, car il ne vient pas de la
  trajectoire : il est **croisé** dans `VOL.yaml` (`parametres:`), et chaque point de vol est
  calculé à chaque niveau.
- `ETUDE.yaml` : partie 1, sans plages. `cfd-doe vol` les tire du lot.
- `VOL.yaml` : partie 3.

Le lot de démonstration reprend les 24 tirs figés de cfd-trajcast, triés par apogée et
groupés en trois scénarios (`S1_APOGEE_BASSE`, `S2_APOGEE_MOYENNE`, `S3_APOGEE_HAUTE`).
**Valeurs fictives.**

Prérequis, installés dans le même Python : cfd-doe, cfd-trajcast, cfd-plot (figures) et
openpyxl (classeur de revue). Durée : environ une minute.
