"""Comparer ce modèle (la référence) à d'autres dossiers MODELE_AERO, chacun avec son ``vehicule.yaml``.

Rien n'est recalculé autrement que d'habitude : chaque modèle a son ``Atelier`` complet, avec ses
domaines, ses butées, son équilibrage. ``Atelier.traces`` garde les arguments de chaque famille de
courbes ou de cartes ; ``Comparaison`` réunit celles de même nom, **une source par modèle**, et les
rend au même ``batch_plot``, une configuration de masse à la fois.

Trois préalables, sans lesquels un écart ne voudrait rien dire :

- **mêmes grilles, même type de trajectoire** : ceux de la référence ;
- **mêmes lref et sref** : les coefficients des autres modèles sont convertis (``convertir``) ;
- les données hors aéro de chacun (masses, CDG, butées) restent les siennes, sauf
  ``donnees: reference``. Ce qui diffère est listé (``differences``) : un CDG déplacé change Cm autant
  qu'une table.

Les écarts (``chiffrer``) sont mesurés aux points communs, où les deux modèles sont dans leur domaine et,
s'il y a lieu, équilibrés. Une famille dont l'abscisse est un résultat (δm_eq, nz_eq) n'en a pas.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import entete as en
from . import habillage as hb
from . import specs as sp
from .aero import NOMS, Aero
from .modele import ErreurModele, Source, charger_source, depuis_dossier
from .silence import BAVARD, Silence
from .vehicule import Avertissements, ErreurVehicule, Vehicule, lire_vehicule

DOSSIER = "COMPARAISON"
SITE = "COMPARAISON.html"
DONNEES = ("propres", "reference")
CARTE_IDENTITE = "CARACTERISTIQUE_MODELE"
#: Sections comparées ; A (l'identité) est remplacée par la liste de ce qui diffère.
SECTIONS = "BCDEFGHIJ"
#: En dessous, en fraction de la plus grande valeur, deux modèles sont dits identiques.
IDENTIQUE = 1e-9
#: Un écart plus petit n'est que l'arrondi d'une valeur nulle (toutes les grandeurs sont bien au-dessus).
ARRONDI = 1e-12

#: Ce qu'un coefficient doit à ses références : exposants de (sref, lref) dans l'effort qu'il donne.
EXPOSANTS = {
    **dict.fromkeys(("CA", "CN", "CY", "CA_tot", "CN_tot", "CY_tot"), (1, 0)),
    **dict.fromkeys(("CYr", "CNq", "Cl", "Cm", "Cn", "Cl_tot", "Cm_tot", "Cn_tot"), (1, 1)),
    **dict.fromkeys(("Clp", "Cmq", "Cnr", "Cmap", "Cnbp"), (1, 2)),
}


# -- déclaration ---------------------------------------------------------------------


@dataclass(frozen=True)
class Declaration:
    """Un modèle à comparer, tel que demandé : où il est, et le nom de ses configurations."""

    nom: str | None
    chemin: Path
    vehicule: Path | None = None
    #: configuration de la référence → nom de la même dans ce modèle
    configurations: dict[str, str] = field(default_factory=dict)


def lire_declarations(bloc: Any, racine: Path, demandes: Sequence[str] | None = None) -> tuple[list[Declaration], str, str | None]:
    """``(modèles, donnees, nom de la référence)``, d'après la section ``comparaison`` et ``--comparer``.

    ``demandes`` (``[NOM=]DOSSIER``, relatifs au dossier courant) remplace la liste du YAML, dont les
    chemins partent de ``racine``, son dossier.
    """
    bloc = bloc or {}
    if not isinstance(bloc, Mapping):
        raise ErreurVehicule("comparaison : un dictionnaire est attendu (modeles, donnees, reference)")
    inconnues = sorted(set(map(str, bloc)) - {"modeles", "donnees", "reference"})
    if inconnues:
        raise ErreurVehicule(f"comparaison : clé(s) inconnue(s) {', '.join(inconnues)} (connues : modeles, donnees, reference)")
    donnees = str(bloc.get("donnees") or DONNEES[0])
    if donnees not in DONNEES:
        raise ErreurVehicule(f"comparaison.donnees = {donnees!r} : {' ou '.join(DONNEES)} attendu")
    reference = None if bloc.get("reference") is None else nom_propre(str(bloc["reference"]))
    if demandes is not None:
        liste = []
        for texte in demandes:
            nom, egal, chemin = texte.partition("=")
            if not egal:
                nom, chemin = "", texte
            liste.append(Declaration(nom_propre(nom) if nom else None, _absolu(Path(chemin).expanduser())))
        return liste, donnees, reference
    modeles = bloc.get("modeles") or {}
    if isinstance(modeles, Mapping):
        paires = [(str(k), v) for k, v in modeles.items()]
    elif isinstance(modeles, list):
        paires = [("", v) for v in modeles]
    else:
        raise ErreurVehicule("comparaison.modeles : {NOM: dossier} ou une liste de dossiers est attendu")
    return [_declaration(nom, spec, racine) for nom, spec in paires], donnees, reference


def _declaration(nom: str, spec: Any, racine: Path) -> Declaration:
    quoi = f"comparaison.modeles.{nom}" if nom else "comparaison.modeles"
    if isinstance(spec, str):
        spec = {"dossier": spec}
    if not isinstance(spec, Mapping) or not (spec.get("dossier") or spec.get("vehicule")):
        raise ErreurVehicule(f"{quoi} : un dossier, ou {{dossier, vehicule, configurations}} est attendu")
    inconnues = sorted(set(map(str, spec)) - {"dossier", "vehicule", "configurations"})
    if inconnues:
        raise ErreurVehicule(f"{quoi} : clé(s) inconnue(s) {', '.join(inconnues)}")
    confs = spec.get("configurations") or {}
    if not isinstance(confs, Mapping):
        raise ErreurVehicule(f"{quoi}.configurations : {{configuration d'ici: son nom dans l'autre modèle}} est attendu")

    def chemin(cle: str) -> Path | None:
        return _absolu(racine / Path(str(spec[cle])).expanduser()) if spec.get(cle) else None

    vehicule = chemin("vehicule")
    dossier = chemin("dossier") or vehicule
    assert dossier is not None
    return Declaration(nom_propre(nom) if nom else None, dossier, vehicule, {str(k): str(v) for k, v in confs.items()})


def _absolu(p: Path) -> Path:
    """Absolu, les « .. » résolus, mais un lien garde son nom."""
    return Path(os.path.abspath(p))


def nom_propre(nom: str) -> str:
    """Un nom de modèle sert dans les légendes, les adresses du site et les CSV : ni virgule, ni « · »."""
    return re.sub(r"\s+", " ", re.sub(r"[,;·|=&#$]", " ", nom)).strip(" _") or "modèle"


def situer(d: Declaration) -> tuple[Path | None, Path | None]:
    """``(dossier MODELE_AERO, vehicule.yaml)`` derrière une déclaration ; l'un des deux peut manquer."""
    p, yaml = d.chemin, d.vehicule
    if yaml is not None and not yaml.is_file():
        raise ErreurModele(f"{yaml} introuvable")
    if p.is_file():
        if p.suffix not in (".yaml", ".yml"):
            raise ErreurModele(f"{p} : donner le dossier du modèle, ou son vehicule.yaml")
        yaml, p = yaml or p, p.parent
    if not p.is_dir():
        raise ErreurModele(f"{p} introuvable")
    if yaml is None:
        yaml = next((f for f in (p / CARTE_IDENTITE / "vehicule.yaml", p / "vehicule.yaml") if f.is_file()), None)
    dossier = next((x for x in (p, p.parent) if (x / "PYTHON").is_dir()), None)
    if dossier is None and yaml is None:
        raise ErreurModele(f"{p} : ni PYTHON/ ni {CARTE_IDENTITE}/vehicule.yaml — donner le dossier MODELE_AERO du modèle")
    return dossier, yaml


# -- références --------------------------------------------------------------------------


def convertir(source: Source, l_ref: float, s_ref: float) -> Source:
    """Le même modèle, ses coefficients rapportés à ``l_ref`` et ``s_ref``. Les efforts, eux, ne changent pas.

    Un moment vaut q·S·L·Cm : à effort égal, Cm' = Cm·(S·L)/(S'·L'). Un amortissement en moment, pris par
    vitesse réduite q·L/2V, emporte un L de plus. Les ``coefficients_en_plus`` ne sont pas touchés : leur
    définition n'est pas connue.
    """
    s, x = source.s_ref / s_ref, source.l_ref / l_ref
    if abs(s - 1.0) < 1e-12 and abs(x - 1.0) < 1e-12:
        return source
    facteurs = {c: s**a * x**b for c, (a, b) in EXPOSANTS.items()}

    def rapporter(brut: Any) -> Any:
        if not isinstance(brut, pd.DataFrame):
            return brut  # controler_forme le dira
        return brut.assign(**{c: pd.to_numeric(brut[c]) * k for c, k in facteurs.items() if c in brut.columns})

    nominale, dispersee = source.fonction, source.dispersee
    return replace(source, l_ref=l_ref, s_ref=s_ref, fonction=lambda df: rapporter(nominale(df)),
                   dispersee=None if dispersee is None else lambda df, n, graine: rapporter(dispersee(df, n, graine)))


# -- un modèle comparé ----------------------------------------------------------------------


@dataclass
class Modele:
    """Un modèle prêt à être comparé : son véhicule (grilles et trajectoire de la référence), ses appels."""

    nom: str
    v: Vehicule
    aero: Aero
    l_ref: float  # les siennes, avant conversion
    s_ref: float
    origine: str = ""
    atelier: Any = None


def charger(d: Declaration, ref: Modele, donnees: str, avertir: Callable[[str, str], None],
            controler: Callable[[Aero, Vehicule, Callable[[str, str], None]], bool],
            silence: Callable[[Mapping[str, Any]], Silence] = lambda _declare: BAVARD) -> Modele:
    """Charge et contrôle un modèle déclaré ; ``ErreurModele`` s'il ne peut pas être comparé.

    ``silence`` : d'après sa section ``modele``, ce qui entoure ses appels.
    """
    dossier, yaml = situer(d)
    try:
        v = lire_vehicule(yaml) if yaml is not None else replace(ref.v, modele={}, avertissements=Avertissements())
    except ErreurVehicule as erreur:
        raise ErreurModele(str(erreur)) from erreur
    if v.modele.get("source") is not None:
        source = charger_source(None, v.modele, yaml.parent if yaml is not None else None, silence(v.modele))
    elif dossier is not None:
        muet = silence(v.modele)
        with muet():
            source = depuis_dossier(dossier, v.modele)
        source.silence = muet
    else:
        raise ErreurModele(f"{yaml} : pas de section modele.source, et pas de PYTHON/ à côté")
    nom = d.nom or nom_propre(source.titre)
    # ses grilles et sa trajectoire ne servent pas : leurs avertissements non plus
    ignorees = {"etude", "trajectoire", "maquette", "configurations"} | ({"gouvernes", "structure", "propulsion"} if donnees == "reference" else set())
    for section, message in v.avertissements:
        if section not in ignorees and not (donnees == "reference" and section.startswith("configurations.")):
            avertir(f"{nom}, {section}", message)
    if yaml is None:
        avertir(nom, f"pas de {CARTE_IDENTITE}/vehicule.yaml : masses, CDG et butées de la référence")
    elif not v.configurations:
        avertir(nom, "aucune configuration de masse : celles de la référence sont prises")
    if donnees == "reference" or not v.configurations:
        v = replace(v, configurations=ref.v.configurations, butees=ref.v.butees, nz_max=ref.v.nz_max, propulsion=ref.v.propulsion)
    else:
        confs = {}
        for n in ref.v.configurations:
            sienne = d.configurations.get(n, n)
            if sienne in v.configurations:
                confs[n] = replace(v.configurations[sienne], nom=n)
            else:
                avertir(nom, f"pas de configuration « {sienne} » : rien à comparer en {n} (connues : {', '.join(v.configurations)} ; "
                             "comparaison.modeles.<NOM>.configurations les fait correspondre)")
        if not confs:
            raise ErreurModele("aucune configuration commune avec la référence")
        v = replace(v, configurations=confs)
    v = replace(v, grilles=ref.v.grilles, trajectoire=ref.v.trajectoire)
    machs = (float(v.grilles.mach[0]), float(v.grilles.mach[-1]))
    def dire(_section: str, message: str) -> None:
        avertir(nom, message)

    if not controler(Aero(source, machs, dire), v, dire):
        raise ErreurModele("ne respecte pas la forme standard (voir INTERFACE.md) : ses écarts ne voudraient rien dire")
    l_ref, s_ref = source.l_ref, source.s_ref
    converti = convertir(source, ref.aero.l_ref, ref.aero.s_ref)
    if converti is not source:
        avertir(nom, f"coefficients rapportés à lref = {ref.aero.l_ref:g} m et sref = {ref.aero.s_ref:g} m² (les siens : {l_ref:g} m, {s_ref:g} m²)")
        if source.en_plus:
            avertir(nom, f"{', '.join(source.en_plus)} : déclarés en plus, non convertis")
    return Modele(nom, v, Aero(converti, machs, dire), l_ref, s_ref, source.origine)


def distinguer(modeles: Sequence[Modele], chemins: Sequence[Path]) -> None:
    """Des noms tous différents, casse comprise : « Aéro 1.0 », « Aéro 1.0 (MODELE_V2) »."""
    vus = {modeles[0].nom.lower()}
    for m, chemin in zip(modeles[1:], chemins):
        base, k = m.nom, 2
        if base.lower() in vus:
            dossier = chemin if chemin.is_dir() else chemin.parent
            dossier = dossier.parent if dossier.name == CARTE_IDENTITE else dossier
            base = m.nom = f"{m.nom} ({nom_propre(dossier.name)})"
        while m.nom.lower() in vus:
            m.nom, k = f"{base} {k}", k + 1
        vus.add(m.nom.lower())


# -- réunir les familles ---------------------------------------------------------------------


def _cle(trace: dict[str, Any]) -> tuple[Any, ...]:
    return (trace["section"], trace["sous"], trace["genre"], tuple(trace["x"]), tuple(trace.get("fp") or ()))


def reunir(ateliers: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Les familles tracées par un atelier au moins : ``{"cle", "traces": {modèle: trace}}``, dans l'ordre de la référence."""
    familles: dict[tuple[Any, ...], dict[str, Any]] = {}
    for nom, at in ateliers.items():
        rangs: dict[tuple[Any, ...], int] = {}
        for trace in at.traces:
            cle = _cle(trace)
            rangs[cle] = rangs.get(cle, 0) + 1
            familles.setdefault((*cle, rangs[cle]), {})[nom] = trace
    return [{"cle": cle, "traces": traces} for cle, traces in sorted(familles.items(), key=lambda f: f[0][0])]


def _repartir(lignes: Mapping[str, Sequence[tuple[float, str]]], sans: set[str], conf: str) -> tuple[tuple[float, str], ...]:
    """Les repères de plusieurs modèles : une ligne s'ils s'accordent, sinon une par valeur, au nom des siens."""
    par: dict[tuple[float, str], list[str]] = {}
    for nom, siennes in lignes.items():
        for valeur, libelle in siennes:
            if libelle in sans:
                continue
            par.setdefault((valeur, "CDG" if libelle == f"CDG {conf.lower()}" else libelle), []).append(nom)
    return tuple((valeur, libelle if not libelle or len(noms) == len(lignes) else f"{libelle} ({', '.join(noms)})")
                 for (valeur, libelle), noms in par.items())


def adapter_crochets(par_modele: Mapping[str, Sequence[Any]], conf: str, confs: Sequence[str],
                     cdg: Mapping[str, float]) -> list[Any]:
    """Les crochets d'une figure comparée : communs quand les modèles s'accordent, au nom de chacun sinon.

    Les bandes de domaine ne sont gardées que si tous les modèles ont les mêmes : celles d'un seul
    tromperaient sur les autres.
    """
    sortie: list[Any] = []
    autres = {f"CDG {c.lower()}" for c in confs if c != conf}

    def de(genre: type) -> dict[str, list[Any]]:
        return {nom: [h for h in hooks if isinstance(h, genre)] for nom, hooks in par_modele.items()}

    domaines = [tuple(h) for h in de(hb.Domaines).values()]
    if domaines[0] and all(d == domaines[0] for d in domaines):
        sortie += domaines[0][:1]
    # ce qui ne dépend d'aucun modèle (l'atmosphère, une lecture des courbes tracées) : celui du premier
    for genre in (hb.IsoFinesse, hb.IsoPression, hb.ValeurA):
        commun = next((h for hooks in par_modele.values() for h in hooks if isinstance(h, genre)), None)
        if commun is not None:
            sortie.append(commun)

    horizontales: dict[str, dict[str, list[tuple[float, str]]]] = {}
    verticales: dict[str, dict[str, list[tuple[float, str]]]] = {}
    for nom, reperes in de(hb.Reperes).items():
        for r in reperes:
            for cles, lignes in ((horizontales, r.hlignes), (verticales, r.vlignes)):
                for cle, siennes in lignes:
                    cles.setdefault(cle, {}).setdefault(nom, []).extend(siennes)
    butees: dict[tuple[tuple[str, ...], tuple[str, ...]], dict[str, Any]] = {}
    for nom, siennes in de(hb.Butees).items():
        for b in siennes:
            butees.setdefault((b.y_keys, b.x_keys), {})[nom] = b
    for (y_keys, x_keys), b in butees.items():
        if len(b) == len(par_modele) and len({h.butee for h in b.values()}) == 1:
            sortie.append(next(iter(b.values())))
            continue
        for nom, h in b.items():  # des butées différentes : un trait chacune, pas de zone hachurée
            for cles, liste in ((horizontales, y_keys), (verticales, x_keys)):
                for cle in liste:
                    cles.setdefault(cle, {}).setdefault(nom, []).extend([(h.butee, "butée"), (-h.butee, "butée")])

    def lignes_de(cles: dict[str, dict[str, list[tuple[float, str]]]]) -> tuple[Any, ...]:
        return tuple((cle, _repartir({n: siennes.get(n, ()) for n in par_modele}, autres, conf)) for cle, siennes in cles.items())

    if horizontales or verticales:
        sortie.append(hb.Reperes(lignes_de(horizontales), lignes_de(verticales)))
    for nom, isos in de(hb.IsoCarte).items():
        for h in isos:
            table = dict(h.tables).get(conf)
            if table is not None:
                sortie.append(replace(h, tables=((nom, table),)))
    encart = next((h for hooks in par_modele.values() for h in hooks if isinstance(h, hb.Encart)), None)
    if encart is not None:  # les CDG de chacun ; pas de foyer : il y en a un par modèle
        reperes = _repartir({n: [(x, "CDG")] for n, x in cdg.items()}, set(), conf)
        if len(reperes) > 2:  # trop serrés pour porter chacun leur nom : les abscisses sont dans COMPARAISON.txt
            milieu = sorted(reperes)[len(reperes) // 2]
            reperes = tuple((x, "CDG de chaque modèle" if (x, t) == milieu else "") for x, t in reperes)
        sortie.append(replace(encart, foyers=(), cdg=reperes))
    return sortie


# -- mesurer ----------------------------------------------------------------------------------


def _communs(a: pd.DataFrame, b: pd.DataFrame, cles: list[str]) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Les lignes de ``a`` et ``b`` aux mêmes points, dans le même ordre, valides des deux côtés."""
    def index(t: pd.DataFrame) -> pd.DataFrame:
        t = t.assign(**{c: t[c].astype(float).round(9) for c in cles})
        return t.drop_duplicates(cles).set_index(cles)

    a, b = index(a), index(b)
    commun = a.index.intersection(b.index)
    a, b = a.loc[commun], b.loc[commun]
    ok_a, ok_b = (_valides(t) for t in (a, b))
    garde = ok_a & ok_b
    return a[garde], b[garde], {"communs": len(commun), "seule_reference": int((ok_a & ~ok_b).sum()), "seul_modele": int((ok_b & ~ok_a).sum())}


def _valides(t: pd.DataFrame) -> np.ndarray:
    ok = np.ones(len(t), dtype=bool)
    if "dans_domaine" in t:
        ok &= t["dans_domaine"].to_numpy(dtype=bool)
    if "Equilibre" in t:
        ok &= (t["Equilibre"].astype(str).str.upper() == "OUI").to_numpy()
    return ok


def ecart(a: np.ndarray, b: np.ndarray) -> dict[str, float] | None:
    """``b − a`` : le plus grand (signé) et son rang, l'écart moyen, l'écart type, le rapport à la référence."""
    fini = np.isfinite(a) & np.isfinite(b)
    if not fini.any():
        return None
    d = np.where(fini, b - a, 0.0)
    rang = int(np.argmax(np.abs(d)))
    echelle = float(np.abs(a[fini]).max())
    plus_grand = max(echelle, float(np.abs(b[fini]).max()))
    nul = abs(d[rang]) <= max(IDENTIQUE * plus_grand, ARRONDI)
    return {"rang": rang, "points": int(fini.sum()), "ecart_max": float(d[rang]), "ecart_moyen": float(d[fini].mean()),
            "ecart_type": float(d[fini].std()), "reference_au_max": float(a[rang]), "modele_au_max": float(b[rang]),
            "relatif": 0.0 if nul else abs(float(d[rang])) / echelle if echelle > max(IDENTIQUE * plus_grand, ARRONDI) else np.inf,
            "identique": bool(nul)}


# -- la comparaison ---------------------------------------------------------------------------


class Comparaison:
    """``modeles[0]`` est la référence ; tous ont leur ``atelier`` déjà calculé, sur les mêmes sections."""

    def __init__(self, modeles: Sequence[Modele], racine: Path, *, donnees: str = DONNEES[0],
                 avertissements: Sequence[tuple[str, str]] = ()) -> None:
        self.modeles = list(modeles)
        self.reference = self.modeles[0]
        self.racine = Path(racine)
        self.donnees = donnees
        self.avertissements = list(avertissements)
        self.confs = [c for c in self.reference.v.configurations if sum(c in m.v.configurations for m in self.modeles) > 1]
        self.planches: dict[str, Any] = {}  # configuration → Atelier des figures comparées
        self.mesures = pd.DataFrame()
        self.fichiers: list[Path] = []

    # -- figures ------------------------------------------------------------------------

    def tracer(self, **options: Any) -> None:
        """Les familles communes, une configuration à la fois, dans ``<racine>/<CONF>/`` ; mesure les écarts au passage."""
        from .figures import Atelier

        ref, mesures, seules = self.reference, [], {}
        ateliers = {m.nom: m.atelier for m in self.modeles}
        familles = reunir(ateliers)
        for conf in self.confs:
            v = replace(ref.v, configurations={conf: ref.v.configurations[conf]})
            at = Atelier(v, ref.aero, ref.atelier.sil, self.racine / re.sub(r"[^\w.-]", "_", conf), **options)
            at.contexte = ref.v.configurations[conf].libelle
            at.selon_z = tuple(dict.fromkeys(c for m in self.modeles for c in m.atelier.selon_z))
            self.planches[conf] = at
            figures = at.figures
            for section in dict.fromkeys(f["cle"][0] for f in familles):
                at._dossier(section)
            for f in familles:
                # le crochet de dispersion ne sait lire qu'une courbe : ces faisceaux sont pour le site
                at.figures = figures and f["cle"][0] != "I_DISPERSIONS"
                traces = {n: t for n, t in f["traces"].items() if conf in t["sources"]}
                if len(traces) < 2:
                    for n, t in traces.items():
                        seules.setdefault(f"{t['section']}/{t['sous']}", set()).add(n)
                    continue
                mesures += self._famille(at, conf, traces)
            at.figures = figures
            self.fichiers += [p for b in at.bilans.values() for p in b.fichiers]
            if figures:
                for d in at.racine.iterdir():  # une section sans famille commune
                    if d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
        for famille, noms in seules.items():
            self.avertissements.append(("familles", f"{famille} : {', '.join(sorted(noms))} seulement, rien à comparer"))
        self.mesures = pd.DataFrame(mesures)

    def _famille(self, at: Any, conf: str, traces: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        premiere = next(iter(traces.values()))
        y: dict[str, Any] = {}
        for t in traces.values():
            y.update({k: s for k, s in t["y"].items() if k not in y})
        rang = {m.nom: i for i, m in enumerate(self.modeles)}
        sources, cdg = {}, {}
        for nom, t in traces.items():
            df = t["sources"][conf]["df"]
            absentes = {s["col_name"] for s in y.values()} - set(df.columns)
            c = self.modeles[rang[nom]].v.configurations[conf]
            cdg[nom] = c.xg
            sources[nom] = {"label": nom, "df": df.assign(**dict.fromkeys(absentes, np.nan)) if absentes else df,
                            "color": sp.COULEURS[rang[nom] % 6], "linestyle": sp.TRAITS[rang[nom] % 6], "marker": "",
                            "masse": f"{c.masse:g}", "CDG": en.nombre(c.xg_mm),
                            "entrees": t["sources"][conf].get("entrees") or {},
                            "points_de_vol": tuple((p.nom, p.mach, p.altitude) for p in c.points_de_vol)}
        section, sous, x, fp = (premiere[k] for k in ("section", "sous", "x", "fp"))
        options = dict(premiere["options"])
        if "notes" in options:
            options["notes"] = tuple((k, n.replace("de chaque configuration", "de chaque modèle")) for k, n in options["notes"])
        for cle in ("legende", "manquant", "non_equilibre"):  # « nz admissible 3 g » : celui de chacun, s'ils diffèrent
            textes = {n: t["options"][cle] for n, t in traces.items() if t["options"].get(cle)}
            if len(set(textes.values())) > 1:
                options[cle] = " ; ".join(f"{t} ({n})" for n, t in textes.items())
        if premiere["genre"] in ("poles", "diagramme"):
            at.site.ajouter(premiere["genre"], section, sous, sources, y, x, fp,
                            pied=at._pied(section, sources, [next(iter(x)), *(fp or {})], y))
            return []
        crochets = adapter_crochets({n: t["crochets"] for n, t in traces.items()}, conf, list(self.reference.v.configurations), cdg)
        if premiere["genre"] == "carte":
            at._cartes(section, sous, sources, y, x, premiere["paire"], fp, crochets=crochets, **{**options, "delta": True})
        else:
            tirages = {n: t["tirages"][conf] for n, t in traces.items() if conf in (t["tirages"] or {})}
            at._courbes(section, sous, sources, y, x, fp, crochets=crochets, tirages=tirages or None, **options)
        famille = at.site.derniere
        for q in famille["grandeurs"]:  # chaque iso-ligne remarquable au modèle dont c'est la limite
            siennes = [[h.valeur, h.libelle, h.tables[0][0]] for h in crochets if isinstance(h, hb.IsoCarte) and h.colonne == q["col"]]
            if q["cle"] in y and siennes:
                q["isos"] = siennes + [i for i in q["isos"] if not any(i[:2] == s[:2] for s in siennes)]
        if not self._chiffrable(premiere):
            famille["sans_ecart"] = True
        return self._mesurer(conf, premiere, sources, y, famille)

    @staticmethod
    def _cles(trace: dict[str, Any]) -> list[str]:
        """Les colonnes qui repèrent un point : abscisse (ou axes de la carte) et conditions."""
        axes = trace["paire"] if trace["genre"] == "carte" else (next(iter(trace["x"])),)
        return list(dict.fromkeys([*(trace["x"][k]["col_name"] for k in axes), *(trace["fp"] or {})]))

    @classmethod
    def _chiffrable(cls, trace: dict[str, Any]) -> bool:
        """Les points sont-ils donnés (entrées du modèle), ou calculés (δm_eq, nz_eq), donc jamais communs ?"""
        return set(cls._cles(trace)) <= set(NOMS)

    def _mesurer(self, conf: str, trace: dict[str, Any], sources: dict[str, Any], y: dict[str, Any], famille: Any) -> list[dict[str, Any]]:
        cles, reference = self._cles(trace), self.reference.nom
        if reference not in sources or not self._chiffrable(trace) or trace["section"] == "I_DISPERSIONS":
            return []
        lignes = []
        for nom, s in sources.items():
            if nom == reference:
                continue
            a, b, compte = _communs(sources[reference]["df"], s["df"], cles)
            for cle, spec in y.items():
                if len(a) == 0:
                    continue
                e = ecart(*(t[spec["col_name"]].to_numpy(dtype=float) for t in (a, b)))
                if e is None:
                    continue
                point = a.index[e.pop("rang")]
                point = point if isinstance(point, tuple) else (point,)
                lignes.append({"configuration": conf, "modele": nom, "section": trace["section"], "famille": trace["sous"],
                               "id": famille["id"] if famille else "", "grandeur": cle, "nom": spec["literal_name"], "symbole": spec["symbol"],
                               "unite": spec["unit"], **e, **compte, "point": dict(zip(cles, map(float, point)))})
        return lignes

    # -- tableaux ------------------------------------------------------------------------

    def ecarts_principaux(self, n: int | None = None) -> pd.DataFrame:
        """Une ligne par (configuration, modèle, grandeur) : là où elle s'écarte le plus ; les plus grands d'abord."""
        t = self.mesures
        if t.empty:
            return t
        t = t.sort_values(["relatif", "points"], ascending=False, kind="stable")
        t = t.drop_duplicates(["configuration", "modele", "grandeur"]).reset_index(drop=True)
        return t if n is None else t.head(n)

    def identiques(self) -> list[str]:
        """« PLEIN, V2 : CA, Cm » : les grandeurs sans aucun écart, par configuration et modèle."""
        t = self.ecarts_principaux()
        if t.empty:
            return []
        t = t[t["identique"]]
        return [f"{c}, {m} : {', '.join(g['grandeur'])}" for (c, m), g in t.groupby(["configuration", "modele"], sort=False)]

    def valides_chez_un_seul(self) -> list[dict[str, Any]]:
        """Les familles où un modèle est équilibré (ou dans son domaine) quand l'autre ne l'est pas, une ligne par famille."""
        t = self.mesures
        if t.empty:
            return []
        t = t[(t["seule_reference"] > 0) | (t["seul_modele"] > 0)].drop_duplicates(["configuration", "modele", "section", "famille"])
        colonnes = ["configuration", "modele", "id", "communs", "seule_reference", "seul_modele"]
        return [{**x, "famille": x["id"]} for x in t[colonnes].to_dict("records")]

    def differences(self) -> list[dict[str, Any]]:
        """Ce que les modèles ont de différent avant tout calcul : ``{libelle, valeurs, differe}``."""
        lignes: list[dict[str, Any]] = []

        def ligne(libelle: str, valeurs: Sequence[Any], unite: str = "") -> None:
            textes = ["—" if x is None else f"{x:.6g}".replace(".", ",").replace("-", "−") + unite if isinstance(x, float) else str(x) for x in valeurs]
            lignes.append({"libelle": libelle, "valeurs": textes, "differe": len(set(textes)) > 1})

        ms = self.modeles
        ligne("Modèle", [m.aero.source.titre for m in ms])
        ligne("Origine", [m.origine for m in ms])
        ligne("Longueur de référence", [m.l_ref for m in ms], " m")
        ligne("Surface de référence", [m.s_ref for m in ms], " m²")
        ligne("Dépend de l'altitude", [", ".join(m.atelier.selon_z) or "non" for m in ms])
        ligne("Domaines le long du Mach", [_domaines(m.atelier.domaines) for m in ms])
        for g, nom in (("dm", "tangage"), ("dn", "lacet"), ("dl", "roulis")):
            ligne(f"Butée en {nom}", [m.v.butees.get(g) for m in ms], "°")
        ligne("Facteur de charge admissible", [m.v.nz_max for m in ms], " g")
        for cle, nom, u in (("poussee", "Poussée", " N"), ("isp", "Isp", " s"), ("duree", "Durée de combustion", " s")):
            ligne(nom, [getattr(m.v.propulsion, cle, None) for m in ms], u)
        for conf in self.reference.v.configurations:
            cs = [m.v.configurations.get(conf) for m in ms]
            for cle, nom, u in (("masse", "masse", " kg"), ("xg_mm", "CDG x", " mm"), ("yg_mm", "CDG y", " mm"), ("zg_mm", "CDG z", " mm"),
                                ("ixx", "Ixx", " kg·m²"), ("iyy", "Iyy", " kg·m²"), ("izz", "Izz", " kg·m²"),
                                ("ipropu", "propulsion", ""), ("pp1", "PP1", ""), ("pp2", "PP2", ""), ("pp3", "PP3", "")):
                ligne(f"{conf}, {nom}", [getattr(c, cle, None) for c in cs], u)
        return lignes

    def chiffres(self) -> list[dict[str, Any]]:
        """Les chiffres clés de chaque modèle, ligne à ligne : ``{section, libelle, valeurs}``."""
        par: dict[tuple[str, str], dict[str, str]] = {}
        for m in self.modeles:
            for section, bilan in sorted(m.atelier.bilans.items()):
                for libelle, valeur in bilan.chiffres:
                    if libelle.startswith("Sans objet") or libelle.endswith("sans figure"):
                        continue
                    par.setdefault((section, libelle), {})[m.nom] = valeur
        return [{"section": s, "libelle": k, "valeurs": [v.get(m.nom, "—") for m in self.modeles]} for (s, k), v in par.items()]

    def ecrire_tableaux(self) -> list[Path]:
        """``ECARTS.csv`` (chaque grandeur de chaque famille) et ``COMPARAISON.txt`` (à lire)."""
        self.racine.mkdir(parents=True, exist_ok=True)
        csv, texte = self.racine / "ECARTS.csv", self.racine / "COMPARAISON.txt"
        t = self.mesures
        if not t.empty:
            t = t.assign(point=[ou(p) for p in t["point"]]).drop(columns=["symbole", "id"])
        t.to_csv(csv, index=False)
        noms = [m.nom for m in self.modeles]
        lignes = [f"Comparaison de modèles — référence : {self.reference.nom}", f"Données hors aéro : {self.donnees}", ""]

        def tableau(titre: str, entete: list[str], corps: list[list[str]]) -> None:
            largeurs = [max(map(len, c)) for c in zip(entete, *corps)]
            lignes.extend([titre, *("  " + "  ".join(x.ljust(w) for x, w in zip(r, largeurs)).rstrip() for r in (entete, *corps)), ""])

        differe = [d for d in self.differences() if d["differe"]]
        tableau("CE QUI DIFFÈRE", ["", *noms], [[d["libelle"], *d["valeurs"]] for d in differe])
        tableau("ÉCARTS À LA RÉFÉRENCE (le plus grand de chaque grandeur ; relatif : à la plus grande valeur de la référence)", ENTETE_ECARTS,
                [ligne_ecart(e) for e in self.ecarts_principaux().to_dict("records") if not e["identique"]])
        lignes += ["IDENTIQUES", *([f"  {x}" for x in self.identiques()] or ["  aucune grandeur"]), ""]
        tableau("POINTS VALIDES CHEZ UN SEUL MODÈLE (domaine, équilibre) : hors des écarts ci-dessus", ENTETE_SEULS,
                [[str(x[k]) for k in ("configuration", "modele", "famille", "communs", "seule_reference", "seul_modele")] for x in self.valides_chez_un_seul()])
        tableau("CHIFFRES CLÉS", ["", *noms], [[c["libelle"], *c["valeurs"]] for c in self.chiffres()])
        lignes += ["AVERTISSEMENTS", *([f"  [{s}] {m}" for s, m in self.avertissements] or ["  aucun"])]
        texte.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        return [csv, texte]

    # -- site ----------------------------------------------------------------------------

    def familles_du_site(self) -> list[dict[str, Any]]:
        """Les familles des planches de chaque configuration, réunies : une source par (configuration, modèle)."""
        reunies: dict[str, dict[str, Any]] = {}
        for conf, at in self.planches.items():
            for f in at.site.exporter(self.racine):
                # le rang « _2 » d'un dossier dépend de la configuration : ne réunir que ce qui a les mêmes axes
                while f["id"] in reunies and any(reunies[f["id"]].get(k) != f.get(k) for k in ("genre", "x", "y", "dims")):
                    f["id"] += "_bis"
                for q in f["grandeurs"]:
                    q["isos"] = [list(i) for i in dict.fromkeys(map(tuple, q["isos"]))]
                    q["reperes"] = [[*r, conf] for r in q["reperes"]]
                sources = [{**s, "conf": nom_source(conf, s["conf"])} for s in f["sources"]]
                tirages = [{**s, "conf": nom_source(conf, s["conf"])} for s in f.get("tirages", ())]
                fichiers = {cle: [{**x, "etat": conf} for x in liste] for cle, liste in f["fichiers"].items()}
                deja = reunies.get(f["id"])
                if deja is None:
                    reunies[f["id"]] = {**f, "sources": sources, "fichiers": fichiers, **({"tirages": tirages} if tirages else {})}
                    continue
                deja["sources"] += sources
                if tirages:
                    deja["tirages"] = [*deja.get("tirages", ()), *tirages]
                for cle, liste in fichiers.items():
                    deja["fichiers"].setdefault(cle, []).extend(liste)
                par_cle = {q["cle"]: q for q in deja["grandeurs"]}
                for q in f["grandeurs"]:
                    if q["cle"] not in par_cle:
                        deja["grandeurs"].append(q)
                        continue
                    autre = par_cle[q["cle"]]
                    autre["vide"] = autre["vide"] and q["vide"]  # vide dans toutes les configurations, ou pas vide
                    autre["reperes"] += [r for r in q["reperes"] if r not in autre["reperes"]]
        for f in reunies.values():  # une colonne par grandeur dans chaque source, même absente d'une configuration
            for s in f["sources"]:
                n = len(next(iter(s["col"].values())))
                for q in f["grandeurs"]:
                    s["col"].setdefault(q["col"], [None] * n)
        return list(reunies.values())

    def point_du_site(self) -> dict[str, Any] | None:
        """La page « Point de vol » : les tables de chaque modèle, chacune avec ses axes."""
        from .site import tables_point

        points = {m.nom: tables_point(m.atelier) for m in self.modeles}
        tout = points[self.reference.nom]
        if tout is None:
            return None
        tables = {t["nom"]: {**t, "sources": []} for t in tout["tables"]}
        grandeurs = {(q["table"], q["col"], q["nom"]): q for q in tout["grandeurs"]}
        echelles: dict[str, float] = {}
        for nom, p in points.items():
            for q in p["grandeurs"] if p else ():
                if "produit" in q:
                    echelles.update({nom_source(c, nom): x for c, x in q["produit"]["echelle"].items()})
            for t in p["tables"] if p else ():
                for s in t["sources"]:
                    if s["conf"] == "*":
                        if nom == self.reference.nom:
                            tables[t["nom"]]["sources"].append(s)
                    elif s["conf"] in self.confs:
                        tables[t["nom"]]["sources"].append({**s, "conf": nom_source(s["conf"], nom), "axes": t["axes"]})
        for q in grandeurs.values():
            if "produit" in q:
                q["produit"] = {**q["produit"], "echelle": echelles}
        return {**tout, "tables": list(tables.values()), "grandeurs": list(grandeurs.values())}

    def configurations_du_site(self) -> list[dict[str, Any]]:
        return [{"nom": nom_source(c, m.nom), "libelle": f"{m.nom} · {self.reference.v.configurations[c].libelle}", "etat": c, "modele": m.nom,
                 "xg": m.v.configurations[c].xg,
                 "points": [{"nom": p.nom, "mach": p.mach, "altitude": p.altitude} for p in m.v.configurations[c].points_de_vol]} for c in self.confs for m in self.modeles if c in m.v.configurations]

    def ecrire_site(self, sections: Sequence[tuple[str, str, str]], *, date: str | None = None) -> Path:
        from cfd_validation import ecrire_caracterisation

        from .site import image_isometrique, image_plans, image_silhouette

        at, noms = self.reference.atelier, [m.nom for m in self.modeles]
        communs = [m.atelier.domaines for m in self.modeles]
        dom = communs[0] if all(d == communs[0] for d in communs) else None
        ecarts = [{"etat": e["configuration"], "modele": e["modele"], "famille": e["id"], "grandeur": e["grandeur"], "nom": e["nom"],
                   "symbole": e["symbole"], "unite": e["unite"], "max": e["ecart_max"], "relatif": e["relatif"], "identique": e["identique"],
                   "reference": e["reference_au_max"], "valeur": e["modele_au_max"], "points": e["points"], "ou": ou(e["point"]), "d": e["point"]}
                  for e in self.ecarts_principaux().to_dict("records")]
        donnees: dict[str, Any] = {
            "titre": f"Comparaison de modèles : {self.reference.v.nom}",
            "sous_titre": f"{' · '.join(noms)} (référence : {noms[0]})",
            "avertissements": [list(a) for a in self.avertissements],
            "configurations": self.configurations_du_site(),
            "comparaison": {"reference": noms[0], "modeles": noms, "donnees": self.donnees,
                            "etats": [{"nom": c, "libelle": self.reference.v.configurations[c].libelle} for c in self.confs],
                            "differences": self.differences(), "chiffres": self.chiffres(), "ecarts": ecarts,
                            "seuls": self.valides_chez_un_seul()},
            "domaines": None if dom is None else {"mach": dom.machs, "idomai": dom.idomai, "noms": dict(dom.noms), "hors": dom.hors},
            "palettes": {"defaut": dict(at.v.palettes)},
            "silhouette": image_silhouette(at.sil), "isometrie": image_isometrique(at.sil),
            # la maquette de la référence ; ses références géométriques sont celles de chaque modèle, pas une
            "plans": image_plans(at.sil, [(c.nom.lower(), c.xg) for c in at.confs]),
            "sections": [{"cle": s, "titre": t, "legende": x} for s, t, x in sections],
            "familles": self.familles_du_site(), "point": self.point_du_site(),
            "liens": [{"texte": f"Carte d'identité de {noms[0]}", "href": "../CARTE_IDENTITE.html"}],
        }
        if date is not None:
            donnees["date"] = date
        return ecrire_caracterisation(donnees, self.racine / SITE)


def calculables(modeles: Sequence[Modele]) -> dict[str, tuple[Aero, Any]]:
    """``{source du site: (appels, configuration)}``, pour le serveur local."""
    return {nom_source(c, m.nom): (m.aero, m.v.configurations[c]) for c in modeles[0].v.configurations
            for m in modeles if c in m.v.configurations}


def nom_source(conf: str, nom: str) -> str:
    """Le nom d'une source du site : une configuration d'un modèle."""
    return f"{conf} · {nom}"


ENTETE_ECARTS = ["Configuration", "Modèle", "Grandeur", "Écart max", "Relatif", "Référence", "Modèle", "Où"]
ENTETE_SEULS = ["Configuration", "Modèle", "Famille", "Points communs", "Valides chez la référence seule", "Chez le modèle seul"]


def ou(point: Mapping[str, float]) -> str:
    """« M = 1,50 · α = 5° »."""
    return en.conditions(dict(point))


def relatif(e: Mapping[str, Any]) -> str:
    if e["identique"]:
        return "identique"
    return "réf. nulle" if not np.isfinite(e["relatif"]) else f"{100 * e['relatif']:.3g} %".replace(".", ",")


def ligne_ecart(e: Mapping[str, Any]) -> list[str]:
    def nb(x: float) -> str:
        return f"{x:.4g}".replace(".", ",").replace("-", "−")

    u = "" if e["unite"] in ("-", "") else f" {e['unite']}"
    return [e["configuration"], e["modele"], e["grandeur"], ("0" if e["identique"] else nb(e["ecart_max"])) + u, relatif(e),
            nb(e["reference_au_max"]), nb(e["modele_au_max"]), ou(e["point"])]


def _domaines(d: hb.Domaines) -> str:
    """« subsonique 0,3–0,75, transsonique 0,8–1,15 » : les domaines rencontrés, sur la grille de l'étude."""
    noms, morceaux = dict(d.noms), []
    debut = 0
    for i in range(1, len(d.machs) + 1):
        if i == len(d.machs) or d.idomai[i] != d.idomai[debut]:
            morceaux.append(f"{noms.get(d.idomai[debut], d.idomai[debut])} {en.nombre(d.machs[debut])}–{en.nombre(d.machs[i - 1])}")
            debut = i
    return ", ".join(morceaux)
