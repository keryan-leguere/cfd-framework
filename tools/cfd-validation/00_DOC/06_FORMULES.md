# Test des formules

## 1. La question

Les tests de table vérifient que le code lit ses tables : au nœud, entre les
nœuds, au-delà. Ils ne disent rien de ce qu'il **fait** des valeurs lues. Un
coefficient se reconstruit en additionnant des tables et des incréments ; un
moment se transporte du point de référence au centre de gravité ; un véhicule
symétrique donne des efforts latéraux impairs en dérapage. Ce sont des
**exigences**, écrites dans la spécification, et ce test vérifie que le code les
tient — sur tout le domaine, pas sur trois cas choisis à la main.

Deux sortes de contrôle :

- une **formule** : une sortie du code doit valoir une expression de ce que rend
  le code (entrées, sondes, autres sorties) ;
- une **symétrie** : le code appelé au point miroir rend, sortie par sortie, la
  même valeur au signe près.

Les deux se complètent (§ 7) : une formule ne voit pas une faute que les sondes
reproduisent (une table lue au mauvais endroit, la formule recompose
fidèlement la valeur fausse) ; une symétrie ne voit pas une faute qui la
préserve (un signe de transport qui garde Cn impair).

## 2. Déclarer

```python
from cfd_validation import Formule, Symetrie

Formule(
    "CX", "cx",                                   # nom, sortie du code comparée
    famille="reconstruction",                     # regroupement au rapport
    expression="CX = CX_tab + ΔCX_β + ipropu·ΔCX_prop + biais",
    attendu=lambda d: ((d["valid_tab_cx"] + d["valid_tab_dcxb"])
                       + np.where(d["ipropu"] == 1, d["valid_tab_dcxp"], 0.0)) + d["biaicx"],
    description="d'où vient la formule",
)

Symetrie(
    "latérale",
    transformation={"beta": -1, "yg": -1, "dn": -1},    # ou une fonction DataFrame → DataFrame
    parites={"cx": 1, "cy": -1, "cz": 1, "cl": -1, "cm": 1, "cn": -1, "ierr": 1},
    fixes={"yref": 0.0},                                 # là où la symétrie est vraie
    rtol=1e-12, atol=1e-14, justification="…",
)
```

`attendu` reçoit le tableau rendu par l'évaluateur (avec `calcul_aero_elementaire` :
une colonne par argument, sortie et sonde) et rend une valeur par point. C'est
l'**oracle** : on l'écrit d'après la spécification. Une colonne absente est
refusée en nommant les colonnes disponibles ; une sonde NaN (table non lue sur
ce point) contre une sortie finie est un échec `NON_FINI`, jamais un accord.

Une symétrie s'exprime `s(S·x) = p·s(x)` : `S` change les entrées (le plus
souvent de signe — écrit `0.0 − x`, pour qu'aucun −0 n'entre dans les CSV),
`p = ±1` est la parité de la sortie. `fixes` impose des entrées sur tous les
points avant de tirer le miroir : une symétrie vraie à gouvernes nulles, ou pour
un point de référence dans le plan de symétrie.

## 3. Les points

Le domaine se parcourt en **hypercube latin** (`tirer_points(bornes, n, graine=)`,
`core/tirage.py`) : chaque entrée a exactement un point dans chacune des `n`
tranches de son intervalle, là où un tirage uniforme en laisse vides par hasard.
Une entrée à bornes entières (`(0, 1)` : `ipropu`) prend ses valeurs entières à
parts égales. La graine fixe le tirage : deux exécutions appellent le code aux
mêmes points, et `POINTS.csv` les garde.

Dans l'exemple, le domaine est celui de `3_DONNEES/defauts_calcul.yaml` pour les arguments de calcul
et `DOMAINE_INIT` pour ceux d'init (point de référence, longueur, surface, biais, dispersions) : une
formule de transport qui ignorerait `xref` passerait si `xref` ne bougeait pas.

Appels : un pour toutes les formules, deux par symétrie (le point, son miroir).

## 4. Critère et tolérances

`|code − attendu| ≤ atol + rtol·|attendu|` ; pour une symétrie, l'attendu est
`p·s(x)`, le code `s(S·x)`. Sans tolérance déclarée : **identité bit pour bit**.
Une formule écrite dans l'ordre des opérations du code doit retomber exactement,
et un changement de signe est exact. C'est le cas des six formules de l'exemple
(4000 points, 0 ULP), y compris le transport, écrit avec `ULREF = 1/LREF` comme
le Fortran le range à l'init. Diviser par `LREF` donnerait jusqu'à 128 ULP :
ce n'est pas une faute de formule, et l'on déclare alors une tolérance justifiée.

Les symétries ne retombent pas au bit près : au point miroir, chaque table est
interpolée dans la maille symétrique, où le poids `t` devient `1 − t` calculé
autrement. Mesuré : `|Δ| ≤ 4.4e-16`, jusqu'à 16 000 ULP sur un moment proche de
zéro. Déclaré : `1e-14 + 1e-12·|réf|`, un facteur 20 — et rien de plus : une
table non symétrique décalerait de 1e-4.

Chaque tolérance déclarée porte sa justification, reprise au rapport sous un
renvoi numéroté ; une tolérance par défaut est marquée comme telle.

## 5. L'attribution

Un contrôle en échec est rapproché de chaque entrée variable : discrétisée en
niveaux (ses valeurs si elles sont peu nombreuses, des classes de quantiles
sinon), puis le **V de Cramér** entre niveau et échec (`core/attribution.py`,
le même que pour le test d'intégration). Au-delà de 0.3, l'entrée est nommée,
avec le niveau le plus en échec : « L'échec dépend de ipropu (V = 1.00) : 100 %
des points en échec à ipropu = 1, 0 % ailleurs ». Sans entrée liée, le rapport
le dit : la formule entière est en cause.

## 6. Pièces et figures

Dans `sortie` :

| Pièce | Contenu |
|---|---|
| `formules.log` | Le rapport complet (tous les points en échec, les descriptions), écrit en dernier, avec le SHA-256 de chaque autre pièce. |
| `resume.json` | Verdict, environnement, domaine, et par contrôle : relation, tolérance, comptes, plus grands écarts, dépendances. `controles[]` : lu par `recapituler.py`. |
| `POINTS.csv` | Les points tirés, tels qu'envoyés au code. |
| `RESULTATS/<NN>_<contrôle>.csv` | Un point par ligne : entrées, `miroir_<entrée>` pour une symétrie, `valeur_ATTENDUE`, `valeur_CODE`, `ecart`, `ecart_rel`, `ulp`, `marge`, `statut`, `conforme`. Noms de fichier translittérés (`laterale_cy`). |
| `FIGURES/01_synthese` | Une barre par contrôle, groupés par famille : part identique, tolérée, en échec ; à droite, le plus grand écart en ULP. |
| `FIGURES/02_marges` | Pour chaque contrôle qui n'est pas identique bit pour bit, l'écart de chaque point contre l'attendu : la marge (Δ / tolérance, bande d'acceptation) ou, pour un contrôle bit pour bit — dont la marge est infinie au premier écart —, l'écart en **ULP signés** (symlog : 0 identique, ±1 voisins, 10¹⁵ une autre valeur). |
| `FIGURES/03_echec_<k>_<contrôle>` | Un contrôle en échec, selon chaque entrée variable, la plus liée d'abord (V au titre du panneau, en vermillon). |

Les nuages de plus de 1000 points sont tramés (`rasterized`) : axes et texte
restent vectoriels, le SVG reste léger.

## 7. Éprouvé sur le vrai code

Sur `MODELE_AERO` (2000 points, `04_FORMULES/04_formules.py`) : 50 contrôles
conformes. Les 26 formules (8 dispersions, 6 coefficients, 5 dérivées d'amortissement, 6 efforts, le domaine)
tombent au bit près, les 24 contrôles de symétrie dans la tolérance. Trois fautes, chacune attrapée par le seul contrôle
qui la concerne (`tests/test_modele_aero.py`) :

| Faute | Attrapée par | Pourquoi les autres passent |
|---|---|---|
| `--defaut` (simulée) : ΔCX_prop ajouté deux fois propulsion allumée | formule CX, attribuée à ipropu (V = 1) | le transport voit le même CX faux : Cm et Cn restent cohérents ; CX reste pair |
| Fortran : `CN = CN + RX·CY + RY·CX` (signe) | formule Cn seule | Cn faux reste impair sous la symétrie latérale |
| Fortran : `VG(5) = ABS(DN)` (table des gouvernes) | symétrie latérale de Cm seule | la sonde lit ce que lit le code : la formule de Cm recompose la valeur fausse |

## 8. API

```python
from cfd_validation import Formule, Symetrie, tirer_points, valider_formules, verifier_formules

res = valider_formules(formules, evaluer, points, symetries=[...], domaine=bornes,
                       identifiant="VAL-FOR-04", metadonnees={...}, sortie="FORMULES")
res.conforme, res.verdict, res.motifs_non_conformite
res.controle("CX").dependances      # (Dependance(entree, v, niveau, taux, taux_ailleurs), …)
res.controle("CX").resultats        # le DataFrame du CSV
verifier_formules(...)              # le calcul seul, sans rapport ni pièce
```

Couches : `core/tirage.py` (hypercube latin), `data/formules.py` (`Formule`,
`Symetrie`, `ErreurFormule`), `engine/formules.py` (`verifier_formules`,
`BilanControle`, `ResultatFormules`), `report/formules.py` (terminal, journal),
`report/figures_formules.py`, façade `formules.py`.
