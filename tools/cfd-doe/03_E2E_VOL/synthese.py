"""Écrit ``SORTIE/06_SYNTHESE/`` : ``SYNTHESE.md``, ``CASCADE.xlsx`` et la figure de cascade.

Tout est relu dans les CSV des étapes 2, 3 et 5 — rien n'est recalculé ni codé en dur —, donc
la synthèse suit le lot fourni. La cascade (du pavé global aux méthodes de remplissage) est
celle du paquet : :mod:`cfd_doe.engine.cascade` pour les chiffres, :mod:`cfd_doe.report.cascade`
pour le classeur et la figure. Les phrases d'interprétation sont conditionnelles (seuils
explicites) ; la lecture détaillée de chaque figure est dans ``LIRE_LES_RESULTATS.md``.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

from cfd_doe.engine.cascade import Cascade, cascade_depuis_dossiers
from cfd_doe.report.cascade import RevueIndisponible, ecrire_classeur_cascade, figure_cascade
from cfd_doe.report.figures import FiguresIndisponibles

#: Ce que chaque cas représente (titre des sections et des feuilles).
DESCRIPTIONS = {
    "CAS_POLAIRE": "fusée cruciforme (4 ailettes identiques), repère polaire (αt, φa), "
    "groupe d'ordre 8",
    "CAS_CARTESIEN": "un seul plan de symétrie (vertical), repère cartésien (α, β), "
    "groupe d'ordre 2",
}
NOMS_COURTS = {"CAS_POLAIRE": "polaire", "CAS_CARTESIEN": "cartésien"}

#: Une couverture de tirs non vus sous ce seuil dit que le lot ne fixe pas encore le domaine.
SEUIL_COUVERTURE = 0.99
#: Gain de couverture (en points) entre les deux derniers effectifs appris au-delà duquel
#: la courbe « monte encore ».
SEUIL_PENTE = 0.002


def _lire(chemin: Path, sep: str = ",") -> list[dict[str, str]]:
    if not chemin.is_file():
        return []
    with chemin.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=sep))


def _f(x: str | float) -> float:
    return float(x) if x not in ("", None) else float("nan")


def _n(x: float) -> str:
    return f"{round(x):,}".replace(",", chr(0x202F))


def _pc(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}".replace(".", ",") + " %"


def _v(x: float, d: int = 2) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def _table(entete: Sequence[str], lignes: Sequence[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(entete) + " |", "|" + "|".join("---" for _ in entete) + "|"]
    out += ["| " + " | ".join(ligne) + " |" for ligne in lignes]
    return out


def _figures(dossier: Path, depuis: Path) -> list[Path]:
    return sorted(dossier.glob("*.svg")) if dossier.is_dir() else []


LEGENDES = {
    "01_historiques": "Historiques en faisceau : chaque tir en gris, médiane, bande 5–95 %, événements.",
    "02_mach_altitude": "Enveloppe Mach – altitude ; fond : cellules portant 50, 90, 99 % de "
    "l'impulsion q̄·dt ; tiretés : iso-q̄ absolues.",
    "03_incidence_mach": "Incidence totale contre Mach, un panneau par phase, même fond d'impulsion.",
    "04_plan_alpha_beta": "Plan (α, β) visité par le lot.",
    "05_trim": "Braquages contre incidence : droites de trim δm(α), δn(β).",
    "06_temps_impulsion": "Part du temps et de l'impulsion q̄·dt par tranche d'αt.",
    "07_acp": "Variance expliquée par composante (dimension intrinsèque du lot).",
    "08_scenarios": "Les scénarios : enveloppe Mach – altitude et αt(Mach), une couleur chacun.",
    "01_noeuds": "Nœuds à calculer selon la description du domaine (échelle log).",
    "02_couverture": "Couverture de tirs non vus contre le nombre de tirs appris.",
    "03_occupation": "Cellules visitées par cellule de Mach, teintées par leur part d'impulsion.",
    "04_marges": "Marges candidates : nœuds contre couverture de tirs non vus.",
    "05_hors_domaine": "Instants que le domaine ne couvre pas, sur le nuage αt(Mach).",
    "06_masque": "Nœuds du masque projetés sur (Mach, αt), par niveau de fidélité.",
    "07_scenarios": "Chaque scénario tenu à l'écart : couvert par les autres ? nœuds en propre.",
    "domaine_reperes": "Partie 1 : sous-domaines dans le plan des angles, deux repères.",
    "domaine_braquages": "Partie 1 : sous-domaines dans le plan des braquages.",
}


def _lot(a: Path) -> list[str]:
    tirs = _lire(a / "par_tir.csv")
    scen = _lire(a / "par_scenario.csv")
    phases = _lire(a / "par_phase.csv")
    tranches = _lire(a / "tranches_alphat.csv")
    L = ["## 1. Le lot", ""]
    if tirs:
        duree = [_f(t["duree_s"]) for t in tirs]
        L += [
            f"- **{len(tirs)} tirs** en **{len(scen) or 1} scénario(s)**, "
            f"{_v(sum(duree), 0)} s de vol cumulé (de {_v(min(duree), 1)} à {_v(max(duree), 1)} s par tir).",
            f"- Mach jusqu'à {_v(max(_f(t['mach_max']) for t in tirs))}, altitude jusqu'à "
            f"{_v(max(_f(t['altitude_max']) for t in tirs) / 1000, 1)} km, αt jusqu'à "
            f"{_v(max(_f(t['alphat_max']) for t in tirs), 1)}°.",
        ]
    for ph in phases:
        L.append(
            f"- Phase **{ph['phase']}** : {_pc(_f(ph['part_temps']))} du temps, "
            f"{_pc(_f(ph['part_impulsion']))} de l'impulsion q̄·dt."
        )
    if tranches:
        au_dessus = [t for t in tranches if _f(t["alphat_bas"]) >= 10]
        if au_dessus:
            t10 = au_dessus[0]
            L.append(
                f"- Au-delà de αt = {_v(_f(t10['alphat_bas']), 0)}° : "
                f"{_pc(_f(t10['part_temps_au_dessus']))} du temps mais "
                f"{_pc(_f(t10['part_impulsion_au_dessus']), 2)} de l'impulsion — les fortes "
                "incidences pèsent peu sur la trajectoire."
            )
    L.append(
        "- **NPR** n'est pas dans les trajectoires : seules ses bornes sont connues "
        "(`VOL.yaml`, `parametres`). Hypothèse : à chaque point de vol, toute valeur entre le "
        "min et le max est également possible ; chaque nœud est calculé à chaque niveau, et "
        "tous les comptes ci-dessous l'incluent."
    )
    if scen:
        L += [
            "",
            *_table(
                ["scénario", "tirs", "Mach max", "αt max", "αt q99", "temps", "impulsion"],
                [
                    [
                        s["scenario"],
                        s["tirs"],
                        _v(_f(s["mach_max"])),
                        _v(_f(s["alphat_max"]), 1) + "°",
                        _v(_f(s["alphat_q99"]), 1) + "°",
                        _pc(_f(s["part_temps"])),
                        _pc(_f(s["part_impulsion"])),
                    ]
                    for s in scen
                ],
            ),
        ]
    L.append("")
    return L


def _cascade(cascades: dict[str, Cascade], fichiers: list[Path], d: Path) -> list[str]:
    L = ["## 2. La cascade : du pavé global au plan de calculs", ""]
    if not cascades:
        return [*L, "(aucun cas traité)", ""]
    L += [
        "Nombre de calculs CFD après chaque étape (paramètres croisés compris). Classeur prêt "
        "pour le rapport, hypothèse de chaque étape comprise : "
        "[`CASCADE.xlsx`](CASCADE.xlsx).",
        "",
    ]
    noms = list(cascades)
    entete = ["étape"] + [f"{n} : calculs (÷ pavé)" for n in noms]
    lignes: list[list[str]] = []
    modele = max(cascades.values(), key=lambda c: len(c.etapes))
    for e in modele.chaine + modele.remplissages:
        cle = e.etape
        ligne = [(f"{e.numero}. " if e.groupe == "domaine" else "") + e.etape]
        for c in cascades.values():
            x = next((y for y in c.chaine + c.remplissages if y.etape == cle), None)
            if x is None:
                ligne.append("—")
                continue
            texte = f"{_n(x.calculs)} (÷ {_n(c.pave / x.calculs)})" if x.calculs else "0"
            ligne.append(f"**{texte}**" if x.retenu else texte)
        lignes.append(ligne)
    L += _table(entete, lignes)
    L += ["", "En gras : le plan retenu (`doe.csv`)."]
    for nom, c in cascades.items():
        masque = c.masque
        retenu = next((e for e in c.remplissages if e.retenu), None)
        if masque is None:
            continue
        phrase = (
            f"- **{nom}** : le domaine de vol ramène le factoriel complet de {_n(c.pave)} à "
            f"{_n(masque.calculs)} nœuds (÷ {_n(c.pave / masque.calculs)})"
        )
        if retenu is not None:
            phrase += (
                f" ; le plan retenu, {retenu.etape}, demande **{_n(retenu.calculs)} calculs** "
                f"(÷ {_n(c.pave / retenu.calculs)} depuis le pavé, précision {retenu.precision})"
            )
        L += ["", phrase + "."] if nom == noms[0] else [phrase + "."]
    for f in fichiers:
        if f.suffix == ".svg":
            L += ["", f"Figure : [`{f.stem}`]({f.relative_to(d).as_posix()})."]
    L.append("")
    return L


def _cas(nom: str, sortie: Path, numero: int) -> list[str]:
    v, p2 = sortie / nom / "03_DOMAINE_VOL", sortie / nom / "05_PARTIE2"
    L = [f"## {numero}. {nom} — {DESCRIPTIONS.get(nom, nom)}", ""]
    comp = _lire(v / "comparaison.csv", "\t")
    if comp:
        L += [f"### {numero}.1 Le domaine à calculer", ""]
        L += _table(
            ["description", "nœuds", "part de la grille de travail"],
            [[c["methode"], _n(_f(c["noeuds"])), _pc(_f(c["part_pave"]), 3)] for c in comp],
        )
    cout = _lire(v / "cout.csv", "\t")
    if cout:
        cles = [k for k in cout[0] if k not in ("niveau", "noeuds", "equivalents")]
        L += [
            "",
            "Coût en équivalents configuration complète (un demi-maillage compte ½, un "
            "secteur 1/k compte 1/k) :",
            "",
            *_table(
                ["niveau", "nœuds", *cles, "équivalents"],
                [
                    [
                        c["niveau"],
                        _n(_f(c["noeuds"])),
                        *(_n(_f(c[k])) for k in cles),
                        _n(_f(c["equivalents"])),
                    ]
                    for c in cout
                ],
            ),
        ]
    L.append("")

    couv = _lire(v / "couverture.csv", "\t")
    marges = _lire(v / "marges.csv", "\t")
    sc = _lire(v / "scenarios.csv", "\t")
    hors = _lire(v / "hors_domaine.csv", "\t")
    L += [f"### {numero}.2 Le domaine couvrira-t-il un tir qu'on n'a pas encore vu ?", ""]
    if couv:
        der = couv[-1]
        L.append(
            f"- Appris sur {der['tirs_appris']} tirs, le domaine couvre "
            f"**{_pc(_f(der['instants']))} des instants** de {der['tirs_test']} tirs non vus "
            f"(pire tirage {_pc(_f(der['instants_min']))}, impulsion {_pc(_f(der['impulsion']))})."
        )
        if len(couv) >= 2:
            pente = _f(couv[-1]["instants"]) - _f(couv[-2]["instants"])
            if pente > SEUIL_PENTE:
                L.append(
                    f"- La courbe monte encore (+{_v(100 * pente)} point entre les deux "
                    "derniers effectifs) : **le lot est trop petit** pour fixer le domaine ; "
                    "ajouter des tirs, ou élargir la marge."
                )
            else:
                L.append(
                    "- La courbe est plate entre les deux derniers effectifs : ajouter des "
                    "tirs de la même famille ne changerait plus guère le domaine."
                )
        if _f(der["instants"]) < SEUIL_COUVERTURE:
            L.append(
                f"- Sous {_pc(SEUIL_COUVERTURE, 0)} : prévoir que des points de vol futurs "
                "sortent du domaine, et vérifier lesquels (figure 05_hors_domaine)."
            )
    ret = next((m for m in marges if m.get("retenue") == "oui"), None)
    if ret:
        L.append(
            f"- Marge retenue : **{ret['marge']}** ({_n(_f(ret['noeuds']))} nœuds, "
            f"{_pc(_f(ret['instants']))} de tirs non vus couverts)."
        )
    if sc:
        L += [
            "",
            *_table(
                [
                    "scénario tenu à l'écart",
                    "instants couverts",
                    "impulsion couverte",
                    "nœuds en propre",
                ],
                [
                    [
                        s["scenario"],
                        _pc(_f(s["couverture_instants"])),
                        _pc(_f(s["couverture_impulsion"])),
                        _n(_f(s["noeuds_propres"])),
                    ]
                    for s in sc
                ],
            ),
        ]
        pire = min(sc, key=lambda s: _f(s["couverture_instants"]))
        L += ["", f"Le scénario le moins couvert par les autres est **{pire['scenario']}**."]
    if hors:
        lot = [h for h in hors if h.get("source", "").startswith("lot")]
        L.append("")
        L.append(
            f"- Instants **du lot** hors domaine : {len(lot)} "
            + (
                "(aucun : tout instant du lot est interpolé sans extrapolation)."
                if not lot
                else f"— voir `{nom}/03_DOMAINE_VOL/hors_domaine.csv`."
            )
        )
    L.append("")

    plans = _lire(p2 / "plans.csv", "\t")
    L += [f"### {numero}.3 Le plan de calculs : toutes les méthodes dans le masque", ""]
    if plans:
        L += _table(
            ["plan", "méthode", "calcul", "contrôle", "test", "total", "par Mach", "précision"],
            [
                [
                    ("**" + p["plan"] + "**") if p["retenu"] == "oui" else p["plan"],
                    p["methode"],
                    _n(_f(p["calcul"])),
                    _n(_f(p["controle"])) if p["controle"] != "0" else "·",
                    _n(_f(p["test"])) if p["test"] != "0" else "·",
                    _n(_f(p["total"])),
                    f"{p['par_mach_min']}–{p['par_mach_max']}",
                    p["precision"],
                ]
                for p in plans
            ],
        )
        avert = [(p["plan"], p["avertissements"]) for p in plans if p["avertissements"]]
        if avert:
            L += ["", "Avertissements des plans (à lire avant de retenir l'un d'eux) :", ""]
            L += [f"- `{nom_p}` : {texte}" for nom_p, texte in avert]
        L += [
            "",
            f"- `{nom}/05_PARTIE2/doe.csv` : le plan retenu ; `doe_<plan>.csv` : chacun des "
            "autres (séparateur tabulation). Colonnes : Mach, NPR, angles et braquages du "
            "repère de calcul, et en polaire leur équivalent (alpha, beta, DM, DN).",
        ]
    L.append("")

    L += [f"### {numero}.4 Figures", ""]
    for titre, dossier in (
        ("Domaine de vol", v / "FIGURES"),
        ("Partie 1", sortie / nom / "04_PARTIE1" / "FIGURES"),
    ):
        figs = _figures(dossier, sortie)
        if figs:
            L += [f"**{titre}**", ""]
            for f in figs:
                rel = Path("..") / f.relative_to(sortie)
                L.append(f"- [`{f.stem}`]({rel.as_posix()}) — {LEGENDES.get(f.stem, '')}")
            L.append("")
    figs2 = sorted((p2 / "FIGURES").glob("*.pdf"))
    if figs2:
        L += ["**Partie 2** (PNG + PDF)", ""]
        L += [f"- [`{f.stem}`](../{f.relative_to(sortie).as_posix()})" for f in figs2]
        L.append("")
    L += [
        f"Classeur de revue : [`{nom}/03_DOMAINE_VOL/revue.xlsx`]"
        f"(../{nom}/03_DOMAINE_VOL/revue.xlsx).",
        "",
    ]
    return L


def ecrire_synthese(ici: Path, sortie: Path, cas: Sequence[str] = ()) -> list[Path]:
    """Écrit la synthèse ; renvoie [SYNTHESE.md, CASCADE.xlsx, figures de cascade…]."""
    del ici
    d = sortie / "06_SYNTHESE"
    d.mkdir(parents=True, exist_ok=True)
    cas = [c for c in cas if (sortie / c / "03_DOMAINE_VOL" / "comparaison.csv").is_file()]
    cascades = {
        NOMS_COURTS.get(c, c): cascade_depuis_dossiers(
            NOMS_COURTS.get(c, c),
            sortie / c / "03_DOMAINE_VOL",
            sortie / c / "05_PARTIE2",
            description=DESCRIPTIONS.get(c, ""),
        )
        for c in cas
    }
    ecrits: list[Path] = []
    remarques: list[str] = []
    if cascades:
        try:
            ecrits.append(ecrire_classeur_cascade(cascades, d / "CASCADE.xlsx"))
        except RevueIndisponible as e:
            remarques.append(f"> {e}")
        try:
            premier = figure_cascade(cascades, d / "FIGURES" / "cascade", ("svg", "pdf", "png"))
            ecrits += sorted(premier.parent.glob("cascade.*"))
        except FiguresIndisponibles as e:
            remarques.append(f"> {e}")

    L: list[str] = ["# Synthèse — du lot de trajectoires au plan de calculs CFD", ""]
    L += [
        "Écrite par `executer_e2e.py` à partir des CSV des étapes ; comment lire chaque figure "
        "et quoi en conclure : [`LIRE_LES_RESULTATS.md`](../../LIRE_LES_RESULTATS.md).",
        "",
        *remarques,
    ]
    L += _lot(sortie / "02_ANALYSE")
    L += _cascade(cascades, ecrits, d)
    for k, c in enumerate(cas, start=3):
        L += _cas(c, sortie, k)
    figs = _figures(sortie / "02_ANALYSE" / "FIGURES", sortie)
    if figs:
        L += [
            f"## {3 + len(cas)}. Figures de l'analyse des trajectoires (SVG ; PDF et PNG à côté)",
            "",
        ]
        for f in figs:
            rel = Path("..") / f.relative_to(sortie)
            L.append(f"- [`{f.stem}`]({rel.as_posix()}) — {LEGENDES.get(f.stem, '')}")
        L.append("")
    chemin = d / "SYNTHESE.md"
    chemin.write_text("\n".join(L), encoding="utf-8")
    return [chemin, *ecrits]
