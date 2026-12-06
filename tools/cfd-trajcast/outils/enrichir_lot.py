"""Ajoute NPR et phi aux CSV du lot d'exemple (``01_EXEMPLE/LOT/``) ; relançable sans effet.

Le lot repris de cfd-traj n'a ni rapport de détente tuyère ni roulis aérodynamique.
Pour exercer les colonnes libres « axe » et le contrôle de φa, on les fabrique :

* ``NPR = p(0) / p(h)`` : chambre à la pression du sol, détente vers l'ambiante, donc
  1 au niveau de la mer et croissant avec l'altitude (≈ 2 500 à 56 km) ;
* ``phi = φa(α, β)``, convention de cfd-doe (``core/conditions.roulis_aerodynamique``).

    python outils/enrichir_lot.py [DOSSIER]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from cfd_trajcast.core.atmosphere import P0, pression
from cfd_trajcast.core.conditions import roulis_aerodynamique
from cfd_trajcast.paths import EXEMPLE_DIR


def enrichir(chemin: Path) -> None:
    df = pd.read_csv(chemin)
    df["NPR"] = (P0 / pression(df["Altitude"].to_numpy())).round(6)
    df["phi"] = roulis_aerodynamique(df["alpha"].to_numpy(), df["beta"].to_numpy()).round(7)
    df.to_csv(chemin, index=False, float_format="%.9g")


def main() -> None:
    dossier = Path(sys.argv[1]) if len(sys.argv) > 1 else EXEMPLE_DIR / "LOT"
    fichiers = sorted(dossier.glob("tir_*.csv"))
    for f in fichiers:
        enrichir(f)
    print(f"{len(fichiers)} fichier(s) enrichi(s) dans {dossier}")


if __name__ == "__main__":
    main()
