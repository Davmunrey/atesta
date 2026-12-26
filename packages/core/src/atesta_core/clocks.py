"""Reporting clocks of an incident (recorded-routines spec). Pure, no I/O.

The rules are framework-pack content (rule 9): a duration in hours or months, starting when the
organization became aware of the incident, when it classified the incident as significant, or
when another clock was met, and the flag that makes the clock apply. A clock that starts at
classification may carry an outer limit in hours from awareness: it is due at the earlier of the
two times, and the limit lapses when the classification comes after it (#224). A pack may also
name situations of its own, recorded with the time they were known: a clock can need one, start
from another, and give way to a stricter clock when one named in `unless` is recorded. Grulla only
computes due times; whether a notification is required is the organization's decision (ADR-005).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from atesta_core.dates import add_months

type Flag = str  # "significant", "personal_data" or the ref of a situation of the pack
type ClockStatus = Literal["met", "running", "overdue", "waiting"]
type ClockStart = str  # "aware", "classified" or the ref of a situation of the pack


@dataclass(frozen=True, slots=True)
class ClockRule:
    ref: str
    hours: int | None
    months: int | None
    after: str | None  # ref of the clock it starts from; None means from `starts`
    needs: Flag
    starts: ClockStart = "aware"
    outer_limit_hours: int | None = None  # from awareness; only with starts="classified"
    unless: tuple[str, ...] = ()  # situations whose own clock replaces this one


@dataclass(frozen=True, slots=True)
class ClockState:
    ref: str
    state: ClockStatus
    due_at: datetime | None
    met_at: datetime | None
    late: bool


def _due(start: datetime, rule: ClockRule) -> datetime:
    if rule.months is not None:
        day = add_months(start.date(), rule.months)
        return start.replace(year=day.year, month=day.month, day=day.day)
    return start + timedelta(hours=rule.hours or 0)


def _start(
    rule: ClockRule,
    aware_at: datetime,
    situations: Mapping[str, datetime],
    met: Mapping[str, datetime],
) -> datetime | None:
    """None while what the clock runs from has not happened."""
    if rule.after is not None:
        return met.get(rule.after)
    if rule.starts != "aware":
        return situations.get(rule.starts)
    return situations.get(rule.needs, aware_at)


def _classified_due(
    rule: ClockRule, aware_at: datetime, classified_at: datetime | None
) -> datetime | None:
    limit = (
        None
        if rule.outer_limit_hours is None
        else aware_at + timedelta(hours=rule.outer_limit_hours)
    )
    if classified_at is None:
        return limit  # classification time not recorded: only the outer limit runs
    due = _due(classified_at, rule)
    return min(due, limit) if limit is not None and classified_at <= limit else due


def clock_states(
    rules: Iterable[ClockRule],
    *,
    aware_at: datetime,
    significant: bool,
    personal_data: bool,
    met: Mapping[str, datetime],
    now: datetime,
    classified_at: datetime | None = None,
    situations: Mapping[str, datetime] | None = None,
) -> list[ClockState]:
    """`situations` holds when each recorded one was known. Clocks linked by `unless` are one
    report with several limits: the strictest case replaces the others, the earliest of their
    limits holds, and a report already sent answers for all of them and stays as a record."""
    known = situations or {}
    flags = {"significant": significant, "personal_data": personal_data}
    applicable = [r for r in rules if flags.get(r.needs, False) or r.needs in known]
    refs = {r.ref for r in applicable}
    limits: dict[str, datetime | None] = {}
    for rule in applicable:
        if rule.after is None and rule.starts == "classified":
            limits[rule.ref] = _classified_due(rule, aware_at, classified_at)
        else:
            start = _start(rule, aware_at, known, met if rule.after in refs else {})
            limits[rule.ref] = None if start is None else _due(start, rule)
    out: list[ClockState] = []
    for rule in applicable:
        met_at = met.get(rule.ref)
        replaced = [r.ref for r in applicable if rule.needs in r.unless]
        if met_at is None and (
            any(s in known for s in rule.unless) or any(ref in met for ref in replaced)
        ):
            continue
        # A report sent when a stricter case was already known is judged by the stricter limit.
        stricter = [
            r.ref
            for r in applicable
            if met_at is not None and r.needs in rule.unless and known[r.needs] <= met_at
        ]
        due = min(
            (d for ref in (rule.ref, *replaced, *stricter) if (d := limits[ref]) is not None),
            default=None,
        )
        if met_at is not None:
            state: ClockStatus = "met"
        elif due is None:
            state = "waiting"
        else:
            state = "overdue" if now > due else "running"
        late = met_at is not None and due is not None and met_at > due
        out.append(ClockState(rule.ref, state, due, met_at, late))
    return out
