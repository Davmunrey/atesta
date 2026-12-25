"""Supplier risk (supplier-assessment spec). Pure, no I/O.

Exposure (what a failure would cost) times gap (what the answers leave uncovered). It is
arithmetic over answers a person has checked: nobody is called acceptable here (ADR-005).
Percentages use exact fractions, so a level never changes on a rounding error.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

type AnswerValue = Literal["yes", "partial", "no", "not_applicable"]
type SupplierRiskLevel = Literal["low", "medium", "high", "very_high"]

METHOD_VERSION = 1
ESSENTIAL = 3  # the weight whose "no" raises the gap level
ESSENTIAL_GAP_LEVEL = 3
_CRITICALITY = {"low": 1, "important": 2, "critical": 3}
_MISSING = {"yes": Fraction(0), "partial": Fraction(1, 2), "no": Fraction(1)}


class NothingAppliesError(ValueError):
    """Every control question was answered "not applicable": there is no gap to compute."""


@dataclass(frozen=True, slots=True)
class Answered:
    number: int
    weight: int
    value: AnswerValue


@dataclass(frozen=True, slots=True)
class Contribution:
    number: int
    percent: float  # points of the gap percentage this question adds


@dataclass(frozen=True, slots=True)
class SupplierRisk:
    exposure: int
    gap_percent: float
    gap_level: int
    raised_by_essential: bool
    score: int
    level: SupplierRiskLevel
    contributions: tuple[Contribution, ...]  # largest first


def exposure(criticality: str, *, personal_data: bool) -> int:
    return _CRITICALITY[criticality] + int(personal_data)


def _gap_level(gap: Fraction) -> int:
    return 1 + sum(gap >= Fraction(limit, 100) for limit in (10, 30, 60))


def _level(score: int) -> SupplierRiskLevel:
    if score <= 3:
        return "low"
    if score <= 6:
        return "medium"
    return "high" if score <= 9 else "very_high"


def assess(exposed: int, answers: Sequence[Answered]) -> SupplierRisk:
    applies = [a for a in answers if a.value != "not_applicable"]
    total = sum(a.weight for a in applies)
    if total == 0:
        raise NothingAppliesError
    parts = [(a.number, _MISSING[a.value] * a.weight / total) for a in applies]
    gap = sum((part for _, part in parts), Fraction(0))
    computed = _gap_level(gap)
    essential = any(a.weight == ESSENTIAL and a.value == "no" for a in applies)
    level = max(computed, ESSENTIAL_GAP_LEVEL) if essential else computed
    score = exposed * level
    return SupplierRisk(
        exposure=exposed,
        gap_percent=round(float(gap * 100), 1),
        gap_level=level,
        raised_by_essential=level > computed,
        score=score,
        level=_level(score),
        contributions=tuple(
            Contribution(number, round(float(part * 100), 1))
            for number, part in sorted(parts, key=lambda p: (-p[1], p[0]))
            if part
        ),
    )
