#!/usr/bin/env python3
"""Le modèle aéro dispersé : tirage hors du modèle, appel, polaires en faisceau.

    python exemple_dispersion.py [-n 50] [--graine 1] [--sortie SORTIE/DISPERSION] [--jobs 2]

Les biais et facteurs d'échelle sont **tirés hors du modèle** (cfd-dispersion,
lois de ``lois_dispersion.yaml``) puis passés au Fortran par la phase AERDSP, qui
applique ``c' = B + F · c`` à chaque valeur lue dans une table. Sans
``n_tirage``, un seul tirage, neutre : le modèle ne disperse rien.

  1. un point, neutre puis dispersé, en arguments Fortran (sondes avant/après) ;
  2. ``calcul_aero(polaire, n_tirage=n)`` : n tirages × une polaire en alpha × deux
     Mach, le numéro de tirage en colonne ``tirage`` ;
  3. la même polaire sans ``n_tirage`` (tirage neutre) : la référence, donc les courbes ;
  4. ``vers_cfd_dispersion`` puis ``valider_lot`` : les tirages suivent les lois ;
  5. ``cfd_plot.batch_plot`` sur la référence, avec ``hook_dispersion_tableau``
     sur le lot : faisceau, enveloppe min/max, ±kσ ; puis la planche repliée
     « un panneau par Mach ».

Nécessite cfd-dispersion et cfd-plot (pip install -e tools/cfd-dispersion tools/cfd-plot).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # des fichiers, pas de fenêtre

import numpy as np
import pandas as pd
from modele_aero import ModeleAero

ICI = Path(__file__).resolve().parent

#: Points de vol de la polaire : un sous-dossier, une figure chacun.
MACHS = (0.8, 1.2)
#: Le balayage, l'abscisse des figures.
ALPHAS = np.arange(-10.0, 10.0 + 0.5, 1.0)
#: Le reste du point : dérapage et braquages non nuls, propulsion allumée, pour que
#: CY, CN, ΔCX propulsion et ΔCm gouvernes soient tous lus, donc tous dispersés.
POINT = {
    "altitude":    0.0,
    "beta":        2.0,
    "dl":          0.0,
    "dm":          5.0,
    "dn":          0.0,
    "ipropu":      1,
    "pp1":         0.0,
    "pp2":         0.0,
    "pp3":         0.0,
    "p":           0.0,
    "q":           0.0,
    "r":           0.0,
    "alpha_point": 0.0,
    "beta_point":  0.0,
    "xg_mm":       1150.0,
    "yg_mm":       0.0,
    "zg_mm":       0.0,
}
#: Libellé de la courbe nominale : le hook retrouve la courbe à décorer par lui.
SERIE = "Modèle nominal"
#: Les grandeurs tracées : colonne → (nom, symbole mathtext).
GRANDEURS = {
    "cx": ("Coefficient axial",      r"$C_X$"),
    "cz": ("Coefficient normal",     r"$C_Z$"),
    "cm": ("Coefficient de tangage", r"$C_m$"),
    "cn": ("Coefficient de lacet",   r"$C_n$"),
}


def polaire() -> pd.DataFrame:
    """Les points de vol en paramètres standard : chaque Mach × chaque alpha."""
    lignes = [{"mach": m, "alpha": float(a), **POINT} for m in MACHS for a in ALPHAS]
    return pd.DataFrame(lignes)


def un_point(modele: ModeleAero, graine: int) -> None:
    """1. Un point en arguments Fortran : neutre, puis un tirage des lois.

    Les sondes qui encadrent la dispersion — la nominale juste avant
    (``valid_dsp_<c>_nom``) et la dispersée (``valid_dsp_<c>``), noms donnés par
    ``ModeleAero.sondes_dispersion()`` — ne sont montrées que si le module les a :
    sans COMMON /PRBDSP/, on voit le tirage et les sorties, rien de plus.
    """
    point = pd.DataFrame([{
        "mach":   0.8,
        "alpha":  4.0,
        "beta":   2.0,
        "xg":     1.15,
        "yg":     0.0,
        "zg":     0.0,
        "ipropu": 1,
        "dm":     5.0,
        "dn":     0.0,
    }])
    correspondance = modele.correspondance()
    neutre = modele.calcul_aero_elementaire(point)                                # tirage neutre, numéro 0
    disperse = modele.calcul_aero_elementaire(point, n_tirage=1, graine=graine)   # un tirage des lois
    print("   valeurs neutres de AERDSP (tirage_neutre de cfd-dispersion, convention "
          f"{modele.convention()}) : "
          + ", ".join(f"{n}={neutre[n].item():g}" for n in modele.arguments_dispersion))
    paires = modele.sondes_dispersion()
    sondes = all(n in disperse for paire in paires.values() for n in paire)
    print("1. un point (mach 0.8, alpha 4°), un tirage"
          + (" — sondes avant et après AERDSP :" if sondes else
             " (pas de sonde après dispersion, COMMON /PRBDSP/, dans ce module : le tirage seul) :"))
    entete = f"   {'coeff':6s} {'biais':>9s} {'FE':>8s}"
    print(entete + (f" {'nominal':>10s} {'dispersé':>10s} {'B + F·nom.':>11s}" if sondes else ""))
    for coeff, (arg_b, arg_f) in correspondance.items():
        b = disperse[arg_b].item() if arg_b else 0.0
        f = disperse[arg_f].item()
        ligne = f"   {coeff:6s} {b:9.5f} {f:8.5f}"
        if sondes:
            nom, dsp = paires[coeff]
            nominal = disperse[nom].item()
            ligne += f" {nominal:10.6f} {disperse[dsp].item():10.6f} {b + f * nominal:11.6f}"
        print(ligne)
    print("   sorties  " + "  ".join(f"{c}: {neutre[c].item():.5f} → {disperse[c].item():.5f}"
                                   for c in ("cx", "cz", "cm")))
    if sondes:
        exact = all(
            disperse[paires[c][1]].item()
            == (disperse[b].item() if b else 0.0) + disperse[f].item() * disperse[paires[c][0]].item()
            for c, (b, f) in correspondance.items()
        )
        print(f"   dispersée = B + F·nominale, au bit près : {'oui' if exact else 'NON'}\n")


def dictionnaires(reference: pd.DataFrame) -> dict[str, Any]:
    """Les quatre dictionnaires de batch_plot : rien n'y parle de dispersion."""
    return {
        "configuration_dict": {
            "MODELE": {"name": "MODELE", "label": SERIE, "df": reference, "color": "C0", "marker": ""},
        },
        "y_axis_dict": {
            col: {"col_name": col, "literal_name": nom, "symbol": sym, "unit": "-", "y_save_name": col.upper()}
            for col, (nom, sym) in GRANDEURS.items()
        },
        "sweep_dict": {
            "alpha": {"col_name": "alpha", "literal_name": "Incidence", "symbol": r"$\alpha$", "unit": "°",
                      "x_save_name": "alpha", "polar_prefix": "ALPHA_POLAR", "label": r"$\alpha$",
                      "save_name": "ALPHA"},
        },
        "flight_point_dict": {
            "mach": {"values": list(MACHS), "label": "M", "save_name": "M", "unit": "-"},
        },
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("-n", type=int, default=50, help="nombre de tirages (défaut 50)")
    p.add_argument("--graine", type=int, default=1, help="graine du lot (défaut 1)")
    p.add_argument("--sortie", type=Path, default=ICI / "SORTIE" / "DISPERSION", help="dossier des figures")
    p.add_argument("--jobs", type=int, default=2, help="processus de rendu de batch_plot")
    args = p.parse_args(argv)
    try:
        from cfd_dispersion.batch import hook_dispersion_tableau
        from cfd_plot import batch_plot
        from cfd_plot.batch import FoldSpec
    except ImportError as erreur:
        print(f"{erreur}\n  → pip install -e tools/cfd-dispersion tools/cfd-plot", file=sys.stderr)
        return 1

    from cfd_dispersion import valider_lot

    modele = ModeleAero()
    un_point(modele, args.graine)

    # 2. le lot : chaque point de la polaire × chaque tirage (tirés hors du modèle, colonne « tirage »)
    df = polaire()
    disperse = modele.calcul_aero(df, n_tirage=args.n, graine=args.graine)
    # 3. la référence : le même modèle, sans n_tirage (un tirage neutre)
    reference = modele.calcul_aero(df)
    print(f"2. lot      : {len(disperse)} lignes ({args.n} tirages × {len(ALPHAS)} alpha × {len(MACHS)} Mach)")
    print(f"3. référence: {len(reference)} lignes (tirage neutre)")
    groupes = disperse.groupby(["mach", "alpha"])[list(GRANDEURS)]
    ecart = groupes.max() - groupes.min()
    print("   étendue max du faisceau : "
          + ", ".join(f"{c} {ecart[c].max():.4f}" for c in GRANDEURS))
    args.sortie.mkdir(parents=True, exist_ok=True)
    disperse.to_csv(args.sortie / "lot_disperse.csv", index=False)

    # 4. au format de cfd-dispersion (bcx … renommés CX_Biais …), puis ses propres contrôles
    plat = modele.vers_cfd_dispersion(disperse)
    verdicts = valider_lot(plat, modele.lois(), unique_par=("tirage",))
    print(f"4. valider_lot sur vers_cfd_dispersion : {int(verdicts['valide'].sum())}/{len(verdicts)} "
          "composantes conformes à lois_dispersion.yaml")
    print("   (risque global 5 %, Šidák : sur un petit lot, un rejet isolé peut être un faux positif —\n"
          "    la validation des dispersions, c'est le test 05 : VALIDATION/05_DISPERSION)")

    # 5. batch_plot : la référence fait les courbes, le hook ajoute la dispersion
    dicts = dictionnaires(reference)
    # serie = le LIBELLÉ de la courbe nominale (c'est lui que le hook cherche sur les axes)
    hook = hook_dispersion_tableau(disperse, serie=SERIE)
    ecrits = batch_plot(**dicts, output_base=args.sortie / "POLAIRES", style_profile="paper",
                        formats=("png",), report=False, n_jobs=args.jobs, on_before_save=hook)
    replies = batch_plot(**dicts, output_base=args.sortie / "PLANCHES", style_profile="paper",
                         formats=("png",), report=False, n_jobs=args.jobs, on_before_save=hook,
                         fold=FoldSpec(kind="context", layout="subplot"))
    planches = [c for c in replies if "FOLD" in c.parts]
    print(f"5. batch_plot : {len(ecrits)} polaires dispersées, {len(planches)} planche(s) « un panneau par Mach »")
    for chemin in [*ecrits, *planches]:
        print(f"   {Path(chemin).relative_to(args.sortie)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
