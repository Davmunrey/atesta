"""The official texts behind the privacy registers (privacy-register spec, rule 10)."""

import re
from pathlib import Path

import pytest
import yaml
from atesta_api.modules.compliance import privacy_rules as module
from atesta_api.modules.compliance.privacy_rules import Rule, privacy_rules

RULES = privacy_rules()
LISTS: dict[str, list[Rule]] = {
    "rights": RULES.rights,
    "legal_bases": RULES.legal_bases,
    "special_bases": RULES.special_bases,
    "safeguards": RULES.safeguards,
    "processor_terms": RULES.processor_terms,
    "breach_exceptions": RULES.breach_exceptions,
    "impact_criteria": RULES.impact_criteria,
    "national_notes": RULES.national_notes,
}
SINGLE = [
    RULES.response.rule,
    RULES.response.refusal,
    RULES.impact_contents,
    RULES.prior_consultation,
    RULES.register_controller,
    RULES.register_processor,
]


@pytest.mark.parametrize("name", LISTS)
def test_each_key_is_there_once(name: str) -> None:
    keys = [r.key for r in LISTS[name]]
    assert keys and len(keys) == len(set(keys))


def test_the_lists_are_complete() -> None:
    assert [r.key for r in RULES.legal_bases] == [f"art6_{c}" for c in "abcdef"]
    assert [r.key for r in RULES.special_bases] == [f"art9_{c}" for c in "abcdefghij"]
    assert [r.key for r in RULES.processor_terms] == [f"art28_3{c}" for c in "abcdefgh"]
    assert [r.key for r in RULES.breach_exceptions] == [f"art34_3{c}" for c in "abc"]
    assert len(RULES.rights) == 7
    groups = [r.group for r in RULES.impact_criteria]
    assert (groups.count("required"), groups.count("list")) == (3, 11)


def test_every_text_has_its_citation_and_both_languages_where_the_source_has_them() -> None:
    spanish_only = {r.key for r in RULES.national_notes}
    for rule in [r for rules in LISTS.values() for r in rules] + SINGLE:
        assert rule.title_es and rule.title_en and rule.text_es, rule.key
        assert rule.cite_es and rule.cite_en, rule.key
        assert (rule.text_en is None) == (rule.key in spanish_only), rule.key


def test_the_time_limits_are_the_ones_in_the_quoted_text() -> None:
    assert (RULES.response.months, RULES.response.extension_months) == (1, 2)
    assert "un mes a partir de la recepción" in RULES.response.rule.text_es
    assert "otros dos meses" in RULES.response.rule.text_es
    assert "two further months" in (RULES.response.rule.text_en or "")


def test_the_sources_are_official_and_pinned() -> None:
    for source in RULES.sources:
        assert re.match(r"https://(eur-lex\.europa\.eu|www\.boe\.es|www\.aepd\.es)/", source.url)
        assert source.sha256 and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in source.sha256)


def test_the_app_can_say_that_nobody_qualified_has_reviewed_it() -> None:
    """Setting a name here is the owner's decision, after a review (AGENTS.md, owner decisions)."""
    raw = yaml.safe_load(Path(module.__file__).with_name("privacy_rules.yaml").read_text("utf-8"))
    assert raw["reviewed_by"] is None
