"""Rapport du test des dispersions : terminal (Rich) et journal complet, par les mêmes fonctions.

Sections : identification, spécification (lois, arguments du code, sondes,
tolérance et sa justification), lois tirées et appliquées (C1, C2), réponse du
code (C3, C4), loi délivrée (C5), polaires dispersées (indicatif), bilan.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
from rich.console import Console, Group, RenderableType
from rich.padding import Padding
from rich.panel import Panel
from rich.text import Text

from cfd_validation.engine.controle_dispersion import COLONNE_PDV, ResultatDispersion
from cfd_validation.report import theme
from cfd_validation.report.console import _grille, _table, _titre
from cfd_validation.report.lecture_tables import ecrire_journal_rich

__all__ = ["ecrire_journal_dispersion", "rendre_dispersion"]

#: Décalage des tableaux sous un titre de section.
_RETRAIT = (0, 0, 1, 2)


def _verdict(ok: bool, motif: object = "") -> Text:
    return Text("ok", style=theme.OK) if ok else Text(f"✗ {motif}".rstrip(), style=theme.ERREUR)


def _echecs(n: int) -> Text:
    return Text(str(n), style=theme.ERREUR if n else "")


def _en_tete(res: ResultatDispersion) -> Panel:
    style = theme.OK if res.conforme else theme.ERREUR
    corps = Group(Text(res.description), Text(""), Text.assemble(("Verdict : ", theme.DISCRET), (res.verdict, style)))
    return Panel(corps, title=Text(f"Test des dispersions {res.identifiant}", style=theme.TITRE),
                 title_align="left", border_style=style, padding=(0, 1))


def _identification(res: ResultatDispersion) -> list[RenderableType]:
    env = res.environnement
    g = _grille()
    g.add_row("Date (UTC)", env.date)
    g.add_row("Hôte", f"{env.hote} — {env.utilisateur}")
    g.add_row("Système", env.systeme)
    g.add_row("Python", env.python)
    g.add_row("Outils", ", ".join(f"{k} {v}" for k, v in env.versions.items()))
    for k, v in res.metadonnees.items():
        g.add_row(k, v)
    return [_titre("1. Identification"), Padding(g, _RETRAIT)]


def _specification(res: ResultatDispersion, complet: bool) -> list[RenderableType]:
    g = _grille()
    g.add_row("Lois", str(res.dispersions.fichier))
    g.add_row("Convention", res.dispersions.convention)
    g.add_row("Lot", f"{res.n_tirages} tirages, graine {res.graine}, méthode {res.methode}, rejoués à chacun "
                     f"des {res.n_points_de_vol} points de vol ({len(res.appels)} appels)")
    g.add_row("Risque", f"α = {res.alpha:g} pour chaque famille de tests statistiques (Šidák)")
    g.add_row("Réponse", f"|code − (B + F·nominale)| ≤ atol + rtol·|…| ; rtol {res.rtol:g}, atol {res.atol:g}")
    g.add_row("Justification", res.justification)
    blocs: list[RenderableType] = [g, Text("")]
    t = _table("Loi", "Arg. biais", "Arg. facteur", "Sonde nominale", "Sonde dispersée", insecables=(0,))
    for coeff, (biais, facteur) in res.dispersions.correspondance.items():
        t.add_row(coeff, biais or "—", facteur, *res.dispersions.sondes[coeff])
    blocs.append(t)
    if complet:
        colonnes = [c for c in res.neutre.columns if c in res.appels.columns and c != COLONNE_PDV
                    and res.neutre[c].nunique(dropna=False) > 1 and not str(c).startswith("valid_")]
        blocs += [Text(""), Text("Points de vol (tirage neutre) :")]
        for _, p in res.neutre.iterrows():
            blocs.append(Text(f"  {p[COLONNE_PDV]} : " + "  ".join(f"{c}={p[c]:.6g}" for c in colonnes)))
    return [_titre("2. Spécification"), Padding(Group(*blocs), _RETRAIT)]


def _lois(res: ResultatDispersion) -> list[RenderableType]:
    t = _table("Loi", "Comp.", "Famille", "M", "σ loi", "σ tiré", "σ appl.", "p tiré", "p appl.", "C1", "C2",
               droite=(3, 4, 5, 6, 7, 8), insecables=(0, 1))
    for (_, a), (_, b) in zip(res.controle("C1").detail.iterrows(), res.controle("C2").detail.iterrows()):
        loi = res.lois[a["coefficient"]].composante(a["composante"])
        t.add_row(a["coefficient"], a["composante"], loi.label, f"{a['M_theorique']:.4g}", f"{a['ET_theorique']:.4g}",
                  f"{a['ET_empirique']:.4g}", f"{b['ET_empirique']:.4g}",
                  *("—" if pd.isna(r["ks_p"]) else f"{r['ks_p']:.3f}" for r in (a, b)),
                  _verdict(a["valide"], a["motif"]), _verdict(b["valide"], b["motif"]))
    note = Text("tiré : les biais et facteurs du lot ; appliqué : ceux identifiés sur les sondes du code, par moindres "
                f"carrés de dispersée = B + F·nominale aux {res.n_points_de_vol} points de vol, tirage par tirage ; "
                "p : Kolmogorov–Smirnov", style=theme.DISCRET)
    return [_titre("3. Lois tirées (C1) et lois appliquées par le code (C2)"), Padding(Group(t, note), _RETRAIT)]


def _reponse(res: ResultatDispersion) -> list[RenderableType]:
    t = _table("Loi", "Appels", "Identiques", "max ULP", "max |écart|", "Échecs", droite=(1, 2, 3, 4, 5), insecables=(0,))
    for _, r in res.controle("C4").detail.iterrows():
        t.add_row(r["coefficient"], str(r["n"]), str(r["identiques"]), f"{r['ulp_max']:.0f}", f"{r['ecart_max']:.3g}",
                  _echecs(int(r["echecs"])))
    blocs: list[RenderableType] = [t]
    for code in ("C3", "C6"):
        for _, r in res.controle(code).detail.iterrows():
            if r["echecs"]:
                quoi = r["verification"] if code == "C6" else f"{r['coefficient']} {r['composante']}"
                blocs.append(Text(f"✗ {code} {quoi} : {r['echecs']}/{r['n']}", style=theme.ERREUR))
    return [_titre("4. Réponse du code au tirage (C4)"), Padding(Group(*blocs), _RETRAIT)]


def _delivree(res: ResultatDispersion) -> list[RenderableType]:
    detail = res.controle("C5").detail
    coefficients = list(res.lois)
    t = _table("Point", *coefficients, insecables=(0,))
    for nom, groupe in detail.groupby(COLONNE_PDV, sort=False):
        par = {r["coefficient"]: r for _, r in groupe.iterrows()}
        t.add_row(str(nom), *(_verdict(par[c]["valide"], par[c]["motif"]) for c in coefficients))
    note = Text(f"Kolmogorov–Smirnov à α = {res.alpha_delivree:.2g} par test (Šidák sur {len(detail)})",
                style=theme.DISCRET)
    return [_titre("5. Loi de la grandeur délivrée (C5)"), Padding(Group(t, note), _RETRAIT)]


def _faisceaux(res: ResultatDispersion) -> list[RenderableType]:
    if not res.polaires:
        return []
    t = _table("Table", "Abscisse", "Courbes", "Valeurs", "Hors", "|z| max", "±1σ", "loi", "±2σ", "loi",
               droite=range(2, 10), insecables=(0, 1))
    for _, r in res.faisceaux.iterrows():
        t.add_row(r["table"], r["abscisse"], str(r["courbes"]), str(r["valeurs"]), _echecs(int(r["hors_support"])),
                  f"{r['z_max']:.2f}", *(f"{100 * r[c]:.0f} %" for c in
                                         ("dans_1sigma", "attendu_1sigma", "dans_2sigma", "attendu_2sigma")))
    note = Text("Hors : valeurs hors du support exact de B + F·c, aucune n'est possible. ±kσ : part des valeurs à "
                "moins de kσ de la moyenne de la loi, puis (loi) la part attendue aux mêmes points ; les points d'une "
                "courbe partagent leur tirage, l'effectif est le nombre de tirages.", style=theme.DISCRET)
    n = res.polaires[0].valeurs.shape[0]
    return [_titre(f"6. Polaires dispersées : {n} tirages par faisceau (indicatif, sans verdict)"),
            Padding(Group(t, note), _RETRAIT)]


def _bilan(res: ResultatDispersion) -> list[RenderableType]:
    t = _table("", "Contrôle", "Évaluations", "Échecs", "Verdict", droite=(2, 3), insecables=(0, 4))
    for c in res.controles:
        t.add_row(c.code, c.description, str(c.points), _echecs(c.echecs),
                  Text("conforme" if c.conforme else "ÉCHEC", style=theme.OK if c.conforme else theme.ERREUR))
    ok = sum(c.conforme for c in res.controles)
    style = theme.OK if res.conforme else theme.ERREUR
    ligne = Text.assemble((f"Verdict {res.identifiant} : {res.verdict}", style), f" — {ok}/{len(res.controles)} contrôles")
    return [_titre("7. Bilan"), Padding(Group(t, Text(""), ligne), _RETRAIT)]


def rendre_dispersion(console: Console, res: ResultatDispersion, *, complet: bool = False) -> None:
    """Le rapport ; ``complet`` (journal) ajoute les points de vol."""
    console.print(_en_tete(res))
    for bloc in (*_identification(res), *_specification(res, complet), *_lois(res), *_reponse(res), *_delivree(res),
                 *_faisceaux(res), *_bilan(res)):
        console.print(bloc)


def ecrire_journal_dispersion(
    res: ResultatDispersion, chemin: Path, *, pieces: Sequence[Path] = (), racine: Path | None = None
) -> Path:
    """Le journal complet du test des dispersions."""
    entete = [f"Journal du test des dispersions {res.identifiant} — "
              f"cfd-validation {res.environnement.versions.get('cfd-validation', '?')}",
              f"Écrit le {res.environnement.date} (UTC). Ce fichier est généré : ne pas l'éditer."]
    return ecrire_journal_rich(chemin, entete, lambda c: rendre_dispersion(c, res, complet=True),
                               pieces=pieces, racine=racine)
