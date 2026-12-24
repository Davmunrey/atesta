"""Supplier risk arithmetic (supplier-assessment spec)."""

import pytest
from atesta_core.supplier_risk import Answered, NothingAppliesError, assess, exposure


def q(number: int, value: str, weight: int = 1) -> Answered:
    return Answered(number=number, weight=weight, value=value)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("criticality", "personal_data", "expected"),
    [("low", False, 1), ("low", True, 2), ("important", False, 2), ("critical", True, 4)],
)
def test_exposure_is_criticality_plus_personal_data(
    criticality: str, personal_data: bool, expected: int
) -> None:
    assert exposure(criticality, personal_data=personal_data) == expected


@pytest.mark.parametrize(
    ("missing", "level"), [(0, 1), (9, 1), (10, 2), (29, 2), (30, 3), (59, 3), (60, 4), (100, 4)]
)
def test_the_gap_level_changes_at_10_30_and_60_percent(missing: int, level: int) -> None:
    answers = [q(n, "no" if n <= missing else "yes") for n in range(1, 101)]
    result = assess(1, answers)
    assert (result.gap_percent, result.gap_level) == (missing, level)


def test_partly_covers_half_and_not_applicable_is_left_out() -> None:
    result = assess(2, [q(1, "yes", 2), q(2, "partial", 2), q(3, "not_applicable", 3)])
    assert result.gap_percent == 25
    assert [(c.number, c.percent) for c in result.contributions] == [(2, 25)]


def test_an_essential_no_raises_the_gap_level_to_three_and_says_so() -> None:
    answers = [q(1, "no", 3), *(q(n, "yes", 3) for n in range(2, 41))]
    result = assess(3, answers)
    assert result.gap_percent < 10
    assert (result.gap_level, result.raised_by_essential) == (3, True)
    worse = assess(3, [q(1, "no", 3)])
    assert (worse.gap_level, worse.raised_by_essential) == (4, False)


def test_an_essential_partly_does_not_raise_the_level() -> None:
    result = assess(1, [q(1, "partial", 3), *(q(n, "yes", 3) for n in range(2, 41))])
    assert (result.gap_level, result.raised_by_essential) == (1, False)


@pytest.mark.parametrize(
    ("exposed", "missing", "score", "level"),
    [
        (3, 0, 3, "low"),
        (4, 0, 4, "medium"),
        (3, 10, 6, "medium"),
        (4, 10, 8, "high"),
        (3, 30, 9, "high"),
        (4, 30, 12, "very_high"),
        (4, 60, 16, "very_high"),
    ],
)
def test_the_level_follows_the_product(exposed: int, missing: int, score: int, level: str) -> None:
    answers = [q(n, "no" if n <= missing else "yes") for n in range(1, 101)]
    result = assess(exposed, answers)
    assert (result.score, result.level) == (score, level)


def test_contributions_are_largest_first_then_by_question() -> None:
    result = assess(1, [q(1, "no"), q(2, "no", 3), q(3, "partial", 2), q(4, "yes", 3)])
    assert [c.number for c in result.contributions] == [2, 1, 3]


def test_nothing_applies_is_refused() -> None:
    with pytest.raises(NothingAppliesError):
        assess(1, [q(1, "not_applicable")])
