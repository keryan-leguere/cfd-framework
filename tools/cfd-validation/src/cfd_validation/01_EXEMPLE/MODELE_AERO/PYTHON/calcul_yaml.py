#!/usr/bin/env python3
"""Appeler le modèle aéro depuis un fichier YAML de points de vol ; résultat en CSV.

    python calcul_yaml.py 2_SURCOUCHE/exemple_pdv.yaml
    python calcul_yaml.py 1_ELEMENTAIRE/exemple_pdv_elementaire.yaml
    python calcul_yaml.py 2_SURCOUCHE/exemple_pdv.yaml --sortie /ailleurs/resultats.csv
    python calcul_yaml.py 2_SURCOUCHE/exemple_pdv.yaml --module aerolib_o3
    python calcul_yaml.py 2_SURCOUCHE/exemple_pdv.yaml --silencieux      # une ligne de compte rendu

Le fichier (voir ``2_SURCOUCHE/exemple_pdv.yaml``) ::

    fonction: calcul_aero              # la surcouche, ou calcul_aero_elementaire (arguments Fortran)
    sortie: SORTIE/exemple_pdv.csv     # relatif au fichier YAML
    sondes: false                      # true : les sorties sondées (valid_tab_*, valid_dsp_*) en plus
    commun:                            # valeurs communes à tous les blocs (facultatif)
      xcdg: -3.85                    # m depuis le nez
    pdv:                               # un bloc, ou une liste de blocs
      - nom: balayage_alpha            # facultatif : colonne « bloc » du CSV
        Mach: [0.8, 1.2]                   # une liste : chaque valeur
        alpha_deg: {de: 0, a: 10, pas: 2}  # une plage : 0, 2, 4, 6, 8, 10
        beta_deg: 0                        # un scalaire : constant

Chaque bloc est le **produit croisé** de ses clés (la dernière varie le plus
vite) ; les blocs sont mis bout à bout. Une plage s'écrit ``{de, a, pas}``
(bornes comprises, ``a`` atteint si l'écart est un multiple du pas) ou
``{de, a, n}`` (n valeurs régulières). Les noms de clés sont ceux de la
fonction appelée : ``ModeleAero.PARAMETRES`` pour ``calcul_aero``, les
arguments Fortran pour ``calcul_aero_elementaire`` — ceux des phases d'init
(``xref`` … ``sref``, ``biaicx``, ``bcx`` … ``fdcmg``) facultatifs dans les deux
cas : absents, ils prennent les valeurs de ``3_DONNEES/defauts_init.yaml``, et le
tirage neutre pour AERDSP.

``tirage`` (facultatif) : les dispersions (phase AERDSP), tirées **hors du
modèle**, comme ``calcul_aero(df, n_tirage)`` ::

    tirage: neutre                         # défaut : un seul tirage, neutre (numéro 0)
    tirage: {n: 50, graine: 1}             # 50 tirages des lois (lois_dispersion.yaml,
                                           #   cfd-dispersion), chaque point × chaque
                                           #   tirage ; methode: mc | lhs | sobol

Le CSV porte le numéro du tirage (colonne ``tirage``) et ce qui a été tiré,
dans les arguments bcx … fdcmg (préfixés ``elem_`` par ``calcul_aero``). Un tirage donné à la main s'écrit directement
dans ces arguments (dans « commun » ou dans un bloc), sans clé ``tirage``.

``sondes`` (booléen, défaut ``false``) : ``true`` ajoute au CSV les sorties
sondées des COMMON de ``ModeleAeroElementaire.SONDES`` que le code a (/PROBE/, et
/PRBDSP/ pour les dispersions) — un bloc absent n'est qu'un avertissement, il
en faut au moins un ; ``false`` ne les lit pas, ce qui marche aussi sur un code
pas encore sondé.
"""

from __future__ import annotations

import argparse
import itertools
import math
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import pandas as pd
import yaml

from cfd_validation import ErreurDispersion

ICI = Path(__file__).resolve().parent
for dossier in (ICI, ICI / "1_ELEMENTAIRE", ICI / "2_SURCOUCHE"):
    if str(dossier) not in sys.path:
        sys.path.insert(0, str(dossier))

from modele_aero import ModeleAero  # noqa: E402
from modele_aero_elementaire import ModeleAeroElementaire  # noqa: E402
from modele_f2py import ErreurModele  # noqa: E402

#: La fonction demandée par le YAML → la classe qui la porte.
FONCTIONS: dict[str, Any] = {"calcul_aero": ModeleAero, "calcul_aero_elementaire": ModeleAeroElementaire}
CLES = {"fonction", "sortie", "sondes", "commun", "pdv", "tirage"}
#: Clés d'un lot de tirages (``tirage: {n, graine, methode}``).
CLES_LOT = {"n", "graine", "methode"}
METHODES = ("mc", "lhs", "sobol")
CLES_PLAGE = ({"de", "a", "pas"}, {"de", "a", "n"})
#: Colonne du nom de bloc dans le CSV.
BLOC = "bloc"


class ErreurYaml(ValueError):
    """Le fichier de points de vol est mal formé ; le message dit où."""


class Pdv(NamedTuple):
    """Le fichier lu : quoi appeler, où écrire, avec ou sans sondes, et les points."""

    fonction: str
    sortie: Path
    df: pd.DataFrame
    sondes: bool = False
    #: None : un tirage neutre ; ``{n, graine, methode}`` : n tirages des lois (n_tirage).
    tirage: Any = None


def valeurs(cle: str, spec: Any) -> list[Any]:
    """Un scalaire, une liste ou une plage → la liste des valeurs."""
    if isinstance(spec, list):
        if not spec:
            raise ErreurYaml(f"{cle} : liste vide")
        return spec
    if not isinstance(spec, Mapping):
        return [spec]
    if set(spec) not in CLES_PLAGE:
        raise ErreurYaml(f"{cle} : plage {dict(spec)} — écrire {{de, a, pas}} ou {{de, a, n}}")
    de, a = float(spec["de"]), float(spec["a"])
    if "n" in spec:
        n = int(spec["n"])
        if n < 1:
            raise ErreurYaml(f"{cle} : n = {n}, au moins 1")
        return np.linspace(de, a, n).tolist()
    pas = float(spec["pas"])
    if pas <= 0 or not math.isfinite(pas):
        raise ErreurYaml(f"{cle} : pas = {spec['pas']!r}, positif attendu")
    if a < de:
        raise ErreurYaml(f"{cle} : de = {de:g} > a = {a:g}")
    k = math.floor((a - de) / pas + 1e-9)  # bornes comprises, sans perdre « a » à l'arrondi près
    return [de + i * pas for i in range(k + 1)]


def lire_tirage(spec: Any) -> Any:
    """La clé ``tirage`` → None (neutre) ou un lot ``{n, graine, methode}``."""
    if spec is None or spec == "neutre":
        return None
    if not isinstance(spec, Mapping) or not spec:
        raise ErreurYaml(f"tirage : {spec!r} — écrire neutre ou {{n, graine, methode}}")
    if set(spec) <= CLES_LOT:
        if "n" not in spec:
            raise ErreurYaml("tirage : n absent (nombre de tirages du lot)")
        n = spec["n"]
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise ErreurYaml(f"tirage.n : {n!r}, entier ≥ 1 attendu")
        graine = spec.get("graine")
        if graine is not None and (isinstance(graine, bool) or not isinstance(graine, int)):
            raise ErreurYaml(f"tirage.graine : {graine!r}, entier attendu")
        methode = spec.get("methode", "mc")
        if methode not in METHODES:
            raise ErreurYaml(f"tirage.methode : {methode!r}, attendue parmi {', '.join(METHODES)}")
        return {"n": n, "graine": graine, "methode": methode}
    raise ErreurYaml(f"tirage : clé(s) {', '.join(sorted(map(str, set(spec) - CLES_LOT)))} — écrire neutre ou "
                     "{n, graine, methode} ; un tirage donné à la main s'écrit dans bcx … fdcmg (commun)")


def bloc_vers_df(bloc: Mapping[str, Any], commun: Mapping[str, Any], numero: int) -> pd.DataFrame:
    """Un bloc de points de vol → le produit croisé de ses clés."""
    if not isinstance(bloc, Mapping):
        raise ErreurYaml(f"pdv[{numero}] : un dictionnaire de clés est attendu")
    tout = {**commun, **bloc}
    nom = str(tout.pop("nom", f"pdv_{numero + 1}"))
    cles = list(tout)
    listes = [valeurs(f"pdv[{numero}].{c}", tout[c]) for c in cles]
    df = pd.DataFrame(list(itertools.product(*listes)), columns=cles)
    df.insert(0, BLOC, nom)
    return df


def lire_pdv(chemin: Path) -> Pdv:
    """Le fichier YAML → fonction, fichier CSV de sortie, DataFrame des points, sondes ou non."""
    contenu = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    if not isinstance(contenu, Mapping):
        raise ErreurYaml(f"{chemin} : un dictionnaire est attendu à la racine")
    inconnues = sorted(set(contenu) - CLES)
    if inconnues:
        raise ErreurYaml(f"clé(s) inconnue(s) : {', '.join(inconnues)} (attendues : {', '.join(sorted(CLES))})")
    fonction = contenu.get("fonction", "calcul_aero")
    if fonction not in FONCTIONS:
        raise ErreurYaml(f"fonction : {fonction!r}, attendue parmi {', '.join(FONCTIONS)}")
    sondes = contenu.get("sondes", False)
    if not isinstance(sondes, bool):
        raise ErreurYaml(f"sondes : {sondes!r}, true ou false attendu")
    if "pdv" not in contenu:
        raise ErreurYaml("clé « pdv » absente : les points de vol à calculer")
    blocs = contenu["pdv"] if isinstance(contenu["pdv"], list) else [contenu["pdv"]]
    commun = contenu.get("commun") or {}
    if not isinstance(commun, Mapping):
        raise ErreurYaml("commun : un dictionnaire de clés est attendu")
    df = pd.concat([bloc_vers_df(b, commun, i) for i, b in enumerate(blocs)], ignore_index=True)
    sortie = Path(contenu.get("sortie", chemin.with_suffix(".csv").name))
    if not sortie.is_absolute():
        sortie = chemin.resolve().parent / sortie
    return Pdv(fonction, sortie, df, sondes, lire_tirage(contenu.get("tirage")))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("fichier", type=Path, help="fichier YAML des points de vol")
    p.add_argument("--sortie", type=Path, default=None, help="CSV de sortie (défaut : clé « sortie » du YAML)")
    p.add_argument("--module", default=None, help="module f2py (défaut aerolib)")
    p.add_argument("--dossier", type=Path, default=None, help="où chercher le module")
    p.add_argument("--silencieux", action="store_true", help="sans en-tête, plan ni barre d'avancement")
    args = p.parse_args(argv)
    try:
        fonction, sortie, df, sondes, tirage = lire_pdv(args.fichier)
        # sondes demandées : les COMMON de SONDES présents (un absent, /PRBDSP/ d'un code
        # sans dispersion par exemple : avertissement), au moins un ; sinon aucun lu
        modele = FONCTIONS[fonction](args.module, args.dossier, sondes=None if sondes else False)
        elementaire = getattr(modele, "elementaire", modele)
        if sondes and not elementaire.sondes:
            raise ErreurModele(f"sondes: true, mais {elementaire.bibliotheque.__name__} n'a aucun des COMMON de "
                               f"sondes {', '.join(elementaire.SONDES)} — sondes: false")
        lot = tirage or {}
        resultat = getattr(modele, fonction)(df, lot.get("n"), graine=lot.get("graine"),
                                             methode=lot.get("methode", "mc"), csv=args.sortie or sortie,
                                             verbose=not args.silencieux)
    except (ErreurYaml, ErreurModele, ErreurDispersion, OSError, yaml.YAMLError) as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    except ModuleNotFoundError as erreur:
        print(f"{erreur}\n  → bash construire.sh", file=sys.stderr)
        return 1
    tirages = f", {resultat['tirage'].nunique()} tirage(s)" if "tirage" in resultat else ""
    print(f"{args.fichier.name} : {len(df)} points, {len(resultat)} calculs, {df[BLOC].nunique()} bloc(s), {fonction}"
          + (f", {len(elementaire.sondes)} sondes" if sondes else ", sans sondes") + tirages)
    if args.silencieux:
        ierr = "elem_ierr" if fonction == "calcul_aero" else "ierr"
        if ierr in resultat:
            print("  ierr :", resultat[ierr].value_counts().sort_index().to_dict())
        print(f"  → {args.sortie or sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
