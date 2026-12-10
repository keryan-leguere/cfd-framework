"""Encapsulation primaire du modèle aéro : le Fortran tel quel, sur un DataFrame.

    sys.path.insert(0, "PYTHON/1_ELEMENTAIRE")
    from modele_aero_elementaire import ModeleAeroElementaire

    modele = ModeleAeroElementaire()
    modele.calcul_aero_elementaire(df)                           # un tirage neutre
    modele.calcul_aero_elementaire(df, n_tirage=300, graine=1)   # 300 tirages × chaque ligne
    modele.calcul_aero_elementaire(df, verbose=False)            # sans affichage

Ce fichier **configure** : quel module, quelles phases, quels fichiers de données
(``3_DONNEES/``). La mécanique f2py est dans ``modele_f2py.py``, la gestion des
tirages dans le paquet cfd_validation (``Dispersions``). C'est cette classe que
``VALIDATION/`` juge. Les conversions et les sorties de l'utilisateur sont dans
la surcouche, ``2_SURCOUCHE/modele_aero.py``.

OUTILS/generer_classe.py écrit ce fichier pour un autre code ; OUTILS/charger_modele.py
le charge depuis n'importe quel dossier.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd

from cfd_validation import Dispersions, SuiviCalcul

PYTHON = Path(__file__).resolve().parents[1]
if str(PYTHON) not in sys.path:
    sys.path.insert(0, str(PYTHON))

from modele_f2py import ModeleF2py  # noqa: E402

DONNEES = PYTHON / "3_DONNEES"


class ModeleAeroElementaire(ModeleF2py):
    """AERINI, AERCFG, AERDSP puis AERCAL, avec leurs arguments Fortran en colonnes."""

    NOM:             ClassVar[str] = "MODELE_AERO"
    VERSION:         ClassVar[str] = "1.0"

    BIBLIOTHEQUE:    ClassVar[str] = "aerolib"  # le module de construire.sh
    DOSSIER:         ClassVar[str | Path | None] = PYTHON  # où le chercher
    PHASES_INIT:     ClassVar[tuple[str, ...]] = ("aerini", "aercfg", "aerdsp")
    PHASE_CALCUL:    ClassVar[str] = "aercal"
    SONDES:          ClassVar[tuple[str, ...]] = ("probe", "prbdsp")  # COMMON de sondes ; () : aucune

    FICHIER_DEFAUTS: ClassVar[str | Path | None] = DONNEES / "defauts_init.yaml"
    FICHIER_CALCUL:  ClassVar[str | Path | None] = DONNEES / "defauts_calcul.yaml"
    # Dispersions(None) : modèle sans dispersion
    DISPERSIONS:     ClassVar[Dispersions] = Dispersions(DONNEES / "lois_dispersion.yaml")

    @classmethod
    def defauts_init(cls) -> dict[str, Any]:
        """Les valeurs par défaut des phases d'init : le YAML, et le tirage neutre des lois."""
        return cls.DISPERSIONS.completer(super().defauts_init())

    def calcul_aero_elementaire(self, entrees: pd.DataFrame, n_tirage: int | None = None, *,
                                graine: int | None = None, methode: str = "mc", csv: str | Path | None = None,
                                verbose: bool | None = None, progres: Callable[[int], None] | None = None,
                                ) -> pd.DataFrame:
        """Arguments de AERCAL (ceux d'init facultatifs) → l'entrée, les sorties et les sondes.

        ``n_tirage`` : chaque ligne rejouée pour ``n_tirage`` tirages des lois, numérotés
        dans la colonne ``tirage`` ; sans lui, un tirage neutre (numéro 0). ``verbose`` : affiche plan,
        avancement et bilan (absent : celui de l'objet, vrai) ; ``progres`` le remplace (surcouche).
        """
        df = self.DISPERSIONS.croiser(entrees, n_tirage, graine=graine, methode=methode)
        actif = progres is None and (self.verbose if verbose is None else verbose)
        sorties = self.signature_calcul.sorties
        with SuiviCalcul(self.NOM, self.VERSION, "calcul_aero_elementaire", entrees, len(df), actif=actif,
                         module=self.bibliotheque.__file__, n_tirage=n_tirage) as suivi:
            sortie = self.calcul_elementaire(self.completer_init(df), csv=csv, progres=progres or suivi.avancer)
            suivi.bilan(sortie, {a.nom: {} for a in sorties if a.entier}, resultats=[a.nom for a in sorties], csv=csv)
        return sortie
