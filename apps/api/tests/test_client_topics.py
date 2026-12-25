"""What clients ask about (client-questionnaires spec): the catalog file, a sheet's words."""

import io
import time
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from atesta_api.modules.compliance.client_files import (
    SheetChoice,
    ToWrite,
    file_facts,
    fill,
    preview,
    questions_in,
    recognise,
    value_in,
)
from atesta_api.modules.compliance.client_questionnaires import AnsweredBefore, _Earlier, _Similar
from atesta_api.modules.compliance.client_records import CitedMeasure, _assessed_somewhere, _oldest
from atesta_api.modules.compliance.client_topics import client_topics, core_topics, vocabulary
from atesta_api.modules.compliance.models import ClientQuestion
from atesta_api.platform.content import catalog_dir
from atesta_api.platform.spreadsheet import Row, Sheet, read_file
from atesta_core.client_questions import Records, propose, read_question
from atesta_core.workbook import lists
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

SAMPLE = Path(__file__).with_name("client_questions_sample.tsv")
IMPLEMENTED = Records(states=("implemented",), has_policy=True)


def sample() -> list[tuple[str, str, str]]:
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    rows = [line.split("\t") for line in lines if line and not line.startswith("#")]
    return [(topic, may, question) for topic, may, question in rows]


def test_every_topic_names_controls_that_exist() -> None:
    known = {
        yaml.safe_load(path.read_text(encoding="utf-8"))["id"]
        for path in (catalog_dir() / "controls").glob("*.yaml")
    }
    for topic in client_topics().values():
        assert set(topic.controls) <= known, topic.id


@pytest.mark.parametrize(("topic", "may", "question"), sample())
def test_a_question_never_gets_a_yes_its_records_do_not_settle(
    topic: str, may: str, question: str
) -> None:
    """With everything implemented, "yes" is proposed only where the sample says it may be. The
    questions are invented, and the rules were corrected with them: this guards against going
    back, it does not measure how well real questionnaires are read."""
    reading = read_question(question, core_topics(), vocabulary())
    assert (topic in reading.topics) if topic != "-" else not reading.topics
    assert propose(reading, IMPLEMENTED).value == ("yes" if may == "yes" else None)


def test_a_measure_belongs_to_a_topic_by_the_words_of_its_title() -> None:
    backups = client_topics()["backups"]
    assert backups.has("Copias de seguridad", None)
    assert not backups.has("Plan de continuidad", "Continuity plan")


@pytest.mark.parametrize(
    ("cell", "value"),
    [
        ("SÍ", "yes"),
        ("y", "yes"),
        ("Parcialmente", "partly"),
        ("no", "no"),
        ("N/A", "not_applicable"),
        ("No aplica", "not_applicable"),
        ("Sí, a diario", None),
        ("", None),
    ],
)
def test_the_words_of_a_cell(cell: str, value: str | None) -> None:
    assert value_in(cell) == value


def test_filling_needs_the_same_file() -> None:
    with pytest.raises(Exception, match="422"):
        fill(b"PK other", {"sha256": "0" * 64, "sheets": {}}, [], "es")


def _measure(framework: str, code: str, implementation: str | None) -> CitedMeasure:
    return CitedMeasure(
        framework_key=framework,
        framework_name=framework,
        code=code,
        title_es=None,
        title_en=None,
        implementation=implementation,  # type: ignore[arg-type]
        against=[],
        doubts=[],
    )


def test_a_framework_nobody_has_started_does_not_silence_the_others() -> None:
    done, half, blank = (
        _measure("alpha", "a.1", "implemented"),
        _measure("alpha", "a.2", None),
        _measure("beta", "b.1", None),
    )
    assert _assessed_somewhere([done, blank]) == [done]
    # What is missing where somebody did start still counts, and so does knowing nothing at all.
    assert _assessed_somewhere([done, half, blank]) == [done, half]
    assert _assessed_somewhere([blank]) == [blank]


def _filled(rows: list[list[str | None]], *answers: ToWrite, **changes: Any) -> tuple[Any, int]:
    """The answers written in a workbook, as the person's spreadsheet program reads them."""
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Q"
    for row in rows:
        sheet.append(row)
    if words := changes.get("words"):
        listed = book.create_sheet("L")
        for word in words:
            listed.append([word])
        rule = DataValidation(type="list", formula1=changes.get("source", "L!$A:$A"))
        rule.add("B2:B9")
        sheet.add_data_validation(rule)
    for area in changes.get("merged", ()):
        sheet.merge_cells(area)
    out = io.BytesIO()
    book.save(out)
    found = read_file("q.xlsx", out.getvalue())
    choice = changes.get("choice") or recognise(found[0])
    facts = file_facts("q.xlsx", out.getvalue(), [choice])
    data, short = fill(out.getvalue(), facts, answers, "en")
    return load_workbook(io.BytesIO(data))["Q"], short


TITLES: list[str | None] = ["Question", "Answer", "Comments"]
ASKED = "Do you back up?"


def test_an_answer_replaces_all_the_file_had_for_its_question() -> None:
    rows = [TITLES, [ASKED, "Yes", "We copy daily"], ["Do you test it?", "Yes", "Kept"]]
    sheet, short = _filled(rows, ToWrite("Q", 2, "no", ""))
    assert [c.value for c in sheet[2]] == [ASKED, "No", None]
    assert [c.value for c in sheet[3]] == ["Do you test it?", "Yes", "Kept"]
    assert short == 0


def test_a_word_the_list_does_not_have_leaves_the_cell_empty_and_is_counted() -> None:
    rows = [TITLES, [ASKED, "Yes", None]]
    answer = ToWrite("Q", 2, "not_applicable", "")
    sheet, short = _filled(rows, answer, words=["Compliant", "Not compliant"])
    assert ([c.value for c in sheet[2]], short) == ([ASKED, None, "Not applicable"], 1)
    sheet, short = _filled(rows, ToWrite("Q", 2, "yes", ""), words=["Compliant", "Not compliant"])
    assert ([c.value for c in sheet[2]], short) == ([ASKED, "Compliant", None], 0)


def test_a_list_nobody_can_read_is_not_answered_with_another_word() -> None:
    rows = [TITLES, [ASKED, None, None]]
    sheet, short = _filled(
        rows, ToWrite("Q", 2, "yes", "Daily"), words=["X"], source='INDIRECT("L!A1")'
    )
    assert ([c.value for c in sheet[2]], short) == ([ASKED, None, "Yes. Daily"], 1)


def test_an_answer_under_a_merged_cell_is_counted_and_not_lost() -> None:
    rows = [TITLES, [ASKED, None, None], ["Do you test it?", None, None]]
    answers = (ToWrite("Q", 2, "yes", ""), ToWrite("Q", 3, "no", "Not yet"))
    sheet, short = _filled(rows, *answers, merged=["B2:B3"])
    assert (sheet["B2"].value, sheet["C3"].value, short) == ("Yes", "No. Not yet", 1)
    sheet, short = _filled(rows, *answers, merged=["B2:B3", "C2:C3"])
    assert (sheet["B2"].value, sheet["C2"].value, short) == ("Yes", None, 1)


def test_a_column_for_each_answer_is_never_written_in() -> None:
    rows: list[list[str | None]] = [["Question", "Yes", "No", "N/A", "Comments"], [ASKED]]
    sheet, _ = _filled(rows, ToWrite("Q", 2, "no", ""))
    assert [c.value for c in sheet[2]] == [ASKED, None, None, None, "No"]


def _sheet(*rows: list[str | None]) -> Sheet:
    return Sheet("Q", [Row(i + 1, tuple(r)) for i, r in enumerate(rows)])


def test_a_templates_own_text_is_no_answer() -> None:
    odd = "Vendor to fill in"
    rows = [[f"Question {i}?", odd, "Select one"] for i in range(4)]
    sheet = _sheet(TITLES, *rows, ["Last one?", "Yes", "Daily"])
    choice = recognise(sheet)
    assert choice is not None
    asked = questions_in([sheet], [choice])
    assert [(a.given_value, a.given_text) for a in asked] == [(None, "")] * 4 + [("yes", "Daily")]
    assert preview([sheet], None)[0].answered == 1


def test_two_roles_never_share_a_column() -> None:
    sheet = _sheet(TITLES, [ASKED, None, None])
    choice = SheetChoice(name="Q", header_row=1, columns={"question": 0, "answer": 0})
    with pytest.raises(Exception, match="422"):
        questions_in([sheet], [choice])


def test_what_is_taken_for_a_heading_is_said_and_can_be_a_question() -> None:
    sheet = _sheet(["ID", "Question"], ["1", "Backups"], [None, "MFA is enforced"], ["2", "Logs"])
    seen = preview([sheet], None)[0]
    assert (seen.questions, seen.sections) == (2, ["MFA is enforced"])
    choice = SheetChoice(name="Q", header_row=1, columns=seen.columns, headings=False)
    assert len(questions_in([sheet], [choice])) == 3


def test_a_file_full_of_lists_is_read_in_one_pass() -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    listed = book.create_sheet("L")
    for i in range(20_000):
        listed.append([f"w{i}"])
    for i in range(300):
        rule = DataValidation(type="list", formula1=f"L!$A${i + 1}:$A$20000")
        rule.add(f"B{i + 1}")
        sheet.add_data_validation(rule)
    out = io.BytesIO()
    book.save(out)
    start = time.process_time()
    found = lists(out.getvalue())
    assert len(next(iter(found.values()))) == 300
    assert time.process_time() - start < 5  # it took 35 seconds when each list read the sheet


@pytest.mark.parametrize(
    ("cell", "value", "said"),
    [
        ("N.A. - no tenemos CPD", "not_applicable", "No tenemos CPD"),
        ("S.L. Acme responde", None, "S.L. Acme responde"),
        ("No. of staff: 5", None, "No. of staff: 5"),
        ("No.5", None, "No.5"),
        ("No. Todavía no", "no", "Todavía no"),
        ("Sí, a diario", "yes", "A diario"),
        ("Yes - daily", "yes", "Daily"),
        ("Yes (daily)", "yes", "Daily"),
        ("Sí.", "yes", ""),
    ],
)
def test_the_value_an_answer_starts_with(cell: str, value: str | None, said: str) -> None:
    sheet = _sheet(TITLES, [ASKED, cell, None])
    choice = recognise(sheet)
    assert choice is not None
    asked = questions_in([sheet], [choice])[0]
    assert (asked.given_value, asked.given_text) == (value, said)


def test_a_date_is_said_only_when_it_is_true_of_everything() -> None:
    old, new = date(2026, 1, 1), date(2026, 6, 1)
    assert _oldest([new, old]) == old
    assert _oldest([new, None]) is None
    assert _oldest([]) is None


def test_similar_questions_are_found_among_thousands_quickly() -> None:
    before = AnsweredBefore(
        questionnaire_id=uuid.uuid4(),
        client="A",
        question="",
        answered_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    words = [f"palabra{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(600)]
    texts = [
        f"¿Tienen {words[i % 600]} {words[i * 7 % 600]} con {words[i * 13 % 600]} {i}?"
        for i in range(3000)
    ]
    texts[2900] = "¿Tienen contratado un seguro de responsabilidad civil?"
    similar = _Similar([_Earlier(uuid.uuid4(), t, "yes", "", before) for t in texts])
    asked = ClientQuestion(text="¿Tiene la empresa un seguro de responsabilidad civil?")
    start = time.process_time()
    for _ in range(300):
        found = similar.to(asked)
    assert found is not None
    assert found.text == texts[2900]
    assert time.process_time() - start < 3


def test_a_control_code_beside_its_description_is_not_the_question() -> None:
    text = "Access policy exists and is reviewed"
    choice = recognise(_sheet(["Control", "Description", "Compliant"], ["AC-1", text, None]))
    assert choice is not None
    assert (choice.columns["question"], choice.columns["answer"]) == (1, 2)
    choice = recognise(_sheet(["Control", "Descripción", "Cumple"], ["AC-1", text, None]))
    assert choice is not None
    assert choice.columns["question"] == 1
