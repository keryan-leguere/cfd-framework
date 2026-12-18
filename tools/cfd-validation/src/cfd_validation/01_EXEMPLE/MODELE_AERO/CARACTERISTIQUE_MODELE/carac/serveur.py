"""Le site servi en local, avec le modèle derrière : calculer depuis le navigateur, garder ses notes.

Ouvert en ``file://``, le site montre ce qui a été calculé, rien de plus : un navigateur ne
peut ni appeler le modèle ni écrire un fichier. ``caracteriser.py --servir`` le sert sur
``http://127.0.0.1:<port>/`` et ajoute ces adresses :

    GET  api/etat         les 19 entrées du modèle (défaut, bornes), les configurations, les coefficients
    POST api/calcul       {conf, fixes, points, colonnes} → {colonnes: {col: [..]}}, une valeur par point
    GET  api/annotations  SORTIE/ANNOTATIONS.json (commentaires, épingles, rapport, calculs ajoutés)
    POST api/annotations  l'enregistre (écriture atomique)
    POST api/figure       une vue décrite par le site, retracée par cfd-plot : image svg, png ou pdf
    POST api/rapport      le rapport décrit par le site → SORTIE/RAPPORT.pdf (``carac/rapport.py``)

Seulement sur 127.0.0.1, et un POST exige ``Content-Type: application/json`` : une page d'un
autre site ne peut l'envoyer sans requête préalable (CORS), à laquelle ce serveur ne répond pas.
Les appels du modèle sont faits un par un (un module f2py n'est pas réentrant).
"""

from __future__ import annotations

import json
import math
import os
import tempfile
import threading
from collections.abc import Callable
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .aero import NOMS, Aero
from .stabilite import moins_delta_xcp

#: Points au plus par requête de calcul (le site en demande quelques centaines).
MAX_POINTS = 20_000
#: Taille maximale d'un corps de requête (octets).
MAX_CORPS = 200_000_000
ANNOTATIONS = "ANNOTATIONS.json"
RAPPORT = "RAPPORT.pdf"
WORD = "RAPPORT.docx"
TYPES = {"svg": "image/svg+xml", "png": "image/png", "pdf": "application/pdf"}

#: Libellé et unité de chaque entrée, dans les noms courts de ``carac/``.
LIBELLES = {
    "mach": ("Mach", "M", "-"), "altitude": ("Altitude pression", "Z", "m"), "alpha": ("Incidence", "α", "°"),
    "beta": ("Dérapage", "β", "°"), "dl": ("Braquage en roulis", "δl", "°"), "dm": ("Braquage en tangage", "δm", "°"),
    "dn": ("Braquage en lacet", "δn", "°"), "p": ("Vitesse de roulis", "P", "°/s"), "q": ("Vitesse de tangage", "Q", "°/s"),
    "r": ("Vitesse de lacet", "R", "°/s"), "alpha_point": ("Dérivée de l'incidence", "dα/dt", "°/s"),
    "beta_point": ("Dérivée du dérapage", "dβ/dt", "°/s"), "xcdg": ("CDG, x depuis le nez", "x_G", "m"),
    "ycdg": ("CDG, y", "y_G", "m"), "zcdg": ("CDG, z", "z_G", "m"), "ipropu": ("Propulsion", "iPropu", "-"),
    "pp1": ("Paramètre de propulsion 1", "PP1", "-"), "pp2": ("Paramètre de propulsion 2", "PP2", "-"),
    "pp3": ("Paramètre de propulsion 3", "PP3", "-"),
}
#: Un appel du modèle à la fois, tous calculateurs confondus : ils peuvent partager un module compilé.
_VERROU = threading.Lock()
#: Un tracé à la fois : le style de Matplotlib est global.
_VERROU_TRACE = threading.Lock()
#: Colonnes calculées ici et non par le modèle, et ce qu'elles demandent.
DERIVEES = ("x_cp", "mdx_cp", "dCm_dm")


class ErreurRequete(ValueError):
    """Une requête mal formée : le message est rendu tel quel au navigateur (HTTP 400)."""


def _nombre(cle: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ErreurRequete(f"{cle} : un nombre fini est attendu, reçu {v!r}")
    return float(v)


def _json(v: Any) -> Any:
    """NaN et infinis → null : le JSON strict ne les connaît pas."""
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, (np.floating, np.integer)):
        return _json(v.item())
    return v


class Calculateur:
    """Le modèle derrière le site : ``etat`` et ``calculer``, sans rien de HTTP (testé tel quel)."""

    def __init__(self, aero: Aero, configurations: dict[str, Any], aeros: dict[str, Aero] | None = None,
                 trajectoire: Any = None) -> None:
        self.aero = aero
        self.configurations = configurations
        #: le modèle de chaque configuration, quand elles n'ont pas toutes le même (comparaison)
        self.aeros = aeros or {}
        #: limite les grandeurs de « Créer une figure » à celles que la trajectoire consomme ; ``None`` : toutes
        self.trajectoire = trajectoire

    def etat(self) -> dict[str, Any]:
        neutre = self.aero.neutre()
        parametres = []
        for court, standard in NOMS.items():
            nom, symbole, unite = LIBELLES[court]
            bas, haut = self.aero.bornes.get(court, (None, None))
            parametres.append({"col": court, "standard": standard, "nom": nom, "symbole": symbole, "unite": unite,
                               "defaut": _json(float(neutre[court])), "min": _json(bas), "max": _json(haut),
                               "entier": court == "ipropu"})
        return {
            "parametres": parametres,
            "configurations": [{"nom": n, "libelle": c.libelle, **{k: _json(float(x)) for k, x in self.aero.config(c).items()}}
                               for n, c in self.configurations.items()],
            "coefficients": list(self.aero.coefficients), "derivees": list(DERIVEES),
            "grandeurs": self.grandeurs(), "max_points": MAX_POINTS,
            "l_ref": self.aero.l_ref, "s_ref": self.aero.s_ref, "modele": self.aero.source.titre,
        }

    def grandeurs(self) -> list[dict[str, Any]]:
        """Les ordonnées possibles d'une figure créée depuis le site, libellées et groupées comme les autres."""
        from cfd_validation.report.inspection import mathtext_vers_html

        from . import specs as sp

        specs = {**sp.coefficients(tuple(c for c in self.aero.coefficients if c not in sp.COEFFICIENTS)), **sp.AXES_AERO}
        if self.trajectoire is not None:
            specs = self.trajectoire.garder(specs)
        return [{"cle": k, "col": s["col_name"], "nom": s["literal_name"], "symbole": mathtext_vers_html(s["symbol"]),
                 "unite": s["unit"], "groupe": sp.GROUPES.get(k, sp.GROUPE_EN_PLUS)} for k, s in specs.items()]

    def calculer(self, requete: Any) -> dict[str, Any]:
        """Le modèle sur ``points`` (colonnes de même longueur), le reste pris dans ``fixes``, la configuration, le neutre."""
        if not isinstance(requete, dict):
            raise ErreurRequete("un objet JSON est attendu")
        conf = requete.get("conf")
        if conf is not None and conf not in self.configurations:
            raise ErreurRequete(f"configuration inconnue : {conf!r} (connues : {', '.join(self.configurations)})")
        connus = set(NOMS)
        fixes = requete.get("fixes") or {}
        points = requete.get("points") or {}
        if not isinstance(fixes, dict) or not isinstance(points, dict) or not points:
            raise ErreurRequete("« fixes » est un objet, « points » un objet non vide de colonnes")
        inconnus = sorted((set(fixes) | set(points)) - connus)
        if inconnus:
            raise ErreurRequete(f"entrée(s) inconnue(s) : {', '.join(inconnus)} (connues : {', '.join(NOMS)})")
        longueurs = {len(v) if isinstance(v, list) else -1 for v in points.values()}
        if len(longueurs) != 1 or -1 in longueurs:
            raise ErreurRequete("chaque colonne de « points » est une liste, toutes de même longueur")
        n = longueurs.pop()
        if not 0 < n <= MAX_POINTS:
            raise ErreurRequete(f"{n} point(s) demandés : entre 1 et {MAX_POINTS}")
        df = pd.DataFrame({k: [_nombre(k, x) for x in v] for k, v in points.items()})
        base = {**(self.aero.config(self.configurations[conf]) if conf is not None else {}),
                **{k: _nombre(k, v) for k, v in fixes.items()}}
        aero = self.aeros.get(conf, self.aero) if conf is not None else self.aero
        df = aero.completer(df, base)
        df["ipropu"] = df["ipropu"].round().astype(int)
        with _VERROU:
            s = aero.calculer(df)
            colonnes = requete.get("colonnes") or []
            if "dCm_dm" in colonnes:
                reference = aero.calculer(df.assign(dm=0.0))
                s["dCm_dm"] = s["Cm"] - reference["Cm"].to_numpy()
        if "mdx_cp" in colonnes:
            s["mdx_cp"] = moins_delta_xcp(s)
        if "x_cp" in colonnes:
            with np.errstate(divide="ignore", invalid="ignore"):
                x = s["xcdg"] + aero.l_ref * s["Cm"] / s["CN"]
            s["x_cp"] = x.where(s["alpha"].abs() >= 1.0)
        rendues = [c for c in dict.fromkeys([*NOMS, "idomai", *aero.coefficients, "Cz", "Cx", "Cy_aero", "finesse",
                                              "vitesse", "pdyn", *colonnes]) if c in s.columns]
        return {"colonnes": {c: [_json(x) for x in s[c].tolist()] for c in rendues}, "n": n}


def lire_annotations(dossier: Path) -> dict[str, Any] | None:
    chemin = dossier / ANNOTATIONS
    if not chemin.exists():
        return None
    return dict(json.loads(chemin.read_text(encoding="utf-8")))


def ecrire_annotations(dossier: Path, etat: Any) -> None:
    """Écrit l'état utilisateur ; refuse ce qui n'en est pas un (le site ne doit pas écraser le fichier par erreur)."""
    if not isinstance(etat, dict) or not isinstance(etat.get("version"), int) or not isinstance(etat.get("vues", {}), dict):
        raise ErreurRequete("annotations : un objet {version, vues, rapport, ajouts} est attendu")
    texte = json.dumps(etat, ensure_ascii=False, indent=1, allow_nan=False)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=dossier, prefix=".annotations-", suffix=".json",
                                     delete=False) as f:
        f.write(texte)
    os.replace(f.name, dossier / ANNOTATIONS)


class _Gestionnaire(SimpleHTTPRequestHandler):
    calculateur: Calculateur
    dossier: Path
    journal: Callable[[str], None]
    #: un site dans un sous-dossier (COMPARAISON/) a son calculateur et ses annotations
    sous_sites: dict[str, Calculateur]

    def _adresse(self) -> tuple[str, Calculateur, Path]:
        """``/COMPARAISON/api/etat`` → ``("/api/etat", son calculateur, son dossier)``."""
        chemin = self.path.split("?", 1)[0]
        for sous, calculateur in self.sous_sites.items():
            if chemin.startswith(f"/{sous}/api/"):
                return chemin[len(sous) + 1:], calculateur, self.dossier / sous
        return chemin, self.calculateur, self.dossier

    def log_message(self, format: str, *args: Any) -> None:
        if "/api/calcul" in self.path:
            self.journal(format % args)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _repondre(self, code: int, corps: Any) -> None:
        self._envoyer(code, json.dumps(corps, ensure_ascii=False, allow_nan=False).encode("utf-8"), "application/json; charset=utf-8")

    def _envoyer(self, code: int, donnees: bytes, type_: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(donnees)))
        self.end_headers()
        self.wfile.write(donnees)

    def do_GET(self) -> None:
        chemin, calculateur, dossier = self._adresse()
        if chemin == "/api/etat":
            self._repondre(200, {**calculateur.etat(), "fichier": str(dossier / ANNOTATIONS)})
        elif chemin == "/api/annotations":
            try:
                self._repondre(200, {"annotations": lire_annotations(dossier)})
            except (OSError, ValueError) as erreur:
                self._repondre(500, {"erreur": f"{ANNOTATIONS} illisible : {erreur}"})
        elif chemin.startswith("/api/"):
            self._repondre(404, {"erreur": f"adresse inconnue : {chemin}"})
        else:
            super().do_GET()

    def do_POST(self) -> None:
        chemin, calculateur, dossier = self._adresse()
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            self._repondre(415, {"erreur": "Content-Type: application/json attendu"})
            return
        taille = int(self.headers.get("Content-Length") or 0)
        if taille > MAX_CORPS:
            self._repondre(413, {"erreur": f"requête de {taille} octets : {MAX_CORPS} au plus"})
            return
        try:
            corps = json.loads(self.rfile.read(taille).decode("utf-8"))
            if chemin == "/api/calcul":
                self._repondre(200, calculateur.calculer(corps))
            elif chemin == "/api/annotations":
                ecrire_annotations(dossier, corps)
                self._repondre(200, {"ok": True})
            elif chemin == "/api/figure":
                format_, image = figure(corps)
                self._envoyer(200, image, TYPES[format_])
            elif chemin == "/api/rapport":
                self._repondre(200, self._rapport(corps, dossier))
            elif chemin == "/api/word":
                self._repondre(200, self._word(corps, dossier))
            else:
                self._repondre(404, {"erreur": f"adresse inconnue : {chemin}"})
        except (ErreurRequete, json.JSONDecodeError, UnicodeDecodeError) as erreur:
            self._repondre(400, {"erreur": str(erreur)})
        except Exception as erreur:
            self._repondre(500, {"erreur": f"{type(erreur).__name__} : {erreur}"})


    def _rapport(self, corps: Any, dossier: Path) -> dict[str, Any]:
        from . import rapport

        with _VERROU_TRACE:
            try:
                pages = rapport.ecrire(corps, dossier / RAPPORT, lambda i, n, nom: self.journal(f"rapport : vue {i}/{n}, {nom}"))
            except rapport.ErreurRapport as erreur:
                raise ErreurRequete(str(erreur)) from erreur
        self.journal(f"rapport : {pages} pages dans {dossier / RAPPORT}")
        return {"fichier": str(dossier / RAPPORT), "adresse": RAPPORT, "pages": pages}


    def _word(self, corps: Any, dossier: Path) -> dict[str, Any]:
        from . import rapport, word

        with _VERROU_TRACE:
            try:
                figures = word.ecrire(corps, dossier / WORD, lambda i, n, nom: self.journal(f"Word : vue {i}/{n}, {nom}"))
            except rapport.ErreurRapport as erreur:
                raise ErreurRequete(str(erreur)) from erreur
        self.journal(f"Word : {figures} figures dans {dossier / WORD}")
        return {"fichier": str(dossier / WORD), "adresse": WORD, "figures": figures}


def figure(vue: Any) -> tuple[str, bytes]:
    """``(format, image)`` d'une vue décrite par le site (``format``, ``titre``, ``sous``, ``blocs``, ``silhouette``)."""
    from . import rapport, rendu

    if not isinstance(vue, dict) or not isinstance(vue.get("blocs"), list):
        raise ErreurRequete("la description d'une vue est attendue")
    format_ = vue.get("format", "svg")
    if format_ not in TYPES:
        raise ErreurRequete(f"format {format_!r} inconnu : {', '.join(TYPES)}")
    blocs = [rapport.avec_image(b, vue.get("silhouette")) for b in vue["blocs"]]
    with _VERROU_TRACE:
        try:
            return format_, rendu.octets({**vue, "blocs": blocs}, format_)
        except rendu.SansFigure as erreur:
            raise ErreurRequete(str(erreur)) from erreur


def creer_serveur(calculateur: Calculateur, dossier: Path, port: int = 0,
                  journal: Callable[[str], None] = lambda _m: None,
                  sous_sites: dict[str, Calculateur] | None = None) -> ThreadingHTTPServer:
    """Le serveur, pas encore démarré (``serve_forever``) ; ``port`` 0 : un port libre.

    ``sous_sites`` : ``{sous-dossier: Calculateur}`` des autres sites de ``dossier``.
    """
    gestionnaire = type("Gestionnaire", (_Gestionnaire,), {"calculateur": calculateur, "dossier": Path(dossier),
                                                           "journal": staticmethod(journal), "sous_sites": sous_sites or {}})
    return ThreadingHTTPServer(("127.0.0.1", port), partial(gestionnaire, directory=str(dossier)))
