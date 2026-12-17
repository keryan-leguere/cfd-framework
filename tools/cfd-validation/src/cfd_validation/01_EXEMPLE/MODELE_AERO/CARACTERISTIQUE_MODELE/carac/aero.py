"""Les appels du modèle : points neutres, plans croisés, et la traduction de ses noms.

``carac/`` travaille avec des noms courts (``mach``, ``alpha``, ``dm``…) ; le modèle a ceux de la
forme standard (``Mach``, ``alpha_deg``, ``DM``…). ``NOMS`` est la **seule** table qui les relie, et
``Aero.calculer`` le seul appel : changer de modèle ne touche à rien d'autre.

Calculé ici, et non demandé au modèle : la vitesse et la pression dynamique (cfd-atm,
atmosphère standard), et les coefficients du repère aérodynamique, α et β compris
(``axes_aerodynamiques``) — traînée ``Cx``, force latérale ``Cy_aero``, portance ``Cz``, ``finesse``.
"""

from __future__ import annotations

import time
import warnings
from collections.abc import Callable, Sequence
from functools import partial
from typing import Any

import numpy as np
import pandas as pd
from cfd_atm import AtmosphereModel
from cfd_atm.core.constants import GAMMA, R_AIR

from .modele import COEFFICIENTS, ENTREES, SORTIES_CONTROLE, SORTIES_REQUISES, ErreurModele, Source

#: Un appel dont la durée prévue dépasse ce temps (s) est coupé en paquets d'environ autant : l'avancement bouge.
DUREE_PAQUET = 2.0

#: nom court (celui de ``carac/``) → colonne de ``calcul_aero``
NOMS = {
    "mach": "Mach", "altitude": "Altitude_m", "alpha": "alpha_deg", "beta": "beta_deg",
    "dl": "DL", "dm": "DM", "dn": "DN", "p": "P_deg", "q": "Q_deg", "r": "R_deg",
    "alpha_point": "alpha_point", "beta_point": "beta_point", "xcdg": "xcdg", "ycdg": "ycdg", "zcdg": "zcdg",
    "ipropu": "iPropu", "pp1": "PP1", "pp2": "PP2", "pp3": "PP3",
}
ATMOSPHERE = AtmosphereModel.isa()


def axes_aerodynamiques(ca: Any, cy: Any, cn: Any, alpha_deg: Any, beta_deg: Any) -> tuple[Any, Any, Any]:
    """Les coefficients du **repère aérodynamique** à partir de ceux du repère corps : ``(Cx, Cy, Cz)``.

    Repère corps FRD, efforts ``(−CA, CY, −CN)`` ; repère aérodynamique : x_a selon la vitesse
    ``(cosα·cosβ, sinβ, sinα·cosβ)``, z_a = ``(−sinα, 0, cosα)`` dans le plan de symétrie, y_a = z_a × x_a.
    Traînée ``Cx = −F·x_a`` (> 0 vers l'arrière), force latérale ``Cy = F·y_a``, portance ``Cz = −F·z_a``
    (> 0 vers le haut) :

        Cx = CA·cosα·cosβ − CY·sinβ + CN·sinα·cosβ
        Cy = CA·cosα·sinβ + CY·cosβ + CN·sinα·sinβ
        Cz = CN·cosα − CA·sinα

    En incidence seule (β = 0) : ``Cx = CA·cosα + CN·sinα``, ``Cy = CY``. En incidence ou en dérapage,
    ``Cx ≠ CA`` et ``Cz ≠ CN`` : c'est ``Cz`` qui fait le facteur de charge.
    """
    a, b = np.radians(alpha_deg), np.radians(beta_deg)
    ca_, sa, cb, sb = np.cos(a), np.sin(a), np.cos(b), np.sin(b)
    cx = ca * ca_ * cb - cy * sb + cn * sa * cb
    cy_a = ca * ca_ * sb + cy * cb + cn * sa * sb
    cz = cn * ca_ - ca * sa
    return cx, cy_a, cz


def atmosphere(altitude: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Masse volumique (kg/m³) et vitesse du son (m/s), atmosphère standard."""
    t, p = ATMOSPHERE.temperature(altitude), ATMOSPHERE.pressure_geopotential(altitude)
    return np.asarray(p / (R_AIR * t)), np.asarray(np.sqrt(GAMMA * R_AIR * t))


class Aero:
    """Appels d'une ``Source``. ``mach`` : l'étendue de l'étude, pour un modèle sans bornes déclarées."""

    def __init__(self, source: Source, mach: tuple[float, float] | None = None,
                 avertir: Callable[[str, str], None] | None = None) -> None:
        self.source = source
        #: point de référence des moments (m, depuis le nez) ou ``None``, longueur et surface
        self.x_ref, self.l_ref, self.s_ref = source.x_ref, source.l_ref, source.s_ref
        self.parametres = tuple(NOMS)
        self.bornes = {court: source.bornes.get(nom, (None, None)) for court, nom in NOMS.items()}
        if None in self.bornes["mach"]:
            self.bornes["mach"] = mach or (0.3, 2.0)
        self.domaines = dict(source.domaines)
        self.hors_domaine = tuple(source.hors_domaine)
        self._hors_declare = source.hors_domaine_declare
        #: les coefficients que le site et les figures montrent : la forme standard, puis ceux déclarés en plus
        self.coefficients = (*COEFFICIENTS, *source.en_plus)
        self.avertir = avertir or (lambda section, message: None)
        self.appels = 0
        #: reçoit ``appel(points, secondes)`` après chaque paquet (``carac.avancement.Suivi``)
        self.suivi: Any = None
        self._cadence = 0.0  # secondes par point, au dernier appel

    # -- points ---------------------------------------------------------------

    def neutre(self, **valeurs: Any) -> dict[str, Any]:
        """Un point complet : tout à zéro (braquages nuls, sans rotation, propulsion éteinte),
        CDG au point de référence des moments (au nez s'il est inconnu), altitude 0 — puis ``valeurs``."""
        point: dict[str, Any] = {p: 0.0 for p in self.parametres}
        point.update(ipropu=0, xcdg=self.x_ref or 0.0)
        inconnus = sorted(set(valeurs) - set(point))
        if inconnus:
            raise KeyError(f"paramètre(s) inconnu(s) : {', '.join(inconnus)}")
        point.update(valeurs)
        return point

    def config(self, c: Any) -> dict[str, Any]:
        """CDG, propulsion et PP1 à PP3 d'une configuration de masse. ``vehicule.yaml`` et ``calcul_aero`` ont le même
        repère (nez, FRD) : seule l'unité change, mm → m."""
        return {"xcdg": c.xg_mm / 1000.0, "ycdg": c.yg_mm / 1000.0, "zcdg": c.zg_mm / 1000.0, "ipropu": c.ipropu,
                "pp1": c.pp1, "pp2": c.pp2, "pp3": c.pp3}

    @staticmethod
    def produit(**axes: Any) -> pd.DataFrame:
        """Produit croisé de colonnes (le dernier axe varie le plus vite)."""
        noms = list(axes)
        valeurs = [np.atleast_1d(np.asarray(axes[n], dtype=float)) for n in noms]
        grille = np.meshgrid(*valeurs, indexing="ij")
        return pd.DataFrame({n: g.ravel() for n, g in zip(noms, grille)})

    def plan(self, base: dict[str, Any], **axes: Any) -> pd.DataFrame:
        """Le produit des ``axes`` sur le point ``base`` (complété par ``neutre``)."""
        return self.completer(self.produit(**axes), base)

    def completer(self, df: pd.DataFrame, base: dict[str, Any]) -> pd.DataFrame:
        """Les lignes de ``df`` telles quelles, les paramètres absents pris dans ``base`` puis ``neutre``."""
        df = df.copy()
        point = self.neutre(**{k: v for k, v in base.items() if k not in df.columns})
        for k, v in point.items():
            if k not in df.columns:
                df[k] = v
        return df

    # -- appels ---------------------------------------------------------------

    def calculer(self, entrees: pd.DataFrame, n_tirage: int | None = None, *, graine: int | None = None) -> pd.DataFrame:
        """Le modèle sur ``entrees`` (noms courts) → les mêmes colonnes, puis ses sorties.

        ``n_tirage`` : chaque ligne rejouée pour chaque tirage, le tirage variant le moins
        vite, colonne ``tirage`` en plus.
        """
        donnees = entrees.reset_index(drop=True)
        self.appels += len(donnees) * (n_tirage or 1)
        standard = pd.DataFrame({nom: donnees[court] for court, nom in NOMS.items()})
        with warnings.catch_warnings(record=True) as recus:
            warnings.simplefilter("always")
            brut = self._appeler(standard) if n_tirage is None else self._appeler_disperse(standard, n_tirage, graine)
        for message in dict.fromkeys(str(w.message) for w in recus):
            self.avertir("modele", f"le modèle avertit : {message}")
        if n_tirage is not None:
            donnees = pd.concat([donnees] * n_tirage, ignore_index=True)
            standard = pd.concat([standard] * n_tirage, ignore_index=True)
        brut = controler_forme(brut, standard, self.source.en_plus)
        if n_tirage is not None:
            if "tirage" not in brut:
                raise ErreurModele("dispersions : pas de colonne « tirage » (le numéro du tirage) en sortie")
            donnees["tirage"] = brut["tirage"]
        # l'index et les colonnes de l'appelant (étiquettes de plan comprises) sont rendus tels quels
        sortie = donnees.assign(**{("idomai" if c == "iDomai" else c): brut[c]
                                   for c in (*SORTIES_REQUISES, *self.source.en_plus, *SORTIES_CONTROLE) if c in brut})
        sortie["dans_domaine"] = self.dans_domaine(sortie["idomai"].to_numpy())
        rho, son = atmosphere(sortie["altitude"].to_numpy(dtype=float))
        sortie["vitesse"] = sortie["mach"] * son
        sortie["pdyn"] = 0.5 * rho * sortie["vitesse"] ** 2
        sortie["Cx"], sortie["Cy_aero"], sortie["Cz"] = axes_aerodynamiques(
            sortie["CA"], sortie["CY"], sortie["CN"], sortie["alpha"], sortie["beta"])
        sortie["finesse"] = sortie["Cz"] / sortie["Cx"].where(sortie["Cx"] != 0.0)
        if n_tirage is None:
            sortie.index = entrees.index
        return sortie

    def _appeler(self, standard: pd.DataFrame) -> Any:
        """``calcul_aero``, muet s'il le faut ; un modèle lent reçoit ses points par paquets, dans l'ordre."""
        n, i = len(standard), 0
        rendus: list[Any] = []
        while i < n or not rendus:
            taille = n - i
            if self._cadence * taille > 1.5 * DUREE_PAQUET:
                taille = min(taille, max(1, int(DUREE_PAQUET / self._cadence)))
            paquet = standard if taille == n else standard.iloc[i:i + taille].reset_index(drop=True)
            i += taille
            rendus.append(self._mesurer(partial(self.source.fonction, paquet.copy()), taille, i >= n))
            if taille < n and not (isinstance(rendus[-1], pd.DataFrame) and len(rendus[-1]) == taille):
                return rendus[-1]  # la forme est fausse : controler_forme le dira
        return rendus[0] if len(rendus) == 1 else pd.concat(rendus, ignore_index=True)

    def _appeler_disperse(self, standard: pd.DataFrame, n_tirage: int, graine: int | None) -> Any:
        dispersee = self.source.dispersee
        if dispersee is None:
            raise ErreurModele(f"{self.source.titre} : pas de dispersions")
        return self._mesurer(lambda: dispersee(standard.copy(), n_tirage, graine), len(standard) * n_tirage, True)

    def _mesurer(self, appel: Callable[[], Any], points: int, entier: bool) -> Any:
        t0 = time.perf_counter()
        try:
            with self.source.silence():
                rendu = appel()
        except Exception:
            dit = self.source.silence.fin()
            if dit:
                self.avertir("modele", f"le modèle a échoué ; ses dernières lignes ({self.source.silence.journal}) :\n{dit}")
            raise
        secondes = time.perf_counter() - t0
        self._cadence = secondes / max(points, 1)
        if self.suivi is not None:
            self.suivi.appel(points, secondes, entier=entier)
        return rendu

    def dans_domaine(self, idomai: np.ndarray) -> np.ndarray:
        """Le seul endroit qui juge un ``iDomai`` : ni hors domaine, ni négatif sans nom.

        Quand vehicule.yaml dit ``hors_domaine``, sa liste décide seule.
        """
        idomai = np.asarray(idomai)
        dedans: np.ndarray = ~np.isin(idomai, self.hors_domaine)
        return dedans if self._hors_declare else dedans & ((idomai >= 0) | np.isin(idomai, list(self.domaines)))

    def domaine_mach(self, mach: np.ndarray, bases: Sequence[dict[str, Any]] = ({},)) -> np.ndarray:
        """``idomai`` le long d'un balayage de Mach, α = β = 0, braquages nuls (ce que montrent les bandes).

        ``bases`` : les configurations. À chaque Mach, celui de la première qui est dans le domaine : une
        bande « hors domaine » veut dire hors domaine pour toutes.
        """
        numeros = np.zeros(len(mach), dtype=int)
        trouve = np.zeros(len(mach), dtype=bool)
        for k, base in enumerate(bases or ({},)):
            lu = self.calculer(self.plan(base, mach=mach))["idomai"].to_numpy()
            prendre = ~trouve & (self.dans_domaine(lu) | (k == 0))
            numeros[prendre] = lu[prendre]
            trouve |= self.dans_domaine(lu)
        for n in sorted({int(i) for i in numeros[trouve]}):  # un domaine que le modèle ne nomme pas
            self.domaines.setdefault(n, f"domaine {n}")
        return numeros

    def plages_mach(self, bases: Sequence[dict[str, Any]] = ({},)) -> dict[int, tuple[float, float]]:
        """``{idomai: (premier Mach, premier Mach au-delà)}``, lu sur un balayage au centième (``domaine_mach``).

        Les limites des domaines sont dans le modèle : on les observe, on ne les recopie pas.
        """
        bas, haut = self.bornes["mach"]
        assert bas is not None and haut is not None
        mach = np.round(np.linspace(bas, haut, round(100 * (haut - bas)) + 1), 2)
        idomai = self.domaine_mach(mach, bases)
        plages = {}
        for numero in self.domaines:
            rangs = np.flatnonzero(idomai == numero)
            if rangs.size:
                plages[numero] = (float(mach[rangs[0]]), float(mach[min(rangs[-1] + 1, mach.size - 1)]))
        return plages

    def depend_de_l_altitude(self, machs: np.ndarray, altitudes: Sequence[float],
                             bases: Sequence[dict[str, Any]] = ({},)) -> tuple[str, ...]:
        """Les coefficients qui changent avec l'altitude, Mach fixé ; vide si le modèle n'en dépend pas.

        Cherché pour chaque configuration (``bases`` : un effet de jet n'existe que propulsion allumée)
        et à toutes les ``altitudes``. Vide : l'équilibre est calculé une fois par Mach et l'altitude
        n'entre que par la pression dynamique. Sinon il est refait à chaque altitude.
        Seuil : 1e-9 de l'amplitude du coefficient, au-dessus de l'arrondi.
        """
        touches: dict[str, None] = {}
        zs = sorted({float(z) for z in altitudes})
        for base in bases if len(zs) > 1 else ():
            d = self.plan(base, altitude=zs, mach=machs, alpha=[0.0, 8.0], beta=[0.0, 4.0], dm=[0.0, 10.0])
            s = self.calculer(d)
            for c in self.coefficients:
                v = s[c].to_numpy(dtype=float).reshape(len(zs), -1)
                fini = np.isfinite(v).all(axis=0)
                if fini.any() and np.ptp(v[:, fini], axis=0).max() > 1e-9 * max(float(np.abs(v[:, fini]).max()), 1e-12):
                    touches[c] = None
        return tuple(touches)


def controler_forme(brut: Any, entrees: pd.DataFrame, en_plus: tuple[str, ...] = ()) -> pd.DataFrame:
    """La sortie du modèle a la bonne forme : un tableau, une ligne par entrée, dans l'ordre, les colonnes requises.

    Vérifié à **chaque** appel : une ligne manquante ou déplacée donnerait des courbes fausses
    sans aucun message.
    """
    if not isinstance(brut, pd.DataFrame):
        raise ErreurModele(f"calcul_aero doit rendre un DataFrame, reçu {type(brut).__name__}")
    if len(brut) != len(entrees):
        raise ErreurModele(f"calcul_aero a rendu {len(brut)} ligne(s) pour {len(entrees)} : il en faut une par entrée, "
                           "dans l'ordre, y compris hors domaine (iDomai = 0)")
    absentes = [c for c in (*SORTIES_REQUISES, *en_plus) if c not in brut.columns]
    if absentes:
        minuscules = {str(c).lower(): str(c) for c in brut.columns}
        proches = [f"{minuscules[a.lower()]} → {a}" for a in absentes if a.lower() in minuscules]
        raise ErreurModele(f"calcul_aero ne rend pas {', '.join(absentes)}"
                           + (f" ; à renommer : {', '.join(proches)}" if proches else ""))
    brut = brut.reset_index(drop=True)
    for nom in ENTREES:  # rendues, les entrées prouvent l'ordre des lignes
        if nom in brut.columns:
            lu = pd.to_numeric(brut[nom], errors="coerce").to_numpy(dtype=float)
            faux = np.flatnonzero(~np.isclose(lu, entrees[nom].to_numpy(dtype=float), rtol=1e-9, atol=1e-9))
            if faux.size:
                i = int(faux[0])
                raise ErreurModele(f"calcul_aero a changé {nom} : ligne {i + 1}, {entrees[nom].iloc[i]:g} donné, {lu[i]:g} "
                                   "rendu — lignes réordonnées, ou colonne convertie en place ?")
    domaine = pd.to_numeric(brut["iDomai"], errors="coerce").to_numpy(dtype=float)
    if not np.all(np.isfinite(domaine)) or np.any(domaine != np.round(domaine)):
        raise ErreurModele("iDomai doit être un entier sur chaque ligne : 0 hors domaine, sinon le numéro du domaine")
    rendu: pd.DataFrame = brut.assign(iDomai=domaine.astype(int))
    return rendu
