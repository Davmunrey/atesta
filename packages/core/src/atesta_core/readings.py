"""How each automated control did over a period (auditor-package spec, #871).

Every scan is a moment at which a control had a result: the control's own rule (controls.py) over
the latest scan of each connection. A moment that could not tell is not a reading, never a pass.
Facts and dates only: what they say about the period is the auditor's to judge (ADR-005).
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from atesta_core.controls import NOTHING_TO_CHECK, control_status
from atesta_core.scoring import Status


@dataclass(frozen=True, slots=True)
class Read:
    """One scan: when it was, whose, and for each control what its checks said, each word once."""

    at: datetime
    connection: str
    said: Mapping[str, Collection[str]]
    ended: bool  # the connection has ended since: its last scan says nothing about later days


@dataclass(frozen=True, slots=True)
class Stretch:
    since: datetime  # the first reading that failed
    until: datetime | None  # the first that did not; None: the last one still failed


@dataclass(frozen=True, slots=True)
class Readings:
    readings: int
    failed: int
    empty: int  # there was nothing to check
    to_judge: int  # its checks left it to a person
    first_at: datetime
    last_at: datetime
    # The longest time of the period without a reading, the first and the last days included.
    gap_from: datetime
    gap_until: datetime
    failures: tuple[Stretch, ...]


def _result(statuses: set[str]) -> str | None:
    if statuses == {NOTHING_TO_CHECK}:
        return NOTHING_TO_CHECK
    status = control_status(statuses)
    return status.value if status else None


def _summary(moments: Sequence[tuple[datetime, str]], since: datetime, until: datetime) -> Readings:
    failures: list[Stretch] = []
    failing: datetime | None = None
    for at, said in moments:
        if said == Status.FAIL:
            failing = failing or at
        elif failing:
            failures.append(Stretch(failing, at))
            failing = None
    if failing:
        failures.append(Stretch(failing, None))
    said_all = [said for _, said in moments]
    dates = [at for at, _ in moments]
    gap_from, gap_until = max(
        zip([since, *dates], [*dates, until], strict=True),
        key=lambda gap: gap[1] - gap[0],
    )
    return Readings(
        readings=len(moments),
        failed=said_all.count(Status.FAIL),
        empty=said_all.count(NOTHING_TO_CHECK),
        to_judge=said_all.count(Status.MANUAL),
        first_at=dates[0],
        last_at=dates[-1],
        gap_from=gap_from,
        gap_until=gap_until,
        failures=tuple(failures),
    )


def control_readings(
    scans: Iterable[Read], *, since: datetime, until: datetime
) -> dict[str, Readings]:
    """By control, for those with at least one reading from `since` to `until`. A scan from before
    is no reading of the period: it only says how its connection stood when the period began."""
    ordered = sorted(scans, key=lambda s: s.at)
    last = {scan.connection: i for i, scan in enumerate(ordered)}
    latest: dict[str, Read] = {}
    moments: dict[str, list[tuple[datetime, str]]] = defaultdict(list)
    for i, scan in enumerate(ordered):
        latest[scan.connection] = scan
        for key in scan.said:
            result = _result({s for read in latest.values() for s in read.said.get(key, ())})
            if result is not None and scan.at >= since:
                moments[key].append((scan.at, result))
        if scan.ended and last[scan.connection] == i:
            del latest[scan.connection]
    return {key: _summary(found, since, until) for key, found in moments.items()}
