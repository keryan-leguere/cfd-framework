"""Les tables du modèle aéro, déclarées une fois pour tous les tests de validation — version de production.

Copie de ``VALIDATION/tables_modele.py`` sans ce qui sert à fausser un test pour
la démonstration (``declarer_tables`` ne prend que le modèle) : ce qui est
déclaré ici est exactement ce qui est vérifié.

C'est le fichier à réécrire pour un autre code : chaque table avec ses valeurs
et ses grilles **lues dans le COMMON** que remplit le BLOCK DATA, sa sonde, le
passage de ses colonnes aux entrées du modèle, et sa **consigne hors bornes**,
axe par axe — celle que le code doit appliquer, pas celle qu'il applique : c'est
au test de dire s'ils coïncident. S'y ajoutent les **polaires** à tracer et le
libellé de chaque axe sur les figures.

Consignes du modèle (SOURCES/aero_modele.f) :

| Axe                 | Consigne                                              |
|---------------------|-------------------------------------------------------|
| Mach (toutes)       | sature (DCXB : lue seulement au-dessus de 0.8)        |
| alpha, beta         | extrapole                                             |
| alphaT (5D)         | inatteignable sous 0 (acos ≥ 0), extrapole au-delà     |
| phiA (5D)           | inatteignable (atan2 reste dans [−180, 180])          |
| DM, DN (5D)         | sature                                                |
| alpha_rad (DCZR)    | extrapole (comme alpha : c'est le même angle)         |
| beta (DCXB, en |beta|) | inatteignable sous 0 (valeur absolue), extrapole au-delà |
| Mach (amortissement) | sature                                               |

Deux tables à lecture **indirecte**, les cas pratiques de construction
(``DOC/01_SOURCES.md`` §4.4) :

- **DCZR** est tabulée en alpha **en radians**, alors que AERCAL reçoit des
  degrés. L'axe porte donc son propre nom (``alpha_rad``, pas ``alpha`` : une
  colonne nommée comme une entrée y serait injectée telle quelle, en radians
  dans une entrée en degrés) et ``vers_entrees`` fait la conversion inverse de
  celle du code : ``alpha = degrees(alpha_rad)``. L'aller-retour degrés →
  radians ne retombe pas toujours au bit près sur le nœud, d'où une tolérance
  déclarée et justifiée. Cas inverse (table en degrés, code en radians) :
  ``{"alpha_rad": np.radians(df["alpha"])}``.
- **DCXB** est tabulée en ``|beta|`` : le code lit ``ABS(BETA)``. Une seule
  déclaration, l'axe nommé comme l'entrée (``beta``) et ``absolus=("beta",)`` :
  chaque point est joué en ``beta = +|beta|`` et ``beta = −|beta|`` (colonne
  ``miroir`` des résultats), et c'est le côté ``−beta`` qui prouve que le code
  prend bien la valeur absolue, y compris au-delà de la borne (β < −10). Côté
  min, ``|beta| < 0`` n'existe pas : ``inatteignable``, sans avoir à le dire.
  Plusieurs angles en valeur absolue (alpha, beta, dm) : ``absolus=("alpha",
  "beta", "dm")``, toutes les combinaisons de signes sont jouées.
- **DCXB, code en radians** (``declarer_dcxb_radians``, exemple hors de
  ``declarer_tables``) : la même table en ``|beta|`` **degrés**, pour un code
  qui recevrait beta en **radians**. Les deux mécanismes se composent : l'axe
  porte son propre nom (``beta_deg``), c'est lui qui est déclaré absolu
  (``absolus=("beta_deg",)``), et ``vers_entrees`` convertit la valeur **déjà
  signée** : ``beta = radians(±beta_deg)``. Plusieurs angles : un axe ``*_deg``
  par angle, tous dans ``absolus``, une seule fonction ``vers_entrees`` qui les
  convertit tous.
- **DCZR par dépendance** (``declarer_dczr_dependance``, exemple hors de
  ``declarer_tables``) : la même DCZR, sans écrire d'inverse. On déclare ce
  que le code **calcule** — ``alpha_rad = ALPHA / DEG``, la relation directe
  (``alpha_rad_calcule``) — et de quelle entrée l'axe dépend ; ``alpha`` est
  retrouvé par résolution numérique (``Dependance``). La bissection descend
  jusqu'aux flottants voisins : là où l'inverse ratait le nœud d'1 ULP, la
  résolution trouve l'angle qui y retombe exactement, et la table se juge **au
  bit près**, sans tolérance à justifier. C'est la voie quand l'inverse est
  pénible (des ``if``, plusieurs entrées) ; pas quand l'axe a des points
  singuliers — DCMG en (alphaT, phiA) : phiA = −180° n'est l'image d'aucun
  (alpha, beta) par ``atan2``, et sur alphaT = 0 l'azimut n'est pas défini —
  où ``vers_entrees`` reste la bonne déclaration.

Une table lue **sous condition** : DCXB n'est lue que pour Mach > 0.8 (le
``IF (MACH .GT. MDCXB)`` d'AERCAL). Sa déclaration le dit,
``conditions={"mach": "> 0.8"}`` : les nœuds de Mach 0.3, 0.6 et 0.8 sont
appelés mais pas jugés, et les trois tests les comptent « hors condition ».
C'est le pendant de ``fixes`` (``ipropu = 1`` pour DCXP) quand la table ne vaut
que sur une plage d'entrée plutôt qu'en un point.

Une table au **format N/TX/T** : DCMG est stockée comme
``NTDCMG(5)`` (points par paramètre), ``TXDCMG(5, 7)`` (les grilles, le
paramètre en premier indice) et ``TDCMG(6, 5, 5, 7, 5)`` (les valeurs).
``TableReference.depuis_ntx`` en tire grilles et valeurs ; seuls les noms des
paramètres restent à donner, dans l'ordre de K.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from cfd_validation import Dependance, ErreurDispersion, Polaires, TableReference

ICI = Path(__file__).resolve().parent
PYTHON = ICI.parent / "PYTHON"  # MODELE_AERO/PYTHON : le module f2py
for dossier in (PYTHON, PYTHON / "1_ELEMENTAIRE"):  # la validation juge le modèle élémentaire, pas la surcouche
    if str(dossier) not in sys.path:
        sys.path.insert(0, str(dossier))

from modele_aero_elementaire import ModeleAeroElementaire  # noqa: E402
from modele_f2py import ErreurModele  # noqa: E402

__all__ = [
    "DEFAUTS",
    "LIBELLES",
    "POLAIRES",
    "PYTHON",
    "ErreurModele",
    "ModeleAeroElementaire",
    "alpha_rad_calcule",
    "analyseur",
    "beta_degres_vers_radians",
    "charger_modele",
    "declarer_dcxb_radians",
    "declarer_dczr_dependance",
    "declarer_tables",
    "lire_combinaisons",
    "metadonnees",
    "option_combinaisons",
    "polaire_vers_cartesien",
    "radians_vers_degres",
]

#: Valeur de chaque argument Fortran quand la table ne le pilote pas : **celles du
#: modèle**, rien à réécrire ici — PYTHON/3_DONNEES/defauts_init.yaml pour AERINI et
#: AERCFG, le tirage neutre des lois (lois_dispersion.yaml) pour AERDSP, defauts_calcul.yaml
#: pour AERCAL.
#: charger_modele refuse un modèle qui n'en donne pas une par argument.
#: Pour une valeur propre à la validation : {**ModeleAeroElementaire.defauts_complets(), "biaicx": 0.005}.
DEFAUTS: dict[str, Any] = ModeleAeroElementaire.defauts_complets()

#: Libellé (mathtext) et unité de chaque axe et de chaque table sur les figures.
LIBELLES: dict[str, str | tuple[str, str]] = {
    "mach": "Mach", "alpha": (r"$\alpha$", "°"), "beta": (r"$\beta$", "°"),
    "alphat": (r"$\alpha_T$", "°"), "phia": (r"$\varphi_A$", "°"),
    "dm": (r"$\delta_m$", "°"), "dn": (r"$\delta_n$", "°"),
    "CX": "$C_X$", "CY": "$C_Y$", "CZ": "$C_Z$", "CL": "$C_l$", "CM": "$C_m$", "CN": "$C_n$",
    "DCXP": r"$\Delta C_{X,\mathrm{prop}}$", "DCMG": r"$\Delta C_{m,\mathrm{gouv}}$",
    "alpha_rad": (r"$\alpha$", "rad"),
    "DCZR": r"$\Delta C_{Z,\mathrm{voil}}$", "DCXB": r"$\Delta C_{X,\beta}$",
    "CLP": (r"$C_{l_p}$", "1/rad"), "CMQ": (r"$C_{m_q}$", "1/rad"),
    "CMAP": (r"$C_{m_{\dot\alpha}}$", "1/rad"), "CNR": (r"$C_{n_r}$", "1/rad"),
    "CNBP": (r"$C_{n_{\dot\beta}}$", "1/rad"),
}

#: Polaires : toutes par défaut (2D : une courbe par nœud de l'autre axe, dans les deux sens).
#: La 5D (6 × 5 × 5 × 7 × 5 nœuds) en aurait 4 775, toutes abscisses confondues : on retient
#: Mach 1, trois incidences, deux azimuts, DN nul.
POLAIRES: dict[str, Polaires] = {
    "DCMG": Polaires(
        abscisses=("alphat", "phia", "dm"),
        noeuds={"mach": [1.0], "alphat": [0.0, 10.0, 20.0], "phia": [0.0, 90.0], "dn": [0.0]},
        superposer="dm",
    ),
}

MACH_ALPHA = {"mach": "sature", "alpha": "extrapole"}
MACH_BETA = {"mach": "sature", "beta": "extrapole"}
#: Dérivées d'amortissement (par radian), tabulées en Mach seul.
AMORTISSEMENT = {
    "CLP": "amortissement de Cl par la vitesse de roulis p",
    "CMQ": "amortissement de Cm par la vitesse de tangage q",
    "CMAP": "amortissement de Cm par la dérivée de l'incidence",
    "CNR": "amortissement de Cn par la vitesse de lacet r",
    "CNBP": "amortissement de Cn par la dérivée du dérapage",
}


def polaire_vers_cartesien(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """(alphat, phia) → (alpha, beta), l'inverse de ce que fait AERCAL.

    Le code calcule cos(alphaT) = cos(alpha)·cos(beta) et
    phiA = atan2(sin(beta), sin(alpha)·cos(beta)) ; d'où
    tan(alpha) = tan(alphaT)·cos(phiA) et sin(beta) = sin(alphaT)·sin(phiA).

    Variante simple, quand une table est en (mach, alphat) sans azimut :
    ``vers_entrees=lambda df: {"alpha": df["alphat"], "beta": 0.0}``.
    """
    at = np.radians(df["alphat"].to_numpy())
    phi = np.radians(df["phia"].to_numpy())
    return {
        "alpha": np.degrees(np.arctan(np.tan(at) * np.cos(phi))),
        "beta": np.degrees(np.arcsin(np.sin(at) * np.sin(phi))),
    }


def radians_vers_degres(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """DCZR : la table est en radians, AERCAL reçoit des degrés — l'inverse de ``ALPHA / DEG``."""
    return {"alpha": np.degrees(df["alpha_rad"].to_numpy())}


def beta_degres_vers_radians(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Table en |beta| degrés, code en radians : ``beta = radians(beta_deg)``.

    ``beta_deg`` arrive **signé** : le dépliage des axes absolus met le signe sur
    la colonne de l'axe avant ``vers_entrees``, et ``radians(−x) = −radians(x)``
    au bit près — les deux côtés reçoivent le même angle au signe près.
    Plusieurs angles : ``{"alpha": np.radians(df["alpha_deg"]), "beta": …, "dm": …}``.
    """
    return {"beta": np.radians(df["beta_deg"].to_numpy())}


#: ``DEG`` d'AERCAL (``PARAMETER (DEG = 57.295779513082321D0)``), recopié pour calculer comme lui.
DEG = 57.295779513082321


def alpha_rad_calcule(df: pd.DataFrame) -> np.ndarray:
    """Ce que AERCAL calcule avant de lire DCZR : ``ARAD = ALPHA / DEG`` — la relation **directe**."""
    return np.asarray(df["alpha"].to_numpy(dtype=float) / DEG)


def declarer_dczr_dependance(modele: ModeleAeroElementaire) -> TableReference:
    """Exemple : DCZR déclarée par sa **dépendance** (``alpha_rad = f(alpha)``) plutôt que par l'inverse.

    Hors de ``declarer_tables`` (qui garde ``vers_entrees=radians_vers_degres``) ;
    s'emploie comme toute table :

        valider_lecture_tables([declarer_dczr_dependance(modele)], modele.calcul_aero_elementaire, DEFAUTS)

    ``alpha`` est retrouvé pour chaque point (nœud, face hors bornes, point de
    maille) par balayage puis bissection dans ``[-45, 45]`` degrés — plus large
    que les BORNES du modèle : c'est le domaine de recherche, pas de validité, et
    les faces hors bornes en ont besoin. Aucune tolérance déclarée : la
    résolution retombe sur le nœud au bit près
    (``tests/test_modele_aero.py::test_dczr_par_dependance``).
    """
    lire = modele.lire
    return TableReference(
        "DCZR", lire("aertab.tdczr"), {"mach": lire("aertab.tmach"), "alpha_rad": lire("aertab.talfr")},
        sonde="valid_tab_dczr",
        dependances={"alpha_rad": Dependance(entrees=("alpha",), relation=alpha_rad_calcule,
                                             bornes={"alpha": (-45.0, 45.0)},
                                             description="alpha_rad = alpha / DEG (AERCAL)")},
        bornes={"mach": "sature", "alpha_rad": "extrapole"},
        description="incrément de CZ de la voilure, tabulé en alpha en radians — entrées par résolution",
    )


def declarer_dcxb_radians(modele: ModeleAeroElementaire) -> TableReference:
    """Exemple : DCXB si AERCAL recevait beta **en radians** — table en |beta|, en degrés.

    Hors de ``declarer_tables`` : AERCAL reçoit des degrés. Pour l'essayer, appeler
    le modèle à travers un code « en radians », qui convertit en degrés avant AERCAL
    (``tests/test_modele_aero.py::test_dcxb_valeur_absolue_et_radians``) :

        def evaluer(df):
            return modele.calcul_aero_elementaire(df.assign(beta=np.degrees(df["beta"])))

        valider_lecture_tables([declarer_dcxb_radians(modele)], evaluer, DEFAUTS)

    Ce qui change par rapport à DCXB : l'axe s'appelle ``beta_deg`` (nommé ``beta``,
    il serait injecté tel quel, des degrés dans une entrée en radians), c'est lui
    qui est en valeur absolue, ``vers_entrees`` convertit, et la tolérance couvre
    l'aller-retour degrés → radians → degrés.
    """
    lire = modele.lire
    return TableReference(
        "DCXB", lire("aertab.tdcxb"), {"mach": lire("aertab.tmach"), "beta_deg": lire("aertab.tabeta")},
        sonde="valid_tab_dcxb",
        absolus=("beta_deg",),  # joué en beta_deg = +|beta| et −|beta|, puis converti
        vers_entrees=beta_degres_vers_radians,
        conditions={"mach": "> 0.8"},
        bornes={"mach": "sature", "beta_deg": "extrapole"},  # côté min : inatteignable, impliqué
        rtol=1e-12, atol=1e-15,
        justification=(
            "beta_deg → radians (numpy) → degrés (dans le code) ne retombe pas toujours au bit près "
            "sur le nœud : 1 ULP d'angle fois la pente de la table reste sous 1e-15 ; 1e-12 relatif "
            "laisse un facteur 1000."
        ),
        description="incrément de CX en dérapage, tabulé en |beta| degrés, code en radians — joué en ±beta",
    )


def declarer_tables(modele: ModeleAeroElementaire) -> list[TableReference]:
    """Les 15 tables du modèle, valeurs et grilles telles que le code les a en mémoire."""
    lire = modele.lire
    mach_alpha = {"mach": lire("aertab.tmach"), "alpha": lire("aertab.talpha")}
    mach_beta = {"mach": lire("aertab.tmach"), "beta": lire("aertab.tbeta")}

    return [
        TableReference("CX", lire("aertab.tcx"), mach_alpha, sonde="valid_tab_cx", bornes=MACH_ALPHA,
                       description="force axiale au point de référence"),
        TableReference("CZ", lire("aertab.tcz"), mach_alpha, sonde="valid_tab_cz", bornes=MACH_ALPHA,
                       description="force normale au point de référence"),
        TableReference("CM", lire("aertab.tcm"), mach_alpha, sonde="valid_tab_cm", bornes=MACH_ALPHA,
                       description="moment de tangage au point de référence, avant gouvernes et transport"),
        TableReference("CY", lire("aertab.tcy"), mach_beta, sonde="valid_tab_cy", bornes=MACH_BETA,
                       description="force latérale"),
        TableReference("CL", lire("aertab.tcl"), mach_beta, sonde="valid_tab_cl", bornes=MACH_BETA,
                       description="moment de roulis au point de référence"),
        TableReference("CN", lire("aertab.tcn"), mach_beta, sonde="valid_tab_cn", bornes=MACH_BETA,
                       description="moment de lacet au point de référence"),
        # Lue seulement propulsion allumée : sans « fixes », la sonde resterait NaN.
        TableReference("DCXP", lire("aertab.tdcxp"), {"mach": lire("aertab.tmachp")}, sonde="valid_tab_dcxp",
                       fixes={"ipropu": 1}, bornes={"mach": "sature"},
                       description="incrément de CX de la propulsion"),
        # Table en radians, entrée en degrés : l'axe garde son nom, vers_entrees convertit.
        TableReference("DCZR", lire("aertab.tdczr"), {"mach": lire("aertab.tmach"), "alpha_rad": lire("aertab.talfr")},
                       sonde="valid_tab_dczr", vers_entrees=radians_vers_degres,
                       bornes={"mach": "sature", "alpha_rad": "extrapole"},
                       rtol=1e-12, atol=1e-15,
                       justification=(
                           "alpha_rad → degrés (numpy) → radians (ALPHA / DEG dans le code) ne retombe pas "
                           "toujours au bit près : ~9 % des angles de [-0.35, 0.35] ratent d'1 ULP (les 7 nœuds "
                           "passent, par chance ; bornes et interpolation montrent 1 à 2 ULP sur la valeur). "
                           "1 ULP d'angle fois la pente reste sous 1e-15 ; 1e-12 relatif laisse un facteur 1000."
                       ),
                       description="incrément de CZ de la voilure, tabulé en alpha en radians"),
        # Table en |beta| (ABS(BETA) dans AERCAL) : une déclaration, jouée en +beta et en −beta.
        # Lue au-dessus de Mach 0.8 seulement (IF (MACH .GT. MDCXB)) : en dessous, rien à juger.
        TableReference("DCXB", lire("aertab.tdcxb"), {"mach": lire("aertab.tmach"), "beta": lire("aertab.tabeta")},
                       sonde="valid_tab_dcxb", absolus=("beta",), conditions={"mach": "> 0.8"},
                       bornes={"mach": "sature", "beta": "extrapole"},  # côté min : |beta| < 0, inatteignable
                       description="incrément de CX en dérapage, tabulé en |beta| — joué en ±beta"),
        # 5D au format N/TX/T (NTDCMG, TXDCMG, TDCMG), en angles polaires : alphat et phia
        # ne sont pas des entrées du modèle.
        TableReference.depuis_ntx(
            "DCMG", lire("aertb5.ntdcmg"), lire("aertb5.txdcmg"), lire("aertb5.tdcmg"),
            axes=("mach", "alphat", "phia", "dm", "dn"),
            sonde="valid_tab_dcmg",
            vers_entrees=polaire_vers_cartesien,
            bornes={"mach": "sature", "alphat": ("inatteignable", "extrapole"), "phia": "inatteignable",
                    "dm": "sature", "dn": "sature"},
            rtol=1e-12, atol=1e-15,
            justification=(
                "(alphaT, phiA) → (alpha, beta) → (alphaT, phiA) ne retombe pas au bit près sur le "
                "nœud (acos, atan2) : l'écart d'arrondi, quelques 1e-15 deg, multiplié par la pente "
                "de la table, reste sous 1e-15 ; 1e-12 relatif laisse un facteur 1000."
            ),
            description="incrément de Cm des gouvernes, tabulé en (Mach, alphaT, phiA, DM, DN)",
        ),
        # Amortissement : cinq dérivées sur la même grille de Mach, sonde et table du même nom.
        *(TableReference(nom, lire(f"aertab.t{nom.lower()}"), {"mach": lire("aertab.tmacha")},
                         sonde=f"valid_tab_{nom.lower()}", bornes={"mach": "sature"}, description=description)
          for nom, description in AMORTISSEMENT.items()),
    ]


class _Analyseur(argparse.ArgumentParser):
    """Une option inconnue (celles de la démonstration comprises) sort en 1, pas en 2.

    2 veut dire « non conforme » pour RUN_VALIDATION.sh : une erreur d'appel ne
    doit pas pouvoir passer pour un verdict.
    """

    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        print(f"{self.prog} : erreur : {message}", file=sys.stderr)
        sys.exit(1)


def analyseur(description: str) -> argparse.ArgumentParser:
    """L'analyseur de ligne de commande des scripts de test."""
    return _Analyseur(description=description)


def charger_modele(module: str | None, dossier: Path | None) -> ModeleAeroElementaire | None:
    """Le modèle, ou ``None`` après avoir dit comment construire le module."""
    try:
        modele = ModeleAeroElementaire(module, dossier=dossier, sondes=True, verbose=False)  # les tests de tables lisent les sondes
    except ModuleNotFoundError as erreur:
        print(f"{erreur}\n  → cd {PYTHON} && bash construire.sh", file=sys.stderr)
        return None
    except (ErreurModele, ErreurDispersion) as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return None
    manquants = [n for n in modele.colonnes_obligatoires if n not in DEFAUTS]
    if manquants:  # chaque test pilote les arguments que ses tables ne pilotent pas
        print(f"erreur : pas de valeur par défaut pour {', '.join(manquants)} — à déclarer dans "
              "PYTHON/3_DONNEES : defauts_init.yaml (init) ou defauts_calcul.yaml (calcul)",
              file=sys.stderr)
        return None
    return modele


def option_combinaisons(p: argparse.ArgumentParser) -> None:
    """``--combinaisons [N] [VARIABLE=N …]``, la même option pour les trois tests de table."""
    p.add_argument("--combinaisons", nargs="*", default=None, metavar="N|VAR=N",
                   help="rejouer chaque point pour toutes les combinaisons des entrées que la table ne pilote "
                        "pas : seul, celles de PYTHON/3_DONNEES/defauts_calcul.yaml ; N, chaque entrée bornée en N "
                        "valeurs (bornes comprises) ; VAR=N, celle-là seule (0 la retire). Tous les appels "
                        "sont gardés en mémoire : 1 à 2 Go par million")


def lire_combinaisons(args: argparse.Namespace) -> tuple[dict[str, list[Any]] | None, str | None]:
    """``(valeurs, scénario)`` de ``--combinaisons``, prises dans ``defauts_calcul.yaml`` ; ``(None, None)`` sans l'option.

    ``[]`` : la clé ``combinaisons`` de chaque argument ; ``N`` : chaque argument borné en N
    valeurs régulières, bornes comprises, sauf ``combinaisons: non`` (vitesses angulaires,
    vitesse, pression dynamique : aucune table n'en dépend) ; ``VARIABLE=N`` ne change que celui-là
    (0 le retire). Le scénario nomme le dossier de sortie : ``combinaisons``,
    ``combinaisons_3_alpha5``… Lève ErreurModele sur une spécification mal écrite.
    """
    specs = getattr(args, "combinaisons", None)
    if specs is None:
        return None, None
    return ModeleAeroElementaire.combinaisons_depuis(specs), "_".join(["combinaisons", *(s.replace("=", "") for s in specs)])


def metadonnees(modele: ModeleAeroElementaire, scenario: str) -> dict[str, str]:
    """Ce qui identifie le code testé, repris en tête du rapport."""
    chemin = modele.bibliotheque.__file__
    sha = hashlib.sha256(Path(chemin).read_bytes()).hexdigest()[:16] if chemin else "?"
    return {
        "code": "modele_aero (exemple cfd-validation)",
        "module": f"{modele.bibliotheque.__name__} — sha256 {sha}…",
        "constantes": ", ".join(f"{k}={DEFAUTS[k]}" for k in modele.arguments_init),
        "scénario": scenario,
    }
