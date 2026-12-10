"""Inspection d'un modèle : une page HTML autonome pour regarder ses tables et ses lois.

Ce n'est pas un contrôle — rien n'y est jugé. C'est le support pour **voir** ce
que les contrôles vérifient : chaque table déclarée (``TableReference``) en
coupes 1D et en grille, ses consignes hors bornes, ses conditions de lecture,
ses axes en valeur absolue, les nœuds qui méritent un coup d'œil ; les lois de
dispersion et la bande qu'elles donnent autour de chaque table ; et, si on les
lui donne, ce que les contrôles déjà passés ont dit de chaque table ::

    from cfd_validation import ecrire_inspection

    ecrire_inspection(
        declarer_tables(modele), "INSPECTION/inspection.html",
        lois="PYTHON/3_DONNEES/lois_dispersion.yaml",
        libelles=LIBELLES,
        verifications=["VALIDATION/01_LECTURE_TABLES/SORTIE/RUN_VALIDATION", …],
    )

La page est un seul fichier, sans réseau ni installation : elle se copie sur un
poste isolé et s'ouvre dans un navigateur. L'état de la vue (table, coupe,
axes fixés) vit dans l'URL : un lien montre exactement ce qu'on a regardé.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from cfd_validation.core.singularites import SEUIL
from cfd_validation.data.lois import LoisDispersion, lire_lois
from cfd_validation.data.tables import TableReference
from cfd_validation.data.verifications import Verification, lire_verifications
from cfd_validation.engine.inspection import construire_inspection
from cfd_validation.report.inspection import rendre_inspection

__all__ = ["ecrire_inspection"]


def ecrire_inspection(
    tables: Sequence[TableReference],
    chemin: str | Path = "inspection.html",
    *,
    lois: LoisDispersion | Mapping[str, Any] | str | Path | None = None,
    convention: str | None = None,
    libelles: Mapping[str, Any] | None = None,
    verifications: Sequence[str | Path | Verification] = (),
    metadonnees: Mapping[str, Any] | None = None,
    titre: str = "Inspection du modèle",
    date: str | None = None,
    seuil_singularites: float = SEUIL,
) -> Path:
    """Écrit la page d'inspection et rend son chemin.

    Parameters
    ----------
    tables
        Les tables, telles que déclarées pour les contrôles.
    chemin
        Le fichier HTML à écrire (dossier créé au besoin).
    lois
        Lois de dispersion : chemin d'un YAML (``{convention, lois}``), dict de
        lois au format cfd-dispersion, ou ``LoisDispersion``. Une loi s'attache à
        la table de même nom (ou à celle de sa clé ``table``).
    convention
        ``lineaire``, ``pourcentage`` ou ``relatif`` ; l'emporte sur le fichier.
    libelles
        ``{axe ou table: libellé | (libellé, unité)}``, mathtext accepté — le
        ``LIBELLES`` des tests de table.
    verifications
        Dossiers de sortie de contrôles (chacun avec son ``resume.json``) : leurs
        verdicts, et pour les tests de table le détail par table.
    metadonnees
        Ce qui identifie le code inspecté, en tête de page.
    date
        Date affichée ; par défaut, celle du jour. La fixer rend le fichier
        reproductible octet pour octet.
    seuil_singularites
        Score au-delà duquel un nœud est signalé « à regarder ».
    """
    from cfd_validation import __version__

    verifs = [v if isinstance(v, Verification) else lire_verifications([v])[0] for v in verifications]
    lois_lues = None if lois is None else lire_lois(lois, convention=convention)
    donnees = construire_inspection(
        tables, lois=lois_lues, libelles=libelles, verifications=verifs, metadonnees=metadonnees,
        titre=titre, date=date, seuil_singularites=seuil_singularites,
    )
    sortie = Path(chemin)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(rendre_inspection(donnees, version=__version__), encoding="utf-8")
    return sortie
