#!/usr/bin/env python3
"""La surcouche depuis Python : paramètres d'usage en entrée, CA, CN, Cm, efforts en sortie.

    bash construire.sh          # une fois, dans PYTHON/
    python 2_SURCOUCHE/exemple_calcul_aero.py
"""

from __future__ import annotations

import itertools

import pandas as pd
from modele_aero import PREFIXE, ModeleAero


def plan() -> pd.DataFrame:
    """Mach × incidence × dérapage × propulsion, les autres paramètres à leur valeur de référence."""
    reference = {nom: ref for nom, (ref, _, _, _) in ModeleAero.PARAMETRES.items()}
    axes = itertools.product([0.3, 0.7, 0.9, 1.2, 1.6, 2.4], [-15.0, -2.0, 0.0, 5.0, 15.0], [-6.0, 0.0, 4.0], [0, 1])
    return pd.DataFrame([
        {"cas": f"C{i:03d}", **reference, "mach": m, "alpha": a, "beta": b, "ipropu": p,
         "altitude": 3000.0, "dm": 5.0, "q": 10.0, "xg_mm": 1050.0, "zg_mm": 8.0}
        for i, (m, a, b, p) in enumerate(axes)
    ])


def main() -> None:
    modele = ModeleAero()
    print("Paramètres")
    for nom, (*_, sens) in modele.PARAMETRES.items():
        print(f"  {nom:<12s} {sens}")
    print("Sorties")
    for nom, sens in modele.SORTIES.items():
        print(f"  {nom:<12s} {sens}")

    sortie = modele.calcul_aero(plan())
    elem = sortie.columns.str.startswith(PREFIXE)
    print(f"\n{len(sortie)} cas, {sortie.shape[1]} colonnes dont {elem.sum()} préfixées {PREFIXE}")
    with pd.option_context("display.width", 160, "display.max_columns", 20):
        print(sortie[["cas", "mach", "alpha", "CN", "CA", "Cm", "Cm_tot", "fz", "my", "domaine", "elem_cz"]]
              .head(6).to_string(index=False))
    print("Cm : statique ; Cm_tot et my : amortissement compris (q = 10 °/s)")
    print("état     :", sortie["etat"].value_counts().to_dict())
    print("domaines :", sortie["domaine"].value_counts().to_dict())


if __name__ == "__main__":
    main()
