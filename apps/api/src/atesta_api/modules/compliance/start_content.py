"""The guided start's questions and rules, read from catalog/start.yaml (guided-start spec).

Refused as a whole when a rule has no official source, or names a question, an option or a
framework that does not exist. A test loads the committed file, so a bad one never ships.
"""

import os
from collections.abc import Collection
from datetime import date
from functools import cache
from pathlib import Path
from typing import Self

import yaml
from atesta_core.start import UNKNOWN
from pydantic import Field, model_validator

from atesta_api.modules.compliance.catalog_schema import Content, Link, Text

_REPO = Path(__file__).resolve().parents[6]


class Option(Content):
    id: Text
    label_es: Text
    label_en: Text
    alone: bool = False  # "Ninguno": it cannot go with another option


class Question(Content):
    id: Text
    title_es: Text
    title_en: Text
    help_es: Text
    help_en: Text
    several: bool
    options: list[Option] = Field(min_length=2)


class StartRule(Content):
    question: Text
    option: Text
    framework: Text
    reason_es: Text
    reason_en: Text
    source: Link
    locator_es: Text
    locator_en: Text


class StartContent(Content):
    reviewed_by: Text | None
    reviewed_on: date | None
    questions: list[Question] = Field(min_length=1, max_length=6)
    rules: list[StartRule] = Field(min_length=1)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a signed start names its reviewer and the review date")
        options = {q.id: [o.id for o in q.options] for q in self.questions}
        if len(options) != len(self.questions):
            raise ValueError("questions are listed once")
        for question, ids in options.items():
            if len(set(ids)) != len(ids) or UNKNOWN in ids:
                raise ValueError(
                    f"{question}: options are listed once, and '{UNKNOWN}' is built in"
                )
        for rule in self.rules:
            if rule.option not in options.get(rule.question, ()):
                raise ValueError(f"rule for {rule.framework}: no such question or option")
        return self


def parse_start(raw: object, frameworks: Collection[str]) -> StartContent:
    content = StartContent.model_validate(raw)
    missing = {r.framework for r in content.rules} - set(frameworks)
    if missing:
        raise ValueError(f"rules name unknown frameworks: {sorted(missing)}")
    return content


@cache
def start_content() -> StartContent:
    catalog = Path(os.environ.get("ATESTA_CATALOG_DIR", _REPO / "catalog"))
    packs = {p.parent.name for p in (catalog / "frameworks").glob("*/pack.yaml")}
    return parse_start(yaml.safe_load((catalog / "start.yaml").read_text()), packs - {"_template"})
