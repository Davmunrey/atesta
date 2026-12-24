import pytest
from atesta_core.maturity import Index, Measure, adjusted, compliance_index, maturity_index

HIGH = 90  # CCN-STIC 824: category ALTA requires L4


def measure(points: int | None, *, applies: bool = True, required: bool = True) -> Measure:
    return Measure(applies, required, points)


def test_adjusted_points_match_the_guides_own_example() -> None:
    # CCN-STIC 824, Annex B, example 1: 70 points at category ALTA.
    assert round(adjusted(70, HIGH), 2) == 77.78


@pytest.mark.parametrize(("points", "required"), [(90, 90), (100, 90), (100, 50)])
def test_adjusted_points_never_pass_100(points: int, required: int) -> None:
    assert adjusted(points, required) == 100


def test_a_measure_the_scope_does_not_require_counts_only_for_maturity() -> None:
    measures = [measure(90), measure(10, required=False)]
    assert maturity_index(measures) == Index(50.0, 2, 2)
    assert compliance_index(measures, HIGH) == Index(100.0, 1, 1)


def test_a_measure_that_does_not_apply_counts_for_neither() -> None:
    measures = [measure(80), measure(None, applies=False)]
    assert maturity_index(measures) == Index(80.0, 1, 1)
    assert compliance_index(measures, HIGH) == Index(88.89, 1, 1)


def test_measures_without_a_level_are_counted_not_scored_as_zero() -> None:
    assert maturity_index([measure(80), measure(None)]) == Index(80.0, 1, 2)
    assert maturity_index([measure(None)]) == Index(None, 0, 1)
    assert compliance_index([], HIGH) == Index(None, 0, 0)
