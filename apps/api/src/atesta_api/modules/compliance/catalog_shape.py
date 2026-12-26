"""What the counts need from the catalog (volume-performance spec).

The catalog is global (ADR-012): one read serves every organization of a request.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from atesta_core.applicability import PROFILE, Proposal, axis_levels, profile_proposal, propose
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
    status: str  # `draft` until its content is validated
    groups: tuple[GroupShape, ...]  # the pack's own, in the source's order
    selection: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)  # by code
    profiles: Mapping[str, Mapping[str, str]] = field(default_factory=dict)  # levels, by key

    def excluded(self, scope: Mapping[str, Any] | None) -> frozenset[str]:
        """The requirements the recorded scope proposes as not applicable. A proposal, never a
        decision (ADR-005): the caller leaves out what a person has assessed."""
        if not scope:
            return frozenset()
        profile = scope.get(PROFILE)
        levels = self.profiles.get(profile) if isinstance(profile, str) else None

        def proposal(code: str) -> Proposal:
            if levels is not None:
                return profile_proposal(levels.get(code), str(profile))
            selection = self.selection.get(code, {})
            return propose(
                selection.get("selection_basis"), selection.get("selection_rules", []), scope
            )

        return frozenset(c for c in self.codes if proposal(c).decision == "not_applicable")


def framework_shapes(session: Session, frameworks: Iterable[FrameworkInfo]) -> list[FrameworkShape]:
    """In the order given. A framework without requirements has nothing to count: left out."""
    wanted = list(frameworks)
    keys = [f.key for f in wanted]
    # Only the two attributes that say how a requirement is selected: a pack also carries its
    # official texts there, and reading them all costs more than the counts.
    rows = session.execute(
        select(
            Requirement.framework_key,
            Requirement.code,
            Requirement.attributes["selection_basis"],
            Requirement.attributes["selection_rules"],
        ).where(Requirement.framework_key.in_(keys), Requirement.retired_at.is_(None))
    )
    selection: dict[str, dict[str, Mapping[str, Any]]] = defaultdict(dict)
    for key, code, basis, rules in rows:
        selection[key][code] = {"selection_basis": basis, "selection_rules": rules or []}
    packs = {p.key: p for p in session.scalars(select(Framework).where(Framework.key.in_(keys)))}
    profiles = {
        key: {
            # A measure whose guide gives specific criteria needs a person's judgement: the
            # profile's value alone never sets it aside.
            p["key"]: {c: v for c, v in p["levels"].items() if c not in p.get("criteria", {})}
            for p in pack.attributes.get("scope_profiles") or []
        }
        for key, pack in packs.items()
    }
    groups = {
        key: _group_shapes(pack, set(selection[key]))
        for key, pack in packs.items()
        if key in selection
    }
    return [
        FrameworkShape(
            f.key,
            f.name,
            frozenset(selection[f.key]),
            bool(axis_levels(selection[f.key].values())),
            f.status,
            groups.get(f.key, ()),
            selection[f.key],
            profiles.get(f.key, {}),
        )
        for f in wanted
        if f.key in selection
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
