"""Uploaded spreadsheets are untrusted (spreadsheet-import spec): limits, encodings, bad files."""

import io
import zipfile
from datetime import datetime

import pytest
from atesta_api.platform import spreadsheet
from atesta_api.platform.spreadsheet import NO_RESULT, Sheet, read_file
from fastapi import HTTPException
from openpyxl import Workbook


def workbook(*rows: list[object], **sheets: list[list[object]]) -> bytes:
    book = Workbook()
    page = book.active
    assert page is not None
    for row in rows:
        page.append(row)
    for name, content in sheets.items():
        extra = book.create_sheet(name)
        for row in content:
            extra.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def rewritten(data: bytes, part: str, old: bytes, new: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w", 8) as target:
        for name in source.namelist():
            content = source.read(name)
            if name == part:
                assert old in content
                content = content.replace(old, new, 1)
            target.writestr(name, content)
    return out.getvalue()


def refused(name: str, data: bytes) -> tuple[int, str]:
    with pytest.raises(HTTPException) as caught:
        read_file(name, data)
    detail = caught.value.detail
    assert isinstance(detail, dict)
    return caught.value.status_code, detail["code"]


SHEET = "xl/worksheets/sheet1.xml"


def test_rows_keep_their_numbers_and_types() -> None:
    when = datetime(2026, 12, 31)
    [sheet] = read_file("a.XLSX", workbook(["Código", "Fecha"], [], ["op.acc.1", when]))
    assert [(r.number, r.cells) for r in sheet.rows] == [
        (1, ("Código", "Fecha")),
        (3, ("op.acc.1", when)),
    ]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
@pytest.mark.parametrize("delimiter", [";", ",", "\t"])
def test_csv_encodings_and_separators(encoding: str, delimiter: str) -> None:
    text = f'Código{delimiter}Notas\r\nop.acc.1{delimiter}"año{delimiter} y\nmás"\r\n'
    [sheet] = read_file("a.csv", text.encode(encoding))
    assert [r.cells for r in sheet.rows] == [
        ("Código", "Notas"),
        ("op.acc.1", f"año{delimiter} y\nmás"),
    ]


def test_csv_gives_back_the_text_that_an_export_neutralised() -> None:
    [sheet] = read_file("a.csv", b"a,b\n'=1+1,'tis\n")
    assert sheet.rows[1].cells == ("=1+1", "'tis")


def test_a_formula_counts_by_its_saved_result_and_never_as_an_empty_cell() -> None:
    plain = workbook(["Código", "Notas"], ["op.acc.1", "=1+1"])
    [sheet] = read_file("a.xlsx", plain)  # openpyxl writes formulas with no result
    assert sheet.rows[1].cells == ("op.acc.1", NO_RESULT)
    solved = rewritten(plain, SHEET, b"<v />", b"<v>2</v>")
    [sheet] = read_file("a.xlsx", solved)
    assert sheet.rows[1].cells == ("op.acc.1", 2)


def test_hidden_sheets_are_not_offered() -> None:
    book = Workbook()
    assert book.active is not None
    book.active.append(["a"])
    book.create_sheet("Oculta").sheet_state = "hidden"
    out = io.BytesIO()
    book.save(out)
    assert [s.name for s in read_file("a.xlsx", out.getvalue())] == ["Sheet"]


def test_other_types_and_broken_files_say_what_is_wrong() -> None:
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512
    good = workbook(["a"])
    assert refused("a.xls", ole) == (415, "import.file_type")
    assert refused("a.xlsx", ole) == (422, "import.file_protected")
    assert refused("a.xlsx", b"") == (422, "import.file_empty")
    assert refused("a.xlsx", b"hello") == (422, "import.file_unreadable")
    assert refused("a.xlsx", good[: len(good) // 2]) == (422, "import.file_unreadable")
    assert refused("a.csv", b"a\x00b") == (422, "import.file_unreadable")
    assert refused("a.xlsx", b"x" * (spreadsheet.MAX_BYTES + 1)) == (413, "import.file_too_large")


def test_a_file_that_expands_too_far_is_refused_before_it_is_read() -> None:
    padding = b"<sheetData>" + b" " * (spreadsheet.MAX_EXPANDED_BYTES + 1)
    bomb = rewritten(workbook(["a"]), SHEET, b"<sheetData>", padding)
    assert len(bomb) < 200_000
    assert refused("a.xlsx", bomb) == (413, "import.file_too_large")


@pytest.mark.parametrize(
    "dtd",
    [
        b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;">]>',
        b'<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]>',
    ],
)
def test_xml_entities_are_refused(dtd: bytes) -> None:
    hostile = rewritten(workbook(["a"]), SHEET, b"<worksheet", dtd + b"<worksheet")
    assert refused("a.xlsx", hostile) == (422, "import.file_unreadable")


def test_a_row_far_below_does_not_hang_nor_hide_the_ones_above() -> None:
    data = workbook(["a"], ["b"])
    far = rewritten(data, SHEET, b'<row r="2"', b'<row r="99999999999"')
    [sheet] = read_file("a.xlsx", far)
    assert [(r.number, r.cells) for r in sheet.rows] == [(1, ("a",)), (99999999999, ("b",))]


def test_too_many_rows_are_marked_not_cut_in_silence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(spreadsheet, "MAX_ROWS", 3)
    rows: list[list[object]] = [[n] for n in range(5)]
    [short, long] = read_file("a.xlsx", workbook(["a"], Larga=rows))
    assert isinstance(short, Sheet) and not short.truncated
    assert long.truncated and len(long.rows) == 3
