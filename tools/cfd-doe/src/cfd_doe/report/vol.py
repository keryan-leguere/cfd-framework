"""Rapport terminal de ``cfd-doe vol`` : grille, descriptions du domaine comparées, couverture."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from rich import box
from rich.console import Group, RenderableType
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from cfd_doe.data.format import formater_nombre
from cfd_doe.engine.domaine_vol import DomaineVol
from cfd_doe.report import theme

__all__ = ["rapport_vol"]


def _entier(n: float) -> str:
    return f"{n:,.0f}".replace(",", "\u202f")


def _court(chemin: str) -> str:
    """Les deux derniers dossiers d'un chemin : le reste ne dit rien au lecteur."""
    parts = Path(chemin).parts
    return chemin if len(parts) <= 2 else str(Path("…", *parts[-2:]))


def _pc(x: float) -> str:
    """Part en pour cent, assez de chiffres pour les très petites parts."""
    v = 100 * x
    if v >= 10:
        return f"{formater_nombre(v, 1)} %"
    if v >= 0.1:
        return f"{formater_nombre(v, 2)} %"
    return f"{formater_nombre(v, 3)} %"


def _table(titre: str, colonnes: list[tuple[str, str]]) -> Table:
    t = Table(
        box=box.SIMPLE_HEAD,
        header_style=theme.ENTETE,
        title=titre,
        title_style=theme.TITRE,
        title_justify="left",
    )
    for nom, justif in colonnes:
        t.add_column(nom, justify=justif, no_wrap=True)  # type: ignore[arg-type]
    return t


def _entete(d: DomaineVol) -> Table:
    lot = d.lot
    t = Table(box=None, show_header=False, padding=(0, 2))
    t.add_column(style=theme.DISCRET)
    t.add_column(style=theme.VALEUR)
    t.add_row("lot", f"{lot.n_tirs} tirs, {_entier(lot.n_instants)} instants")
    if lot.source:
        dossiers = ", ".join(_court(d) for d in lot.source.split(", "))
        t.add_row("", Text(dossiers, style=theme.DISCRET))
    t.add_row(
        "poids",
        f"« {d.vol.poids} »"
        + {
            "temps": " : temps passé dt",
            "impulsion": " : impulsion aérodynamique q̄·dt",
            "uniforme": " : un par instant",
        }[d.vol.poids],
    )
    r = d.repli
    if r is None:
        t.add_row(
            "symétries",
            Text("aucune (pas d'étude dans VOL.yaml) : domaine complet", style=theme.ATTENTION),
        )
    else:
        c = r.contexte
        t.add_row(
            "étude",
            f"{r.etude.nom} : {r.etude.trajectoire.nom}, {r.etude.geometrie.nom}, "
            f"repère {c.reduction.repere}",
        )
        t.add_row(
            "symétries",
            f"groupe d'ordre {c.ordre_groupe}, {len(c.sous_domaines)} sous-domaines ; "
            "chaque instant est replié sur son représentant",
        )
        if r.hors_etude is not None:
            t.add_row(
                "hors étude",
                Text(
                    f"{r.hors_etude.n_instants} instant(s) sans image dans les sous-domaines",
                    style=theme.ATTENTION,
                ),
            )
    for note in d.notes:
        t.add_row("note", Text(note, style=theme.DISCRET))
    for remarque in lot.remarques:
        t.add_row("lot", Text(remarque, style=theme.ATTENTION))
    return t


def _grille(d: DomaineVol) -> Table:
    t = _table(
        "Grille de la table",
        [
            ("axe", "left"),
            ("niveaux", "right"),
            ("de", "right"),
            ("à", "right"),
            ("définition", "left"),
        ],
    )
    specs = {a.nom: a for a in d.vol.grille}
    for nom, niv in zip(d.grille.axes, d.grille.niveaux):
        spec = specs.get(nom)
        if d.repli is not None and nom in d.repli.contexte.libres:
            quoi = "symétrisés, plage de l'étude" + (f" ({spec.decrire()})" if spec else "")
        else:
            quoi = spec.decrire() if spec else "par défaut"
        t.add_row(
            nom,
            str(niv.size),
            formater_nombre(float(niv[0]), 3),
            formater_nombre(float(niv[-1]), 3),
            Text(quoi, style=theme.DISCRET),
        )
    for nom, niv_c in d.vol.parametres.items():
        t.add_row(
            nom,
            str(len(niv_c)),
            formater_nombre(niv_c[0], 3),
            formater_nombre(niv_c[-1], 3),
            Text("croisé : tous les niveaux à chaque point de vol", style=theme.ACCENT),
        )
    t.add_row(
        Text("pavé", style=theme.DISCRET),
        Text(_entier(d.grille.n_noeuds * d.n_croises), style=theme.DISCRET),
        "",
        "",
        Text("nœuds de la table complète", style=theme.DISCRET),
    )
    return t


def _comparaison(d: DomaineVol) -> Table:
    t = _table(
        "Nœuds à calculer selon la description du domaine",
        [("description", "left"), ("nœuds", "right"), ("du pavé", "right"), ("", "left")],
    )
    retenu = len(d.noeuds)
    for c in d.comparaison:
        style = (
            theme.ACCENT
            if c.noeuds == retenu and c.methode.startswith("cellules")
            else theme.VALEUR
        )
        t.add_row(
            c.methode,
            Text(_entier(c.noeuds), style=style),
            _pc(c.part_pave),
            Text(c.note, style=theme.DISCRET),
        )
    return t


def _couverture(d: DomaineVol) -> Table | None:
    if not d.generalisation:
        return None
    p0 = d.generalisation[0]
    t = _table(
        f"Couverture de {p0.n_test} tirs tenus à l'écart ({d.vol.validation.tirages} tirages)",
        [
            ("tirs appris", "right"),
            ("nœuds", "right"),
            ("instants", "right"),
            ("pire tirage", "right"),
            ("temps", "right"),
            ("impulsion", "right"),
        ],
    )
    for p in d.generalisation:
        t.add_row(
            str(p.n_appris),
            _entier(p.noeuds),
            _pc(p.instants),
            _pc(p.instants_min),
            _pc(p.temps),
            _pc(p.impulsion),
        )
    return t


def _verdict(d: DomaineVol) -> Text:
    c = d.couverture_lot
    texte = Text()
    if c.instants < 1:
        n = int((~c.couvert).sum())
        texte.append(
            f"{n} instant(s) du lot hors grille : élargir les niveaux (hors_domaine.csv)\n",
            style=theme.ERREUR,
        )
    else:
        texte.append("tout instant du lot est interpolé sans extrapolation\n", style=theme.OK)
    if len(d.generalisation) >= 2:
        a, b = d.generalisation[-2], d.generalisation[-1]
        gain = b.instants - a.instants
        if gain > 0.002:
            texte.append(
                f"la couverture monte encore (+{formater_nombre(100 * gain, 2)} point de "
                f"{a.n_appris} à {b.n_appris} tirs) : lot trop petit pour fixer le domaine, "
                "ou marge à élargir",
                style=theme.ATTENTION,
            )
        else:
            texte.append(
                "la couverture plafonne : le lot suffit à définir le domaine", style=theme.OK
            )
    return texte


def _marges(d: DomaineVol) -> Table | None:
    if not d.marges:
        return None
    n_app = next((m.point.n_appris for m in d.marges if m.point), None)
    t = _table(
        "Choix de la marge"
        + (f" (couverture de tirs non vus, {n_app} tirs appris)" if n_app else ""),
        [
            ("marge", "left"),
            ("nœuds", "right"),
            ("instants", "right"),
            ("pire tirage", "right"),
            ("impulsion", "right"),
            ("", "left"),
        ],
    )
    for m in d.marges:
        p = m.point
        t.add_row(
            m.nom,
            _entier(m.noeuds),
            _pc(p.instants) if p else "",
            _pc(p.instants_min) if p else "",
            _pc(p.impulsion) if p else "",
            Text("← retenue", style=theme.ACCENT) if m.retenue else "",
        )
    return t


def _scenarios(d: DomaineVol) -> Table | None:
    if not d.scenarios:
        return None
    t = _table(
        "Scénarios : chacun tenu à l'écart, couvert par le domaine des autres ?",
        [
            ("scénario", "left"),
            ("tirs", "right"),
            ("impulsion", "right"),
            ("instants couverts", "right"),
            ("impulsion couverte", "right"),
            ("nœuds en propre", "right"),
        ],
    )
    for sc in d.scenarios:
        c = sc.couverture
        t.add_row(
            sc.nom,
            str(sc.tirs),
            _pc(sc.part_impulsion),
            _pc(c.instants) if c else "",
            _pc(c.impulsion) if c else "",
            _entier(sc.noeuds_propres),
        )
    return t


def _cout(d: DomaineVol) -> Table | None:
    if not d.cout:
        return None
    from cfd_doe.engine.cout import libelle_maillage

    ks = sorted({k for c in d.cout for k in c.par_maillage})
    t = _table(
        "Coût du masque en équivalents configuration complète",
        [
            ("niveau", "left"),
            ("nœuds", "right"),
            *((libelle_maillage(k), "right") for k in ks),
            ("équivalents", "right"),
        ],
    )
    for c in d.cout:
        t.add_row(
            c.niveau,
            _entier(c.noeuds),
            *(_entier(c.par_maillage.get(k, 0)) for k in ks),
            _entier(round(c.equivalents)),
        )
    return t


def rapport_vol(d: DomaineVol, *, verbeux: bool = False) -> RenderableType:
    """Le rapport complet ; ``verbeux`` ajoute les cellules les plus lourdes."""
    blocs: list[RenderableType] = [_entete(d), Text(""), _grille(d), _comparaison(d)]
    for bloc in (_couverture(d), _scenarios(d), _marges(d), _cout(d)):
        if bloc is not None:
            blocs.append(bloc)
    if verbeux:
        occ = d.occupation
        w = occ.poids[d.vol.poids]
        t = _table(
            f"Cellules les plus lourdes ({d.vol.poids})",
            [*[(a, "right") for a in d.grille.axes], ("part", "right")],
        )
        bas = d.grille.coordonnees(occ.cellules)
        for i in np.argsort(w)[::-1][:10]:
            t.add_row(*[formater_nombre(float(x), 3) for x in bas[i]], _pc(float(w[i] / w.sum())))
        blocs.append(t)
    blocs.append(_verdict(d))
    titre = "cfd-doe · vol" + (f" · {d.vol.nom}" if d.vol.nom else "")
    return Panel(
        Group(*blocs),
        title=Text(titre, style=theme.TITRE),
        title_align="left",
        border_style=theme.DISCRET,
        box=box.ROUNDED,
    )
