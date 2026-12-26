"""The acts Grulla watches and their recorded amendments (law-watch spec).

Read from catalog/law_watch.yaml, outside the packs: recording an amendment never changes a
pack's fingerprint. The file ties acts to frameworks, so no framework is named here (rule 9).
"""

import uuid
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import Field, StringConstraints, model_validator

from atesta_api.modules.compliance.catalog_schema import Content, Link, Text
from atesta_api.platform.content import catalog_dir

FILE = "law_watch.yaml"
BOE_ACT = "https://www.boe.es/buscar/act.php?id="
EU_ACT = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:"

# A BOE identifier, or the CELEX number of an EU act or of one of its corrigenda.
_BOE = r"BOE-[A-Z]-\d{4}-\d+"
_CELEX = r"3\d{4}[A-Z]\d{4}(R\(\d{2}\))?"
type ActId = Annotated[str, StringConstraints(pattern=rf"^({_BOE}|{_CELEX})$")]
type ProvisionChange = Literal["amended", "added", "repealed", "corrected"]
type TitleLanguage = Literal["es", "en"]


def is_eu(act: str) -> bool:
    return not act.startswith("BOE-")


def official_page(act: str) -> str:
    """Where the official source shows an act."""
    if not is_eu(act):
        return f"{BOE_ACT}{act}"
    return f"{EU_ACT}{act}".replace("(", "%28").replace(")", "%29")


def title_language(act: str) -> TitleLanguage:
    """The BOE publishes in Spanish. EU titles are copied in English."""
    return "en" if is_eu(act) else "es"


class Provision(Content):
    name: Text  # as the act names it: "Artículo 23", "Article 13(4)"
    change: ProvisionChange
    block: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$")] | None = (
        None  # its anchor
    )
    in_force_on: date | None = None  # only when it differs from the change's own date


class WatchedAct(Content):
    id: ActId
    title: Text
    url: Link
    frameworks: list[Text] = Field(min_length=1)
    checked_through: date
    # EU corrigenda that were already in the pack's text when the watch started: read, never shown.
    settled: list[ActId] = []


class LawChange(Content):
    act: ActId
    amended_by: ActId
    title: Text  # the amending act's official title
    title_language: TitleLanguage | None = None  # only when a corrigendum has no English text
    published_on: date
    in_force_on: date | None = None  # the earliest, when an act applies in stages
    provisions: list[Provision] = Field(min_length=1)
    # {}: a person checked it and no requirement is affected. None: nobody could tell, as when a
    # pack quotes the EU act and not this one.
    requirements: dict[str, Annotated[list[Text], Field(min_length=1)]] | None
    recorded_on: date
    history: bool = False  # recorded when the watch started: shown, never notified

    @property
    def id(self) -> uuid.UUID:
        source = EU_ACT if is_eu(self.act) else BOE_ACT
        return uuid.uuid5(uuid.NAMESPACE_URL, f"{source}{self.act}#{self.amended_by}")

    @property
    def language(self) -> TitleLanguage:
        return self.title_language or title_language(self.amended_by)


class LawWatch(Content):
    acts: list[WatchedAct]
    changes: list[LawChange]

    @model_validator(mode="after")
    def coherent(self) -> Self:
        acts = {a.id: a for a in self.acts}
        if len(acts) != len(self.acts):
            raise ValueError("an act is watched once")
        if len({(c.act, c.amended_by) for c in self.changes}) != len(self.changes):
            raise ValueError("a change is recorded once per act and amending act")
        for change in self.changes:
            if change.act not in acts:
                raise ValueError(f"{change.amended_by} amends an act that is not watched")
            if change.amended_by in acts[change.act].settled:
                raise ValueError(f"{change.amended_by} is both settled and a change")
            if not set(change.requirements or {}) <= set(acts[change.act].frameworks):
                raise ValueError(f"{change.amended_by} lists a framework its act does not have")
            if change.recorded_on < change.published_on:
                raise ValueError(f"{change.amended_by} is recorded before it was published")
        return self


def check_against_packs(watch: LawWatch, codes: dict[str, set[str]]) -> None:
    """Every framework and requirement the file names exists in the packs."""
    for act in watch.acts:
        if unknown := set(act.frameworks) - set(codes):
            raise ValueError(f"{act.id} names an unknown framework: {sorted(unknown)}")
    for change in watch.changes:
        for framework, listed in (change.requirements or {}).items():
            if len(set(listed)) != len(listed) or not set(listed) <= codes[framework]:
                raise ValueError(f"{change.amended_by} lists unknown or repeated requirements")


def read_law_watch(path: Path) -> LawWatch:
    return LawWatch.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@cache
def law_watch() -> LawWatch:
    return read_law_watch(catalog_dir() / FILE)
