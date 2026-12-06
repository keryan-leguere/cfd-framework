"""cfd-trajcast : d'une simulation de vol de fusée à une vidéo de présentation.

Conventions internes (``00_DOC/01_REPERES.md``) : ENU local en mètres, corps FRD,
quaternion de Hamilton ``(w, x, y, z)`` corps → ENU.

Les exports sont **paresseux** (PEP 562). Importer ``cfd_trajcast.data.trajectoire`` ne charge
ni le rendu (pyvista, vtk) ni l'encodage (imageio-ffmpeg), qui relèvent de l'extra
``[rendu]``. Le module qui définit ``Film``, ``VueEnsemble``, etc. n'est importé qu'au premier
accès à ce nom.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

__version__ = "0.1.0"

# nom exporté -> module qui le définit
_EXPORTS: dict[str, str] = {
    "Configuration": "cfd_trajcast.data.configuration",
    "ErreurConfiguration": "cfd_trajcast.data.configuration",
    "charger_configuration": "cfd_trajcast.data.configuration",
    "Constat": "cfd_trajcast.data.constats",
    "DeclarationMaquette": "cfd_trajcast.data.maquette",
    "ErreurMaquette": "cfd_trajcast.data.maquette",
    "Maquette": "cfd_trajcast.data.maquette",
    "DeclarationAttitude": "cfd_trajcast.data.trajectoire",
    "DeclarationTrajectoire": "cfd_trajcast.data.trajectoire",
    "ErreurAttitude": "cfd_trajcast.data.trajectoire",
    "ErreurTrajectoire": "cfd_trajcast.data.trajectoire",
    "Evenement": "cfd_trajcast.data.trajectoire",
    "Trajectoire": "cfd_trajcast.data.trajectoire",
    "verifier": "cfd_trajcast.data.validation",
    "Film": "cfd_trajcast.engine.pipeline",
    "ResultatRendu": "cfd_trajcast.engine.pipeline",
    "VueEnsemble": "cfd_trajcast.engine.ensemble",
    "Schema": "cfd_trajcast.engine.schema_ensemble",
    "VueVent": "cfd_trajcast.engine.vue_vent",
}

# Liste littérale (ruff, mypy et les éditeurs ne lisent que celle-là) ; la cohérence avec
# _EXPORTS est vérifiée par tests/test_architecture.py.
__all__ = [
    "Configuration",
    "Constat",
    "DeclarationAttitude",
    "DeclarationMaquette",
    "DeclarationTrajectoire",
    "ErreurAttitude",
    "ErreurConfiguration",
    "ErreurMaquette",
    "ErreurTrajectoire",
    "Evenement",
    "Film",
    "Maquette",
    "ResultatRendu",
    "Schema",
    "Trajectoire",
    "VueEnsemble",
    "VueVent",
    "__version__",
    "charger_configuration",
    "verifier",
]


def __getattr__(nom: str) -> Any:
    module = _EXPORTS.get(nom)
    if module is None:
        raise AttributeError(f"module 'cfd_trajcast' has no attribute {nom!r}")
    valeur = getattr(importlib.import_module(module), nom)
    globals()[nom] = valeur  # en cache : __getattr__ n'est plus appelé pour ce nom
    return valeur


def __dir__() -> list[str]:
    return __all__


if TYPE_CHECKING:  # mypy et éditeurs : les mêmes noms, importés statiquement
    from cfd_trajcast.data.configuration import (
        Configuration,
        ErreurConfiguration,
        charger_configuration,
    )
    from cfd_trajcast.data.constats import Constat
    from cfd_trajcast.data.maquette import DeclarationMaquette, ErreurMaquette, Maquette
    from cfd_trajcast.data.trajectoire import (
        DeclarationAttitude,
        DeclarationTrajectoire,
        ErreurAttitude,
        ErreurTrajectoire,
        Evenement,
        Trajectoire,
    )
    from cfd_trajcast.data.validation import verifier
    from cfd_trajcast.engine.ensemble import VueEnsemble
    from cfd_trajcast.engine.pipeline import Film, ResultatRendu
    from cfd_trajcast.engine.schema_ensemble import Schema
    from cfd_trajcast.engine.vue_vent import VueVent
