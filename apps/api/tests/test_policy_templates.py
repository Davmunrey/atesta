"""Grulla's policy templates (written-policies spec): complete in both languages, tied to common
controls, and free of licensed or framework text."""

import re
from pathlib import Path

import pytest
from atesta_api.modules.compliance.policy_catalog import (
    ORGANIZATION,
    PolicyTemplate,
    body_for,
    policy_templates,
)
from atesta_core.policy_text import MAX_LENGTH, gaps, normalize

ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = list(policy_templates().values())
CONTROLS = {
    line.removeprefix("id: ").strip()
    for path in (ROOT / "catalog/controls").glob("*.yaml")
    for line in path.read_text(encoding="utf-8").splitlines()
    if line.startswith("id: ")
}
# Templates serve every framework through common controls, and quote no licensed text or guide.
NAMED = re.compile(r"\b(ISO|IEC|AICPA|SOC ?2|ENS|NIS ?2|DORA|CCN|STIC|RD 311|Annex|Anexo)\b")


def _shape(body: str) -> list[str]:
    """What each line is, so both languages carry the same structure."""
    kinds = {"## ": "heading", "- ": "bullet"}
    return [
        next(
            (kind for mark, kind in kinds.items() if line.startswith(mark)),
            "step" if re.match(r"\d+\. ", line) else "paragraph" if line else "blank",
        )
        for line in body.splitlines()
    ]


def test_the_set_is_ordered_and_named_after_its_files() -> None:
    files = {p.stem for p in (ROOT / "apps/api/src").rglob("policy_templates/*.yaml")}
    assert {t.key for t in TEMPLATES} == files
    assert [t.order for t in TEMPLATES] == list(range(1, len(TEMPLATES) + 1))


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t.key)
def test_a_template_is_complete_in_both_languages(template: PolicyTemplate) -> None:
    es, en = body_for(template, "es", "Acme"), body_for(template, "en", "Acme")
    assert _shape(es) == _shape(en)
    assert len(gaps(es)) == len(gaps(en)) > 0
    assert set(template.controls) <= CONTROLS
    for body in (es, en):
        assert "Acme" in body and ORGANIZATION not in body and "{{" not in body
        assert normalize(body) == body and len(body) <= MAX_LENGTH


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t.key)
def test_a_template_names_no_framework_and_claims_no_review(template: PolicyTemplate) -> None:
    for text in (template.es, template.en):
        assert not NAMED.search(f"{text.title} {text.purpose} {text.body}")
    # Naming a reviewer is the owner's record of a qualified person's review: change this then.
    assert template.reviewed_by is None


def test_an_organization_name_never_becomes_a_gap() -> None:
    template = TEMPLATES[0]
    assert gaps(body_for(template, "es", "A [[B]] S.L.")) == gaps(body_for(template, "es", "A"))
