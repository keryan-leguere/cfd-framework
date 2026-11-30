#!/usr/bin/env python3
"""Écrit PYTHON/lois_dispersion.yaml : les lois de dispersion et les arguments qu'elles remplissent.

    python OUTILS/generer_yaml_lois.py --module aerolib --depuis modele_aero:ModeleAero
    python OUTILS/generer_yaml_lois.py --module moncode --calcul moncal --init monini mondsp --phase mondsp
    python OUTILS/generer_yaml_lois.py ... --sortie /ailleurs/lois.yaml --ecraser

Le fichier que lit ``FICHIER_LOIS`` (``ModeleAero.lire_lois``) : la convention
(``lineaire`` : c' = B + F · c), puis une loi par coefficient au format de
cfd-dispersion, avec ``arg_biais`` (``null`` : facteur seul) et ``arg_fe``, les
arguments Fortran qui en reçoivent les composantes — en table alignée, une
colonne par clé.

Avec ``--depuis``, les lois de la classe, réécrites et vérifiées contre le module :
chaque argument nommé est un argument d'init, et chaque argument de la phase des
lois en reçoit une (sinon il n'aurait ni valeur par défaut ni tirage). Sans, un
**squelette** des arguments de ``--phase`` : une entrée par argument, facteur
seul, loi constante neutre, marquée ``À RENSEIGNER`` — à regrouper ensuite en
coefficients (biais et facteur d'un même coefficient) et à remplir.

Un fichier existant qui diffère n'est remplacé qu'avec ``--ecraser`` (code 1 sinon).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import squelettes as sq
from modele_f2py import ErreurModele


def main(argv: list[str] | None = None) -> int:
    p = sq.arguments_communs(__doc__.splitlines()[0])
    p.add_argument("--phase", help="phase d'init des dispersions (défaut : celle des lois de --depuis)")
    p.add_argument("--sortie", type=Path, default=None,
                   help=f"fichier écrit (défaut PYTHON/ + FICHIER_LOIS de la classe, sinon {sq.YAML_LOIS})")
    p.add_argument("--ecraser", action="store_true", help="remplacer un fichier existant qui diffère")
    args = p.parse_args(argv)
    ctx = sq.preparer(args)
    if isinstance(ctx, int):
        return ctx
    try:
        lois = ctx.lois
    except ErreurModele as erreur:
        print(f"✗ {args.depuis} : {erreur}", file=sys.stderr)
        return 1
    if args.depuis and lois is None:
        print(f"✗ {args.depuis} n'a pas de lois de dispersion (FICHIER_LOIS) : --phase pour un squelette",
              file=sys.stderr)
        return 1
    phases = {s.nom: s for s in ctx.init}
    if lois is not None:
        utilises = {n for b, f in lois.correspondance.values() for n in (b, f) if n}
        hors = sorted(utilises - {a.nom for s in ctx.init for a in s.entrees})
        if hors:
            print(f"✗ {', '.join(hors)} : pas un argument des phases d'init de {args.module}", file=sys.stderr)
            return 1
        nom_phase = args.phase or next(n for n, s in phases.items() if utilises & set(s.noms_entrees))
    else:
        nom_phase = args.phase
    if nom_phase not in phases:
        print(f"erreur : --phase {nom_phase!r} : choisir parmi les phases d'init {', '.join(phases) or '(aucune)'}",
              file=sys.stderr)
        return 1
    if lois is not None:
        orphelins = [a.nom for a in phases[nom_phase].entrees
                     if not a.optionnel and not a.tableau and a.nom not in utilises]
        if orphelins:
            print(f"✗ {', '.join(orphelins)} ({nom_phase}) : aucune loi ne les remplit — "
                  "ni valeur par défaut ni tirage", file=sys.stderr)
            return 1
    texte, a_renseigner = sq.yaml_lois(lois, phases[nom_phase], nom=ctx.nom_affiche)
    if a_renseigner:
        print(f"{a_renseigner} entrée(s) à renseigner (marquées « {sq.A_RENSEIGNER} »)", file=sys.stderr)
    sortie = args.sortie or sq.PYTHON / (ctx.fichier_lois or sq.YAML_LOIS)
    return 0 if sq.ecrire_yaml(sortie, texte, ecraser=args.ecraser) else 1


if __name__ == "__main__":
    sys.exit(main())
