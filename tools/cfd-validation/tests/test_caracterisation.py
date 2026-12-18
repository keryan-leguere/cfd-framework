"""Le site d'analyse (``ecrire_caracterisation``) : données intégrées, échappement, refus, scripts sous node."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from cfd_validation import ecrire_caracterisation
from cfd_validation.report.caracterisation import DOSSIER_WEB, SCRIPTS, rendre_caracterisation

EXECUTER_JS = Path(__file__).resolve().parent / "caracterisation_js" / "executer.js"
NODE = shutil.which("node")


def _donnees(**extra: Any) -> dict[str, Any]:
    famille = {
        "id": "B/01", "section": "B", "titre": "Polaires", "genre": "courbes",
        "x": {"col": "alpha", "nom": "Incidence", "symbole": r"$\alpha$", "unite": "°"},
        "grandeurs": [{"cle": "CN", "col": "CN", "nom": "Force normale", "symbole": "$C_N$", "unite": "-"}],
        "dims": [], "sources": [{"conf": "A", "col": {"alpha": np.array([0.0, 1.0, 2.0]), "CN": np.array([0.1 + 0.2, np.nan, np.inf])}}],
    }
    return {"titre": "Essai", "date": "2026-01-01", "sections": [{"cle": "B", "titre": "Polaires"}], "familles": [famille], **extra}


def _lire(page: str) -> dict[str, Any]:
    trouve = re.search(r'id="donnees">(.*?)</script>', page, re.S)
    assert trouve is not None
    lu: dict[str, Any] = json.loads(trouve.group(1), parse_constant=lambda c: pytest.fail(f"JSON non strict : {c}"))
    return lu


def test_page_autonome_et_donnees_strictes(tmp_path: Path) -> None:
    f = ecrire_caracterisation(_donnees(), tmp_path / "site" / "site.html")
    page = f.read_text(encoding="utf-8")
    for nom in SCRIPTS:
        assert f"/* {nom} */" in page
    assert not re.search(r'(?:src|href)="(?:https?:)?//', page) and "@import" not in page
    # le seul réseau : le serveur local de caracteriser.py --servir, à des adresses relatives api/…
    assert set(re.findall(r"fetch\(([^,)]*)", page)) == {"chemin", "'api/etat'", "'api/annotations'", "'api/figure'"}
    assert set(re.findall(r"'(api/[^']*)'", page)) == {"api/etat", "api/calcul", "api/annotations", "api/figure", "api/rapport", "api/word"}
    # le premier argument de chaque appel est une de ces adresses, écrite en dur (jamais composée)
    assert set(re.findall(r"(?<!function )appeler\(([^,]*),", page)) == {
        "'api/calcul'", "'api/annotations'", "genre === 'word' ? 'api/word' : 'api/rapport'"}
    d = _lire(page)["familles"][0]
    assert d["sources"][0]["col"]["CN"] == [0.3, None, None]
    assert d["grandeurs"][0]["symbole"] == "C<sub>N</sub>" and d["x"]["symbole"] == "α"
    assert not re.search(r"@[A-Z_]+@", page)


def test_texte_hostile_echappe() -> None:
    page = rendre_caracterisation(_donnees(titre="</title><script>x", avertissements=[["B", "</script><b>"]]))
    assert "<title>&lt;/title&gt;&lt;script&gt;x</title>" in page
    assert _lire(page)["avertissements"] == [["B", "</script><b>"]]


def test_reproductible_a_date_fixee() -> None:
    assert rendre_caracterisation(_donnees()) == rendre_caracterisation(_donnees())
    sans = _donnees()
    del sans["date"]
    assert re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d$", _lire(rendre_caracterisation(sans))["date"])


def test_refus() -> None:
    with pytest.raises(ValueError, match="familles"):
        rendre_caracterisation({"titre": "x"})
    f = _donnees()["familles"][0]
    with pytest.raises(ValueError, match="genre"):
        rendre_caracterisation({"titre": "x", "familles": [{**f, "genre": "camembert"}]})
    with pytest.raises(ValueError, match="deux fois"):
        rendre_caracterisation({"titre": "x", "familles": [f, f]})
    with pytest.raises(ValueError, match="longueurs"):
        rendre_caracterisation({"titre": "x", "familles": [{**f, "sources": [{"conf": "A", "col": {"a": [1], "b": [1, 2]}}]}]})


def test_aucun_module_es() -> None:
    """Firefox refuse ``import`` sur une page ``file://``."""
    for nom in SCRIPTS:
        assert not re.search(r"^\s*(?:import|export)\s", (DOSSIER_WEB / "js" / nom).read_text(encoding="utf-8"), re.M)


@pytest.mark.skipif(NODE is None, reason="node absent")
def test_scripts_sous_node() -> None:
    r = subprocess.run([str(NODE), str(EXECUTER_JS)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
