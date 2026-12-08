"""Les générateurs de ``core/plans.py`` confrontés à pyDOE3, bibliothèque indépendante.

pyDOE3 n'est qu'un oracle de test (extra ``dev``) : le paquet n'en dépend pas.
Chaque test dit ce qui est comparé **exactement** et ce qui ne l'est pas.

Ce qui ne sert pas d'oracle, et pourquoi (pyDOE3 1.6.2) :

- ``doe_sparse_grid`` n'est une grille de Smolyak qu'aux niveaux 0 et 1 : au-delà,
  elle complète avec des points équirépartis jusqu'à l'effectif attendu (elle ignore
  même ``grid_type``). Seuls ses **effectifs** (``sparse_grid_dimension``, formule
  fermée) et ses niveaux 0–1 sont comparés ;
- ``sobol_sequence(scramble=True)`` est un brouillage d'Owen, pas le décalage
  digital de cfd-doe : on compare la suite **brute**, puis on vérifie que le
  décalage est un XOR constant par axe de cette suite brute ;
- ``lhs`` est aléatoire : on compare la qualité maximin, pas les points.
"""

from __future__ import annotations

import numpy as np
import pytest

from cfd_doe.core import plans as generateurs

pyDOE3 = pytest.importorskip("pyDOE3")

_BITS = 32


def _ensemble(points: object, decimales: int = 9) -> list[tuple[float, ...]]:
    """Points triés, arrondis, ``-0.0`` ramené à ``0.0`` : un plan est un ensemble."""
    tableau = np.round(np.asarray(points, dtype=float), decimales) + 0.0
    return sorted(map(tuple, tableau.tolist()))


def _distance_minimale(points: object) -> float:
    a = np.asarray(points, dtype=float)
    d = np.sqrt(((a[:, None, :] - a[None, :, :]) ** 2).sum(-1))
    return float(d[np.triu_indices(len(a), 1)].min())


class TestPlansStructures:
    @pytest.mark.parametrize("k", [3, 4, 5, 6, 7])
    def test_box_behnken(self, k: int) -> None:
        """Même ensemble de points que ``bbdesign`` avec un seul point central."""
        reference = pyDOE3.bbdesign(k, center=1)
        assert _ensemble(generateurs.box_behnken(k)) == _ensemble(reference)

    @pytest.mark.parametrize("k", [2, 3, 4, 5, 6])
    def test_composite_centre_complet(self, k: int) -> None:
        """Composite à faces centrées = ``ccdesign(face='ccf')``, un centre, sans répétition."""
        reference = pyDOE3.ccdesign(k, center=(0, 1), face="ccf")
        assert _ensemble(generateurs.composite_centre(k)) == _ensemble(reference)

    @pytest.mark.parametrize("k", [3, 4, 5, 6, 7])
    def test_composite_centre_demi_fraction(self, k: int) -> None:
        """La demi-fraction = ``fracfact('a b … abc…')`` (dernier facteur = produit des autres).

        Les points axiaux et le centre ne changent pas avec la fraction.
        """
        lettres = "abcdefg"[: k - 1]
        generateur = " ".join(lettres) + " " + lettres
        plan = generateurs.composite_centre(k, fraction=1)
        n_sommets = 2 ** (k - 1)
        assert _ensemble(plan[:n_sommets]) == _ensemble(pyDOE3.fracfact(generateur))
        complet = pyDOE3.ccdesign(k, center=(0, 1), face="ccf")
        assert _ensemble(plan[n_sommets:]) == _ensemble(complet[2**k :])

    @pytest.mark.parametrize("k", [3, 4, 5, 6])
    def test_demi_fraction_resolution(self, k: int) -> None:
        """Résolution k (donc V dès k = 5, comme le dit la docstring), lue par pyDOE3.

        ``fracfact_aliasing`` liste les effets confondus entre eux. Résolution R :
        deux effets confondus totalisent au moins R facteurs ; la demi-fraction
        ``I = ABC…`` n'a qu'un mot de définition, de longueur k.
        """
        sommets = np.array(generateurs.composite_centre(k, fraction=1)[: 2 ** (k - 1)])
        alias, _ = pyDOE3.fracfact_aliasing(sommets)
        confondus = [sorted(map(len, ligne.split(" = "))) for ligne in alias if " = " in ligne]
        assert confondus, "une demi-fraction confond forcément des effets"
        assert min(a + b for a, b, *_ in confondus) == k
        # le mot de définition, seul sur sa ligne (confondu avec la moyenne I)
        assert "abcdefg"[:k] in alias

    @pytest.mark.parametrize("k", [1, 2, 3, 4, 5, 6])
    @pytest.mark.parametrize("niveau", [0, 1, 2, 3, 4])
    def test_grille_creuse_effectifs(self, k: int, niveau: int) -> None:
        """Effectif de la grille de Smolyak (Clenshaw-Curtis emboîté) = formule de pyDOE3."""
        attendu = pyDOE3.sparse_grid_dimension(niveau, k)
        assert len(generateurs.grille_creuse(k, niveau)) == attendu

    @pytest.mark.parametrize("k", [1, 2, 3, 4, 5])
    @pytest.mark.parametrize("niveau", [0, 1])
    def test_grille_creuse_points_bas_niveaux(self, k: int, niveau: int) -> None:
        """Niveaux 0 et 1 : mêmes points, pyDOE3 ramené de ``[0, 1]`` à ``[-1, 1]``."""
        reference = 2.0 * pyDOE3.doe_sparse_grid(niveau, k) - 1.0
        assert _ensemble(generateurs.grille_creuse(k, niveau)) == _ensemble(reference)


class TestSuites:
    @pytest.mark.parametrize("k", [1, 2, 5, 16])
    def test_halton(self, k: int) -> None:
        """Bit pour bit, à la convention de départ près : notre rang 1 = point 1 de pyDOE3.

        pyDOE3 commence au rang 0 (le point (0, …, 0)) ; ``skip = depart``.
        """
        n = 200
        np.testing.assert_array_equal(
            np.array(generateurs.halton(n, k)), pyDOE3.halton_sequence(n + 1, k)[1:]
        )
        np.testing.assert_array_equal(
            np.array(generateurs.halton(17, k, depart=40)),
            pyDOE3.halton_sequence(17, k, skip=40),
        )

    @pytest.mark.parametrize("k", [1, 2, 3, 8, 16])
    def test_sobol_brut(self, k: int) -> None:
        """Suite brute (``graine=None``) bit pour bit : mêmes directions Joe-Kuo, ordre de Gray."""
        n = 1024
        np.testing.assert_array_equal(
            np.array(generateurs.sobol(n, k, graine=None)), pyDOE3.sobol_sequence(n, k)
        )

    def test_sobol_depart(self) -> None:
        """``depart`` = ``skip`` de pyDOE3 : une suite se continue au même rang."""
        np.testing.assert_array_equal(
            np.array(generateurs.sobol(64, 6, graine=None, depart=64)),
            pyDOE3.sobol_sequence(64, 6, skip=64),
        )

    @pytest.mark.parametrize("graine", [0, 1, 7])
    def test_sobol_decalage_digital(self, graine: int) -> None:
        """Avec une graine, chaque axe = suite brute de pyDOE3 XOR une constante.

        C'est ce qui conserve la stratification des blocs de ``2^m`` points.
        """
        n, k = 256, 5
        decale = np.array(generateurs.sobol(n, k, graine=graine)) * 2**_BITS
        brut = pyDOE3.sobol_sequence(n, k) * 2**_BITS
        assert np.all(decale == np.round(decale)) and np.all(brut == np.round(brut))
        masque = decale.astype(np.uint64) ^ brut.astype(np.uint64)
        assert np.all(masque == masque[0]), "le décalage doit être le même pour tous les points"
        assert np.any(masque[0] != 0)


class TestHypercubeLatin:
    @pytest.mark.parametrize(("n", "k"), [(20, 3), (40, 5)])
    def test_qualite_maximin_comparable(self, n: int, k: int) -> None:
        """À nombre d'essais égal, notre maximin vaut celui de pyDOE3 (médiane sur 20 graines).

        Tirages graines fixées : le test est déterministe. Mesuré à la mise en place :
        0,228 contre 0,227 (20 × 3) et 0,310 contre 0,305 (40 × 5).
        """
        essais = 100
        nous = [
            _distance_minimale(generateurs.hypercube_latin(n, k, graine=g, essais=essais))
            for g in range(20)
        ]
        eux = [
            _distance_minimale(
                pyDOE3.lhs(k, samples=n, criterion="maximin", iterations=essais, seed=g)
            )
            for g in range(20)
        ]
        assert np.median(nous) >= 0.97 * np.median(eux)

    def test_meme_critere_latin(self) -> None:
        """Le critère « une fois par tranche », vérifié par la même fonction sur les deux plans."""
        n, k = 30, 4

        def latin(plan: np.ndarray) -> bool:
            tranches = np.floor(plan * n).astype(int)
            return all(sorted(tranches[:, j]) == list(range(n)) for j in range(k))

        assert latin(pyDOE3.lhs(k, samples=n, criterion="maximin", seed=0))
        assert latin(np.array(generateurs.hypercube_latin(n, k, graine=0)))
