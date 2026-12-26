"""Public framework register: catalog guidance and recorded observations stay distinct."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from atesta_api.modules.compliance.catalog_schema import (
    Coverage,
    FormTitle,
    PackContext,
    ReportTitles,
    RequirementContext,
    Transposition,
)
from atesta_api.modules.compliance.overview import SnapshotSummary
from atesta_api.modules.compliance.reviews import ReviewOut

type RecordedStatus = Literal["pass", "fail", "manual", "not_applicable"]
type Observation = Literal["pass", "fail", "manual", "not_evaluated", "nothing_to_check"]


class CheckReference(BaseModel):
    engine: str
    check_id: str


class CheckDetail(CheckReference):
    observed_status: Observation | None


class ControlGuide(BaseModel):
    key: str
    title_es: str
    title_en: str
    description_es: str
    description_en: str
    manual: bool
    remediation_refs: list[str]


class PreparationControl(ControlGuide):
    checks: list[CheckReference]


class ControlDetail(ControlGuide):
    mapping_reviewed: bool
    mapping_source: str
    observed_status: Observation | None
    observed_at: datetime | None = None  # the oldest scan behind that status
    checks: list[CheckDetail]
    review: ReviewOut | None = None  # current human review; manual controls only


class RequirementDetail(BaseModel):
    code: str
    title_es: str | None
    title_en: str | None
    source: str | None
    applies_to: list[str]
    in_current_catalog: bool
    status: RecordedStatus | Literal["not_evaluated"]
    controls: list[ControlDetail]
    guidance: RequirementContext | None = None


class FrameworkDetail(BaseModel):
    key: str
    name: str
    version: str
    status: str
    source: str
    license_notes: str | None = None  # whose text it is and on what terms it is shown
    catalog_version: str | None
    catalog_matches_snapshot: bool
    snapshot: SnapshotSummary | None
    requirements: list[RequirementDetail]
    development: bool
    catalog_context: PackContext | None = None
    coverage: Coverage | None = None  # every unit of the official source, covered or excluded
    # National measures notified for the act (nis2-transposition spec): context, never a score.
    transposition: Transposition | None = None
    form: FormTitle | None = None  # tables to fill in for an authority (official-forms spec)
    reports: ReportTitles | None = None  # reports to an authority (incident-reports spec)
    preparation_controls: list[PreparationControl] = Field(default_factory=list)
