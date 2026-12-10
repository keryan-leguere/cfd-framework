"""Les tirages d'un modèle dispersé, hors du code et hors de son encapsulation.

Le code ne tire rien : il reçoit des biais et des facteurs d'échelle déjà tirés
(chez MODELE_AERO, par la phase AERDSP). :class:`Dispersions` fait tout le reste,
à partir du seul fichier des lois ::

    DISPERSIONS = Dispersions("lois_dispersion.yaml")

    DISPERSIONS.completer(defauts)            # + les arguments neutres (biais 0, facteur 1…)
    DISPERSIONS.croiser(df, 300, graine=1)    # chaque ligne de df × 300 tirages, colonne « tirage »
    DISPERSIONS.croiser(df)                   # un tirage neutre, numéro 0
    DISPERSIONS.vers_cfd_dispersion(sortie)   # bcx, fcx → CX_Biais, CX_FE

``Dispersions(None)`` est un modèle sans dispersion : rien n'est ajouté nulle
part, et demander un tirage est une erreur. L'encapsulation s'écrit donc pareil
dans les deux cas.

**Sondes** : le code encadre chaque dispersion de deux sondes, la valeur
*nominale* juste avant et la valeur *dispersée* juste après. Leurs noms se
déclarent une fois (``{c}`` : le coefficient en minuscules). La nominale n'est
pas forcément la valeur lue dans une table : un calcul peut s'intercaler.

cfd-dispersion n'est importé qu'au premier tirage (neutre compris) ; le fichier
est relu quand son contenu change.
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd

from cfd_validation.data.dispersion import ErreurDispersion, LoisModele, lire_lois_modele

__all__ = ["COLONNE_TIRAGE", "Dispersions"]

#: Colonne du numéro de tirage, celle qu'attend cfd-dispersion (``COLONNE_NUMERO``).
COLONNE_TIRAGE = "tirage"


def importer_cfd_dispersion() -> ModuleType:
    """cfd-dispersion, importé seulement quand il faut tirer."""
    try:
        return importlib.import_module("cfd_dispersion")
    except ImportError as erreur:
        raise ErreurDispersion(
            "cfd-dispersion n'est pas installé (pip install -e tools/cfd-dispersion) : il faut pour les lois de "
            "dispersion — tirages, et tirage neutre (valeurs par défaut des arguments dispersés) ; modèle sans "
            "dispersion : Dispersions(None)") from erreur


class Dispersions:
    """Les dispersions d'un modèle : ses lois, ses arguments, ses sondes, ses tirages.

    Parameters
    ----------
    fichier
        Le YAML des lois (:mod:`cfd_validation.data.dispersion`) ; ``None`` : pas de dispersion.
    sonde_nominale, sonde_dispersee
        Noms des sondes qui encadrent la dispersion d'un coefficient, ``{c}`` = son nom
        en minuscules.
    """

    def __init__(self, fichier: str | Path | None, *, sonde_nominale: str = "valid_dsp_{c}_nom",
                 sonde_dispersee: str = "valid_dsp_{c}") -> None:
        self.fichier = None if fichier is None else Path(fichier)
        self.sonde_nominale = sonde_nominale
        self.sonde_dispersee = sonde_dispersee
        self._lues: tuple[bytes, LoisModele] | None = None
        self._neutre: tuple[LoisModele, dict[str, float]] | None = None

    def __repr__(self) -> str:
        return f"Dispersions({str(self.fichier) if self.fichier else None!r})"

    def __bool__(self) -> bool:
        """Faux pour un modèle sans dispersion."""
        return self.fichier is not None

    # -- ce que dit le fichier -------------------------------------------------

    @property
    def lues(self) -> LoisModele:
        """Le fichier des lois, vérifié ; relu si son contenu a changé. Sans cfd-dispersion."""
        if self.fichier is None:
            raise ErreurDispersion("modèle sans dispersion (Dispersions(None))")
        contenu = self.fichier.read_bytes() if self.fichier.is_file() else b""
        if self._lues is None or self._lues[0] != contenu:
            self._lues = (contenu, lire_lois_modele(self.fichier))
        return self._lues[1]

    @property
    def convention(self) -> str:
        """La relation que le code applique (``lineaire`` : c' = B + F · c)."""
        return self.lues.convention

    @property
    def correspondance(self) -> dict[str, tuple[str | None, str]]:
        """Coefficient → (argument du biais | None, argument du facteur) ; vide sans dispersion."""
        return dict(self.lues.correspondance) if self else {}

    @property
    def arguments(self) -> tuple[str, ...]:
        """Les arguments du code que les lois remplissent, coefficient après coefficient."""
        return tuple(n for paire in self.correspondance.values() for n in paire if n is not None)

    @property
    def sondes(self) -> dict[str, tuple[str, str]]:
        """Coefficient → (sonde nominale, sonde dispersée)."""
        return {c: (self.sonde_nominale.format(c=c.lower()), self.sonde_dispersee.format(c=c.lower()))
                for c in self.correspondance}

    # -- tirages -----------------------------------------------------------------

    def lois(self) -> Any:
        """Les lois lues par cfd-dispersion : un ``JeuDeLois``."""
        lues = self.lues
        return importer_cfd_dispersion().charger_lois(lues.table, correlation=lues.correlation)

    def colonnes_du_tirage(self, tirage: Mapping[str, Mapping[str, float]]) -> dict[str, float]:
        """Un tirage ``{coeff: {"Biais": b, "FE": f}}`` → ``{argument du code: valeur}``.

        Refusés : un coefficient en trop ou en moins, un biais là où le code n'a qu'un
        facteur, un tirage fait dans une autre convention que celle des lois.
        """
        correspondance = self.correspondance
        conv = getattr(tirage, "convention", None)
        nom_conv = getattr(conv, "nom", conv)
        if nom_conv is not None and nom_conv != self.convention:
            raise ErreurDispersion(f"tirage en convention {nom_conv!r}, le code applique {self.convention!r}")
        inconnus = sorted(set(tirage) - set(correspondance))
        manquants = sorted(set(correspondance) - set(tirage))
        if inconnus or manquants:
            raise ErreurDispersion("tirage : " + " ; ".join(
                m for m in (f"{', '.join(inconnus)} hors des lois" if inconnus else "",
                            f"{', '.join(manquants)} manquant(s)" if manquants else "") if m))
        args: dict[str, float] = {}
        for coeff, (arg_biais, arg_fe) in correspondance.items():
            biais = float(tirage[coeff].get("Biais", 0.0))
            if arg_biais is not None:
                args[arg_biais] = biais
            elif biais != 0.0:
                raise ErreurDispersion(f"tirage[{coeff!r}] : biais {biais!r}, le code n'a qu'un facteur "
                                       "d'échelle pour ce coefficient")
            args[arg_fe] = float(tirage[coeff]["FE"])
        return args

    def tirage_neutre(self) -> dict[str, float]:
        """Les arguments qui ne dispersent rien, résolus par cfd-dispersion depuis la convention."""
        if not self:
            return {}
        lues = self.lues
        if self._neutre is None or self._neutre[0] is not lues:
            cd = importer_cfd_dispersion()
            neutre = cd.tirage_neutre(cd.charger_lois(lues.table), convention_=lues.convention)
            self._neutre = (lues, self.colonnes_du_tirage(neutre))
        return dict(self._neutre[1])

    def completer(self, defauts: Mapping[str, Any]) -> dict[str, Any]:
        """``defauts`` (valeurs d'init du modèle) plus le tirage neutre des arguments dispersés."""
        deja = sorted(set(defauts) & set(self.arguments))
        if deja:
            raise ErreurDispersion(f"{', '.join(deja)} : valeur écrite dans les défauts d'init et tirée des "
                                   "lois — la retirer des défauts (le tirage neutre la remplit)")
        return {**defauts, **self.tirage_neutre()}

    def croiser(self, entrees: pd.DataFrame, n_tirage: int | None = None, *, graine: int | None = None,
                methode: str = "mc") -> pd.DataFrame:
        """Chaque ligne de ``entrees`` × chaque tirage : arguments dispersés et colonne ``tirage`` posés.

        ``n_tirage=None`` : un seul tirage, neutre, numéro 0 (les arguments absents
        prendront leur valeur par défaut). Sinon ``n_tirage`` tirages des lois, le
        même lot à toutes les lignes, tirage en boucle externe : les phases d'init
        du code ne sont rappelées qu'au changement de tirage.
        """
        if not self:
            if n_tirage is not None:
                raise ErreurDispersion("modèle sans dispersion : n_tirage impossible")
            return entrees
        if n_tirage is None:
            return entrees if COLONNE_TIRAGE in entrees.columns else entrees.assign(**{COLONNE_TIRAGE: 0})
        if isinstance(n_tirage, bool) or not isinstance(n_tirage, int) or n_tirage < 1:
            raise ErreurDispersion(f"n_tirage = {n_tirage!r} : un entier ≥ 1 est attendu (None : tirage neutre)")
        deja = [n for n in (*self.arguments, COLONNE_TIRAGE) if n in entrees.columns]
        if deja:
            raise ErreurDispersion(f"colonne(s) {', '.join(deja)} déjà présente(s) : le tirage se donne par "
                                   "n_tirage ou par les colonnes, pas les deux")
        lot = importer_cfd_dispersion().tirer_lot(self.lois(), n_tirage, graine=graine,
                                                  convention_=self.convention, methode=methode)
        base = entrees.reset_index(drop=True)
        return pd.concat([base.assign(**self.colonnes_du_tirage(t), **{COLONNE_TIRAGE: t.numero}) for t in lot],
                         ignore_index=True)

    # -- vers cfd-dispersion -------------------------------------------------------

    def vers_cfd_dispersion(self, sortie: pd.DataFrame, *, sondes: bool | None = None) -> pd.DataFrame:
        """Une sortie élémentaire au format de cfd-dispersion (``valider_lot``, figures).

        Les arguments dispersés sont renommés ``<COEFF>_Biais`` / ``<COEFF>_FE`` (biais 0
        pour un facteur seul). ``sondes`` : ``None`` ajoute ``<COEFF>`` (dispersée) et
        ``<COEFF>_nominal`` pour les coefficients dont la sortie a les deux sondes ;
        ``True`` les exige toutes ; ``False`` n'en ajoute aucune.
        """
        correspondance = self.lues.correspondance
        manquantes = [n for n in (*self.arguments, COLONNE_TIRAGE) if n not in sortie.columns]
        if manquantes:
            raise ErreurDispersion(f"colonne(s) absente(s) de la sortie : {', '.join(manquantes)} "
                                   "(la sortie du calcul élémentaire est attendue)")
        if sondes:
            self.verifier_sondes(sortie)
        plat = sortie.copy()
        renommer: dict[str, str] = {}
        for coeff, (arg_biais, arg_fe) in correspondance.items():
            if arg_biais is None:
                plat[f"{coeff}_Biais"] = 0.0
            else:
                renommer[arg_biais] = f"{coeff}_Biais"
            renommer[arg_fe] = f"{coeff}_FE"
            nominale, dispersee = self.sondes[coeff]
            if sondes is not False and nominale in sortie.columns and dispersee in sortie.columns:
                plat[coeff] = sortie[dispersee]
                plat[f"{coeff}_nominal"] = sortie[nominale]
        return plat.rename(columns=renommer)

    def verifier_sondes(self, sortie: pd.DataFrame) -> None:
        """Toutes les sondes de dispersion dans la sortie, sinon une erreur qui nomme celles qui manquent."""
        absentes = {c: [n for n in paire if n not in sortie.columns] for c, paire in self.sondes.items()}
        detail = " ; ".join(f"{c} : {', '.join(noms)}" for c, noms in absentes.items() if noms)
        if detail:
            presentes = sorted(str(c) for c in sortie.columns if str(c).startswith("valid_"))
            raise ErreurDispersion(
                f"sonde(s) de dispersion absente(s) de la sortie du code — {detail}.\n"
                f"  Noms attendus : {self.sonde_nominale!r} (nominale) et {self.sonde_dispersee!r} (dispersée), "
                f"déclarés dans Dispersions(…).\n"
                f"  Sondes que le code rend : {', '.join(presentes) or 'aucune'}")
