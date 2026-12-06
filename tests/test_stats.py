import pytest

from denial_lab.stats import mean, median, percentile


@pytest.mark.parametrize("xs,q,want", [
    ([2, 3, 4, 5, 10], 50, 4), ([2, 3, 4, 5, 10], 90, 8), ([2, 3, 4, 5, 10], 0, 2),
    ([2, 3, 4, 5, 10], 100, 10), ([1, 2], 50, 1.5), ([7], 90, 7), ([1, 2, 3, 4], 25, 1.75),
    ([4, 1, 3, 2], 50, 2.5), ([0, 10], 10, 1.0), ([5, 5, 5], 90, 5)])
def test_percentile(xs, q, want):
    assert percentile(xs, q) == pytest.approx(want)


@pytest.mark.parametrize("fn", [mean, median, lambda xs: percentile(xs, 90)])
def test_empty_is_none(fn):
    assert fn([]) is None


@pytest.mark.parametrize("xs,want", [([1, 2, 3], 2), ([2, 4], 3), ([5], 5), ([0, 0, 9], 3)])
def test_mean(xs, want):
    assert mean(xs) == pytest.approx(want)


@pytest.mark.parametrize("xs,want", [([3, 1, 2], 2), ([1, 2, 3, 4], 2.5), ([9], 9)])
def test_median(xs, want):
    assert median(xs) == pytest.approx(want)


def test_percentile_does_not_mutate_input():
    xs = [3, 1, 2]
    percentile(xs, 50)
    assert xs == [3, 1, 2]
