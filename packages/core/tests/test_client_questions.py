"""Reading a client's question and what the records support (client-questionnaires spec)."""

import pytest
from atesta_core.client_questions import (
    Reading,
    Records,
    Topic,
    Vocabulary,
    alike,
    contradicts,
    gist,
    phrases,
    propose,
    read_question,
    sameness,
)

TOPICS = [
    Topic("backups", phrases(["copia* seguridad", "backup"])),
    Topic("security", phrases(["seguridad"])),
    Topic("mfa", phrases(["mfa", "doble factor"]), implied=False),
    Topic("access", phrases(["acceso*"])),
    Topic("incidents", phrases(["incidente*", "breach*"])),
    Topic("suppliers", phrases(["proveedor*"])),
    Topic("policy", phrases(["politica seguridad"])),
]
WORDS = Vocabulary(
    common=("tiene", "hace*", "do", "you", "have", "politica"),
    small=("de", "la", "los", "las", "a", "el", "que", "for", "the", "se", "su"),
    openers=("how", "cual"),
    orders=("provid*",),
    polite=("please",),
    accented=("que",),
    cautions=phrases(["ha sufrido", "no", "sin"]),
    documents=("politica",),
    harms=phrases(["incidente*", "breach*"]),
    handles=("gestion*", "respon*"),
    things=phrases(["proveedor*"]),
    cares=("segur*",),
    specifics=phrases(["worm"]),
    follow_ups=phrases(["if yes", "en caso afirmativo"]),
    counts=("cuantos", "many"),
)
DONE = Records(states=("implemented",), has_policy=True)


def read(text: str) -> Reading:
    return read_question(text, TOPICS, WORDS)


def test_the_longest_topic_wins_and_plurals_match() -> None:
    assert read("¿Se hacen COPIAS de Seguridad?").topics == ("backups",)
    assert read("Do you have backups? (Yes/No/N/A)") == Reading(
        ("backups",), True, False, False, False, (), False
    )


def test_what_goes_beyond_the_topic_is_listed_as_written() -> None:
    reading = read("¿Se hacen copias de seguridad con AES-256 en Málaga?")
    assert reading.details == ("con AES-256 en Málaga",)
    # Small words between two of them stay; a pause does not join.
    assert read("¿Se hacen copias de seguridad al menos una vez a la semana?").details == (
        "al menos una vez a la semana",
    )
    assert read("Do you have backups, tested, in Madrid?").details == ("tested", "in Madrid")
    assert propose(reading, DONE).reasons == ("details",)


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ("¿Tiene plantas de interior?", "no_topic"),
        ("¿Se hace copia de seguridad de los accesos?", "several_topics"),
        ("¿Cuál hace la copia de seguridad?", "open_question"),
        ("¿A qué se hacen copias de seguridad?", "open_question"),
        ("Tiene copias de seguridad. How?", "open_question"),
        ("¿Ha sufrido la copia de seguridad?", "wording"),
        ("¿No tiene copias de seguridad?", "wording"),
        ("¿Tiene MFA?", "broader"),
    ],
)
def test_a_question_that_asks_for_something_else_gets_no_value(question: str, reason: str) -> None:
    verdict = propose(read(question), DONE)
    assert verdict.value is None
    assert reason in verdict.reasons


def test_que_without_its_accent_opens_only_at_the_start() -> None:
    assert not read("¿Tiene la que hace copias de seguridad?").open_question
    assert read("Que copias de seguridad hace").open_question


def test_a_document_needs_an_approved_policy() -> None:
    reading = read("¿Tiene política de copias de seguridad?")
    assert propose(reading, DONE).value == "yes"
    assert propose(reading, Records(("implemented",))).reasons == ("no_policy",)


@pytest.mark.parametrize(
    ("states", "contradicted", "value", "reason"),
    [
        (("implemented", "implemented"), False, "yes", None),
        (("implemented", "implemented"), True, None, "contradicted"),
        (("implemented", "not_implemented"), False, "partly", None),
        (("partially_implemented",), False, "partly", None),
        (("not_implemented",), False, "no", None),
        (("implemented", None), False, None, "not_assessed"),
        ((), False, None, "no_measures"),
    ],
)
def test_the_value_is_the_one_every_measure_supports(
    states: tuple[object, ...], contradicted: bool, value: str | None, reason: str | None
) -> None:
    verdict = propose(read("¿Tiene copias de seguridad?"), Records(states, contradicted))  # type: ignore[arg-type]
    assert verdict.value == value
    assert verdict.reasons == ((reason,) if reason else ())


def test_an_answer_that_says_more_than_the_records() -> None:
    reading = read("¿Tiene copias de seguridad?")
    partly, none = Records(("partially_implemented",)), Records(("not_implemented",))
    assert contradicts("yes", reading, partly)
    assert contradicts("yes", reading, Records(("implemented",), contradicted=True))
    assert contradicts("partly", reading, none)
    assert not contradicts("yes", reading, DONE)
    assert not contradicts("yes", reading, Records((None,)))
    assert not contradicts("partly", reading, partly)
    assert not contradicts("no", reading, none)
    assert not contradicts(None, reading, none)
    assert not contradicts("yes", read("¿Ha sufrido la copia de seguridad?"), none)


def test_the_same_question_and_one_like_it() -> None:
    assert sameness("¿Tiene MFA?") == sameness("tiene  mfa")
    first = gist("¿Tiene copias de seguridad diarias?", WORDS)
    assert alike(first, gist("¿Tiene copias de seguridad diarias cifradas?", WORDS)) >= 0.6
    assert alike(first, gist("¿No tiene copias de seguridad diarias?", WORDS)) == 0
    assert alike(gist("Backups 30 days", WORDS), gist("Backups 90 days", WORDS)) == 0
    assert alike(gist("", WORDS), gist("", WORDS)) == 0


def test_an_explanation_is_asked_for_whatever_it_is_about() -> None:
    assert propose(read("¿Cuál es su facturación?"), DONE).reasons == ("no_topic", "open_question")


@pytest.mark.parametrize("question", ["¿Tiene incidentes?", "Do you have breaches?"])
def test_a_yes_is_never_proposed_to_having_what_nobody_wants(question: str) -> None:
    assert propose(read(question), DONE).value is None
    assert "wording" in propose(read(question), DONE).reasons
    assert not contradicts("yes", read(question), Records(states=("not_implemented",)))


def test_a_question_on_how_it_is_handled_is_another_one() -> None:
    assert read("¿Tiene proveedores?").wording
    assert not read("¿Tiene seguridad de los proveedores?").wording
    assert not read("¿Tiene gestión de incidentes?").wording


def test_the_topic_of_policies_needs_one_approved_like_any_other() -> None:
    reading = read("¿Tiene política de seguridad?")
    assert reading.topics == ("policy",)
    assert propose(reading, Records(states=("implemented",))).reasons == ("no_policy",)
    assert propose(reading, DONE).value == "yes"


@pytest.mark.parametrize(
    ("question", "depends"),
    [
        ("If yes, how?", True),
        ("En caso afirmativo, ¿con qué copias de seguridad?", True),
        ("Do you have the?", True),
        ("¿Se tiene?", True),
        ("¿Cuántos tiene?", False),
        ("¿Tiene plantas?", False),
        ("¿Hace copias de seguridad?", False),
    ],
)
def test_what_only_makes_sense_after_another_question(question: str, depends: bool) -> None:
    assert read(question).depends is depends


def test_a_named_tool_is_not_proved_by_a_general_measure() -> None:
    assert propose(read("¿Hace copias de seguridad WORM?"), DONE).value is None
    assert not read("¿Hace copias de seguridad WORM?").implied


def test_the_offered_answers_are_not_read_and_the_question_is() -> None:
    assert read("Yes/No/NA Do you have backups?").details == ()
    assert read("Yes/No/N/A Do you outsource backups?").details == ("outsource",)
    assert read("Do you have backups? (Yes / No / Not applicable)").details == ()


def test_an_order_begins_the_sentence() -> None:
    assert read("Please provide your backup.").open_question
    assert not read("Do you provide a backup?").open_question
    assert not read("Please have a backup.").open_question
