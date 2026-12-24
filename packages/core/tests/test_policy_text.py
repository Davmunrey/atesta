"""Pure rules for the text of a policy (written-policies spec)."""

import hashlib

import pytest
from atesta_core.policy_text import digest, gaps, normalize


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("a\r\nb\rc", "a\nb\nc\n"),
        ("\n\n## Uno  \n\ntexto\t\n\n\n", "## Uno\n\ntexto\n"),
        ("  sangría", "  sangría\n"),
        (" \r\n \n", ""),
        ("", ""),
    ],
)
def test_a_text_has_one_form(raw: str, clean: str) -> None:
    assert normalize(raw) == clean
    assert normalize(clean) == clean


def test_gaps_are_distinct_and_in_order() -> None:
    text = "[[Dirección]] y [[Responsable de seguridad]], con [[ Dirección ]].\n[[Plazo]]"
    assert gaps(text) == ["Dirección", "Responsable de seguridad", "Plazo"]


@pytest.mark.parametrize("text", ["", "[uno]", "[[sin cerrar", "[[dos\nlíneas]]"])
def test_other_brackets_are_not_gaps(text: str) -> None:
    assert gaps(text) == []


def test_an_empty_gap_still_counts() -> None:
    assert gaps("[[]]") == [""]


def test_the_digest_is_of_the_utf8_bytes() -> None:
    assert digest("añ\n") == hashlib.sha256("añ\n".encode()).hexdigest()
