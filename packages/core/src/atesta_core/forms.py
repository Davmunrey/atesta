"""Official forms filled in as linked tables (official-forms spec).

A form is catalog content: tables, columns, types, keys, references and conditions. Nothing here
names a framework (rule 9). An organization's rows hold text; a reference column holds the id of
the row it points to, so a code is typed once and every table that repeats it follows.
"""

import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

type ColumnType = Literal["text", "date", "integer", "money", "choice", "reference"]
type Values = Mapping[str, str]
type Problem = Literal[
    "missing",
    "duplicate",
    "broken_reference",
    "not_listed",
    "format",
    "missing_row",
    "too_many_rows",
]

ITSELF = "self"  # a reference to the row that holds it
MAX_TEXT = 255
_NUMBER = re.compile(r"\d{1,15}")
_MONEY = re.compile(r"\d{1,15}(\.\d{1,2})?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True, slots=True)
class Condition:
    """True when `column` holds one of `values`, or none of them when `negated`. With `field`,
    the value read is that column of the row that `column` points to. A blank column makes it false,
    so `negated` with no values means "is filled in"."""

    column: str
    values: tuple[str, ...]
    field: str | None = None
    negated: bool = False


@dataclass(frozen=True, slots=True)
class Pattern:
    expression: str
    when: Condition | None = None


@dataclass(frozen=True, slots=True)
class Column:
    code: str
    title_es: str
    title_en: str
    type: ColumnType
    key: bool = False  # part of the row's identity: the authority rejects it empty or repeated
    required: bool = False
    essential: bool = False  # the file cannot be named without it: blank or odd, it blocks
    required_when: tuple[Condition, ...] = ()  # required when all of them hold
    options: str | None = None  # the option list of a choice
    table: str | None = None  # the table and column a reference points to
    field: str | None = None
    via: str | None = None  # not asked: read from `field` of the row that column `via` points to
    same_as: str | None = None  # when it does not apply, it repeats this column
    default: str | None = None  # when it does not apply, it holds this text
    patterns: tuple[Pattern, ...] = ()


@dataclass(frozen=True, slots=True)
class Listing:
    """Each row must also be in `table`: `columns` pairs a column here with its column there."""

    table: str
    columns: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Table:
    code: str
    title_es: str
    title_en: str
    requirement: str  # the requirement with its official instructions
    columns: tuple[Column, ...]
    single: bool = False
    at_least_one: bool = False
    listed_in: tuple[Listing, ...] = ()
    constants: Mapping[str, str] = field(default_factory=dict)  # columns nobody fills in


@dataclass(frozen=True, slots=True)
class Row:
    id: str
    table: str
    values: Values


@dataclass(frozen=True, slots=True)
class Finding:
    table: str
    problem: Problem
    blocking: bool  # the file would be rejected, or could not be built
    row_id: str | None = None
    column: str | None = None


def asked(table: Table) -> Iterator[Column]:
    return (c for c in table.columns if c.via is None)


def malformed(table: Table, values: Values, options: Mapping[str, frozenset[str]]) -> list[str]:
    """Columns whose text cannot be stored: unknown, or not of the column's type. A blank or a
    reference to a missing row is not malformed: a draft may be incomplete."""
    columns = {c.code: c for c in asked(table)}
    return [
        code
        for code, value in values.items()
        if code not in columns or not _well_formed(columns[code], value, options)
    ]


def _well_formed(column: Column, value: str, options: Mapping[str, frozenset[str]]) -> bool:
    match column.type:
        case "date":
            return _DATE.fullmatch(value) is not None and _is_date(value)
        case "integer":
            return _NUMBER.fullmatch(value) is not None
        case "money":
            return _MONEY.fullmatch(value) is not None
        case "choice":
            return value in options[column.options or ""]
        case "text" | "reference":
            return 0 < len(value) <= MAX_TEXT and value.isprintable()


def _is_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


class Register:
    """An organization's rows read against their form."""

    def __init__(self, tables: Sequence[Table], rows: Sequence[Row]) -> None:
        self.tables = {t.code: t for t in tables}
        self.columns = {(t.code, c.code): c for t in tables for c in t.columns}
        self.rows = rows
        self._by_id = {r.id: r for r in rows}

    def of(self, table: str) -> list[Row]:
        return [r for r in self.rows if r.table == table]

    def target(self, row: Row, column: Column) -> Row | None:
        """The row a reference points to, if it is there and in the right table."""
        if column.same_as is not None and not self.needed(row, column):
            return self.target(row, self.columns[row.table, column.same_as])
        held = row.values.get(column.code)
        found = row if held == ITSELF else self._by_id.get(held or "")
        return found if found is not None and found.table == column.table else None

    def value(self, row: Row, code: str) -> str | None:
        """What the authority reads in a column, or None when it is blank."""
        column = self.columns[row.table, code]
        if column.via is not None:
            source = self.target(row, self.columns[row.table, column.via])
            return None if source is None else self.value(source, column.field or "")
        if column.type == "reference":
            found = self.target(row, column)
            if found is not None:
                return self.value(found, column.field or "")
        elif code in row.values:
            return row.values[code]
        if column.default is not None and code not in row.values and not self.needed(row, column):
            return column.default
        return None

    def holds(self, row: Row, condition: Condition) -> bool:
        if condition.field is None:
            held = self.value(row, condition.column)
        else:
            source = self.target(row, self.columns[row.table, condition.column])
            held = None if source is None else self.value(source, condition.field)
        if held is None:
            return False
        return (held in condition.values) != condition.negated

    def needed(self, row: Row, column: Column) -> bool:
        return column.required or (
            bool(column.required_when) and all(self.holds(row, c) for c in column.required_when)
        )

    def findings(self) -> list[Finding]:
        return [f for table in self.tables.values() for f in self._table_findings(table)]

    def _table_findings(self, table: Table) -> Iterator[Finding]:
        rows = self.of(table.code)
        if table.at_least_one and not rows:
            yield Finding(table.code, "missing_row", True)
        if table.single and len(rows) > 1:
            yield Finding(table.code, "too_many_rows", True)
        keys = [c.code for c in table.columns if c.key]
        identity = {r.id: tuple(self.value(r, k) for k in keys) for r in rows}
        seen = Counter(identity.values())
        listings = [
            (
                listing,
                {
                    tuple(self.value(r, c) for c in listing.columns.values())
                    for r in self.of(listing.table)
                },
            )
            for listing in table.listed_in
        ]
        for row in rows:
            for column in asked(table):
                yield from self._cell_findings(row, column)
            if keys and None not in identity[row.id] and seen[identity[row.id]] > 1:
                yield Finding(table.code, "duplicate", True, row.id)
            for listing, theirs in listings:
                mine = tuple(self.value(row, c) for c in listing.columns)
                if None not in mine and mine not in theirs:
                    yield Finding(table.code, "not_listed", True, row.id, list(listing.columns)[-1])

    def _cell_findings(self, row: Row, column: Column) -> Iterator[Finding]:
        def found(problem: Problem, blocking: bool) -> Finding:
            return Finding(row.table, problem, blocking, row.id, column.code)

        value = self.value(row, column.code)
        if value is None:
            if column.type == "reference" and column.code in row.values:
                target = self.target(row, column)
                # A row that is there but has no code yet is reported where the code is missing.
                if target is None:
                    yield found("broken_reference", True)
            elif column.key or column.essential or self.needed(row, column):
                yield found("missing", column.key or column.essential)
        elif column.type != "reference" and any(
            re.fullmatch(p.expression, value) is None
            for p in column.patterns
            if p.when is None or self.holds(row, p.when)
        ):
            yield found("format", column.essential)

    def cells(self, table: str) -> tuple[list[str], list[list[str]]]:
        """Header and rows as the authority reads them, constants included."""
        found = self.tables[table]
        header = [c.code for c in found.columns] + list(found.constants)
        body = [
            [self.value(r, c.code) or "" for c in found.columns] + list(found.constants.values())
            for r in self.of(table)
        ]
        return header, body
