#!/usr/bin/env python3
"""Charger un modèle aéro depuis n'importe quel script, en donnant le chemin de son dossier.

    import sys
    sys.path.insert(0, "/chemin/MODELE_AERO/OUTILS")     # ou copier ce fichier à côté du script
    from charger_modele import charger_modele

    m = charger_modele("/chemin/MODELE_AERO")            # vrai chemin, relatif, ~ ou lien symbolique
    modele = m.ModeleAero()                              # la surcouche
    brut = m.ModeleAeroElementaire()                     # les arguments Fortran
    df = modele.calcul_aero(points)

    m.ErreurModele, m.surcouche, m.elementaire           # l'exception, et les deux modules entiers

Ce que la fonction garantit :

- **À jour.** Rappelée sur un dossier déjà chargé, elle rend le même objet si rien n'a
  changé ; si un fichier Python, un YAML de 3_DONNEES ou le module compilé a changé,
  elle recharge tout. Un ``ModeleAero()`` construit avant garde son code et son module
  compilé : rappeler ``charger_modele`` puis reconstruire l'objet pour les nouveaux. Les
  valeurs d'init et les lois (3_DONNEES), elles, sont relues à chaque calcul par tous.
- **Plusieurs modèles.** Chaque dossier a ses propres classes, ses propres données et son
  propre état Fortran, même si tous s'appellent ``ModeleAero`` et ``aerolib`` :

      v1, v2 = charger_modele("MODELE_V1"), charger_modele("MODELE_V2")
      ecart = v2.ModeleAero().calcul_aero(df)["CA"] - v1.ModeleAero().calcul_aero(df)["CA"]

- **Rien ne fuit.** ``sys.path`` et les modules déjà importés par le script (même nommés
  ``modele_aero``) sont rendus dans l'état où ils étaient. En contrepartie,
  ``import modele_aero`` ne trouve pas le modèle chargé : on passe par l'objet rendu.

Un lien et son dossier réel désignent le même modèle ; un lien redirigé vers un autre
dossier, un autre modèle. Le chemin peut aussi être celui de PYTHON/. Bibliothèque
standard seulement, Python 3.9+.

    python charger_modele.py /chemin/MODELE_AERO         # dit ce qui est chargé, et d'où
"""

from __future__ import annotations

import hashlib
import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

__all__ = ["ErreurChargement", "Modele", "charger_modele"]

ELEMENTAIRE, SURCOUCHE, DONNEES = "1_ELEMENTAIRE", "2_SURCOUCHE", "3_DONNEES"
#: Ce qui doit être là : (fichier sous PYTHON/, nom du module).
FICHIERS = (("modele_f2py.py", "modele_f2py"), (f"{ELEMENTAIRE}/modele_aero_elementaire.py", "modele_aero_elementaire"),
            (f"{SURCOUCHE}/modele_aero.py", "modele_aero"))


class ErreurChargement(ImportError):
    """Le dossier n'est pas un modèle, ou un de ses fichiers ne se charge pas."""


@dataclass(frozen=True)
class Modele:
    """Un modèle chargé : ses deux classes, son exception, et d'où il vient."""

    dossier: Path  # MODELE_AERO, chemin réel
    ModeleAero: Any
    ModeleAeroElementaire: Any
    ErreurModele: Any
    surcouche: ModuleType  # 2_SURCOUCHE/modele_aero.py
    elementaire: ModuleType  # 1_ELEMENTAIRE/modele_aero_elementaire.py
    empreinte: str  # de tous ses fichiers : deux chargements identiques ont la même

    @property
    def nom(self) -> str:
        return f"{self.ModeleAeroElementaire.NOM} {self.ModeleAeroElementaire.VERSION}"


_CHARGES: dict[Path, Modele] = {}
_VERROU = threading.RLock()


class _Chercheur(importlib.abc.MetaPathFinder):
    """Trouve les modules Python des dossiers du modèle, avant tous les autres.

    Compilés depuis la source, jamais depuis ``__pycache__`` : Python y reconnaît un fichier
    à sa date **à la seconde** et à sa taille, et rendrait l'ancien après une retouche rapide.
    """

    def __init__(self, dossiers: Sequence[Path]) -> None:
        self.dossiers = dossiers
        self.noms: list[str] = []

    def find_spec(self, nom: str, chemin: Any = None, cible: Any = None) -> Any:
        for dossier in self.dossiers if "." not in nom else ():
            fichier = dossier / f"{nom}.py"
            if fichier.is_file():
                self.noms.append(nom)
                return importlib.util.spec_from_file_location(nom, fichier, loader=_Source(nom, str(fichier)))
        return None


class _Source(importlib.machinery.SourceFileLoader):
    def get_code(self, nom: str) -> Any:
        fichier = self.get_filename(nom)
        return self.source_to_code(self.get_data(fichier), fichier)


@contextmanager
def _isoler(dossiers: Sequence[Path], suffixe: str) -> Iterator[None]:
    """Importe « comme si » le modèle était seul, puis range ses modules sous un nom à lui."""
    locaux = {f.stem for d in dossiers for f in d.glob("*.py")}
    chercheur, chemins = _Chercheur(dossiers), list(sys.path)
    deja = {n: sys.modules.pop(n) for n in locaux if n in sys.modules}
    sys.meta_path.insert(0, chercheur)
    try:
        yield
    finally:
        sys.meta_path.remove(chercheur)
        sys.path[:] = chemins
        for nom in dict.fromkeys(chercheur.noms):
            module = sys.modules.pop(nom, None)
            if module is not None:  # retrouvable par pickle et les messages d'erreur
                sys.modules[f"{nom}__{suffixe}"] = module
                for objet in vars(module).values():
                    if getattr(objet, "__module__", None) == nom and isinstance(objet, type):
                        objet.__module__ = f"{nom}__{suffixe}"
        sys.modules.update(deja)


def _racine(chemin: str | Path) -> Path:
    """Le dossier MODELE_AERO réel derrière ``chemin`` ; une erreur qui dit ce qui manque."""
    donne = Path(chemin).expanduser()
    if donne.is_symlink() and not donne.exists():
        raise ErreurChargement(f"{donne} : lien cassé, il pointe vers {os.readlink(donne)}")
    if not donne.is_dir():
        raise ErreurChargement(f"{donne} : {'pas un dossier' if donne.exists() else 'introuvable'}"
                               f"{'' if donne.is_absolute() else f' depuis {Path.cwd()}'} — donner le dossier du modèle, celui qui contient PYTHON/")
    reel = donne.resolve()
    python = reel / "PYTHON" if (reel / "PYTHON").is_dir() else reel
    manquants = [f for f, _ in FICHIERS if not (python / f).is_file()]
    if manquants:
        raise ErreurChargement(f"{donne} n'est pas un modèle : pas de {', '.join(manquants)} dans {python} "
                               "(donner le dossier qui contient PYTHON/)")
    return python.resolve()


def _empreinte(python: Path) -> str:
    """SHA-256 de tout ce dont le modèle dépend : ses .py, ses YAML de 3_DONNEES, ses modules compilés."""
    h = hashlib.sha256()
    fichiers = [f for d in (python, python / ELEMENTAIRE, python / SURCOUCHE) for f in d.glob("*.py")]
    fichiers += [*python.glob("*.so"), *(f for f in (python / DONNEES).rglob("*") if f.is_file())]
    for f in sorted(fichiers):
        h.update(str(f.relative_to(python)).encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def charger_modele(dossier: str | Path | None = None, *, recharger: bool = False) -> Modele:
    """Le modèle de ``dossier`` : le chemin de MODELE_AERO, réel ou lien (défaut : celui de ce script).

    ``recharger=True`` : recharger même si rien n'a changé (un état Fortran neuf, par exemple).
    """
    if dossier is None:
        dossier = Path(__file__).resolve().parents[1]
    with _VERROU:
        python = _racine(dossier)
        empreinte = _empreinte(python)
        deja = _CHARGES.get(python)
        if deja is not None and deja.empreinte == empreinte and not recharger:
            return deja
        rang = sum(n.startswith(f"modele_aero__{hashlib.sha256(str(python).encode()).hexdigest()[:8]}") for n in sys.modules)
        suffixe = f"{hashlib.sha256(str(python).encode()).hexdigest()[:8]}_{rang}"
        with _isoler((python / SURCOUCHE, python / ELEMENTAIRE, python), suffixe):
            modules = {}
            for fichier, nom in FICHIERS:
                try:
                    modules[nom] = importlib.import_module(nom)
                except Exception as erreur:
                    raise ErreurChargement(f"{python / fichier} ne se charge pas : {type(erreur).__name__} : {erreur}") from erreur
        base, elementaire, surcouche = (modules[nom] for _, nom in FICHIERS)
        if not hasattr(base, "_BIBLIOTHEQUES"):  # version qui reconnaît le module compilé à son seul nom
            raise ErreurChargement(f"{python / FICHIERS[0][0]} est trop ancien : avec deux modèles, il rendrait le module "
                                   "compilé du premier pour le second — le remplacer par la version courante")
        absentes = [c for m, c in ((surcouche, "ModeleAero"), (elementaire, "ModeleAeroElementaire")) if not hasattr(m, c)]
        if absentes:
            raise ErreurChargement(f"{python} : pas de classe {', '.join(absentes)}")
        _CHARGES[python] = Modele(python.parent if python.name == "PYTHON" else python, surcouche.ModeleAero,
                                  elementaire.ModeleAeroElementaire, base.ErreurModele, surcouche, elementaire, empreinte)
        return _CHARGES[python]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        m = charger_modele(*args[:1])
        modele = m.ModeleAero(verbose=False)
    except (ImportError, RuntimeError) as erreur:
        print(f"erreur : {erreur}", file=sys.stderr)
        return 1
    print(f"{m.nom}\n  dossier   {m.dossier}\n  module    {modele.elementaire.bibliotheque.__file__}\n  empreinte {m.empreinte[:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
