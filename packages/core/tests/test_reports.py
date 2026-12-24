"""Reports for an authority (incident-reports spec) on an invented report."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from atesta_core.reports import Answers, Field, Requires, malformed, missing, moment, written

OPTIONS = {"kind": {"attack": "An attack ", "other": "Other"}, "yes_no": {"yes": "Yes", "no": "No"}}
ALLOWED = {name: frozenset(items) for name, items in OPTIONS.items()}


def field(code: str, type_: str = "text", **extra: object) -> Field:
    return Field(code, code, code, type_, "Sheet", "A", **extra)  # type: ignore[arg-type]


FIELDS = (
    field("name", required_in=("first", "last")),
    field("lei", "lei", required_in=("first",), when=(Requires("other_id", state="blank"),)),
    field("other_id", required_in=("first",), when=(Requires("lei", state="blank"),)),
    field("kinds", "choices", options="kind", required_in=("last",)),
    field(
        "which", "long_text", required_in=("last",), when=(Requires("kinds", values=("other",)),)
    ),
    field("parent", note_en="if there is one"),
    field("back", "datetime", required_in=("last",), when=(Requires("down"),)),
    field("down", "duration"),
    field("share", "percent"),
    field("loss", "money"),
    field("told", "choice", options="yes_no"),
    field("mail", "email"),
    field("people", "integer"),
)


@pytest.mark.parametrize(
    ("answers", "stage", "expected"),
    [
        ({}, "first", ["name", "lei", "other_id"]),
        ({"name": "x", "other_id": "ES1"}, "first", []),
        ({}, "last", ["name", "kinds"]),
        ({"name": "x", "kinds": ["attack"]}, "last", []),
        (
            {"name": "x", "kinds": ["attack", "other"], "down": "000:01:00"},
            "last",
            ["which", "back"],
        ),
        ({}, "withdrawn", []),
    ],
)
def test_each_stage_lists_only_what_is_mandatory_then(
    answers: Answers, stage: str, expected: list[str]
) -> None:
    assert missing(FIELDS, answers, stage) == expected


@pytest.mark.parametrize(
    "answers",
    [
        {"name": "Entidad, S.A."},
        {"which": "Dos\nlíneas"},
        {"lei": "959800SYNTHETIC00042"},
        {"back": "2026-12-24T16:05:00Z"},
        {"down": "012:23:59"},
        {"share": "2.4", "loss": "2500.75", "people": "0"},
        {"share": "100"},
        {"kinds": ["other", "attack"], "told": "no"},
        {"mail": "seguridad@example.com"},
    ],
)
def test_well_formed_answers(answers: Answers) -> None:
    assert malformed(FIELDS, answers, ALLOWED) == []


@pytest.mark.parametrize(
    ("code", "answer"),
    [
        ("unknown", "x"),
        ("name", ""),
        ("name", "two\nlines"),
        ("name", "x" * 301),
        ("name", ["x"]),
        ("which", "bell\a"),
        ("lei", "959800SYNTHETIC0004"),
        ("back", "2026-02-30T10:00:00Z"),
        ("back", "2026-12-24T10:00:00+01:00"),
        ("down", "1:00:00"),
        ("down", "001:24:00"),
        ("share", "100.1"),
        ("share", "2.45"),
        ("loss", "-1"),
        ("people", "1.5"),
        ("told", "maybe"),
        ("told", ["yes"]),
        ("kinds", "other"),
        ("kinds", []),
        ("kinds", ["other", "other"]),
        ("kinds", ["none"]),
        ("mail", "someone"),
    ],
)
def test_an_answer_of_another_type_is_refused(code: str, answer: str | list[str]) -> None:
    assert malformed(FIELDS, {code: answer}, ALLOWED) == [code]


@pytest.mark.parametrize(
    ("code", "answer", "cells"),
    [
        ("kinds", ["other", "attack"], ["An attack ", "Other"]),
        ("told", "yes", ["Yes"]),
        ("down", "002:03:04", [Decimal(2), Decimal(3), Decimal(4)]),
        ("loss", "2500.75", [Decimal("2.50075")]),
        ("share", "2.4", [Decimal("2.4")]),
        ("name", "007", ["007"]),
    ],
)
def test_an_answer_becomes_the_cells_the_authority_reads(
    code: str, answer: str | list[str], cells: list[object]
) -> None:
    found = next(f for f in FIELDS if f.code == code)
    assert list(written(found, answer, OPTIONS)) == cells


def test_a_moment_is_written_in_utc() -> None:
    local = datetime(2026, 12, 24, 17, 5, 9, tzinfo=timezone(timedelta(hours=1)))
    assert moment(local) == "2026-12-24T16:05:09Z"
