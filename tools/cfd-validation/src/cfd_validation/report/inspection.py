"""La page d'inspection : un seul fichier HTML, sans dépendance, sans réseau.

Le gabarit, la feuille de style et les scripts (``inspection_web/``) sont
inlinés ; les données de ``engine.inspection.construire_inspection`` sont
intégrées en JSON dans une balise ``<script type="application/json">``. Le
fichier se copie seul sur un poste isolé et s'ouvre en ``file://``.

Les libellés des figures du paquet sont en mathtext (``$\\alpha_T$``) : ils sont
traduits ici en HTML (``α<sub>T</sub>``), le seul endroit où la page en a besoin.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

__all__ = ["DOSSIER_WEB", "SCRIPTS", "json_sur", "mathtext_vers_html", "rendre_inspection"]

#: Gabarit, style et scripts de la page.
DOSSIER_WEB = Path(__file__).resolve().parent / "inspection_web"
#: Les scripts, dans l'ordre de chargement (00 à 40 sans DOM, testés sous node).
SCRIPTS = ("00_base.js", "10_table.js", "20_echelle.js", "30_dispersion.js", "40_svg.js", "90_main.js")

_GRECQUES = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ϵ", "varepsilon": "ε", "zeta": "ζ",
    "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
    "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "ϕ", "varphi": "φ",
    "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    "infty": "∞", "partial": "∂", "cdot": "·", "times": "×", "pm": "±", "circ": "°", "prime": "′",
}


def _math(texte: str) -> str:
    texte = re.sub(r"\\dot\s*(?:\{([^{}]*)\}|(\\[A-Za-z]+|[A-Za-z]))", lambda m: (m.group(1) or m.group(2)) + " \u0307", texte)
    t = re.sub(r"\\(?:mathrm|mathit|mathbf|text|operatorname)\{([^{}]*)\}", r"\1", texte)
    t = re.sub(r"\\([A-Za-z]+)", lambda m: _GRECQUES.get(m.group(1), m.group(1)), t)
    t = re.sub(r"(?<!\\) ", "", t)  # en mode math, l'espace ne compte pas (« \, » en ajoute un)
    t = t.replace("\\,", " ").replace("\\ ", " ")
    for _ in range(8):  # indices et exposants, du plus imbriqué au plus large
        avant = t
        t = re.sub(r"_\{([^{}]*)\}", r"<sub>\1</sub>", t)
        t = re.sub(r"\^\{([^{}]*)\}", r"<sup>\1</sup>", t)
        t = re.sub(r"_([^{<\s])", r"<sub>\1</sub>", t)
        t = re.sub(r"\^([^{<\s])", r"<sup>\1</sup>", t)
        if t == avant:
            break
    return t.replace("{", "").replace("}", "")


def mathtext_vers_html(texte: str) -> str:
    """``r"$\\Delta C_{X,\\mathrm{prop}}$"`` → ``ΔC<sub>X,prop</sub>`` ; le texte hors ``$…$`` est échappé."""
    morceaux = str(texte).split("$")
    sortie = []
    for i, m in enumerate(morceaux):
        e = html.escape(m, quote=False)
        sortie.append(_math(e) if i % 2 == 1 else e)
    return "".join(sortie)


def json_sur(donnees: Any) -> str:
    """JSON strict (pas de NaN), chaque ``<`` écrit ``\\u003c`` : rien ne peut fermer la balise qui le contient.

    ``<`` n'apparaît que dans des chaînes JSON, où ``\\u003c`` relit le même caractère.
    """
    texte = json.dumps(donnees, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return texte.replace("<", "\\u003c")


def _script(nom: str) -> str:
    code = (DOSSIER_WEB / "js" / nom).read_text(encoding="utf-8")
    if "</script" in code.lower():
        raise ValueError(f"{nom} contient « </script » : il fermerait sa propre balise une fois inliné")
    return f"<script>/* {nom} */\n{code}</script>"


def rendre_inspection(donnees: dict[str, Any], *, version: str = "") -> str:
    """Le document HTML complet."""
    donnees = dict(donnees)
    donnees["tables"] = [
        {**t, "libelle_html": mathtext_vers_html(t["libelle"]),
         "axes": [{**a, "libelle_html": mathtext_vers_html(a["libelle"])} for a in t["axes"]]}
        for t in donnees["tables"]
    ]
    gabarit = (DOSSIER_WEB / "gabarit.html").read_text(encoding="utf-8")
    remplacements = {
        "@VERSION@": html.escape(version),
        "@TITRE@": html.escape(str(donnees.get("titre", ""))),
        "@DATE@": html.escape(str(donnees.get("date", ""))),
        "@CSS@": (DOSSIER_WEB / "style.css").read_text(encoding="utf-8"),
        "@SCRIPTS@": "\n".join(_script(n) for n in SCRIPTS),
    }
    for cle, valeur in remplacements.items():
        gabarit = gabarit.replace(cle, valeur)
    # les données en dernier : elles ne doivent pas être relues comme des marqueurs
    return gabarit.replace("@DONNEES@", json_sur(donnees))
