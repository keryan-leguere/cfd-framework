# 04 — Formules (VAL-FOR-04)

**La question.** Le code calcule-t-il ce que dit sa spécification ?

Les tests 01 à 03 vérifient que chaque table est bien lue. Celui-ci vérifie ce
que le code fait des valeurs lues : comment il les disperse, comment il
reconstruit un coefficient, comment il transporte les moments, comment il en tire les
efforts et le domaine de vol, et quelles symétries il respecte.

```bash
python 04_formules.py                   # 2 000 points, 50 contrôles
python 04_formules.py --points 20000    # plus de points
python 04_formules.py --graine 7        # un autre tirage
```

## Ce qui est vérifié

Tout est déclaré dans `../formules_modele.py`.

| Famille | Contrôles | Relation |
|---|---|---|
| dispersion (AERDSP) | 8, un par valeur dispersée | `c' = B + F·c` (facteur seul pour CY, CL, ΔCX_prop, ΔCm_gouv) |
| reconstruction | CX | `CX = CX' + [M > 0,8]·ΔCX_β + ipropu·ΔCX_prop' + biais` |
| | CY, CZ | `CY = CY'` ; `CZ = CZ' + ΔCZ_voil` |
| transport des moments | Cl, Cm, Cn | `M(G) = M(R) + (R − G) × F`, adimensionné par LREF |
| efforts | fx, fy, fz | `pdyn·sref` × coefficient |
| | mx, my, mz | `pdyn·sref·lref` × (coefficient statique + amortissement) |
| domaine | idomai | 1, 2 ou 3 selon Mach ; 0 hors validité ou si `ierr ≠ 0` |
| symétrie | latérale | β, yg, δn changent de signe : CY, Cl, Cn impairs ; CX, CZ, Cm, IERR pairs |
| | longitudinale | α, zg changent de signe, gouvernes nulles : CZ, Cm impairs ; CX, CY, IERR pairs |
| | latérale et longitudinale, efforts | les mêmes sur `fx … mz`, vitesses angulaires en miroir aussi |

Les termes d'une formule sont les **sondes** : la valeur que le code a
réellement lue (`valid_tab_*`) ou dispersée (`valid_dsp_*`). La formule juge
donc la composition, indépendamment de la lecture. Une sonde qu'un point ne lit
pas vaut NaN, et la formule le dit explicitement : ΔCX_prop propulsion éteinte,
ΔCX_β sous Mach 0,8. Un code qui lirait ΔCX_β dès Mach 0,5 passe les tests de
table, mais pas la formule de CX.

**Points.** Un hypercube latin de 2 000 points, à graine fixe, dans
les domaines de `../../PYTHON/3_DONNEES/defauts_calcul.yaml`. Les arguments d'initialisation et de dispersion sont tirés
dans `DOMAINE_INIT` : un point de référence fixe laisserait passer un transport
qui l'ignore.

**Tolérances.**

- Les formules sont écrites dans l'ordre des opérations du Fortran : identité
  bit pour bit.
- Les symétries admettent `|Δ| ≤ 1e-14 + 1e-12·|réf|`. Au point miroir, chaque
  table est interpolée dans la maille symétrique, avec un poids `1 − t` calculé
  autrement. L'écart mesuré est ≤ 4,4e-16 ; la justification est dans
  `formules_modele.py`. Pour les efforts, l'absolu est 1e-10 : le même écart multiplié
  par `pdyn·sref`, au plus 12 000 N.

## Lire le rapport

- §2 : la relation de chaque contrôle et sa tolérance, numérotée et justifiée ;
- §3 : par contrôle, les points identiques, tolérés et en échec, et le plus
  grand écart en ULP ;
- §4 : pour un contrôle en échec, **l'entrée dont l'échec dépend** (V de
  Cramér). Par exemple : « l'échec dépend de ipropu (V = 1.00) : 100 % des
  points en échec à ipropu = 1, 0 % ailleurs ».

## Pièces (`SORTIE/<scénario>/`)

- `formules.log` : le rapport complet, puis le SHA-256 des autres pièces ;
- `resume.json` ;
- `POINTS.csv` : les points tirés ;
- `RESULTATS/<NN>_<contrôle>.csv` : un point par ligne, avec `valeur_ATTENDUE`, `valeur_CODE`, `ecart`, `ulp` et `statut` ;
- `FIGURES/` :
  - `01_synthese` : la part identique, tolérée et en échec de chaque contrôle ;
  - `02_marges` : l'écart de chaque point ;
  - `03_echec_*` : un contrôle en échec, selon chaque entrée.

Code de retour : 0 conforme, 2 non conforme, 1 erreur. Mécanisme :
`cfd-validation/00_DOC/06_FORMULES.md`.
