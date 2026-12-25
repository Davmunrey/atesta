"""A client's own spreadsheet (client-questionnaires spec): the questions in it, and the answers
written back in the same file.

The file is untrusted (rule 5) and is never kept, logged or copied into audit metadata: Atesta
keeps its name, its hash and in which columns the answers go. Nothing in it is an instruction.
"""

import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cache
from itertools import zip_longest
from typing import cast, get_args

from atesta_core.client_questions import ClientValue
from atesta_core.questionnaire_sheet import (
    ColumnRole,
    Layout,
    Line,
    find_layout,
    headings_in,
    read_lines,
)
from atesta_core.spreadsheet import as_text, fold
from atesta_core.workbook import Admitted, WorkbookError, lists, merges, put
from fastapi import HTTPException
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from atesta_api.modules.compliance.client_topics import vocabulary
from atesta_api.platform.i18n import LOCALES, Locale, message
from atesta_api.platform.spreadsheet import ERRORS, MAX_COLUMNS, NO_RESULT, Row, Sheet, read_file

MAX_QUESTIONS = 1000
MAX_QUESTION = 4000
MAX_LABEL = 300  # a section or the client's own number: a longer one is cut, it is only a label
MAX_CELL = 32767  # characters Excel keeps in a cell
SHOWN_HEADING = 60
SHOWN = 5
REPEATED = 3  # times, and in most questions: a template's own text and nobody's answer

VALUES: tuple[ClientValue, ...] = get_args(ClientValue.__value__)
ROLES: tuple[ColumnRole, ...] = get_args(ColumnRole.__value__)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_DASH = "-–—"  # noqa: RUF001 - the dashes people type
_DASHES = re.compile(rf"[\s{re.escape(_DASH)}_.…]*")  # "nothing here"
_STOP = rf",;:(\n{re.escape(_DASH)}"
# "N.A." is one word, and the dot of "No. of staff" does not end one.
_FIRST_WORD = re.compile(
    rf"\s*((?:[^\W\d_]\.){{2,}}|[^.{_STOP}]+(?=[{_STOP}]|\.(?!\s*[\da-zà-ÿ]|\S)))"
)


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# --- words ---------------------------------------------------------------------------------


@cache
def _roles() -> Mapping[ColumnRole, tuple[str, ...]]:
    """The names of each column, the most telling first whatever its language."""

    def names(role: ColumnRole) -> tuple[str, ...]:
        keys = f"import.client_question.{role}", f"import.client_question.{role}_names"
        listed = ([message(lang, keys[0]), *message(lang, keys[1]).split("|")] for lang in LOCALES)
        return tuple(n for alike in zip_longest(*listed) for n in alike if n)

    return {role: names(role) for role in ROLES}


def _openers() -> tuple[str, ...]:
    held = vocabulary()
    return (*held.openers, *held.orders)


@cache
def _values() -> Mapping[str, ClientValue]:
    out: dict[str, ClientValue] = {}
    for value in VALUES:
        for locale in LOCALES:
            names = message(locale, f"import.client_answer.{value}_names").split("|")
            for name in (message(locale, f"client_answers.{value}"), *names):
                out.setdefault(fold(name), value)
    return out


def value_in(text: str) -> ClientValue | None:
    """What a whole cell says: "Sí", "N/A", "Partially"."""
    return _values().get(fold(text))


def label(value: ClientValue, lang: Locale) -> str:
    return message(lang, f"client_answers.{value}")


@cache
def _prompts() -> frozenset[str]:
    names = (message(locale, "import.client_answer.prompt_names") for locale in LOCALES)
    return frozenset(fold(name) for listed in names for name in listed.split("|"))


def _without_prompts(lines: list[Line]) -> list[Line]:
    """What the client's template has in the cells to answer, "Select one", answers nothing."""

    def template(texts: list[str]) -> set[str]:
        times = Counter(fold(t) for t in texts if fold(t) and not value_in(t))
        return {t for t, n in times.items() if n >= REPEATED and n * 2 > len(lines)}

    def said(text: str, unsaid: set[str]) -> str:
        nothing = _DASHES.fullmatch(text) or fold(text) in _prompts() or fold(text) in unsaid
        return "" if nothing else text

    answers, comments = (
        template(texts) for texts in ([x.answer for x in lines], [x.comment for x in lines])
    )
    return [
        replace(ln, answer=said(ln.answer, answers), comment=said(ln.comment, comments))
        for ln in lines
    ]


def _given(line: Line) -> tuple[ClientValue | None, str]:
    """The answer the file already had. "Sí, con copias diarias" is a value and a text."""
    value = value_in(line.answer)
    if value:
        return value, line.comment
    first = _FIRST_WORD.match(line.answer)
    value = value_in(first[1]) if first else None
    said = line.answer
    if first and value:
        said = said[first.end() :].strip(f" .,;:(){_DASH}\n")
        said = said[:1].upper() + said[1:]
    return value, "\n".join(t for t in (said, line.comment) if t)


# --- reading -------------------------------------------------------------------------------


class SheetChoice(BaseModel):
    """How to read one sheet, as a person left it."""

    name: str = Field(max_length=200)
    header_row: int | None = Field(default=None, ge=1)  # as the sheet numbers it
    columns: dict[ColumnRole, int]
    headings: bool = True  # False: a line that looks like a heading is a question too


class Heading(BaseModel):
    index: int
    label: str


class ShownQuestion(BaseModel):
    reference: str
    section: str
    text: str
    answer: str


class ReadSheet(BaseModel):
    name: str
    recognised: bool
    header_row: int | None
    columns: dict[ColumnRole, int]
    ticks: bool  # each possible answer has its own column: Atesta does not tick them
    titles: list[Heading]  # the columns a person can choose from
    headings: bool  # whether lines that look like a heading are read as one
    sections: list[str]  # those lines: a person says if they are questions
    questions: int
    answered: int  # those the file already answers
    shown: list[ShownQuestion]


@dataclass(frozen=True, slots=True)
class Asked:
    """A question to record."""

    text: str
    section: str = ""
    reference: str = ""
    sheet: str | None = None
    row: int | None = None
    given_value: ClientValue | None = None
    given_text: str = ""


def sheets_of(filename: str, data: bytes) -> list[Sheet]:
    found = [s for s in read_file(filename, data) if s.rows]
    if not found:
        raise _error(422, "import.file_empty")
    return found


def _tidy(text: str) -> str:
    return _CONTROL.sub(" ", text.replace("\r\n", "\n")).strip()


def _cells(rows: Iterable[Row]) -> list[list[str]]:
    """Every cell as text. A formula nobody calculated, or one that failed, says nothing."""
    out = []
    for row in rows:
        texts = [_tidy(as_text(c)) for c in row.cells]
        out.append(["" if t in ERRORS or t == NO_RESULT else t for t in texts])
    return out


def _layout(sheet: Sheet) -> Layout | None:
    return find_layout(_cells(sheet.rows), _roles(), _values())


def recognise(sheet: Sheet) -> SheetChoice | None:
    layout = _layout(sheet)
    if layout is None:
        return None
    header = None if layout.header is None else sheet.rows[layout.header].number
    return SheetChoice.model_construct(
        name=sheet.name, header_row=header, columns=dict(layout.columns)
    )


def _place(sheet: Sheet, choice: SheetChoice) -> tuple[list[list[str]], int | None]:
    """The sheet's cells and where its titles are. Two roles in one column are refused: the
    answers would be written over the questions."""
    used = list(choice.columns.values())
    if (
        "question" not in choice.columns
        or not all(0 <= c < MAX_COLUMNS for c in used)
        or len(set(used)) < len(used)
    ):
        raise _error(422, "import.options_invalid")
    header = None
    if choice.header_row is not None:
        numbers = [r.number for r in sheet.rows]
        if choice.header_row not in numbers:
            raise _error(422, "import.options_invalid")
        header = numbers.index(choice.header_row)
    return _cells(sheet.rows), header


def _lines(sheet: Sheet, choice: SheetChoice) -> list[Line]:
    cells, header = _place(sheet, choice)
    return _without_prompts(read_lines(cells, header, choice.columns, choice.headings, _openers()))


def _sections(sheet: Sheet, choice: SheetChoice) -> list[str]:
    cells, header = _place(sheet, choice)
    return [h[:MAX_LABEL] for h in headings_in(cells, header, choice.columns, _openers())]


def _titles(sheet: Sheet, header_row: int | None) -> list[Heading]:
    cells = _cells(sheet.rows)
    titles = next((c for r, c in zip(sheet.rows, cells, strict=True) if r.number == header_row), [])
    width = max(map(len, cells))
    return [
        Heading(
            index=i,
            label=" · ".join(
                part
                for part in (
                    get_column_letter(i + 1),
                    titles[i][:SHOWN_HEADING] if i < len(titles) else "",
                )
                if part
            ),
        )
        for i in range(width)
        if any(i < len(row) and row[i] for row in cells)
    ]


def preview(sheets: Iterable[Sheet], chosen: Iterable[SheetChoice] | None) -> list[ReadSheet]:
    """What would be read. With no choice, as Atesta recognises each sheet."""
    by_name = None if chosen is None else {c.name: c for c in chosen}
    out = []
    for sheet in sheets:
        found = recognise(sheet)
        choice = found if by_name is None else by_name.get(sheet.name, found)
        lines = _lines(sheet, choice) if choice else []
        header = choice.header_row if choice else None
        out.append(
            ReadSheet(
                name=sheet.name,
                recognised=found is not None,
                header_row=header,
                columns=choice.columns if choice else {},
                ticks=bool((layout := _layout(sheet)) and layout.ticks),
                titles=_titles(sheet, header),
                headings=choice.headings if choice else True,
                sections=_sections(sheet, choice) if choice else [],
                questions=len(lines),
                answered=sum(bool(ln.answer or ln.comment) for ln in lines),
                shown=[
                    ShownQuestion(
                        reference=ln.reference[:MAX_LABEL],
                        section=ln.section[:MAX_LABEL],
                        text=ln.text[:MAX_LABEL],
                        answer=ln.answer[:MAX_LABEL],
                    )
                    for ln in lines[:SHOWN]
                ],
            )
        )
    return out


def limited(asked: list[Asked]) -> list[Asked]:
    if not asked:
        raise _error(422, "compliance.client_questionnaire_no_questions")
    if len(asked) > MAX_QUESTIONS:
        raise _error(422, "compliance.client_questionnaire_too_many")
    if any(len(q.text) > MAX_QUESTION for q in asked):
        raise _error(422, "compliance.client_questionnaire_question_too_long")
    return asked


def questions_in(sheets: Iterable[Sheet], chosen: Iterable[SheetChoice]) -> list[Asked]:
    by_name = {s.name: s for s in sheets}
    out: list[Asked] = []
    for choice in {c.name: c for c in chosen}.values():
        sheet = by_name.get(choice.name)
        if sheet is None:
            raise _error(422, "import.options_invalid")
        if sheet.truncated:
            raise _error(422, "compliance.client_questionnaire_too_many")
        for line in _lines(sheet, choice):
            value, text = _given(line)
            out.append(
                Asked(
                    text=line.text,
                    section=line.section[:MAX_LABEL],
                    reference=line.reference[:MAX_LABEL],
                    sheet=sheet.name,
                    row=sheet.rows[line.position].number,
                    given_value=value,
                    given_text=text[:MAX_QUESTION],
                )
            )
    return limited(out)


def file_facts(filename: str, data: bytes, chosen: Iterable[SheetChoice]) -> dict[str, object]:
    """What is kept of the file. Only a workbook can be filled in."""

    def letters(choice: SheetChoice, role: ColumnRole) -> str | None:
        return get_column_letter(choice.columns[role] + 1) if role in choice.columns else None

    return {
        "name": _tidy(filename)[:MAX_LABEL],
        "sha256": hashlib.sha256(data).hexdigest(),
        "sheets": {
            c.name: {"answer": letters(c, "answer"), "comment": letters(c, "comment")}
            for c in chosen
        }
        if data.startswith(b"PK")
        else {},
    }


def can_fill(facts: Mapping[str, object] | None) -> bool:
    sheets = cast(dict[str, dict[str, str | None]], (facts or {}).get("sheets") or {})
    return any(any(columns.values()) for columns in sheets.values())


# --- writing back --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ToWrite:
    sheet: str
    row: int
    value: ClientValue | None
    text: str


WRITTEN: tuple[ColumnRole, ...] = ("answer", "comment")


def fill(
    data: bytes, facts: Mapping[str, object], answers: Iterable[ToWrite], lang: Locale
) -> tuple[bytes, int]:
    """The client's file with the answers in their cells, and how many did not fit whole: the
    cell only admits the words of its list, or it is merged with the one of another question."""
    if hashlib.sha256(data).hexdigest() != facts["sha256"]:
        raise _error(422, "compliance.client_questionnaire_other_file")
    sheets = cast(dict[str, dict[str, str | None]], facts["sheets"])
    try:
        admitted = {name.strip(): found for name, found in lists(data).items()}
        merged = {name.strip(): found for name, found in merges(data).items()}
        cells: dict[str, dict[tuple[str, int], str | None]] = {}
        short = 0
        for item in answers:
            placed = sheets.get(item.sheet, dict.fromkeys(WRITTEN))
            hides = merged[item.sheet.strip()].hides if item.sheet.strip() in merged else None
            columns = {
                role: None if letters and hides and hides(letters, item.row) else letters
                for role, letters in placed.items()
            }
            hidden = bool(item.value or item.text) and columns["answer"] != placed["answer"]
            words = _words(admitted.get(item.sheet.strip(), []), columns["answer"], item.row)
            answer, comment, whole = _placed(item, columns, words, lang)
            short += hidden or not whole  # hidden: the cell shows the answer of another question
            for letters, text in ((columns["answer"], answer), (columns["comment"], comment)):
                if letters:  # empty too: what the file had is not this answer
                    cells.setdefault(item.sheet, {})[letters, item.row] = text[:MAX_CELL] or None
        return put(data, cells) if cells else data, short
    except WorkbookError as refused:
        if str(refused) == "formula":
            raise _error(422, "compliance.client_questionnaire_file_formula") from None
        raise _error(422, "compliance.client_questionnaire_file_unreadable") from None


def _words(found: Iterable[Admitted], letters: str | None, row: int) -> tuple[str, ...] | None:
    return next((tuple(a.words) for a in found if letters and a.covers(letters, row)), None)


def _placed(
    item: ToWrite,
    columns: Mapping[str, str | None],
    words: tuple[str, ...] | None,
    lang: Locale,
) -> tuple[str, str, bool]:
    """What goes in the answer's cell and in the comment's, and whether everything did."""
    said = label(item.value, lang) if item.value else ""
    both = ". ".join(t for t in (said, item.text) if t)
    if columns["answer"] is None:
        return "", both, not both or columns["comment"] is not None
    if words is None:
        if columns["comment"] and said:
            return said, item.text, True
        return both, "", True
    word = next((w for w in words if item.value and value_in(w) == item.value), "")
    rest = item.text if word or not said else both
    return word, rest, bool(word or not said) and (not rest or columns["comment"] is not None)
