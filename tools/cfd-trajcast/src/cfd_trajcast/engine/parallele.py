"""Combien de processus pour fabriquer les images d'une vidéo, et comment découper le travail.

Convention de ``processus`` (celle de joblib, partagée par toutes les vidéos — rendu 3D,
vue d'ensemble animée, vent animé — et par l'option ``-j`` de la ligne de commande) :

* ``-2`` (défaut, ``None`` aussi) : **tous les cœurs sauf un**, pour que la machine reste
  utilisable pendant le rendu ;
* ``-1`` : tous les cœurs, ``-k`` : tous sauf ``k − 1`` ;
* ``0`` : réglage prudent (:func:`processus_auto` : cœurs moins deux, au plus
  :data:`PROCESSUS_MAX`) ;
* ``n ≥ 1`` : exactement ``n`` (``1`` : en série, dans le processus appelant).

Deux bornes s'appliquent toujours : pas plus de processus que de tronçons d'au moins
:data:`TRONCON_MIN` images (préparer une scène coûte plus que de rendre quelques images),
et, sauf nombre explicite, pas plus que la mémoire disponible n'en tient.
"""

from __future__ import annotations

import math
import os
import pickle
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
from pathlib import Path
from typing import Any

__all__ = ["MEMOIRE_FIXE", "MEMOIRE_PAR_PIXEL", "PROCESSUS_DEFAUT", "PROCESSUS_MAX", "TRONCON_MIN",
           "decouper", "memoire_disponible", "par_troncons", "principal_masque", "processus_auto",
           "resoudre_processus"]

#: Valeur par défaut de ``processus`` : tous les cœurs sauf un.
PROCESSUS_DEFAUT = -2
#: Images par tronçon au minimum : en deçà, préparer une scène coûte plus que la rendre.
TRONCON_MIN = 30
#: Plafond du réglage prudent (``processus=0``) : mesuré au J5 sur 8 cœurs et GPU intégré,
#: 6 processus valent 4 et 8 font moins bien.
PROCESSUS_MAX = 6

#: Mémoire d'un processus de rendu : une part fixe (VTK, scène, textures) et une part par pixel
#: d'image (tampons suréchantillonnés, composition en flottants, encodeur). Mesuré au J6 : un
#: processus 4K dépasse 1,5 Go ; sur un GPU intégré, ses tampons sont aussi en mémoire centrale.
MEMOIRE_FIXE = 500e6
MEMOIRE_PAR_PIXEL = 160.0


def memoire_disponible() -> float | None:
    """Mémoire disponible (octets, ``MemAvailable`` de Linux), ``None`` si illisible."""
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for ligne in f:
                if ligne.startswith("MemAvailable:"):
                    return float(ligne.split()[1]) * 1024
    except OSError:
        pass
    return None


def _borne_memoire(taille: tuple[int, int], memoire: float | None) -> int | None:
    """Processus que 80 % de la mémoire disponible tient, ``None`` si elle est illisible."""
    memoire = memoire_disponible() if memoire is None else memoire
    if memoire is None:
        return None
    par_processus = MEMOIRE_FIXE + MEMOIRE_PAR_PIXEL * taille[0] * taille[1]
    return int(0.8 * memoire // par_processus)


def processus_auto(n_images: int, taille: tuple[int, int] = (1920, 1080),
                   memoire: float | None = None) -> int:
    """Réglage prudent (``processus=0``) : les cœurs moins deux (pilote GPU, recollage), au plus
    :data:`PROCESSUS_MAX`, au moins :data:`TRONCON_MIN` images chacun, et **ce que la mémoire
    permet** (80 % de la mémoire disponible ; un processus 4K coûte environ 1,8 Go)."""
    coeurs = os.cpu_count() or 1
    n = min(coeurs - 2, PROCESSUS_MAX, n_images // TRONCON_MIN)
    borne = _borne_memoire(taille, memoire)
    if borne is not None:
        n = min(n, borne)
    return max(1, n)


def resoudre_processus(processus: int | None, n_images: int, taille: tuple[int, int] = (1920, 1080),
                       memoire: float | None = None) -> int:
    """Le nombre de processus à lancer pour ``n_images`` images de ``taille`` pixels.

    ``processus`` suit la convention du module (``None`` = ``-2`` = tous les cœurs sauf un).
    """
    demande = PROCESSUS_DEFAUT if processus is None else int(processus)
    if demande == 0:
        return processus_auto(n_images, taille, memoire)
    coeurs = os.cpu_count() or 1
    if demande > 0:
        n = demande
    else:
        n = coeurs + 1 + demande
        borne = _borne_memoire(taille, memoire)
        if borne is not None:
            n = min(n, borne)
    # Pas plus de processus que de tronçons : chacun en aura au moins un.
    n = min(n, len(decouper(n_images, max(1, n))))
    return max(1, n)


def decouper(n: int, processus: int) -> list[tuple[int, int]]:
    """Tronçons consécutifs ``[a ; b[`` : ~4 par processus (équilibrage), jamais moins de
    :data:`TRONCON_MIN` images."""
    taille = max(TRONCON_MIN, math.ceil(n / (4 * processus)))
    return [(a, min(a + taille, n)) for a in range(0, n, taille)]


@contextmanager
def principal_masque(*envois: Any) -> Iterator[None]:
    """Le script de l'utilisateur n'est pas réexécuté par les processus « spawn ».

    Un processus « spawn » réimporte le module principal de l'appelant (``__main__``) pour
    y retrouver ce qu'on lui envoie. Un script sans ``if __name__ == "__main__":`` qui
    appelle ``Film.rendre`` relance alors le rendu dans chaque processus : multiprocessing
    refuse, et l'appelant attend sans fin. Or ce qu'on envoie (fonctions et objets de
    cfd_trajcast) n'a pas besoin de ``__main__`` : on le masque tant que le pool vit
    (``__spec__`` et ``__file__``, ce que lit ``multiprocessing.spawn``), puis on le rend.

    Si un des ``envois`` fait référence à ``__main__`` (un rappel défini dans le script),
    rien n'est masqué : les processus en ont besoin, et le script doit alors avoir sa garde.
    """
    principal = sys.modules.get("__main__")
    if principal is None or any(b"__main__" in pickle.dumps(e) for e in envois):
        yield
        return
    absent = object()
    spec, fichier = principal.__dict__.get("__spec__", absent), principal.__dict__.get("__file__", absent)
    principal.__spec__ = None
    if fichier is not absent:
        del principal.__file__
    try:
        yield
    finally:
        if spec is absent:
            principal.__dict__.pop("__spec__", None)
        else:
            principal.__spec__ = spec
        if fichier is not absent:
            principal.__file__ = fichier


def par_troncons(fabriquer: Callable[..., Any], chemin: str | Path, instants: Sequence[float], *,
                 processus: int | None, taille: tuple[int, int],
                 progression: Callable[[int, int], None] | None = None,
                 **arguments: Any) -> tuple[int, int] | None:
    """Fabrique une vidéo **par tronçons en parallèle**, puis les recolle sans réencoder.

    ``fabriquer(chemin_troncon, instants_troncon, processus=1, tenir_fin=…, **arguments)`` —
    une fonction de module, pour passer aux processus — écrit le MP4 d'un tronçon ; seul le
    dernier garde la pause finale (``tenir_fin=True``). Chaque image ne doit dépendre que de
    son instant : c'est ce qui rend le résultat identique à celui d'un seul processus.

    Renvoie ``(processus, tronçons)`` ; ``None`` si un seul processus convient : à
    l'appelant de faire la vidéo lui-même, en série.
    """
    from cfd_trajcast.engine.encodage import concatener

    n = len(instants)
    nproc = resoudre_processus(processus, n, taille)
    troncons = decouper(n, nproc)
    if nproc < 2 or len(troncons) < 2:
        return None
    import multiprocessing

    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    dossier = Path(tempfile.mkdtemp(prefix=f".{chemin.stem}_troncons_", dir=chemin.parent))
    fichiers = [dossier / f"{i:04d}.mp4" for i in range(len(troncons))]
    instants = list(instants)
    # « spawn » : rien de l'état du processus appelant (Qt de l'interface, contexte OpenGL).
    contexte = multiprocessing.get_context("spawn")
    try:
        with principal_masque(fabriquer, arguments), \
                ProcessPoolExecutor(max_workers=nproc, mp_context=contexte) as pool:
            futurs = {
                pool.submit(fabriquer, str(f), instants[a:b], processus=1, tenir_fin=i == len(troncons) - 1,
                            **arguments): b - a
                for i, ((a, b), f) in enumerate(zip(troncons, fichiers))
            }
            faites = 0
            for futur in as_completed(futurs):
                futur.result()
                faites += futurs[futur]
                if progression is not None:
                    progression(faites, n)
        concatener(fichiers, chemin)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
    return nproc, len(troncons)
