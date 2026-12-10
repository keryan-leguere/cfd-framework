# 01 — Lecture de table

Le code, appelé sur chaque nœud de chaque table, rend-il la valeur de la
table ? Les quinze tables du modèle sont relues :
- six tables 2D 7×7 : CX, CZ, CM sur (mach, alpha), et CY, CL, CN sur (mach, beta) ;
- la table de propulsion 1D (DCXP, sur mach) ;
- cinq dérivées d'amortissement 1D : CLP, CMQ, CMAP, CNR, CNBP, sur mach ;
- la table des gouvernes 5D 6×5×5×7×5 (DCMG, sur mach, alphat, phia, dm, dn), stockée au
  format N/TX/T et déclarée par `TableReference.depuis_ntx` (`DOC/01_SOURCES.md` §4.5) ;
- deux tables 2D à lecture indirecte (`DOC/01_SOURCES.md` §4.4) : DCZR, tabulée en
  alpha **en radians** (`vers_entrees` convertit en degrés), et DCXB, tabulée en
  **|beta|**, déclarée une fois avec `absolus=("beta",)` — chaque nœud joué en +beta
  et en −beta —, et lue seulement au-dessus de Mach 0,8 (`conditions`, §4.6).

```bash
python 01_lecture_tables.py                 # entrées libres aux défauts
python 01_lecture_tables.py --combinaisons  # + toutes les combinaisons des autres entrées
python 01_lecture_tables.py --defaut        # une valeur de CM faussée : NON CONFORME (code 2)
```

Les pièces sont écrites dans `SORTIE/<scénario>/` (ou dans le dossier passé par `--sortie`) :
- `lecture_tables.log` : le rapport complet ;
- `resume.json` ;
- `TABLES/` : les tables de référence à plat ;
- `RESULTATS/` : par table, une ligne par appel, avec `valeur_TAB`, `valeur_CODE`, `ecart` et `conforme` ;
- `FIGURES/synthese_tables_*.svg` : la synthèse.

Ce que montre chaque table :

| Table | Ce qu'elle illustre |
|-------|---------------------|
| CX … CN | Cas direct : les colonnes de la table sont des entrées du modèle. Identité bit pour bit attendue et obtenue. |
| CLP, CMQ, CMAP, CNR, CNBP | Dérivées d'amortissement, 1D sur Mach : cas direct, sur une grille de Mach propre (`TMACHA`). |
| DCXP | Une table lue propulsion allumée seulement : sans `fixes={"ipropu": 1}`, la sonde reste NaN et le test échoue en le disant. |
| DCXB | Une table en valeur absolue, `absolus=("beta",)` : chaque nœud est joué en β = +\|β\| et β = −\|β\| (colonne `miroir` des résultats, échecs par côté au rapport). Et lue sur une plage d'entrée : `conditions={"mach": "> 0.8"}` ; les nœuds de Mach 0,3, 0,6 et 0,8 sont appelés mais non jugés, comptés « hors condition » au rapport. |
| DCMG | 5D au format N/TX/T (`NTDCMG`, `TXDCMG`, `TDCMG`), non carrée ; colonnes qui ne sont **pas** des entrées : (alphat, phia) → (alpha, beta) par `vers_entrees`. L'aller-retour ne retombe pas au bit près sur le nœud, d'où une tolérance déclarée et justifiée. |

**Pour un autre code**, on réécrit `../tables_modele.py` (`declarer_tables` ; les valeurs par
défaut viennent de `PYTHON/3_DONNEES/`), commun à tous les tests. Le
mécanisme est décrit dans `00_DOC/03_LECTURE_TABLES.md`, à la racine de
`cfd-validation`.
