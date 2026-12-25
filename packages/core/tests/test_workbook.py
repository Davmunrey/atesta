"""Filling in an authority's workbook (incident-reports spec) on an invented one."""

import io
import re
import time
import tracemalloc
import zipfile
from decimal import Decimal

import pytest
from atesta_core import workbook
from atesta_core.workbook import Column, WorkbookError, fill

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
PARTS = {
    "[Content_Types].xml": "<Types/>",
    "xl/workbook.xml": f'<workbook {NS}><sheets><sheet name="Notes" sheetId="1" r:id="rId1"/>'
    '<sheet name="A &amp; B " sheetId="2" r:id="rId2"/></sheets></workbook>',
    "xl/_rels/workbook.xml.rels": "<Relationships>"
    '<Relationship Id="rId1" Target="worksheets/n.xml"/>'
    '<Relationship Target="worksheets/a.xml" Id="rId2"/></Relationships>',
    "xl/sharedStrings.xml": f"<sst {NS}><si><t>1.1</t></si><si><r><t>1.</t></r><r><t>2</t></r></si>"
    '<si><t xml:space="preserve">Payment entity </t></si><si><t>Prefilled</t></si></sst>',
    "xl/worksheets/n.xml": f"<worksheet {NS}><sheetData/></worksheet>",
    "xl/worksheets/a.xml": f'<worksheet {NS}><sheetData><row r="2"><c r="A2" t="s"><v>0</v></c>'
    '<c r="B2" t="s"><v>1</v></c><c r="C2"><v>1.1299999999999999</v></c></row>'
    '<row r="4" ht="150"><c r="A4" s="7"/><c r="B4" s="8" t="s"><v>3</v></c><c r="D4" s="9"/></row>'
    '<row r="5"><c r="B5" s="8" t="s"><v>3</v></c></row></sheetData>'
    '<sheetProtection sheet="1"/><extLst><x14:dataValidation/></extLst></worksheet>',
}


def pack(**changed: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, text in (PARTS | changed).items():
            archive.writestr(name, text)
    return out.getvalue()


def write(content: bytes, *columns: Column) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(fill(content, columns, code_row=2, first_row=4))) as archive:
        return {n: archive.read(n).decode() for n in archive.namelist()}


def column(letters: str, code: str, *cells: str | Decimal, sheet: str = "A & B") -> Column:
    return Column(sheet, letters, code, cells)


def test_only_the_asked_cells_change() -> None:
    parts = write(
        pack(),
        column("A", "1.1", "<b> & «ñ»\nline"),
        column("B", "1.2", "Payment entity"),
        column("C", "1.13", Decimal("2.50"), Decimal(3), Decimal(4)),
    )
    assert list(parts) == list(PARTS)
    sheet = parts.pop("xl/worksheets/a.xml")
    assert parts == {n: t for n, t in PARTS.items() if n != "xl/worksheets/a.xml"}
    before, after = PARTS["xl/worksheets/a.xml"].split('<row r="4"')[0], sheet
    assert after.startswith(before)
    assert after.endswith(PARTS["xl/worksheets/a.xml"].split("</sheetData>")[1])
    assert re.findall(r"<row.*?</row>", after, re.DOTALL)[1:] == [
        '<row r="4" ht="150"><c r="A4" s="7" t="inlineStr"><is><t xml:space="preserve">'
        "&lt;b&gt; &amp; «ñ»\nline</t></is></c>"
        # The list of the workbook ends the option with a space, and compares it exactly.
        '<c r="B4" s="8" t="inlineStr"><is><t xml:space="preserve">Payment entity </t></is></c>'
        '<c r="C4"><v>2.50</v></c><c r="D4" s="9"/></row>',
        '<row r="5"><c r="B5" s="8"/><c r="C5"><v>3</v></c></row>',
        '<row r="6"><c r="C6"><v>4</v></c></row>',
    ]


def test_a_blank_answer_clears_what_the_workbook_brought() -> None:
    sheet = write(pack(), column("B", "1.2"))["xl/worksheets/a.xml"]
    assert '<c r="B4" s="8"/>' in sheet
    assert '<c r="B5" s="8"/>' in sheet


@pytest.mark.parametrize(
    ("content", "wanted"),
    [
        (b"not a zip", column("A", "1.1")),
        (pack(), column("A", "1.2")),
        (pack(), column("Z", "1.1")),
        (pack(), column("A", "1.1", sheet="C")),
        (pack(), column("A", "1.1", sheet="Notes")),
        (pack(**{"xl/worksheets/a.xml": "<worksheet/>"}), column("A", "1.1")),
        (pack(**{"xl/workbook.xml": ""}), column("A", "1.1")),
        (b"x" * (workbook.MAX_BYTES + 1), column("A", "1.1")),
        (pack(big="0" * (workbook.MAX_UNPACKED + 1)), column("A", "1.1")),
    ],
)
def test_another_file_is_refused(content: bytes, wanted: Column) -> None:
    with pytest.raises(WorkbookError):
        write(content, wanted)


@pytest.mark.parametrize("piece", ['<c r="A1">', '<row r="1">', '<c r="A1"', '<row r="1"', "<c><"])
def test_a_hostile_sheet_costs_one_pass(piece: str) -> None:
    """Unclosed tags must not make the search start over from each of them."""
    head = PARTS["xl/worksheets/a.xml"].replace("</sheetData>", piece * 200_000 + "</sheetData>")
    started = time.perf_counter()
    with pytest.raises(WorkbookError):
        write(pack(**{"xl/worksheets/a.xml": head}), column("Z", "1.1"))
    assert time.perf_counter() - started < 5


def test_a_row_far_below_the_answers_costs_nothing() -> None:
    """Excel numbers its last formatted row 1,048,576, and a hostile file whatever it likes."""
    sheet = PARTS["xl/worksheets/a.xml"].replace("</sheetData>", '<row r="9999999"/></sheetData>')
    tracemalloc.start()
    parts = write(pack(**{"xl/worksheets/a.xml": sheet}), column("A", "1.1", "x"))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert '<row r="9999999"></row>' in parts["xl/worksheets/a.xml"]
    assert peak < 5_000_000
