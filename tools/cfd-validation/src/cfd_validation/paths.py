"""Où trouver les données livrées avec le paquet.

L'exemple est une donnée de paquet : un simple ``pip install`` suffit, rien
n'est résolu relativement au dépôt.
"""

from __future__ import annotations

from pathlib import Path

#: Racine du paquet installé.
PACKAGE_DIR = Path(__file__).resolve().parent

#: Dossier des exemples livrés.
EXEMPLE_DIR = PACKAGE_DIR / "01_EXEMPLE"

#: Seul exemple recopié par ``cfd-validation exemple`` : le projet Fortran encapsulé.
MODELE_AERO_DIR = EXEMPLE_DIR / "MODELE_AERO"

__all__ = ["EXEMPLE_DIR", "MODELE_AERO_DIR", "PACKAGE_DIR"]
