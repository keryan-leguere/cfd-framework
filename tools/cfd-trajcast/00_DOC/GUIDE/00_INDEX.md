# Guide utilisateur — une page par fonctionnalité

Chaque page dit **à quoi sert** la commande, **ce qu'il faut** pour la lancer, **toutes
ses options**, des **exemples** du plus simple au plus complet, **ce qu'elle écrit** et
les **pièges** connus. Les détails techniques (modèles, mesures, choix de conception)
restent dans les documents numérotés de `00_DOC/`, cités en fin de page.

`tests/test_doc_guides.py` vérifie que chaque option de chaque commande figure dans sa
page : un guide ne peut pas prendre de retard sur la ligne de commande.

| Je veux… | Commande | Page |
|---|---|---|
| récupérer l'exemple, savoir si la machine sait rendre | `exemple`, `diagnostic` | [01](01_EXEMPLE_ET_DIAGNOSTIC.md) |
| vérifier qu'un YAML est bien compris, sans rien rendre | `check` | [02](02_CHECK.md) |
| la vidéo de présentation (vues, télémétrie, habillage) | `rendre` | [03](03_RENDRE.md) |
| une seule image, pour régler une caméra | `image` | [04](04_IMAGE.md) |
| le vol entier : figure d'article, schéma, vidéo | `ensemble` | [05](05_ENSEMBLE.md) |
| le vent le long du vol : roses et profil | `vent` | [06](06_VENT.md) |
| me promener dans le vol, à la souris | `gui` | [07](07_GUI.md) |
| la trajectoire telle que lue, en CSV | `exporter` | [08](08_EXPORTER.md) |
| lire et analyser un lot de tirs (conditions de vol) | `lot`, `analyser` | [09](09_LOT_ET_ANALYSER.md) |

## Parcours type

```bash
cfd-trajcast diagnostic                      # 1. la machine sait-elle rendre ?
cfd-trajcast exemple ex/ && cd ex            # 2. partir de l'exemple
cfd-trajcast check CONFIG.yaml               # 3. adapter le YAML jusqu'à ce que check passe
cfd-trajcast image CONFIG.yaml --t 10        # 4. régler les caméras image par image
cfd-trajcast rendre CONFIG.yaml --apercu     # 5. aperçu rapide (540p, 15 ips)
cfd-trajcast rendre CONFIG.yaml              # 6. la vidéo finale (tous les cœurs sauf un)
cfd-trajcast ensemble CONFIG.yaml            # 7. la figure du vol entier pour le rapport
```

## Ce qui est commun à toutes les commandes

**Le fichier YAML.** Une configuration par vidéo ; seules `trajectoire` et `maquette`
sont obligatoires. Les chemins y sont relatifs au YAML. Une clé inconnue est refusée en
nommant les clés permises. Référence de toutes les clés : `../02_CONFIGURATION.md`.
Les YAML de `01_EXEMPLE/` sont commentés et proposent, en commentaire, les variantes
de chaque section : on les copie et on décommente.

**Codes de retour** (pour les scripts) :

| Code | Sens |
|---|---|
| 0 | terminé ; des alertes ont pu être affichées |
| 1 | entrée illisible : fichier absent, clé inconnue, colonne introuvable, option invalide |
| 2 | un contrôle est en erreur (`check`, `lot`, `analyser`), ou aucun rendu possible (`diagnostic`) |

**Fichiers écrits.** Sans option de sortie, tout s'écrit **à côté du YAML**, sous le nom
du YAML suivi d'un suffixe (`CONFIG.mp4`, `CONFIG_apercu.mp4`, `CONFIG_ensemble.pdf`…).
Un fichier existant est remplacé.

**Options vidéo partagées** par `rendre`, `ensemble --video` et `vent --video` :

| Option | Effet |
|---|---|
| `--apercu` | 540p au plus, 15 ips au plus, encodage rapide : pour régler, pas pour livrer |
| `--ips N` | images par seconde ; prime sur `video.ips` du YAML **et** sur le plafond de `--apercu` |
| `-j N`, `--processus N` | processus qui fabriquent les images : `-2` tous les cœurs sauf un (défaut), `-1` tous, `0` réglage prudent (cœurs − 2, au plus 6), `N` exactement N, `1` en série |

La cadence ne change pas la durée de la vidéo : 60 ips, c'est deux fois plus d'images
à calculer qu'à 30. Avec `-1`, `-2` et `0`, le nombre de processus est aussi borné par la
mémoire disponible (≈ 1,8 Go par processus en 4K) ; un `N` explicite ne l'est pas.

**`--sans-cache`.** Une trajectoire RocketPy (`source: rocketpy`) et la tessellation d'un
STEP sont gardées sur disque (`$CFD_TRAJCAST_CACHE`, `0` pour désactiver). `--sans-cache`
refait le calcul ; inutile pour un CSV.

**Depuis Python.** Chaque commande a son équivalent (`Film`, `VueEnsemble`, `VueVent`,
`Trajectoire`, `Lot`), donné en fin de page.

**Sans script console** (lanceur cassé, `module load` d'un conteneur) :
`python3 -m cfd_trajcast <commande> …` fait exactement la même chose.
