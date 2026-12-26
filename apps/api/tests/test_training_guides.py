"""Grulla's training guides (employee-training spec): the same in both languages, and free of
framework names and claims of review."""

import re
from collections import Counter
from pathlib import Path

import pytest
from atesta_api.modules.compliance.training_catalog import TrainingGuide, training_guides

ROOT = Path(__file__).resolve().parents[3]
GUIDES = list(training_guides().values())
# Guides serve every framework through the common control on awareness (rule 9).
NAMED = re.compile(r"\b(ISO|IEC|AICPA|SOC ?2|ENS|NIS ?2|DORA|CCN|STIC|RD 311|INCIBE|Annex|Anexo)\b")


def test_the_set_is_ordered_and_named_after_its_files() -> None:
    files = {p.stem for p in (ROOT / "apps/api/src").rglob("training_guides/*.yaml")}
    assert {g.key for g in GUIDES} == files
    assert [g.order for g in GUIDES] == list(range(1, len(GUIDES) + 1))


@pytest.mark.parametrize("guide", GUIDES, ids=lambda g: g.key)
def test_a_guide_is_the_same_in_both_languages(guide: TrainingGuide) -> None:
    assert len(guide.es.points) == len(guide.en.points)
    assert guide.reviewed_by is None  # a person's name arrives with their review, not before
    for text in (guide.es, guide.en):
        assert not NAMED.search(text.model_dump_json())
        for question in text.questions:
            assert len(set(question.options)) == len(question.options)


def test_the_right_answers_have_no_pattern() -> None:
    """Choosing the same option every time never passes a guide."""
    for guide in GUIDES:
        assert Counter(guide.answers).most_common(1)[0][1] / len(guide.answers) < 0.75
