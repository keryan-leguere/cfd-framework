#!/usr/bin/env python3
"""Appeler le modèle élémentaire MODELE_AERO : les arguments Fortran, une colonne chacun.

    bash construire.sh          # une fois, dans PYTHON/
    python 1_ELEMENTAIRE/exemple_elementaire.py

Le minimum à copier dans un script. D'un autre dossier, remplacer l'import par
``OUTILS/charger_modele.py`` (voir sa notice) :

    ModeleAeroElementaire = charger_modele("/chemin/MODELE_AERO").ModeleAeroElementaire

(généré par OUTILS/generer_exemple_elementaire.py)
"""

from __future__ import annotations

import itertools

import pandas as pd
from modele_aero_elementaire import ModeleAeroElementaire

#: Un point : les arguments de AERCAL, tous obligatoires. Ceux des phases d'init sont
#: facultatifs : absents, ils valent ce qu'écrit 3_DONNEES/defauts_init.yaml.
POINT = {
    "mach":   0.8,
    "alpha":  0.0,
    "beta":   0.0,
    "xg":     1.2,
    "yg":     0.0,
    "zg":     0.0,
    "ipropu": 0,
    "dm":     0.0,
    "dn":     0.0,
    "p":      0.0,
    "q":      0.0,
    "r":      0.0,
    "alphap": 0.0,
    "betap":  0.0,
    "vit":    272.0,
    "pdyn":   45000.0,
}
#: Ce qu'on fait varier : le produit croisé, le reste à sa valeur dans POINT.
BALAYAGE = {
    "mach":  [0.3, 0.725, 1.15, 1.575, 2.0],
    "alpha": [-20.0, -10.0, 0.0, 10.0, 20.0],
}


def plan() -> pd.DataFrame:
    """Une ligne par calcul."""
    return pd.DataFrame([{**POINT, **dict(zip(BALAYAGE, v))} for v in itertools.product(*BALAYAGE.values())])


def main() -> None:
    modele = ModeleAeroElementaire()  # verbose=False : aucun affichage, pour tous ses calculs
    print(modele.decrire())

    sortie = modele.calcul_aero_elementaire(plan())  # csv="resultats.csv" : écrit aussi un fichier
    sorties = list(modele.signature_calcul.noms_sorties)
    with pd.option_context("display.width", 160, "display.max_columns", 12):
        print(sortie[[*BALAYAGE, *sorties]].head(8).to_string(index=False, max_cols=12))

    if modele.DISPERSIONS:  # biais et facteurs tirés hors du modèle (3_DONNEES/lois_dispersion.yaml)
        disperse = modele.calcul_aero_elementaire(plan().head(1), n_tirage=100, graine=1)
        print(disperse[sorties].describe().loc[["mean", "std", "min", "max"]].to_string(max_cols=8))


if __name__ == "__main__":
    main()
