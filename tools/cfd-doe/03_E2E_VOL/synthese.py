"""Écrit ``SORTIE/06_SYNTHESE/SYNTHESE.md`` : les chiffres clés de la chaîne et ses figures.

Tout est relu dans les CSV des étapes 2, 3 et 5 — rien n'est recalculé ni codé en dur —, donc
la synthèse suit le lot fourni. Les phrases d'interprétation sont conditionnelles (seuils
explicites) ; la lecture détaillée de chaque figure est dans ``LIRE_LES_RESULTATS.md``.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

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
    "02_mach_altitude": "Enveloppe Mach – altitude, couleur = pression dynamique q̄.",
    "03_incidence_mach": "Incidence totale contre Mach, un panneau par phase, couleur = q̄.",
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


def ecrire_synthese(ici: Path, sortie: Path) -> Path:
    d = sortie / "06_SYNTHESE"
    d.mkdir(parents=True, exist_ok=True)
    a, v, p2 = sortie / "02_ANALYSE", sortie / "03_DOMAINE_VOL", sortie / "05_PARTIE2"
    L: list[str] = ["# Synthèse — du lot de trajectoires au plan de calculs CFD", ""]
    L += [
        "Écrite par `executer_e2e.py` à partir des CSV des étapes ; comment lire chaque figure "
        "et quoi en conclure : [`LIRE_LES_RESULTATS.md`](../../LIRE_LES_RESULTATS.md).",
        "",
    ]

    # 1. Lot ---------------------------------------------------------------
    tirs = _lire(a / "par_tir.csv")
    scen = _lire(a / "par_scenario.csv")
    phases = _lire(a / "par_phase.csv")
    tranches = _lire(a / "tranches_alphat.csv")
    L += ["## 1. Le lot", ""]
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

    # 2. Domaine -----------------------------------------------------------
    comp = _lire(v / "comparaison.csv", "\t")
    L += ["## 2. Le domaine à calculer", ""]
    if comp:
        L += _table(
            ["description", "nœuds", "part du pavé"],
            [[c["methode"], _n(_f(c["noeuds"])), _pc(_f(c["part_pave"]), 2)] for c in comp],
        )
        pave = _f(comp[0]["noeuds"])
        masque = next((c for c in comp if c["methode"].startswith("masque")), None)
        if masque:
            L += [
                "",
                f"Le masque demande **{_n(_f(masque['noeuds']))} nœuds**, "
                f"{_n(pave / _f(masque['noeuds']))} fois moins que la grille complète.",
            ]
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

    # 3. Fiabilité ---------------------------------------------------------
    couv = _lire(v / "couverture.csv", "\t")
    marges = _lire(v / "marges.csv", "\t")
    sc = _lire(v / "scenarios.csv", "\t")
    hors = _lire(v / "hors_domaine.csv", "\t")
    L += ["## 3. Le domaine couvrira-t-il un tir qu'on n'a pas encore vu ?", ""]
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
            "Chaque scénario tenu à l'écart, rejoué sur le domaine appris sur les autres :",
            "",
            *_table(
                ["scénario", "instants couverts", "impulsion couverte", "nœuds en propre"],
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
        L += [
            "",
            f"Le scénario le moins couvert par les autres est **{pire['scenario']}** : "
            "c'est lui qui élargit le plus le domaine ; un scénario nouveau qui lui "
            "ressemble est le plus susceptible d'en sortir.",
        ]
    if hors:
        lot = [h for h in hors if h.get("source", "").startswith("lot")]
        L.append("")
        L.append(
            f"- Instants **du lot** hors domaine : {len(lot)} "
            + (
                "(aucun : tout instant du lot est interpolé sans extrapolation)."
                if not lot
                else "— voir `03_DOMAINE_VOL/hors_domaine.csv`."
            )
        )
    L.append("")

    # 4. DOE ---------------------------------------------------------------
    L += ["## 4. Le plan de calculs", ""]
    doe = p2 / "doe.csv"
    if doe.is_file():
        n = sum(1 for _ in doe.open(encoding="utf-8")) - 1
        L.append(
            f"- `05_PARTIE2/doe.csv` : **{_n(n)} calculs** (tout le masque, séparateur tabulation)."
        )
    for sous in sorted(p2.glob("NIVEAU_*/doe.csv")):
        n = sum(1 for _ in sous.open(encoding="utf-8")) - 1
        L.append(
            f"- `05_PARTIE2/{sous.parent.name}/doe.csv` : {_n(n)} calculs, le sous-ensemble "
            f"« {sous.parent.name.removeprefix('NIVEAU_').lower()} » (haute fidélité)."
        )
    L.append(
        "- Chaque ligne : Mach, paramètres croisés (NPR…), angles et braquages du repère de "
        "calcul, et leur équivalent dans le repère du code (alpha, beta, DM, DN)."
    )
    L.append("")

    # 5. Figures -----------------------------------------------------------
    L += ["## 5. Figures (SVG ; PDF et PNG à côté)", ""]
    for titre, dossier in (
        ("Analyse des trajectoires", a / "FIGURES"),
        ("Domaine de vol", v / "FIGURES"),
        ("Partie 1", sortie / "04_PARTIE1" / "FIGURES"),
    ):
        figs = _figures(dossier, d)
        if not figs:
            continue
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
    L += ["Classeur de revue : [`03_DOMAINE_VOL/revue.xlsx`](../03_DOMAINE_VOL/revue.xlsx).", ""]

    chemin = d / "SYNTHESE.md"
    chemin.write_text("\n".join(L), encoding="utf-8")
    return chemin
