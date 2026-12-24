"""Rows of an uploaded .xlsx or .csv file (spreadsheet-import spec).

The file is untrusted (rule 5). Nothing in it runs: formulas count by their saved result, macros
and links are ignored, and defusedxml refuses XML entities. Its size is bounded before and after it
is expanded. Error messages never carry its contents (rule 2).
"""

import csv
import io
import warnings
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from atesta_core.spreadsheet import Cell
from fastapi import HTTPException
from openpyxl import DEFUSEDXML, load_workbook
from openpyxl.worksheet._reader import FORMULA_TAG, WorkSheetParser

MAX_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 15 * 1024 * 1024
MAX_ENTRIES = 2000
MAX_SHEETS = 50
MAX_ROWS = 2000  # with content, header included
MAX_COLUMNS = 100
ERRORS = frozenset(
    {"#REF!", "#N/A", "#VALUE!", "#NAME?", "#DIV/0!", "#NUM!", "#NULL!", "#SPILL!", "#CALC!"}
)
NO_RESULT = "#ATESTA/NO-RESULT"  # a formula the program that wrote the file never calculated

_ZIP, _OLE = b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_DELIMITERS = (";", ",", "\t")

if not DEFUSEDXML:  # a declared dependency; refuse to read untrusted XML without it
    raise RuntimeError("defusedxml is not installed")


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


@dataclass(frozen=True, slots=True)
class Row:
    number: int  # as the sheet numbers it, from 1
    cells: tuple[Cell, ...]


@dataclass(frozen=True, slots=True)
class Sheet:
    name: str
    rows: list[Row]  # only rows with content
    truncated: bool = False  # it has more than MAX_ROWS; the caller refuses it if it needs it


def read_file(filename: str, data: bytes) -> list[Sheet]:
    """Every visible sheet, or an HTTP error with a stable code."""
    if not data:
        raise _error(422, "import.file_empty")
    if len(data) > MAX_BYTES:
        raise _error(413, "import.file_too_large")
    extension = filename.rpartition(".")[2].lower()
    if extension == "csv":
        return [_csv(data)]
    if extension != "xlsx":
        raise _error(415, "import.file_type")
    if data.startswith(_OLE):  # an encrypted workbook, or an old .xls with a new name
        raise _error(422, "import.file_protected")
    if not data.startswith(_ZIP):
        raise _error(422, "import.file_unreadable")
    return _xlsx(data)


def _sheet(name: str, rows: Iterable[tuple[int, Sequence[Cell]]]) -> Sheet:
    out: list[Row] = []
    for number, cells in rows:
        if all(c is None or c == "" for c in cells):
            continue
        if len(out) == MAX_ROWS:
            return Sheet(name, out, truncated=True)
        out.append(Row(number, tuple(cells)))
    return Sheet(name, out)


# --- CSV -------------------------------------------------------------------------------------


def _decoded(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16"]
    else:
        encodings = ["utf-8-sig", "cp1252"]  # Excel in Spain still saves CSV as Windows-1252
    for encoding in encodings:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\x00" not in text:
            return text
    raise _error(422, "import.file_unreadable")


def _csv(data: bytes) -> Sheet:
    text = _decoded(data)

    def parse(delimiter: str) -> Iterable[list[str]]:
        return csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)

    def width(delimiter: str) -> int:
        return sum(len(row) for _, row in zip(range(50), parse(delimiter), strict=False))

    try:
        delimiter = max(_DELIMITERS, key=width)
        return _sheet(
            "CSV",
            (
                (n, [_unquoted(c) for c in row[:MAX_COLUMNS]])
                for n, row in enumerate(parse(delimiter), start=1)
            ),
        )
    except csv.Error:
        raise _error(422, "import.file_unreadable") from None


def _unquoted(cell: str) -> str:
    """Atesta's own exports put an apostrophe before a text that a sheet would run as a formula."""
    return cell[1:] if cell[:1] == "'" and cell[1:2] in tuple("=+-@\t\r") else cell


# --- XLSX ------------------------------------------------------------------------------------


def _bounded(data: bytes) -> None:
    """Refuse an archive that expands too far. zipfile never reads past the size declared here."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_EXPANDED_BYTES:
            raise _error(413, "import.file_too_large")
        if any(e.flag_bits & 0x1 for e in entries):
            raise _error(422, "import.file_protected")


def _xlsx(data: bytes) -> list[Sheet]:
    try:
        _bounded(data)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # openpyxl's warnings can quote a cell (rule 2)
            return _sheets(data)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 - a damaged or hostile file can fail anywhere in the parser
        raise _error(422, "import.file_unreadable") from None


class _Parser(WorkSheetParser):
    """openpyxl's reader, which gives an empty cell for a formula nobody calculated."""

    def parse_cell(self, element: Any) -> dict[str, Any]:
        cell: dict[str, Any] = super().parse_cell(element)
        if cell["value"] is None and element.find(FORMULA_TAG) is not None:
            cell["value"] = NO_RESULT
        return cell


def _sheets(data: bytes) -> list[Sheet]:
    # Any: the archive and the path of a sheet are not in openpyxl's stubs.
    book: Any = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    try:
        out: list[Sheet] = []
        for sheet in [s for s in book.worksheets if s.sheet_state == "visible"][:MAX_SHEETS]:
            with book._archive.open(sheet._worksheet_path) as source:
                parser = _Parser(
                    source,
                    sheet._shared_strings,
                    data_only=True,
                    epoch=book.epoch,
                    date_formats=book._date_formats,
                    timedelta_formats=book._timedelta_formats,
                )
                out.append(_sheet(sheet.title, _rows(parser)))
        return out
    finally:
        book.close()


def _rows(parser: _Parser) -> Iterable[tuple[int, Sequence[Cell]]]:
    for number, cells in parser.parse():
        held = {c["column"]: _cell(c["value"]) for c in cells if c["column"] <= MAX_COLUMNS}
        yield number, [held.get(i) for i in range(1, max(held, default=0) + 1)]


def _cell(value: object) -> Cell:
    if value is None or isinstance(value, str | int | float | datetime | date):
        return value
    if isinstance(value, time | timedelta):
        return str(value)
    raise ValueError("unexpected cell type")
