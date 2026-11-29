"""Rapport du test des formules : terminal (Rich) et journal complet.

Sections : identification (environnement, points et domaine tiré),
spécification (chaque contrôle avec sa relation, groupés par famille ; chaque
symétrie avec sa transformation et ses entrées imposées ; tolérances numérotées
et justifiées), résultats par contrôle, points en échec avec **les entrées dont
l'échec dépend**, verdict. Tient en 80 colonnes : un point en échec est résumé
par les entrées qui comptent, pas par toutes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
from rich.console import Console, Group, RenderableType
from rich.padding import Padding
from rich.panel import Panel
from rich.text import Text

from cfd_validation.core.format import formater, pourcentage
from cfd_validation.core.tolerance import ORIGINE_DEFAUT
from cfd_validation.engine.formules import BilanControle, ResultatFormules
from cfd_validation.report import theme
from cfd_validation.report.console import _grille, _table, _titre, _valeur
from cfd_validation.report.lecture_tables import LIGNES_MAX_TERMINAL, _v, ecrire_journal_rich

__all__ = ["ecrire_journal_formules", "rendre_formules"]

#: Entrées montrées pour situer un point en échec (les plus liées à l'échec d'abord).
ENTREES_PAR_POINT = 4


def _en_tete(res: ResultatFormules) -> Panel:
    style = theme.OK if res.conforme else theme.ERREUR
    corps = Group(Text(res.description), Text(""), Text.assemble(("Verdict : ", theme.DISCRET), (res.verdict, style)))
    return Panel(corps, title=Text(f"Test des formules {res.identifiant}", style=theme.TITRE),
                 title_align="left", border_style=style, padding=(0, 1))


def _identification(res: ResultatFormules) -> list[RenderableType]:
    env = res.environnement
    g = _grille()
    g.add_row("Date (UTC)", env.date)
    g.add_row("Hôte", f"{env.hote} — {env.utilisateur}")
    g.add_row("Système", env.systeme)
    g.add_row("Python", env.python)
    g.add_row("Outils", ", ".join(f"{k} {v}" for k, v in env.versions.items()))
    for k, v in res.metadonnees.items():
        g.add_row(k, v)
    blocs: list[RenderableType] = [g]
    points = res.points
    variables = [c for c in points.columns if points[c].nunique() > 1]
    constantes = [c for c in points.columns if c not in variables]
    t = _table("Entrée", "Domaine", "Tiré", droite=(), insecables=(0,))
    for c in variables:
        dom = res.domaine.get(c)
        domaine = f"[{_v(dom[0])}, {_v(dom[1])}]" if dom is not None else "—"
        t.add_row(c, domaine, f"[{_v(points[c].min())}, {_v(points[c].max())}]")
    blocs += [Text(""), Text(f"{len(points)} points, {len(variables)} entrées variables :"), t]
    if constantes:
        blocs.append(Text("Constantes : " + "  ".join(f"{c}={_v(points[c].iloc[0])}" for c in constantes),
                          style=theme.DISCRET))
    return [_titre("1. Identification"), Padding(Group(*blocs), (0, 0, 1, 2))]


def _specification(res: ResultatFormules, complet: bool) -> list[RenderableType]:
    renvois: dict[tuple[float, float, str, str], int] = {}

    def renvoi(c: BilanControle) -> str:
        t = c.tolerance
        cle = (t.rtol, t.atol, t.justification or "", t.origine)
        return f"({renvois.setdefault(cle, len(renvois) + 1)}) {t.decrire()}"

    blocs: list[RenderableType] = []
    for famille in res.familles:
        du_groupe = [c for c in res.controles if c.famille == famille]
        blocs.append(Text(famille.capitalize(), style=theme.ACCENT))
        t = _table("Contrôle", "Relation vérifiée", "Critère", insecables=(0,))
        vues: set[str] = set()
        for c in du_groupe:
            if c.symetrie is not None and c.symetrie not in vues:
                vues.add(c.symetrie)
                s = Text.assemble((f"{c.symetrie} : ", theme.DISCRET), f"S = {c.transformation}")
                if c.fixes:
                    s.append("  à " + ", ".join(f"{k} = {_v(v)}" for k, v in c.fixes.items()), style=theme.DISCRET)
                blocs.append(Padding(s, (0, 0, 0, 2)))
            t.add_row(c.nom, c.relation, renvoi(c))
        blocs += [Padding(t, (0, 0, 0, 2)), Text("")]
        if complet:
            for c in du_groupe:
                if c.description:
                    blocs.append(Padding(Text.assemble((f"{c.nom} : ", theme.DISCRET), c.description), (0, 0, 0, 2)))
    g = _grille()
    g.add_row("Critère", "|code − attendu| ≤ atol + rtol·|attendu| ; une symétrie compare s(S·x) à ±s(x)")
    notes = _grille()
    for (_, _, justif, origine), numero in renvois.items():
        texte = Text(justif or "non justifiée", style="" if justif else theme.ATTENTION)
        if origine == ORIGINE_DEFAUT:
            texte.append("  (tolérance par défaut)", style=theme.DISCRET)
        notes.add_row(f"({numero})", texte)
    return [_titre("2. Spécification"), Padding(Group(*blocs, g, Text(""), notes), (0, 0, 1, 2))]


def _resultats(res: ResultatFormules) -> list[RenderableType]:
    t = _table("Contrôle", "Points", "Identiques", "Tolérés", "Échecs", "max ULP", "Marge max", "Statut",
               droite=(1, 2, 3, 4, 5, 6), insecables=(0, 7))
    for famille in res.familles:
        t.add_row(Text(famille.capitalize(), style=theme.ACCENT), "", "", "", "", "", "", "")
        for c in res.controles:
            if c.famille != famille:
                continue
            style = theme.OK if c.conforme else theme.ERREUR
            t.add_row(f"  {c.nom}", str(c.n_points), str(c.n_identiques), str(c.n_toleres),
                      Text(str(c.n_echecs), style=theme.ERREUR if c.n_echecs else ""),
                      _ulp(c.max_ulp), _marge(c.max_marge),
                      Text("ok" if c.conforme else "ÉCHEC", style=style))
    return [_titre("3. Résultats par contrôle"), Padding(t, (0, 0, 1, 2))]


def _pc(x: float) -> str:
    return f"{100 * x:.0f} %"


def _ulp(x: float) -> str:
    """Un nombre d'ULP en entier tant qu'il se lit (« 8192 »), en puissance de dix au-delà."""
    if math.isnan(x):
        return "—"
    return f"{x:.0f}" if x < 1e6 else formater(x)


def _marge(x: float) -> str:
    return "∞" if math.isinf(x) else formater(x)


def _situer(ligne: pd.Series, noms: Sequence[str]) -> str:
    return "  ".join(f"{n}={_valeur(ligne[n], 5)}" for n in noms)


def _echecs_controle(c: BilanControle, variables: Sequence[str], lignes_max: int | None) -> list[RenderableType]:
    e = c.echecs()
    montres = e if lignes_max is None else e.head(lignes_max)
    liees = [d.entree for d in c.dependances]
    noms = (liees or list(variables))[:ENTREES_PAR_POINT]
    blocs: list[RenderableType] = []
    if c.dependances:
        for d in c.dependances[: None if lignes_max is None else 3]:
            ailleurs = "" if math.isnan(d.taux_ailleurs) else f", {_pc(d.taux_ailleurs)} ailleurs"
            blocs.append(Text.assemble(
                ("L'échec dépend de ", ""), (d.entree, theme.ERREUR), f" (V = {d.v:.2f}) : ",
                f"{_pc(d.taux)} des points en échec à {d.entree} = {d.niveau}{ailleurs}",
            ))
    else:
        blocs.append(Text("L'échec ne se concentre sur aucune entrée : la formule elle-même est en cause.",
                          style=theme.DISCRET))
    t = _table("Point", f"Entrées ({', '.join(noms)})", "attendu", "code", "écart", "ULP",
               droite=(0, 2, 3, 4, 5), insecables=(0,))
    for _, ligne in montres.iterrows():
        t.add_row(str(int(ligne["point"])), _situer(ligne, noms), _valeur(ligne["valeur_ATTENDUE"], 8),
                  _valeur(ligne["valeur_CODE"], 8), formater(ligne["ecart"]), _ulp(ligne["ulp"]))
    blocs.append(t)
    if len(montres) < len(e):
        blocs.append(Text(f"… et {len(e) - len(montres)} autre(s) : voir le journal et RESULTATS/", style=theme.DISCRET))
    return [Text(f"{c.nom} — {c.relation} — {c.n_echecs} échec(s) sur {c.n_points}", style=theme.ERREUR),
            Padding(Group(*blocs), (0, 0, 1, 2))]


def _echecs(res: ResultatFormules, lignes_max: int | None) -> list[RenderableType]:
    sections: list[RenderableType] = [_titre("4. Points en échec")]
    en_echec = [c for c in res.controles if not c.conforme]
    if not en_echec:
        return [*sections, Padding(Text("Aucun : chaque formule et chaque symétrie tient sur tous les points.",
                                        style=theme.OK), (0, 0, 1, 2))]
    variables = [c for c in res.points.columns if res.points[c].nunique() > 1]
    for c in en_echec:
        sections += _echecs_controle(c, variables, lignes_max)
    return sections


def _verdict(res: ResultatFormules) -> Panel:
    n = res.n_evaluations
    n_id = sum(c.n_identiques for c in res.controles)
    n_tol = sum(c.n_toleres for c in res.controles)
    n_ech = sum(c.n_echecs for c in res.controles)
    lignes: list[RenderableType] = [Text(
        f"{len(res.controles)} contrôles sur {len(res.points)} points, {n} comparaisons : "
        f"{n_id} identiques ({pourcentage(n_id, n)}), {n_tol} dans la tolérance, {n_ech} en échec."
    )]
    largeur = max(len(f) for f in res.familles) + 2
    for famille in res.familles:
        du_groupe = [c for c in res.controles if c.famille == famille]
        ok = sum(c.conforme for c in du_groupe)
        style = theme.OK if ok == len(du_groupe) else theme.ERREUR
        lignes.append(Text.assemble(("• ", style), famille.capitalize().ljust(largeur),
                                    (f"{ok}/{len(du_groupe)} conformes", style)))
    for m in res.motifs_non_conformite:
        lignes.append(Text.assemble(("  ✗ ", theme.ERREUR), m))
    style = theme.OK if res.conforme else theme.ERREUR
    return Panel(Group(*lignes), title=Text(f"Verdict {res.identifiant} : {res.verdict}", style=style),
                 title_align="left", border_style=style, padding=(0, 1))


def rendre_formules(
    console: Console, res: ResultatFormules, *, lignes_max: int | None = LIGNES_MAX_TERMINAL, complet: bool = False
) -> None:
    """Le rapport sur ``console`` ; ``complet`` (journal) : tous les points en échec, les descriptions."""
    for s in (
        _en_tete(res), Text(""), *_identification(res), *_specification(res, complet),
        *_resultats(res), *_echecs(res, None if complet else lignes_max), _verdict(res),
    ):
        console.print(s)


def ecrire_journal_formules(
    res: ResultatFormules, chemin: Path, *, pieces: Sequence[Path] = (), racine: Path | None = None
) -> Path:
    """Le journal complet du test des formules."""
    entete = [
        f"Journal du test des formules {res.identifiant} — "
        f"cfd-validation {res.environnement.versions.get('cfd-validation', '?')}",
        f"Écrit le {res.environnement.date} (UTC). Ce fichier est généré : ne pas l'éditer.",
    ]
    return ecrire_journal_rich(chemin, entete, lambda c: rendre_formules(c, res, complet=True),
                               pieces=pieces, racine=racine)

