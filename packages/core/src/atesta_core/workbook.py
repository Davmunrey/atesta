"""Write answers into an authority's own workbook (incident-reports spec).

The file comes from outside, so it is read as text and never handed to an XML parser or a
spreadsheet library: only the cells asked for change, and its lists, protection and styles stay
byte for byte as the authority published them. It must have the sheets and field codes the
definition expects, and stay within the size limits.
"""

import html
import io
import re
import zipfile
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

MAX_BYTES = 2_000_000
MAX_UNPACKED = 8_000_000
MAX_PARTS = 200
_WORKBOOK = "xl/workbook.xml"
_LINKS = "xl/_rels/workbook.xml.rels"
_STRINGS = "xl/sharedStrings.xml"
# Each pattern stops at the next tag of its kind, so a hostile file costs one pass and no more.
_CELL = re.compile(r'<c r="([A-Z]{1,3})(\d{1,7})"([^<>]*?)(?:/>|>((?:[^<]|<(?!/?c[\s>]))*+)</c>)')
_ROW = re.compile(r'<row r="(\d{1,7})"([^<>]*?)(?:/>|>((?:[^<]|<(?!/?row[\s>]))*+)</row>)')
_ITEM = re.compile(r"<si>((?:[^<]|<(?!/?si>))*+)</si>")
_WORDS = re.compile(r"<t(?:\s[^<>]*)?>([^<]*)</t>")


class WorkbookError(ValueError):
    """The file is not the workbook the definition describes."""


@dataclass(frozen=True, slots=True)
class Column:
    sheet: str
    letters: str
    code: str  # what the authority writes at its head
    cells: Sequence[str | Decimal]  # one under another; none leaves the column empty


def fill(content: bytes, columns: Sequence[Column], *, code_row: int, first_row: int) -> bytes:
    """The same workbook with `columns` written from `first_row` down and nothing else changed."""
    parts, order = _unpack(content)
    strings = _strings(parts.get(_STRINGS, b""))
    known = {s.strip(): s for s in strings}
    by_sheet: dict[str, list[Column]] = {}
    for column in columns:
        by_sheet.setdefault(column.sheet.strip(), []).append(column)
    paths = _sheets(parts)
    for sheet, wanted in by_sheet.items():
        path = paths.get(sheet)
        if path is None or path not in parts:
            raise WorkbookError("sheet")
        parts[path] = _fill_sheet(
            _text(parts[path]), wanted, strings, known, code_row, first_row
        ).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for info in order:
            entry = zipfile.ZipInfo(info.filename, info.date_time)
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, parts[info.filename])
    return out.getvalue()


def _unpack(content: bytes) -> tuple[dict[str, bytes], list[zipfile.ZipInfo]]:
    if len(content) > MAX_BYTES:
        raise WorkbookError("size")
    parts: dict[str, bytes] = {}
    left = MAX_UNPACKED
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            order = [i for i in archive.infolist() if not i.is_dir()]
            if len(order) > MAX_PARTS or len({i.filename for i in order}) != len(order):
                raise WorkbookError("parts")
            for info in order:
                # The declared size may lie, so what is read is what is counted.
                with archive.open(info) as part:
                    data = part.read(left + 1)
                left -= len(data)
                if left < 0:
                    raise WorkbookError("size")
                parts[info.filename] = data
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError) as error:
        raise WorkbookError("zip") from error
    return parts, order


def _text(part: bytes) -> str:
    try:
        return part.decode("utf-8")
    except UnicodeDecodeError as error:
        raise WorkbookError("encoding") from error


def _attribute(tag: str, name: str) -> str | None:
    found = re.search(rf'\s{name}="([^"]*)"', tag)
    return None if found is None else html.unescape(found[1])


def _sheets(parts: Mapping[str, bytes]) -> dict[str, str]:
    """The part that holds each sheet, by the sheet's name."""
    links = {
        _attribute(tag, "Id"): _attribute(tag, "Target") or ""
        for tag in re.findall(r"<Relationship\s[^<>]*>", _text(parts.get(_LINKS, b"")))
    }
    return {
        (_attribute(tag, "name") or "").strip(): "xl/" + links.get(_attribute(tag, "r:id"), "")
        for tag in re.findall(r"<sheet\s[^<>]*>", _text(parts.get(_WORKBOOK, b"")))
    }


def _strings(part: bytes) -> list[str]:
    return [html.unescape("".join(_WORDS.findall(item))) for item in _ITEM.findall(_text(part))]


def _fill_sheet(  # noqa: PLR0913, PLR0917 - one private step of `fill`
    text: str,
    columns: Sequence[Column],
    strings: Sequence[str],
    known: Mapping[str, str],
    code_row: int,
    first_row: int,
) -> str:
    start, end = text.find("<sheetData>"), text.find("</sheetData>")
    if start < 0 or end < start:
        raise WorkbookError("sheet")
    start += len("<sheetData>")
    rows = {int(m[1]): (m[2], m[3] or "") for m in _ROW.finditer(text, start, end)}
    heads = {
        m[1]: _held(m[3], m[4] or "", strings)
        for m in _CELL.finditer(rows.get(code_row, ("", ""))[1])
    }
    if any(not _is_code(heads.get(c.letters, ""), c.code) for c in columns):
        raise WorkbookError("codes")
    answered = range(first_row, first_row + max((len(c.cells) for c in columns), default=0))
    # Only the rows with an answer and those the file has: a row number says nothing of its size.
    for number in {*answered, *(r for r in rows if r >= first_row)}:
        attributes, held = rows.get(number, ("", ""))
        if not held and number not in answered:
            continue
        written = _fill_row(held, number, _answers(columns, known, number - first_row))
        if number in rows or written:
            rows[number] = (attributes, written)
    body = "".join(
        f'<row r="{number}"{attributes}>{cells}</row>'
        for number, (attributes, cells) in sorted(rows.items())
    )
    return text[:start] + body + text[end:]


def _answers(
    columns: Sequence[Column], known: Mapping[str, str], index: int
) -> dict[str, str | Decimal | None]:
    """What each column holds in one row; None leaves its cell empty."""
    out: dict[str, str | Decimal | None] = {}
    for column in columns:
        value = column.cells[index] if index < len(column.cells) else None
        # The lists compare text exactly, spaces included.
        out[column.letters] = known.get(value, value) if isinstance(value, str) else value
    return out


def _fill_row(row: str, number: int, new: Mapping[str, str | Decimal | None]) -> str:
    cells = {m[1]: (m[0], m[3]) for m in _CELL.finditer(row)}
    out = {letters: whole for letters, (whole, _) in cells.items()}
    for letters, value in new.items():
        held = cells.get(letters)
        if value is None and held is None:
            continue
        style = re.search(r'\ss="\d+"', held[1]) if held else None
        out[letters] = _cell(f"{letters}{number}", style[0] if style else "", value)
    return "".join(out[letters] for letters in sorted(out, key=lambda x: (len(x), x)))


def _cell(reference: str, style: str, value: str | Decimal | None) -> str:
    if value is None:
        return f'<c r="{reference}"{style}/>'
    if isinstance(value, Decimal):
        return f'<c r="{reference}"{style}><v>{value:f}</v></c>'
    text = html.escape(value, quote=False)
    return (
        f'<c r="{reference}"{style} t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'
    )


def _held(attributes: str, inside: str, strings: Sequence[str]) -> str:
    kind = _attribute(attributes, "t")
    found = re.search(r"<(?:v|t)(?:\s[^<>]*)?>([^<]*)</(?:v|t)>", inside)
    if found is None:
        return ""
    if kind == "s":
        index = int(found[1]) if found[1].isdigit() else len(strings)
        return strings[index] if index < len(strings) else ""
    return html.unescape(found[1])


def _is_code(held: str, code: str) -> bool:
    """The authority's own files hold some codes as numbers: 1.13 is kept as 1.1299999999999999."""
    if held.strip() == code:
        return True
    try:
        return "." in held and abs(float(held) - float(code)) < 1e-9 and len(held) > len(code)
    except ValueError:
        return False
