"""Qualitative risk analysis by tables (risk-analysis spec). The scales and tables come from a
method's content; this module only looks them up. People enter every judgement (ADR-005)."""

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass

type Levels = Mapping[str, str]  # dimension -> level
type Graph[Id] = Mapping[Id, Iterable[Id]]  # asset -> the assets it depends on


@dataclass(frozen=True, slots=True)
class Tables:
    """Scales run from lowest to highest."""

    levels: tuple[str, ...]
    impact: Mapping[tuple[str, str], str]  # (asset value, degradation) -> impact
    risk: Mapping[tuple[str, str], str]  # (impact, likelihood) -> risk
    risks: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Exposure:
    impact: str
    risk: str


def below[Id: Hashable](depends_on: Graph[Id], start: Id) -> set[Id]:
    """Everything `start` depends on, directly or not. It holds `start` only in a cycle."""
    seen: set[Id] = set()
    pending = list(depends_on.get(start, ()))
    while pending:
        current = pending.pop()
        if current not in seen:
            seen.add(current)
            pending.extend(depends_on.get(current, ()))
    return seen


def has_cycle[Id: Hashable](depends_on: Graph[Id]) -> bool:
    return bool(in_cycles(depends_on))


def in_cycles[Id: Hashable](depends_on: Graph[Id]) -> set[Id]:
    """The assets that end up depending on themselves, in one pass over the links (Kosaraju):
    those that share a strongly connected component, or name themselves."""
    users: dict[Id, list[Id]] = {}
    for node, lowers in depends_on.items():
        for lower in lowers:
            users.setdefault(lower, []).append(node)
    finished: list[Id] = []
    seen: set[Id] = set()
    for root in depends_on:
        if root in seen:
            continue
        seen.add(root)
        path = [(root, iter(depends_on[root]))]
        while path:
            node, lowers_left = path[-1]
            step = next((n for n in lowers_left if n not in seen), None)
            if step is None:
                finished.append(node)
                path.pop()
            else:
                seen.add(step)
                path.append((step, iter(depends_on.get(step, ()))))
    out: set[Id] = set()
    placed: set[Id] = set()
    for root in reversed(finished):
        if root in placed:
            continue
        placed.add(root)
        group, pending = [root], [root]
        while pending:
            for user in users.get(pending.pop(), ()):
                if user not in placed:
                    placed.add(user)
                    group.append(user)
                    pending.append(user)
        if len(group) > 1 or root in users.get(root, ()):
            out.update(group)
    return out


def accumulated[Id: Hashable](
    tables: Tables, values: Mapping[Id, Levels], depends_on: Graph[Id]
) -> dict[Id, dict[str, str]]:
    """Each asset's value per dimension: the highest among its own and those of the assets that
    depend on it."""
    out = {asset: dict(own) for asset, own in values.items()}
    for asset, own in values.items():
        for lower in below(depends_on, asset):
            if lower not in out:
                continue
            for dimension, level in own.items():
                current = out[lower].get(dimension)
                out[lower][dimension] = highest(tables.levels, [level, current]) or level
    return out


def highest(scale: tuple[str, ...], found: Iterable[str | None]) -> str | None:
    return max((level for level in found if level is not None), key=scale.index, default=None)


def exposure(
    tables: Tables, value: Levels, likelihood: str, degradation: Levels
) -> dict[str, Exposure]:
    """Impact and risk per degraded dimension. A dimension in which the asset has no value has
    neither."""
    out: dict[str, Exposure] = {}
    for dimension, degraded in degradation.items():
        if dimension in value:
            impact = tables.impact[value[dimension], degraded]
            out[dimension] = Exposure(impact, tables.risk[impact, likelihood])
    return out


def worst(tables: Tables, found: Mapping[str, Exposure]) -> str | None:
    return highest(tables.risks, (e.risk for e in found.values()))
