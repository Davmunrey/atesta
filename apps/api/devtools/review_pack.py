"""The qualified reviewer's workbook (docs/specs/expert-review-pack.md, issue 554).

Usage:
    python -m apps.api.devtools.review_pack build <pack> --out review.xlsx [--lang es]
    python -m apps.api.devtools.review_pack read <pack> review.xlsx [--write]

`build` puts every unsigned mapping of a pack in front of a reviewer with its official text, the
control's guide and the case in `review_notes.yaml`. `read` reports the decisions of a returned
workbook; `--write` records `reviewed_by` and `reviewed_on` in mappings.yaml for approved rows.
Name, date and decisions come from the workbook only. Run `--write` only on a workbook that the
reviewer filled in (#210).
"""

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Self

import yaml
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill, Protection
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import BaseModel, ConfigDict, Field, model_validator

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
LABELS: dict[str, Any] = yaml.safe_load(
    (Path(__file__).parent / "review_pack_labels.yaml").read_text(encoding="utf-8")
)
Key = tuple[str, str]  # requirement id, control id

_DECISION, _COMMENT, _KEY, _FINGERPRINT = 13, 14, 15, 16  # columns of the mappings sheet
_INPUT = PatternFill("solid", fgColor="FFF6D6")
_HEAD = PatternFill("solid", fgColor="1F2A37")
_TOP = Alignment(wrap_text=True, vertical="top")
_LINK = Font(color="1D4ED8", underline="single")


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_id: str
    control_id: str
    covers: list[str]
    es: str = Field(min_length=1)
    en: str = Field(min_length=1)
    change_es: str | None = None
    change_en: str | None = None

    @model_validator(mode="after")
    def change_in_both_languages(self) -> Self:
        if (self.change_es is None) != (self.change_en is None):
            raise ValueError("a proposed change is written in both languages")
        return self


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    es: str = Field(min_length=1)
    en: str = Field(min_length=1)
    proposal_es: str = Field(min_length=1)
    proposal_en: str = Field(min_length=1)
    mappings: list[str]


class Notes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[Question]
    notes: list[Note]


@dataclass(frozen=True)
class ReviewPack:
    directory: Path
    metadata: dict[str, Any]
    requirements: dict[str, dict[str, Any]]
    controls: dict[str, dict[str, Any]]
    mappings: dict[Key, dict[str, Any]]
    notes: dict[Key, Note]
    questions: list[Question]

    @property
    def pending(self) -> list[Key]:
        """Unsigned mappings, measure by measure, so each official text is read once."""
        order = {name: i for i, name in enumerate(self.requirements)}
        unsigned = [key for key, m in self.mappings.items() if m["reviewed_by"] is None]
        return sorted(unsigned, key=lambda key: order[key[0]])


def _load(path: Path) -> Any:
    # The C loader builds the same safe types and reads the official text much faster.
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    return yaml.load(path.read_text(encoding="utf-8"), Loader=loader)  # noqa: S506 safe loader


def read_pack(name: str, catalog: Path = CATALOG) -> ReviewPack:
    directory = catalog / "frameworks" / name
    notes = Notes.model_validate(_load(directory / "review_notes.yaml"))
    keyed = {(n.requirement_id, n.control_id): n for n in notes.notes}
    if len(keyed) != len(notes.notes):
        raise ValueError("a mapping has two notes")
    mappings = _load(directory / "mappings.yaml")["mappings"]
    controls = {m["control_id"] for m in mappings}
    pack = ReviewPack(
        directory=directory,
        metadata=_load(directory / "pack.yaml"),
        requirements={r["id"]: r for r in _load(directory / "requirements.yaml")["requirements"]},
        controls={
            c["id"]: c
            for path in sorted((catalog / "controls").glob("[!_]*.yaml"))
            if (c := _load(path))["id"] in controls
        },
        mappings={(m["requirement_id"], m["control_id"]): m for m in mappings},
        notes=keyed,
        questions=notes.questions,
    )
    problems = note_problems(pack)
    if problems:
        raise ValueError("; ".join(problems))
    return pack


def paragraphs(requirement: dict[str, Any]) -> list[tuple[str, str]]:
    """The official text as (code, paragraph); the code is blank where the source gives none."""
    found = []
    for text in requirement["attributes"]["official_text_es"].split("\n"):
        if text.strip():
            match = re.match(r"^\W*\[([^\]]+)\]", text)
            # The source prints a few codes with stray dots or spaces, as in "[mp.s 4.1]".
            code = re.sub(r"[.\s]+", ".", match.group(1)).strip(".") if match else ""
            own = code.startswith(requirement["id"] + ".")
            found.append((code if own else "", text.strip()))
    return found


def codes(requirement: dict[str, Any]) -> list[str]:
    return [code for code, _ in paragraphs(requirement) if code]


def missing(pack: ReviewPack, key: Key) -> tuple[list[str], list[str]]:
    """Base requirement codes, and reinforcements the table requires (as "R5"), that the control
    leaves out in whole or in part."""
    requirement = pack.requirements[key[0]]
    rules = " ".join(r["rule"] for r in requirement["attributes"]["selection_rules"])
    required = set(re.findall(r"R\d+", rules))
    base: list[str] = []
    reinforcements: list[str] = []
    for code in codes(requirement):
        if code in pack.notes[key].covers:
            continue
        level = re.match(r"r\d+", code.removeprefix(key[0] + "."))
        if level is None:
            base.append(code)
        elif (name := level.group().upper()) in required and name not in reinforcements:
            reinforcements.append(name)
    return base, reinforcements


def coverage(pack: ReviewPack, key: Key) -> str:
    base = missing(pack, key)[0]
    if not pack.notes[key].covers:
        return "none"
    # A scan never settles a requirement alone (ADR-005), so an automated control stays partial.
    automated = not pack.controls[key[1]]["manual"]
    return "partial" if base or automated else "complete"


def note_problems(pack: ReviewPack) -> list[str]:
    found = [f"{r}:{c} has no note" for r, c in pack.pending if (r, c) not in pack.notes]
    for key, note in pack.notes.items():
        if key not in pack.mappings:
            found.append(f"{key[0]}:{key[1]} has a note but is not a mapping")
            continue
        for code in sorted(set(note.covers) - set(codes(pack.requirements[key[0]]))):
            found.append(f"{key[0]}:{key[1]} cites {code}, which its official text does not have")
    names = {f"{r}:{c}" for r, c in pack.mappings}
    for question in pack.questions:
        for name in sorted(set(question.mappings) - names):
            found.append(f"{question.id} names {name}, which is not a mapping")
    return found


def fingerprint(pack: ReviewPack, key: Key) -> str:
    """SHA-256 of everything the reviewer reads for a row."""
    attributes = pack.requirements[key[0]]["attributes"]
    control = pack.controls[key[1]]
    mapping = pack.mappings[key]
    seen = {
        "requirement": [
            pack.requirements[key[0]]["title_es"],
            *(attributes[k] for k in ("official_text_es", "applicability_es", "selection_basis")),
            attributes["selection_rules"],
        ],
        "control": {
            k: control[k]
            for k in ("title_es", "title_en", "description_es", "description_en", "prowler_checks")
        },
        "mapping": [*key, mapping["rationale"], mapping["source"]],
        "note": pack.notes[key].model_dump(),
    }
    body = json.dumps(seen, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


def _table(sheet: Worksheet, columns: list[str], widths: list[int]) -> None:
    sheet.append(columns)
    for index, width in enumerate(widths, start=1):
        cell = sheet.cell(1, index)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), _HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.row_dimensions[1].height = 34
    sheet.freeze_panes = "A2"


def _finish(sheet: Worksheet, widths: list[int], filtered: bool = True) -> None:
    """Wrap the rows, size them to their longest cell and lock what is not an input."""
    for row in sheet.iter_rows(min_row=2):
        lines = 1
        for cell in row[: len(widths)]:
            cell.alignment = _TOP
            text = str(cell.value or "")
            width = widths[(cell.column or 1) - 1] - 2
            lines = max(lines, sum(len(part) // width + 1 for part in text.split("\n")))
        sheet.row_dimensions[row[0].row or 1].height = min(15 * lines + 4, 409)
    if filtered:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(widths))}{sheet.max_row}"
    _lock(sheet)
    sheet.print_title_rows = "1:1"


def _lock(sheet: Worksheet) -> None:
    """Only the input cells stay editable; the print fits the page's width."""
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    protection = sheet.protection
    protection.sheet = True
    protection.autoFilter = protection.formatColumns = protection.formatRows = False


def _input(sheet: Worksheet, row: int, column: int, choices: list[str] | None = None) -> None:
    cell = sheet.cell(row, column)
    cell.fill, cell.protection = _INPUT, Protection(locked=False)
    if choices:
        rule = DataValidation(type="list", formula1=f'"{",".join(choices)}"', allow_blank=True)
        rule.showErrorMessage = True
        sheet.add_data_validation(rule)
        rule.add(cell)


def _link(sheet: Worksheet, row: int, column: int, target: str, at: int) -> None:
    cell = sheet.cell(row, column)
    cell.hyperlink = f"#'{target}'!A{at}"
    cell.font = _LINK


def build(pack: ReviewPack, lang: str = "es") -> Workbook:
    words = LABELS[lang]
    names = words["sheets"]
    book = Workbook()
    intro: Any = book.active
    intro.title = names["instructions"]
    # Reading order: what to decide first, reference material last.
    order = ("questions", "mappings", "signature", "text", "controls")
    sheets = {k: book.create_sheet(names[k]) for k in order}
    signed = [key for key, m in pack.mappings.items() if m["reviewed_by"] is not None]
    facts = {
        "name": pack.metadata["name"],
        "version": pack.metadata["version"],
        "pending": len(pack.pending),
        "signed": len(signed),
        "questions": len(pack.questions),
    }
    intro.column_dimensions["A"].width = 110
    for row, line in enumerate(words["intro"], start=1):
        cell = intro.cell(row, 1, line.format(**facts))
        cell.alignment = _TOP
        after_blank = row > 1 and not words["intro"][row - 2]
        if row == 1:
            cell.font = Font(bold=True, size=16)
        elif after_blank and len(line) < 60:
            cell.font = Font(bold=True, size=12)
        intro.row_dimensions[row].height = 24 if row == 1 else 16 * (len(line) // 105 + 1)
    _lock(intro)

    # Official text: one row per paragraph, with the controls whose note claims it.
    widths = [12, 16, 100, 44]
    text = sheets["text"]
    _table(text, words["text_columns"], widths)
    claimed: dict[str, list[str]] = defaultdict(list)
    for key in pack.pending:
        for code in pack.notes[key].covers:
            claimed[code].append(key[1])
    text_row: dict[str, int] = {}
    for name, requirement in pack.requirements.items():
        text_row[name] = text.max_row + 1
        done = [c for r, c in signed if r == name]
        text.append(
            [
                name,
                "",
                requirement["title_es"],
                words["signed_note"].format(controls=", ".join(done)) if done else "",
            ]
        )
        for cell in text[text.max_row]:
            cell.font = Font(bold=True)
        for code, paragraph in paragraphs(requirement):
            text.append([name, code, paragraph, "\n".join(claimed[code]) if code else ""])
        text.append([name, "", requirement["attributes"]["applicability_es"], ""])
    _finish(text, widths)

    widths = [32, 40, 14, 100, 60]
    guides = sheets["controls"]
    _table(guides, words["control_columns"], widths)
    control_row: dict[str, int] = {}
    kinds = {
        name: words["kinds"]["manual" if control["manual"] else "automated"]
        for name, control in pack.controls.items()
    }
    for name in dict.fromkeys(key[1] for key in pack.pending):
        control = pack.controls[name]
        control_row[name] = guides.max_row + 1
        guides.append(
            [
                name,
                control[f"title_{lang}"],
                kinds[name],
                control[f"description_{lang}"].strip(),
                "\n".join(control["prowler_checks"]),
            ]
        )
    _finish(guides, widths)

    widths = [6, 11, 28, 40, 46, 13, 14, 60, 22, 18, 34, 11, 20, 40]
    main = sheets["mappings"]
    _table(main, words["mapping_columns"], widths)
    asked: dict[str, list[str]] = defaultdict(list)
    for question in pack.questions:
        for mapping in question.mappings:
            asked[mapping].append(question.id)
    for number, key in enumerate(pack.pending, start=1):
        requirement, control, note = (
            pack.requirements[key[0]],
            pack.controls[key[1]],
            pack.notes[key],
        )
        base, reinforcements = missing(pack, key)
        rules = requirement["attributes"]["selection_rules"]
        main.append(
            [
                number,
                key[0],
                requirement["title_es"],
                "\n".join(f"{r['level']}: {r['rule']}" for r in rules),
                control[f"title_{lang}"],
                kinds[key[1]],
                words["coverage"][coverage(pack, key)],
                getattr(note, lang),
                ", ".join(base),
                ", ".join(reinforcements),
                getattr(note, f"change_{lang}") or "",
                ", ".join(asked[":".join(key)]),
                None,
                None,
                ":".join(key),
                fingerprint(pack, key),
            ]
        )
        row = main.max_row
        _link(main, row, 2, names["text"], text_row[key[0]])
        _link(main, row, 5, names["controls"], control_row[key[1]])
        _input(main, row, _DECISION, list(words["decisions"].values()))
        _input(main, row, _COMMENT)
    for column in (_KEY, _FINGERPRINT):
        main.column_dimensions[get_column_letter(column)].hidden = True
    _finish(main, widths)
    main.freeze_panes = "C2"

    widths = [10, 60, 70, 40, 22, 44]
    asking = sheets["questions"]
    _table(asking, words["question_columns"], widths)
    for question in pack.questions:
        asking.append(
            [
                question.id,
                getattr(question, lang),
                getattr(question, f"proposal_{lang}"),
                "\n".join(question.mappings),
            ]
        )
        _input(asking, asking.max_row, 5, list(words["answers"].values()))
        _input(asking, asking.max_row, 6)
    _finish(asking, widths, filtered=False)

    signature = sheets["signature"]
    signature.column_dimensions["A"].width = 52
    signature.column_dimensions["B"].width = 60
    for row, label in enumerate(words["signature"].values(), start=1):
        signature.cell(row, 1, label).font = Font(bold=True)
        signature.row_dimensions[row].height = 24
        _input(signature, row, 2)
    signature.cell(6, 1, words["declaration"]).alignment = _TOP
    signature.merge_cells("A6:B6")
    signature.row_dimensions[6].height = 50
    _lock(signature)
    return book


@dataclass(frozen=True)
class Review:
    name: str
    role: str
    qualification: str
    on: date
    decisions: dict[Key, tuple[str, str]]  # decision key, comment
    answers: dict[str, tuple[str, str]]


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    try:
        return date.fromisoformat(_text(value))
    except ValueError:
        return None


def read(pack: ReviewPack, path: Path, today: date | None = None) -> Review:
    """The reviewer's decisions, or ValueError with every reason to refuse the workbook."""
    book = load_workbook(path, data_only=True)
    lang = next((k for k, w in LABELS.items() if w["sheets"]["mappings"] in book.sheetnames), None)
    if lang is None or any(s not in book.sheetnames for s in LABELS[lang]["sheets"].values()):
        raise ValueError("not a review workbook")
    words = LABELS[lang]
    problems: list[str] = []

    signature = book[words["sheets"]["signature"]]
    fields = {f: signature.cell(r, 2).value for r, f in enumerate(words["signature"], start=1)}
    for field in ("name", "role", "qualification"):
        if not _text(fields[field]):
            problems.append(f"the signature has no {field}")
    on = _date(fields["date"])
    if on is None:
        problems.append("the signature has no valid date (YYYY-MM-DD)")
    elif on > (today or date.today()):
        problems.append("the signature date is in the future")

    choices = {label: key for key, label in words["decisions"].items()}
    decisions: dict[Key, tuple[str, str]] = {}
    seen: set[str] = set()
    for row in book[words["sheets"]["mappings"]].iter_rows(min_row=2, values_only=True):
        cells = [_text(value) for value in row] + [""] * _FINGERPRINT
        name, label, comment = cells[_KEY - 1], cells[_DECISION - 1], cells[_COMMENT - 1]
        if not any(cells):
            continue
        if name in seen:
            problems.append(f"{name or 'a row without a key'} appears twice")
        seen.add(name)
        if not label:
            continue
        requirement, _, control = name.partition(":")
        key = (requirement, control)
        if label not in choices:
            problems.append(f"{name}: unknown decision {label!r}")
        elif key not in pack.mappings:
            problems.append(f"{name}: not a mapping of this pack")
        elif pack.mappings[key]["reviewed_by"] is not None:
            problems.append(f"{name}: already signed")
        elif cells[_FINGERPRINT - 1] != fingerprint(pack, key):
            problems.append(f"{name}: its content changed after the workbook was built")
        elif choices[label] != "approve" and not comment:
            problems.append(f"{name}: {label!r} needs a comment")
        else:
            decisions[key] = (choices[label], comment)

    answered = {label: key for key, label in words["answers"].items()}
    answers: dict[str, tuple[str, str]] = {}
    for row in book[words["sheets"]["questions"]].iter_rows(min_row=2, values_only=True):
        cells = [_text(value) for value in row] + [""] * 6
        if cells[4] and cells[4] not in answered:
            problems.append(f"{cells[0]}: unknown answer {cells[4]!r}")
        elif cells[4] or cells[5]:
            answers[cells[0]] = (answered.get(cells[4], "other"), cells[5])
    if problems or on is None:
        raise ValueError("\n".join(problems))
    return Review(
        name=_text(fields["name"]),
        role=_text(fields["role"]),
        qualification=_text(fields["qualification"]),
        on=on,
        decisions=decisions,
        answers=answers,
    )


def write(pack: ReviewPack, review: Review) -> list[Key]:
    """Sign the approved rows in mappings.yaml, leaving every other line as it was."""
    path = pack.directory / "mappings.yaml"
    approved = {key for key, (decision, _) in review.decisions.items() if decision == "approve"}
    signed: list[Key] = []
    lines: list[str] = []
    requirement = control = ""
    name = json.dumps(review.name, ensure_ascii=False)  # a JSON string is a safe YAML scalar
    for line in path.read_text(encoding="utf-8").split("\n"):
        if match := re.match(r"- requirement_id: (\S+)$", line):
            requirement, control = match.group(1), ""
        elif match := re.match(r"  control_id: (\S+)$", line):
            control = match.group(1)
        if line == "  reviewed_by: null" and (requirement, control) in approved:
            lines += [f"  reviewed_by: {name}", f"  reviewed_on: {review.on.isoformat()}"]
            signed.append((requirement, control))
        else:
            lines.append(line)
    if set(signed) != approved or len(signed) != len(approved):
        raise ValueError("mappings.yaml is not laid out as expected; nothing was written")
    path.write_text("\n".join(lines), encoding="utf-8")
    return signed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    building = commands.add_parser("build")
    building.add_argument("pack")
    building.add_argument("--out", type=Path, required=True)
    building.add_argument("--lang", choices=sorted(LABELS), default="es")
    reading = commands.add_parser("read")
    reading.add_argument("pack")
    reading.add_argument("workbook", type=Path)
    reading.add_argument("--write", action="store_true", help="sign the approved mappings")
    args = parser.parse_args(argv)
    try:
        pack = read_pack(args.pack)
        if args.command == "build":
            build(pack, args.lang).save(args.out)
            levels = [coverage(pack, key) for key in pack.pending]
            counts = ", ".join(f"{levels.count(k)} {k}" for k in ("complete", "partial", "none"))
            print(f"{args.out}: {len(levels)} mappings to review ({counts})")
            return 0
        review = read(pack, args.workbook)
        signed = write(pack, review) if args.write else []
    except (OSError, ValueError) as refused:
        print(refused, file=sys.stderr)
        return 1
    print(f"workbook SHA-256 {hashlib.sha256(args.workbook.read_bytes()).hexdigest()}")
    print(f"{review.name}, {review.role} ({review.qualification}), {review.on.isoformat()}")
    for (requirement, control), (decision, comment) in review.decisions.items():
        print(f"{decision}: {requirement} <- {control}{' | ' + comment if comment else ''}")
    for question, (answer, comment) in review.answers.items():
        print(f"{question}: {answer}{' | ' + comment if comment else ''}")
    undecided = len(pack.pending) - len(review.decisions)
    print(f"{len(review.decisions)} decided, {undecided} undecided, {len(signed)} signed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
