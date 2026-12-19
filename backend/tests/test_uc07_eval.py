import pytest


def test_spearman_handles_ties():
    from evals.uc07.run import spearman
    assert spearman([1, 2, 2, 4], [10, 20, 20, 40]) == pytest.approx(1)
    assert spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1)
    assert spearman([1, 1], [2, 3]) is None
