"""How a control did over a period (auditor-package spec, #871)."""

from datetime import UTC, datetime, timedelta

from atesta_core.readings import Read, Stretch, control_readings

START = datetime(2026, 1, 1, 6, tzinfo=UTC)


def day(n: int) -> datetime:
    return START + timedelta(days=n)


def reads(
    statuses: str, connection: str = "one", control: str = "ctl.mfa", ended: bool = False
) -> list[Read]:
    """One scan a day: p pass, f fail, m manual, ? could not tell, 0 nothing to check, . no scan."""
    words = {"p": "pass", "f": "fail", "m": "manual", "?": "not_evaluated", "0": "nothing_to_check"}
    return [
        Read(day(i), connection, {control: [words[s]]}, ended)
        for i, s in enumerate(statuses)
        if s != "."
    ]


def test_a_control_that_always_passed() -> None:
    found = control_readings(reads("pppp"), since=START, until=day(4))["ctl.mfa"]
    assert (found.readings, found.failed, found.failures) == (4, 0, ())
    assert (found.first_at, found.last_at) == (day(0), day(3))
    assert (found.gap_from, found.gap_until) == (day(0), day(1))


def test_a_stretch_ends_at_the_first_reading_that_did_not_fail() -> None:
    found = control_readings(reads("pffpf"), since=START, until=day(5))["ctl.mfa"]
    assert found.failed == 3
    assert found.failures == (Stretch(day(1), day(3)), Stretch(day(4), None))


def test_what_could_not_tell_is_no_reading_and_no_pass() -> None:
    found = control_readings(reads("f???p"), since=START, until=day(5))["ctl.mfa"]
    assert (found.readings, found.failed) == (2, 1)
    assert found.failures == (Stretch(day(0), day(4)),)
    assert (found.gap_from, found.gap_until) == (day(0), day(4))
    assert "ctl.mfa" not in control_readings(reads("???"), since=START, until=day(5))


def test_nothing_to_check_and_left_to_a_person_are_counted_apart() -> None:
    found = control_readings(reads("f0mp"), since=START, until=day(4))["ctl.mfa"]
    assert (found.readings, found.failed, found.empty, found.to_judge) == (4, 1, 1, 1)
    assert found.failures == (Stretch(day(0), day(1)),)


def test_the_time_since_the_last_reading_counts() -> None:
    found = control_readings(reads("p.p"), since=START, until=day(30))["ctl.mfa"]
    assert (found.gap_from, found.gap_until) == (day(2), day(30))


def test_another_connection_that_fails_makes_the_control_fail() -> None:
    late = [
        Read(r.at + timedelta(hours=1), r.connection, r.said, r.ended) for r in reads("fp", "two")
    ]
    found = control_readings([*reads("ppp"), *late], since=START, until=day(3))["ctl.mfa"]
    # Day 0 passes on one, then fails on the other; day 1 still fails until the other passes.
    assert (found.readings, found.failed) == (5, 2)
    assert found.failures == (Stretch(day(0) + timedelta(hours=1), day(1) + timedelta(hours=1)),)


def test_a_connection_that_ended_says_nothing_after_its_last_scan() -> None:
    ended = reads("f", "old", ended=True)
    found = control_readings([*ended, *reads("..pp")], since=START, until=day(4))["ctl.mfa"]
    assert (found.readings, found.failed) == (3, 1)
    assert found.failures == (Stretch(day(0), day(2)),)


def test_a_scan_that_does_not_look_at_the_control_is_no_reading_of_it() -> None:
    found = control_readings(
        [*reads("f"), *reads(".pp", control="ctl.b")], since=START, until=day(3)
    )
    assert found["ctl.mfa"].readings == 1
    assert found["ctl.mfa"].failures == (Stretch(day(0), None),)
    assert found["ctl.b"].failed == 0


def test_one_check_that_could_not_tell_leaves_the_control_without_a_result() -> None:
    both = Read(day(0), "one", {"ctl.mfa": ["pass", "not_evaluated"]}, False)
    assert control_readings([both], since=START, until=day(1)) == {}


def test_the_time_before_the_first_reading_counts_too() -> None:
    found = control_readings(reads("....pp"), since=START, until=day(6))["ctl.mfa"]
    assert (found.gap_from, found.gap_until) == (day(0), day(4))


def test_the_scan_before_the_period_says_how_its_connection_stood() -> None:
    before = Read(day(-1), "two", {"ctl.mfa": ["fail"]}, False)
    noon = day(1) + timedelta(hours=12)
    after = Read(noon, "two", {"ctl.mfa": ["pass"]}, False)
    found = control_readings([before, *reads("ppp"), after], since=START, until=day(3))["ctl.mfa"]
    assert (found.readings, found.failed, found.first_at) == (4, 2, day(0))
    assert found.failures == (Stretch(day(0), noon),)


def test_no_scan_says_nothing() -> None:
    assert control_readings([], since=START, until=day(1)) == {}
