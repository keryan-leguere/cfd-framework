#!/usr/bin/env python3
"""Inspection du modèle : une page HTML autonome pour regarder ses tables et ses lois.

    python OUTILS/inspecter_modele.py                      # VALIDATION/tables_modele.py, module aerolib
    python OUTILS/inspecter_modele.py --tables VALIDATION_PRODUCTION/tables_modele.py
    python OUTILS/inspecter_modele.py --resultats VALIDATION/01_LECTURE_TABLES/SORTIE/nominal …
    python OUTILS/inspecter_modele.py --sans-resultats --sortie /chemin/inspection.html

Tout vient de ce qui est déjà déclaré pour la validation : les tables de
``declarer_tables(modele)`` (valeurs et grilles lues dans le COMMON, consignes,
conditions, axes en valeur absolue), les ``LIBELLES``, les lois de
``ModeleAero.FICHIER_LOIS``. Rien n'est jugé : c'est le support pour **voir**.

Par défaut, la page relit aussi les résultats de la dernière campagne
(``VALIDATION/<TEST>/SORTIE/RUN_VALIDATION``, ceux qu'écrit RUN_VALIDATION.sh)
quand ils existent : verdict de chaque test, et, pour les trois tests de table,
le détail par table (nœuds en échec, faces des bornes, groupes d'interpolation).
Chaque table jugée porte son empreinte : des résultats obtenus sur une autre
version de la table sont montrés, marqués ≠.

Pièce : ``--sortie`` (défaut ``MODELE_AERO/SORTIE/INSPECTION/inspection.html``,
effacé par ``nettoyer``), un seul fichier, sans réseau : il se copie seul et
s'ouvre dans un navigateur. Code de sortie 0, ou 1 si le modèle ne se charge pas.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from cfd_validation import ErreurSpecification, ecrire_inspection

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent  # MODELE_AERO/
TABLES = RACINE / "VALIDATION" / "tables_modele.py"
SORTIE = RACINE / "SORTIE" / "INSPECTION" / "inspection.html"


def charger_tables(chemin: Path) -> ModuleType:
    """``tables_modele.py`` importé depuis son chemin (il importe lui-même ModeleAero)."""
    spec = importlib.util.spec_from_file_location(f"_tables_{abs(hash(str(chemin)))}", chemin)
    if spec is None or spec.loader is None:
        raise SystemExit(f"erreur : {chemin} n'est pas importable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def resultats_par_defaut(validation: Path) -> list[Path]:
    """Les sorties de la dernière campagne : ``<TEST>/SORTIE/RUN_VALIDATION`` qui ont un resume.json."""
    return sorted(p.parent for p in validation.glob("*/SORTIE/RUN_VALIDATION/resume.json"))


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tables", type=Path, default=TABLES, help="tables_modele.py à lire (défaut VALIDATION/)")
    p.add_argument("--module", default=None, help="module f2py (défaut ModeleAero.BIBLIOTHEQUE)")
    p.add_argument("--dossier", type=Path, default=None, help="où chercher le module (défaut PYTHON/)")
    p.add_argument("--sortie", type=Path, default=SORTIE, help="fichier HTML (défaut SORTIE/INSPECTION/inspection.html)")
    p.add_argument("--resultats", type=Path, nargs="+", default=None, metavar="DOSSIER",
                   help="dossiers de sortie de contrôles à relire (défaut : <TEST>/SORTIE/RUN_VALIDATION du "
                        "dossier de --tables)")
    p.add_argument("--sans-resultats", action="store_true", help="ne relire aucun résultat de contrôle")
    p.add_argument("--sans-lois", action="store_true", help="ne pas montrer les lois de dispersion")
    p.add_argument("--date", default=None, help="date affichée (défaut : aujourd'hui ; la fixer rend la page reproductible)")
    args = p.parse_args(argv)

    chemin_tables = args.tables.resolve()
    tm = charger_tables(chemin_tables)
    modele = tm.charger_modele(args.module or tm.ModeleAero.BIBLIOTHEQUE, args.dossier or tm.PYTHON)
    if modele is None:
        return 1
    tables = tm.declarer_tables(modele)
    classe = type(modele)
    lois = None
    if not args.sans_lois and getattr(classe, "FICHIER_LOIS", None):
        lois = classe.chemin_fichier(classe.FICHIER_LOIS)
    resultats: list[Path] = []
    if not args.sans_resultats:
        resultats = list(args.resultats) if args.resultats else resultats_par_defaut(chemin_tables.parent)
    try:
        chemin = ecrire_inspection(
            tables, args.sortie, lois=lois, libelles=getattr(tm, "LIBELLES", None), verifications=resultats,
            metadonnees={**tm.metadonnees(modele, "inspection"), "tables déclarées": str(chemin_tables)},
            titre=f"Inspection — {getattr(classe, 'NOM', classe.__name__)} {getattr(classe, 'VERSION', '')}".strip(),
            date=args.date,
        )
    except ErreurSpecification as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    taille = chemin.stat().st_size / 1024
    print(f"{len(tables)} tables, {'lois de ' + lois.name if lois else 'sans lois'}, "
          f"{len(resultats)} contrôle(s) relu(s)")
    for r in resultats:
        print(f"  {r}")
    print(f"→ {chemin} ({taille:.0f} ko) — ouvrir dans un navigateur")
    return 0


if __name__ == "__main__":
    sys.exit(main())
