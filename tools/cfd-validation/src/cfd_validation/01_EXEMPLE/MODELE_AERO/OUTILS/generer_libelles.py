#!/usr/bin/env python3
"""Le bloc ``LIBELLES`` de VALIDATION/tables_modele.py, d'un seul tenant, à coller.

    python OUTILS/generer_libelles.py                                   # VALIDATION/tables_modele.py, module aerolib
    python OUTILS/generer_libelles.py --tables VALIDATION_PRODUCTION/tables_modele.py
    python OUTILS/generer_libelles.py --module aerolib_o3 --sortie libelles.py

Les clés sont celles que les figures demandent : chaque **axe** et chaque
**table** des déclarations de ``declarer_tables(modele)`` — les axes d'abord,
dans l'ordre où ils apparaissent, puis les tables dans l'ordre de déclaration.
Les tables sont lues dans le module compilé (les grilles viennent du COMMON), d'où
``--module`` (par défaut ``ModeleAero.BIBLIOTHEQUE``).

- Clé déjà dans le ``LIBELLES`` du fichier : sa valeur est reprise telle quelle.
- Clé nouvelle : ``0``, marquée ``À RENSEIGNER``. Un 0 laissé là casse les figures
  des polaires (un libellé est une chaîne ou un couple ``(libellé, unité)``) :
  c'est voulu, un libellé plausible oublié passerait inaperçu.
- Clé du ``LIBELLES`` existant qui ne sert plus à aucune table : gardée **en
  commentaire**, à supprimer ou à réactiver à la main.

Chaque ligne porte en commentaire ce que la clé désigne : la description de la
table, ou pour un axe les tables qui l'utilisent et, s'il est une entrée du
modèle, son sens d'après ``ModeleAero.PARAMETRES`` (unité comprise) ou son type
d'argument Fortran. Code de sortie 1 si le modèle ne se charge pas.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent  # MODELE_AERO/
TABLES = RACINE / "VALIDATION" / "tables_modele.py"
PYTHON = RACINE / "PYTHON"
A_RENSEIGNER = "À RENSEIGNER"


def charger_tables(chemin: Path) -> ModuleType:
    """``tables_modele.py`` importé depuis son chemin (il importe lui-même ModeleAero)."""
    spec = importlib.util.spec_from_file_location(f"_tables_{abs(hash(str(chemin)))}", chemin)
    if spec is None or spec.loader is None:
        raise SystemExit(f"erreur : {chemin} n'est pas importable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _chaine(s: str) -> str:
    """Littéral lisible : ``r"$\\alpha$"`` plutôt que ``'$\\\\alpha$'``."""
    if "\\" in s and '"' not in s and not s.endswith("\\") and "\n" not in s:
        return f'r"{s}"'
    if "\\" not in s and '"' not in s and "\n" not in s:
        return f'"{s}"'
    return repr(s)


def litteral(v: Any) -> str:
    if isinstance(v, str):
        return _chaine(v)
    if isinstance(v, tuple):
        return "(" + ", ".join(litteral(e) for e in v) + ("," if len(v) == 1 else "") + ")"
    return repr(v)


def cles(tables: list[Any]) -> tuple[list[str], list[str], dict[str, list[str]], dict[str, str]]:
    """Axes (ordre d'apparition), tables, tables de chaque axe, description de chaque table."""
    axes: dict[str, list[str]] = {}
    for t in tables:
        for a in t.axes:
            axes.setdefault(a, []).append(t.nom)
    return list(axes), [t.nom for t in tables], axes, {t.nom: t.description for t in tables}


def note_axe(axe: str, tables: list[str], modele: Any) -> str:
    """Ce que désigne un axe : ses tables, et son sens côté modèle s'il en est une entrée."""
    parametres = dict(getattr(modele, "PARAMETRES", None) or {})
    arguments = {a.nom: a for a in modele.signature_calcul.entrees}
    if axe in parametres:
        sens = parametres[axe]
    elif axe in arguments:
        sens = f"argument de {modele.signature_calcul.nom.upper()} ({arguments[axe].type.replace('input ', '').strip()})"
    else:
        sens = "pas une entrée du modèle (vers_entrees)"
    return f"axe de {', '.join(tables)} — {sens}"


def bloc_libelles(tables: list[Any], existants: dict[str, Any], modele: Any) -> tuple[str, int]:
    """Le bloc à coller, et le nombre de libellés à renseigner."""
    axes, noms, tables_de, descriptions = cles(tables)
    entrees = [(a, note_axe(a, tables_de[a], modele)) for a in axes]
    entrees += [(n, f"table — {descriptions[n]}" if descriptions[n] else "table") for n in noms if n not in tables_de]
    lignes = [
        "#: Libellé (mathtext) et unité de chaque axe et de chaque table sur les figures.",
        "LIBELLES: dict[str, str | tuple[str, str]] = {",
    ]
    a_renseigner = 0
    largeur = max(len(f"    {_chaine(c)}: {litteral(existants.get(c, 0))},") for c, _ in entrees) + 2
    for cle, note in entrees:
        if cle in existants:
            texte = f"    {_chaine(cle)}: {litteral(existants[cle])},"
        else:
            texte, note = f"    {_chaine(cle)}: 0,", f"{A_RENSEIGNER} — {note}"
            a_renseigner += 1
        lignes.append(f"{texte:<{largeur}}# {note}")
    obsoletes = [c for c in existants if c not in dict(entrees)]
    if obsoletes:
        lignes.append("    # plus aucune table ne les utilise : à supprimer, ou à réactiver")
        lignes += [f"    # {_chaine(c)}: {litteral(existants[c])}," for c in obsoletes]
    lignes.append("}")
    return "\n".join(lignes) + "\n", a_renseigner


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tables", type=Path, default=TABLES, help="tables_modele.py (défaut VALIDATION/)")
    p.add_argument("--module", help="module f2py (défaut : ModeleAero.BIBLIOTHEQUE)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module (défaut PYTHON/)")
    p.add_argument("--sortie", type=Path, help="écrire aussi le bloc dans ce fichier")
    args = p.parse_args(argv)

    tm = charger_tables(args.tables.resolve())
    modele = tm.charger_modele(args.module or tm.ModeleAero.BIBLIOTHEQUE, args.dossier)
    if modele is None:
        return 1
    existants = dict(getattr(tm, "LIBELLES", None) or {})
    texte, a_renseigner = bloc_libelles(tm.declarer_tables(modele), existants, modele)

    print(f"# {'-' * 4} {args.tables.name} : bloc LIBELLES, à coller à la place de l'existant {'-' * 4}")
    print(texte)
    if args.sortie:
        args.sortie.parent.mkdir(parents=True, exist_ok=True)
        args.sortie.write_text(texte, encoding="utf-8")
        print(f"écrit : {args.sortie}")
    print(f"{a_renseigner} libellé(s) à renseigner (marqués « {A_RENSEIGNER} »)" if a_renseigner
          else "✓ tous les libellés repris du fichier", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
