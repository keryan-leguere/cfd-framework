"""Le lot de trajectoires vu par cfd-doe : des tableaux plats, un par grandeur.

C'est le **seul** module de cfd-doe qui importe ``cfd_trajcast`` (règle vérifiée par
``tests/test_architecture.py``) : la lecture des CSV, les unités, les événements et les
contrôles sont faits là-bas (``cfd_trajcast.data.lot``), une fois pour toutes. Ici on ne
garde que ce dont le domaine a besoin, dans un objet sans dépendance (:class:`LotVol`),
qu'on peut aussi construire à la main (tests, autre source de trajectoires).

cfd-trajcast n'est pas sur PyPI : ``pip install tools/cfd-trajcast`` (son noyau suffit,
sans l'extra ``[rendu]``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cfd_doe.data.etude import ErreurEtude

__all__ = ["ErreurLot", "LotVol", "charger_lot"]

Reels = NDArray[np.float64]


class ErreurLot(ErreurEtude):
    """Lot illisible, ou cfd-trajcast absent."""


@dataclass(frozen=True, eq=False)
class LotVol:
    """Instants de tous les tirs, à plat.

    ``valeurs`` : au moins ``mach``, ``alpha``, ``beta``, ``alphat``, ``phia`` (degrés),
    ``dt`` (s) et ``qbar`` (Pa) ; les braquages ``DL``/``DM``/``DN``, l'altitude et les
    colonnes libres s'il y en a. ``tir`` et ``phase`` indexent ``noms_tirs`` et ``noms_phases``.
    """

    valeurs: Mapping[str, Reels]
    tir: NDArray[np.int64]
    noms_tirs: tuple[str, ...]
    phase: NDArray[np.int64] | None = None
    noms_phases: tuple[str, ...] = ("vol",)
    roles_autres: Mapping[str, str] = field(default_factory=dict)
    remarques: tuple[str, ...] = ()
    source: str = ""
    #: Scénario (fichier d'origine) de chaque tir ; vide : un seul scénario.
    scenarios: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        manquantes = [
            n for n in ("mach", "alpha", "beta", "alphat", "dt", "qbar") if n not in self.valeurs
        ]
        if manquantes:
            raise ErreurLot(f"lot : grandeur(s) absente(s) : {', '.join(manquantes)}")
        n = len(self.tir)
        if any(len(v) != n for v in self.valeurs.values()):
            raise ErreurLot("lot : toutes les grandeurs doivent avoir un instant par ligne du tir")

    def __getitem__(self, nom: str) -> Reels:
        try:
            return self.valeurs[nom]
        except KeyError:
            raise ErreurLot(
                f"grandeur « {nom} » absente du lot ; présentes : {', '.join(self.valeurs)}"
            ) from None

    @property
    def n_tirs(self) -> int:
        return len(self.noms_tirs)

    @property
    def n_instants(self) -> int:
        return len(self.tir)

    @property
    def noms_scenarios(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(self.scenarios))

    def tirs_du_scenario(self, nom: str) -> NDArray[np.int64]:
        """Indices des tirs d'un scénario."""
        return np.asarray([i for i, s in enumerate(self.scenarios) if s == nom], dtype=np.int64)

    def sous_lot(self, tirs: Sequence[int] | NDArray[np.int64]) -> LotVol:
        """Le lot restreint aux tirs d'indices donnés (renumérotés)."""
        index = np.asarray(tirs, dtype=np.int64)
        garde = np.isin(self.tir, index)
        renum = np.full(self.n_tirs, -1, dtype=np.int64)
        renum[index] = np.arange(len(index))
        return LotVol(
            valeurs={k: v[garde] for k, v in self.valeurs.items()},
            tir=renum[self.tir[garde]],
            noms_tirs=tuple(self.noms_tirs[i] for i in index),
            phase=None if self.phase is None else self.phase[garde],
            noms_phases=self.noms_phases,
            roles_autres=self.roles_autres,
            remarques=self.remarques,
            source=self.source,
            scenarios=tuple(self.scenarios[i] for i in index) if self.scenarios else (),
        )


def _depuis_trajcast(lot: Any) -> LotVol:
    remarques = tuple(f"{c.niveau} : {c.message}" for c in lot.constats if c.niveau != "info")
    return LotVol(
        valeurs={k: np.asarray(v, dtype=float) for k, v in lot.valeurs.items()},
        tir=np.asarray(lot.tir, dtype=np.int64),
        noms_tirs=tuple(lot.noms_tirs),
        phase=np.asarray(lot.phase, dtype=np.int64),
        noms_phases=tuple(lot.noms_phases),
        roles_autres=dict(lot.roles_autres),
        remarques=remarques,
        source=", ".join(sorted({str(p.parent) for p in lot.fichiers})),
        scenarios=tuple(getattr(lot, "scenarios", ()) or ()),
    )


def charger_lot(declaration: str | Path | Mapping[str, Any], base: Path | None = None) -> LotVol:
    """Lit un lot par cfd-trajcast : chemin d'un YAML (section ``lot:``) ou section en ligne.

    ``base`` : dossier de référence des chemins d'une section en ligne.
    """
    try:
        from cfd_trajcast.data.constats import a_des_erreurs  # type: ignore[import-untyped,unused-ignore]
        from cfd_trajcast.data.lot import (  # type: ignore[import-untyped,unused-ignore]
            DeclarationLot,
            Lot,
        )
        from cfd_trajcast.data.lot import (
            ErreurLot as ErreurTrajcast,
        )
    except ImportError as exc:
        raise ErreurLot(
            "la lecture d'un lot de trajectoires demande cfd-trajcast "
            "(pip install tools/cfd-trajcast ; le noyau suffit, sans [rendu])"
        ) from exc
    try:
        if isinstance(declaration, Mapping):
            lot = Lot.depuis_declaration(
                DeclarationLot.depuis_dict(declaration, base or Path.cwd())
            )
        else:
            lot = Lot.depuis_yaml(declaration)
    except ErreurTrajcast as exc:
        raise ErreurLot(f"lot : {exc}") from None
    if a_des_erreurs(lot.constats):
        erreurs = [c.message for c in lot.constats if c.niveau == "erreur"]
        raise ErreurLot(
            "lot : contrôles en erreur (cfd-trajcast lot pour le détail) : " + " ; ".join(erreurs)
        )
    return _depuis_trajcast(lot)
