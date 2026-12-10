#!/usr/bin/env python3
"""Le modèle élémentaire depuis Python : les arguments Fortran, une colonne chacun.

    bash construire.sh          # une fois, dans PYTHON/
    python 1_ELEMENTAIRE/exemple_elementaire.py

1. ce que f2py a lu dans le module ; 2. un point ; 3. une constante d'init qui
varie ; 4. des dispersions : ``c' = B + F · c``, contrôlé par les sondes.
"""

from __future__ import annotations

import pandas as pd
from modele_aero_elementaire import ModeleAeroElementaire

#: Un point, arguments de AERCAL seuls : ceux des phases d'init prennent 3_DONNEES/defauts_init.yaml.
POINT = {
    "mach":   0.8,
    "alpha":  5.0,
    "beta":   2.0,
    "xg":     1.0,
    "yg":     0.0,
    "zg":     0.0,
    "ipropu": 1,
    "dm":     5.0,
    "dn":     0.0,
    "p":      0.0,
    "q":      10.0,
    "r":      0.0,
    "alphap": 0.0,
    "betap":  0.0,
    "vit":    272.0,
    "pdyn":   45000.0,
}


def presentes(df: pd.DataFrame, colonnes: list[str]) -> list[str]:
    """Les colonnes que le module rend vraiment : sans COMMON de sondes, pas de valid_*."""
    return [c for c in colonnes if c in df.columns]


def main() -> None:
    modele = ModeleAeroElementaire()
    print("1. le module, lu par f2py")
    print(modele.decrire())

    print("\n2. un point : coefficients statiques, efforts amortissement compris, domaine")
    point = pd.DataFrame([POINT])
    sortie = modele.calcul_aero_elementaire(point)
    print(sortie[list(modele.signature_calcul.noms_sorties)].to_string(index=False))

    print("\n3. lref qui varie d'une ligne à l'autre : les phases d'init sont rappelées")
    balayage = pd.concat([point] * 3, ignore_index=True).assign(lref=[0.1, 0.2, 0.4])
    print(modele.calcul_aero_elementaire(balayage)[["lref", "cx", "cm", "my"]].to_string(index=False))

    dispersions = modele.DISPERSIONS
    if not dispersions:
        return
    print("\n4. n_tirage : biais et facteurs tirés hors du modèle (3_DONNEES/lois_dispersion.yaml)")
    tirages = modele.calcul_aero_elementaire(point, n_tirage=3, graine=1)  # 3 tirages × 1 point = 3 lignes
    coeff, (biais, facteur) = next((c, p) for c, p in dispersions.correspondance.items() if p[0])
    nominale, dispersee = dispersions.sondes[coeff]
    print(tirages[presentes(tirages, ["tirage", str(biais), facteur, nominale, dispersee, "cx"])].to_string(index=False))
    if nominale in tirages and dispersee in tirages:
        exact = (tirages[dispersee] == tirages[biais] + tirages[facteur] * tirages[nominale]).all()
        print(f"   {dispersee} = {biais} + {facteur} · {nominale}, au bit près : {'oui' if exact else 'NON'}")
    print("   sans n_tirage : un tirage neutre (tirage = 0)")


if __name__ == "__main__":
    main()
