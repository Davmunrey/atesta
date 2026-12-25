"""Progress over time, replayed from append-only assessments (insights spec).

Each day counts, as of its end, the latest assessment of every requirement recorded on or before
it. Days without changes carry the previous state forward. Pure: no I/O, no clock.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from atesta_core.dates import local_day


@dataclass(frozen=True)
class Assessment:
    recorded_at: datetime
    code: str
    applicability: str  # "applies" | "not_applicable"
    implementation: str  # "not_implemented" | "partially_implemented" | "implemented"
    cites_evidence: bool = False


@dataclass(frozen=True)
class DayPoint:
    day: date
    assessed: int
    implemented: int
    not_applicable: int


def progress_history(rows: Iterable[Assessment], *, today: date) -> list[DayPoint]:
    ordered = sorted(rows, key=lambda r: r.recorded_at)
    if not ordered:
        return []
    latest: dict[str, Assessment] = {}
    points: list[DayPoint] = []
    day = local_day(ordered[0].recorded_at)
    index = 0
    while day <= today:
        while index < len(ordered) and local_day(ordered[index].recorded_at) <= day:
            latest[ordered[index].code] = ordered[index]
            index += 1
        current = latest.values()
        points.append(
            DayPoint(
                day=day,
                assessed=len(latest),
                implemented=sum(
                    1
                    for a in current
                    if a.applicability == "applies" and a.implementation == "implemented"
                ),
                not_applicable=sum(1 for a in current if a.applicability == "not_applicable"),
            )
        )
        day += timedelta(days=1)
    return points


@dataclass(frozen=True)
class Counts:
    assessed: int
    implemented: int
    unevidenced: int  # implemented, with no evidence cited nor recorded on a control by then
    not_applicable: int


def counts_at(
    rows: Iterable[Assessment],
    moments: Iterable[datetime],
    evidence_since: Mapping[str, datetime],
) -> list[Counts]:
    """The state just before each moment, given oldest first: the latest assessment of every
    requirement recorded earlier. `evidence_since` says when each requirement first had evidence
    on a control. One pass over the rows, however long the history is."""
    ordered = sorted(rows, key=lambda r: r.recorded_at)
    latest: dict[str, Assessment] = {}
    out: list[Counts] = []
    index = 0
    for moment in moments:
        while index < len(ordered) and ordered[index].recorded_at < moment:
            latest[ordered[index].code] = ordered[index]
            index += 1
        implemented = [
            a
            for a in latest.values()
            if a.applicability == "applies" and a.implementation == "implemented"
        ]
        out.append(
            Counts(
                assessed=len(latest),
                implemented=len(implemented),
                unevidenced=sum(
                    not a.cites_evidence and evidence_since.get(a.code, moment) >= moment
                    for a in implemented
                ),
                not_applicable=sum(a.applicability == "not_applicable" for a in latest.values()),
            )
        )
    return out
