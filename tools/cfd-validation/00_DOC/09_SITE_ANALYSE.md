# Le site d'analyse des résultats

`ecrire_caracterisation(donnees, "CARTE_IDENTITE.html")` écrit **un seul fichier HTML**, sans
dépendance ni réseau, où l'on explore les résultats d'un modèle. C'est le pendant de la page
d'inspection (`07_INSPECTION.md`), qui montre, elle, les **tables** du code et les contrôles de
la validation. Rien n'est jugé ici : le site montre.

Sur l'exemple : `python CARACTERISTIQUE_MODELE/caracteriser.py --site-seul`. Le mode d'emploi des
pages est dans `CARACTERISTIQUE_MODELE/README.md` ; ce qui suit est pour qui veut l'alimenter.

## 1. Les données

Un dictionnaire ; `titre` et `familles` sont obligatoires, le reste apparaît s'il est donné.

| Clé | Contenu |
|:--|:--|
| `titre`, `sous_titre`, `date` | l'en-tête ; `date` fixée, le fichier est reproductible octet pour octet |
| `configurations` | `nom`, `libelle`, `xg` (m, depuis le nez, x vers l'avant) : une couleur ou un trait chacune |
| `sections` | `cle`, `titre` : les groupes du menu |
| `familles` | les courbes et les cartes (ci-dessous) |
| `chiffres`, `identite`, `avertissements` | la vue d'ensemble |
| `silhouette` | une image en `data:` et son cadre `x0, x1, z0, z1` en mètres |
| `domaines` | `mach`, `idomai`, `noms` : bandes de régime derrière les courbes en Mach |
| `point` | la page « Point de vol » : tables, grandeurs, curseurs |

## 2. Une famille

```python
{"id": "B_POLAIRES/01_INCIDENCE", "section": "B_POLAIRES", "titre": "Polaires en incidence",
 "genre": "courbes",                       # ou "carte" (avec "y"), "poles", "diagramme"
 "x": {"col": "alpha", "nom": "Incidence", "symbole": r"$\alpha$", "unite": "°"},
 "dims": [{"col": "mach", "symbole": "$M$", "unite": "-"}],     # ce qu'on fixe ou superpose
 "grandeurs": [{"cle": "CN", "col": "CN", "nom": "Coefficient de force normale",
                "symbole": "$C_N$", "unite": "-", "reperes": [[0.5, "butée"]]}],
 "sources": [{"conf": "PLEIN", "col": {"alpha": [...], "mach": [...], "CN": [...]}}]}
```

- Les colonnes d'une source ont toutes la même longueur : c'est la table telle quelle. La page
  filtre, met en grille et interpole elle-même.
- Une valeur absente (`NaN`) reste un trou : une courbe s'y coupe, une maille de carte dont un coin
  manque n'est pas peinte. Rien n'est extrapolé.
- Facultatif : `tirages` (mêmes colonnes plus `tirage`, pour un faisceau dispersé), `iso_finesse`,
  `domaines`, `butee_x`, `butees_y`, `manquant` et `non_equilibre` (légendes des zones hachurées),
  `fichiers` (figures du rapport à lier).
- Une famille de genre inconnu, déclarée deux fois ou aux colonnes inégales est refusée.

Les nombres sont écrits avec sept chiffres significatifs : assez pour lire, pas pour valider. Les
tests de `VALIDATION/` travaillent, eux, sur les valeurs exactes.

## 3. Comment c'est fait

`report/caracterisation.py` assemble `report/caracterisation_web/` : gabarit, style et scripts
`10_donnees` (tables), `20_courbes`, `30_carte` (bandes et iso-lignes), `40_silhouette`, sans DOM et
testés sous node (`node tests/caracterisation_js/executer.js`), puis `90_main` (interface). Ils
réutilisent deux scripts de la page d'inspection, sur le même espace de noms `CFDI`. Aucun module
ES : Firefox les refuse sur une page `file://`.
