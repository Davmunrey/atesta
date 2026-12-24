"""Matching a customer's spreadsheet to known fields and values (spreadsheet-import spec).

Pure, no I/O. Matching ignores case, accents and punctuation, and is otherwise exact: what it does
not know it leaves for a person to decide.
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import date, datetime

type Cell = str | int | float | bool | date | None

HEADER_SEARCH_ROWS = 30
_WORD = re.compile(r"[^\W_]+")
_DAY_FIRST = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})")


def fold(text: str) -> str:
    """'  Código_(medida) ' and 'codigo medida' are the same words."""
    plain = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(_WORD.findall("".join(c for c in plain if not unicodedata.combining(c))))


def as_text(value: Cell) -> str:
    """What a person reads in the cell; 5.0 is '5', as the sheet shows it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).replace("\r\n", "\n").replace("\r", "\n").strip()


def as_date(value: Cell) -> date | None:
    """A date cell, '2026-12-31' or '31/12/2026' (day first, as Spain writes it); else None."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    try:
        if match := _DAY_FIRST.fullmatch(text):
            day, month, year = map(int, match.groups())
            return date(year, month, day)
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def match_columns(header: Sequence[Cell], names: Mapping[str, Sequence[str]]) -> dict[str, int]:
    """Field -> column index. The first column with one of a field's names wins; earlier names
    are better than later ones."""
    columns: dict[str, int] = {}
    seen: dict[str, int] = {}
    for index, cell in enumerate(header):
        seen.setdefault(fold(as_text(cell)), index)
    for field, options in names.items():
        for option in map(fold, options):
            if option and option in seen and seen[option] not in columns.values():
                columns[field] = seen[option]
                break
    return columns


def find_header(
    rows: Sequence[Sequence[Cell]], names: Mapping[str, Sequence[str]]
) -> tuple[int, dict[str, int]]:
    """The row, among the first ones, that names most fields; the first with content if none."""
    best: tuple[int, dict[str, int]] | None = None
    for index, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
        columns = match_columns(row, names)
        if columns and (best is None or len(columns) > len(best[1])):
            best = (index, columns)
    if best is None:
        filled = (i for i, row in enumerate(rows) if any(as_text(c) for c in row))
        return next(filled, 0), {}
    return best
