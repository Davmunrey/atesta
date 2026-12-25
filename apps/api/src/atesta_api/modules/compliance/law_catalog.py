"""The acts Atesta watches and their recorded amendments (law-watch spec).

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

type ActId = Annotated[str, StringConstraints(pattern=r"^BOE-[A-Z]-\d{4}-\d+$")]
type ProvisionChange = Literal["amended", "added", "repealed"]


class Provision(Content):
    name: Text  # as the act names it: "Artículo 23"
    change: ProvisionChange
    block: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]+$")] | None = None  # BOE anchor
    in_force_on: date | None = None  # only when it differs from the change's own date


class WatchedAct(Content):
    id: ActId
    title: Text
    url: Link
    frameworks: list[Text] = Field(min_length=1)
    checked_through: date


class LawChange(Content):
    act: ActId
    amended_by: ActId
    title: Text  # the amending act's official title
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
        return uuid.uuid5(uuid.NAMESPACE_URL, f"{BOE_ACT}{self.act}#{self.amended_by}")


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
