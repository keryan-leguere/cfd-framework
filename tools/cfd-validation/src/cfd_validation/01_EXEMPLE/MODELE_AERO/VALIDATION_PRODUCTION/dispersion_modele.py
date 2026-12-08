"""Les dispersions du modèle aéro, déclarées une fois pour le test 05 — **le fichier à éditer**.

Le test 05 (``05_DISPERSION/05_dispersion.py``) vérifie deux choses :

1. **les lois de construction** — les biais et facteurs d'échelle tirés suivent
   bien les lois du modèle (``PYTHON/lois_dispersion.yaml``), et ceux que le code
   applique *réellement*, identifiés sur ses sondes, aussi ;
2. **la réponse du modèle** — à chaque appel, la valeur dispersée vaut
   ``B + F · nominale`` (convention ``lineaire``), au bit près, et la grandeur
   délivrée suit la loi combinée qu'on en attend. La **nominale** est la valeur
   sondée juste avant la dispersion (``valid_dsp_<c>_nom``), pas forcément la
   valeur lue dans la table : un calcul peut s'intercaler entre les deux.

Rien ici ne recopie une loi : elles sont **reprises du modèle** (le YAML que lit
``ModeleAero``, avec la convention et les arguments de AERDSP). On déclare
seulement où regarder (les sondes, après calcul), où appeler (les points de
vol) et combien tirer.

Pour un autre code : réécrire ``SONDES`` (ou ``SONDE_NOMINALE`` /
``SONDE_DISPERSEE`` de la classe du modèle), ``TABLES``, ``POINTS_DE_VOL`` et,
si sa convention diffère, ``REPONSE`` ; garder les noms.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ICI = Path(__file__).resolve().parent
PYTHON = ICI.parent / "PYTHON"
if str(PYTHON) not in sys.path:
    sys.path.insert(0, str(PYTHON))

from modele_aero import ModeleAero  # noqa: E402

_LOIS = ModeleAero.lire_lois()
if _LOIS is None:
    raise SystemExit("ModeleAero.FICHIER_LOIS = None : pas de dispersion, rien à valider au test 05")
#: Le fichier des lois du modèle (ModeleAero.FICHIER_LOIS).
FICHIER_LOIS: Path = ModeleAero.chemin_fichier(ModeleAero.FICHIER_LOIS or "")
#: Les lois : **celles du modèle**, telles quelles (format cfd-dispersion).
DICT_LAW: dict[str, dict[str, float]] = _LOIS.table
#: Corrélation déclarée dans le fichier des lois (None : composantes indépendantes).
CORRELATION: Any = _LOIS.correlation
#: La relation que le code applique, celle des lois : c' = B + F · c.
CONVENTION: str = _LOIS.convention
#: Coefficient → arguments de AERDSP (biais | None, facteur), ceux des lois.
DISPERSION: dict[str, tuple[str | None, str]] = _LOIS.correspondance

#: Coefficient → (sonde de la valeur nominale juste avant la dispersion, sonde de la valeur
#: dispersée), lues **après** le calcul (COMMON /PRBDSP/, SOURCES/aero_probe.inc). Les noms
#: viennent de la classe du modèle (``ModeleAero.SONDE_NOMINALE`` = "valid_dsp_{c}_nom",
#: ``SONDE_DISPERSEE`` = "valid_dsp_{c}") ; une sonde absente de la sortie est refusée en
#: tête du test, nommée, avec la liste des sondes que le code rend.
SONDES: dict[str, tuple[str, str]] = ModeleAero.sondes_dispersion()

#: Coefficient → table déclarée dans ``tables_modele.declarer_tables`` que sa loi disperse :
#: ses polaires (test 03) reçoivent le faisceau des tirages. Un coefficient absent : pas de
#: polaire dispersée (sa valeur ne vient pas d'une table, ou d'une table non déclarée).
TABLES: dict[str, str] = {c: c for c in DISPERSION}

#: Points de vol, en arguments de AERCAL (les arguments d'init : leurs valeurs par défaut).
#: Choisis pour que **chaque** coefficient dispersé y soit lu et non nul, avec des
#: valeurs différentes d'un point à l'autre (il en faut deux pour identifier B et F) :
#: dérapage non nul (CY, CL, CN), propulsion allumée (ΔCX propulsion), braquages
#: non nuls (ΔCm gouvernes).
POINTS_DE_VOL: dict[str, dict[str, Any]] = {
    "P1": {"mach": 0.8, "alpha":  4.0, "beta":  3.0, "xg": 1.15, "yg": 0.0, "zg": 0.0, "ipropu": 1, "dm":  5.0, "dn":  2.0},
    "P2": {"mach": 1.2, "alpha": -6.0, "beta": -2.0, "xg": 1.25, "yg": 0.0, "zg": 0.0, "ipropu": 1, "dm": -8.0, "dn":  0.0},
    "P3": {"mach": 1.6, "alpha": 10.0, "beta":  6.0, "xg": 1.10, "yg": 0.0, "zg": 0.0, "ipropu": 1, "dm": 10.0, "dn": -5.0},
    "P4": {"mach": 0.5, "alpha": -2.0, "beta": -5.0, "xg": 1.20, "yg": 0.0, "zg": 0.0, "ipropu": 1, "dm": -3.0, "dn":  4.0},
}

#: Taille du lot. Le même lot est rejoué à chaque point de vol (plan croisé) : 500
#: tirages × 4 points = 2 000 appels, ~1 s. Au-delà de quelques centaines, le test de
#: forme (Kolmogorov–Smirnov) voit des écarts de 5 % sur l'écart-type.
N_TIRAGES: int = 500
#: Graine du lot (reproductible ; une autre graine = un autre échantillon, même verdict attendu).
GRAINE: int = 2026
#: Polaires dispersées (``polaires_dispersion.py``) : les polaires du test 03 (``tables_modele.POLAIRES``)
#: avec le faisceau des N_POLAIRES premiers tirages du lot. ~7 200 points × (N + 1) appels :
#: 50 tirages, ~30 s ; un faisceau se lit à 30 tirages et ne gagne plus rien au-delà de 100.
N_POLAIRES: int = 50
#: Plan d'échantillonnage : Monte-Carlo, le seul qui rende un échantillon i.i.d. — ce
#: que suppose le test de Kolmogorov–Smirnov (un LHS passe *trop* bien).
METHODE: str = "mc"

#: Risque global des contrôles statistiques, corrigé pour leur nombre (Šidák) : sur
#: un modèle conforme, le test entier rejette à tort une fois sur 20 au plus.
ALPHA: float = 0.05

#: Contrôle de la réponse : |code − (B + F · table)| ≤ atol + rtol · |B + F · table|.
#: Défaut **au bit près** : le Fortran fait la même multiplication et la même
#: addition, dans le même ordre, en double. Une compilation qui fusionne
#: l'opération en FMA (-march=native sur un processeur qui en a) change le dernier
#: bit : déclarer alors rtol = 2.3e-16 (1 ULP) avec sa justification.
REPONSE: dict[str, Any] = {
    "rtol":          0.0,
    "atol":          0.0,
    "justification": "même opération B + F·c, même ordre, en double précision : identité bit à bit attendue",
}

#: Identification des (B, F) effectivement appliqués : moindres carrés de
#: ``dsp = B + F · tab`` sur les points de vol, tirage par tirage. Écart toléré
#: aux valeurs tirées, relatif à l'échelle du coefficient — la résolution du
#: système (4 équations) coûte quelques ULP.
IDENTIFICATION_RTOL: float = 1e-9
