#!/usr/bin/env python3
"""Test d'intégration du modèle aéro : ce code redonne-t-il les résultats obtenus dans un autre environnement ?

    cd ../../PYTHON && bash construire.sh     # une fois
    cd ../VALIDATION/06_INTEGRATION
    python 06_integration.py                   # REFERENCE/*.csv contre le module construit ici
    python 06_integration.py --defaut          # régression simulée sur Cm à |DM| = 20° : NON CONFORME

``REFERENCE/`` contient les CSV obtenus ailleurs (autre machine, autre
compilateur, ancienne chaîne de calcul), un fichier par campagne, avec les
en-têtes de l'outil qui les a écrits. Le script :

1. lit tous les CSV (``lire_reference``, relecture exacte) en ramenant
   chaque en-tête au nom du modèle (``normaliser_colonnes``, le seul morceau
   propre à ces fichiers). Les colonnes attendues ne sont écrites nulle part :
   ce sont les arguments de ``calcul_aero_elementaire`` (``colonnes_modele``),
   lus dans le module f2py — entrées des phases d'init puis du calcul, sorties
   du calcul. Chaque fichier doit les porter **toutes**, arguments d'init
   compris et sans case vide : la référence dit à quel point d'init elle a été
   obtenue, le test ne lui prête jamais un ``DEFAUTS`` ;
2. rejoue chaque ligne avec le code d'ici
   (``ModeleAeroElementaire.calcul_aero_elementaire``, entrées de la référence) ;
3. compare, ligne à ligne et sortie par sortie (``valider_integration``) :
   lignes appariées sur leurs entrées, campagne comprise — un échec se
   rattache donc aussi à son fichier.

Les CSV de l'exemple sont fabriqués par ``generer_reference.py``, avec le
même Fortran compilé en ``-O3 -ffast-math`` : quelques ULP d'écart, que la
tolérance déclarée (et justifiée) absorbe.

Code de retour : 0 conforme, 2 non conforme, 1 erreur.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

import pandas as pd

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))  # VALIDATION/ : tables_modele

from tables_modele import PYTHON, ModeleAeroElementaire, charger_modele, metadonnees  # noqa: E402

from cfd_validation import ErreurLecture, lire_table, valider_integration  # noqa: E402

#: Colonne ajoutée à la lecture : le fichier (la campagne) de chaque ligne.
CAMPAGNE = "campagne"


def colonnes_modele(modele: ModeleAeroElementaire) -> tuple[list[str], list[str]]:
    """(entrées, sorties) de ``calcul_aero_elementaire``, lues dans le module f2py.

    Entrées : les arguments des phases d'init (xref … sref, biaicx), puis ceux
    de AERCAL. Sorties : celles de AERCAL (cx … cn, fx … mz, idomai, ierr), sans les sondes.
    """
    return list(modele.colonnes_entree), list(modele.signature_calcul.noms_sorties)

# -- le helper : en-têtes d'ailleurs → noms du modèle ------------------------------

#: Nom normalisé (sans unité, minuscules, « _ ») → nom du modèle, quand ils diffèrent.
ALIAS = {"propulsion": "ipropu", "biais_cx": "biaicx", "delta_m": "dm", "delta_n": "dn",
         "alpha_point": "alphap", "beta_point": "betap", "vitesse": "vit", "domaine": "idomai"}
#: Valeurs textuelles de la propulsion → l'entier attendu par AERCAL.
PROPULSION = {"ON": 1, "OFF": 0, "1": 1, "0": 0}


def nom_type(entete: str) -> str:
    """``"Alpha (deg)"``, ``"ALPHA [deg]"`` → ``"alpha"`` ; ``"DELTA_M [deg]"`` → ``"dm"``."""
    nom = re.sub(r"[(\[].*?[)\]]", "", str(entete)).strip().lower()  # l'unité entre () ou []
    nom = re.sub(r"[\s\-]+", "_", nom)
    return ALIAS.get(nom, nom)


def normaliser_colonnes(df: pd.DataFrame, attendus: Iterable[str]) -> pd.DataFrame:
    """En-têtes ramenés aux noms du modèle (``attendus``) ; refuse une colonne inconnue ou en double."""
    noms = {c: nom_type(c) for c in df.columns}
    attendus = set(attendus)
    inconnues = [f"« {c} » → {n}" for c, n in noms.items() if n not in attendus]
    if inconnues:
        raise ErreurLecture(f"colonne(s) sans équivalent dans le modèle : {', '.join(inconnues)} (compléter ALIAS)")
    doublons = sorted({n for n in noms.values() if list(noms.values()).count(n) > 1})
    if doublons:
        raise ErreurLecture(f"plusieurs en-têtes donnent {', '.join(doublons)}")
    df = df.rename(columns=noms)
    texte = df["ipropu"].astype(str).str.strip().str.upper()
    if not texte.isin(list(PROPULSION)).all():
        raise ErreurLecture(f"propulsion : valeurs {sorted(set(texte) - set(PROPULSION))} (attendu ON/OFF ou 0/1)")
    df["ipropu"] = texte.map(PROPULSION).astype("int64")
    return df


def lire_reference(dossier: Path, entrees: list[str], sorties: list[str]) -> pd.DataFrame:
    """Tous les ``*.csv`` de ``dossier`` (ordre alphabétique), normalisés et mis bout à bout.

    Chaque fichier porte toutes les ``entrees`` et ``sorties`` (rien ne se
    complète par défaut, arguments d'init compris), et aucune entrée vide.
    ``CAMPAGNE`` en tête = le fichier de chaque ligne ; ``attrs["fichiers"]``
    = ``{nom: sha256}``, repris dans le rapport.
    """
    if not dossier.is_dir():
        raise ErreurLecture(f"dossier introuvable : {dossier}")
    chemins = sorted(p for p in dossier.glob("*.csv") if p.is_file())
    if not chemins:
        raise ErreurLecture(f"aucun fichier *.csv dans {dossier}")
    morceaux = []
    for chemin in chemins:
        df = normaliser_colonnes(lire_table(chemin), [*entrees, *sorties])
        manquantes = [c for c in (*entrees, *sorties) if c not in df.columns]
        if manquantes:
            raise ErreurLecture(f"{chemin.name} : colonne(s) absente(s) : {', '.join(manquantes)} "
                                "(arguments de calcul_aero_elementaire, init comprise)")
        vides = [c for c in entrees if df[c].isna().any()]
        if vides:
            raise ErreurLecture(f"{chemin.name} : case(s) vide(s) en entrée : {', '.join(vides)}")
        df = df[[*entrees, *sorties]]
        df.insert(0, CAMPAGNE, chemin.name)
        morceaux.append(df)
    tout = pd.concat(morceaux, ignore_index=True)
    tout.attrs["fichiers"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in chemins}
    return tout


# -- le test ------------------------------------------------------------------------

#: Tolérances : quelques ULP entre deux compilations, rien de plus.
RTOL, ATOL = 1e-12, 1e-14
JUSTIFICATION = (
    "Même Fortran, autre compilation (-O3 -ffast-math -march=native contre les options par défaut) : "
    "réassociation des sommes de l'interpolation et du transport des moments, écarts mesurés ≤ 2 ULP "
    "(3.3e-16 relatif) ; 1e-12 laisse un facteur supérieur à 1000, l'absolu 1e-14 couvre les sorties "
    "nulles par symétrie (CY, Cl, Cn à β = 0)."
)
#: Figures en SVG seul, comme celles des tests de table (le paquet sort PNG + PDF par défaut).
FORMATS = ("svg",)
EXACT = {"rtol": 0.0, "atol": 0.0, "justification": "entier : identique ou rien"}
#: Les efforts sont des coefficients fois pdyn·sref (12 000 N au plus) : l'absolu suit la même échelle.
EFFORT = {"rtol": RTOL, "atol": 1e-10, "justification": (
    "Effort = coefficient × pdyn·sref (× lref), au plus 12 000 N : l'absolu 1e-14 des coefficients devient 1e-10 ; écart relatif mesuré ≤ 1.7e-15.")}
TOLERANCES = {"ierr": EXACT, "idomai": EXACT, **dict.fromkeys(("fx", "fy", "fz", "mx", "my", "mz"), EFFORT)}


def rejouer(modele: ModeleAeroElementaire, *, defaut: bool = False) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """L'évaluateur : les entrées de la référence → les sorties du code d'ici.

    ``defaut`` (démonstration) : Cm décalé de 1e-9 aux braquages |DM| = 20°,
    comme le ferait une régression localisée dans la table des gouvernes.
    """
    def evaluer(reference: pd.DataFrame) -> pd.DataFrame:
        entrees, sorties = colonnes_modele(modele)
        sortie = modele.calcul_aero_elementaire(reference[entrees])
        if defaut:
            sortie.loc[sortie["dm"].abs() >= 20.0, "cm"] += 1e-9
        return pd.concat([reference[[CAMPAGNE]], sortie[[*entrees, *sorties]]], axis=1)

    return evaluer


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--reference", type=Path, default=ICI / "REFERENCE", help="dossier des CSV de référence")
    p.add_argument("--defaut", action="store_true", help="régression simulée sur Cm à |DM| = 20° (NON CONFORME)")
    p.add_argument("--module", default=None, help="module f2py à tester (défaut : celui de la classe)")
    p.add_argument("--dossier", type=Path, default=PYTHON, help="où chercher le module")
    p.add_argument("--sortie", type=Path, default=None, help="dossier des pièces (défaut SORTIE/<scénario>)")
    p.add_argument("--sans-figures", action="store_true", help="ne pas tracer les figures")
    args = p.parse_args()

    modele = charger_modele(args.module, args.dossier)
    if modele is None:
        return 1
    entrees, sorties = colonnes_modele(modele)
    try:
        reference = lire_reference(args.reference, entrees, sorties)
    except ErreurLecture as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    scenario = "defaut" if args.defaut else "nominal"
    test = rejouer(modele, defaut=args.defaut)(reference)
    fichiers = {f"référence {nom}": f"sha256 {sha[:16]}…" for nom, sha in reference.attrs["fichiers"].items()}
    res = valider_integration(
        reference, test,
        entrees=[CAMPAGNE, *entrees], sorties=sorties,
        rtol=RTOL, atol=ATOL, justification=JUSTIFICATION, tolerances=TOLERANCES,
        identifiant="VAL-INT-06",
        description="Le modèle construit ici redonne, cas par cas, les résultats obtenus dans un autre environnement.",
        metadonnees={**metadonnees(modele, scenario), **fichiers},
        sortie=args.sortie or ICI / "SORTIE" / scenario,
        figures=not args.sans_figures,
        formats=FORMATS,
        nettoyer=True,
    )
    return 0 if res.conforme else 2


if __name__ == "__main__":
    sys.exit(main())
