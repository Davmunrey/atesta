"""The qualified reviewer's workbook (expert-review-pack spec, issue 554): every unsigned mapping
has a checkable case, and only a signed, unaltered workbook can sign the rows it approves."""

import importlib
import shutil
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # apps/api, as test_ens_boe does
review_pack: Any = importlib.import_module("devtools.review_pack")

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
PACKS = sorted(p.parent.name for p in CATALOG.glob("frameworks/*/review_notes.yaml"))
ENS = "ens_rd311_2022"
REVIEWER = 'Reviewer: "Example" #1'  # a name that YAML would misread if it were not quoted
TODAY = date(2027, 1, 15)


@pytest.mark.parametrize("name", PACKS)
def test_every_unsigned_mapping_has_a_note_that_matches_the_official_text(name: str) -> None:
    pack = review_pack.read_pack(name)  # raises on a missing note, unknown code or question
    assert pack.pending
    assert {q.id for q in pack.questions} == {f"Q{i + 1}" for i in range(len(pack.questions))}
    for note in pack.notes.values():
        assert len(set(note.covers)) == len(note.covers)


def test_notes_are_not_a_signature() -> None:
    fields = set(review_pack.Note.model_fields)
    assert not {f for f in fields if "review" in f or "sign" in f}


def test_the_codes_the_boe_prints_with_stray_dots_and_spaces_are_read() -> None:
    requirements = review_pack.read_pack(ENS).requirements
    assert review_pack.codes(requirements["mp.s.4"]) == [
        "mp.s.4.1",
        "mp.s.4.2",
        "mp.s.4.r1.1",
        "mp.s.4.r1.2",
        "mp.s.4.r2.1",
    ]
    assert "org.3.4" in review_pack.codes(requirements["org.3"])
    assert "mp.info.4.r1.1" in review_pack.codes(requirements["mp.info.4"])
    assert "op.exp.1.1" in review_pack.codes(requirements["op.exp.1"])
    assert all(review_pack.codes(r) for r in requirements.values())


def test_what_is_missing_is_computed_from_the_text_and_the_table() -> None:
    pack = review_pack.read_pack(ENS)
    key = ("op.exp.8", "ctl.activity_logging_review")
    assert review_pack.missing(pack, key) == ([], ["R5"])
    assert review_pack.coverage(pack, key) == "complete"
    # R2 to R4 of op.exp.1 are in the text, but the table requires them at no level.
    assert review_pack.missing(pack, ("op.exp.1", "ctl.asset_inventory")) == ([], [])
    assert review_pack.coverage(pack, ("op.acc.5", "ctl.password_and_recovery")) == "none"
    # Its notes claim all the base text has, but a scan alone never completes a measure.
    assert review_pack.missing(pack, ("op.mon.1", "ctl.workspace_security_alerts"))[0] == []
    assert review_pack.coverage(pack, ("op.mon.1", "ctl.workspace_security_alerts")) == "partial"


def _copy(tmp_path: Path) -> Path:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG / "frameworks" / ENS, catalog / "frameworks" / ENS)
    shutil.copytree(CATALOG / "controls", catalog / "controls")
    return catalog


def _edit(catalog: Path, file: str, change: Callable[[Any], None]) -> None:
    path = catalog / "frameworks" / ENS / file
    content = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(content)
    path.write_text(yaml.safe_dump(content, allow_unicode=True), encoding="utf-8")


def _workbook(catalog: Path, lang: str = "es") -> Any:
    return review_pack.build(review_pack.read_pack(ENS, catalog), lang)


def _fill(book: Any, lang: str = "es", **changes: Any) -> None:
    signature = book[review_pack.LABELS[lang]["sheets"]["signature"]]
    fields = {"name": REVIEWER, "role": "R", "qualification": "Q", "date": "2027-01-14"} | changes
    for row, value in enumerate(fields.values(), start=1):
        signature.cell(row, 2, value)


def _decide(book: Any, row: int, decision: str, comment: str = "", lang: str = "es") -> str:
    sheet = book[review_pack.LABELS[lang]["sheets"]["mappings"]]
    sheet.cell(row, 13, review_pack.LABELS[lang]["decisions"].get(decision, decision))
    sheet.cell(row, 14, comment)
    return str(sheet.cell(row, 15).value)


@pytest.mark.parametrize("lang", ["es", "en"])
def test_a_signed_workbook_signs_only_what_it_approves(tmp_path: Path, lang: str) -> None:
    catalog = _copy(tmp_path)
    before = (catalog / "frameworks" / ENS / "mappings.yaml").read_text(encoding="utf-8")
    book = _workbook(catalog, lang)
    _fill(book, lang)
    approved = {_decide(book, 2, "approve", lang=lang), _decide(book, 9, "approve", lang=lang)}
    _decide(book, 3, "change", "Reword it", lang)
    _decide(book, 4, "reject", "Not related", lang)
    book.save(tmp_path / "review.xlsx")

    pack = review_pack.read_pack(ENS, catalog)
    review = review_pack.read(pack, tmp_path / "review.xlsx", TODAY)
    assert len(review.decisions) == 4
    review_pack.write(pack, review)

    after = review_pack.read_pack(ENS, catalog)
    new = {k: m for k, m in after.mappings.items() if m != pack.mappings[k]}
    assert {":".join(k) for k in new} == approved
    assert {(m["reviewed_by"], m["reviewed_on"]) for m in new.values()} == {
        (REVIEWER, date(2027, 1, 14))
    }
    text = (catalog / "frameworks" / ENS / "mappings.yaml").read_text(encoding="utf-8")
    assert len(text.split("\n")) == len(before.split("\n")) + len(approved)
    with pytest.raises(ValueError, match="already signed"):
        review_pack.read(after, tmp_path / "review.xlsx", TODAY)


def test_a_fresh_workbook_holds_no_decision_and_no_signature(tmp_path: Path) -> None:
    pack = review_pack.read_pack(ENS)
    book = review_pack.build(pack)
    names = review_pack.LABELS["es"]["sheets"]
    rows = list(book[names["mappings"]].iter_rows(min_row=2, values_only=True))
    assert len(rows) == len(pack.pending)
    assert {(r[12], r[13]) for r in rows} == {(None, None)}
    assert [book[names["signature"]].cell(r, 2).value for r in range(1, 5)] == [None] * 4
    book.save(tmp_path / "fresh.xlsx")
    with pytest.raises(ValueError, match="no name"):
        review_pack.read(pack, tmp_path / "fresh.xlsx", TODAY)


def _refused(tmp_path: Path, book: Any, catalog: Path) -> str:
    book.save(tmp_path / "review.xlsx")
    with pytest.raises(ValueError) as refused:
        review_pack.read(review_pack.read_pack(ENS, catalog), tmp_path / "review.xlsx", TODAY)
    return str(refused.value)


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("name", "  ", "no name"),
        ("role", None, "no role"),
        ("qualification", None, "no qualification"),
        ("date", None, "no valid date"),
        ("date", "14/01/2027", "no valid date"),
        ("date", "2027-01-16", "in the future"),
    ],
)
def test_an_incomplete_signature_is_refused(
    tmp_path: Path, field: str, value: Any, reason: str
) -> None:
    book = _workbook(CATALOG)
    _fill(book, **{field: value})
    _decide(book, 2, "approve")
    assert reason in _refused(tmp_path, book, CATALOG)


@pytest.mark.parametrize(
    ("decision", "reason"),
    [("change", "needs a comment"), ("reject", "needs a comment"), ("maybe", "unknown decision")],
)
def test_an_unusable_decision_is_refused(tmp_path: Path, decision: str, reason: str) -> None:
    book = _workbook(CATALOG)
    _fill(book)
    _decide(book, 2, decision)
    assert reason in _refused(tmp_path, book, CATALOG)


def test_a_repeated_or_unknown_row_is_refused(tmp_path: Path) -> None:
    book = _workbook(CATALOG)
    _fill(book)
    sheet = book[review_pack.LABELS["es"]["sheets"]["mappings"]]
    sheet.cell(3, 15, sheet.cell(2, 15).value)
    _decide(book, 4, "approve")
    sheet.cell(4, 15, "org.1:ctl.unknown")
    reasons = _refused(tmp_path, book, CATALOG)
    assert "appears twice" in reasons
    assert "not a mapping" in reasons


@pytest.mark.parametrize("part", ["official text", "rationale", "note"])
def test_a_row_whose_content_changed_after_the_build_is_refused(tmp_path: Path, part: str) -> None:
    catalog = _copy(tmp_path)
    book = _workbook(catalog)
    _fill(book)
    requirement = _decide(book, 2, "approve").split(":")[0]

    def text(content: Any) -> None:
        first = next(r for r in content["requirements"] if r["id"] == requirement)
        first["attributes"]["official_text_es"] += " más"

    def rationale(content: Any) -> None:
        for mapping in content["mappings"]:
            mapping["rationale"] += " More."

    def note(content: Any) -> None:
        for each in content["notes"]:
            each["es"] += " Más."

    changes = {
        "official text": ("requirements.yaml", text),
        "rationale": ("mappings.yaml", rationale),
        "note": ("review_notes.yaml", note),
    }
    _edit(catalog, *changes[part])
    assert "changed after" in _refused(tmp_path, book, catalog)


def test_a_missing_note_and_an_unknown_code_are_refused(tmp_path: Path) -> None:
    catalog = _copy(tmp_path)

    def break_notes(content: Any) -> None:
        del content["notes"][0]
        content["notes"][0]["covers"] = ["org.2.99"]

    _edit(catalog, "review_notes.yaml", break_notes)
    with pytest.raises(ValueError) as refused:
        review_pack.read_pack(ENS, catalog)
    assert "has no note" in str(refused.value)
    assert "org.2.99" in str(refused.value)


def test_both_languages_have_the_same_words() -> None:
    def shape(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: shape(v) for k, v in value.items()}
        return len(value) if isinstance(value, list) else str

    assert shape(review_pack.LABELS["es"]) == shape(review_pack.LABELS["en"])
