"""cfd-validation — utilitaires de vérification de code (Fortran 77, C), tracés et documentés.

Premier contrôle : le **test d'intégration**. Le même code, exécuté dans deux
environnements, produit-il les mêmes sorties ? ::

    from cfd_validation import valider_integration

    resultat = valider_integration(
        reference, test,
        entrees=["Mach", "alpha", "beta"],
        sorties=["CN", "CA", "Cm"],
        tolerances={"Cm": {"rtol": 1e-6, "justification": "sommation réordonnée"}},
        sortie="VALIDATION_INTEGRATION",
    )
    resultat.conforme

Deuxième contrôle : le **test de lecture de table**. Le code, appelé sur chaque
nœud de chaque table, rend-il la valeur de la table ? ::

    from cfd_validation import TableReference, valider_lecture_tables

    res = valider_lecture_tables(tables, evaluer=modele.calcul_aero_elementaire, defauts={...})

Troisième contrôle : le **test des bornes de table**. Appelé au-delà des bornes,
le code sature-t-il ou extrapole-t-il comme la consigne de chaque axe le demande ? ::

    from cfd_validation import valider_bornes_tables

    res = valider_bornes_tables(tables, evaluer=modele.calcul_aero_elementaire, defauts={...})

Quatrième contrôle : le **test d'interpolation de table**. Entre les nœuds, le
code rend-il l'interpolation multilinéaire de la table ? Il trace aussi les
**polaires** (``cfd_plot.batch_plot``), qui montrent les trois tests de table
d'un coup d'œil ::

    from cfd_validation import valider_interpolation_tables
    res = valider_interpolation_tables(tables, evaluer=modele.calcul_aero_elementaire, defauts={...})

Cinquième contrôle : le **test des formules**. Le code calcule-t-il ce que dit sa
spécification — reconstruction des coefficients, transport des moments — et
respecte-t-il ses symétries ? ::

    from cfd_validation import Formule, Symetrie, tirer_points, valider_formules
    res = valider_formules(formules, evaluer=modele.calcul_aero_elementaire,
                           points=pd.DataFrame(tirer_points(bornes, 2000)), symetries=[...])

Sixième contrôle : le **test des dispersions**. Les biais et facteurs d'échelle
suivent-ils leurs lois, et le code applique-t-il ceux qu'on lui donne ?
:class:`Dispersions` porte aussi les tirages du modèle, hors de son encapsulation ::

    from cfd_validation import Dispersions, valider_dispersion
    res = valider_dispersion(Dispersions("lois_dispersion.yaml"), evaluer=modele.calcul_aero_elementaire,
                             points_de_vol={...})

Hors contrôle, l'**inspection** : une page HTML autonome pour regarder les
tables déclarées, leurs lois de dispersion et ce que les contrôles en ont dit ::

    from cfd_validation import ecrire_inspection
    ecrire_inspection(tables, "inspection.html", lois="lois_dispersion.yaml", verifications=[...])
"""

from __future__ import annotations

__version__ = "0.1.0"

from cfd_validation.core.tolerance import Tolerance
from cfd_validation.data.specification import (
    ErreurSpecification,
    Specification,
    construire_specification,
)
from cfd_validation.engine.integration import ResultatIntegration, comparer
from cfd_validation.bornes_tables import valider_bornes_tables
from cfd_validation.data.tables import Dependance, ErreurTable, TableReference
from cfd_validation.engine.bornes_tables import BilanBornes, ResultatBornesTables, verifier_bornes
from cfd_validation.engine.lecture_tables import BilanTable, ResultatLectureTables, relire_tables
from cfd_validation.data.polaires import COURBES_MAX, Polaires
from cfd_validation.data.lecture import ErreurLecture, lire_table
from cfd_validation.engine.interpolation_tables import (
    BilanInterpolation,
    ResultatInterpolationTables,
    verifier_interpolation,
)
from cfd_validation.core.tirage import tirer_points
from cfd_validation.data.formules import ErreurFormule, Formule, Symetrie
from cfd_validation.engine.formules import BilanControle, ResultatFormules, verifier_formules
from cfd_validation.formules import valider_formules
from cfd_validation.data.dispersion import ErreurDispersion
from cfd_validation.engine.controle_dispersion import ControleDispersion, ResultatDispersion, verifier_dispersion
from cfd_validation.engine.dispersion import Dispersions
from cfd_validation.dispersion import valider_dispersion
from cfd_validation.inspection import ecrire_inspection
from cfd_validation.data.lois import ErreurLois, LoisDispersion, lire_lois
from cfd_validation.integration import valider_integration
from cfd_validation.interpolation_tables import valider_interpolation_tables
from cfd_validation.lecture_tables import valider_lecture_tables
from cfd_validation.polaires import tracer_polaires_tables
from cfd_validation.report.caracterisation import ecrire_caracterisation
from cfd_validation.report.suivi_calcul import SuiviCalcul

__all__ = [
    "__version__",
    "COURBES_MAX",
    "BilanBornes",
    "BilanControle",
    "BilanInterpolation",
    "BilanTable",
    "ControleDispersion",
    "Dispersions",
    "ErreurDispersion",
    "ErreurFormule",
    "ErreurLois",
    "ErreurLecture",
    "ErreurSpecification",
    "Dependance",
    "ErreurTable",
    "Formule",
    "ResultatBornesTables",
    "ResultatDispersion",
    "LoisDispersion",
    "ResultatFormules",
    "Polaires",
    "ResultatIntegration",
    "ResultatInterpolationTables",
    "ResultatLectureTables",
    "Specification",
    "SuiviCalcul",
    "Symetrie",
    "TableReference",
    "Tolerance",
    "comparer",
    "construire_specification",
    "ecrire_caracterisation",
    "ecrire_inspection",
    "lire_lois",
    "lire_table",
    "relire_tables",
    "tirer_points",
    "tracer_polaires_tables",
    "valider_bornes_tables",
    "valider_dispersion",
    "valider_formules",
    "valider_integration",
    "valider_interpolation_tables",
    "valider_lecture_tables",
    "verifier_bornes",
    "verifier_dispersion",
    "verifier_formules",
    "verifier_interpolation",
]
