"""The cycle of an external audit (external-audits spec): the dates counted back from it and the
state of what an auditor found. Fixed rules, no I/O and no statement about passing (ADR-005)."""

from datetime import date, datetime, timedelta
from typing import Literal

type FindingState = Literal["unanswered", "correcting", "to_check", "closed", "dropped"]
type ActionState = Literal["open", "done", "dropped"]

NOTICE = timedelta(weeks=10)  # with less than this ahead, the steps come closer together


def step_date(planned_on: date, known_on: date, weeks: int) -> date:
    """The day a step should be done: `weeks` before the audit, or the same share of the time there
    was when it was planned. Never before the audit was known."""
    share = min(1.0, max(0.0, (planned_on - known_on) / NOTICE))
    return planned_on - timedelta(days=round(weeks * 7 * share))


def finding_state(
    *,
    needs_cause: bool,
    has_cause: bool,
    action: ActionState | None,
    action_changed_at: datetime | None,
    worked_at: datetime | None,
) -> FindingState:
    """Where a nonconformity stands. `worked_at` is the last check that said the correction worked;
    one older than the action's last change speaks of an earlier correction."""
    if action is None or (needs_cause and not has_cause):
        return "unanswered"
    if action == "open":
        return "correcting"
    if action == "dropped":
        return "dropped"
    if worked_at and action_changed_at and worked_at >= action_changed_at:
        return "closed"
    return "to_check"
