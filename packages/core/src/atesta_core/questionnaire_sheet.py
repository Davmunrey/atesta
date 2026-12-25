"""Finding the questions in a client's spreadsheet (client-questionnaires spec). Pure, no I/O.

It proposes which column is which; a person confirms it before anything is recorded.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from atesta_core.spreadsheet import HEADER_SEARCH_ROWS, Cell, as_text, fold

type ColumnRole = Literal["question", "answer", "comment", "reference", "section"]
type Rows = Sequence[Sequence[Cell]]

HEADER_LENGTH = 80  # a longer cell is a sentence, not the title of a column
FEWEST = 2  # cells that ask, for a column with no title to be taken as the questions
HEADING_WORDS = 12


@dataclass(frozen=True, slots=True)
class Layout:
    header: int | None  # position of the title row; None when the questions start at once
    columns: dict[ColumnRole, int]
    ticks: bool = False  # each possible answer has its own column, to tick


@dataclass(frozen=True, slots=True)
class Line:
    position: int  # among the rows
    text: str
    section: str
    reference: str
    answer: str
    comment: str


def _at(row: Sequence[Cell], column: int | None) -> str:
    return as_text(row[column]) if column is not None and column < len(row) else ""


def name_columns(
    row: Sequence[Cell], names: Mapping[ColumnRole, Sequence[str]]
) -> dict[ColumnRole, int]:
    """The column of each role in a title row. "Vendor response (Yes/No)" is an answer, and
    "Question ID" a number: the longest known name inside the title decides."""
    known = [(fold(n), role) for role, listed in names.items() for n in listed]
    order = {name: -i for i, name in reversed(list(enumerate(known)))}
    best: dict[ColumnRole, tuple[tuple[bool, int], int]] = {}
    for index, cell in enumerate(row):
        title = fold(as_text(cell))
        if not title or len(title) > HEADER_LENGTH:
            continue
        inside = [(len(n), role) for n, role in known if n and f" {n} " in f" {title} "]
        if not inside:
            continue
        size, role = max(inside)
        # A title that is only a name wins, the first listed; then the longest name inside one.
        only = size == len(title)
        rank = (only, order[title, role] if only else size)
        if role not in best or rank > best[role][0]:
            best[role] = (rank, index)
    return {role: index for role, (_, index) in best.items()}


def _asks(text: str, openers: Collection[str] = ()) -> bool:
    if text.startswith("¿") or text.rstrip().endswith("?"):
        return True
    first = fold(text).split(" ", 1)[0]
    return any(first.startswith(o[:-1]) if o.endswith("*") else first == o for o in openers)


def _untitled(rows: Rows) -> int | None:
    """The column with most cells that are questions, when there are enough of them."""
    width = max(map(len, rows), default=0)
    counts = [sum(_asks(_at(r, c)) for r in rows) for c in range(width)]
    most = max(counts, default=0)
    return counts.index(most) if most >= FEWEST else None


def _ticked(row: Sequence[Cell], question: int, values: Mapping[str, str]) -> set[int]:
    """The columns to tick: one titled as a "yes" and one as a "no", after the question. A lone
    "Compliant" is where the answer goes, and "No." before the question is a number."""
    said = {i: values.get(fold(as_text(cell))) for i, cell in enumerate(row) if i > question}
    found = {i: value for i, value in said.items() if value}
    return set(found) if {"yes", "no"} <= set(found.values()) else set()


def find_layout(
    rows: Rows, names: Mapping[ColumnRole, Sequence[str]], values: Mapping[str, str] | None = None
) -> Layout | None:
    """None when the sheet does not look like a questionnaire. `values`: what each word,
    as `fold` leaves it, says as an answer."""
    layout = _found_layout(rows, names)
    if layout is None or layout.header is None:
        return layout
    ticks = _ticked(rows[layout.header], layout.columns["question"], values or {})
    if not ticks:
        return layout
    # Neither the answer nor the client's number, whatever their title looks like.
    title = ["" if i in ticks else cell for i, cell in enumerate(rows[layout.header])]
    columns = {**name_columns(title, names), "question": layout.columns["question"]}
    return Layout(layout.header, columns, ticks=True)


def _found_layout(rows: Rows, names: Mapping[ColumnRole, Sequence[str]]) -> Layout | None:
    found = [
        (len(columns), -i)
        for i, row in enumerate(rows[:HEADER_SEARCH_ROWS])
        if "question" in (columns := name_columns(row, names))
        and (len(columns) > 1 or any(_at(r, columns["question"]) for r in rows[i + 1 :]))
    ]
    if found:
        header = -max(found)[1]
        return Layout(header, _with_answer(rows, header, name_columns(rows[header], names)))
    question = _untitled(rows)
    if question is None:
        return None
    first = next(i for i, r in enumerate(rows) if _asks(_at(r, question)))
    titled = first > 0 and sum(bool(as_text(c)) for c in rows[first - 1]) > 1
    columns = name_columns(rows[first - 1], names) if titled else {}
    columns = {role: c for role, c in columns.items() if c != question}
    header_row = first - 1 if titled else None
    return Layout(header_row, _with_answer(rows, header_row, {**columns, "question": question}))


def _with_answer(
    rows: Rows, header: int | None, columns: dict[ColumnRole, int]
) -> dict[ColumnRole, int]:
    """Without a known title, the answer goes in the titled column nobody has written in."""
    if "answer" in columns or header is None:
        return columns
    below = rows[header + 1 :]
    for index in range(columns["question"] + 1, len(rows[header])):
        titled = bool(_at(rows[header], index))
        if titled and index not in columns.values() and not any(_at(r, index) for r in below):
            return {**columns, "answer": index}
    return columns


def headings_in(
    rows: Rows,
    header: int | None,
    columns: Mapping[ColumnRole, int],
    openers: Collection[str] = (),
) -> list[str]:
    """What `read_lines` takes for a heading though it is where the questions are: it may be one."""
    asked = {x.position for x in read_lines(rows, header, columns, openers=openers)}
    every = read_lines(rows, header, columns, headings=False)
    return [x.text for x in every if x.position not in asked]


def read_lines(
    rows: Rows,
    header: int | None,
    columns: Mapping[ColumnRole, int],
    headings: bool = True,
    openers: Collection[str] = (),
) -> list[Line]:
    """Every question, under the last heading above it. Without `headings`, every line in the
    column of the questions is one. `openers`: words that start a question with no mark."""
    question = columns["question"]
    title = fold(_at(rows[header], question)) if header is not None else None
    start = 0 if header is None else header + 1
    body = [(i, rows[i]) for i in range(start, len(rows))]
    # What most questions fill in besides: a line without any of it may be a heading.
    others = [
        c
        for c in range(max((len(r) for _, r in body), default=0))
        if c != question and c not in (columns.get("answer"), columns.get("comment"))
    ]
    asked = [r for _, r in body if _at(r, question)]
    usual = [c for c in others if sum(bool(_at(r, c)) for r in asked) * 2 > len(asked)]
    # With nothing else filled in, what does not ask among many that do may be a heading.
    asking = sum(_asks(_at(r, question), openers) for r in asked) * 2 > len(asked)
    numbers = [n for _, r in body if (n := _at(r, columns.get("reference")))]
    parents = {a for a, b in pairwise(numbers) if b.startswith(f"{a.rstrip('.')}.")}
    out: list[Line] = []
    heading = section = ""
    for position, row in body:
        text = _at(row, question)
        filled = [as_text(c) for c in row if as_text(c)]
        if not text:
            if len(filled) == 1 or (0 < len(filled) <= 2 and len(filled[0]) <= 4):
                heading, section = filled[-1], ""
            continue
        if fold(text) == title:  # the titles again, on another printed page
            continue
        section = _at(row, columns.get("section")) or section  # merged, or written only once
        alone = not any(_at(row, c) for c in usual) if usual else asking
        alone = alone or _at(row, columns.get("reference")) in parents  # "1" above "1.1"
        given = _at(row, columns.get("answer")) or _at(row, columns.get("comment"))
        short = len(text.split()) <= HEADING_WORDS and not _asks(text, openers)
        if headings and alone and short and not given:
            heading, section = text, ""
            continue
        out.append(
            Line(
                position=position,
                text=text,
                section=section or heading,
                reference=_at(row, columns.get("reference")),
                answer=_at(row, columns.get("answer")),
                comment=_at(row, columns.get("comment")),
            )
        )
    return out
