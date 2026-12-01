# 03 — Interpolation des tables (VAL-TAB-03)

**La question.** Entre les nœuds de ses tables, le code rend-il
l'interpolation multilinéaire de la table ?

Pour chaque table, deux familles de points, chacune un **groupe** du rapport :

- **par axe** : l'axe dans chacune de ses mailles, à ¼, ½ et ¾, les autres axes
  sur tous leurs nœuds. Une maille fautive se localise (colonne `maille`, en
  indices Fortran de base 1) ;
- **centres** : le centre de chaque maille, tous les axes à mi-maille. Les 2ᵈ
  coins y pèsent autant. Un couplage faux entre axes, une somme
  d'interpolations 1D, passe le long des axes mais s'y voit.

```bash
python 03_interpolation_tables.py                   # 11 déclarations, 68 739 appels, 212 figures de polaires
python 03_interpolation_tables.py --jobs 4          # polaires tracées sur 4 processus
python 03_interpolation_tables.py --fractions 0.1 0.5 0.9
python 03_interpolation_tables.py --combinaisons    # + chaque point rejoué pour ModeleAero.COMBINAISONS
python 03_interpolation_tables.py --sans-figures    # sans les polaires
```

Pour chaque groupe, le rapport donne le comportement **observé** :

- `linéaire` ;
- `palier` : le code rend un coin de la maille ;
- `indiscernable` : la maille est plate ;
- `ni l'un ni l'autre`.

Une faute se lit directement : « CM alpha : attendu linéaire, observé palier ».
La tolérance est `rtol` 1e-12, ou celle que déclare la table. Les points hors
de la condition de lecture d'une table (DCXB sous Mach 0,8) ne sont pas jugés,
et le rapport les compte.

## Les polaires

Elles ne rendent pas de verdict : elles montrent d'un coup d'œil ce que les
trois tests de table vérifient point par point. Pour chaque table, chaque
abscisse et chaque condition (les autres axes sur un de leurs nœuds), le code
est appelé finement, de 10 % de l'étendue avant la première borne à 10 % après
la dernière.

| Sur la figure | Ce qu'on vérifie | Test |
|---|---|---|
| la courbe vermillon passe par les points bleus (les nœuds) | la lecture | 01 |
| elle est droite entre deux points | l'interpolation | 03 |
| dans les zones grisées, elle est plate (« Saturé ») ou prolonge la dernière maille (« Extrapolé ») | les bornes | 02 |
| elle s'interrompt dans la zone hachurée « Hors condition » | la condition de lecture | — |

Chaque courbe du code porte son nom dans la marge droite, en face de son bout
(« Code », ou la valeur de la condition). Elle se lit ainsi en noir et blanc,
sans la légende. Pour chaque abscisse, deux regroupements s'ajoutent :

- une figure **superposée** (`SUPERPOSITION/`), une couleur par valeur ;
- une planche **côte à côte** (`COTE_A_COTE/`), une case par valeur, échelles
  communes.

`--sans-superposition` et `--sans-cote-a-cote` les retirent. Les polaires à
tracer et les libellés des axes sont déclarés dans `../tables_modele.py`
(`POLAIRES`, `LIBELLES`). DCMG en aurait 4 775 : on la restreint à Mach 1,
trois incidences, deux azimuts et DN nul.

## Pièces (`SORTIE/<scénario>/`)

- `interpolation_tables.log` : le rapport complet, puis le SHA-256 des autres pièces ;
- `resume.json` ;
- `RESULTATS/<TABLE>.csv` : un appel par ligne, avec `groupe`, `maille`, `fraction`, `valeur_ATTENDUE`, `valeur_CODE`, `ecart` et `conforme` ;
- `POLAIRES/<TABLE>/POLAIRE_<AXE>/…` : les polaires, en SVG.

Code de retour : 0 conforme, 2 non conforme, 1 erreur. Mécanisme :
`cfd-validation/00_DOC/05_INTERPOLATION_TABLES.md`.
