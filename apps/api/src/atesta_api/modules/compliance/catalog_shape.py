"""What the counts need from the catalog (volume-performance spec).

The catalog is global (ADR-012): one read serves every organization of a request.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from atesta_core.applicability import axis_levels
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import Framework, Requirement
from atesta_api.modules.compliance.register import _groups
from atesta_api.modules.compliance.scoring import FrameworkInfo


@dataclass(frozen=True, slots=True)
class GroupShape:
    prefix: str
    title_es: str
    title_en: str | None
    codes: frozenset[str]  # active requirements; never empty


@dataclass(frozen=True, slots=True)
class FrameworkShape:
    key: str
    name: str
    codes: frozenset[str]  # active requirements; never empty
    has_axes: bool
    groups: tuple[GroupShape, ...]  # the pack's own, in the source's order


def framework_shapes(session: Session, frameworks: Iterable[FrameworkInfo]) -> list[FrameworkShape]:
    """In the order given. A framework without requirements has nothing to count: left out."""
    wanted = list(frameworks)
    # Only the two attributes that say how a requirement is selected: a pack also carries its
    # official texts there, and reading them all costs more than the counts.
    rows = session.execute(
        select(
            Requirement.framework_key,
            Requirement.code,
            Requirement.attributes["selection_basis"],
            Requirement.attributes["selection_rules"],
        ).where(
            Requirement.framework_key.in_([f.key for f in wanted]),
            Requirement.retired_at.is_(None),
        )
    )
    codes: dict[str, set[str]] = defaultdict(set)
    selection: dict[str, list[Mapping[str, object]]] = defaultdict(list)
    for key, code, basis, rules in rows:
        codes[key].add(code)
        selection[key].append({"selection_basis": basis, "selection_rules": rules or []})
    packs = session.scalars(select(Framework).where(Framework.key.in_([f.key for f in wanted])))
    groups = {pack.key: _group_shapes(pack, codes[pack.key]) for pack in packs if pack.key in codes}
    return [
        FrameworkShape(
            f.key,
            f.name,
            frozenset(codes[f.key]),
            bool(axis_levels(selection[f.key])),
            groups.get(f.key, ()),
        )
        for f in wanted
        if f.key in codes
    ]


def _group_shapes(framework: Framework, codes: set[str]) -> tuple[GroupShape, ...]:
    members: dict[str, set[str]] = defaultdict(set)
    for code in codes:
        members[code.rpartition(".")[0] or code].add(code)
    return tuple(
        GroupShape(g.prefix, g.title, g.title_en, frozenset(members[g.prefix]))
        for g in _groups(framework)
        if g.prefix in members
    )
