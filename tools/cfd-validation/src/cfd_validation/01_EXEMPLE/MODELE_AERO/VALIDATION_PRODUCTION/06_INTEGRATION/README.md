# 06 — Intégration (VAL-INT-06)

**La question.** Le code construit ici redonne-t-il, cas par cas, les
résultats obtenus dans un **autre environnement** : une autre machine, un autre
compilateur, l'ancienne chaîne de calcul ?

```
06_INTEGRATION/
├── 06_integration.py
└── REFERENCE/                      les CSV de l'autre environnement, un par campagne
    ├── campagne_A_incidence.csv        459 lignes, en-têtes « Alpha (deg) »
    ├── campagne_B_propulsion.csv       152 lignes, en-têtes « ALPHA [deg] », PROPULSION ON/OFF
    ├── campagne_C_gouvernes.csv        405 lignes, idem
    └── campagne_D_amortissement.csv    192 lignes, vitesses angulaires non nulles
```

```bash
python 06_integration.py                    # REFERENCE/*.csv contre le module construit ici
python 06_integration.py --reference DIR    # d'autres CSV
```

## Ce que fait le script

1. **Les colonnes.** Aucune n'est écrite dans le script : elles sont lues dans
   le module f2py, et ce sont celles de `calcul_aero_elementaire`.
   - En entrée, les arguments d'initialisation (`xref`, `yref`, `zref`, `lref`,
     `sref`, `biaicx`, puis les biais et facteurs de dispersion), puis ceux du calcul.
   - En sortie, `cx` … `cn`, `clp` … `cnbp`, `fx` … `mz`, `idomai` et `ierr`.

   Les arguments d'initialisation sont **obligatoires** dans chaque CSV : une
   référence dit à quel point d'initialisation elle a été obtenue, et le test
   ne lui prête jamais une valeur par défaut.
2. **La lecture.** Tous les CSV de `REFERENCE/` sont relus au bit près. Chaque
   en-tête est ramené au nom du modèle par `normaliser_colonnes`, le seul
   morceau propre à ces fichiers :
   - l'unité entre `()` ou `[]` est retirée ;
   - le nom passe en minuscules, les espaces en `_` ;
   - les alias s'appliquent (`ALIAS` : `propulsion → ipropu`, `delta_m → dm`…) ;
   - la propulsion `ON`/`OFF` devient 1/0.

   Une colonne manquante, une case d'entrée vide ou une colonne sans équivalent
   est refusée (code 1), avec le fichier et la colonne. La colonne `campagne`
   garde le fichier d'origine de chaque ligne.
3. **Le rejeu.** Les entrées de la référence passent dans le code d'ici.
4. **La comparaison.**
   - Les lignes sont appariées sur leurs entrées, campagne comprise : un échec
     se rattache donc aussi à son fichier.
   - Critère : `|Δ| ≤ 1e-14 + 1e-12·|réf|` pour `cx` … `cn`, `1e-10 + 1e-12·|réf|`
     pour les efforts, l'identité pour `idomai` et `ierr`. La justification est dans le script (`JUSTIFICATION`), à partir des
     écarts mesurés entre les deux compilations.
   - Les SHA-256 des CSV figurent dans l'identification du rapport.

Un échec est **attribué** à l'entrée dont il dépend (V de Cramér) : « l'échec de
cm dépend de dm ».

## Pour d'autres CSV

Déposer les fichiers dans `REFERENCE/`, ou passer `--reference DIR`. Compléter
ensuite `ALIAS` jusqu'à ce que la lecture ne refuse plus rien. Les tolérances
(`RTOL`, `ATOL`, `JUSTIFICATION`) se règlent sur les écarts attendus entre les
deux environnements, et la justification dit pourquoi.

Les CSV livrés ici viennent du même Fortran compilé en
`-O3 -ffast-math -march=native`. L'écart mesuré est d'au plus 2 ULP (3,3e-16
relatif) ; IERR est identique. Le critère laisse donc une marge de plus de mille.

## Pièces (`SORTIE/<scénario>/`)

- `integration.log` : le rapport complet, puis le SHA-256 des autres pièces ;
- `resume.json` ;
- `lignes.csv` et `ecarts.csv` : une ligne par cas, puis par (cas, sortie) ;
- `FIGURES/` : en SVG, la synthèse par sortie, les marges et leur répartition, et le taux d'échec selon chaque entrée.

Code de retour : 0 conforme, 2 non conforme, 1 erreur. Mécanisme :
`cfd-validation/00_DOC/02_TEST_INTEGRATION.md`.
