"""Les dispersions du modèle aéro pour le test 05 — **le fichier à éditer**.

Le test 05 (``05_DISPERSION/05_dispersion.py``) vérifie deux choses :

1. **les lois** — les biais et facteurs d'échelle tirés suivent les lois du
   modèle (``PYTHON/3_DONNEES/lois_dispersion.yaml``), et ceux que le code
   applique *réellement*, identifiés sur ses sondes, aussi ;
2. **la réponse du modèle** — à chaque appel, la valeur dispersée vaut
   ``B + F · nominale``, au bit près, et la grandeur délivrée suit la loi
   combinée qu'on en attend.

Rien ici ne recopie une loi : lois, convention, arguments et sondes sont ceux du
modèle (``DISPERSIONS``). On déclare seulement où appeler (les points de vol) et
combien tirer ; les contrôles sont dans le paquet (``valider_dispersion``).

Pour un autre code : réécrire ``POINTS_DE_VOL`` et ``TABLES``, garder les noms.
"""

from __future__ import annotations

from typing import Any

from tables_modele import ModeleAeroElementaire

from cfd_validation import Dispersions

#: Les dispersions du modèle : lois, convention, arguments de AERDSP et sondes nominale / dispersée.
DISPERSIONS: Dispersions = ModeleAeroElementaire.DISPERSIONS
if not DISPERSIONS:
    raise SystemExit("ModeleAeroElementaire.DISPERSIONS est vide : rien à valider au test 05")

#: Coefficient → table de ``tables_modele.declarer_tables`` que sa loi disperse : ses
#: polaires (test 03) reçoivent le faisceau des tirages. Coefficient absent : pas de
#: polaire dispersée.
TABLES: dict[str, str] = {c: c for c in DISPERSIONS.correspondance}

#: Points de vol, en arguments de AERCAL (ceux d'init : leurs valeurs par défaut).
#: **Chaque** coefficient dispersé doit y être lu, non nul, et différent d'un point à
#: l'autre (il en faut deux pour identifier B et F) : dérapage non nul (CY, CL, CN),
#: propulsion allumée (ΔCX propulsion), braquages non nuls (ΔCm gouvernes).
POINTS_DE_VOL: dict[str, dict[str, Any]] = {
    "P1": {"mach": 0.8, "alpha":  4.0, "beta":  3.0, "xg": 1.15, "yg": 0.0, "zg": 0.0, "ipropu": 1, "dm":  5.0, "dn":  2.0,
           "p":  30.0, "q":  5.0, "r": -4.0, "alphap":  2.0, "betap": -1.0, "vit": 272.0, "pdyn": 45.0e3},
    "P2": {"mach": 1.2, "alpha": -6.0, "beta": -2.0, "xg": 1.25, "yg": 0.0, "zg": 0.0, "ipropu": 1, "dm": -8.0, "dn":  0.0,
           "p": -45.0, "q": -8.0, "r":  6.0, "alphap": -3.0, "betap":  2.0, "vit": 408.0, "pdyn": 102.0e3},
    "P3": {"mach": 1.6, "alpha": 10.0, "beta":  6.0, "xg": 1.10, "yg": 0.0, "zg": 0.0, "ipropu": 1, "dm": 10.0, "dn": -5.0,
           "p":  60.0, "q": 12.0, "r": -9.0, "alphap":  5.0, "betap": -4.0, "vit": 544.0, "pdyn": 181.0e3},
    "P4": {"mach": 0.5, "alpha": -2.0, "beta": -5.0, "xg": 1.20, "yg": 0.0, "zg": 0.0, "ipropu": 1, "dm": -3.0, "dn":  4.0,
           "p":   0.0, "q":  0.0, "r":  0.0, "alphap":  0.0, "betap":  0.0, "vit": 170.0, "pdyn": 17.7e3},
}

#: Taille du lot, rejoué à chaque point de vol : 500 tirages × 4 points = 2 000 appels.
N_TIRAGES: int = 500
#: Graine du lot (une autre graine = un autre échantillon, même verdict attendu).
GRAINE: int = 2026
#: Plan d'échantillonnage : Monte-Carlo, le seul i.i.d., ce que suppose Kolmogorov-Smirnov.
METHODE: str = "mc"
#: Tirages par faisceau des polaires dispersées (un faisceau se lit dès 30, ne gagne rien après 100).
N_POLAIRES: int = 50

#: Risque global des contrôles statistiques, corrigé pour leur nombre (Šidák).
ALPHA: float = 0.05

#: Réponse du code : |code − (B + F · nominale)| ≤ atol + rtol · |…|. **Au bit près** : même
#: multiplication, même addition, même ordre. Une compilation en FMA (-march=native) change le
#: dernier bit : déclarer alors rtol = 2.3e-16 (1 ULP) et le justifier.
REPONSE: dict[str, Any] = {
    "rtol":          0.0,
    "atol":          0.0,
    "justification": "même opération B + F·c, même ordre, en double précision : identité bit à bit attendue",
}

#: Écart toléré entre (B, F) identifiés par moindres carrés et (B, F) tirés, relatif au coefficient.
IDENTIFICATION_RTOL: float = 1e-9
