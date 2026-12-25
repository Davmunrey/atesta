"""Reports for an authority, filled in field by field and stage by stage (incident-reports spec).

A report is catalog content: groups of fields, the stage in which each one is mandatory, and the
conditions that make it so. Nothing here names a framework (rule 9). One record serves every stage;
what is missing is listed, and nothing is filled in from a guess.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

type FieldType = Literal[
    "text",
    "long_text",
    "email",
    "lei",
    "datetime",
    "integer",
    "percent",
    "money",
    "duration",
    "choice",
    "choices",
]
type Answer = str | list[str]
type Answers = Mapping[str, Answer]

MAX_TEXT = 300
MAX_LONG_TEXT = 10_000
MONEY_UNIT = 1000  # authorities read amounts in thousands; people write them in full

_FORMS: Mapping[FieldType, str] = {
    "email": r"[^@\s]+@[^@\s]+\.[^@\s]+",
    "lei": r"[A-Z0-9]{18}[0-9]{2}",
    "integer": r"\d{1,15}",
    "percent": r"(\d{1,2}(\.\d)?|100(\.0)?)",
    "money": r"\d{1,15}(\.\d{1,2})?",
    "duration": r"\d{3}:([01]\d|2[0-3]):[0-5]\d",
}
_MOMENT = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True, slots=True)
class Requires:
    """True when `field` holds one of `values`; without values, when it is filled in or blank."""

    field: str
    values: tuple[str, ...] = ()
    state: Literal["filled", "blank"] = "filled"


@dataclass(frozen=True, slots=True)
class Field:
    code: str
    title_es: str
    title_en: str
    type: FieldType
    sheet: str  # where the authority's workbook expects the answer
    column: str
    options: str | None = None
    required_in: tuple[str, ...] = ()  # the stages in which it is mandatory
    when: tuple[Requires, ...] = ()  # and only when all of these hold
    note_es: str | None = None  # when it is mandatory, in the official words
    note_en: str | None = None
    carried: bool = False  # a new report starts with the answer of the last one
    from_incident: Literal["reference", "aware_at", "classified_at"] | None = None


@dataclass(frozen=True, slots=True)
class Group:
    requirement: str  # the requirement with the official instructions
    title_es: str
    title_en: str
    fields: tuple[Field, ...]


def is_moment(value: str) -> bool:
    try:
        return datetime.strptime(value, _MOMENT).replace(tzinfo=UTC).strftime(_MOMENT) == value
    except ValueError:
        return False


def moment(value: datetime) -> str:
    return value.astimezone(UTC).strftime(_MOMENT)


def malformed(
    fields: Sequence[Field], answers: Answers, options: Mapping[str, frozenset[str]]
) -> list[str]:
    """Fields whose answer cannot be stored: unknown, or not of the field's type."""
    known = {f.code: f for f in fields}
    return [
        code
        for code, answer in answers.items()
        if code not in known or not _well_formed(known[code], answer, options)
    ]


def _well_formed(field: Field, answer: Answer, options: Mapping[str, frozenset[str]]) -> bool:
    if field.type == "choices":
        allowed = options[field.options or ""]
        return isinstance(answer, list) and set(answer) <= allowed and _distinct(answer)
    if not isinstance(answer, str):
        return False
    match field.type:
        case "choice":
            return answer in options[field.options or ""]
        case "datetime":
            return is_moment(answer)
        case "text":
            return 0 < len(answer) <= MAX_TEXT and answer.isprintable()
        case "long_text":
            plain = answer.replace("\n", "").replace("\t", "")
            return 0 < len(answer) <= MAX_LONG_TEXT and (plain.isprintable() or not plain)
        case _:
            return len(answer) <= MAX_TEXT and re.fullmatch(_FORMS[field.type], answer) is not None


def _distinct(answer: list[str]) -> bool:
    return 0 < len(answer) == len(set(answer))


def _holds(answers: Answers, condition: Requires) -> bool:
    answer = answers.get(condition.field)
    if not condition.values:
        return (answer is None) == (condition.state == "blank")
    held = [answer] if isinstance(answer, str) else answer or []
    return bool(set(held) & set(condition.values))


def missing(fields: Sequence[Field], answers: Answers, stage: str) -> list[str]:
    """The mandatory fields of a stage without an answer. A field that is mandatory in a case the
    answers do not show has only its note, and is never listed."""
    return [
        f.code
        for f in fields
        if stage in f.required_in
        and f.code not in answers
        and all(_holds(answers, c) for c in f.when)
    ]


def written(
    field: Field, answer: Answer, options: Mapping[str, Mapping[str, str]]
) -> Iterator[str | Decimal]:
    """The cells of an answer, one under another, as the workbook expects them."""
    if isinstance(answer, list):
        chosen = set(answer)
        yield from (text for code, text in options[field.options or ""].items() if code in chosen)
        return
    match field.type:
        case "choice":
            yield options[field.options or ""][answer]
        case "integer" | "percent":
            yield Decimal(answer)
        case "money":
            yield Decimal(answer) / MONEY_UNIT
        case "duration":
            yield from map(Decimal, answer.split(":"))
        case _:
            yield answer
