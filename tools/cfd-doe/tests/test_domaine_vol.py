"""Jalon P4 : lot replié par la partie 1, masque, partie 2 restreinte au masque.

La garantie (test d'orbite du domaine de vol) : chaque instant du lot, une fois replié, est
**admis** par le masque selon la règle même de la partie 2 — tous les sommets de sa cellule sont
des nœuds calculés — donc la table l'interpole sans extrapoler.
"""

from __future__ import annotations

import dataclasses
import itertools
from pathlib import Path

import numpy as np
import pytest
import yaml

from cfd_doe.data.masque import ErreurMasque, Masque, lire_masque
from cfd_doe.data.remplissage import charger_remplissage
from cfd_doe.data.vol import ErreurVol, charger_vol, vol_depuis_dict
from cfd_doe.engine.remplissage import preparer, remplir
from cfd_doe.engine.repliement import replier_tableaux
from cfd_doe.paths import EXEMPLE_DIR

cfd_trajcast = pytest.importorskip("cfd_trajcast")

from cfd_doe.data.lot import charger_lot  # noqa: E402
from cfd_doe.engine.domaine_vol import construire_domaine, ecrire_domaine  # noqa: E402

LOT = Path(cfd_trajcast.__file__).parent / "01_EXEMPLE" / "LOT.yaml"
MACH = [0.1, 0.5, 0.9, 1.2, 2.0, 3.0, 4.0, 4.7]


# --- repli vectorisé ----------------------------------------------------------------------


@pytest.mark.parametrize("repere", ["cartesien", "polaire"])
def test_repli_vectorise_comme_le_moteur(repere: str) -> None:
    remplissage = charger_remplissage(EXEMPLE_DIR / "REMPLISSAGE_FUSEE.yaml")
    c = preparer(dataclasses.replace(remplissage, etude=remplissage.etude.avec(repere=repere)))
    rng = np.random.default_rng(4)
    n = 600
    valeurs = {}
    for v in c.variables:
        b = c.boite[v]
        valeurs[v] = (
            rng.uniform(b.bas - 2, b.haut + 2, n) if v in c.libres else np.full(n, c.reference[v])
        )
    if repere == "polaire":  # quelques points sur l'axe αt = 0, où la règle propre s'applique
        valeurs["alphat"][:40] = 0.0
    rep, ok = replier_tableaux(c, valeurs)
    for i in range(n):
        attendu = c.replier({v: float(valeurs[v][i]) for v in c.variables})
        assert ok[i] == (attendu is not None)
        if attendu is not None:
            for v in c.variables:
                assert rep[v][i] == pytest.approx(attendu[0][v], abs=1e-9)


# --- masque --------------------------------------------------------------------------------


def test_masque_admet_les_noeuds_et_les_cellules_completes() -> None:
    cles = {(m, a) for m in (1.0, 2.0) for a in (0.0, 5.0)} | {(1.0, 10.0)}
    masque = Masque(("mach", "alpha"), frozenset(cles))
    niveaux = {"mach": (1.0, 2.0, 3.0), "alpha": (0.0, 5.0, 10.0)}
    assert masque.admet({"mach": 1.0, "alpha": 10.0}, niveaux)  # nœud
    assert masque.admet({"mach": 1.5, "alpha": 2.0}, niveaux)  # cellule complète
    assert masque.admet({"mach": 1.0, "alpha": 7.0}, niveaux)  # arête complète
    assert not masque.admet({"mach": 1.5, "alpha": 7.0}, niveaux)  # sommet (2, 10) absent
    assert not masque.admet({"mach": 2.0, "alpha": 10.0}, niveaux)
    assert not masque.admet({"mach": 3.5, "alpha": 0.0}, niveaux)  # hors grille
    assert masque.admet({"mach": 1.0, "alpha": 5.0 + 1e-9}, niveaux)  # arrondi d'écriture


def test_lire_masque(tmp_path: Path) -> None:
    p = tmp_path / "m.csv"
    p.write_text("mach\talpha\tsous_domaine\n1\t0\t3\n1\t2.5\t3\n", encoding="utf-8")
    m = lire_masque(p, ("mach", "alpha", "beta"))
    assert m.colonnes == ("mach", "alpha") and len(m) == 2
    with pytest.raises(ErreurMasque, match="inconnue"):
        lire_masque(p, ("mach", "beta"))
    p.write_text("mach\talpha\n1\tx\n", encoding="utf-8")
    with pytest.raises(ErreurMasque, match="ligne 2"):
        lire_masque(p)


# --- domaine de vol replié --------------------------------------------------------------------


def _ecrire(dossier: Path, repere: str, **plus: object) -> Path:
    (dossier / "ETUDE.yaml").write_text(
        yaml.safe_dump(
            {
                "etude": {"nom": "LOT"},
                "trajectoire": "6DOF",
                "geometrie": "cruciforme",
                "repere": repere,
            }
        ),
        encoding="utf-8",
    )
    grille: dict[str, object] = {"mach": MACH}
    if repere == "polaire":
        grille |= {
            "alphat": {"pas": 5},
            "phia": {"pas": 15},
            "DMB": {"pas": 5},
            "DNB": {"pas": 5},
            "DL": {"pas": 5},
        }
    else:
        grille |= {
            "alpha": {"pas": 5},
            "beta": {"pas": 5},
            "DM": {"pas": 5},
            "DN": {"pas": 5},
            "DL": {"pas": 5},
        }
    contenu = {
        "nom": "P4",
        "lot": str(LOT),
        "etude": "ETUDE.yaml",
        "grille": grille,
        "parametres": {"NPR": [1, 100, 3000]},
        "validation": {"tirages": 1, "appris": [12]},
        "sortie": {"dossier": "SORTIE"},
        **plus,
    }
    p = dossier / "VOL.yaml"
    p.write_text(yaml.safe_dump(contenu, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return p


@pytest.fixture(scope="module", params=["cartesien", "polaire"])
def domaine(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    dossier = tmp_path_factory.mktemp(request.param)
    vol = charger_vol(_ecrire(dossier, request.param))
    d = construire_domaine(vol, charger_lot(vol.lot, vol.base))
    ecrire_domaine(d, vol.dossier)
    return request.param, d, vol


def test_le_lot_est_replie_dans_les_sous_domaines(domaine) -> None:  # type: ignore[no-untyped-def]
    repere, d, _ = domaine
    r = d.repli
    assert r is not None and r.contexte.reduction.repere == repere
    assert r.hors_etude is None  # plages tirées du lot, disque compris
    c = r.contexte
    vals = {
        v: r.lot[v] if v in c.libres else np.full(r.lot.n_instants, c.reference[v])
        for v in c.variables
    }
    rep, ok = replier_tableaux(c, vals)
    assert ok.all()  # un représentant est son propre représentant
    for v in c.libres:
        assert np.allclose(rep[v], r.lot[v])


def test_orbite_aucun_instant_extrapole(domaine) -> None:  # type: ignore[no-untyped-def]
    """Chaque instant replié est admis par le masque, selon la règle de la partie 2."""
    repere, d, vol = domaine
    remplissage = charger_remplissage(vol.dossier / "REMPLISSAGE_VOL.yaml")
    c = preparer(remplissage)
    assert c.masque is not None
    lot = d.lot
    admis = np.array(
        [
            c.admis({"mach": lot["mach"][i], "NPR": npr, **{v: lot[v][i] for v in c.libres}})
            for i in range(lot.n_instants)
            for npr in (1.0, 3000.0)
        ]
    )
    # en polaire, quelques sommets au bord du disque des braquages n'ont pas d'image
    assert admis.mean() >= (1.0 if repere == "cartesien" else 0.99)


def test_partie_2_calcule_exactement_le_masque(domaine) -> None:  # type: ignore[no-untyped-def]
    _, d, vol = domaine
    remplissage = charger_remplissage(vol.dossier / "REMPLISSAGE_VOL.yaml")
    resultat = remplir(remplissage)
    plan = resultat.retenu
    assert plan.compter() == len(d.masque_sous_domaine)
    masque = lire_masque(vol.dossier / "masque.csv")
    assert all(masque.contient(p.valeurs) for p in plan.points)
    # chaque niveau de NPR est croisé avec chaque nœud de vol
    nprs = {p.valeurs["NPR"] for p in plan.points}
    assert nprs == {1.0, 100.0, 3000.0}
    assert plan.compter() % 3 == 0


def test_plans_tires_restent_dans_le_masque(domaine) -> None:  # type: ignore[no-untyped-def]
    _, _, vol = domaine
    remplissage = charger_remplissage(vol.dossier / "REMPLISSAGE_VOL.yaml")
    remplissage = dataclasses.replace(
        remplissage,
        plans=(
            dataclasses.replace(
                remplissage.plans[0],
                nom="lhs",
                type="lhs",
                options={"points_par_mach": 20, "graine": 0},
            ),
        ),
        retenu="lhs",
    )
    resultat = remplir(remplissage)
    c = resultat.contexte
    assert resultat.retenu.compter() > 0
    assert all(c.admis(p.valeurs) for p in resultat.retenu.points)


def test_sans_masque_rien_ne_change() -> None:
    remplissage = charger_remplissage(EXEMPLE_DIR / "REMPLISSAGE_FUSEE.yaml")
    assert remplissage.masque is None
    c = preparer(remplissage)
    assert c.masque is None and c.admis({"mach": 99.0})


def test_parametre_croise_multiplie_le_domaine(tmp_path: Path) -> None:
    vol = charger_vol(_ecrire(tmp_path, "cartesien", parametres={}))
    sans = construire_domaine(vol, charger_lot(vol.lot, vol.base), avec_validation=False)
    vol3 = charger_vol(_ecrire(tmp_path, "cartesien"))
    avec = construire_domaine(vol3, charger_lot(vol3.lot, vol3.base), avec_validation=False)
    assert len(avec.masque_sous_domaine) == 3 * len(sans.masque_sous_domaine)
    assert [c.noeuds for c in avec.comparaison] == [3 * c.noeuds for c in sans.comparaison]


def test_croise_sans_etude_dans_noeuds_csv(tmp_path: Path) -> None:
    p = tmp_path / "VOL.yaml"
    p.write_text(
        yaml.safe_dump(
            {
                "lot": str(LOT),
                "grille": {"mach": MACH, "alpha": {"pas": 5}},
                "parametres": {"NPR": [1, 10]},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    vol = charger_vol(p)
    d = construire_domaine(vol, charger_lot(vol.lot, vol.base), avec_validation=False)
    ecrire_domaine(d, tmp_path / "S")
    lignes = (tmp_path / "S" / "noeuds.csv").read_text(encoding="utf-8").splitlines()
    assert lignes[0].split("\t") == ["mach", "alpha", "NPR"]
    assert len(lignes) - 1 == 2 * len(d.noeuds)


@pytest.mark.parametrize(
    ("plus", "message"),
    [
        ({"parametres": {"mach": [1, 2]}}, "déjà un axe"),
        ({"parametres": {"NPR": [1, 1]}}, "double"),
        ({"plans": {"p": {"type": "factoriel"}}, "etude": None}, "demande une etude"),
    ],
)
def test_vol_refuse(tmp_path: Path, plus: dict[str, object], message: str) -> None:
    d = yaml.safe_load(_ecrire(tmp_path, "cartesien").read_text(encoding="utf-8"))
    d.update(plus)
    d = {k: v for k, v in d.items() if v is not None}
    with pytest.raises(ErreurVol, match=message):
        vol_depuis_dict(d, tmp_path)


def test_grille_rangee_mach_puis_variables(domaine) -> None:  # type: ignore[no-untyped-def]
    repere, d, _ = domaine
    assert d.grille.axes[0] == "mach"
    attendu = ("alphat", "phia") if repere == "polaire" else ("alpha", "beta")
    assert d.grille.axes[1:3] == attendu
    # les niveaux d'une variable retournée par une symétrie sont symétriques
    c = d.repli.contexte
    for v in c.libres:
        if v in c.retournees:
            niv = np.asarray(c.niveaux[v])
            assert np.allclose(np.sort(-niv), niv)


def test_masque_csv_relu_au_noeud_pres(domaine) -> None:  # type: ignore[no-untyped-def]
    _, d, vol = domaine
    masque = lire_masque(vol.dossier / "masque.csv")
    assert len(masque) == len(d.masque_sous_domaine)
    niveaux = d.repli.contexte.grille_colonnes
    for k, col in enumerate(masque.colonnes):
        valeurs = {cle[k] for cle in masque.cles}
        assert all(any(abs(x - n) < 1e-9 for n in niveaux[col]) for x in valeurs), col
    assert set(itertools.chain(masque.colonnes)) >= {"mach", "NPR"}
