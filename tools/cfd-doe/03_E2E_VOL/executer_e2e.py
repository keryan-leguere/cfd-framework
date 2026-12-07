"""Chaîne complète : un lot de trajectoires → le domaine à calculer → le plan de calculs CFD.

    python executer_e2e.py                     # TRAJECTOIRES/*.csv, les deux cas, sorties dans SORTIE/
    python executer_e2e.py --exemple           # écrit d'abord le lot de démonstration
    python executer_e2e.py --cas CAS_CARTESIEN # un seul cas
    python executer_e2e.py --etapes 3 5        # rejoue seulement certaines étapes

Entrées (ce dossier) :

* ``TRAJECTOIRES/*.csv`` — un fichier par **scénario**, plusieurs tirs par fichier mis bout à
  bout (le temps repart à chaque tir) ; NPR n'y figure pas ;
* ``LOT.yaml`` — nom des colonnes, unités, événements (lu par cfd-trajcast) ;
* un dossier par **cas** d'engin, chacun avec ``ETUDE.yaml`` (trajectoire et symétries,
  partie 1) et ``VOL.yaml`` (grille de table, bornes de NPR, poids, marges, plans de
  remplissage, partie 3) :

  - ``CAS_POLAIRE/``   fusée cruciforme, repère polaire (αt, φa), groupe d'ordre 8 ;
  - ``CAS_CARTESIEN/`` un seul plan de symétrie (vertical), repère cartésien, ordre 2.

Étapes ; les deux premières sont communes, les trois suivantes refaites pour chaque cas
(``SORTIE/<CAS>/NN_<ETAPE>/``), chacune avec sa sortie console ``console.txt`` :

1. ``01_LECTURE``      ``cfd-trajcast lot``      lire et contrôler les CSV ;
2. ``02_ANALYSE``      ``cfd-trajcast analyser`` phases, incidence vs impulsion, trim, scénarios ;
3. ``03_DOMAINE_VOL``  ``cfd-doe vol``           domaine visité, replié, masque, couverture ;
4. ``04_PARTIE1``      ``cfd-doe domaine``       sous-domaines de l'étude sur les plages du lot ;
5. ``05_PARTIE2``      ``cfd-doe remplir``       toutes les méthodes de remplissage dans le
                                                masque, comparées (``plans.csv``) ; un DOE par
                                                plan (``doe_<plan>.csv``), le retenu dans ``doe.csv`` ;
6. ``06_SYNTHESE``     ``SYNTHESE.md``, ``CASCADE.xlsx``  du pavé global aux méthodes de
                                                remplissage, chiffres et figures pour le livrable.

Comment lire les figures : ``LIRE_LES_RESULTATS.md``. Demande cfd-doe, cfd-trajcast,
cfd-plot (figures) et openpyxl (classeurs), installés dans le même Python.
Code de sortie : 0 si toutes les étapes passent, sinon celui de la première qui échoue.
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import yaml

ICI = Path(__file__).resolve().parent
FORMATS = ("svg", "pdf", "png")
#: Lot de démonstration : les 24 tirs figés de cfd-trajcast, groupés en 3 scénarios d'apogée.
SCENARIOS_EXEMPLE = ("S1_APOGEE_BASSE", "S2_APOGEE_MOYENNE", "S3_APOGEE_HAUTE")
#: Colonnes du lot figé absentes des vrais fichiers : NPR n'est connu que par ses bornes.
COLONNES_RETIREES = ("NPR",)
#: Les cas d'engin, dans l'ordre : un dossier chacun (ETUDE.yaml, VOL.yaml).
CAS = ("CAS_POLAIRE", "CAS_CARTESIEN")


# ---------------------------------------------------------------------------
# Lot de démonstration
# ---------------------------------------------------------------------------


def ecrire_exemple(dossier: Path) -> list[Path]:
    """Trois CSV-scénarios de 8 tirs chacun, tirs mis bout à bout (le format attendu).

    Les 24 tirs figés de cfd-trajcast sont triés par apogée et coupés en trois : les scénarios
    diffèrent donc vraiment (altitude, Mach, durée), ce qui donne à la couverture par scénario
    quelque chose à montrer.
    """
    import cfd_trajcast

    source = Path(cfd_trajcast.__file__).parent / "01_EXEMPLE" / "LOT"
    tirs = sorted(source.glob("tir_*.csv"))
    if not tirs:
        raise SystemExit(f"lot figé introuvable dans {source}")
    apogees = []
    for chemin in tirs:
        with chemin.open(encoding="utf-8") as f:
            lignes = list(csv.DictReader(f))
        apogees.append((max(float(r["Altitude"]) for r in lignes), chemin))
    apogees.sort()
    dossier.mkdir(parents=True, exist_ok=True)
    for ancien in dossier.glob("*.csv"):
        ancien.unlink()
    par_scenario = len(tirs) // len(SCENARIOS_EXEMPLE)
    ecrits = []
    for k, nom in enumerate(SCENARIOS_EXEMPLE):
        groupe = [c for _, c in apogees[k * par_scenario : (k + 1) * par_scenario]]
        sortie = dossier / f"{nom}.csv"
        with sortie.open("w", encoding="utf-8", newline="") as f:
            ecrivain = None
            for chemin in groupe:
                with chemin.open(encoding="utf-8", newline="") as source_csv:
                    lecteur = csv.DictReader(source_csv)
                    champs = [c for c in lecteur.fieldnames or () if c not in COLONNES_RETIREES]
                    if ecrivain is None:  # un seul en-tête : les tirs sont mis bout à bout
                        ecrivain = csv.DictWriter(
                            f, champs, extrasaction="ignore", lineterminator="\n"
                        )
                        ecrivain.writeheader()
                    ecrivain.writerows(lecteur)
        ecrits.append(sortie)
    return ecrits


# ---------------------------------------------------------------------------
# Étapes
# ---------------------------------------------------------------------------


def _executer(module: str, args: Sequence[str], dossier: Path, *, bavard: bool) -> int:
    """Lance ``python -m module args`` ; console écrite dans ``dossier/console.txt``."""
    dossier.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, COLUMNS="100", NO_COLOR="1", MPLBACKEND="Agg")
    env.pop("FORCE_COLOR", None)
    commande = [sys.executable, "-m", module, *args]
    debut = time.perf_counter()
    res = subprocess.run(commande, cwd=ICI, env=env, capture_output=True, text=True)
    duree = time.perf_counter() - debut
    texte = res.stdout + (("\n" + res.stderr) if res.stderr.strip() else "")
    affiche = " ".join([module.replace("_", "-"), *args])
    (dossier / "console.txt").write_text(f"$ {affiche}\n\n{texte}", encoding="utf-8")
    if bavard:
        print(texte)
    print(
        f"  {affiche}\n  → code {res.returncode}, {duree:.0f} s, {dossier.relative_to(ICI)}/console.txt"
    )
    return res.returncode


def _rel(chemin: Path) -> str:
    """Chemin vu du dossier E2E (les commandes y sont lancées) : sorties console lisibles."""
    return os.path.relpath(chemin, ICI)


def etape_lecture(sortie: Path, bavard: bool) -> int:
    d = sortie / "01_LECTURE"
    return _executer(
        "cfd_trajcast", ["lot", "LOT.yaml", "--csv", _rel(d / "lot.csv")], d, bavard=bavard
    )


def etape_analyse(sortie: Path, bavard: bool) -> int:
    d = sortie / "02_ANALYSE"
    return _executer(
        "cfd_trajcast",
        ["analyser", "LOT.yaml", "-v", "--sortie", _rel(d), "--formats", *FORMATS],
        d,
        bavard=bavard,
    )


def etape_domaine_vol(sortie: Path, cas: str, bavard: bool) -> int:
    d = sortie / cas / "03_DOMAINE_VOL"
    return _executer(
        "cfd_doe",
        [
            "vol",
            f"{cas}/VOL.yaml",
            "-v",
            "--sortie",
            _rel(d),
            "--figures",
            _rel(d / "FIGURES"),
            "--formats",
            *FORMATS,
            "--revue",
        ],
        d,
        bavard=bavard,
    )


def _etude_du_lot(sortie: Path, cas: str) -> Path:
    """L'étude complétée par les plages du lot, telle que ``cfd-doe vol`` l'a écrite."""
    remplissage = sortie / cas / "03_DOMAINE_VOL" / "REMPLISSAGE_VOL.yaml"
    if not remplissage.is_file():
        raise FileNotFoundError(f"{remplissage} absent : lancer d'abord l'étape 3")
    etude = yaml.safe_load(remplissage.read_text(encoding="utf-8"))["etude"]
    if isinstance(etude, str):
        etude = yaml.safe_load((remplissage.parent / etude).read_text(encoding="utf-8"))
    chemin = sortie / cas / "04_PARTIE1" / "ETUDE_LOT.yaml"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(
        f"# Étude de {cas}/ETUDE.yaml, plages tirées du lot par cfd-doe vol (étape 3).\n"
        + yaml.safe_dump(etude, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return chemin


def etape_partie1(sortie: Path, cas: str, bavard: bool) -> int:
    d = sortie / cas / "04_PARTIE1"
    etude = _etude_du_lot(sortie, cas)
    return _executer(
        "cfd_doe",
        ["domaine", _rel(etude), "-v", "--figures", _rel(d / "FIGURES"), "--formats", *FORMATS],
        d,
        bavard=bavard,
    )


def etape_partie2(sortie: Path, cas: str, bavard: bool) -> int:
    """Toutes les méthodes de remplissage dans le masque : comparaison et un DOE par plan."""
    d = sortie / cas / "05_PARTIE2"
    remplissage = sortie / cas / "03_DOMAINE_VOL" / "REMPLISSAGE_VOL.yaml"
    return _executer(
        "cfd_doe",
        ["remplir", _rel(remplissage), "--tous-les-csv", "--sortie", _rel(d)],
        d,
        bavard=bavard,
    )


def etape_synthese(sortie: Path, bavard: bool, cas: Sequence[str] = CAS) -> int:
    from synthese import ecrire_synthese  # même dossier

    chemins = ecrire_synthese(ICI, sortie, cas)
    if bavard:
        print(chemins[0].read_text(encoding="utf-8"))
    for chemin in chemins:
        print(f"  → {chemin.relative_to(ICI)}")
    return 0


#: (dossier, titre, fonction, par cas ?) — les étapes par cas reçoivent le nom du cas.
ETAPES: tuple[tuple[str, str, Callable[..., int], bool], ...] = (
    ("01_LECTURE", "lecture du lot (cfd-trajcast lot)", etape_lecture, False),
    ("02_ANALYSE", "analyse des trajectoires (cfd-trajcast analyser)", etape_analyse, False),
    ("03_DOMAINE_VOL", "domaine de vol, masque, couverture (cfd-doe vol)", etape_domaine_vol, True),
    ("04_PARTIE1", "partie 1 sur les plages du lot (cfd-doe domaine)", etape_partie1, True),
    (
        "05_PARTIE2",
        "partie 2 : toutes les méthodes dans le masque (cfd-doe remplir)",
        etape_partie2,
        True,
    ),
    ("06_SYNTHESE", "synthèse et cascade pour le livrable", etape_synthese, False),
)


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "--exemple",
        action="store_true",
        help="écrire d'abord le lot de démonstration dans TRAJECTOIRES/ (écrase les CSV)",
    )
    p.add_argument(
        "--etapes",
        nargs="+",
        type=int,
        metavar="N",
        help="numéros des étapes à jouer (défaut : toutes)",
    )
    p.add_argument(
        "--cas",
        nargs="+",
        choices=CAS,
        default=list(CAS),
        help="cas d'engin à traiter (défaut : tous)",
    )
    p.add_argument("--sortie", type=Path, default=ICI / "SORTIE", help="dossier des sorties")
    p.add_argument(
        "-q",
        "--silencieux",
        action="store_true",
        help="ne pas recopier les sorties console à l'écran",
    )
    args = p.parse_args(argv)
    sys.path.insert(0, str(ICI))
    trajectoires = ICI / "TRAJECTOIRES"
    if args.exemple or not any(trajectoires.glob("*.csv")):
        if not args.exemple:
            print("TRAJECTOIRES/ ne contient aucun CSV : lot de démonstration écrit (--exemple).")
        for f in ecrire_exemple(trajectoires):
            print(f"  {f.relative_to(ICI)}")
    sortie = args.sortie.resolve()
    cas = [c for c in CAS if c in args.cas]
    choisies = set(args.etapes or range(1, len(ETAPES) + 1))
    if len(choisies) == len(ETAPES) and sortie.exists():
        shutil.rmtree(sortie)  # chaîne complète : on repart d'un dossier propre
    for numero, (nom, titre, fonction, par_cas) in enumerate(ETAPES, start=1):
        if numero not in choisies:
            continue
        for un_cas in cas if par_cas else [None]:
            libelle = f" — {un_cas}" if un_cas else ""
            print(f"\n[{numero}/{len(ETAPES)}] {titre}{libelle}")
            if un_cas:
                code = fonction(sortie, un_cas, not args.silencieux)
            elif nom == "06_SYNTHESE":
                code = fonction(sortie, not args.silencieux, cas)
            else:
                code = fonction(sortie, not args.silencieux)
            # 2 = « contrôle non passé » (cfd-trajcast lot) : on le signale, on continue
            if code not in (0, 2):
                ou = f"{un_cas}/{nom}" if un_cas else nom
                print(f"Étape {ou} en échec (code {code}) : voir {sortie.name}/{ou}/console.txt")
                return code
    print(f"\nTerminé. Synthèse : {(sortie / '06_SYNTHESE' / 'SYNTHESE.md').relative_to(ICI)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
