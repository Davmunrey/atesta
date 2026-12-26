"""Grulla's own training guides (employee-training spec): content files, read once.

They serve a common control, never a framework (rule 9), and are guidance pending review by a
qualified person until `reviewed_by` names one.
"""

from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from atesta_api.platform.i18n import Language

_DIR = Path(__file__).resolve().parent / "training_guides"
OPTIONS = 3


class GuideQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=300)
    options: tuple[str, ...] = Field(min_length=OPTIONS, max_length=OPTIONS)
    why: str = Field(min_length=1, max_length=300)


class GuideExample(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=1, max_length=100)
    story: str = Field(min_length=1)
    lesson: str = Field(min_length=1)


class GuideText(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=200)
    points: tuple[str, ...] = Field(min_length=3, max_length=7)
    example: GuideExample
    questions: tuple[GuideQuestion, ...] = Field(min_length=1)


class TrainingGuide(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    order: int
    minutes: int = Field(ge=1, le=30)
    reviewed_by: str | None
    answers: tuple[int, ...]  # the right option of each question, the same in both languages
    es: GuideText
    en: GuideText

    @model_validator(mode="after")
    def answers_match(self) -> "TrainingGuide":
        for text in (self.es, self.en):
            if len(text.questions) != len(self.answers):
                raise ValueError("a guide has one right answer for each question")
        if any(a not in range(OPTIONS) for a in self.answers):
            raise ValueError("an answer names one of the options")
        return self

    def text(self, language: Language) -> GuideText:
        return self.en if language == "en" else self.es


@cache
def training_guides() -> dict[str, TrainingGuide]:
    found = [
        TrainingGuide.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in _DIR.glob("*.yaml")
    ]
    return {g.key: g for g in sorted(found, key=lambda g: g.order)}
