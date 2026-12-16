"""Faire taire le modèle : ce qu'il écrit à l'écran va dans un journal, quel que soit son langage.

``contextlib.redirect_stdout`` remplace ``sys.stdout`` : il n'attrape que les ``print`` de Python. Un
Fortran, un C ou un exécutable lancé par le modèle écrivent sur les **descripteurs** 1 et 2 du système.
``Silence`` les redirige pendant l'appel, vide les tampons (C et Fortran compris) avant de les rendre,
et garde le texte dans ``SORTIE/MODELE.log`` : si le modèle échoue, ou arrête le programme (``STOP``),
ce qu'il avait à dire n'est pas perdu.

Demandé par ``modele.verbose: non`` dans vehicule.yaml, ou par ``--silencieux``.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TextIO

#: Au-delà de cette taille (octets), le journal est vidé avant l'appel suivant.
TAILLE_MAX = 5_000_000
JOURNAL = "MODELE.log"


def _vider_tampons() -> None:
    """Pousse vers les descripteurs ce que Python, le C et le Fortran gardent en mémoire."""
    for flux in (sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            flux.flush()
    with contextlib.suppress(Exception):
        ctypes.CDLL(None).fflush(None)
    with contextlib.suppress(Exception):  # chaque libgfortran chargée a ses propres tampons
        cartes = Path("/proc/self/maps").read_text(encoding="utf-8", errors="replace")
        for chemin in {m.split(None, 5)[5] for m in cartes.splitlines() if "libgfortran" in m}:
            ctypes.CDLL(chemin)._gfortran_flush_i4(None)


class Silence:
    """``with silence():`` autour d'un appel du modèle. Inactif (``actif=False``), il ne fait rien."""

    def __init__(self, journal: Path | None = None, *, actif: bool = True) -> None:
        self.actif = actif
        self.journal = journal
        self._verrou = threading.RLock()
        self._dedans = False
        if actif:
            # lu par libgfortran à son chargement : les « write(*,*) » partent aussitôt
            os.environ.setdefault("GFORTRAN_UNBUFFERED_PRECONNECTED", "y")

    def __call__(self) -> Any:
        return self._taire() if self.actif else contextlib.nullcontext()

    @contextlib.contextmanager
    def _taire(self) -> Iterator[None]:
        with self._verrou:
            if self._dedans:  # un appel dans un autre : déjà muet
                yield
                return
            chemin = self.journal if self.journal is not None else Path(os.devnull)
            with contextlib.suppress(OSError):
                chemin.parent.mkdir(parents=True, exist_ok=True)
            try:
                trop = chemin.is_file() and chemin.stat().st_size > TAILLE_MAX
                cible = open(chemin, "w" if trop else "a", encoding="utf-8", errors="replace")  # noqa: SIM115
            except OSError:  # dossier interdit en écriture : tant pis pour le journal
                cible = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
            _vider_tampons()
            gardes = {}
            for fd in (1, 2):
                with contextlib.suppress(OSError):  # pas de sortie du tout (service, pythonw)
                    gardes[fd] = os.dup(fd)
            self._dedans = True
            try:
                for fd in gardes:
                    os.dup2(cible.fileno(), fd)
                with contextlib.redirect_stdout(cible), contextlib.redirect_stderr(cible):
                    yield
            finally:
                cible.flush()
                _vider_tampons()
                for fd, copie in gardes.items():
                    os.dup2(copie, fd)
                    os.close(copie)
                cible.close()
                self._dedans = False

    def fin(self, lignes: int = 12) -> str:
        """Les dernières lignes que le modèle a écrites ; vide s'il n'a rien dit."""
        if not self.actif or self.journal is None or not self.journal.is_file():
            return ""
        return "\n".join(self.journal.read_text(encoding="utf-8", errors="replace").splitlines()[-lignes:])


#: Le modèle parle comme il veut.
BAVARD = Silence(actif=False)


def ecran() -> TextIO:
    """L'écran, à part des descripteurs 1 et 2 : l'avancement continue pendant que le modèle est muet."""
    try:
        if sys.stdout.fileno() == 1:
            return os.fdopen(os.dup(1), "w", encoding=sys.stdout.encoding or "utf-8", errors="replace", buffering=1)
    except (OSError, ValueError, AttributeError):  # sortie remplacée (notebook, tests) : déjà à part
        pass
    return sys.stdout
