"""The dates and states of the external audit (external-audits spec)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from atesta_core.audit_cycle import ActionState, FindingState, finding_state, step_date

AUDIT = date(2027, 6, 30)
NOON = datetime(2027, 1, 1, 12, tzinfo=UTC)


def test_steps_count_back_whole_weeks_when_there_is_time() -> None:
    assert step_date(AUDIT, date(2027, 1, 1), 8) == date(2027, 5, 5)
    assert step_date(AUDIT, AUDIT - timedelta(weeks=10), 8) == date(2027, 5, 5)


def test_short_notice_brings_the_steps_closer_and_keeps_their_order() -> None:
    known = AUDIT - timedelta(weeks=3)
    dates = [step_date(AUDIT, known, weeks) for weeks in (8, 6, 4, 2)]
    assert dates == sorted(dates)
    assert known < dates[0] < dates[-1] < AUDIT


@pytest.mark.parametrize("late", [0, 5])
def test_an_audit_recorded_on_its_day_or_after_has_no_time_left(late: int) -> None:
    assert step_date(AUDIT, AUDIT + timedelta(days=late), 8) == AUDIT


@pytest.mark.parametrize(
    ("needs", "cause", "action", "worked", "expected"),
    [
        (False, False, None, None, "unanswered"),
        (True, True, None, None, "unanswered"),
        (True, False, "open", None, "unanswered"),
        (False, False, "open", None, "correcting"),
        (True, True, "open", NOON, "correcting"),
        (True, True, "dropped", None, "dropped"),
        (True, True, "done", None, "to_check"),
        (True, True, "done", NOON - timedelta(hours=1), "to_check"),
        (True, True, "done", NOON, "closed"),
        (False, False, "done", NOON + timedelta(days=1), "closed"),
    ],
)
def test_where_a_nonconformity_stands(
    needs: bool,
    cause: bool,
    action: ActionState | None,
    worked: datetime | None,
    expected: FindingState,
) -> None:
    changed = NOON if action else None
    assert (
        finding_state(
            needs_cause=needs,
            has_cause=cause,
            action=action,
            action_changed_at=changed,
            worked_at=worked,
        )
        == expected
    )
