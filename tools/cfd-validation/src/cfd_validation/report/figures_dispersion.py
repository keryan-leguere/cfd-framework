"""Figures du test des dispersions, tracées par cfd-dispersion (SVG).

``01_lois`` et ``02_loi_delivree`` : un damier des verdicts (lois tirées contre
lois appliquées ; loi délivrée par point de vol). ``HISTOGRAMMES/`` : chaque
grandeur contre sa loi, à chaque point de vol. ``TIRAGES/`` : deux tirages par
point de vol, avec la valeur du code contre celle recalculée.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from cfd_validation.engine.controle_dispersion import COLONNE_PDV, ResultatDispersion
from cfd_validation.engine.dispersion import COLONNE_TIRAGE, importer_cfd_dispersion
from cfd_validation.report.figures import _cfd_plot

__all__ = ["TIRAGES_TRACES", "tracer_figures_dispersion"]

#: Tirages dessinés un par un à chaque point de vol.
TIRAGES_TRACES = 2


def tracer_figures_dispersion(res: ResultatDispersion, dossier: Path, *, n_jobs: int = -1) -> list[Path]:
    """Les figures du test sous ``dossier`` ; lève ``FiguresIndisponibles`` sans cfd-plot."""
    _cfd_plot()  # pose aussi le rendu hors écran
    cd = importer_cfd_dispersion()
    import matplotlib.pyplot as plt

    dossier.mkdir(parents=True, exist_ok=True)
    avant = set(dossier.rglob("*.svg"))
    lois_12 = pd.concat([res.controle("C1").detail.assign(lot="tirées (C1)"),
                         res.controle("C2").detail.assign(lot="appliquées par le code (C2)")], ignore_index=True)
    colonnes = ["coefficient", "composante", "valide", "motif"]
    for verdicts, nom, titre in (
            (lois_12[["lot", *colonnes]], "01_lois", "Lois de construction : tirées et appliquées"),
            (res.controle("C5").detail[[COLONNE_PDV, *colonnes]], "02_loi_delivree",
             "C5 — loi de la grandeur délivrée, par point de vol")):
        fig, _ = cd.figure_synthese(verdicts, titre_=titre)
        cd.enregistrer(fig, dossier / nom, formats=("svg",))
        plt.close(fig)

    plat = res.tableau_plat[[COLONNE_PDV, COLONNE_TIRAGE,
                             *(f"{c}{s}" for c in res.lois for s in ("_Biais", "_FE", "", "_nominal"))]]
    commun = {
        "points_de_vol": {COLONNE_PDV: {"values": list(res.neutre[COLONNE_PDV]), "label": "point",
                                        "save_name": "PDV", "unit": ""}},
        "lois": res.lois, "convention_": res.dispersions.convention, "formats": ("svg",),
        "n_jobs": n_jobs, "rapport": False,
    }
    cd.figures_histogramme_par_pdv(plat, racine=dossier / "HISTOGRAMMES", matrice=False, **commun)
    cd.figures_tirage_par_pdv(plat, racine=dossier / "TIRAGES", max_tirages=TIRAGES_TRACES,
                              par_coefficient=False, **commun)
    return sorted(set(dossier.rglob("*.svg")) - avant)
