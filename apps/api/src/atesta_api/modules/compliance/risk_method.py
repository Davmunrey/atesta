"""Risk methods as catalog content (risk-analysis spec): scales, tables, asset types and threats.

The code reads whichever method the catalog holds and names none (rule 9).
"""

from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from atesta_core.risk import Tables
from pydantic import BaseModel, ConfigDict, Field, model_validator

from atesta_api.platform.content import catalog_dir


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ScaleTerm(_Strict):
    key: str = Field(pattern=r"^[A-Za-z0-9]{1,20}$")
    es: str = Field(min_length=1)
    en: str = Field(min_length=1)


class MethodSource(_Strict):
    title: str
    url: str = Field(pattern=r"^https://")


class Threat(_Strict):
    code: str = Field(pattern=r"^[A-Z]\.(\d{1,3}|\*)$")
    title_es: str = Field(min_length=1)  # official, published in Spanish only
    asset_types: list[str] = Field(min_length=1)
    dimensions: list[str] = Field(min_length=1)


class RiskMethod(_Strict):
    """Scales run from lowest to highest; the tables follow their order."""

    id: str = Field(pattern=r"^[a-z0-9_]{1,50}$")
    name: str
    version: str
    sources: list[MethodSource] = Field(min_length=1)
    reviewed_by: str | None
    reviewed_on: date | None
    dimensions: list[ScaleTerm] = Field(min_length=1)
    levels: list[ScaleTerm] = Field(min_length=2)
    likelihoods: list[ScaleTerm] = Field(min_length=2)
    degradations: list[ScaleTerm] = Field(min_length=2)
    risks: list[ScaleTerm] = Field(min_length=2)
    impact: dict[str, list[str]]
    risk: dict[str, list[str]]
    asset_types: list[ScaleTerm] = Field(min_length=1)
    threats: list[Threat] = Field(min_length=1)

    @model_validator(mode="after")
    def coherent(self) -> "RiskMethod":
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a review has a person and a date")
        for name in ("dimensions", "levels", "likelihoods", "degradations", "risks", "asset_types"):
            if len(set(keys(getattr(self, name)))) != len(getattr(self, name)):
                raise ValueError(f"{name} repeats a key")
        if len({t.code for t in self.threats}) != len(self.threats):
            raise ValueError("threats repeat a code")
        for threat in self.threats:
            if not set(threat.asset_types) <= set(keys(self.asset_types)):
                raise ValueError(f"{threat.code}: unknown asset type")
            if not set(threat.dimensions) <= set(keys(self.dimensions)):
                raise ValueError(f"{threat.code}: unknown dimension")
        levels = keys(self.levels)
        _check_table("impact", self.impact, len(self.degradations), levels, levels)
        _check_table("risk", self.risk, len(self.likelihoods), levels, keys(self.risks))
        return self

    def tables(self) -> Tables:
        return Tables(
            levels=keys(self.levels),
            impact=_cells(self.impact, keys(self.degradations)),
            risk=_cells(self.risk, keys(self.likelihoods)),
            risks=keys(self.risks),
        )


def keys(terms: list[ScaleTerm]) -> tuple[str, ...]:
    return tuple(t.key for t in terms)


def _cells(table: dict[str, list[str]], columns: tuple[str, ...]) -> dict[tuple[str, str], str]:
    return {
        (row, column): cell
        for row, cells in table.items()
        for column, cell in zip(columns, cells, strict=True)
    }


def _check_table(
    name: str,
    table: dict[str, list[str]],
    width: int,
    rows: tuple[str, ...],
    results: tuple[str, ...],
) -> None:
    """Complete, and never lower for a higher row or column: a slip in a cell shows up here."""
    if set(table) != set(rows) or any(len(cells) != width for cells in table.values()):
        raise ValueError(f"{name} must have a cell for every row and column")
    if any(cell not in results for cells in table.values() for cell in cells):
        raise ValueError(f"{name} holds a level outside its scale")
    grid = [[results.index(cell) for cell in table[row]] for row in rows]
    across = all(line == sorted(line) for line in grid)
    down = all(list(column) == sorted(column) for column in zip(*grid, strict=True))
    if not (across and down):
        raise ValueError(f"{name} falls as its row or column rises")


def read_methods(catalog: Path) -> dict[str, RiskMethod]:
    out: dict[str, RiskMethod] = {}
    for path in sorted((catalog / "risk_methods").glob("*.yaml")):
        method = RiskMethod.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if method.id != path.stem:
            raise ValueError(f"{path.name}: the id must be the file name")
        out[method.id] = method
    if not out:
        raise ValueError("the catalog holds no risk method")
    return out


@cache
def methods() -> dict[str, RiskMethod]:
    return read_methods(catalog_dir())


def current_method() -> RiskMethod:
    """The method new analyses use. The catalog holds one today."""
    return next(iter(methods().values()))


type Treatment = Literal["mitigate", "avoid", "share", "finance", "accept"]
