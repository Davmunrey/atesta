"""Audit rehearsal (audit-rehearsal spec): which measures are asked about, and what the records of
one would not stand up to. Pure, no I/O.

Fixed rules and a fixed draw: the same records and the same seed give the same questions. Nothing
here grades a measure or says that an audit would be passed (ADR-005).
"""

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from atesta_core.dates import add_months

type PickReason = Literal["group", "random"]
type Implementation = Literal["not_implemented", "partially_implemented", "implemented"]
type Kind = Literal[
    "unanswered",
    "gap_without_plan",
    "no_evidence",
    "only_words",
    "old_evidence",
    "review_says_no",
    "review_expired",
    "check_fails",
]

# Atesta's own mark, stated as such in the page: no guide sets one.
OLD_AFTER_MONTHS = 12


@dataclass(frozen=True, slots=True)
class Picked:
    code: str
    reason: PickReason


def _drawn(seed: str, *parts: str) -> str:
    return hashlib.sha256("\n".join((seed, *parts)).encode()).hexdigest()


def draw(
    group_of: Mapping[str, str], size: int, seed: str, seen: frozenset[str] = frozenset()
) -> list[Picked]:
    """`size` of the codes in `group_of`. The ones never picked go first; among them one of each
    group, then at random. The company chooses only how many."""
    picked: dict[str, PickReason] = {}
    for pool in (group_of.keys() - seen, group_of.keys() & seen):
        order = sorted(pool, key=lambda code: _drawn(seed, code))
        groups = {group_of[code] for code in picked}
        for code in order:
            if len(picked) < size and group_of[code] not in groups:
                groups.add(group_of[code])
                picked[code] = "group"
        for code in order:
            if len(picked) < size:
                picked.setdefault(code, "random")
    return [Picked(code, reason) for code, reason in picked.items()]


def some(count: int, of: int, seed: str, name: str) -> list[int]:
    """`count` positions out of `of`, drawn, in their own order."""
    return sorted(sorted(range(of), key=lambda i: _drawn(seed, name, str(i)))[:count])


def chosen(count: int, names: Iterable[str], seed: str, salt: str) -> set[str]:
    """`count` of `names`, drawn by the names themselves: another one arriving may be drawn, but
    never changes the order of the rest."""
    return set(sorted(names, key=lambda name: _drawn(seed, salt, name))[:count])


@dataclass(frozen=True, slots=True)
class Piece:
    """A usable piece of evidence: when it is from and whether there is anything to open."""

    collected_on: date
    opens: bool


@dataclass(frozen=True, slots=True)
class ControlFacts:
    key: str
    check_failed: bool = False
    review_passed: bool | None = None  # None without a review
    review_until: date | None = None


@dataclass(frozen=True, slots=True)
class MeasureFacts:
    implementation: Implementation | None  # None when nobody has assessed it
    planned: bool  # an open corrective action, or a date
    pieces: Sequence[Piece] = field(default_factory=tuple)
    controls: Sequence[ControlFacts] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class Raised:
    kind: Kind
    on: date | None = None
    control_key: str | None = None


def raised(measure: MeasureFacts, today: date) -> list[Raised]:
    """What an auditor would not accept in the records of one measure."""
    if measure.implementation is None:
        return [Raised("unanswered")]
    if measure.implementation != "implemented":
        return [] if measure.planned else [Raised("gap_without_plan")]
    return [*_evidence(measure.pieces, today), *_controls(measure.controls, today)]


def is_old(newest: date, today: date) -> bool:
    """Whether a measure's newest evidence is old: the dossier says it with the same mark."""
    return add_months(newest, OLD_AFTER_MONTHS) < today


def _evidence(pieces: Sequence[Piece], today: date) -> Iterable[Raised]:
    if not pieces:
        yield Raised("no_evidence")
        return
    if not any(p.opens for p in pieces):
        yield Raised("only_words")
    newest = max(p.collected_on for p in pieces)
    if is_old(newest, today):
        yield Raised("old_evidence", newest)


def _controls(controls: Sequence[ControlFacts], today: date) -> Iterable[Raised]:
    for control in controls:
        if control.check_failed:
            yield Raised("check_fails", control_key=control.key)
        if control.review_until is None:
            continue
        if control.review_until < today:
            yield Raised("review_expired", control.review_until, control.key)
        elif control.review_passed is False:
            yield Raised("review_says_no", control_key=control.key)
