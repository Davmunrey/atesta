"""Bringing a customer's spreadsheet into a register (spreadsheet-import spec).

One engine for every kind: it finds the columns, reads each value, and says row by row what would
be new, what would change and what cannot be imported. A `Target` lists the fields of its register,
checks a row with the register's own rules and writes it. Nothing is written before a person
confirms the rows, and then only if nothing changed since they looked.

The file is customer content: read in memory, never kept, logged or copied into audit metadata.
"""

import hashlib
import io
import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, Protocol, cast

from atesta_core.spreadsheet import Cell, as_date, as_text, find_header, fold, match_columns
from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import BaseModel, ValidationError
from pydantic import Field as Bounded
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from atesta_api.modules.identity.api import Member, without_connection
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.i18n import message, spanish
from atesta_api.platform.limits import REFUSED
from atesta_api.platform.spreadsheet import (
    ERRORS,
    MAX_BYTES,
    MAX_COLUMNS,
    MAX_ROWS,
    NO_RESULT,
    Row,
    Sheet,
    read_file,
)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORM_OVERHEAD_BYTES = 1024 * 1024  # boundaries and the options, which can list every row
UPLOAD_BYTES = MAX_BYTES + FORM_OVERHEAD_BYTES  # the whole request of a route taking a file
SHOWN_CHARACTERS = 300
_DASHES = "-–— "  # how people write "nothing here" in a cell

type Value = str | int | bool | date
type Values = dict[str, Value]
type State = Literal["new", "change", "same", "skipped", "error"]
type FieldKind = Literal["text", "choice", "number", "date"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# --- what a register offers to the engine ----------------------------------------------------


@dataclass(frozen=True, slots=True)
class Choice:
    """An allowed value. A key of "" means that the cell says nothing, as "Pendiente" does."""

    key: str
    label: str
    names: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ImportField:
    key: str
    label: str
    names: tuple[str, ...] = ()
    kind: FieldKind = "text"
    choices: tuple[Choice, ...] = ()  # for a number: words such as "Anual"
    required: bool = False  # a new row cannot do without it
    max_length: int = 200
    bounds: tuple[int, int] = (0, 0)
    past: bool = False
    whole: bool = False  # keep line breaks; other texts are one line


@dataclass(frozen=True, slots=True)
class Refusal:
    code: str  # a key of the API messages under import.problems
    on: str | None = None  # the field it is about
    values: Mapping[str, object] = field(default_factory=dict)


class RefusedError(Exception):
    def __init__(self, *refusals: Refusal) -> None:
        super().__init__("refused")
        self.refusals = refusals


class Target(Protocol):
    """A register that takes rows. `Item` below is whatever names one of its records."""

    kind: str  # audit action prefix and advisory lock
    key_field: str
    fields: list[ImportField]

    def identify(self, values: Values) -> tuple[str, str]:
        """The item's identity and the title a person knows it by; RefusedError if there is none."""
        ...

    def current(self, identity: str) -> Values | None: ...

    def settle(self, values: Values, current: Values | None) -> Values | None:
        """The values the item would end with; None when the row has nothing to import."""
        ...

    def check(self, identity: str, values: Values, current: Values | None) -> object:
        """What `write` will take, or RefusedError."""
        ...

    def together(self, items: Mapping[str, Values]) -> dict[str, Refusal]:
        """What is wrong with these items as a set, by identity: an item may name another one."""
        ...

    def write(self, identity: str, checked: object, current: Values | None) -> None: ...

    def existing(self) -> Iterable[tuple[Values, str]]:
        """The recorded items and a caption for each, for the template."""
        ...


def names_of(group: str, key: str) -> tuple[str, ...]:
    """Every way a header or a value may be written, in English or Spanish."""
    out: list[str] = []
    for words in (message, spanish):
        out += [words(f"import.{group}.{key}")]
        out += words(f"import.{group}.{key}_names").split("|")
    return tuple(dict.fromkeys(out))


def labelled(group: str, key: str, **more: Any) -> ImportField:
    label = message(f"import.{group}.{key}")
    return ImportField(key=key, label=label, names=names_of(group, key), **more)


def choice(key: str, name: str) -> Choice:
    return Choice(key, message(f"import.values.{name}"), names_of("values", name))


def yes_no() -> tuple[Choice, ...]:
    return choice("yes", "yes"), choice("no", "no")


# --- what goes in and out --------------------------------------------------------------------


class ImportOptions(BaseModel):
    sheet: str | None = None
    header_row: int | None = None  # as the sheet numbers it
    columns: dict[str, int] | None = None  # field -> column index, from 0; None: recognise them
    values: dict[str, dict[str, str]] = {}  # field -> value in the file -> choice key
    defaults: dict[str, str] = {}  # field -> value for the empty cells of new rows


class ApplyOptions(ImportOptions):
    fingerprint: str
    rows: list[int] = Bounded(min_length=1, max_length=MAX_ROWS)


class ChoiceOut(BaseModel):
    key: str
    label: str


class ImportFieldOut(BaseModel):
    key: str
    label: str
    kind: FieldKind
    required: bool
    choices: list[ChoiceOut]


class ColumnOut(BaseModel):
    index: int
    letter: str
    title: str
    sample: str


class UnknownValue(BaseModel):
    field: str
    value: str
    count: int
    meaning: str | None  # the choice the person gave it


class ImportChange(BaseModel):
    field: str
    before: str
    after: str


class ImportProblem(BaseModel):
    field: str | None
    code: str
    message: str


class ImportRow(BaseModel):
    row: int
    title: str
    state: State
    changes: list[ImportChange]
    problems: list[ImportProblem]


class ImportPreview(BaseModel):
    sheets: list[str]
    sheet: str
    header_row: int
    file_columns: list[ColumnOut]
    fields: list[ImportFieldOut]
    columns: dict[str, int]
    key_field: str
    unknown_values: list[UnknownValue]
    missing_values: dict[str, int]  # field -> new rows that cannot do without it
    rows: list[ImportRow]
    counts: dict[State, int]
    fingerprint: str


class ImportResult(BaseModel):
    added: int
    changed: int


# --- reading cells ---------------------------------------------------------------------------


def _choice_named(options: Sequence[Choice], raw: str) -> Choice | None:
    wanted = fold(raw)
    for option in options:
        if raw == option.key or wanted in {fold(n) for n in (option.key, option.label)} - {""}:
            return option
    return next((o for o in options if wanted in {fold(n) for n in o.names} - {""}), None)


def _number(spec: ImportField, raw: str) -> int | None:
    named = _choice_named(spec.choices, raw)
    digits = named.key if named else raw
    if not digits.isascii() or not digits.isdigit() or len(digits) > 6:
        return None
    low, high = spec.bounds
    return int(digits) if low <= int(digits) <= high else None


def _clean(raw: str, *, whole: bool) -> str:
    raw = raw.replace("_x000D_", "")
    if not whole:
        return " ".join(raw.split())
    return "".join(c for c in raw if c in "\n\t" or (c >= " " and c != "\x7f")).strip()


def read_value(spec: ImportField, cell: Cell, given: Mapping[str, str]) -> Value | None:
    """The cell as the register holds it; None when it says nothing; RefusedError when unknown."""
    raw = _clean(as_text(cell), whole=spec.whole)
    if not raw:
        return None
    if spec.kind != "text" and not raw.strip(_DASHES):
        return None
    if raw == NO_RESULT or raw in ERRORS:
        raise RefusedError(Refusal("formula" if raw == NO_RESULT else "excel_error", spec.key))
    if spec.kind == "choice":
        if given.get(raw) == "":
            return None
        found = next((o for o in spec.choices if o.key == given.get(raw)), None)
        found = found or _choice_named(spec.choices, raw)
        if found is None:
            raise RefusedError(Refusal("unknown_value", spec.key, {"value": _short(raw, 60)}))
        return found.key or None
    if spec.kind == "number":
        number = _number(spec, raw)
        if number is None:
            low, high = spec.bounds
            raise RefusedError(Refusal("number", spec.key, {"low": low, "high": high}))
        return number
    if spec.kind == "date":
        day = as_date(cell)
        if day is None:
            raise RefusedError(Refusal("date", spec.key))
        if spec.past and day > local_today():
            raise RefusedError(Refusal("future", spec.key))
        return day
    if len(raw) > spec.max_length:
        raise RefusedError(Refusal("too_long", spec.key, {"max": spec.max_length}))
    return raw


def _short(value: str, limit: int = SHOWN_CHARACTERS) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _shown(spec: ImportField, value: Value | None, *, cut: bool = True) -> str:
    if value is None:
        return ""
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if spec.kind == "choice":
        return next((c.label for c in spec.choices if c.key == value), str(value))
    return _short(str(value)) if cut else str(value)


# --- the preview -----------------------------------------------------------------------------


@dataclass(slots=True)
class _Planned:
    row: int
    title: str
    state: State
    current: Values | None = None
    after: Values = field(default_factory=dict)
    refusals: list[Refusal] = field(default_factory=list)
    identity: str = ""
    checked: object = None


@dataclass(slots=True)
class _Plan:
    sheets: list[Sheet]
    sheet: Sheet
    header: Row | None
    columns: dict[str, int]
    unknown: Counter[tuple[str, str]]
    missing: Counter[str]
    rows: list[_Planned]
    fingerprint: str


def _layout(
    target: Target, sheets: list[Sheet], options: ImportOptions
) -> tuple[Sheet, int, dict[str, int]]:
    """The sheet, the position of its header among its rows, and the column of each field."""
    names = {f.key: f.names for f in target.fields}

    def found(sheet: Sheet) -> tuple[int, dict[str, int]]:
        return find_header([r.cells for r in sheet.rows], names)

    if options.sheet is not None:
        chosen = next((s for s in sheets if s.name == options.sheet), None)
        if chosen is None:
            raise _error(422, "import.sheet_not_found")
    else:
        chosen = max(sheets, key=lambda s: (target.key_field in found(s)[1], len(found(s)[1])))
    if chosen.truncated:
        raise _error(422, "import.too_many_rows")
    position, columns = found(chosen)
    if options.header_row is not None:
        at = [i for i, r in enumerate(chosen.rows) if r.number == options.header_row]
        if not at:
            raise _error(422, "import.header_not_found")
        position = at[0]
        columns = match_columns(chosen.rows[position].cells, names)
    if options.columns is not None:
        columns = {k: i for k, i in options.columns.items() if k in names and 0 <= i < MAX_COLUMNS}
    return chosen, position, columns


def _cells(row: Row, columns: Mapping[str, int]) -> dict[str, Cell]:
    return {k: row.cells[i] for k, i in columns.items() if i < len(row.cells)}


def _read_row(
    target: Target, row: Row, columns: Mapping[str, int], options: ImportOptions
) -> tuple[Values, list[Refusal]]:
    values: Values = {}
    refusals: list[Refusal] = []
    cells = _cells(row, columns)
    for spec in target.fields:
        try:
            value = read_value(spec, cells.get(spec.key), options.values.get(spec.key, {}))
        except RefusedError as refused:
            refusals += refused.refusals
        else:
            if value is not None:
                values[spec.key] = value
    return values, refusals


def _plan_row(
    target: Target, number: int, values: Values, refusals: list[Refusal], defaults: Values
) -> _Planned:
    raw_key = values.get(target.key_field)
    planned = _Planned(number, _short(str(raw_key or ""), 120), "error", refusals=refusals)
    if raw_key is None:
        if not any(r.on == target.key_field for r in refusals):
            refusals.append(Refusal("missing", target.key_field))
        return planned
    try:
        planned.identity, planned.title = target.identify(values)
    except RefusedError as refused:
        if len(values) == 1 and not refusals:  # a heading between the rows, or a note
            planned.state = "skipped"
        refusals += refused.refusals
        return planned
    current = planned.current = target.current(planned.identity)
    if refusals:  # and everything else the row lacks, so the person corrects it once
        known = {**defaults, **(current or {}), **values}
        told = {r.on for r in refusals}
        refusals += [
            Refusal("missing", f.key)
            for f in target.fields
            if f.required and f.key not in known and f.key not in told
        ]
        return planned
    try:
        after = _settled(target, values, current, defaults)
        if after is None:
            planned.state = "skipped"
            return planned
        planned.after = after
        if after == current:
            planned.state = "same"
            return planned
        lacking = [f.key for f in target.fields if f.required and f.key not in after]
        if lacking:
            raise RefusedError(*(Refusal("missing", key) for key in lacking))
        planned.checked = target.check(planned.identity, after, current)
    except RefusedError as refused:
        refusals += refused.refusals
        return planned
    planned.state = "new" if current is None else "change"
    return planned


def _settled(
    target: Target, values: Values, current: Values | None, defaults: Values
) -> Values | None:
    """Values given for empty cells complete a new row; they never make one out of nothing."""
    if current is None and defaults:
        try:
            if target.settle(values, None) is None:
                return None
        except RefusedError:
            pass  # what it lacks may be among the defaults
        values = {**defaults, **values}
    return target.settle(values, current)


def _defaults(target: Target, options: ImportOptions) -> Values:
    out: Values = {}
    for spec in target.fields:
        if spec.key in options.defaults and spec.key != target.key_field:
            try:
                value = read_value(spec, options.defaults[spec.key], {})
            except RefusedError:
                raise _error(422, "import.default_invalid") from None
            if value is not None:
                out[spec.key] = value
    return out


def _refuse_repeats(rows: list[_Planned]) -> None:
    where: dict[str, list[_Planned]] = {}
    for planned in rows:
        if planned.identity and planned.state != "skipped":
            where.setdefault(planned.identity, []).append(planned)
    for same in where.values():
        for planned in same if len(same) > 1 else []:
            others = ", ".join(str(p.row) for p in same if p is not planned)
            planned.state = "error"
            planned.refusals.append(Refusal("repeated", None, {"rows": _short(others, 60)}))


def _refuse_together(target: Target, rows: list[_Planned]) -> None:
    """A refused row can leave another one without what it names, so this runs until none falls."""
    while True:
        ready = {p.identity: p for p in rows if p.state in ("new", "change", "same")}
        refused = target.together({i: p.after for i, p in ready.items()})
        if not refused:
            return
        for identity, refusal in refused.items():
            ready[identity].state = "error"
            ready[identity].refusals.append(refusal)


def _make_plan(target: Target, filename: str, data: bytes, options: ImportOptions) -> _Plan:
    sheets = [s for s in read_file(filename, data) if s.rows]
    if not sheets:
        raise _error(422, "import.file_empty")
    sheet, position, columns = _layout(target, sheets, options)
    header = sheet.rows[position]
    defaults = _defaults(target, options)
    unknown: Counter[tuple[str, str]] = Counter()
    missing: Counter[str] = Counter()
    rows: list[_Planned] = []
    if target.key_field in columns:
        for row in sheet.rows[position + 1 :]:
            values, refusals = _read_row(target, row, columns, options)
            if not values and not refusals:
                continue
            for key, cell in _cells(row, columns).items():
                raw = _clean(as_text(cell), whole=False)
                refused = any(r.code == "unknown_value" and r.on == key for r in refusals)
                if refused or raw in options.values.get(key, {}):
                    unknown[key, raw] += 1
            planned = _plan_row(target, row.number, values, refusals, defaults)
            if planned.identity and planned.current is None:
                missing.update(
                    str(r.on)
                    for r in planned.refusals
                    if r.code == "missing" and r.on != target.key_field
                )
            rows.append(planned)
        _refuse_repeats(rows)
        _refuse_together(target, rows)
    seen = {
        "file": hashlib.sha256(data).hexdigest(),
        "layout": [sheet.name, header.number, sorted(columns.items())],
        "rows": [[p.row, p.state, p.identity, _stable(p.current), _stable(p.after)] for p in rows],
    }
    fingerprint = hashlib.sha256(json.dumps(seen, sort_keys=True, default=str).encode()).hexdigest()
    return _Plan(sheets, sheet, header, columns, unknown, missing, rows, fingerprint)


def _stable(values: Values | None) -> list[tuple[str, str]] | None:
    return None if values is None else sorted((k, str(v)) for k, v in values.items())


def _file_columns(plan: _Plan) -> list[ColumnOut]:
    header = plan.header
    if header is None:
        return []
    below = [r.cells for r in plan.sheet.rows if r.number > header.number][:20]
    width = max((len(c) for c in [header.cells, *below]), default=0)
    out = []
    for index in range(width):
        title = as_text(header.cells[index]) if index < len(header.cells) else ""
        sample = next((s for c in below if index < len(c) and (s := as_text(c[index]))), "")
        if title or sample:
            out.append(
                ColumnOut(
                    index=index,
                    letter=get_column_letter(index + 1),
                    title=_short(title, 80),
                    sample=_short(sample, 80),
                )
            )
    return out


def _out(target: Target, plan: _Plan, options: ImportOptions) -> ImportPreview:
    specs = {f.key: f for f in target.fields}

    def problem(refusal: Refusal) -> ImportProblem:
        label = specs[refusal.on].label if refusal.on in specs else ""
        words = message(f"import.problems.{refusal.code}")
        return ImportProblem(
            field=refusal.on,
            code=refusal.code,
            message=words.format(field=label, **refusal.values),
        )

    def changes(planned: _Planned) -> list[ImportChange]:
        if planned.state not in ("new", "change"):
            return []
        before = planned.current or {}  # a change is shown whole: it replaces what is recorded
        return [
            ImportChange(
                field=key,
                before=_shown(spec, before.get(key), cut=not before),
                after=_shown(spec, planned.after.get(key), cut=not before),
            )
            for key, spec in specs.items()
            if key != target.key_field and before.get(key) != planned.after.get(key)
        ]

    states = Counter(p.state for p in plan.rows)
    return ImportPreview(
        sheets=[s.name for s in plan.sheets],
        sheet=plan.sheet.name,
        header_row=plan.header.number if plan.header else 1,
        file_columns=_file_columns(plan),
        fields=[
            ImportFieldOut(
                key=f.key,
                label=f.label,
                kind=f.kind,
                required=f.required or f.key == target.key_field,
                choices=[ChoiceOut(key=c.key, label=c.label) for c in f.choices]
                if f.kind == "choice"
                else [],
            )
            for f in target.fields
        ],
        columns=plan.columns,
        key_field=target.key_field,
        unknown_values=[
            UnknownValue(
                field=key,
                value=raw,
                count=count,
                meaning=options.values.get(key, {}).get(raw),
            )
            for (key, raw), count in plan.unknown.items()
        ],
        missing_values=dict(plan.missing),
        rows=[
            ImportRow(
                row=p.row,
                title=p.title,
                state=p.state,
                changes=changes(p),
                problems=[problem(r) for r in p.refusals] if p.state == "error" else [],
            )
            for p in plan.rows
        ],
        counts={s: states[s] for s in ("new", "change", "same", "skipped", "error")},
        fingerprint=plan.fingerprint,
    )


# --- the requests ----------------------------------------------------------------------------

IMPORT_BODY = {
    "required": True,
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": ["file"],
                "properties": {
                    "file": {"type": "string", "format": "binary"},
                    "options": {"type": "string", "description": "JSON: see the import spec"},
                },
            }
        }
    },
}


async def read_upload(request: Request) -> tuple[str, bytes, str]:
    """File name, bytes and options. The declared length is checked before the body is read."""
    declared = request.headers.get("content-length", "")
    if not declared.isdigit():
        raise _error(411, "import.length_required")
    if int(declared) > UPLOAD_BYTES:
        raise _error(413, "import.file_too_large")
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise _error(422, "import.file_missing")
    async with without_connection(request):
        try:
            form = await request.form(max_files=1, max_fields=1)
        except StarletteHTTPException as refused:
            if refused.status_code in REFUSED:
                raise
            raise _error(422, "import.file_missing") from None
    try:
        upload = form.get("file")
        options = form.get("options", "{}")
        if not isinstance(upload, UploadFile) or not isinstance(options, str):
            raise _error(422, "import.file_missing")
        return upload.filename or "", await upload.read(MAX_BYTES + 1), options
    finally:
        await form.close()


def _options[T: ImportOptions](model: type[T], raw: str) -> T:
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        raise _error(422, "import.options_invalid") from None


type MakeTarget = Callable[[], Target]


async def preview_import(request: Request, make: MakeTarget) -> ImportPreview:
    filename, data, raw = await read_upload(request)
    options = _options(ImportOptions, raw)

    def work() -> ImportPreview:
        target = make()
        return _out(target, _make_plan(target, filename, data, options), options)

    return await run_in_threadpool(work)


async def apply_import(
    request: Request,
    make: MakeTarget,
    *,
    session: Session,
    member: Member,
    audit_target: tuple[str, str],
) -> ImportResult:
    filename, data, raw = await read_upload(request)
    options = _options(ApplyOptions, raw)

    def work() -> ImportResult:
        org = member.organization_id
        lock = f"import:{org}:{':'.join(audit_target)}"
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": lock}
        )
        target = make()
        plan = _make_plan(target, filename, data, options)
        ready = {p.row: p for p in plan.rows if p.state in ("new", "change")}
        if plan.fingerprint != options.fingerprint or not set(options.rows) <= set(ready):
            raise _error(409, "import.changed")
        confirmed = [ready[n] for n in sorted(set(options.rows))]
        if target.together({p.identity: p.after for p in confirmed}):
            raise _error(422, "import.rows_needed")
        for planned in confirmed:
            target.write(planned.identity, planned.checked, planned.current)
        added = sum(p.state == "new" for p in confirmed)
        record(
            session,
            organization_id=org,
            action=f"{target.kind}.imported",
            target_type=audit_target[0],
            target_id=audit_target[1],
            actor_user_id=member.user_id,
            metadata={
                "added": added,
                "changed": len(confirmed) - added,
                "sha256": hashlib.sha256(data).hexdigest(),
            },
        )
        return ImportResult(added=added, changed=len(confirmed) - added)

    return await run_in_threadpool(work)


# --- the template ----------------------------------------------------------------------------


def template(target: Target, caption: str | None = None) -> bytes:
    """A workbook with the headers, the allowed values and what is already recorded."""
    book = Workbook()
    sheet = cast(Worksheet, book.active)
    sheet.title = message("import.template.sheet")
    guide = book.create_sheet(message("import.template.guide"))
    specs = target.fields
    head = [f.label for f in specs]
    if caption:
        head.insert(1, caption)
    _line(sheet, 1, head)
    for number, (values, title) in enumerate(target.existing(), start=2):
        line = [_template_cell(f, values.get(f.key)) for f in specs]
        if caption:
            line.insert(1, title)
        _line(sheet, number, line)
    _guide(guide, target)
    for index, label in enumerate(head, start=1):
        letter = get_column_letter(index)
        sheet.column_dimensions[letter].width = max(16, min(44, len(label) + 6))
        spec = next((f for f in specs if f.label == label), None)
        if spec is None:
            sheet.column_dimensions[letter].width = 60
        elif spec.kind == "choice" and spec.choices:
            row = specs.index(spec) + 2
            last = get_column_letter(2 + sum(1 for c in spec.choices if c.key))
            rule = DataValidation(
                type="list", formula1=f"='{guide.title}'!$C${row}:${last}${row}", allow_blank=True
            )
            rule.add(f"{letter}2:{letter}{MAX_ROWS}")
            sheet.add_data_validation(rule)
        elif spec.kind == "date":
            for cell in sheet[letter][1:]:
                cell.number_format = "dd/mm/yyyy"
    for page in (sheet, guide):
        page.freeze_panes = "A2"
        for cell in page[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="E8EAEE")
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _template_cell(spec: ImportField, value: Value | None) -> Cell:
    return (
        value
        if isinstance(value, date | int) and value is not None
        else (
            next((c.label for c in spec.choices if c.key == value), str(value)) if value else None
        )
    )


def _line(sheet: Worksheet, row: int, values: Sequence[Cell]) -> None:
    for column, value in enumerate(values, start=1):
        if value is None or value == "":
            continue
        cell = sheet.cell(row, column, value)
        if isinstance(value, str):
            cell.data_type = "s"  # a text that starts with "=" stays a text, never a formula


def _guide(sheet: Worksheet, target: Target) -> None:
    def say(key: str) -> str:
        return message(f"import.template.{key}")

    _line(sheet, 1, [say("column"), say("rule"), say("allowed")])
    for number, spec in enumerate(target.fields, start=2):
        rule = say("required" if spec.required or spec.key == target.key_field else "optional")
        allowed = [c.label for c in spec.choices if c.key] if spec.kind == "choice" else []
        _line(sheet, number, [spec.label, rule, *allowed])
    sheet.column_dimensions["A"].width = 36
    sheet.column_dimensions["B"].width = 16
    _line(sheet, len(target.fields) + 3, [say("empty_cells")])
