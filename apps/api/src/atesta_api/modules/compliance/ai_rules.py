"""The roles, categories and official texts of the register of AI systems (ai-systems spec).

`ai_rules.yaml` is content: code names no framework and no law (rule 9). Its texts are copied from
the source it lists (rule 10).
"""

from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from atesta_api.modules.compliance.privacy_rules import Rule, RuleSource

_PATH = Path(__file__).with_name("ai_rules.yaml")


class AiRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reviewed_by: str | None
    verified_on: str
    sources: list[RuleSource]
    definition: Rule
    roles: list[Rule]
    prohibited: list[Rule]
    high_risk: list[Rule]
    transparency: list[Rule]
    high_risk_exception: Rule
    impact: Rule
    application: Rule

    @property
    def categories(self) -> list[Rule]:
        return [*self.prohibited, *self.high_risk, *self.transparency]


@cache
def ai_rules() -> AiRules:
    return AiRules.model_validate(yaml.safe_load(_PATH.read_text(encoding="utf-8")))
