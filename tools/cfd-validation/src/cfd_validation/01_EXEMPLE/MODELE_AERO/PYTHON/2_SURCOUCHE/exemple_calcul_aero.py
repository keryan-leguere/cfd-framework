#!/usr/bin/env python3
"""Appeler la surcouche de MODELE_AERO : des paramètres de vol aux coefficients et aux efforts.

    bash construire.sh          # une fois, dans PYTHON/
    python 2_SURCOUCHE/exemple_calcul_aero.py

Le minimum à copier dans un script. D'un autre dossier, remplacer l'import par
``OUTILS/charger_modele.py`` (voir sa notice) :

    ModeleAero = charger_modele("/chemin/MODELE_AERO").ModeleAero

(généré par OUTILS/generer_exemple_surcouche.py)
"""

from __future__ import annotations

import itertools

import pandas as pd
from modele_aero import ModeleAero

#: Un point : les paramètres, tous obligatoires. Axes corps FRD, origine au nez, CDG en mètres.
POINT = {
    "Mach":        0.8,   # nombre de Mach
    "Altitude_m":  0.0,   # altitude pression, géopotentielle en atmosphère standard (m)
    "alpha_deg":   0.0,   # incidence (deg)
    "beta_deg":    0.0,   # dérapage (deg)
    "DL":          0.0,   # braquage en roulis (deg)
    "DM":          0.0,   # braquage en tangage (deg)
    "DN":          0.0,   # braquage en lacet (deg)
    "P_deg":       0.0,   # vitesse de roulis (deg/s)
    "Q_deg":       0.0,   # vitesse de tangage (deg/s)
    "R_deg":       0.0,   # vitesse de lacet (deg/s)
    "alpha_point": 0.0,   # dérivée de l'incidence (deg/s)
    "beta_point":  0.0,   # dérivée du dérapage (deg/s)
    "xcdg":        -3.7,  # CDG depuis le nez, x vers l'avant (m) : négatif
    "ycdg":        0.0,   # CDG depuis le nez, y à droite (m)
    "zcdg":        0.0,   # CDG depuis le nez, z vers le bas (m)
    "iPropu":      0,     # propulsion : 0 éteinte, 1 allumée
    "PP1":         0.0,   # paramètre propulsif 1
    "PP2":         0.0,   # paramètre propulsif 2
    "PP3":         0.0,   # paramètre propulsif 3
}
#: Ce qu'on fait varier : le produit croisé, le reste à sa valeur dans POINT.
BALAYAGE = {
    "Mach":      [0.3, 0.725, 1.15, 1.575, 2.0],
    "alpha_deg": [-20.0, -10.0, 0.0, 10.0, 20.0],
}


def plan() -> pd.DataFrame:
    """Une ligne par calcul."""
    return pd.DataFrame([{**POINT, **dict(zip(BALAYAGE, v))} for v in itertools.product(*BALAYAGE.values())])


def main() -> None:
    modele = ModeleAero()  # verbose=False : aucun affichage, pour tous ses calculs
    print("Sorties")
    for nom, sens in modele.SORTIES.items():
        print(f"  {nom:<7s} {sens}")

    sortie = modele.calcul_aero(plan())  # csv="resultats.csv" : écrit aussi un fichier
    with pd.option_context("display.width", 160, "display.max_columns", 20):
        print(sortie[[*BALAYAGE, "CA", "CN", "CY", "Cl", "Cm", "Cn", "Fx", "Fz", "My", "iDomai"]].head(8).to_string(index=False))

    if modele.elementaire.DISPERSIONS:  # biais et facteurs tirés hors du modèle (3_DONNEES/lois_dispersion.yaml)
        disperse = modele.calcul_aero(plan().head(1), n_tirage=100, graine=1)
        print(disperse[["CA", "CN", "Cm", "Fx", "Fz", "My"]].describe().loc[["mean", "std", "min", "max"]].to_string())


if __name__ == "__main__":
    main()
