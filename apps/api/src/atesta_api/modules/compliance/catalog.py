"""Read and validate repository content without framework-specific branches or network I/O."""

import hashlib
import json
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from atesta_core.applicability import axis_levels
from atesta_core.connectors.definition import Definition, index_definitions

from atesta_api.modules.compliance.catalog_schema import (
    ControlContent,
    Coverage,
    Crosswalk,
    Mappings,
    OfficialForm,
    Pack,
    PackMetadata,
    ReportSet,
    Requirements,
    Transposition,
)


class _UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node: yaml.Node, deep: bool = False) -> dict[Any, Any]:
        if not isinstance(node, yaml.MappingNode):
            raise ValueError("expected a YAML mapping")
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate YAML key")
        return super().construct_mapping(node, deep=deep)


def _yaml(path: Path) -> Any:
    return yaml.load(path.read_text(), Loader=_UniqueLoader)  # noqa: S506 safe loader subclass


def _unique(values: list[str], label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {label}")


@dataclass(frozen=True)
class Catalog:
    packs: list[Pack]
    controls: dict[str, ControlContent]
    engine_version: str
    # {check id: version} of the connector definitions' checks (connector-definitions spec).
    connector_checks: Mapping[str, str] = field(default_factory=dict)

    def used_controls(self, pack: Pack) -> list[ControlContent]:
        keys = set(pack.metadata.attributes.preparation_controls)
        keys.update(m.control_id for m in pack.mappings)
        return [self.controls[key] for key in sorted(keys)]

    def fingerprint(self, pack: Pack) -> str:
        # A pack without an optional record keeps the fingerprint it had before that record existed.
        optional = ("transposition", "crosswalks", "form", "reports")
        absent = {field for field in optional if not getattr(pack, field)}
        content = pack.model_dump(mode="json", exclude=absent)
        # Likewise a requirement with official text: the guide fields came later.
        for requirement in content["requirements"]:
            for name in ("guidance_es", "guidance_en"):
                if requirement["attributes"][name] is None:
                    del requirement["attributes"][name]
        content["metadata"]["attributes"] = pack.metadata.attributes.stored()
        payload = {
            "pack": content,
            "controls": [c.model_dump(mode="json") for c in self.used_controls(pack)],
            "engine_version": self.engine_version,
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode()).hexdigest()


def _connectors(root: Path) -> list[Definition]:
    paths = sorted((root / "connectors").glob("*.yaml"))
    return list(index_definitions((path.stem, _yaml(path)) for path in paths).values())


def read_catalog(root: Path, *, expected_checks: set[str], engine_version: str) -> Catalog:
    controls = [
        ControlContent.model_validate(_yaml(path))
        for path in sorted((root / "controls").glob("*.yaml"))
        if not path.name.startswith("_")
    ]
    _unique([c.id for c in controls], "control")
    # A connector's check names its control, so no list of them is kept by hand.
    named: dict[str, list[str]] = defaultdict(list)
    versions: dict[str, str] = {}
    for definition in _connectors(root):
        for check in definition.checks:
            named[check.control].append(check.id)
            versions[check.id] = definition.version
    if unknown := named.keys() - {c.id for c in controls}:
        raise ValueError(f"a connector names an unknown control: {', '.join(sorted(unknown))}")
    for control in controls:
        _unique(control.prowler_checks, "control check")
        if control.atesta_checks:
            raise ValueError("a connector's check names its control, not the other way round")
        control.atesta_checks = sorted(named[control.id])
        if control.manual and (control.prowler_checks or control.atesta_checks):
            raise ValueError("manual controls cannot contain automated checks")
        if not control.manual and not (control.prowler_checks or control.atesta_checks):
            raise ValueError("automated controls must contain checks")
        if set(control.prowler_checks) - expected_checks:
            raise ValueError(f"unknown pinned scanner check in {control.id}")
    catalog = Catalog([], {c.id: c for c in controls}, engine_version, versions)
    for directory in sorted((root / "frameworks").iterdir()):
        if not directory.is_dir() or directory.name.startswith("_"):
            continue
        metadata = PackMetadata.model_validate(_yaml(directory / "pack.yaml"))
        requirements = Requirements.model_validate(_yaml(directory / "requirements.yaml"))
        mappings = Mappings.model_validate(_yaml(directory / "mappings.yaml"))
        coverage_file = directory / "coverage.yaml"
        coverage = Coverage.model_validate(_yaml(coverage_file)) if coverage_file.exists() else None
        record_file = directory / "transposition.yaml"
        record = Transposition.model_validate(_yaml(record_file)) if record_file.exists() else None
        crosswalk_files = sorted((directory / "crosswalks").glob("*.yaml"))
        crosswalks = [Crosswalk.model_validate(_yaml(path)) for path in crosswalk_files]
        if [c.framework for c in crosswalks] != [path.stem for path in crosswalk_files]:
            raise ValueError("a crosswalk file is named after the pack it relates to")
        form_file = directory / "form.yaml"
        form = OfficialForm.model_validate(_yaml(form_file)["form"]) if form_file.exists() else None
        reports_file = directory / "reports.yaml"
        reports = (
            ReportSet.model_validate(_yaml(reports_file)["reports"])
            if reports_file.exists()
            else None
        )
        pack = Pack(
            metadata=metadata,
            **requirements.model_dump(),
            **mappings.model_dump(),
            coverage=coverage,
            transposition=record,
            crosswalks=crosswalks,
            form=form,
            reports=reports,
        )
        if metadata.id != directory.name:
            raise ValueError("pack id must match its directory")
        if record is not None and record.act not in metadata.source:
            raise ValueError(
                "the transposition record is not for the act named in the pack's source"
            )
        _unique([r.id for r in pack.requirements], "requirement")
        _unique([f"{m.requirement_id}:{m.control_id}" for m in pack.mappings], "mapping")
        _unique(metadata.attributes.preparation_controls, "preparation control")
        if (metadata.attributes.content_state == "template") != (not pack.requirements):
            raise ValueError("only empty packs are templates")
        guides = {r.attributes.guidance_es is not None for r in pack.requirements}
        if guides and guides != {metadata.attributes.content_state == "reference"}:
            raise ValueError("a reference pack holds guides only, and no other pack holds any")
        codes = {r.id for r in pack.requirements}
        _check_coverage(pack, codes)
        if form is not None and {t.requirement for t in form.tables} - codes:
            raise ValueError("a form table names an unknown requirement")
        if reports is not None and (
            {g.requirement for r in reports.reports for g in r.groups} - codes
        ):
            raise ValueError("a report names an unknown requirement")
        mapped: dict[str, list[ControlContent]] = defaultdict(list)
        for mapping in pack.mappings:
            if mapping.requirement_id not in codes or mapping.control_id not in catalog.controls:
                raise ValueError("dangling requirement/control mapping")
            mapped[mapping.requirement_id].append(catalog.controls[mapping.control_id])
        if set(metadata.attributes.preparation_controls) - catalog.controls.keys():
            raise ValueError("unknown preparation control")
        axes = axis_levels(r.attributes.model_dump() for r in pack.requirements)
        terms = {t for axis, d in axes.items() for t in (axis, *d["keys"], *d["levels"])}
        _unique([t.term for t in metadata.attributes.term_labels], "term label")
        if terms - {t.term for t in metadata.attributes.term_labels}:
            raise ValueError(f"scope terms without readable labels in {metadata.id}")
        _check_clocks(pack, codes)
        _check_profiles(pack, codes)
        _check_guide(pack, axes)
        _check_maturity(pack, axes)
        if any(not any(c.manual for c in group) for group in mapped.values()):
            raise ValueError("candidate mappings must retain documentary review")
        catalog.packs.append(pack)
    _unique([p.metadata.id for p in catalog.packs], "framework")
    _check_crosswalks(catalog.packs)
    return catalog


def _check_crosswalks(packs: list[Pack]) -> None:
    """A crosswalk accounts for every requirement of its pack and names real references."""
    codes = {p.metadata.id: {r.id for r in p.requirements} for p in packs}
    for pack in packs:
        own = pack.metadata.id
        for crosswalk in pack.crosswalks:
            other = crosswalk.framework
            if other == own or other not in codes:
                raise ValueError(f"crosswalk of {own} names an unknown pack")
            _unique([row.requirement for row in crosswalk.rows], "crosswalk row")
            if {row.requirement for row in crosswalk.rows} != codes[own]:
                raise ValueError(f"crosswalk to {other} must cover every requirement of {own}")
            if {c for row in crosswalk.rows for c in row.main + row.supporting} - codes[other]:
                raise ValueError(f"crosswalk of {own} names an unknown reference of {other}")


def _check_maturity(pack: Pack, axes: dict[str, dict[str, list[str]]]) -> None:
    """A maturity scale requires a level for every category of a single-valued axis."""
    scale = pack.metadata.attributes.maturity_scale
    if scale is None:
        return
    axis = axes.get(scale.category_axis, {"keys": [], "levels": []})
    if axis["keys"] or set(scale.required_by_category) != set(axis["levels"]):
        raise ValueError(f"maturity scale must cover every category of {scale.category_axis}")


def _check_guide(pack: Pack, axes: dict[str, dict[str, list[str]]]) -> None:
    """A scope guide values keys of a dimension axis and maps its levels to declared categories."""
    guide = pack.metadata.attributes.scope_guide
    if guide is None:
        return
    keys = axes.get(guide.axis, {}).get("keys", [])
    if any(step.key not in keys for step in guide.steps) or not keys:
        raise ValueError(f"scope guide step names what is not a key of {guide.axis}")
    levels = axes[guide.axis]["levels"]
    categories = axes.get(guide.category_axis, {}).get("levels", [])
    if set(guide.category_by_level) - set(levels) or set(guide.category_by_level.values()) - set(
        categories
    ):
        raise ValueError("scope guide category mapping uses undeclared levels or categories")


def _check_profiles(pack: Pack, codes: set[str]) -> None:
    """A scope profile gives a value to every requirement of its pack, and to no other."""
    profiles = pack.metadata.attributes.scope_profiles
    _unique([p.key for p in profiles], "scope profile")
    for profile in profiles:
        if set(profile.levels) != codes:
            raise ValueError(f"scope profile {profile.key} must cover every requirement")
        if set(profile.criteria) - codes:
            raise ValueError(f"scope profile {profile.key} has criteria for unknown requirements")


def _situations(pack: Pack) -> set[str]:
    """The keys of the pack's incident situations; each one follows only an earlier one."""
    seen: set[str] = set()
    for situation in pack.metadata.attributes.incident_situations:
        if situation.key in seen | {"significant", "personal_data", "aware", "classified"}:
            raise ValueError(f"duplicate or reserved incident situation {situation.key}")
        if situation.after is not None and situation.after not in seen:
            raise ValueError(f"incident situation {situation.key} follows an unknown one")
        seen.add(situation.key)
    return seen


def _check_clocks(pack: Pack, codes: set[str]) -> None:
    """A clock serves a requirement of its pack and starts from awareness, an earlier clock or a
    situation the pack names."""
    situations = _situations(pack)
    seen: set[str] = set()
    for clock in pack.metadata.attributes.reporting_clocks:
        if clock.needs not in situations | {"significant", "personal_data"}:
            raise ValueError(f"reporting clock {clock.key} needs an unknown situation")
        if clock.starts not in situations | {"aware", "classified"}:
            raise ValueError(f"reporting clock {clock.key} starts from an unknown situation")
        if set(clock.unless) - situations or clock.needs in clock.unless:
            raise ValueError(f"reporting clock {clock.key} gives way to an unknown situation")
        if clock.after is not None and clock.starts != "aware":
            raise ValueError(f"reporting clock {clock.key} starts from two things")
        if clock.requirement not in codes:
            raise ValueError(f"reporting clock {clock.key} names an unknown requirement")
        if clock.key in seen:
            raise ValueError(f"duplicate reporting clock {clock.key}")
        if clock.after is not None and clock.after not in seen:
            raise ValueError(f"reporting clock {clock.key} starts from an unknown clock")
        seen.add(clock.key)
    for criterion in pack.metadata.attributes.incident_criteria:
        if criterion.requirement is not None and criterion.requirement not in codes:
            raise ValueError(
                f"incident criterion names an unknown requirement: {criterion.requirement}"
            )


def _check_coverage(pack: Pack, codes: set[str]) -> None:
    """Content model v2: a pack with requirements accounts for every unit of its source."""
    if pack.coverage is None:
        if pack.requirements:
            raise ValueError(f"{pack.metadata.id} has requirements but no coverage.yaml")
        return
    _unique([u for e in pack.coverage.entries for u in e.units], "coverage unit")
    named = {r for e in pack.coverage.entries for r in e.requirements}
    if named - codes:
        raise ValueError(f"coverage names unknown requirements in {pack.metadata.id}")
    if codes - named:
        raise ValueError(f"requirements outside any covered unit in {pack.metadata.id}")
