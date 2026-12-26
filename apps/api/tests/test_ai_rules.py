"""The official texts behind the register of AI systems (ai-systems spec, rule 10)."""

import re
from itertools import pairwise

from atesta_api.modules.compliance.ai_rules import ai_rules
from atesta_api.modules.compliance.privacy_rules import Rule

RULES = ai_rules()
SINGLE = [RULES.definition, RULES.high_risk_exception, RULES.impact, RULES.application]


def _keys(rules: list[Rule]) -> list[str]:
    return [r.key for r in rules]


def test_the_lists_are_complete() -> None:
    assert _keys(RULES.prohibited) == [
        f"art5_{c}" for c in ("a", "b", "ba", "bb", "c", "d", "e", "f", "g", "h")
    ]
    assert _keys(RULES.high_risk) == ["art6_1", *(f"annex3_{n}" for n in range(1, 9))]
    assert len(RULES.transparency) == 5
    assert _keys(RULES.roles) == [
        "provider",
        "deployer",
        "authorised_representative",
        "importer",
        "distributor",
    ]
    every = _keys(RULES.categories)
    assert len(every) == len(set(every))


def test_every_text_has_its_citation_and_both_languages() -> None:
    for rule in [*RULES.categories, *RULES.roles, *SINGLE]:
        assert all((rule.title_es, rule.title_en, rule.cite_es, rule.cite_en)), rule.key
        assert rule.text_es and rule.text_en, rule.key
        assert rule.text_es.count("\n\n") == rule.text_en.count("\n\n"), rule.key


def test_each_text_is_the_one_its_citation_names() -> None:
    for rule in RULES.prohibited:
        point = rule.key.removeprefix("art5_")
        assert f"\n\n({point}) " in (rule.text_en or ""), rule.key
    for number, rule in enumerate(RULES.high_risk[1:], 1):
        assert f"\n\n{number}. " in (rule.text_en or ""), rule.key
    for number, rule in enumerate(RULES.roles, 3):
        assert (rule.text_en or "").startswith(f"({number}) "), rule.key
    # The dates are those of the 2026 amendment.
    assert "2 December 2027" in (RULES.application.text_en or "")
    assert "2 de diciembre de 2027" in RULES.application.text_es


def test_the_source_is_official_and_nobody_qualified_has_reviewed_it() -> None:
    """Setting a name here is the owner's decision, after a review (AGENTS.md, owner decisions)."""
    assert RULES.reviewed_by is None
    for source in RULES.sources:
        assert source.url.startswith("https://eur-lex.europa.eu/")
        assert len(source.sha256) == 2
        assert all(re.fullmatch(r"[0-9a-f]{64}", h) for h in source.sha256)


def test_the_page_can_tell_the_groups_apart() -> None:
    groups = [set(_keys(g)) for g in (RULES.prohibited, RULES.high_risk, RULES.transparency)]
    assert all(a.isdisjoint(b) for a, b in pairwise([*groups, groups[0]]))
