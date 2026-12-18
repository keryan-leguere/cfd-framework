"""En-tête et grille de toutes les figures : titre en gras noir, conditions en gris en dessous.

Remplace le titre de batch_plot (« C_m vs. α (M=0.8) ») par deux lignes : la grandeur
contre l'abscisse, puis le point de vol écrit à la française (« M = 0,80 · Z = 3 000 m »)
et une note propre à la grandeur (où sont pris les moments, à quel point…).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: Libellé et unité de chaque clé de point de vol, pour le sous-titre.
CONDITIONS = {
    "mach": ("M", ""),
    "altitude": ("Z", " m"),
    "alpha": ("α", "°"),
    "beta": ("β", "°"),
    "dm": ("δm", "°"),
    "dn": ("δn", "°"),
    "dl": ("δl", "°"),
    "pp1": ("PP1", ""), "pp2": ("PP2", ""), "pp3": ("PP3", ""),
    "configuration": ("", ""),
}


def nombre(valeur: Any) -> str:
    """0.8 → « 0,80 » ; 3000 → « 3 000 » ; un texte reste tel quel."""
    if isinstance(valeur, str):
        return valeur
    v = float(valeur)
    if v.is_integer() and abs(v) >= 100:
        texte = f"{int(v):,}".replace(",", "\u00a0")  # espace insécable
    elif v.is_integer():
        texte = f"{int(v)}"
    else:
        texte = (f"{v:.2f}" if abs(v) < 10 else f"{v:.1f}").replace(".", ",")
    return texte.replace("-", "−")  # signe moins typographique, entiers compris (« δm = −15° »)


def conditions(valeurs: dict[str, Any]) -> str:
    morceaux = []
    for cle, valeur in valeurs.items():
        libelle, unite = CONDITIONS.get(cle, (cle, ""))
        morceaux.append(f"{libelle} = {nombre(valeur)}{unite}" if libelle else nombre(valeur))
    return " · ".join(morceaux)


def grille(ax: Any) -> None:
    """Grille fine sous les courbes : principale grise continue, secondaire pointillée plus claire."""
    ax.set_axisbelow(True)
    ax.minorticks_on()
    ax.grid(True, which="major", color="0.85", lw=0.5, ls="-")
    ax.grid(True, which="minor", color="0.92", lw=0.4, ls=(0, (1, 2)))


@dataclass(frozen=True)
class Entete:
    """Le crochet d'en-tête. ``notes`` : ``{y_key: texte}`` ajouté aux conditions."""

    notes: tuple[tuple[str, str], ...] = ()
    #: clés superposées sur les planches « overlay » : retirées des conditions (la légende les porte)
    superpose: tuple[str, ...] = ()
    #: altitude de calcul (m), dite quand ni l'abscisse ni les conditions ne la donnent ; ``None`` : sans objet
    altitude: float | None = None
    #: dit avant les conditions : la configuration d'une planche de comparaison
    contexte: str = ""
    #: palette des courbes superposées (``cfd_validation.report.palettes.COURBES``) ; « auto » : celle de cfd-plot
    palette: str = "auto"
    #: les points de vol nommés, ``((nom, mach, altitude), …)`` : leur nom est dit avant les conditions
    points: tuple[tuple[str, float, float], ...] = ()

    def _nommees(self, valeurs: dict[str, Any]) -> str:
        """Les conditions, précédées du nom du point de vol qu'elles décrivent."""
        texte = conditions(valeurs)
        for nom, mach, altitude in self.points:
            if (valeurs.get("mach"), valeurs.get("altitude")) == (mach, altitude):
                return f"{nom} : {texte}"
        return texte

    def __call__(self, fig: Any, ax: Any, context: Any) -> None:
        import cfd_plot as cp

        if context.carto_sweep_key is not None:
            return
        grille(ax)
        y = context.y_spec.get("symbol") or context.y_key
        x = context.x_spec.get("symbol") or context.sweep_key
        titre = f"{y} vs. {x}"
        note = dict(self.notes).get(context.y_key, "")
        valeurs = {**context.flight_point, **context.fixed_sweeps}
        if self.altitude is not None and "altitude" not in valeurs and context.sweep_key != "altitude":
            note = " · ".join(t for t in (conditions({"altitude": self.altitude}), note) if t)
        if self.contexte:
            note = " · ".join(t for t in (self.contexte, note) if t)
        if context.fold_kind == "y":
            # planche « toutes les grandeurs d'un point de vol » : batch_plot titre la planche
            cp.set_title(ax, f"{y}", fontsize=9, fontweight="bold", color="black")
            return
        if context.fold_layout == "subplot":
            if getattr(fig, "_suptitle", None) is None:
                cp.set_suptitle(fig, "")
            fig._suptitle.set_text(titre)
            fig._suptitle.set_fontweight("bold")
            cp.set_title(ax, self._nommees(valeurs), fontsize=8.5, fontweight="normal", color="0.45")
            return
        if context.fold_layout == "overlay":
            _recolorer(ax, self.palette)
            _franciser_legende(ax)
            restant = {k: v for k, v in valeurs.items() if k not in self.superpose}
            ligne = " · ".join(t for t in (self._nommees(restant), note) if t)
        else:
            ligne = " · ".join(t for t in (self._nommees(valeurs), note) if t)
        if getattr(fig, "_suptitle", None) is not None:
            fig._suptitle.set_text("")
        cp.set_title(ax, titre, fontsize=10, fontweight="bold", color="black")
        if ligne:
            sous_titre = cp.set_subtitle(ax, ligne, fontsize=8.5, fontweight="normal", color="0.45")
            if self.contexte:  # la configuration en plus : un sous-titre plus large que la figure écraserait le tracé
                _tenir_en_largeur(fig, sous_titre)


def _tenir_en_largeur(fig: Any, texte: Any, part: float = 0.8) -> None:
    """Réduit un texte centré sur les axes jusqu'à ce qu'il tienne dans ``part`` de la figure."""
    largeur = texte.get_window_extent(fig.canvas.get_renderer()).width
    if largeur > part * fig.bbox.width:
        texte.set_fontsize(max(5.0, texte.get_fontsize() * part * fig.bbox.width / largeur))


def _recolorer(ax: Any, palette: str) -> None:
    """Une teinte de la palette par condition superposée ; les traits, qui disent la configuration, restent."""
    import re

    from matplotlib.colors import same_color

    from cfd_validation.report.palettes import couleurs_courbes

    lignes = [(ligne_, str(ligne_.get_label()).split(" · ", 1)[-1]) for ligne_ in ax.get_lines()
              if not str(ligne_.get_label()).startswith("_")]
    noms = list(dict.fromkeys(condition for _, condition in lignes))
    nombres = [re.search(r"=\s*(-?[0-9.]+(?:e[-+]?[0-9]+)?)", nom) for nom in noms]
    couleurs = couleurs_courbes(palette, [float(m.group(1)) if m else float(k) for k, m in enumerate(nombres)])
    if couleurs is None:
        return
    teinte = dict(zip(noms, couleurs))
    legende = ax.get_legend()
    poignees = getattr(legende, "legend_handles", None) or getattr(legende, "legendHandles", None) or []  # 3.7 / avant
    textes = legende.get_texts() if legende is not None else []
    lignes += [(h, t.get_text().split(" · ", 1)[-1]) for h, t in zip(poignees, textes) if hasattr(h, "get_markeredgecolor")]
    for ligne_, condition in lignes:
        avant, apres = ligne_.get_color(), teinte.get(condition)
        if apres is None:
            continue
        for quoi in ("markeredgecolor", "markerfacecolor"):
            actuelle = getattr(ligne_, f"get_{quoi}")()
            if same_color(actuelle, avant):
                getattr(ligne_, f"set_{quoi}")(apres)
        ligne_.set_color(apres)


def _franciser_legende(ax: Any) -> None:
    """« Décollage (plein) · M=0.95 » → « Décollage (plein) · M = 0,95 » (libellés des planches superposées)."""
    import re

    legende = ax.get_legend()
    textes = list(legende.get_texts()) if legende is not None else []
    for ligne in ax.get_lines():
        etiquette = str(ligne.get_label())
        if not etiquette.startswith("_"):
            ligne.set_label(_franciser(etiquette, re))
    for texte in textes:
        texte.set_text(_franciser(texte.get_text(), re))
    _factoriser_legende(ax)


def _factoriser_legende(ax: Any) -> None:
    """« Config · Z = … » croisés : une entrée par couleur (condition) + une par trait (configuration).

    Deux configurations superposées sur quatre altitudes donnaient huit entrées, une
    légende qui masquait des courbes. Quand chaque condition a sa couleur et chaque
    configuration son trait — et seulement alors, vérifié —, les courbes perdent leur
    libellé au profit de lignes vides témoins : toute légende reconstruite plus tard
    (``loc="best"`` d'un autre crochet) reprend la version courte.
    """
    lignes = [ligne_ for ligne_ in ax.get_lines()
              if not str(ligne_.get_label()).startswith("_") and " · " in str(ligne_.get_label())]
    if len(lignes) <= 4:
        return
    paires = [str(ligne_.get_label()).split(" · ", 1) for ligne_ in lignes]
    couleur: dict[str, Any] = {}
    trait: dict[str, Any] = {}
    for (source, condition), ligne_ in zip(paires, lignes):
        c, s = ligne_.get_color(), ligne_.get_linestyle()
        if couleur.setdefault(condition, c) != c or trait.setdefault(source, s) != s:
            return
    if len(set(map(str, couleur.values()))) != len(couleur) or len(set(trait.values())) != len(trait):
        return
    legende = ax.get_legend()
    taille = legende.get_texts()[0].get_fontsize() if legende is not None and legende.get_texts() else None
    for ligne_ in lignes:
        ligne_.set_label(f"_{ligne_.get_label()}")
    epaisseur = lignes[0].get_linewidth()
    for condition, c in couleur.items():
        ax.plot([], [], color=c, ls="-", lw=epaisseur, label=condition)
    for source, s in trait.items():
        ax.plot([], [], color="0.2", ls=s, lw=epaisseur, label=source)
    if legende is not None:
        # deux colonnes (conditions | configurations) et un peu d'air en haut : la légende, même
        # courte, tombait encore sur les courbes quand elles occupent toute la hauteur
        bas, haut = ax.get_ylim()
        ax.set_ylim(bas, haut + 0.22 * (haut - bas))
        ax.legend(loc="upper right", fontsize=taille, ncol=2)


def _franciser(texte: str, re: Any) -> str:
    def remplacer(m: Any) -> str:
        cle = m.group(1)
        return f"{cle} = {nombre(float(m.group(2)))}"

    return str(re.sub(r"([^\s·=]+)=(-?[0-9.]+(?:e[-+]?[0-9]+)?)", remplacer, texte))
