"""Le site d'analyse d'un modèle : un seul fichier HTML, sans dépendance, sans réseau.

L'équivalent, pour les **résultats** d'un modèle, de la page d'inspection pour ses
tables : des familles de courbes et de cartes qu'on explore (grandeur, condition,
configuration, zoom, écart, coupes, valeurs), un point de vol à lire au curseur, les
chiffres clés et les avertissements. Le gabarit, le style et les scripts
(``caracterisation_web/``, plus les deux scripts de base de la page d'inspection) sont
inlinés, les données intégrées en JSON : le fichier se copie seul et s'ouvre en ``file://``.

``donnees`` est un dictionnaire ; seules ``titre`` et ``familles`` sont obligatoires ::

    {"titre": …, "sous_titre": …, "date": …,
     "identite":       [{"titre": …, "lignes": [[libellé, valeur], …]}, …],
     "chiffres":       [{"section": clé, "libelle": …, "valeur": …}, …],
     "avertissements": [[section, message], …],
     "configurations": [{"nom": "PLEIN", "libelle": …, "xg": −3.65}, …],
     "domaines":       {"mach": […], "idomai": […], "noms": {"1": "subsonique", …}, "hors": [0]} | None,
     "silhouette":     {"image": "data:image/png;base64,…", "x0", "x1", "z0", "z1"} | None,
     "isometrie":      "data:image/png;base64,…" | None          (page de garde du rapport)
     "sections":       [{"cle": …, "titre": …, "legende": …}, …],
     "familles":       [famille, …],
     "palettes":       {"defaut": {"courbes": clé, "cartes": clé}} | None      (palettes.py ; « auto » sinon)
     "point":          {"tables": […], "grandeurs": […], …} | None}

Une **famille** est ce qu'une figure montre, avec toutes ses données ::

    {"id": …, "section": clé, "titre": …, "genre": "courbes" | "carte" | "poles" | "diagramme",
     "x":         {"col": "alpha", "nom": "Incidence", "symbole": r"$\\alpha$", "unite": "°"},
     "y":         l'ordonnée d'une carte, même forme,
     "grandeurs": [{"cle", "col", "nom", "symbole", "unite", "note", "reperes": [[valeur, texte]], "signe"}],
     "dims":      [{"col": "mach", "symbole": "M", "unite": ""}, …],
     "sources":   [{"conf": "PLEIN", "col": {"alpha": […], "mach": […], "CN": […]}}, …]}

Les clés ``symbole`` sont en mathtext, comme les libellés de cfd-plot : traduites ici en
HTML. Tout le reste est échappé par la page.
"""

from __future__ import annotations

import html
import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from cfd_validation.report import inspection, palettes

__all__ = ["DOSSIER_WEB", "SCRIPTS", "ecrire_caracterisation", "rendre_caracterisation"]

#: Gabarit, style et scripts de la page.
DOSSIER_WEB = Path(__file__).resolve().parent / "caracterisation_web"
#: Scripts repris de la page d'inspection, puis ceux du site (10 à 80 sans DOM, testés sous node).
SCRIPTS_COMMUNS = ("00_base.js", "20_echelle.js")
SCRIPTS = ("10_donnees.js", "15_palettes.js", "20_courbes.js", "25_pied.js", "30_carte.js", "40_silhouette.js", "50_notes.js",
           "55_orthographe.js", "60_rapport.js", "70_calcul.js", "75_creer.js", "80_description.js", "90_main.js")
GENRES = ("courbes", "carte", "poles", "diagramme", "controle")


def _propre(valeur: Any, cle: str = "") -> Any:
    """Types JSON stricts : nombres à 7 chiffres significatifs, NaN et infini → ``None``, mathtext → HTML."""
    if isinstance(valeur, Mapping):
        return {str(k): _propre(v, str(k)) for k, v in valeur.items()}
    if isinstance(valeur, str):
        return inspection.mathtext_vers_html(valeur) if cle == "symbole" else valeur
    if valeur is None or isinstance(valeur, bool):
        return valeur
    if hasattr(valeur, "tolist"):  # tableau ou scalaire NumPy
        valeur = valeur.tolist()
    if isinstance(valeur, Sequence) and not isinstance(valeur, str):
        return [_propre(v) for v in valeur]
    if isinstance(valeur, (int, float)):
        if isinstance(valeur, int):
            return int(valeur)
        return float(f"{valeur:.7g}") if math.isfinite(valeur) else None
    return str(valeur)


def _verifier(donnees: Mapping[str, Any]) -> None:
    absentes = [c for c in ("titre", "familles") if c not in donnees]
    if absentes:
        raise ValueError(f"site : clé(s) absente(s) : {', '.join(absentes)}")
    vus: set[str] = set()
    for f in donnees["familles"]:
        if f.get("genre") not in GENRES:
            raise ValueError(f"famille {f.get('id')!r} : genre {f.get('genre')!r} inconnu ({', '.join(GENRES)})")
        if f["id"] in vus:
            raise ValueError(f"famille {f['id']!r} déclarée deux fois")
        vus.add(f["id"])
        for s in f.get("sources", ()):
            longueurs = {c: len(v) for c, v in s["col"].items()}
            if len(set(longueurs.values())) > 1:
                raise ValueError(f"famille {f['id']!r}, source {s['conf']!r} : colonnes de longueurs différentes {longueurs}")


def _script(dossier: Path, nom: str) -> str:
    code = (dossier / "js" / nom).read_text(encoding="utf-8")
    if "</script" in code.lower():
        raise ValueError(f"{nom} contient « </script » : il fermerait sa propre balise une fois inliné")
    return f"<script>/* {nom} */\n{code}</script>"


def rendre_caracterisation(donnees: Mapping[str, Any], *, version: str = "") -> str:
    """Le document HTML complet."""
    _verifier(donnees)
    propres = _propre(donnees)
    propres["palettes"] = _propre(palettes.pour_le_site(**(propres.get("palettes") or {}).get("defaut", {})))
    propres.setdefault("date", datetime.now().strftime("%Y-%m-%d %H:%M"))
    gabarit = (DOSSIER_WEB / "gabarit.html").read_text(encoding="utf-8")
    remplacements = {
        "@VERSION@": html.escape(version),
        "@TITRE@": html.escape(str(propres["titre"])),
        "@SOUS_TITRE@": html.escape(str(propres.get("sous_titre", ""))),
        "@DATE@": html.escape(str(propres["date"])),
        "@CSS@": (DOSSIER_WEB / "style.css").read_text(encoding="utf-8"),
        "@SCRIPTS@": "\n".join([_script(inspection.DOSSIER_WEB, n) for n in SCRIPTS_COMMUNS]
                               + [_script(DOSSIER_WEB, n) for n in SCRIPTS]),
    }
    for cle, valeur in remplacements.items():
        gabarit = gabarit.replace(cle, valeur)
    return gabarit.replace("@DONNEES@", inspection.json_sur(propres))


def ecrire_caracterisation(donnees: Mapping[str, Any], chemin: str | Path = "caracterisation.html") -> Path:
    """Écrit le site et rend son chemin. ``donnees["date"]`` fixée : fichier reproductible octet pour octet."""
    from cfd_validation import __version__

    sortie = Path(chemin)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(rendre_caracterisation(donnees, version=__version__), encoding="utf-8")
    return sortie
