"""Write answers into somebody else's workbook: an authority's (incident-reports spec) with `fill`,
or a client's questionnaire (client-questionnaires spec) with `put` and `lists`.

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
from bisect import bisect_left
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
    return _pack(parts, order)


def _pack(parts: Mapping[str, bytes], order: Sequence[zipfile.ZipInfo]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for info in order:
            entry = zipfile.ZipInfo(info.filename, info.date_time)
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, parts[info.filename])
    return out.getvalue()


def _unpack(
    content: bytes, most: int = MAX_BYTES, unpacked: int = MAX_UNPACKED, count: int = MAX_PARTS
) -> tuple[dict[str, bytes], list[zipfile.ZipInfo]]:
    if len(content) > most:
        raise WorkbookError("size")
    parts: dict[str, bytes] = {}
    left = unpacked
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            order = [i for i in archive.infolist() if not i.is_dir()]
            if len(order) > count or len({i.filename for i in order}) != len(order):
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

    def part(target: str) -> str:
        return target[1:] if target.startswith("/") else f"xl/{target}"

    return {
        (_attribute(tag, "name") or "").strip(): part(links.get(_attribute(tag, "r:id"), ""))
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


# --- a client's questionnaire ----------------------------------------------------------------

_BOUNDS = (5 * 1024 * 1024, 15 * 1024 * 1024, 2000)  # what the spreadsheet import takes
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")  # no place in XML
_LIST = re.compile(
    r"<((?:x14:)?dataValidation)\s([^<>]*)>((?:[^<]|<(?!/?(?:x14:)?dataVal))*+)</\1>"
)
_FORMULA = re.compile(r"<(?:x14:)?formula1>(?:<xm:f>)?([^<]*)<")
_PLACES = re.compile(r"<xm:sqref>([^<]*)</xm:sqref>")
_AREA = re.compile(r"\$?([A-Z]{1,3})\$?(\d{1,7})(?::\$?([A-Z]{1,3})\$?(\d{1,7}))?")
_MOST_WORDS = 50  # of a list worth reading
_MOST_AREAS = 5000  # lists or merged cells in a file: more would hold a server for too long
_WHOLE = re.compile(r"\$?([A-Z]{1,3}):\$?([A-Z]{1,3})")
_LAST_ROW = 1_048_576


def put(content: bytes, cells: Mapping[str, Mapping[tuple[str, int], str | None]]) -> bytes:
    """The same workbook with a text in each named cell, by sheet, and nothing else changed. None
    empties the cell, unless it has a formula. The formulas that read those cells are calculated
    again when it is opened."""
    parts, order = _unpack(content, *_BOUNDS)
    paths = _sheets(parts)
    for sheet, wanted in cells.items():
        path = paths.get(sheet.strip())
        if path is None or path not in parts:
            raise WorkbookError("sheet")
        parts[path] = _put_sheet(_text(parts[path]), wanted).encode()
    book = _text(parts.get(_WORKBOOK, b""))
    parts[_WORKBOOK] = re.sub(
        r"<calcPr(?![^<>]*fullCalcOnLoad)", '<calcPr fullCalcOnLoad="1"', book, count=1
    ).encode()
    return _pack(parts, order)


def _put_sheet(text: str, wanted: Mapping[tuple[str, int], str | None]) -> str:
    start, end = text.find("<sheetData>"), text.find("</sheetData>")
    if start < 0 or end < start:
        raise WorkbookError("sheet")
    start += len("<sheetData>")
    by_row: dict[int, dict[str, str | None]] = {}
    for (letters, number), value in wanted.items():
        by_row.setdefault(number, {})[letters] = _CONTROL.sub("", value) if value else None
    rows = list(_ROW.finditer(text, start, end))
    if len(rows) != len(re.findall(r"<row[\s/>]", text[start:end])):
        raise WorkbookError("sheet")  # written in a way this does not read: never lose a row
    out: list[str] = []
    done = start
    for row in rows:
        number = int(row[1])
        for new in sorted(n for n in by_row if n < number):
            out += [text[done : row.start()], _new_row(new, by_row.pop(new))]
            done = row.start()
        if number in by_row:
            held = row[3] or ""
            found = {m[1]: m[4] or "" for m in _CELL.finditer(held)}
            if len(found) != len(re.findall(r"<c[\s/>]", held)):
                raise WorkbookError("sheet")
            values = by_row.pop(number)
            formulas = {letters for letters in values if "<f" in found.get(letters, "")}
            if any(values[letters] for letters in formulas):
                raise WorkbookError("formula")
            values = {k: v for k, v in values.items() if k not in formulas}
            out += [
                text[done : row.start()],
                f'<row r="{number}"{row[2]}>{_fill_row(held, number, values)}</row>',
            ]
            done = row.end()
    out.append(text[done:end])
    out += [_new_row(n, by_row[n]) for n in sorted(by_row)]
    return text[:start] + "".join(out) + text[end:]


def _new_row(number: int, values: Mapping[str, str | None]) -> str:
    return f'<row r="{number}">{_fill_row("", number, values)}</row>'


type Area = tuple[int, int, int, int]  # first and last column, first and last row


@dataclass(frozen=True, slots=True)
class Admitted:
    """The words a list lets a person choose in some cells. No words: it could not be read."""

    areas: Sequence[Area]
    words: Sequence[str]

    def covers(self, letters: str, row: int) -> bool:
        column = _column(letters)
        return any(a <= column <= b and c <= row <= d for a, b, c, d in self.areas)


@dataclass(frozen=True, slots=True)
class Merged:
    """The merged cells of a sheet. Only the first of each one is ever seen."""

    areas: Sequence[Area]

    def hides(self, letters: str, row: int) -> bool:
        column = _column(letters)
        return any(
            a <= column <= b and c <= row <= d and (column, row) != (a, c)
            for a, b, c, d in self.areas
        )


def merges(content: bytes) -> dict[str, Merged]:
    parts, _ = _unpack(content, *_BOUNDS)
    out: dict[str, Merged] = {}
    for sheet, path in _sheets(parts).items():
        found = re.findall(r"<mergeCell\s([^<>]*)>", _text(parts.get(path, b"")))
        if len(found) > _MOST_AREAS:
            raise WorkbookError("sheet")
        areas = (_area(_attribute(f" {tag}", "ref") or "") for tag in found)
        out[sheet] = Merged([a for a in areas if a])
    return out


def lists(content: bytes) -> dict[str, list[Admitted]]:
    """The lists of each sheet, by its name. One this cannot read has no words."""
    parts, _ = _unpack(content, *_BOUNDS)
    paths = _sheets(parts)
    strings = _strings(parts.get(_STRINGS, b""))
    names = {
        _attribute(f" {m[1]}", "name"): html.unescape(m[2])
        for m in re.finditer(
            r"<definedName\s([^<>]*)>([^<]*)</definedName>", _text(parts.get(_WORKBOOK, b""))
        )
    }
    out: dict[str, list[Admitted]] = {}
    source = _Source(paths, parts, strings)
    seen = 0
    for sheet, path in paths.items():
        text = _text(parts.get(path, b""))
        for found in _LIST.finditer(text):
            formula = _FORMULA.search(found[3])
            places = _PLACES.search(found[3])
            where = places[1] if places else _attribute(f" {found[2]}", "sqref")
            if _attribute(f" {found[2]}", "type") != "list" or formula is None or not where:
                continue
            asked = html.unescape(formula[1]).strip()
            areas = [a for place in where.split() if (a := _area(place))]
            seen += len(areas)
            if seen > _MOST_AREAS:
                raise WorkbookError("sheet")
            if areas:
                words = source.words(names.get(asked, asked), sheet)
                out.setdefault(sheet, []).append(Admitted(areas, words))
    return out


def _column(letters: str) -> int:
    out = 0
    for letter in letters:
        out = out * 26 + ord(letter) - 64
    return out


def _area(place: str) -> Area | None:
    if whole := _WHOLE.fullmatch(place):
        return _column(whole[1]), _column(whole[2]), 1, _LAST_ROW
    found = _AREA.fullmatch(place)
    if found is None:
        return None
    first, top, last, bottom = found[1], int(found[2]), found[3] or found[1], found[4] or found[2]
    return _column(first), _column(last), top, int(bottom)


class _Source:
    """The cells that lists point to. Each sheet is read once, however many lists point to it."""

    def __init__(
        self, paths: Mapping[str, str], parts: Mapping[str, bytes], strings: Sequence[str]
    ) -> None:
        self._paths, self._parts, self._strings = paths, parts, strings
        self._columns: dict[str, dict[int, list[tuple[int, str]]]] = {}

    def _read(self, path: str) -> dict[int, list[tuple[int, str]]]:
        """Each column's cells with something in them, from top to bottom."""
        if path not in self._columns:
            columns: dict[int, list[tuple[int, str]]] = {}
            for row in _ROW.finditer(_text(self._parts.get(path, b""))):
                for cell in _CELL.finditer(row[3] or ""):
                    if held := _held(cell[3], cell[4] or "", self._strings).strip():
                        columns.setdefault(_column(cell[1]), []).append((int(row[1]), held))
            for cells in columns.values():
                cells.sort(key=lambda cell: cell[0])
            self._columns[path] = columns
        return self._columns[path]

    def words(self, formula: str, sheet: str) -> list[str]:
        """What a list says: written in it, or in the cells it points to."""
        if formula.startswith('"') and formula.endswith('"'):
            said = (part.strip() for part in formula[1:-1].split(","))
            return [w for w in said if w][:_MOST_WORDS]
        source, _, place = formula.removeprefix("=").rpartition("!")
        area = _area(place)
        path = self._paths.get(source.strip("'").replace("''", "'").strip() or sheet)
        if area is None or path is None:
            return []
        left, right, top, bottom = area
        found: list[tuple[int, int, str]] = []
        columns = self._read(path)
        for column in range(left, min(right, left + _MOST_WORDS) + 1):
            cells = columns.get(column, [])
            first = bisect_left(cells, top, key=lambda cell: cell[0])
            inside = cells[first : first + _MOST_WORDS]
            found += [(row, column, held) for row, held in inside if row <= bottom]
        return [held for _, _, held in sorted(found)[:_MOST_WORDS]]
