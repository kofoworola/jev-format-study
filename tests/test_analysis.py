import numpy as np
import pytest

from jevfmt.analysis import auroc, holm, kappa, mcnemar


def test_auroc():
    bad = np.array([True, True, False, False])
    assert auroc(bad, np.array([0.9, 0.8, 0.2, 0.1])) == 1
    assert auroc(bad, np.array([0.5, 0.5, 0.5, 0.5])) == 0.5
    assert auroc(bad, np.array([0.9, 0.3, 0.5, 0.1])) == 0.75


def test_mcnemar_counts_only_disagreements():
    a = np.array([True] * 10 + [False] * 2 + [True] * 50)
    b = np.array([False] * 10 + [True] * 2 + [True] * 50)
    wins, losses, p = mcnemar(a, b)
    assert (wins, losses) == (10, 2)
    assert p == pytest.approx(0.0386, abs=1e-3)


def test_holm():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_kappa():
    assert kappa(list("aabb"), list("aabb")) == 1
    assert kappa(list("aabb"), list("abab")) == 0
