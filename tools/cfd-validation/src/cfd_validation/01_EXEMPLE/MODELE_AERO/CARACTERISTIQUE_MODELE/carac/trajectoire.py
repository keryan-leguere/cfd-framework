"""Le type de trajectoire : quels efforts le simulateur consomme, donc quelles figures ont un sens.

Les types sont ceux de **cfd-doe** (classification de Freeman, ``cfd_doe/data/trajectoires.py``),
recopiés ici pour que ce dossier marche sans lui. ``vehicule.yaml`` :

    trajectoire: 5DOF                                # un nom de la table, sans souci de casse
    trajectoire: {efforts: [A, N, m]}                # ou les efforts consommés, à la main

Un effort consommé rend **active** la variable qui le pilote : N → α, Y → β, m → δm, n → δn,
l → δl. Deux conséquences ici :

- les figures d'une variable inactive ou d'un coefficient non consommé ne sont pas faites ;
- l'équilibrage annule **exactement les moments consommés**, chacun par sa gouverne
  (``axes_equilibre``) : Cl par δl, Cm par δm, Cn par δn.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

EFFORTS = {"A": "CA", "N": "CN", "Y": "CY", "m": "Cm", "n": "Cn", "l": "Cl"}
#: Variable (nom court) → effort qu'elle pilote.
PILOTES = {"alpha": "N", "beta": "Y", "dm": "m", "dn": "n", "dl": "l"}
#: Coefficient → efforts sans lesquels il ne sert à rien. Absent d'ici (déclaré en plus) : toujours montré.
DEMANDE = {
    **{c: (e,) for e, c in EFFORTS.items()}, "CA0": ("A",),
    "Clp": ("l",), "CYr": ("Y", "n"), "Cmq": ("m",), "CNq": ("N", "m"), "Cnr": ("n",), "Cmap": ("m",), "Cnbp": ("n",),
    "Cz": ("N",), "Cx": ("N",), "Cy_aero": ("Y",), "finesse": ("N",), "x_cp": ("N", "m"), "mdx_cp": ("N", "m"),
    **dict.fromkeys(("marge_locale", "x_foyer_local", "marge_eq", "x_foyer_eq"), ("N", "m")), "dCm_dm": ("m",),
    "CNa": ("N",), "Cma": ("m",), "x_foyer": ("N", "m"), "marge": ("N", "m"), "Cmdm": ("m",), "CNdm": ("N", "m"),
    "CYb": ("Y",), "Cnb": ("n",), "marge_route": ("Y", "n"), "x_foyer_route": ("Y", "n"), "Clb": ("Y", "l"),
    "Cndn": ("n",), "Cldl": ("l",),
}


class ErreurTrajectoire(ValueError):
    """Type inconnu, ou efforts mal écrits."""


@dataclass(frozen=True)
class Trajectoire:
    nom: str
    description: str
    efforts: tuple[str, ...]

    def active(self, variable: str) -> bool:
        """``alpha``, ``beta``, ``dm``, ``dn``, ``dl`` : la variable pilote-t-elle un effort consommé ?"""
        return PILOTES[variable] in self.efforts

    def montre(self, grandeur: str) -> bool:
        return all(e in self.efforts for e in DEMANDE.get(grandeur, ()))

    def garder(self, y: Mapping[str, Any]) -> dict[str, Any]:
        """Les grandeurs de ``y`` que ce type consomme."""
        return {k: v for k, v in y.items() if self.montre(k)}

    @property
    def tangage(self) -> bool:
        """Force normale et moment de tangage : équilibre, manœuvrabilité, oscillation d'incidence."""
        return {"N", "m"} <= set(self.efforts)

    @property
    def lacet(self) -> bool:
        return {"Y", "n"} <= set(self.efforts)

    @property
    def axes_equilibre(self) -> tuple[tuple[str, str], ...]:
        """``((moment, gouverne), …)`` : les moments à annuler, chacun par sa gouverne."""
        return tuple((EFFORTS[PILOTES[g]], g) for g in ("dl", "dm", "dn") if self.active(g))

    @property
    def coefficients(self) -> str:
        return ", ".join(EFFORTS[e] for e in self.efforts)


def _t(nom: str, description: str, efforts: str) -> Trajectoire:
    return Trajectoire(nom, description, tuple(efforts.split()))


TRAJECTOIRES = {t.nom: t for t in (
    _t("1DOF", "force axiale seule", "A"),
    _t("2DOF", "forces normale et axiale", "A N"),
    _t("3DOF_MASSE_PONCTUELLE", "masse ponctuelle : forces normale, axiale, latérale", "A N Y"),
    _t("3DOF_TANGAGE", "plan de tangage : forces normale et axiale, moment de tangage", "A N m"),
    _t("4DOF", "forces normale et axiale, moments de tangage et de roulis", "A N m l"),
    _t("5DOF", "forces normale, axiale, latérale, moments de tangage et de lacet", "A N Y m n"),
    _t("6DOF", "trois forces, trois moments", "A N Y m n l"),
)}
DEFAUT = TRAJECTOIRES["6DOF"]


def lire_trajectoire(spec: Any) -> Trajectoire:
    """La section ``trajectoire`` de vehicule.yaml ; ``None`` : 6DOF, tout est montré."""
    if spec is None:
        return DEFAUT
    if isinstance(spec, str):
        for nom, t in TRAJECTOIRES.items():
            if nom == spec.strip().upper():
                return t
        raise ErreurTrajectoire(f"trajectoire « {spec} » inconnue ; types : {', '.join(TRAJECTOIRES)} — ou {{efforts: [A, N, m]}}")
    if not isinstance(spec, Mapping) or set(spec) - {"nom", "efforts", "description"}:
        raise ErreurTrajectoire(f"trajectoire : un type ({', '.join(TRAJECTOIRES)}) ou {{nom, efforts, description}}, lu {spec!r}")
    if "efforts" not in spec:
        return lire_trajectoire(spec.get("nom"))
    efforts = spec["efforts"]
    if not isinstance(efforts, (list, tuple)) or not efforts or any(str(e) not in EFFORTS for e in efforts):
        raise ErreurTrajectoire(f"trajectoire.efforts : une liste prise dans {', '.join(EFFORTS)} (A axiale, N normale, "
                                f"Y latérale, m tangage, n lacet, l roulis), lu {efforts!r}")
    return Trajectoire(str(spec.get("nom") or "sur mesure"), str(spec.get("description") or "définie dans vehicule.yaml"),
                       tuple(e for e in EFFORTS if e in {str(x) for x in efforts}))
