"""Matching headers, values and dates of a customer's spreadsheet (spreadsheet-import spec)."""

from datetime import date, datetime

import pytest
from atesta_core.spreadsheet import Cell, as_date, as_text, find_header, fold, match_columns

NAMES = {"code": ["Código", "Medida"], "level": ["Implantación", "Estado"], "notes": ["Notas"]}


@pytest.mark.parametrize(
    ("raw", "folded"),
    [("  CÓDIGO_(medida) ", "codigo medida"), ("¿Aplica?", "aplica"), ("—", ""), ("L3-a", "l3 a")],
)
def test_fold_keeps_only_the_words(raw: str, folded: str) -> None:
    assert fold(raw) == folded


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (None, ""),
        (5.0, "5"),
        (5.1, "5.1"),
        (True, "true"),
        (datetime(2026, 12, 31, 9), "2026-12-31"),
        (" a\r\nb ", "a\nb"),
    ],
)
def test_a_cell_reads_as_the_sheet_shows_it(value: Cell, text: str) -> None:
    assert as_text(value) == text


@pytest.mark.parametrize(
    ("value", "day"),
    [
        ("31/12/2026", date(2026, 12, 31)),
        ("1-2-2026", date(2026, 2, 1)),
        ("2026-12-31", date(2026, 12, 31)),
        (datetime(2026, 12, 31, 23, 59), date(2026, 12, 31)),
        ("12/31/2026", None),
        ("31/12/26", None),
        ("pronto", None),
        (46000, None),
    ],
)
def test_dates_are_day_first_and_never_guessed(value: Cell, day: date | None) -> None:
    assert as_date(value) == day


def test_the_header_may_sit_below_a_title() -> None:
    rows: list[list[Cell]] = [
        ["Autoevaluación 2026", None, None],
        [None, None, None],
        ["Medida", "Título", "ESTADO"],
        ["op.acc.1", "Identificación", "Sí"],
    ]
    assert find_header(rows, NAMES) == (2, {"code": 0, "level": 2})


def test_with_no_known_header_the_first_row_with_content_is_offered() -> None:
    assert find_header([[None], ["Cosa"], ["x"]], NAMES) == (1, {})
    assert find_header([], NAMES) == (0, {})


def test_a_better_name_wins_and_a_column_serves_one_field() -> None:
    assert match_columns(["Medida", "Código"], NAMES) == {"code": 1}
    twice = {"a": ["Estado"], "b": ["Estado"]}
    assert match_columns(["Estado"], twice) == {"a": 0}
