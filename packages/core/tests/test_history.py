"""Progress over time, replayed from append-only assessments (insights spec)."""

from datetime import UTC, date, datetime

from atesta_core.history import Assessment, Counts, DayPoint, counts_at, progress_history


def at(day: int, hour: int = 10) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def test_each_day_counts_the_latest_assessment_per_requirement() -> None:
    rows = [
        Assessment(at(1), "a", "applies", "not_implemented"),
        Assessment(at(1, 11), "b", "not_applicable", "not_implemented"),
        Assessment(at(3), "a", "applies", "implemented"),
    ]
    assert progress_history(rows, today=date(2026, 11, 4)) == [
        DayPoint(date(2026, 11, 1), assessed=2, implemented=0, not_applicable=1),
        DayPoint(date(2026, 11, 2), assessed=2, implemented=0, not_applicable=1),
        DayPoint(date(2026, 11, 3), assessed=2, implemented=1, not_applicable=1),
        DayPoint(date(2026, 11, 4), assessed=2, implemented=1, not_applicable=1),
    ]


def test_a_later_same_day_assessment_replaces_the_earlier_one() -> None:
    rows = [
        Assessment(at(1, 9), "a", "applies", "implemented"),
        Assessment(at(1, 17), "a", "not_applicable", "not_implemented"),
    ]
    point = progress_history(rows, today=date(2026, 11, 1))[0]
    assert (point.assessed, point.implemented, point.not_applicable) == (1, 0, 1)


def test_order_of_input_does_not_matter_and_no_rows_means_no_points() -> None:
    rows = [
        Assessment(at(2), "a", "applies", "implemented"),
        Assessment(at(1), "a", "applies", "not_implemented"),
    ]
    assert progress_history(rows, today=date(2026, 11, 2))[-1].implemented == 1
    assert progress_history([], today=date(2026, 11, 2)) == []


def test_partial_implementation_is_assessed_but_not_implemented() -> None:
    rows = [Assessment(at(1), "a", "applies", "partially_implemented")]
    point = progress_history(rows, today=date(2026, 11, 1))[0]
    assert (point.assessed, point.implemented) == (1, 0)


def test_counts_at_a_moment_use_only_what_was_recorded_before_it() -> None:
    rows = [
        Assessment(at(20), "a", "applies", "implemented"),
        Assessment(at(5), "a", "applies", "not_implemented"),
        Assessment(at(6), "b", "not_applicable", "not_implemented"),
        Assessment(at(20), "c", "applies", "implemented", cites_evidence=True),
    ]
    assert counts_at(rows, [at(5), at(10), at(21)], {}) == [
        Counts(assessed=0, implemented=0, unevidenced=0, not_applicable=0),
        Counts(assessed=2, implemented=0, unevidenced=0, not_applicable=1),
        Counts(assessed=3, implemented=2, unevidenced=1, not_applicable=1),
    ]


def test_evidence_on_a_control_counts_from_the_day_it_was_recorded() -> None:
    rows = [Assessment(at(1), "a", "applies", "implemented")]
    found = counts_at(rows, [at(5), at(10)], {"a": at(5), "b": at(1)})
    assert [c.unevidenced for c in found] == [1, 0]


def test_a_requirement_no_longer_implemented_leaves_the_count() -> None:
    rows = [
        Assessment(at(1), "a", "applies", "implemented"),
        Assessment(at(3), "a", "applies", "partially_implemented"),
    ]
    assert [c.implemented for c in counts_at(rows, [at(2), at(4)], {})] == [1, 0]


def test_a_day_begins_at_midnight_in_spain() -> None:
    late = datetime(2026, 12, 23, 23, 30, tzinfo=UTC)  # 00:30 on the 24th in Spain
    points = progress_history(
        [Assessment(late, "op.pl.1", "applies", "implemented")], today=date(2026, 12, 24)
    )
    assert [p.day for p in points] == [date(2026, 12, 24)]
