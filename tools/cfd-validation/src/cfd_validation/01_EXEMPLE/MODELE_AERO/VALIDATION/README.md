# Validation du modèle aéro

Les tests de `cfd-validation` appliqués au modèle à travers son encapsulation
Python (`../PYTHON`), un répertoire par test.

```
VALIDATION/
├── RUN_VALIDATION.sh      lance tous les tests, puis le récapitulatif
├── recapituler.py         SORTIE/RECAP.txt : un test par ligne, conforme ou non, en %
├── tables_modele.py       les 10 tables du modèle, polaires et libellés, déclarés une fois
├── formules_modele.py     les formules du modèle (dispersion, reconstruction, transport) et ses symétries
├── dispersion_modele.py   les dispersions à valider : lois reprises de la classe, sondes, points de vol
├── controle_dispersion.py les six contrôles du test 05 (cfd-dispersion)
├── polaires_dispersion.py les polaires du test 03 avec le faisceau des tirages (test 05, sans verdict)
├── 01_LECTURE_TABLES/     chaque nœud de chaque table, relu par le code
├── 02_BORNES_TABLES/      au-delà des bornes : sature ou extrapole comme demandé ?
├── 03_INTERPOLATION_TABLES/  entre les nœuds : interpolation multilinéaire ? + les polaires
├── 04_FORMULES/           le code calcule-t-il ses formules, respecte-t-il ses symétries ?
├── 05_DISPERSION/         les bonnes lois de dispersion, et le modèle qui y répond
└── 06_INTEGRATION/        REFERENCE/*.csv d'un autre environnement, rejoués par ce code
```

Ce dossier est la **démonstration** : chaque test y a une option `--defaut`
qui le fausse exprès. La copie à livrer, identique sans ces options, est
`../VALIDATION_PRODUCTION/` ; une table ou une tolérance changée ici doit l'être
là aussi (les tests du paquet le vérifient).

Le module se construit d'abord, une fois :

```bash
cd ../PYTHON && bash construire.sh
```

Ou, depuis `MODELE_AERO/`, `cmake -B build && cmake --build build -t validation`
fait les deux (voir `../README.md`, « Avec CMake »).

Puis on lance tout (`CFD_VALIDATION_PYTHON` désigne l'interpréteur où
`cfd-validation` est installé, `python3` par défaut) :

```bash
bash RUN_VALIDATION.sh
```

```
== 01_LECTURE_TABLES        conforme (5 s) — 01_LECTURE_TABLES/SORTIE/RUN_VALIDATION.txt
== 02_BORNES_TABLES         conforme (7 s) — 02_BORNES_TABLES/SORTIE/RUN_VALIDATION.txt
== 03_INTERPOLATION_TABLES  conforme (40 s) — 03_INTERPOLATION_TABLES/SORTIE/RUN_VALIDATION.txt
== 04_FORMULES              conforme (6 s) — 04_FORMULES/SORTIE/RUN_VALIDATION.txt
== 05_DISPERSION            conforme (24 s) — 05_DISPERSION/SORTIE/RUN_VALIDATION.txt
== 06_INTEGRATION           conforme (7 s) — 06_INTEGRATION/SORTIE/RUN_VALIDATION.txt

==============================================================================
RÉCAPITULATIF DE LA VALIDATION — 2026-11-21T23:42:01+00:00 (UTC)
==============================================================================
Test                     Verdict       Détail                   Conformes
------------------------------------------------------------------------------
01_LECTURE_TABLES        CONFORME      10/10 tables, 41250 appels    100 %
02_BORNES_TABLES         CONFORME      10/10 tables, 40139 appels    100 %
03_INTERPOLATION_TABLES  CONFORME      10/10 tables, 420183 appels   100 %
04_FORMULES              CONFORME      26/26 contrôles, 2000 points    100 %
05_DISPERSION            CONFORME      6/6 contrôles, 2000 points    100 %
06_INTEGRATION           CONFORME      7/7 sorties, 1016 lignes     100 %
------------------------------------------------------------------------------
6/6 tests conformes — TOUT EST À 100 %
==============================================================================
```

Chaque test est lancé **dans son répertoire**, comme on le lancerait à la main
(`cd 01_LECTURE_TABLES && python 01_lecture_tables.py …`). Ce qui est écrit :
- `<TEST>/SORTIE/RUN_VALIDATION/` : les pièces du test (`resume.json`, journal,
  CSV, figures) ; un lancement à la main écrit à côté, dans `<TEST>/SORTIE/<scénario>/` ;
- `<TEST>/SORTIE/RUN_VALIDATION.txt` : sa sortie terminal ;
- `SORTIE/RECAP.txt`, ici : le récapitulatif.

Le code de retour vaut 0 si tout est conforme, 1 sinon. Les options passées
à `RUN_VALIDATION.sh` (`--sans-figures`…) sont transmises à chaque test ; un
chemin relatif l'est donc au répertoire du test (préférer un chemin absolu).

**Combinaisons.** Les trois tests de table prennent `--combinaisons` :
chaque point est rejoué pour le produit des valeurs des entrées que la table ne
pilote pas, et le rapport nomme celle dont dépend un échec. Les valeurs sont
dans la classe du modèle, `PYTHON/modele_aero.py`, nulle part ailleurs :
`ModeleAero.COMBINAISONS` (l'option seule, ce que lance `RUN_VALIDATION.sh`),
ou `ModeleAero.BORNES` discrétisées — `--combinaisons 3` met chaque entrée
bornée en 3 valeurs, bornes comprises ; `--combinaisons alpha=5 dm=0` ne change
qu'alpha et retire dm. Coût de `--combinaisons 3` sur l'exemple : test 01,
874 719 appels jugés ; test 02, 666 360 ; environ une minute chacun.

**Les tables** (valeurs et grilles lues dans le COMMON, sondes, passage aux
entrées, consignes hors bornes, polaires à tracer, libellés des axes) sont déclarées une seule fois, dans
`tables_modele.py`, et importées par chaque test : pour un autre code, c'est
ce fichier qu'on réécrit.

**Les formules** sont déclarées, de même, dans `formules_modele.py` : chaque
`Formule` dit ce qu'une sortie doit valoir en fonction de ce que rend le code
(entrées, sondes, autres sorties) — `CX = CX_tab + [M > 0,8]·ΔCX_β +
ipropu·ΔCX_prop + biais`, le transport des moments au CDG — et chaque `Symetrie` comment le code
se comporte au point miroir (β, yg, δn changés de signe : CY, Cl, Cn impairs).
Pour un autre code, on y écrit ses propres formules : une ligne par formule,
voir `04_FORMULES/README.md`.

**Les dispersions** (biais et facteurs d'échelle tirés hors du modèle, phase
AERDSP) sont déclarées dans `dispersion_modele.py`, **sans recopier une loi** :
`DICT_LAW`, `CONVENTION` et `DISPERSION` sont lus dans le YAML des lois du
modèle (`PYTHON/lois_dispersion.yaml`, `ModeleAero.lire_lois()`). On y dit
où regarder (les sondes `valid_dsp_<c>_nom` / `valid_dsp_<c>`, nominale juste avant la dispersion puis dispersée, lues après le calcul),
où appeler (les points de vol), combien tirer et avec quelle tolérance. Le
test 05 vérifie que les lois tirées **et** celles que le code applique
vraiment (identifiées sur ses sondes) sont celles du modèle, que chaque
appel répond `B + F · table` au bit près, et que la grandeur délivrée suit la
loi combinée ; voir `05_DISPERSION/README.md`. Il demande cfd-dispersion.
Les autres tests appellent le modèle au tirage neutre (les valeurs par défaut de
AERDSP), sauf le 04, qui tire aussi les biais et facteurs dans `DOMAINE_INIT`.

**Les valeurs par défaut** des arguments — celles que prend un argument quand
la table testée ne le pilote pas — ne s'y écrivent pas : elles viennent du
modèle : `PYTHON/defauts_init.yaml` pour AERINI et AERCFG, le tirage neutre
des lois (`PYTHON/lois_dispersion.yaml`, calculé par cfd-dispersion) pour AERDSP,
et `ModeleAero.DEFAUTS_CALCUL` (`PYTHON/modele_aero.py`) pour AERCAL. Ces dernières ne servent qu'à ça :
le modèle ne s'en sert jamais pour calculer. `tables_modele.DEFAUTS =
ModeleAero.defauts_complets()`, et `charger_modele` sort en erreur (code 1)
si un argument n'a pas de valeur. Une valeur propre à la validation se
surcharge là : `{**ModeleAero.defauts_complets(), "biaicx": 0.005}`.

## Ajouter un test

Quatre étapes, et rien d'autre à toucher : `RUN_VALIDATION.sh` lance ce que
liste `TESTS`, `recapituler.py` lit le `resume.json` de chacun.

**1. Un répertoire et un script.** `07_MON_TEST/07_mon_test.py`, en partant
de ce squelette (ou du test existant le plus proche) :

```python
#!/usr/bin/env python3
"""Test 07 du modèle aéro : <la question à laquelle il répond>.

Code de retour : 0 conforme, 2 non conforme, 1 erreur.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION/ : tables_modele

from tables_modele import DEFAUTS, PYTHON, charger_modele, declarer_tables, metadonnees  # noqa: E402

from cfd_validation import valider_lecture_tables  # noqa: E402  (ou la façade qui convient)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--module", default="aerolib", help="module f2py à tester")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces")
    p.add_argument("--sans-figures", action="store_true", help="ne pas tracer les figures")
    args = p.parse_args()

    modele = charger_modele(args.module, args.dossier)
    if modele is None:
        return 1
    res = valider_lecture_tables(
        declarer_tables(modele),
        evaluer=modele.calcul_aero_elementaire,   # toujours le Fortran tel quel
        defauts=DEFAUTS,
        identifiant="VAL-XXX-07",                 # l'exigence vérifiée, reprise partout
        metadonnees=metadonnees(modele, "nominal"),
        sortie=args.sortie or ICI / "SORTIE" / "nominal",
        figures=not args.sans_figures,
        nettoyer=True,                            # (valider_integration : ajouter formats=("svg",))
    )
    return 0 if res.conforme else 2


if __name__ == "__main__":
    sys.exit(main())
```

Le contrat, le seul que `RUN_VALIDATION.sh` suppose :
- accepter `--sortie DIR`, `--module` et `--dossier`, plus les options globales
  (`--sans-figures`) ;
- écrire `resume.json` dans `DIR` (toute façade de `cfd-validation` le fait) ;
- rendre **0** s'il est conforme, **2** s'il ne l'est pas, autre chose en cas
  d'erreur (affiché « ERREUR » dans le récapitulatif).

Le récapitulatif détaille un test de table (`tables` dans `resume.json`), de
formules (`controles`) ou d'intégration (`sorties`) ; pour un autre contrôle, il
affiche le verdict seul.

**2. Une ligne dans `TESTS=(…)` de `RUN_VALIDATION.sh`** : répertoire, script,
options propres au test.

```bash
    "07_MON_TEST|07_mon_test.py|--combinaisons"
```

**3. (Facultatif) CMake** : une ligne dans `../CMakeLists.txt` donne une cible
`cmake --build build -t mon_test` et un test `ctest` :

```cmake
test_validation(mon_test 07_MON_TEST 07_mon_test.py --combinaisons)
```

**4. La copie de production** : le même script dans
`../VALIDATION_PRODUCTION/07_MON_TEST/`, sans option de démonstration
(`--defaut`) et avec `analyseur()` de son `tables_modele.py` au lieu
d'`argparse.ArgumentParser` (une option inconnue sort alors en 1, jamais en 2),
plus la même ligne dans son `RUN_VALIDATION.sh`. Ajouter le script à `SCRIPTS`
dans `tests/test_modele_aero.py` : le test du paquet vérifie qu'il n'accepte pas
`--defaut`.

Une option `--defaut` (démonstration seulement) est la bienvenue : elle fausse
le test exprès, pour montrer qu'il sait échouer et à quoi ressemble l'échec.
