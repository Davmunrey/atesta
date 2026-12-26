"""The lists, time limits and official texts of the privacy registers (privacy-register spec).

`privacy_rules.yaml` is content: code names no framework and no law (rule 9). Its texts are copied
from the sources it lists (rule 10).
"""

from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

_PATH = Path(__file__).with_name("privacy_rules.yaml")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RuleSource(_Strict):
    name_es: str
    name_en: str
    url: str
    sha256: list[str]


class Rule(_Strict):
    """One option or duty: Grulla's short label and the official text behind it."""

    key: str
    title_es: str
    title_en: str
    cite_es: str
    cite_en: str
    text_es: str
    text_en: str | None = None  # None when the source has no official English text
    group: Literal["required", "list"] | None = None


class ResponseTime(_Strict):
    months: int
    extension_months: int
    rule: Rule
    refusal: Rule


class PrivacyRules(_Strict):
    reviewed_by: str | None
    verified_on: str
    sources: list[RuleSource]
    rights: list[Rule]
    response: ResponseTime
    legal_bases: list[Rule]
    special_bases: list[Rule]
    safeguards: list[Rule]
    processor_terms: list[Rule]
    breach_exceptions: list[Rule]
    impact_criteria: list[Rule]
    impact_contents: Rule
    prior_consultation: Rule
    register_controller: Rule
    register_processor: Rule
    national_notes: list[Rule]


@cache
def privacy_rules() -> PrivacyRules:
    return PrivacyRules.model_validate(yaml.safe_load(_PATH.read_text(encoding="utf-8")))


def find(rules: list[Rule], key: str | None) -> Rule | None:
    return next((r for r in rules if r.key == key), None)


def known(rules: list[Rule], keys: list[str]) -> bool:
    return set(keys) <= {r.key for r in rules}
