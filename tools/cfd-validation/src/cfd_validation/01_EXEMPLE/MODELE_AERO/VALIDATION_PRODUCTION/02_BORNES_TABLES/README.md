# 02 — Bornes des tables (VAL-TAB-02)

**La question.** Appelé au-delà des bornes de ses tables, le code sature-t-il
ou extrapole-t-il comme le demande chaque axe ?

Une table est vérifiée **face par face** : une face est un axe, d'un côté. Le
code y est appelé à 10 % de l'étendue de l'axe au-delà de la borne, les autres
axes sur tous leurs nœuds. L'attendu est calculé sur la table, selon la
consigne déclarée.

```bash
python 02_bornes_tables.py                  # 11 déclarations, 41 faces testées, 6 620 appels
python 02_bornes_tables.py --ecart 0.25     # à 25 % de l'étendue
python 02_bornes_tables.py --combinaisons   # + chaque point rejoué pour ModeleAero.COMBINAISONS
```

## Les consignes

Elles sont déclarées par table dans `../tables_modele.py` (`bornes=`) :

| Axe | Consigne |
|---|---|
| Mach (toutes les tables), DM, DN | `sature` : la valeur au bord |
| α, β, α en radians, \|β\| au-delà de 10° | `extrapole` : la dernière maille prolongée |
| alphaT | `inatteignable` sous 0 (acos ≥ 0), `extrapole` au-delà de 20° |
| phiA | `inatteignable` des deux côtés (atan2 reste dans [−180°, 180°]) |
| \|β\| sous 0 | `inatteignable` (une valeur absolue) |

Une face `inatteignable` n'est pas testée, et le rapport le dit. La face
Mach− de DCXB est **hors condition** : la table n'y est pas lue (Mach < 0,8),
elle n'est donc pas testée non plus.

Le rapport donne pour chaque face la consigne **attendue** et le comportement
**observé** : `sature`, `extrapole`, `indiscernable` (dernière maille plate) ou
`ni l'un ni l'autre`. Une consigne non respectée se lit directement :
« attendu sature, observé extrapole ».

**Tolérance.** Une face saturée doit être exacte au bit près (c'est la valeur
d'un nœud). Une face extrapolée admet `rtol` 1e-12, parce que l'oracle peut
ordonner les opérations autrement que le code. Une table qui déclare sa propre
tolérance la garde.

## Pièces (`SORTIE/<scénario>/`)

- `bornes_tables.log` : le rapport complet, puis le SHA-256 des autres pièces ;
- `resume.json` ;
- `RESULTATS/<TABLE>.csv` : un appel par ligne, avec `face`, `consigne`, `valeur_ATTENDUE`, `valeur_SATURATION`, `valeur_EXTRAPOLATION`, `valeur_CODE`, `ecart` et `conforme` ;
- `FIGURES/synthese_bornes_*.svg` : face après face. En bleu l'attendu, en anneaux gris l'autre consigne, en croix le code. Une croix posée sur un anneau gris signale une consigne inversée.

Code de retour : 0 conforme, 2 non conforme, 1 erreur. Mécanisme :
`cfd-validation/00_DOC/04_BORNES_TABLES.md`.
