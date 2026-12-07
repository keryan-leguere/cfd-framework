"""La cascade : du pavé global au plan de calculs, étape par étape, en nombre de calculs.

Le tableau qu'un rapport reprend pour justifier un DOE : on part du factoriel complet qu'on
lancerait sans rien savoir, et chaque ligne retire une part du domaine en disant **pourquoi**
(hypothèse) :

1. pavé global — chaque variable sur toute sa plage, au pas de la table, sans symétrie ;
2. symétries de l'engin (partie 1) — un calcul vaut pour toutes ses images ;
3. domaine de vol — seules les cellules de la grille où passe le lot (partie 3) ;
4. marge — les cellules voisines, pour couvrir un tir qu'on n'a pas vu ;
5. masque — les sommets repliés par les symétries : le factoriel « tout calculer » ;
6. niveau fin — le cœur du domaine (une part de l'impulsion), pour la haute fidélité ;

puis, sur le masque, chaque **méthode de remplissage** (partie 2) avec ses rôles (calcul,
contrôle, test) et la précision de table qu'elle promet.

Tout est relu dans les sorties de ``cfd-doe vol`` (``comparaison.csv``, ``cout.csv``) et de
``cfd-doe remplir`` (``plans.csv``) : rien n'est recalculé, donc la cascade suit toujours les
fichiers qu'elle cite. Les descriptions de comparaison (pavés par bande, HDR) qui ne sont pas
des étapes de la chaîne sont rendues à part, comme **variantes**.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["Cascade", "Etape", "cascade_depuis_dossiers", "construire_cascade"]

#: Groupes de lignes : étapes de la chaîne, méthodes de remplissage, variantes (comparaison).
DOMAINE, REMPLISSAGE, VARIANTE = "domaine", "remplissage", "variante"


@dataclass(frozen=True)
class Etape:
    """Une ligne de la cascade."""

    numero: str
    etape: str
    hypothese: str
    calculs: int
    groupe: str = DOMAINE
    #: Répartition par rôle (plans de remplissage) ; ``None`` : sans objet.
    calcul: int | None = None
    controle: int | None = None
    test: int | None = None
    #: Basse / haute fidélité (plan multi-fidélité).
    basse_fidelite: int | None = None
    haute_fidelite: int | None = None
    precision: str = ""
    #: Coût en équivalents configuration complète (maillages en demi ou en secteur).
    equivalents: float | None = None
    retenu: bool = False
    note: str = ""


@dataclass(frozen=True)
class Cascade:
    """Les étapes d'un cas, et ce qui sert de référence aux rapports."""

    nom: str
    etapes: tuple[Etape, ...]
    description: str = ""
    sources: tuple[Path, ...] = field(default_factory=tuple)

    @property
    def chaine(self) -> tuple[Etape, ...]:
        """Les étapes de domaine, dans l'ordre."""
        return tuple(e for e in self.etapes if e.groupe == DOMAINE)

    @property
    def remplissages(self) -> tuple[Etape, ...]:
        """Les méthodes de remplissage."""
        return tuple(e for e in self.etapes if e.groupe == REMPLISSAGE)

    @property
    def variantes(self) -> tuple[Etape, ...]:
        """Les descriptions de comparaison, hors de la chaîne."""
        return tuple(e for e in self.etapes if e.groupe == VARIANTE)

    @property
    def pave(self) -> int:
        """Le pavé global : la référence de toutes les parts."""
        return self.chaine[0].calculs if self.chaine else 0

    @property
    def masque(self) -> Etape | None:
        """L'étape « masque » : la référence des méthodes de remplissage."""
        return next((e for e in self.chaine if e.etape.startswith("Masque")), None)

    def precedente(self, etape: Etape) -> Etape | None:
        """L'étape dont celle-ci part : la précédente de la chaîne, ou le masque."""
        if etape.groupe == REMPLISSAGE:
            return self.masque
        if etape.groupe == VARIANTE:
            return self.chaine[0] if self.chaine else None
        chaine = self.chaine
        i = chaine.index(etape)
        return chaine[i - 1] if i > 0 else None


def _entier(x: str | None) -> int | None:
    return int(float(x)) if x not in (None, "") else None


def _ligne(table: Sequence[Mapping[str, str]], debut: str) -> Mapping[str, str] | None:
    return next((t for t in table if t["methode"].startswith(debut)), None)


def construire_cascade(
    nom: str,
    comparaison: Sequence[Mapping[str, str]],
    cout: Sequence[Mapping[str, str]] = (),
    plans: Sequence[Mapping[str, str]] = (),
    *,
    description: str = "",
    sources: Sequence[Path] = (),
) -> Cascade:
    """La cascade d'un cas, à partir des tables lues (une ``dict`` par ligne de CSV)."""
    etapes: list[Etape] = []
    equivalents = {c["niveau"]: float(c["equivalents"]) for c in cout if c.get("equivalents")}

    def ajouter(numero: str, debut: str, etape: str, hypothese: str, **kw: object) -> None:
        ligne = _ligne(comparaison, debut)
        if ligne is not None:
            note = ligne.get("note", "")
            etapes.append(
                Etape(numero, etape, hypothese, int(float(ligne["noeuds"])), note=note, **kw)  # type: ignore[arg-type]
            )

    if _ligne(comparaison, "pavé cartésien") is not None:
        ajouter(
            "1",
            "pavé cartésien",
            "Pavé global, factoriel complet",
            "Chaque variable (α, β, δm, δn, δl) sur toute sa plage, au pas de la table, croisée "
            "avec chaque Mach et chaque niveau des paramètres. Aucune hypothèse.",
            precision="exacte",
        )
    else:
        ajouter(
            "1",
            "pavé global",
            "Pavé global, factoriel complet",
            "La grille complète de la table, croisée avec chaque Mach et chaque paramètre.",
            precision="exacte",
        )
    ajouter(
        "2",
        "sous-domaines",
        "Symétries de l'engin (partie 1)",
        "Un calcul vaut pour toutes ses images par les symétries de la géométrie : on ne "
        "calcule que les sous-domaines (les coefficients des images se déduisent par "
        "changement de signe).",
        precision="exacte",
    )
    ajouter(
        "3",
        "cellules visitées",
        "Domaine de vol (partie 3)",
        "Seuls les sommets des cellules de la grille où passe au moins un instant du lot : "
        "tout point de vol du lot s'interpole sans extrapoler.",
        precision="exacte",
    )
    ajouter(
        "4",
        "cellules visitées + marge",
        "Marge autour du domaine de vol",
        "Les cellules voisines, pour couvrir un tir qu'on n'a pas encore vu (marge choisie "
        "sur la couverture de tirs tenus à l'écart).",
        precision="exacte",
    )
    ajouter(
        "5",
        "masque",
        "Masque : sommets repliés",
        "Les sommets sortis des sous-domaines sont remplacés par leur image : c'est le "
        "factoriel « tout calculer » du domaine de vol.",
        precision="exacte",
        equivalents=equivalents.get(cout[-1]["niveau"]) if cout else None,
    )
    fin = next((p for p in plans if p["plan"] == "fin" and p["type"] == "factoriel"), None)
    if fin is not None:
        etapes.append(
            Etape(
                "6",
                "Niveau fin (haute fidélité)",
                "Le cœur du domaine seulement : les cellules qui portent une part fixée de "
                "l'impulsion q̄·dt (et leur marge). Sous-ensemble du masque, à calculer au "
                "maillage ou au modèle le plus fin.",
                int(fin["total"]),
                precision="exacte",
                equivalents=equivalents.get("fin"),
            )
        )
    for k, p in enumerate((p for p in plans if p["type"] != "factoriel"), start=1):
        etapes.append(
            Etape(
                f"7.{k}",
                f"{p['methode']} ({p['plan']})",
                p["hypothese"],
                int(p["total"]),
                REMPLISSAGE,
                calcul=_entier(p["calcul"]),
                controle=_entier(p["controle"]),
                test=_entier(p["test"]),
                basse_fidelite=_entier(p.get("basse_fidelite")),
                haute_fidelite=_entier(p.get("haute_fidelite")),
                precision=p["precision"],
                retenu=p.get("retenu") == "oui",
                note=p.get("avertissements", ""),
            )
        )
    variantes = (
        ("pavé global (grille complète)", "Grille de travail, sans réduction"),
        ("pavés par bande", "Pavés par bande de Mach"),
        ("99 % du poids", "Cœur à 99 % de l'impulsion, sans marge"),
        ("99,9 % du poids", "Cœur à 99,9 % de l'impulsion, sans marge"),
    )
    premier = etapes[0].calculs if etapes else 0
    for k, (debut, titre) in enumerate(variantes, start=1):
        ligne = _ligne(comparaison, debut)
        if ligne is None or (
            debut.startswith("pavé global") and int(float(ligne["noeuds"])) == premier
        ):
            continue
        etapes.append(
            Etape(
                f"V{k}",
                titre,
                ligne["methode"],
                int(float(ligne["noeuds"])),
                VARIANTE,
                note=ligne.get("note", ""),
            )
        )
    return Cascade(nom, tuple(etapes), description, tuple(sources))


def _lire(chemin: Path) -> list[dict[str, str]]:
    if not chemin.is_file():
        return []
    with chemin.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def cascade_depuis_dossiers(
    nom: str,
    dossier_vol: str | Path,
    dossier_remplissage: str | Path | None = None,
    *,
    description: str = "",
) -> Cascade:
    """La cascade d'un cas, relue dans les sorties de ``cfd-doe vol`` et ``cfd-doe remplir``.

    ``dossier_vol`` : ``comparaison.csv`` (obligatoire) et ``cout.csv`` ; ``dossier_remplissage`` :
    ``plans.csv`` (sans lui, la cascade s'arrête au masque).
    """
    vol = Path(dossier_vol)
    comparaison = _lire(vol / "comparaison.csv")
    if not comparaison:
        raise FileNotFoundError(f"{vol / 'comparaison.csv'} absent ou vide : lancer cfd-doe vol")
    sources = [vol / "comparaison.csv", vol / "cout.csv"]
    plans: list[dict[str, str]] = []
    if dossier_remplissage is not None:
        plans = _lire(Path(dossier_remplissage) / "plans.csv")
        sources.append(Path(dossier_remplissage) / "plans.csv")
    return construire_cascade(
        nom,
        comparaison,
        _lire(vol / "cout.csv"),
        plans,
        description=description,
        sources=[s for s in sources if s.is_file()],
    )
