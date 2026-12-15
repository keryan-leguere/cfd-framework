# cfd-validation

Utilitaires de **vérification de code** (Fortran 77, C) : des contrôles qui
produisent des pièces justificatives traçables plutôt qu'un simple « les tests
passent ». Rapport terminal (Rich, français), journal complet, CSV, JSON et
figures prêtes pour un rapport (via `cfd-plot`).

Premier contrôle : le **test d'intégration**. Le même code, exécuté dans deux
environnements, donne-t-il les mêmes sorties ?

## Installation

```bash
cd tools/cfd-validation
python3 -m venv .venv && source .venv/bin/activate
pip install -e ../cfd-plot          # figures (paquets frères, pas sur PyPI)
pip install -e ../cfd-dispersion    # tirages et test des dispersions
pip install -e ../cfd-atm           # atmosphère de la surcouche de MODELE_AERO
pip install -e ".[dev]"
pytest
```

Sans `cfd-plot`, tout fonctionne sauf les figures (un avertissement le dit) ; sans
`cfd-dispersion`, tout sauf les tirages ; `cfd-atm` ne sert qu'à l'exemple.
Python ≥ 3.9 ; numpy, pandas, rich, pyyaml. La compatibilité 3.9 est vérifiée en
exécutant la suite sous un interpréteur 3.9, avec les versions courantes et avec les
planchers déclarés (numpy 1.26, pandas 1.5, rich 13.0) ; mypy ne sait plus cibler 3.9,
ruff (`target-version = "py39"`) refuse la syntaxe trop récente.

## Test d'intégration en 30 secondes

```python
from cfd_validation import valider_integration

res = valider_integration(
    reference, test,                       # deux DataFrames de même format
    entrees=["Mach", "alpha", "beta"],
    sorties=["CN", "CA", "Cm"],
    rtol=1e-9, atol=1e-12, justification="changement de compilateur",
    sortie="VALIDATION/INT-01",
)
print(res.verdict)   # CONFORME — identique bit pour bit / dans les tolérances / NON CONFORME
```

```bash
cfd-validation integration REF.csv TEST.csv --config INTEGRATION.yaml -o VALIDATION/INT-01
cfd-validation exemple [DEST]              # recopier MODELE_AERO dans DEST (défaut : dossier courant)
```

Le rapport donne, dans l'ordre : identification (versions, SHA-256 des
données), spécification (tolérance et justification de chaque sortie),
structure (lignes appariées, absentes, en trop), résultats par sortie
(identiques / tolérées / hors tolérance, max |Δ|, ULP, biais, marge, pire
point), **attribution des échecs aux entrées**, lignes en échec, verdict.

Codes de retour : `0` conforme, `1` erreur d'entrée, `2` non conforme.

Sans colonne d'entrée (`entrees` omis, ou `--sorties` seul en ligne de
commande), les lignes sont appariées dans l'ordre, la i-ème contre la i-ème,
sans vérification ni attribution des échecs.

## Test de lecture de table

Le code, appelé sur chaque nœud de chaque table (1D à 5D), rend-il la valeur
de la table ? La valeur lue est prise par une **sonde** placée dans le code
juste après la lecture ; la table de référence est celle que le code contient.

```python
from cfd_validation import TableReference, valider_lecture_tables

res = valider_lecture_tables(
    [TableReference("CX", modele.lire("aertab.tcx"),
                    {"mach": modele.lire("aertab.tmach"), "alpha": modele.lire("aertab.talpha")},
                    sonde="valid_tab_cx")],
    evaluer=modele.calcul_aero_elementaire,             # DataFrame d'entrées → DataFrame avec les sondes
    defauts={"mach": 0.8, "alpha": 0.0, ...},
    combinaisons={"beta": [-5, 0, 5]},      # option : la lecture n'en dépend pas
    sortie="LECTURE_TABLES",
)
```

Un axe que le code **calcule** à partir de ses entrées (`eta_tab = f(eta, mach)`,
avec des `if`) n'a pas besoin de la relation inverse : on déclare de quoi il
dépend, et les entrées à imposer sont retrouvées par résolution numérique. Quand
il y a plusieurs solutions, la retenue est la plus proche des défauts du
modèle. Le détail est dans `00_DOC/03_LECTURE_TABLES.md` §4 ; les trois tests de
table et les polaires s'en servent pareil.

```python
TableReference("T", valeurs, {"mach": GM, "eta_tab": GE}, sonde="valid_tab_t",
               dependances={"eta_tab": Dependance(("eta", "mach"), relation=eta_calcule,   # ou sonde=
                                                  bornes={"eta": (0.0, 2.0)})})
```

## Test des bornes de table

Appelé au-delà des bornes (10 % de l'étendue de chaque axe), le code
sature-t-il ou extrapole-t-il comme la consigne déclarée par axe et par côté le
demande ? Le rapport donne, pour chaque face, l'attendu et l'**observé** :
« attendu sature, observé extrapole ».

```python
TableReference("CX", ..., bornes={"mach": "sature", "alpha": "extrapole"})
res = valider_bornes_tables(tables, evaluer=modele.calcul_aero_elementaire, defauts={...}, sortie="BORNES_TABLES")
```

## Test d'interpolation de table, et les polaires

Entre les nœuds, le code rend-il l'interpolation multilinéaire de la table ?
Chaque axe est parcouru dans ses mailles (¼, ½, ¾, les autres axes sur leurs
nœuds), puis le centre de chaque maille (couplage entre axes). Le rapport
donne, par groupe, l'**observé** : « attendu linéaire, observé palier ».

Le test trace aussi les **polaires** par `cfd_plot.batch_plot` : la courbe du
code le long de chaque axe, de 10 % avant la première borne à 10 % après la
dernière, les nœuds de la table par-dessus, les zones hors bornes grisées avec
leur consigne, une figure superposée (`fold` « overlay ») et une planche côte à côte (`fold`
« subplot ») par abscisse, chaque courbe du code étiquetée sur elle-même.
Elles montrent les trois tests de table d'un coup d'œil.

```python
from cfd_validation import Polaires, valider_interpolation_tables

res = valider_interpolation_tables(
    tables, evaluer=modele.calcul_aero_elementaire, defauts={...},
    polaires={"DCMG": Polaires(abscisses=["alphat"], noeuds={"mach": [1.0], "dn": [0.0]})},
    libelles={"alpha": (r"$\alpha$", "°")},
    sortie="INTERPOLATION_TABLES",
)
```

`tracer_polaires_tables(...)` trace les polaires seules, sans verdict.

## Test des formules

Le code calcule-t-il ce que dit sa spécification ? Chaque `Formule` dit ce
qu'une sortie doit valoir en fonction de ce que rend le code — entrées, sondes
(les valeurs lues dans les tables), autres sorties ; chaque `Symetrie`, comment
le code se comporte au point miroir. Le code est appelé sur des points tirés en
hypercube latin dans le domaine ; un échec est attribué aux entrées sur
lesquelles il se concentre (« l'échec dépend de ipropu, V = 1 »).

```python
from cfd_validation import Formule, Symetrie, tirer_points, valider_formules

res = valider_formules(
    [Formule("CX", "cx", expression="CX = CX_tab + ΔCX_β + biais",
             attendu=lambda d: d["valid_tab_cx"] + d["valid_tab_dcxb"] + d["biaicx"])],
    evaluer=modele.calcul_aero_elementaire,
    points=pd.DataFrame(tirer_points({"alpha": (-20.0, 20.0), "beta": (-10.0, 10.0), ...}, 2000)),
    symetries=[Symetrie("latérale", {"beta": -1, "yg": -1, "dn": -1},
                        parites={"cy": -1, "cl": -1, "cn": -1, "cx": 1, "cz": 1, "cm": 1},
                        rtol=1e-12, atol=1e-14, justification="maille symétrique : quelques ULP")],
    sortie="FORMULES",
)
```

Exemple complet sur un code Fortran encapsulé par f2py :
`src/cfd_validation/01_EXEMPLE/MODELE_AERO/` (`VALIDATION/01_LECTURE_TABLES/`, `02_BORNES_TABLES/`,
`03_INTERPOLATION_TABLES/`, `04_FORMULES/`, `05_DISPERSION/`, `06_INTEGRATION/`, tous les tests par `bash VALIDATION/RUN_VALIDATION.sh`).

## Dispersions : les tirages d'un modèle, et leur test

Un code dispersé reçoit des biais et des facteurs d'échelle déjà tirés. Tout ce
qui les concerne est dans le paquet : `Dispersions` lit le fichier des lois, pose
le tirage neutre, croise les points avec un lot de tirages ; l'encapsulation du
code n'en garde qu'une ligne. `valider_dispersion` vérifie ensuite les lois
tirées, les lois que le code applique vraiment et sa réponse à chaque tirage
(six contrôles, C1 à C6). Les tirages sont faits par `cfd-dispersion`.

```python
from cfd_validation import Dispersions, valider_dispersion

dispersions = Dispersions("lois_dispersion.yaml")       # None : modèle sans dispersion
plan = dispersions.croiser(df, 300, graine=1)           # chaque ligne × 300 tirages, colonne « tirage »

res = valider_dispersion(dispersions, evaluer=modele.calcul_aero_elementaire,
                         points_de_vol={"P1": {...}, "P2": {...}}, sortie="DISPERSION")
```

## Inspection du modèle (page HTML)

Pas un contrôle : le support pour **regarder** les tables déclarées, leurs lois
de dispersion et ce que les contrôles en ont dit. La page est un seul fichier
HTML, sans réseau ni installation. Elle montre les tables en coupes 1D (consignes
hors bornes, miroir des axes en valeur absolue, conditions de lecture, bandes de
dispersion ±kσ) et en grille colorée, et liste les nœuds « à regarder » (fautes
de saisie probables). Elle reprend les nœuds en échec, les faces et les groupes
des tests de table, et chaque résultat est rattaché à la version de la table par
son empreinte.

```python
from cfd_validation import ecrire_inspection

ecrire_inspection(tables, "inspection.html", lois="lois_dispersion.yaml", libelles=LIBELLES,
                  verifications=["…/01_LECTURE_TABLES/SORTIE/RUN_VALIDATION", ...])
```

Sur l'exemple : `python OUTILS/inspecter_modele.py` (cible CMake `inspection`).

## Documentation

- `00_DOC/01_PRINCIPE.md` : vérification et validation, oracles, et ce que
  chaque pièce répond aux normes (DO-178C, ECSS-E-ST-40C/Q-ST-80C,
  NASA-STD-7009A, IEEE 29119-3) ;
- `00_DOC/02_TEST_INTEGRATION.md` : appariement, critère, mesures,
  attribution, pièces, lecture des figures ;
- `00_DOC/03_LECTURE_TABLES.md` : sondes, déclaration d'une table,
  orientation, inversion, combinaisons, pièces, lecture de la figure ;
- `00_DOC/04_BORNES_TABLES.md` : consignes (sature, extrapole, inatteignable),
  points hors bornes, oracle, comportement observé, pièces, figure ;
- `00_DOC/05_INTERPOLATION_TABLES.md` : points dans les mailles, centres,
  oracle, comportement observé, polaires (`batch_plot`, superposition), pièces ;
- `00_DOC/06_FORMULES.md` : formules et symétries, points, oracle, tolérances,
  attribution, pièces, figures ;
- `00_DOC/09_SITE_ANALYSE.md` : le site d'analyse des résultats d'un modèle
  (`ecrire_caracterisation`), utilisé par `CARACTERISTIQUE_MODELE/` — données, figures
  filtrées par vue, commentaires et épingles, rapport PDF, calculs servis par `--servir` ;
- `00_DOC/07_INSPECTION.md` : la page d'inspection — ce qu'elle montre, ce qui
  est calculé où, les nœuds à regarder (mesures), la relecture des contrôles ;
- `00_DOC/08_DISPERSIONS.md` : le fichier des lois, les tirages, les sondes, les six
  contrôles et ce que chaque faute fait tomber, les polaires dispersées ;
- `src/cfd_validation/01_EXEMPLE/MODELE_AERO/` : un code Fortran 77 encapsulé par f2py et sa
  validation — l'exemple recopié par `cfd-validation exemple`, avec sa carte A3 à imprimer
  (`DOC/CARTE_MENTALE_A3.pdf`) ;
- `tests/EXEMPLE_INTEGRATION/` : le test d'intégration sur tables factices (`bash RUN_EXEMPLE.sh`),
  qui sert aussi de jeu de test (non livré par `cfd-validation exemple`).

## Architecture

```
cli/     →  report, engine, data, core       ligne de commande
report/  →          engine, data, core       Rich (terminal, journal), figures cfd-plot
engine/  →                  data, core       appariement, comparaison, environnement
data/    →                        core       spécification, lecture des fichiers
core/    →  NumPy seulement                  tolérance, écarts/ULP, attribution
integration.py                               la façade : calcul → rendu → pièces
inspection.py                                la façade de la page d'inspection (report/inspection_web/)
report/caracterisation.py                    le site d'analyse des résultats (report/caracterisation_web/)
```

La règle est vérifiée sur les imports par `tests/test_architecture.py`.
