"""API user-facing strings: English, and the Spanish of what an organization sends out
(english-only spec, rule 11)."""

import json
import re
from pathlib import Path

import pytest
from atesta_api.platform.i18n import message, spanish, words

MESSAGES = Path(__file__).resolve().parents[1] / "src" / "atesta_api" / "messages"
_NAME = re.compile(r"\{(\w+)\}")


def _leaves(tree: dict[str, object], prefix: str = "") -> dict[str, object]:
    out: dict[str, object] = {}
    for key, value in tree.items():
        path = f"{prefix}.{key}" if prefix else key
        out.update(_leaves(value, path) if isinstance(value, dict) else {path: value})
    return out


def _load(language: str) -> dict[str, object]:
    return _leaves(json.loads((MESSAGES / f"{language}.json").read_text(encoding="utf-8")))


def test_spanish_is_a_part_of_the_english_with_the_same_values() -> None:
    english = _load("en")
    for key, value in _load("spanish").items():
        assert key in english, key
        assert sorted(_NAME.findall(str(value))) == sorted(_NAME.findall(str(english[key]))), key
    assert sorted(path.stem for path in MESSAGES.glob("*.json")) == ["en", "spanish"]


@pytest.mark.parametrize("language", ["en", "spanish"])
def test_every_message_is_a_non_empty_string(language: str) -> None:
    for key, value in _load(language).items():
        assert isinstance(value, str) and value.strip(), key


@pytest.mark.parametrize("language", ["en", "spanish"])
def test_what_an_auditor_reads_carries_no_members_email(language: str) -> None:
    """#851: only messages to the organization's own people do, and the answer of someone outside
    it, whom the email identifies."""
    found = {k for k, v in _load(language).items() if "{email}" in str(v)}
    assert {k for k in found if not k.startswith("notifications.")} == {
        "evidence_request.statement"
    }


def test_a_missing_key_is_a_bug() -> None:
    assert message("applicability.yes") == words("en", "applicability.yes") == "Yes"
    assert spanish("applicability.yes") == words("es", "applicability.yes") == "Sí"
    with pytest.raises(KeyError):
        message("applicability.nope")
    with pytest.raises(KeyError):
        spanish("applicability")  # a group, not a message
