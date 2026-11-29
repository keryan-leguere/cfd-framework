#!/usr/bin/env python3
"""Récapitulatif de la validation : un test par ligne, conforme ou non, et à combien de pour cent.

    python recapituler.py SORTIE 01_LECTURE_TABLES:0:01_LECTURE_TABLES/SORTIE/RUN_VALIDATION 02_AUTRE:2 …

Appelé par RUN_VALIDATION.sh, qui lui passe chaque test, son code de retour
(0 conforme, 2 non conforme, autre : le script a échoué) et le dossier de ses
pièces — ``SORTIE/<TEST>/`` quand il est omis. Lit le ``resume.json`` que
chaque test y a écrit (sa sortie terminal est à côté : ``<dossier>.txt``) et
écrit ``SORTIE/RECAP.txt``. Bibliothèque standard seulement.

Code de retour : 0 si tous les tests sont conformes, 1 sinon.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LARGEUR = 78


def _pourcent(bons: int, total: int) -> str:
    if total == 0:
        return "—"
    if bons == total:
        return "100 %"
    p = 100.0 * bons / total
    return f"{min(p, 99.9):.1f} %"  # jamais « 100 % » tant qu'une valeur manque


def _ligne_test(nom: str, code: int, pieces: Path, terminal: str) -> tuple[bool, list[str]]:
    """(conforme, lignes du récapitulatif) pour un test."""
    resume_json = pieces / "resume.json"
    if code not in (0, 2) or not resume_json.exists():
        return False, [f"{nom:<24s} ERREUR        le script a échoué (code {code}) : voir {terminal}"]
    r: dict[str, Any] = json.loads(resume_json.read_text(encoding="utf-8"))
    conforme = bool(r.get("conforme")) and code == 0
    lignes = []
    tables = r.get("tables")
    if isinstance(tables, list):  # tests de table (lecture, bornes, interpolation)
        appels = sum(int(t["appels"]) for t in tables)
        bons = appels - sum(int(t["echecs"]) for t in tables)
        ok = sum(bool(t["conforme"]) for t in tables)
        lignes.append(f"{nom:<24s} {'CONFORME' if conforme else 'NON CONFORME':<13s} "
                      f"{ok}/{len(tables)} tables, {appels} appels".ljust(64) + f"{_pourcent(bons, appels):>9s}")
        for t in tables:
            if not t["conforme"]:
                lignes.append(f"{'':<24s}   ✗ {t['nom']} : {t['echecs']}/{t['appels']} en échec")
    elif isinstance(r.get("sorties"), list):  # test d'intégration
        sorties = r["sorties"]
        lignes_ref = int(r.get("structure", {}).get("lignes_reference", 0))
        total = lignes_ref * len(sorties)  # une ligne absente du test compte comme valeur en échec
        bons = sum(int(b["identiques"]) + int(b["toleres"]) for b in sorties)
        ok = sum(int(b["hors_tolerance"]) == 0 and int(b["non_finis"]) == 0 and int(b["n"]) == lignes_ref for b in sorties)
        lignes.append(f"{nom:<24s} {'CONFORME' if conforme else 'NON CONFORME':<13s} "
                      f"{ok}/{len(sorties)} sorties, {lignes_ref} lignes".ljust(64) + f"{_pourcent(bons, total):>9s}")
        for b in sorties:
            echecs = lignes_ref - int(b["identiques"]) - int(b["toleres"])
            if echecs:
                lignes.append(f"{'':<24s}   ✗ {b['nom']} : {echecs}/{lignes_ref} en échec")
    elif isinstance(r.get("controles"), list):  # test des formules
        controles = r["controles"]
        evaluations = sum(int(c["points"]) for c in controles)
        bons = evaluations - sum(int(c["echecs"]) for c in controles)
        ok = sum(bool(c["conforme"]) for c in controles)
        lignes.append(f"{nom:<24s} {'CONFORME' if conforme else 'NON CONFORME':<13s} "
                      f"{ok}/{len(controles)} contrôles, {r.get('points', 0)} points".ljust(64)
                      + f"{_pourcent(bons, evaluations):>9s}")
        for c in controles:
            if not c["conforme"]:
                lignes.append(f"{'':<24s}   ✗ {c['nom']} : {c['echecs']}/{c['points']} en échec")
    else:  # autre contrôle : le verdict seul
        lignes.append(f"{nom:<24s} {'CONFORME' if conforme else 'NON CONFORME':<13s} {r.get('verdict', '')}")
    return conforme, lignes


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 1
    sortie = Path(argv[0])
    tests = []
    for a in argv[1:]:
        nom, texte_code, *dossier = a.split(":", 2)  # NOM:CODE[:DOSSIER], le dossier peut contenir « : »
        pieces = Path(dossier[0]) if dossier else sortie / nom
        try:
            terminal = os.path.relpath(f"{pieces}.txt", sortie.parent)
        except ValueError:  # autre lecteur (Windows)
            terminal = f"{pieces}.txt"
        tests.append((nom, int(texte_code), pieces, terminal))

    corps: list[str] = []
    n_ok = 0
    for nom, code, pieces, terminal in tests:
        ok, lignes = _ligne_test(nom, code, pieces, terminal)
        n_ok += ok
        corps += lignes
    tout = n_ok == len(tests)
    date = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    texte = "\n".join([
        "=" * LARGEUR,
        f"RÉCAPITULATIF DE LA VALIDATION — {date} (UTC)",
        "=" * LARGEUR,
        f"{'Test':<24s} {'Verdict':<13s} {'Détail'.ljust(25)}{'Conformes':>9s}",
        "-" * LARGEUR,
        *corps,
        "-" * LARGEUR,
        f"{n_ok}/{len(tests)} tests conformes — " + ("TOUT EST À 100 %" if tout else "À REPRENDRE"),
        "=" * LARGEUR,
    ]) + "\n"
    (sortie / "RECAP.txt").write_text(texte, encoding="utf-8")
    print(texte, end="")
    return 0 if tout else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
