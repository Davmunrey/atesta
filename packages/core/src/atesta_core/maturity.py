"""Maturity indices of a self-assessment (status-report-exchange spec). Pure, no I/O.

The scale is framework-pack content (rule 9): levels worth points, and the points each category
requires. A person records the level of each measure; Grulla only does the arithmetic (ADR-005).
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Measure:
    applies: bool
    required: bool  # the scope requires it, so it counts for the compliance index
    points: int | None  # None until a person records a level


@dataclass(frozen=True, slots=True)
class Index:
    value: float | None  # over the measures that have a level; None when none has
    rated: int
    total: int


def adjusted(points: int, required_points: int) -> float:
    """Points relative to what the category requires, capped at 100."""
    return min(100.0, points * 100 / required_points)


def _index(values: list[float | None]) -> Index:
    rated = [v for v in values if v is not None]
    mean = round(sum(rated) / len(rated), 2) if rated else None
    return Index(mean, len(rated), len(values))


def maturity_index(measures: Iterable[Measure]) -> Index:
    """The mean points of the applicable measures, required by the scope or not."""
    return _index([m.points for m in measures if m.applies])


def compliance_index(measures: Iterable[Measure], required_points: int) -> Index:
    """The mean adjusted points of the applicable measures the scope requires."""
    return _index(
        [
            None if m.points is None else adjusted(m.points, required_points)
            for m in measures
            if m.applies and m.required
        ]
    )
