"""Le test 05 lui-même : lois de construction des dispersions et réponse du modèle.

Appelé par ``05_DISPERSION/05_dispersion.py`` ; tout ce qui se règle est dans
``dispersion_modele.py``. Bâti sur cfd-dispersion (tirage, validation
statistique, loi combinée, figures) : le paquet cfd_validation n'en dépend pas.

Six contrôles, du tirage à la grandeur délivrée :

====  ==============================  ===============================================
C1    lois tirées                     les (B, F) du lot suivent les lois (``lois_dispersion.yaml``)
                                      (support, moyenne, écart-type, forme ; Šidák)
C2    lois appliquées                 les (B, F) que le code applique *vraiment*,
                                      identifiés sur ses sondes, suivent les lois (``lois_dispersion.yaml``)
C3    identification = tirage         ces (B, F) identifiés sont ceux qu'on a tirés
C4    réponse, appel par appel        ``dispersée = B + F · nominale`` (au bit près)
C5    loi de la grandeur délivrée     à chaque point de vol, la dispersée suit la loi
                                      combinée de B + F · nominale (exacte, OpenTURNS)
C6    tirage neutre, nominal stable   le tirage neutre ne change aucune sortie ; la
                                      nominale ne dépend pas du tirage

Les deux sondes de chaque coefficient (``dispersion_modele.SONDES``) encadrent la
dispersion : la **nominale**, juste avant (``valid_dsp_<c>_nom``), et la
**dispersée**, juste après (``valid_dsp_<c>``). La nominale n'est pas forcément la
valeur lue dans la table — un calcul peut s'intercaler — et c'est elle, pas la
table, qui sert de référence.
====  ==============================  ===============================================

C1 juge le tirage, C4 le code, C2/C3/C5 la chaîne entière. Ce que chaque faute
fait tomber, vérifié par les tests de cfd-validation :

- ``ET`` (demi-étendue) pris pour un écart-type au tirage : C1, C2 et C5 ;
- B appliqué après F, ``F·(B + c)`` : C2, C3 et C4 ;
- un argument d'AERDSP branché sur le mauvais coefficient : C2 à C5 ;
- la dispersion appliquée avant la sonde nominale : C2, C3, C4 et C6.

En plus, sans verdict : les **polaires dispersées** (``polaires_dispersion.py``),
les polaires du test 03 de chaque table dispersée avec le faisceau des tirages
et l'enveloppe de la loi — la dispersion vue sur tout le domaine des tables, et
non plus en quatre points de vol.

Pièces : ``RESULTATS/*.csv``, ``FIGURES/`` (synthèses, histogrammes par point de
vol, quelques tirages, ``POLAIRES/``), ``resume.json`` (``controles[]``, lu par
``recapituler.py``), ``dispersion.log`` (le rapport, puis le SHA-256 de chaque
autre pièce).
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import dispersion_modele as cfg
import numpy as np
import pandas as pd

COMPOSANTES = ("Biais", "FE")
Alignement = Literal["left", "center", "right"]


@dataclass
class Controle:
    """Un contrôle : ce qu'il vérifie, combien d'évaluations, combien d'échecs, le détail."""

    code: str
    nom: str
    description: str
    points: int
    echecs: int
    detail: pd.DataFrame = field(repr=False)

    @property
    def conforme(self) -> bool:
        return self.points > 0 and self.echecs == 0


class _LoiDelivree:
    """La loi combinée de cfd-dispersion, avec son support exact (convention linéaire).

    ``valider`` veut un ``support()`` : celui de B + F · c se déduit des
    supports de B et de F, ce que la distribution OpenTURNS (``getRange``, une
    plage numérique) ne dit pas pour une gaussienne.
    """

    def __init__(self, combinee: Any, support: tuple[float, float]) -> None:
        self.combinee = combinee
        self._support = support

    @property
    def distribution(self) -> Any:
        return self.combinee.distribution

    @property
    def M_theorique(self) -> float:
        return float(self.combinee.M_theorique)

    @property
    def ET_theorique(self) -> float:
        return float(self.combinee.ET_theorique)

    @property
    def est_degeneree(self) -> bool:
        return bool(self.combinee.est_degeneree)

    def support(self) -> tuple[float, float]:
        return self._support


# --------------------------------------------------------------------------
# Appels
# --------------------------------------------------------------------------


def points_de_vol() -> pd.DataFrame:
    """Les points de vol de la config, une colonne ``pdv`` en tête."""
    return pd.DataFrame([{"pdv": nom, **point} for nom, point in cfg.POINTS_DE_VOL.items()])


def _egal(a: pd.Series, b: pd.Series) -> np.ndarray:
    """Égalité valeur à valeur, NaN égal à NaN (une sonde non atteinte des deux côtés)."""
    x, y = a.to_numpy(dtype=float), b.to_numpy(dtype=float)
    return np.asarray((x == y) | (np.isnan(x) & np.isnan(y)), dtype=bool)


def _ulp(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distance en ULP entre deux doubles (même ordre que les entiers signés)."""
    def cle(x: np.ndarray) -> np.ndarray:
        i = x.astype(np.float64).view(np.int64)
        return np.where(i < 0, np.int64(-(2**63)) - i, i)
    with np.errstate(over="ignore"):
        return np.asarray(np.abs(cle(a) - cle(b)), dtype=float)


# --------------------------------------------------------------------------
# Contrôles
# --------------------------------------------------------------------------


def _controle_verdicts(code: str, nom: str, description: str, verdicts: pd.DataFrame) -> Controle:
    return Controle(code, nom, description, len(verdicts), int((~verdicts["valide"].astype(bool)).sum()), verdicts)


def _identifier(appels: pd.DataFrame) -> pd.DataFrame:
    """(B, F) effectivement appliqués, tirage par tirage : moindres carrés de dsp = B + F·nom sur les points de vol."""
    lignes = []
    for numero in sorted(int(n) for n in appels["tirage"].unique()):
        groupe = appels[appels["tirage"] == numero]
        ligne: dict[str, Any] = {"tirage": numero}
        for coeff, (arg_b, _) in cfg.DISPERSION.items():
            nom_col, dsp_col = cfg.SONDES[coeff]
            nom = groupe[nom_col].to_numpy(dtype=float)
            dsp = groupe[dsp_col].to_numpy(dtype=float)
            if arg_b is None:  # facteur seul : dsp = F · nom
                f = float(nom @ dsp / (nom @ nom))
                b = 0.0
            else:
                a = np.column_stack([np.ones_like(nom), nom])
                b, f = (float(v) for v in np.linalg.lstsq(a, dsp, rcond=None)[0])
            ligne[f"{coeff}_Biais"] = b
            ligne[f"{coeff}_FE"] = f
            ligne[f"{coeff}_residu"] = float(np.max(np.abs(dsp - (b + f * nom))))
        lignes.append(ligne)
    return pd.DataFrame(lignes)


def _conditionnement(neutre: pd.DataFrame) -> list[str]:
    """Ce qui empêche d'identifier (B, F) : une sonde nominale non atteinte, nulle, ou constante sur les points."""
    problemes = []
    for coeff, (arg_b, _) in cfg.DISPERSION.items():
        tab = neutre[cfg.SONDES[coeff][0]].to_numpy(dtype=float)
        if np.isnan(tab).any():
            problemes.append(f"{coeff} : sonde {cfg.SONDES[coeff][0]} non atteinte en "
                             f"{', '.join(neutre.loc[np.isnan(tab), 'pdv'])}")
        elif not np.any(tab != 0.0):
            problemes.append(f"{coeff} : valeur nominale nulle à tous les points de vol")
        elif arg_b is not None and np.ptp(tab) == 0.0:
            problemes.append(f"{coeff} : même valeur nominale à tous les points de vol (B et F inséparables)")
    if len(neutre) < 2:
        problemes.append("au moins deux points de vol sont nécessaires")
    return problemes


def _verifier_sondes(sortie: pd.DataFrame) -> None:
    """Toutes les sondes de ``dispersion_modele.SONDES`` dans la sortie du code, sinon une erreur qui les nomme."""
    absentes = {c: [n for n in paire if n not in sortie.columns] for c, paire in cfg.SONDES.items()}
    absentes = {c: noms for c, noms in absentes.items() if noms}
    if absentes:
        presentes = sorted(c for c in sortie.columns if c.startswith("valid_"))
        detail = "; ".join(f"{c} : {', '.join(noms)}" for c, noms in absentes.items())
        raise ValueError(
            f"sondes de dispersion absentes de la sortie du code — {detail}.\n"
            f"  Attendues : dispersion_modele.SONDES (nominale juste avant la dispersion, puis dispersée).\n"
            f"  Sondes que le code rend : {', '.join(presentes) or 'aucune'}")


def executer(
    modele: Any,
    *,
    sortie: Path,
    identifiant: str,
    scenario: str,
    metadonnees: Mapping[str, str],
    n_tirages: int = cfg.N_TIRAGES,
    graine: int = cfg.GRAINE,
    methode: str = cfg.METHODE,
    figures: bool = True,
    jobs: int = -1,
    polaires: bool = True,
    n_polaires: int = cfg.N_POLAIRES,
    lois_de_tirage: Mapping[str, Mapping[str, float]] | None = None,
    alterer: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
) -> bool:
    """Le test entier ; rend True si conforme. Les pièces vont dans ``sortie`` (vidé d'abord).

    ``lois_de_tirage`` et ``alterer`` ne servent qu'à la démonstration
    (``VALIDATION/05_DISPERSION``, option ``--defaut``) : tirer dans d'autres lois
    que celles déclarées, ou modifier les sorties du code. Le script de production
    ne les passe jamais.

    ``polaires`` : les polaires dispersées (``n_polaires`` tirages par faisceau), leurs
    chiffres dans le rapport et, avec ``figures``, leurs figures sous ``FIGURES/POLAIRES``.
    """
    import cfd_dispersion as cd
    import openturns as ot
    from cfd_dispersion.core.validation import alpha_corrige
    from rich.console import Console
    from rich.table import Table

    ot.Log.Show(ot.Log.ERROR)  # pas les avertissements de quantiles de queue (loi combinée gaussienne)

    if sortie.exists():
        shutil.rmtree(sortie)
    (sortie / "RESULTATS").mkdir(parents=True)
    console = Console(record=True, width=120, highlight=False)
    debut = datetime.now(timezone.utc)

    lois = cd.charger_lois(cfg.DICT_LAW, correlation=cfg.CORRELATION)
    lois_tirees = lois if lois_de_tirage is None else cd.charger_lois({c: dict(v) for c, v in lois_de_tirage.items()})
    lot = cd.tirer_lot(lois_tirees, n_tirages, graine=graine, convention_=cfg.CONVENTION, methode=methode)
    par_numero = {t.numero: t for t in lot}
    pdv = points_de_vol()

    # -- en-tête ------------------------------------------------------------
    console.print(f"[bold]{identifiant} — dispersions du modèle aéro[/]  ({scenario})")
    for cle, valeur in metadonnees.items():
        console.print(f"  {cle:<12s} {valeur}")
    console.print(f"  {'convention':<12s} {cfg.CONVENTION} : {cd.convention(cfg.CONVENTION).formule}")
    console.print(f"  {'lot':<12s} {n_tirages} tirages, {methode}, graine {graine} — "
                  f"{len(pdv)} points de vol, {n_tirages * len(pdv)} appels")
    table = Table(title=f"Lois ({cfg.FICHIER_LOIS.name}) — ET est une demi-étendue", title_justify="left")
    for col in ("coeff", "arguments", "biais", "facteur"):
        table.add_column(col)
    for coeff, loi in lois.items():
        arg_b, arg_f = cfg.DISPERSION[coeff]
        table.add_row(coeff, f"{arg_b or '—'}, {arg_f}", loi.biais.label, loi.fe.label)
    console.print(table)

    # -- appels -------------------------------------------------------------
    # sans n_tirage : les valeurs par défaut du modèle ; neutre : le tirage neutre de cfd-dispersion,
    # posé explicitement dans les arguments ; appels : chaque point × chaque tirage du lot
    sans = modele.calcul_aero_elementaire(pdv)
    _verifier_sondes(sans)
    colonnes_neutres = modele.colonnes_du_tirage(cd.tirage_neutre(lois, convention_=cfg.CONVENTION))
    neutre = modele.calcul_aero_elementaire(pdv.assign(**colonnes_neutres, tirage=0))
    plan = pd.concat([pdv.assign(**modele.colonnes_du_tirage(t), tirage=t.numero) for t in lot], ignore_index=True)
    appels = modele.calcul_aero_elementaire(plan)
    if alterer is not None:
        appels = alterer(appels)
    problemes = _conditionnement(neutre)
    if problemes:
        raise ValueError("points de vol mal choisis (dispersion_modele.POINTS_DE_VOL) :\n  "
                         + "\n  ".join(problemes))

    m_lois = len(lois) * len(COMPOSANTES)

    # -- C1 : lois tirées -----------------------------------------------------
    tirages = cd.tableau_des_tirages(lot)
    tirages.insert(0, "tirage", [t.numero for t in lot])
    v1 = cd.valider_lot(tirages, lois, unique_par=("tirage",), alpha=cfg.ALPHA)
    c1 = _controle_verdicts("C1", "lois tirées",
                            "les biais et facteurs du lot suivent les lois", v1)

    # -- C2, C3 : lois appliquées, identifiées sur les sondes ------------------
    identifies = _identifier(appels)
    v2 = cd.valider_lot(identifies[["tirage", *tirages.columns[1:]]], lois, unique_par=("tirage",), alpha=cfg.ALPHA)
    c2 = _controle_verdicts("C2", "lois appliquées",
                            "les (B, F) identifiés sur les sondes du code suivent les lois", v2)
    lignes3 = []
    for coeff in lois:
        echelle = float(np.nanmax(np.abs(neutre[cfg.SONDES[coeff][0]])))
        for comp in COMPOSANTES:
            tire = tirages[f"{coeff}_{comp}"].to_numpy()
            ident = identifies[f"{coeff}_{comp}"].to_numpy()
            # un biais se compare à l'échelle du coefficient, un facteur à 1
            ecart = np.abs(ident - tire) / (echelle if comp == "Biais" else 1.0)
            lignes3.append({"coefficient": coeff, "composante": comp, "n": len(tire),
                            "ecart_relatif_max": float(np.max(ecart)),
                            "echecs": int(np.count_nonzero(~(ecart <= cfg.IDENTIFICATION_RTOL)))})
    d3 = pd.DataFrame(lignes3)
    c3 = Controle("C3", "identifiés = tirés",
                  f"les (B, F) que le code applique sont ceux tirés (écart relatif ≤ {cfg.IDENTIFICATION_RTOL:g})",
                  int(d3["n"].sum()), int(d3["echecs"].sum()), d3)

    # -- C4 : réponse appel par appel ----------------------------------------
    rtol, atol = float(cfg.REPONSE["rtol"]), float(cfg.REPONSE["atol"])
    lignes4 = []
    for coeff, (arg_b, _) in cfg.DISPERSION.items():
        nom_col, dsp_col = cfg.SONDES[coeff]
        b = np.array([par_numero[n][coeff]["Biais"] for n in appels["tirage"]]) if arg_b else 0.0
        f = np.array([par_numero[n][coeff]["FE"] for n in appels["tirage"]])
        attendu = b + f * appels[nom_col].to_numpy(dtype=float)
        code_ = appels[dsp_col].to_numpy(dtype=float)
        ok = np.abs(code_ - attendu) <= atol + rtol * np.abs(attendu)
        ulp = _ulp(code_, attendu)
        lignes4.append({"coefficient": coeff, "n": len(code_), "identiques": int(np.count_nonzero(code_ == attendu)),
                        "ulp_max": float(np.nanmax(ulp)), "ecart_max": float(np.nanmax(np.abs(code_ - attendu))),
                        "echecs": int(np.count_nonzero(~ok))})
    d4 = pd.DataFrame(lignes4)
    c4 = Controle("C4", "réponse au tirage",
                  f"dispersée = B + F·nominale à chaque appel (rtol {rtol:g}, atol {atol:g})",
                  int(d4["n"].sum()), int(d4["echecs"].sum()), d4)

    # -- C5 : loi de la grandeur délivrée --------------------------------------
    m5 = len(pdv) * len(lois)
    alpha5 = alpha_corrige(cfg.ALPHA, m5, "sidak")
    lignes5 = []
    for _, point in neutre.iterrows():
        sous = appels[appels["pdv"] == point["pdv"]]
        for coeff, loi in lois.items():
            nom_col, dsp_col = cfg.SONDES[coeff]
            nominal = float(point[nom_col])
            b0, b1 = loi.biais.support()
            f0, f1 = loi.fe.support()
            extremes = [f0 * nominal, f1 * nominal]
            combinee = cd.loi_combinee(loi, nominal, convention_=cfg.CONVENTION)
            delivree = _LoiDelivree(combinee, (b0 + min(extremes), b1 + max(extremes)))
            v = cd.valider(sous[dsp_col].to_numpy(dtype=float), delivree, coefficient=coeff,
                           composante="délivré", alpha=alpha5)
            lignes5.append({"pdv": point["pdv"], "nominal": nominal, "exacte": bool(combinee.exacte), **v.vers_dict()})
    v5 = pd.DataFrame(lignes5)
    c5 = _controle_verdicts("C5", "loi délivrée",
                            "à chaque point de vol, la dispersée suit la loi combinée de B + F·nominale", v5)

    # -- C6 : neutre et nominal --------------------------------------------------
    sorties = list(modele.colonnes_sortie)
    lignes6 = [{"verification": f"tirage neutre = sans tirage : {s}", "n": len(pdv),
                "echecs": int(np.count_nonzero(~_egal(neutre[s], sans[s])))} for s in sorties]
    for coeff in lois:
        nom_col = cfg.SONDES[coeff][0]
        attendu = appels["pdv"].map(dict(zip(neutre["pdv"], neutre[nom_col])))
        lignes6.append({"verification": f"{nom_col} indépendant du tirage", "n": len(appels),
                        "echecs": int(np.count_nonzero(~_egal(appels[nom_col], attendu)))})
    d6 = pd.DataFrame(lignes6)
    c6 = Controle("C6", "neutre, nominal stable",
                  "le tirage neutre ne change aucune sortie ; la nominale ne dépend pas du tirage",
                  int(d6["n"].sum()), int(d6["echecs"].sum()), d6)

    controles = [c1, c2, c3, c4, c5, c6]
    conforme = all(c.conforme for c in controles)

    # -- polaires dispersées (sans verdict) -------------------------------------
    import polaires_dispersion

    dispersees = (polaires_dispersion.calculer(modele, lot, lois, n_tirages=min(n_polaires, len(lot)), alterer=alterer)
                  if polaires else [])
    faisceaux = pd.DataFrame([polaires_dispersion.chiffres(p, lois[p.coefficient]) for p in dispersees])

    # -- rapport ------------------------------------------------------------
    console.print()
    t12 = Table(title=f"C1 lois tirées / C2 lois appliquées par le code — {n_tirages} tirages, "
                      f"α = {cfg.ALPHA:g} global (Šidák sur {m_lois})", title_justify="left")
    colonnes12: tuple[tuple[str, Alignement], ...] = (
        ("coeff", "left"), ("comp.", "left"), ("loi", "left"), ("M", "right"), ("σ loi", "right"),
        ("σ tiré", "right"), ("σ appliqué", "right"), ("p KS tiré", "right"), ("p KS appliqué", "right"),
        ("C1", "center"), ("C2", "center"))
    for col, just in colonnes12:
        t12.add_column(col, justify=just)
    for (_, r1), (_, r2) in zip(v1.iterrows(), v2.iterrows()):
        loi = lois[r1["coefficient"]].composante(r1["composante"])
        t12.add_row(r1["coefficient"], r1["composante"], loi.label, f"{r1['M_theorique']:.4g}",
                    f"{r1['ET_theorique']:.4g}", f"{r1['ET_empirique']:.4g}", f"{r2['ET_empirique']:.4g}",
                    "—" if pd.isna(r1["ks_p"]) else f"{r1['ks_p']:.3f}",
                    "—" if pd.isna(r2["ks_p"]) else f"{r2['ks_p']:.3f}",
                    "ok" if r1["valide"] else f"[red]✗ {r1['motif']}[/]",
                    "ok" if r2["valide"] else f"[red]✗ {r2['motif']}[/]")
    console.print(t12)
    console.print("  σ appliqué : sur les (B, F) identifiés par moindres carrés de dispersée = B + F·nominale "
                  f"aux {len(pdv)} points de vol, tirage par tirage")
    t4 = Table(title="C4 — réponse : dispersée contre B + F·nominale", title_justify="left")
    for col in ("coeff", "appels", "identiques", "ULP max", "écart max", "échecs"):
        t4.add_column(col, justify="right")
    for _, r in d4.iterrows():
        t4.add_row(r["coefficient"], str(r["n"]), str(r["identiques"]), f"{r['ulp_max']:.0f}",
                   f"{r['ecart_max']:.3g}", str(r["echecs"]))
    console.print(t4)
    console.print(f"  justification de la tolérance : {cfg.REPONSE['justification']}")
    t5 = Table(title=f"C5 — loi délivrée (KS à α = {alpha5:.2g} par test, Šidák sur {m5})", title_justify="left")
    for col in ("pdv", *lois):
        t5.add_column(col, justify="center")
    for nom_pdv, groupe in v5.groupby("pdv", sort=False):
        cases = dict(zip(groupe["coefficient"], groupe["valide"]))
        motifs = dict(zip(groupe["coefficient"], groupe["motif"]))
        t5.add_row(str(nom_pdv), *("ok" if cases[c] else f"✗ {motifs[c]}" for c in lois))
    console.print(t5)
    for c in (c3, c6):
        en_echec = c.detail[c.detail["echecs"] > 0]
        for _, r in en_echec.iterrows():
            console.print(f"  ✗ {c.code} {r.get('verification', r.get('coefficient', ''))} "
                          f"{r.get('composante', '')} : {r['echecs']}/{r['n']}")

    if dispersees:
        _rendre_faisceaux(console, faisceaux, dispersees[0].valeurs.shape[0])

    bilan = Table(title="Bilan", title_justify="left")
    colonnes_bilan: tuple[tuple[str, Alignement], ...] = (
        ("", "left"), ("contrôle", "left"), ("évaluations", "right"), ("échecs", "right"), ("verdict", "left"))
    for col, just in colonnes_bilan:
        bilan.add_column(col, justify=just)
    for c in controles:
        bilan.add_row(c.code, c.description, str(c.points), str(c.echecs),
                      "conforme" if c.conforme else "[red]NON CONFORME[/]")
    console.print(bilan)
    console.print(f"[bold]Verdict {identifiant} : {'CONFORME' if conforme else 'NON CONFORME'}[/] — "
                  f"{sum(c.conforme for c in controles)}/{len(controles)} contrôles")

    # -- pièces -------------------------------------------------------------
    res = sortie / "RESULTATS"
    tirages.to_csv(res / "tirages.csv", index=False)
    appels.to_csv(res / "appels.csv", index=False)
    identifies.to_csv(res / "identifies.csv", index=False)
    for c, fichier in ((c1, "C1_lois_tirees"), (c2, "C2_lois_appliquees"), (c3, "C3_identification"),
                       (c4, "C4_reponse"), (c5, "C5_loi_delivree"), (c6, "C6_neutre_nominal")):
        c.detail.to_csv(res / f"{fichier}.csv", index=False)
    if dispersees:
        faisceaux.to_csv(res / "polaires_faisceaux.csv", index=False)

    if figures:
        _figures(sortie / "FIGURES", lois, v1, v2, v5, _tableau_plat(modele, appels), neutre, jobs)
        if dispersees:
            polaires_dispersion.tracer(dispersees, lois, sortie / "FIGURES" / "POLAIRES", n_jobs=jobs)

    resume = {
        "identifiant": identifiant,
        "scenario": scenario,
        "conforme": conforme,
        "points": len(appels),
        "tirages": n_tirages,
        "graine": graine,
        "methode": methode,
        "controles": [{"nom": f"{c.code} {c.nom}", "description": c.description, "points": c.points,
                       "echecs": c.echecs, "conforme": c.conforme} for c in controles],
        "polaires": {"tirages": int(dispersees[0].valeurs.shape[0]) if dispersees else 0,
                     "polaires": len(dispersees),
                     "hors_support": int(faisceaux["hors_support"].sum()) if dispersees else 0},
        "debut": debut.isoformat(timespec="seconds"),
    }
    (sortie / "resume.json").write_text(json.dumps(resume, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    journal = console.export_text(styles=False)
    empreintes = sorted(p for p in sortie.rglob("*") if p.is_file())
    lignes = [journal.rstrip(), "", "Pièces (SHA-256) :"]
    for p in empreintes:
        lignes.append(f"  {hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(sortie)}")
    (sortie / "dispersion.log").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print(f"pièces : {sortie}")
    return conforme


def _rendre_faisceaux(console: Any, faisceaux: pd.DataFrame, n_tirages: int) -> None:
    """Les chiffres des faisceaux, une ligne par polaire : indicatifs, sans verdict."""
    from rich.table import Table

    t = Table(title=f"Polaires dispersées — faisceau de {n_tirages} tirages contre la loi (indicatif, sans verdict)",
              title_justify="left")
    for col in ("table", "abscisse", "courbes", "valeurs", "hors support", "|z| max",
                "±1σ obtenu", "±1σ attendu", "±2σ obtenu", "±2σ attendu"):
        t.add_column(col, justify="left" if col in ("table", "abscisse") else "right")
    for _, r in faisceaux.iterrows():
        hors = str(r["hors_support"]) if r["hors_support"] == 0 else f"[red]{r['hors_support']}[/]"
        t.add_row(r["table"], r["abscisse"], str(r["courbes"]), str(r["valeurs"]), hors, f"{r['z_max']:.2f}",
                  *(f"{100 * r[c]:.1f} %" for c in ("dans_1sigma", "attendu_1sigma", "dans_2sigma", "attendu_2sigma")))
    console.print(t)
    console.print("  hors support : valeurs dispersées hors du support exact de B + F·c (aucune n'est possible) ;\n"
                  "  ±kσ : part des valeurs à moins de kσ de la moyenne de la loi, contre la part que la loi donne\n"
                  "  aux mêmes points — les points d'une courbe partagent leur tirage : l'effectif est le nombre\n"
                  "  de tirages, d'où des écarts de quelques % sans portée. Figures : FIGURES/POLAIRES/.")


def _tableau_plat(modele: Any, appels: pd.DataFrame) -> pd.DataFrame:
    """La forme de cfd-dispersion : arguments de AERDSP renommés ``<c>_Biais`` / ``<c>_FE``
    (``ModeleAero.vers_cfd_dispersion``), ``<c>`` = la dispersée et ``<c>_nominal`` = la nominale,
    lues dans **les sondes de** ``dispersion_modele.SONDES`` — celles que les contrôles ont jugées."""
    plat: pd.DataFrame = modele.vers_cfd_dispersion(appels, sondes=False)
    for coeff, (nom_col, dsp_col) in cfg.SONDES.items():
        plat[coeff] = appels[dsp_col]
        plat[f"{coeff}_nominal"] = appels[nom_col]
    return plat


def _figures(dossier: Path, lois: Any, v1: pd.DataFrame, v2: pd.DataFrame, v5: pd.DataFrame,
             plat: pd.DataFrame, neutre: pd.DataFrame, jobs: int) -> None:
    """Synthèses des verdicts, histogrammes par point de vol, quelques tirages."""
    import matplotlib
    matplotlib.use("Agg")
    import cfd_dispersion as cd
    import matplotlib.pyplot as plt

    dossier.mkdir(parents=True, exist_ok=True)
    # un damier par question : rangée « tirées » (C1) contre « appliquées » (C2) ; un point de vol par rangée (C5)
    lois_12 = pd.concat([v1.assign(lot="tirées (C1)"), v2.assign(lot="appliquées par le code (C2)")],
                        ignore_index=True)
    cols = ["coefficient", "composante", "valide", "motif"]
    for verdicts, nom, titre in ((lois_12[["lot", *cols]], "01_lois", "Lois de construction : tirées et appliquées"),
                                 (v5[["pdv", *cols]], "02_loi_delivree",
                                  "C5 — loi de la grandeur délivrée, par point de vol")):
        fig, _ = cd.figure_synthese(verdicts, titre_=titre)
        cd.enregistrer(fig, dossier / nom, formats=("svg",))
        plt.close(fig)

    # Le tableau plat de cfd-dispersion (_tableau_plat) : <c>_Biais, <c>_FE
    # (les arguments de AERDSP renommés), <c> = valeur dispersée sondée, <c>_nominal = valeur
    # lue dans la table ; les seules colonnes utiles aux figures.
    plat = plat[["pdv", "tirage", *(f"{c}{s}" for c in lois for s in ("_Biais", "_FE", "", "_nominal"))]]
    pdv = {"pdv": {"values": list(neutre["pdv"]), "label": "point", "save_name": "PDV", "unit": ""}}
    commun = {"points_de_vol": pdv, "lois": lois, "convention_": cfg.CONVENTION, "formats": ("svg",),
              "n_jobs": jobs, "rapport": False}
    cd.figures_histogramme_par_pdv(plat, racine=dossier / "HISTOGRAMMES", matrice=False, **commun)
    cd.figures_tirage_par_pdv(plat, racine=dossier / "TIRAGES", max_tirages=2, par_coefficient=False, **commun)
