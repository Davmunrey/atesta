"""The guided start's committed content, and what its loader refuses (guided-start spec, #631)."""

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from atesta_api.modules.compliance.start_content import parse_start, start_content

RAW = Path(__file__).resolve().parents[3] / "catalog" / "start.yaml"


def test_the_committed_questions_load_and_wait_for_a_signature() -> None:
    content = start_content()
    assert content.reviewed_by is None
    assert all(r.source.startswith("https://") for r in content.rules)


def test_the_copy_points_and_never_rules_on_the_law() -> None:
    words = " ".join(f"{r.reason_es} {r.reason_en}".lower() for r in start_content().rules)
    for claim in ("se te aplica", "te obliga", "estás obligad", "cumpl", "applies to you", "must "):
        assert claim not in words


def _change(raw: dict[str, Any], what: str) -> None:
    rule, question = raw["rules"][0], raw["questions"][0]
    match what:
        case "no source":
            del rule["source"]
        case "not https":
            rule["source"] = "http://example.test"
        case "option":
            rule["option"] = "nope"
        case "framework":
            rule["framework"] = "nope"
        case "unknown listed":
            question["options"].append({"id": "unknown", "label_es": "x", "label_en": "x"})
        case "question twice":
            raw["questions"].append(question)
        case "half signed":
            raw["reviewed_by"] = "Somebody"
        case "too many":
            raw["questions"] = [{**question, "id": f"q{i}"} for i in range(7)]


@pytest.mark.parametrize(
    "what",
    ["no source", "not https", "option", "framework", "unknown listed", "question twice"]
    + ["half signed", "too many"],
)
def test_the_loader_refuses(what: str) -> None:
    raw = yaml.safe_load(RAW.read_text())
    known = {r["framework"] for r in raw["rules"]}
    parse_start(copy.deepcopy(raw), known)
    _change(raw, what)
    with pytest.raises(ValueError):
        parse_start(raw, known)
