"""Finding the questions in a client's spreadsheet (client-questionnaires spec)."""

from atesta_core.questionnaire_sheet import (
    ColumnRole,
    find_layout,
    headings_in,
    name_columns,
    read_lines,
)

NAMES: dict[ColumnRole, tuple[str, ...]] = {
    "question": ("Question", "Pregunta", "Requirement"),
    "answer": ("Answer", "Response", "Respuesta"),
    "comment": ("Comments", "Observaciones"),
    "reference": ("ID", "Question ID"),
    "section": ("Domain", "Apartado"),
}


def test_titles_with_more_words_are_recognised() -> None:
    row = ["Question ID", "Security question", "Vendor response (Yes/No)", "Response comments"]
    assert name_columns(row, NAMES) == {"reference": 0, "question": 1, "answer": 2, "comment": 3}
    long = (
        "Please read every question before you give an answer, and do not leave any of them blank"
    )
    assert name_columns([long, None, 3], NAMES) == {}


def test_below_a_cover_with_headings_between() -> None:
    rows = [
        ["Security questionnaire"],
        ["Client", "ACME"],
        ["ID", "Pregunta", "Respuesta", "Observaciones"],
        [None, "Copias de seguridad"],
        ["1.1", "¿Hacen copias?", "Sí", "Cada noche"],
        ["1.2", "¿Las prueban?"],
        ["2", "Accesos", None],
        ["", "Control de accesos"],
        ["2.1", "Revisión anual de permisos"],
        ["ID", "Pregunta", "Respuesta"],
        ["Fin del documento"],
    ]
    layout = find_layout(rows, NAMES)
    assert layout is not None
    assert layout.header == 2
    assert layout.columns == {"reference": 0, "question": 1, "answer": 2, "comment": 3}
    lines = read_lines(rows, layout.header, layout.columns)
    assert [(x.position, x.reference, x.text, x.section) for x in lines] == [
        (4, "1.1", "¿Hacen copias?", "Copias de seguridad"),
        (5, "1.2", "¿Las prueban?", "Copias de seguridad"),
        (8, "2.1", "Revisión anual de permisos", "Control de accesos"),
    ]
    assert (lines[0].answer, lines[0].comment) == ("Sí", "Cada noche")


def test_without_titles_the_column_that_asks() -> None:
    rows = [["1", "¿Tienen MFA?"], ["2", "¿Hacen copias?"], ["3", "Describa la red"]]
    layout = find_layout(rows, NAMES)
    assert layout is not None
    assert (layout.header, layout.columns) == (None, {"question": 1})
    assert len(read_lines(rows, None, layout.columns)) == 3
    assert find_layout([["Name", "Price"], ["Pen", 3]], NAMES) is None
    assert find_layout([], NAMES) is None


def test_the_empty_titled_column_takes_the_answers() -> None:
    rows = [["N.º", "Control", "ACME", "Uso interno"], ["1", "¿A?", None, "x"], ["2", "¿B?"]]
    layout = find_layout(rows, NAMES)
    assert layout is not None
    assert (layout.header, layout.columns) == (0, {"question": 1, "answer": 2})


def test_a_section_column_and_a_single_column() -> None:
    rows = [["Domain", "Question"], ["Access", "MFA?"], ["Network", "VPN?"]]
    layout = find_layout(rows, NAMES)
    assert layout is not None
    assert [x.section for x in read_lines(rows, layout.header, layout.columns)] == [
        "Access",
        "Network",
    ]
    alone = [["Question"], ["Is MFA on"], ["Are there backups"]]
    layout = find_layout(alone, NAMES)
    assert layout is not None
    assert len(read_lines(alone, layout.header, layout.columns)) == 2


TICKS = {"yes": "yes", "compliant": "yes", "no": "no", "n a": "not_applicable"}


def test_a_column_for_each_answer_is_neither_the_answer_nor_the_number() -> None:
    rows = [["Question", "Yes", "No", "N/A", "Comments"], ["Do you back up?"], ["Do you test it?"]]
    layout = find_layout(rows, NAMES, TICKS)
    assert layout is not None
    assert layout.columns == {"question": 0, "comment": 4}
    assert layout.ticks
    one = find_layout([["No", "Question", "Answer"], ["1", "Do you back up?"]], NAMES, TICKS)
    assert one is not None
    assert not one.ticks


def test_a_person_can_say_that_every_line_is_a_question() -> None:
    rows = [["ID", "Question"], ["1", "Backups are made"], [None, "MFA is enforced"], ["3", "Logs"]]
    columns: dict[ColumnRole, int] = {"reference": 0, "question": 1}
    lines = read_lines(rows, 0, columns)
    assert [(x.text, x.section) for x in lines] == [
        ("Backups are made", ""),
        ("Logs", "MFA is enforced"),
    ]
    assert [x.text for x in read_lines(rows, 0, columns, headings=False)] == [
        "Backups are made",
        "MFA is enforced",
        "Logs",
    ]
    assert headings_in(rows, 0, columns) == ["MFA is enforced"]


def test_a_number_and_one_answer_column_are_not_columns_to_tick() -> None:
    names: dict[ColumnRole, tuple[str, ...]]
    names = {**NAMES, "answer": (*NAMES["answer"], "Compliant"), "reference": ("No.",)}
    layout = find_layout([["No.", "Question", "Compliant"], ["1", "Backups?"]], names, TICKS)
    assert layout is not None
    assert (layout.columns, layout.ticks) == ({"reference": 0, "question": 1, "answer": 2}, False)


def test_of_two_names_of_a_column_the_first_listed_wins() -> None:
    names: dict[ColumnRole, tuple[str, ...]]
    names = {**NAMES, "question": ("Question", "Description"), "answer": ("Answer", "Compliance")}
    row = ["Question", "Description", "Compliance", "Answer"]
    assert name_columns(row, names) == {"question": 0, "answer": 3}


def test_a_section_written_once_is_that_of_the_rows_below() -> None:
    rows = [["Domain", "Question"], ["Access", "A?"], [None, "B?"], ["Backups", "C?"], [None, "D?"]]
    lines = read_lines(rows, 0, {"section": 0, "question": 1})
    assert [x.section for x in lines] == ["Access", "Access", "Backups", "Backups"]


def test_a_numbered_heading_and_one_with_nothing_beside_it() -> None:
    numbered = [
        ["ID", "Question"],
        ["1", "Access control"],
        ["1.1", "Access is reviewed yearly"],
        ["1.2", "Accounts are named"],
        ["2.", "Backups"],
        ["2.1", "Backups are tested"],
    ]
    columns: dict[ColumnRole, int] = {"reference": 0, "question": 1}
    assert headings_in(numbered, 0, columns) == ["Access control", "Backups"]
    plain = [
        ["Question", "Answer"],
        ["Access"],
        ["Is it reviewed?"],
        ["Describe your network"],
        ["Is it tested?"],
        ["MFA is enforced", "Yes"],
    ]
    columns = {"question": 0, "answer": 1}
    assert headings_in(plain, 0, columns, ("describ*",)) == ["Access"]


def test_a_new_heading_ends_the_section_above() -> None:
    rows = [["Domain", "Question"], ["Access", "A?"], ["Network", None], [None, "B?"]]
    lines = read_lines(rows, 0, {"section": 0, "question": 1})
    assert [x.section for x in lines] == ["Access", "Network"]
