"""Grulla's own policy templates (written-policies spec): content files, read once.

They belong to common controls, never to a framework (rule 9), and are guidance pending review by
a qualified person until `reviewed_by` names one.
"""

from functools import cache
from pathlib import Path

import yaml
from atesta_core.policy_text import normalize
from pydantic import BaseModel, ConfigDict, Field

from atesta_api.platform.i18n import Language

ORGANIZATION = "{{organization}}"
_DIR = Path(__file__).resolve().parent / "policy_templates"


class TemplateText(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1)


class PolicyTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    order: int
    review_months: int = Field(ge=1, le=36)
    reviewed_by: str | None
    controls: tuple[str, ...]  # besides ctl.security_governance, which every policy evidences
    es: TemplateText
    en: TemplateText

    def text(self, locale: Language) -> TemplateText:
        return self.en if locale == "en" else self.es


@cache
def policy_templates() -> dict[str, PolicyTemplate]:
    found = [
        PolicyTemplate.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in _DIR.glob("*.yaml")
    ]
    return {t.key: t for t in sorted(found, key=lambda t: t.order)}


def body_for(template: PolicyTemplate, locale: Language, organization: str) -> str:
    # The name fills in the text only: brackets in it must not read as a gap or a placeholder.
    name = organization.replace("[[", "[").replace("]]", "]")
    return normalize(template.text(locale).body.replace(ORGANIZATION, name))
