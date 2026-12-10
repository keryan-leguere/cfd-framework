# 04 — Test des formules

Le code calcule-t-il **ce que dit sa spécification** ? Les tests de table
vérifient que chaque table est bien lue ; celui-ci vérifie ce que le code *fait*
des valeurs lues : comment il reconstruit un coefficient, comment il transporte
les moments, quelles symétries il respecte.

```bash
python 04_formules.py                  # 2000 points, 50 contrôles, conforme
python 04_formules.py --points 20000   # plus de points (quelques secondes de plus)
python 04_formules.py --graine 7       # un autre tirage
python 04_formules.py --defaut         # ΔCX_prop ajouté deux fois propulsion allumée : NON CONFORME
```

## Ce qui est vérifié

Les déclarations sont dans `../formules_modele.py` (une seule copie pour tous
les scripts qui en ont besoin, identique dans `VALIDATION_PRODUCTION/`).

| Famille | Contrôle | Relation |
|---|---|---|
| dispersion (AERDSP) | 8, un par valeur dispersée | `c' = B + F·c` |
| reconstruction | CX | `CX = CX' + [M > 0,8]·ΔCX_β + ipropu·ΔCX_prop' + biais` |
| | CY | `CY = CY'` |
| | CZ | `CZ = CZ' + ΔCZ_voil` |
| transport des moments | Cl | `Cl = Cl' + (yref − yg)/lref·CZ − (zref − zg)/lref·CY` |
| | Cm | `Cm = Cm' + ΔCm_gouv' + (zref − zg)/lref·CX − (xref − xg)/lref·CZ` |
| | Cn | `Cn = Cn' + (xref − xg)/lref·CY − (yref − yg)/lref·CX` |
| efforts | fx, fy, fz | `fx = pdyn·sref·CX`… |
| | mx, my, mz | `mx = pdyn·sref·lref·(Cl + Clp·p·lref/2V)`… : moments **amortissement compris** |
| domaine | idomai | 1, 2 ou 3 selon Mach ; 0 hors validité ou si `ierr ≠ 0` |
| symétrie | latérale | β, yg, δn → −β, −yg, −δn : CY, Cl, Cn impairs ; CX, CZ, Cm, IERR pairs (yref = 0) |
| | longitudinale | α, zg → −α, −zg : CZ, Cm impairs ; CX, CY, IERR pairs (δm = δn = 0, zref = 0) |
| | latérale et longitudinale, efforts | les mêmes sur `fx … mz`, vitesses angulaires en miroir aussi |

`CX'`, `ΔCX_β`… sont les **sondes** : la valeur que le code a réellement lue
(`valid_tab_*`) ou dispersée (`valid_dsp_*`). La formule vérifie donc la composition,
indépendamment de la lecture (que les tests 01 à 03 vérifient). Les formules
de transport utilisent les forces rendues par le code (CX, CY, CZ), elles-mêmes
vérifiées par la reconstruction.

**Points.** Un hypercube latin de 2000 points (graine fixe : deux exécutions
appellent le code aux mêmes points) dans les domaines de
`PYTHON/3_DONNEES/defauts_calcul.yaml` (`min`, `max`), et dans `DOMAINE_INIT` pour les arguments d'init (`xref` … `sref`, `biaicx`, biais et facteurs) : un point
de référence fixe laisserait passer une formule de transport qui l'ignore.

**Tolérances.** Les formules sont écrites dans l'ordre des opérations du
Fortran (y compris `ULREF = 1/LREF`, rangé à l'init) : identité bit pour bit,
mesurée sur 4000 points. Les symétries ne le sont pas au bit près — au point
miroir, chaque table est interpolée dans la maille symétrique, avec un poids
`1 − t` calculé autrement — d'où `|Δ| ≤ 1e-14 + 1e-12·|réf|`, justifié dans
`formules_modele.py` (écart mesuré ≤ 4.4e-16, marge ×20). Pour les efforts, l'absolu devient 1e-10 : le même
écart multiplié par `pdyn·sref`, au plus 12 000 N.

## Lire le rapport

- §2 la relation de chaque contrôle et sa tolérance (numérotée, justifiée) ;
  pour une symétrie, la transformation `S` et les entrées imposées ;
- §3 par contrôle : points identiques, tolérés, en échec, plus grand écart en ULP ;
- §4 pour un contrôle en échec, **l'entrée dont l'échec dépend** (V de Cramér,
  comme le test d'intégration) — avec `--defaut` : « L'échec dépend de ipropu
  (V = 1.00) : 100 % des points en échec à ipropu = 1, 0 % ailleurs ». Quand
  l'échec ne se concentre nulle part, c'est la formule entière qui est en cause.

Pièces dans `SORTIE/<scénario>/` : `formules.log` (rapport complet, SHA-256 des
autres pièces), `resume.json`, `POINTS.csv` (les points tirés),
`RESULTATS/<NN>_<contrôle>.csv` (un point par ligne : entrées, `miroir_*` pour
une symétrie, `valeur_ATTENDUE`, `valeur_CODE`, `ecart`, `ulp`, `marge`,
`statut`), `FIGURES/` : `01_synthese` (la part identique / tolérée / en échec
de chaque contrôle), `02_marges` (l'écart de chaque point ; en ULP signés pour
un contrôle bit pour bit), `03_echec_<k>_<contrôle>` (un contrôle en échec,
selon chaque entrée, la plus liée d'abord).

## Pour vos propres formules

Tout se passe dans `../formules_modele.py`. Une formule :

```python
Formule(
    "CX", "cx",                                    # nom affiché, sortie du code comparée
    famille="reconstruction",                      # pour grouper au rapport
    expression="CX = CX_tab + ΔCX_β + biais",      # la relation en clair
    attendu=lambda d: d["valid_tab_cx"] + d["valid_tab_dcxb"] + d["biaicx"],
    description="d'où vient la formule (document, équation)",
)
```

`d` est le DataFrame rendu par `calcul_aero_elementaire` : une colonne par
argument (init comprise), par sortie, par sonde. `attendu` rend une valeur par
point. Trois conseils :

- écrire la formule **d'après la spécification**, pas en recopiant le Fortran —
  c'est l'oracle ; si l'ordre des opérations diffère, déclarer une tolérance
  (`rtol=`, `atol=`, `justification=`) plutôt que de réécrire la formule comme
  le code ;
- une sonde qui n'est pas lue sur certains points y vaut NaN (ΔCX_prop propulsion
  éteinte, ΔCX_β sous Mach 0,8) : `np.where(d["ipropu"] == 1, d["valid_tab_dcxp"], 0.0)`. Un NaN
  laissé là est compté en échec, jamais en accord ;
- une formule qui utilise une autre sortie (le transport utilise CX) s'appuie
  sur ce que la reconstruction vérifie : déclarer les deux.

Une symétrie :

```python
Symetrie(
    "latérale",
    transformation={"beta": -1, "yg": -1, "dn": -1},   # {entrée: facteur}, ou une fonction DataFrame → DataFrame
    parites={"cy": -1, "cl": -1, "cn": -1, "cx": 1},     # impaire (−1) ou paire (+1)
    fixes={"yref": 0.0},                                 # entrées imposées : là où la symétrie est vraie
    rtol=1e-12, atol=1e-14, justification="…",
)
```

Le domaine des points : `PYTHON/3_DONNEES/defauts_calcul.yaml` (le même que pour
`--combinaisons`) et `DOMAINE_INIT`. La façade du paquet,
`cfd_validation.valider_formules(formules, evaluer, points, symetries=…)`, prend
n'importe quel `DataFrame` de points et n'importe quel évaluateur : rien n'y est
propre à ce modèle.
