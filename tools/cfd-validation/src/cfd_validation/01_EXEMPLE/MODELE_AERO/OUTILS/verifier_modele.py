#!/usr/bin/env python3
"""Relit les trois dossiers de PYTHON/ contre le module compilé, et dit ce qui manque.

    python OUTILS/verifier_modele.py                     # le module de ModeleAeroElementaire
    python OUTILS/verifier_modele.py --module aerolib_t0 # un autre module de même interface

Dans l'ordre où l'on remplit :

1. les marques ``À RENSEIGNER`` encore dans les fichiers ;
2. ``1_ELEMENTAIRE`` et ``3_DONNEES`` : phases, sondes, arguments sans valeur, sans
   domaine, entiers donnés en réels ; arguments de la phase des lois qu'aucune loi
   ne remplit ; un appel au point de référence ;
3. ``2_SURCOUCHE`` : ``vers_elementaire`` rend tous les arguments du calcul et eux
   seuls ; la référence des ``PARAMETRES`` retombe sur ``defauts_calcul.yaml`` (à 1 % du
   domaine près) et leurs bornes restent dans ses domaines ; ``vers_sorties`` rend les
   ``SORTIES`` déclarées, dans l'ordre.

Code de sortie : 0 tout est cohérent, 1 au moins un point à corriger. C'est un
contrôle de **remplissage** ; juger le code est le travail de ``VALIDATION/``.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd
import squelettes as sq

#: Écart admis entre la référence de la surcouche et defauts_calcul.yaml, en fraction du domaine.
ECART_REFERENCE = 0.01


def marques() -> list[str]:
    """Les lignes encore marquées, dans les trois dossiers."""
    trouvees = []
    for dossier in (sq.ELEMENTAIRE, sq.SURCOUCHE, sq.DONNEES):
        for f in sorted(p for p in dossier.glob("*") if p.suffix in (".py", ".yaml")):
            n = f.read_text(encoding="utf-8").count(sq.A_RENSEIGNER)
            if n:
                remede = " — le générer à nouveau, 3_DONNEES et PARAMETRES remplis" if f.name.startswith("exemple") else ""
                trouvees.append(f"{f.relative_to(sq.PYTHON)} : {n} « {sq.A_RENSEIGNER} »{remede}")
    return trouvees


def elementaire(module: str | None, dossier: Path | None) -> tuple[list[str], Any]:
    """Les problèmes de la classe élémentaire et de ses données, et le modèle s'il se charge."""
    classe = sq.charger_classe(sq.CLASSE_ELEMENTAIRE)
    modele = classe(module, dossier, sondes=True, verbose=False)
    problemes = []
    types = {a.nom: a for s in (*modele.signatures_init, modele.signature_calcul) for a in s.entrees}
    complets = classe.defauts_complets()
    for nom in modele.colonnes_obligatoires:
        if nom not in complets:
            ou = "defauts_calcul.yaml" if nom in modele.arguments_calcul else "defauts_init.yaml (ou lois_dispersion.yaml)"
            problemes.append(f"{nom} : pas de valeur, à écrire dans {ou}")
        elif types[nom].entier and not float(complets[nom]).is_integer():
            problemes.append(f"{nom} : entier pour f2py, {complets[nom]!r} donné")
    for nom in modele.arguments_calcul:
        if not types[nom].optionnel and nom not in classe.BORNES:
            problemes.append(f"{nom} : pas de domaine (min, max dans defauts_calcul.yaml)")
        elif nom in classe.BORNES and classe.BORNES[nom][0] == classe.BORNES[nom][1]:
            problemes.append(f"{nom} : domaine réduit à {classe.BORNES[nom][0]!r} dans defauts_calcul.yaml")
    possibles = sq.blocs_de_sondes(sq.communs(modele.bibliotheque))
    if not classe.SONDES and possibles:
        problemes.append(f"SONDES vide, mais le module a des COMMON de sondes : {', '.join(possibles)}")
    if classe.DISPERSIONS:
        remplis = set(classe.DISPERSIONS.arguments)
        intrus = sorted(remplis - set(modele.arguments_init))
        if intrus:
            problemes.append(f"lois_dispersion.yaml : {', '.join(intrus)} n'est pas un argument d'init")
        for s in modele.signatures_init:
            if remplis & set(s.noms_entrees):
                orphelins = [a.nom for a in s.entrees if not a.optionnel and a.nom not in remplis]
                if orphelins:
                    problemes.append(f"{', '.join(orphelins)} ({s.nom}) : aucune loi ne les remplit")
    if not problemes:
        sortie = modele.calcul_aero_elementaire(pd.DataFrame([{n: complets[n] for n in modele.arguments_calcul}]))
        if classe.DISPERSIONS:
            classe.DISPERSIONS.verifier_sondes(sortie)
    return problemes, modele


def surcouche(modele: Any) -> list[str]:
    """Les problèmes de ``modele_aero.py`` face à la classe élémentaire ``modele``."""
    classe = sq.charger_classe(sq.CLASSE_SURCOUCHE)
    haut = classe(modele.bibliotheque, verbose=False)
    problemes = []
    reference = {p: v for p, (v, *_) in classe.PARAMETRES.items()}
    converti = haut.vers_elementaire(pd.DataFrame([reference]))
    attendus = [a.nom for a in modele.signature_calcul.entrees if not a.optionnel]
    manque, trop = [a for a in attendus if a not in converti], [c for c in converti if c not in modele.arguments_calcul]
    if manque:
        problemes.append(f"vers_elementaire ne rend pas : {', '.join(manque)}")
    if trop:
        problemes.append(f"vers_elementaire rend en trop (pas des arguments du calcul) : {', '.join(trop)}")
    if problemes:
        return problemes
    defauts, bornes = type(modele).DEFAUTS_CALCUL, type(modele).BORNES
    for nom, v in defauts.items():
        bas, haute = bornes.get(nom, (v, v))
        lu = float(converti[nom].iloc[0])
        if abs(lu - v) > ECART_REFERENCE * (haute - bas):
            problemes.append(f"référence des PARAMETRES : {nom} = {lu:g}, mais {v:g} dans defauts_calcul.yaml")
    extremes = [{**reference, p: x} for p, (_, bas, haute, _) in classe.PARAMETRES.items() for x in (bas, haute)
                if x is not None]
    if extremes:
        points = haut.vers_elementaire(pd.DataFrame(extremes))
        for nom, (bas, haute) in bornes.items():
            marge = 1e-9 * max(abs(bas), abs(haute))
            lo, hi = float(points[nom].min()), float(points[nom].max())
            if lo < bas - marge or hi > haute + marge:
                problemes.append(f"bornes des PARAMETRES : {nom} va de {lo:g} à {hi:g}, hors de son domaine "
                                 f"[{bas:g}, {haute:g}] (defauts_calcul.yaml)")
    sortie = haut.calcul_aero(pd.DataFrame([reference]))
    debut = len(reference) + sum(c in sortie.columns for c in ("tirage", "i_disp"))
    rendues = [c for c in sortie.columns[debut:] if not str(c).startswith("elem_")]
    declarees = list(classe.SORTIES)
    if rendues != declarees:
        absentes, inconnues = [c for c in declarees if c not in rendues], [c for c in rendues if c not in declarees]
        problemes.append("SORTIES ≠ vers_sorties : " + " ; ".join(t for t in (
            f"déclarée(s), non rendue(s) : {', '.join(absentes)}" if absentes else "",
            f"rendue(s), non déclarée(s) : {', '.join(inconnues)}" if inconnues else "",
            "" if absentes or inconnues else "pas dans le même ordre") if t))
    return problemes


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--module", default=None, help="module f2py (défaut : celui de la classe)")
    p.add_argument("--dossier", type=Path, default=None, help="où chercher le module (défaut PYTHON/)")
    args = p.parse_args(argv)

    total = 0

    def rubrique(nom: str, verifier: Callable[[], list[str]]) -> None:
        nonlocal total
        try:
            problemes = verifier()
        except Exception as erreur:  # le fichier de l'utilisateur, quoi qu'il lève
            problemes = [f"{type(erreur).__name__} : {erreur}"]
        total += len(problemes)
        print(f"{'✓' if not problemes else '✗'} {nom}")
        for probleme in problemes:
            print(f"    {probleme}")

    charge: list[Any] = []

    def bas() -> list[str]:
        problemes, modele = elementaire(args.module, args.dossier)
        charge.append(modele)
        return problemes

    rubrique("marques À RENSEIGNER", marques)
    rubrique("1_ELEMENTAIRE et 3_DONNEES contre le module", bas)
    if charge:
        rubrique("2_SURCOUCHE contre 1_ELEMENTAIRE", lambda: surcouche(charge[0]))
    else:
        print("– 2_SURCOUCHE : pas vérifiée, le modèle élémentaire ne se charge pas")
    print(f"\n{total} point(s) à corriger" if total else "\nModèle cohérent : construire les points de vol, puis VALIDATION/")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
