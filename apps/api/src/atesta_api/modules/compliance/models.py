"""Global, read-only catalog tables (control-model spec, ADR-011, ADR-012).

The YAML in catalog/ is the source of truth; these tables are its projection, written only by
the catalog sync job as atesta_owner. No column, value or code path names a framework (rule 9).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from atesta_api.platform.db import Base, TenantMixin

_EMPTY_ARRAY = text("'{}'::text[]")
_EMPTY_JSON = text("'{}'::jsonb")


def _filled(column: str) -> CheckConstraint:
    return CheckConstraint(f"btrim({column}) <> ''", name=f"{column}_filled")


class _Retirable:
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Framework(_Retirable, Base):
    __tablename__ = "frameworks"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'reviewed', 'released')", name="status"),
        _filled("source"),
    )

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    jurisdiction: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    license_notes: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=_EMPTY_JSON)
    catalog_version: Mapped[str | None] = mapped_column(Text)


class Requirement(_Retirable, Base):
    __tablename__ = "requirements"
    __table_args__ = (PrimaryKeyConstraint("framework_key", "code"), _filled("source"))

    framework_key: Mapped[str] = mapped_column(ForeignKey("frameworks.key", ondelete="RESTRICT"))
    code: Mapped[str] = mapped_column(Text)
    title_es: Mapped[str] = mapped_column(Text)
    title_en: Mapped[str | None] = mapped_column(Text)
    applies_to: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_EMPTY_ARRAY)
    source: Mapped[str] = mapped_column(Text)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=_EMPTY_JSON)


class Control(_Retirable, Base):
    __tablename__ = "controls"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    title_es: Mapped[str] = mapped_column(Text)
    title_en: Mapped[str] = mapped_column(Text)
    description_es: Mapped[str] = mapped_column(Text)
    description_en: Mapped[str] = mapped_column(Text)
    manual: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    remediation_refs: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_EMPTY_ARRAY)


class Check(_Retirable, Base):
    __tablename__ = "checks"
    __table_args__ = (
        PrimaryKeyConstraint("engine", "check_id"),
        CheckConstraint("engine IN ('prowler', 'atesta')", name="engine"),
    )

    engine: Mapped[str] = mapped_column(Text)
    check_id: Mapped[str] = mapped_column(Text)
    engine_version: Mapped[str] = mapped_column(Text)


class ControlCheck(_Retirable, Base):
    __tablename__ = "control_checks"
    __table_args__ = (
        PrimaryKeyConstraint("control_key", "engine", "check_id"),
        ForeignKeyConstraint(
            ["engine", "check_id"], ["checks.engine", "checks.check_id"], ondelete="RESTRICT"
        ),
    )

    control_key: Mapped[str] = mapped_column(ForeignKey("controls.key", ondelete="RESTRICT"))
    engine: Mapped[str] = mapped_column(Text)
    check_id: Mapped[str] = mapped_column(Text)


class Mapping(_Retirable, Base):
    """MF-06: every mapping carries rationale and source; reviewed_by is NULL until signed."""

    __tablename__ = "mappings"
    __table_args__ = (
        PrimaryKeyConstraint("framework_key", "requirement_code", "control_key"),
        ForeignKeyConstraint(
            ["framework_key", "requirement_code"],
            ["requirements.framework_key", "requirements.code"],
            ondelete="RESTRICT",
        ),
        _filled("rationale"),
        _filled("source"),
        CheckConstraint("reviewed_by IS NULL OR btrim(reviewed_by) <> ''", name="reviewed_by"),
    )

    framework_key: Mapped[str] = mapped_column(Text)
    requirement_code: Mapped[str] = mapped_column(Text)
    control_key: Mapped[str] = mapped_column(ForeignKey("controls.key", ondelete="RESTRICT"))
    rationale: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    reviewed_by: Mapped[str | None] = mapped_column(Text)


_LINEAGE = ("organization_id", "framework_key", "scan_id", "scope_key")
_SCOPE_KEY = "COALESCE(scope_id, '00000000-0000-0000-0000-000000000000'::uuid)"


class ScoreSnapshot(TenantMixin, Base):
    """Append-only score of one framework for one scan and scope (FR-08). Corrections supersede."""

    __tablename__ = "score_snapshots"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint(*_LINEAGE, "id", name="uq_score_snapshots_lineage"),
        ForeignKeyConstraint(  # a correction stays in its framework, scan and scope
            [*_LINEAGE, "supersedes_id"],
            [f"score_snapshots.{c}" for c in (*_LINEAGE, "id")],
            name="fk_score_snapshots_lineage",
            ondelete="RESTRICT",
        ),
        CheckConstraint("score IS NULL OR score BETWEEN 0 AND 100", name="score_range"),
        CheckConstraint(
            "passed >= 0 AND failed >= 0 AND manual >= 0 AND not_applicable >= 0", name="counters"
        ),
        CheckConstraint("jsonb_typeof(requirement_results) = 'object'", name="results_object"),
        Index(
            "uq_score_snapshots_one_original",
            "organization_id",
            "framework_key",
            "scan_id",
            "scope_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("supersedes_id IS NULL"),
        ),
        Index(  # one correction per snapshot: a linear chain, retried corrections are no-ops
            "uq_score_snapshots_one_correction",
            "organization_id",
            "supersedes_id",
            unique=True,
            postgresql_where=text("supersedes_id IS NOT NULL"),
        ),
        Index(
            "ix_score_snapshots_trend",
            "organization_id",
            "framework_key",
            "scope_id",
            text("computed_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(ForeignKey("frameworks.key", ondelete="RESTRICT"))
    framework_version: Mapped[str] = mapped_column(Text)
    catalog_version: Mapped[str] = mapped_column(Text)
    scan_id: Mapped[uuid.UUID]
    scope_id: Mapped[uuid.UUID | None]
    scope_key: Mapped[uuid.UUID] = mapped_column(Computed(_SCOPE_KEY, persisted=True))
    applicability: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=_EMPTY_JSON)
    score: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    passed: Mapped[int]
    failed: Mapped[int]
    manual: Mapped[int]
    not_applicable: Mapped[int]
    requirement_results: Mapped[dict[str, str]] = mapped_column(JSONB)
    group_scores: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=_EMPTY_JSON)
    supersedes_id: Mapped[uuid.UUID | None]
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ControlReview(TenantMixin, Base):
    """A human decision on a manual control (manual-control-review spec, ADR-005).

    Append-only: the latest row for a control is its current review. control_key has no FK to
    the global catalog and reviewed_by none to users (ADR-008); both are checked at write time.
    """

    __tablename__ = "control_reviews"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("status IN ('pass', 'fail')", name="status"),
        CheckConstraint("char_length(rationale) BETWEEN 1 AND 2000", name="rationale_length"),
        CheckConstraint("cardinality(evidence_ids) <= 20", name="evidence_ids_bounded"),
        Index(
            "ix_control_reviews_latest",
            "organization_id",
            "control_key",
            text("reviewed_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    control_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    valid_until: Mapped[date] = mapped_column(Date)
    reviewed_by: Mapped[uuid.UUID]
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Evidence the decision cites (#262): ids checked through evidence.api at write time.
    evidence_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), server_default=text("'{}'::uuid[]")
    )


class FrameworkScope(TenantMixin, Base):
    """An organization's selection-axis values for a framework (requirement-register spec).

    Append-only: the latest row for a framework is the current scope. framework_key has no FK to
    the global catalog and decided_by none to users (ADR-008); both are checked at write time.
    """

    __tablename__ = "framework_scopes"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        Index("ix_framework_scopes_latest", "organization_id", "framework_key", "decided_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    axis_values: Mapped[dict[str, Any]] = mapped_column(JSONB)
    decided_by: Mapped[uuid.UUID]
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RequirementAssessment(TenantMixin, Base):
    """The organization's own assessment of one requirement (requirement-register spec).

    Append-only; the latest row per requirement is current. Free text is customer content (rule 2).
    """

    __tablename__ = "requirement_assessments"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("applicability IN ('applies', 'not_applicable')", name="applicability"),
        CheckConstraint(
            "implementation IN ('not_implemented', 'partially_implemented', 'implemented')",
            name="implementation",
        ),
        CheckConstraint("char_length(justification) <= 2000", name="justification_length"),
        CheckConstraint("char_length(performed_by) <= 200", name="performed_by_length"),
        CheckConstraint("char_length(notes) <= 2000", name="notes_length"),
        CheckConstraint("cardinality(evidence_statement_ids) <= 50", name="evidence_count"),
        CheckConstraint(
            "maturity IS NULL OR (applicability = 'applies' AND maturity ~ '^[A-Z0-9]{1,10}$')",
            name="maturity",
        ),
        Index(
            "ix_requirement_assessments_latest",
            "organization_id",
            "framework_key",
            "requirement_code",
            "recorded_at",
            "id",
            postgresql_include=[
                "applicability",
                "implementation",
            ],  # the counts read the index alone
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    requirement_code: Mapped[str] = mapped_column(Text)
    applicability: Mapped[str] = mapped_column(Text)
    implementation: Mapped[str] = mapped_column(Text)
    regularly_reviewed: Mapped[bool] = mapped_column(Boolean)
    justification: Mapped[str] = mapped_column(Text, server_default="")
    performed_by: Mapped[str] = mapped_column(Text, server_default="")
    performed_on: Mapped[date | None] = mapped_column(Date)
    evidence_statement_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), server_default=text("'{}'::uuid[]")
    )
    notes: Mapped[str] = mapped_column(Text, server_default="")
    # A level of the pack's maturity scale, given by a person (status-report-exchange spec).
    maturity: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AssessmentProposal(TenantMixin, Base):
    """An API key's proposed assessment of one measure (mcp-server spec, ADR-005).

    Pending until a person decides; only a confirmation writes requirement_assessments, as that
    person's. Updated only to record the decision. Free text is customer content (rule 2).
    """

    __tablename__ = "assessment_proposals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "assessment_id"],
            ["requirement_assessments.organization_id", "requirement_assessments.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("applicability IN ('applies', 'not_applicable')", name="applicability"),
        CheckConstraint(
            "implementation IN ('not_implemented', 'partially_implemented', 'implemented')",
            name="implementation",
        ),
        CheckConstraint("char_length(justification) <= 2000", name="justification_length"),
        CheckConstraint("char_length(performed_by) <= 200", name="performed_by_length"),
        CheckConstraint("char_length(notes) <= 2000", name="notes_length"),
        CheckConstraint(
            "char_length(btrim(rationale)) BETWEEN 1 AND 2000", name="rationale_length"
        ),
        CheckConstraint("cardinality(evidence_statement_ids) <= 50", name="evidence_count"),
        CheckConstraint("status IN ('pending', 'confirmed', 'rejected')", name="status"),
        CheckConstraint(
            "(status = 'pending') = (decided_by IS NULL)"
            " AND (status = 'pending') = (decided_at IS NULL)",
            name="decided_together",
        ),
        CheckConstraint(
            "(status = 'confirmed') = (assessment_id IS NOT NULL)",
            name="confirmed_names_assessment",
        ),
        Index(
            "uq_assessment_proposals_one_pending",
            "organization_id",
            "framework_key",
            "requirement_code",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    requirement_code: Mapped[str] = mapped_column(Text)
    applicability: Mapped[str] = mapped_column(Text)
    implementation: Mapped[str] = mapped_column(Text)
    regularly_reviewed: Mapped[bool] = mapped_column(Boolean)
    justification: Mapped[str] = mapped_column(Text, server_default="")
    performed_by: Mapped[str] = mapped_column(Text, server_default="")
    performed_on: Mapped[date | None] = mapped_column(Date)
    evidence_statement_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), server_default=text("'{}'::uuid[]")
    )
    notes: Mapped[str] = mapped_column(Text, server_default="")
    rationale: Mapped[str] = mapped_column(Text)
    token_id: Mapped[uuid.UUID]
    proposed_by: Mapped[uuid.UUID]
    proposed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assessment_id: Mapped[uuid.UUID | None]


class AssessmentReview(TenantMixin, Base):
    """The organization's own reviewer's analysis of its self-assessment (requirement-register
    spec). Grulla records it; the customer's own reviewer is the reviewer, never Grulla."""

    __tablename__ = "assessment_reviews"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("char_length(reviewer_name) BETWEEN 1 AND 200", name="reviewer_name"),
        CheckConstraint("char_length(reviewer_role) BETWEEN 1 AND 200", name="reviewer_role"),
        CheckConstraint("char_length(conclusions) BETWEEN 1 AND 4000", name="conclusions"),
        CheckConstraint("char_length(corrective_actions) <= 4000", name="corrective_actions"),
        Index("ix_assessment_reviews_latest", "organization_id", "framework_key", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    reviewer_name: Mapped[str] = mapped_column(Text)
    reviewer_role: Mapped[str] = mapped_column(Text)
    reviewed_on: Mapped[date] = mapped_column(Date)
    conclusions: Mapped[str] = mapped_column(Text)
    corrective_actions: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FrameworkGoal(TenantMixin, Base):
    """Whether the organization follows a framework and when its audit is (home-goals spec).

    Append-only; the latest row per framework is current. No row means it is followed, unless the
    organization chose and the framework was not among those `offered` then (#840).
    """

    __tablename__ = "framework_goals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        Index("ix_framework_goals_latest", "organization_id", "framework_key", "set_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    followed: Mapped[bool]
    audit_on: Mapped[date | None] = mapped_column(Date)
    # What was followed until then, when somebody chose; empty on a row that only sets a date.
    offered: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    set_by: Mapped[uuid.UUID]
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StartAnswer(TenantMixin, Base):
    """One answer to a question of the guided start (guided-start spec, #631).

    Append-only; the latest row per question is current, and no options means it was taken back.
    The answers describe the company: logs and audit metadata carry the question only (rule 2).
    """

    __tablename__ = "start_answers"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("cardinality(options) <= 20", name="options_count"),
        Index("ix_start_answers_latest", "organization_id", "question", "answered_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    question: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str]] = mapped_column(ARRAY(Text))
    answered_by: Mapped[uuid.UUID]
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RequirementAssignment(TenantMixin, Base):
    """Who owns a requirement and by when (insights spec). Append-only; the latest row per
    requirement is current, and a row with no owner clears it. owner_user_id has no FK to users
    (ADR-008); membership is checked at write time through identity.api."""

    __tablename__ = "requirement_assignments"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        Index(
            "ix_requirement_assignments_latest",
            "organization_id",
            "framework_key",
            "requirement_code",
            "assigned_at",
            "id",
            postgresql_include=["owner_user_id", "due_on"],  # the counts read the index alone
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    requirement_code: Mapped[str] = mapped_column(Text)
    owner_user_id: Mapped[uuid.UUID | None]
    due_on: Mapped[date | None] = mapped_column(Date)
    assigned_by: Mapped[uuid.UUID]
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CorrectiveAction(TenantMixin, Base):
    """What a review asks to be corrected (requirement-register spec, "Corrective actions"), what
    is to be done about a risk (risk-register spec), about a control that fails or a test that went
    wrong (linked-records spec), or, with none of them, a task given to a person (work-plan spec).
    Fixed once written; its state is the latest CorrectiveActionUpdate."""

    __tablename__ = "corrective_actions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="title"),
        CheckConstraint("char_length(detail) <= 2000", name="detail"),
        CheckConstraint(
            "num_nonnulls(framework_key, risk_id, control_key, continuity_test_id) <= 1",
            name="one_parent",
        ),
        CheckConstraint(
            "requirement_code IS NULL OR framework_key IS NOT NULL", name="code_of_framework"
        ),
        ForeignKeyConstraint(
            ["organization_id", "risk_id"],
            ["risks.organization_id", "risks.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "continuity_test_id"],
            ["continuity_tests.organization_id", "continuity_tests.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_corrective_actions_framework", "organization_id", "framework_key"),
        Index("ix_corrective_actions_risk", "organization_id", "risk_id"),
        Index("ix_corrective_actions_control", "organization_id", "control_key"),
        Index("ix_corrective_actions_test", "organization_id", "continuity_test_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str | None] = mapped_column(Text)
    risk_id: Mapped[uuid.UUID | None]
    control_key: Mapped[str | None] = mapped_column(Text)  # the control that failed
    continuity_test_id: Mapped[uuid.UUID | None]  # the test that did not work
    requirement_code: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, server_default="")
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CorrectiveActionUpdate(TenantMixin, Base):
    """One change of a corrective action: append-only, the latest row is the current state.
    owner_user_id has no FK to users (ADR-008); membership is checked when it is written."""

    __tablename__ = "corrective_action_updates"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('open', 'done', 'dropped')", name="status"),
        CheckConstraint("char_length(note) <= 2000", name="note"),
        CheckConstraint("status = 'open' OR char_length(note) > 0", name="closed_with_note"),
        CheckConstraint("starts_on <= due_on", name="starts_before_due"),
        Index("ix_corrective_action_updates_latest", "organization_id", "action_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    action_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(Text)
    owner_user_id: Mapped[uuid.UUID | None]
    starts_on: Mapped[date | None] = mapped_column(Date)
    due_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


RECORD_KIND_SQL = (
    "record_kind IN ('policy', 'access_review', 'training', 'supplier', 'internal_audit',"
    " 'continuity', 'risk_analysis', 'incident', 'meeting', 'privacy_request',"
    " 'processing_activity', 'client_questionnaire', 'ai_system')"
)


class RecordOwner(TenantMixin, Base):
    """Who is in charge of a record (work-plan spec). Append-only; the latest row of each record is
    current, and one with no person clears it. The record's existence is checked when it is
    written: it lives in one of several tables. No FK to users (ADR-008)."""

    __tablename__ = "record_owners"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint(RECORD_KIND_SQL, name="record_kind"),
        Index(
            "ix_record_owners_latest", "organization_id", "record_kind", "record_id", "set_at", "id"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    record_kind: Mapped[str] = mapped_column(Text)
    record_id: Mapped[uuid.UUID]
    owner_user_id: Mapped[uuid.UUID | None]
    set_by: Mapped[uuid.UUID]
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditSample(TenantMixin, Base):
    """The measures an external auditor asked about at once, chosen by them or drawn, and why
    (auditor-questions spec, issue 816). Append-only; each measure is a question."""

    __tablename__ = "audit_samples"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(btrim(reason)) BETWEEN 1 AND 2000", name="reason_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    drawn: Mapped[bool]  # by the id, which is the seed; otherwise the auditor chose
    population: Mapped[list[str]] = mapped_column(JSONB)  # what applied that day
    created_by: Mapped[uuid.UUID]  # users.id; no FK (ADR-008)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditQuestion(TenantMixin, Base):
    """What the external auditor asks about one measure (auditor-questions spec). Its text and its
    state are its messages."""

    __tablename__ = "audit_questions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "sample_id"],
            ["audit_samples.organization_id", "audit_samples.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_audit_questions_measure", "organization_id", "framework_key", "requirement_code"),
        Index(
            "uq_audit_questions_sample_measure",
            "organization_id",
            "sample_id",
            "requirement_code",
            unique=True,
            postgresql_where=text("sample_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    requirement_code: Mapped[str] = mapped_column(Text)
    asked_by: Mapped[uuid.UUID]  # users.id; no FK (ADR-008)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sample_id: Mapped[uuid.UUID | None]  # the sample it belongs to, if any


class AuditQuestionMessage(TenantMixin, Base):
    """One turn: the auditor asks or accepts, the organization answers. Append-only; the latest
    turn says who the question waits for."""

    __tablename__ = "audit_question_messages"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "question_id"],
            ["audit_questions.organization_id", "audit_questions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("turn IN ('question', 'answer', 'accepted')", name="turn"),
        CheckConstraint(
            "char_length(body) <= 4000 AND (turn = 'accepted' OR char_length(body) > 0)",
            name="body",
        ),
        CheckConstraint(
            "conclusion IS NULL OR (conclusion IN ('sufficient', 'insufficient')"
            " AND turn = 'accepted' AND char_length(body) > 0)",
            name="conclusion",
        ),
        Index("ix_audit_question_messages_latest", "organization_id", "question_id", "written_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    question_id: Mapped[uuid.UUID]
    turn: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, server_default="")
    conclusion: Mapped[str | None] = mapped_column(Text)  # the auditor's, on a sample
    written_by: Mapped[uuid.UUID]
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Recorded routines (recorded-routines spec, part A). Append-only except a review's closing.


class AccessReview(TenantMixin, Base):
    """An access review: accounts of one system, each decided keep or revoke, then closed."""

    __tablename__ = "access_reviews"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(btrim(system)) BETWEEN 1 AND 200", name="system_length"),
        CheckConstraint("(closed_at IS NULL) = (closed_by IS NULL)", name="closed_together"),
        ForeignKeyConstraint(
            ["organization_id", "reading_id"],
            ["account_readings.organization_id", "account_readings.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("(connection_id IS NULL) = (reading_id IS NULL)", name="reading_together"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # The reading its accounts come from (account-reading spec); None when a person typed them.
    connection_id: Mapped[uuid.UUID | None]
    reading_id: Mapped[uuid.UUID | None]
    title: Mapped[str] = mapped_column(Text)
    system: Mapped[str] = mapped_column(Text)
    due_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None]


class AccessReviewEntry(TenantMixin, Base):
    __tablename__ = "access_review_entries"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "review_id"],
            ["access_reviews.organization_id", "access_reviews.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(account)) BETWEEN 1 AND 320", name="account_length"),
        CheckConstraint("length(detail) <= 200", name="detail_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    review_id: Mapped[uuid.UUID]
    account: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, server_default="")


class AccessReviewDecision(TenantMixin, Base):
    __tablename__ = "access_review_decisions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "entry_id"],
            ["access_review_entries.organization_id", "access_review_entries.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("decision IN ('keep', 'revoke')", name="decision"),
        CheckConstraint("length(note) <= 1000", name="note_length"),
        Index("ix_access_review_decisions_latest", "organization_id", "entry_id", "decided_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID]
    decision: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, server_default="")
    decided_by: Mapped[uuid.UUID]
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AccessRemoval(TenantMixin, Base):
    """What became of an account that a closed review decided to remove. Append-only."""

    __tablename__ = "access_removals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "entry_id"],
            ["access_review_entries.organization_id", "access_review_entries.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("outcome IN ('removed', 'kept')", name="outcome"),
        CheckConstraint("length(btrim(note)) BETWEEN 1 AND 1000", name="note_length"),
        CheckConstraint(
            "left(reference_url, 8) = 'https://' AND length(reference_url) <= 2000",
            name="reference_https",
        ),
        Index("ix_access_removals_latest", "organization_id", "entry_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID]
    outcome: Mapped[str] = mapped_column(Text)
    done_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text)
    reference_url: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AccountReading(TenantMixin, Base):
    """One attempt to read the accounts of a connected system (account-reading spec).

    connection_id and scan_id have no FK: they belong to other modules (ADR-008)."""

    __tablename__ = "account_readings"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "scan_id"),
        CheckConstraint(
            "reason IN ('denied', 'transient', 'unanswered', 'too_many', 'empty', 'unsealed')",
            name="reason",
        ),
        CheckConstraint("total >= 0 AND (reason IS NULL OR total = 0)", name="total"),
        Index("ix_account_readings_latest", "organization_id", "connection_id", "read_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    connection_id: Mapped[uuid.UUID]
    scan_id: Mapped[uuid.UUID]
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)  # why it was not read whole
    total: Mapped[int] = mapped_column(Integer)


class SystemAccount(TenantMixin, Base):
    """An account as its system last listed it. Erased 24 months after it was last seen."""

    __tablename__ = "system_accounts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint(
            "organization_id", "connection_id", "external_id", name="uq_system_accounts_external"
        ),
        CheckConstraint("char_length(external_id) BETWEEN 1 AND 200", name="external_id_length"),
        CheckConstraint("char_length(name) <= 200", name="name_length"),
        CheckConstraint("char_length(email) <= 320", name="email_length"),
        CheckConstraint("first_seen_at <= last_seen_at", name="seen_in_order"),
        Index("ix_system_accounts_email", "organization_id", text("lower(email)")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    connection_id: Mapped[uuid.UUID]
    external_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool | None]  # None: the system does not say
    opened_on: Mapped[date | None] = mapped_column(Date)
    roles: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_EMPTY_ARRAY)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    gone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountChange(TenantMixin, Base):
    """What a reading found different, and what a person said about it, once."""

    __tablename__ = "account_changes"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "account_id"],
            ["system_accounts.organization_id", "system_accounts.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reading_id"],
            ["account_readings.organization_id", "account_readings.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "kind IN ('joined', 'returned', 'left', 'disabled', 'enabled', 'role_gained',"
            " 'role_lost')",
            name="kind",
        ),
        CheckConstraint("outcome IN ('confirmed', 'unexpected')", name="outcome"),
        CheckConstraint(
            "num_nonnulls(outcome, reviewed_by, reviewed_at) IN (0, 3)", name="reviewed_together"
        ),
        CheckConstraint(
            "(outcome IS NOT DISTINCT FROM 'unexpected') = (action_id IS NOT NULL)",
            name="unexpected_has_action",
        ),
        CheckConstraint("settled_at IS NULL OR outcome IS NOT NULL", name="settled_when_reviewed"),
        Index(
            "ix_account_changes_open",
            "organization_id",
            "connection_id",
            postgresql_where=text("outcome IS NULL"),
        ),
        Index("ix_account_changes_account", "organization_id", "account_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    connection_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID]
    reading_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    roles: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_EMPTY_ARRAY)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(Text)
    happened_on: Mapped[date | None] = mapped_column(Date)
    action_id: Mapped[uuid.UUID | None]
    reviewed_by: Mapped[uuid.UUID | None]
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Policy(TenantMixin, Base):
    __tablename__ = "policies"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint(
            "left(location_url, 8) = 'https://' AND length(location_url) <= 2000",
            name="location_https",
        ),
        CheckConstraint("review_months BETWEEN 1 AND 36", name="review_months"),
        CheckConstraint(
            "template_key IS NULL OR template_key ~ '^[a-z][a-z0-9_]{1,63}$'", name="template_key"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text)
    location_url: Mapped[str | None] = mapped_column(Text)  # NULL when written in Grulla
    template_key: Mapped[str | None] = mapped_column(Text)
    review_months: Mapped[int]
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PolicyText(TenantMixin, Base):
    """One saved text of a policy (written-policies spec). Append-only: an edit is the next number,
    so an approval always points at exactly what was read."""

    __tablename__ = "policy_texts"
    __table_args__ = (
        UniqueConstraint("organization_id", "policy_id", "number"),
        ForeignKeyConstraint(
            ["organization_id", "policy_id"],
            ["policies.organization_id", "policies.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("number >= 1", name="number"),
        CheckConstraint("length(body) BETWEEN 1 AND 60001", name="body_length"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        CheckConstraint("length(note) <= 500", name="note_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    policy_id: Mapped[uuid.UUID]
    number: Mapped[int]
    body: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    note: Mapped[str] = mapped_column(Text, server_default="")
    written_by: Mapped[uuid.UUID]
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PolicyRetirement(TenantMixin, Base):
    """A policy taken off the register, once and for good. Append-only."""

    __tablename__ = "policy_retirements"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", "policy_id"),
        ForeignKeyConstraint(
            ["organization_id", "policy_id"],
            ["policies.organization_id", "policies.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(reason)) BETWEEN 1 AND 500", name="reason_length"),
    )

    policy_id: Mapped[uuid.UUID]
    reason: Mapped[str] = mapped_column(Text)
    retired_by: Mapped[uuid.UUID]
    retired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PolicyApproval(TenantMixin, Base):
    __tablename__ = "policy_approvals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "policy_id"],
            ["policies.organization_id", "policies.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "policy_id", "text_number"],
            ["policy_texts.organization_id", "policy_texts.policy_id", "policy_texts.number"],
            name="fk_policy_approvals_text",
            ondelete="RESTRICT",
        ),
        CheckConstraint("text_number IS NULL OR sha256 IS NOT NULL", name="text_hashed"),
        CheckConstraint("length(btrim(version)) BETWEEN 1 AND 50", name="version_length"),
        CheckConstraint("length(btrim(approver_name)) BETWEEN 1 AND 200", name="approver_length"),
        CheckConstraint("sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        Index("ix_policy_approvals_latest", "organization_id", "policy_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    policy_id: Mapped[uuid.UUID]
    version: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(CHAR(64))
    text_number: Mapped[int | None]  # NULL when the policy is a link
    approver_name: Mapped[str] = mapped_column(Text)
    approved_on: Mapped[date] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- Recorded routines, part B: training acknowledgements and incidents.


class TrainingCampaign(TenantMixin, Base):
    """Material people confirm they read through a secret link. The API keeps only the token's
    SHA-256; it is indexed, not unique, because tenant unique keys lead with organization_id."""

    __tablename__ = "training_campaigns"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint(
            "left(material_url, 8) = 'https://' AND length(material_url) <= 2000",
            name="material_https",
        ),
        CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name="token_format"),
        CheckConstraint("(closed_at IS NULL) = (closed_by IS NULL)", name="closed_together"),
        CheckConstraint(
            "CASE WHEN jsonb_typeof(guides) = 'array' AND jsonb_typeof(policies) = 'array'"
            " THEN material_url IS NOT NULL OR jsonb_array_length(guides) > 0"
            " OR jsonb_array_length(policies) > 0 ELSE false END",
            name="has_content",
        ),
        CheckConstraint("jsonb_typeof(teams) = 'array'", name="teams_array"),
        CheckConstraint("remind IN ('never', 'weekly', 'monthly')", name="remind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text)
    material_url: Mapped[str | None] = mapped_column(Text)
    guides: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    # What each policy said when the training was created: {"policy_id", "text_number", "version"}.
    policies: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    addressed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    teams: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    remind: Mapped[str] = mapped_column(Text, server_default="never")
    closes_on: Mapped[date] = mapped_column(Date)
    token_sha256: Mapped[str] = mapped_column(CHAR(64), index=True)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None]


class TrainingPerson(TenantMixin, Base):
    """Someone who works for the organization and has no account (employee-training spec)."""

    __tablename__ = "training_people"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "email"),
        CheckConstraint("length(btrim(full_name)) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("length(email) BETWEEN 3 AND 320", name="email_length"),
        CheckConstraint("length(team) <= 100", name="team_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    team: Mapped[str] = mapped_column(Text, server_default="")
    added_by: Mapped[uuid.UUID]
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TrainingRecipient(TenantMixin, Base):
    """A person a training is for, and when Grulla last wrote to them. The row is what their own
    link names."""

    __tablename__ = "training_recipients"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "campaign_id", "person_id"),
        ForeignKeyConstraint(
            ["organization_id", "campaign_id"],
            ["training_campaigns.organization_id", "training_campaigns.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "person_id"],
            ["training_people.organization_id", "training_people.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("(mails = 0) = (mailed_at IS NULL)", name="mailed_together"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID]
    person_id: Mapped[uuid.UUID]
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    mails: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    mailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TrainingAttempt(TenantMixin, Base):
    """One go at a training's questions: how many were right, never which."""

    __tablename__ = "training_attempts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "campaign_id"],
            ["training_campaigns.organization_id", "training_campaigns.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("correct BETWEEN 0 AND total AND total > 0", name="correct_of_total"),
        CheckConstraint("length(email) BETWEEN 3 AND 320", name="email_length"),
        Index("ix_training_attempts_email", "organization_id", "campaign_id", "email"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID]
    email: Mapped[str] = mapped_column(Text)
    correct: Mapped[int]
    total: Mapped[int]
    passed: Mapped[bool] = mapped_column(Boolean)
    own_link: Mapped[bool] = mapped_column(Boolean)  # else the shared one, open to whoever has it
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EmployeeReportLink(TenantMixin, Base):
    """The link with which anyone in the organization reports something odd. One is open at a time;
    replacing it closes the one before."""

    __tablename__ = "employee_report_links"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("(closed_at IS NULL) = (closed_by IS NULL)", name="closed_together"),
        Index(
            "uq_employee_report_links_open",
            "organization_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None]


class EmployeeReport(TenantMixin, Base):
    """What someone saw, in their words. Their name and contact are theirs to give or not."""

    __tablename__ = "employee_reports"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "link_id"],
            ["employee_report_links.organization_id", "employee_report_links.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(what)) BETWEEN 1 AND 4000", name="what_length"),
        CheckConstraint("length(name) <= 200", name="name_length"),
        CheckConstraint("length(contact) <= 320", name="contact_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    link_id: Mapped[uuid.UUID]
    what: Mapped[str] = mapped_column(Text)
    noticed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    name: Mapped[str] = mapped_column(Text, server_default="")
    contact: Mapped[str] = mapped_column(Text, server_default="")
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EmployeeReportDecision(TenantMixin, Base):
    """What a person decided about a report, once: an incident, or nothing more to do."""

    __tablename__ = "employee_report_decisions"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", "report_id"),
        ForeignKeyConstraint(
            ["organization_id", "report_id"],
            ["employee_reports.organization_id", "employee_reports.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("(incident_id IS NULL) = (length(note) > 0)", name="incident_or_note"),
        CheckConstraint("length(note) <= 1000", name="note_length"),
    )

    report_id: Mapped[uuid.UUID]
    incident_id: Mapped[uuid.UUID | None]
    note: Mapped[str] = mapped_column(Text, server_default="")
    decided_by: Mapped[uuid.UUID]
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TrainingAcknowledgement(TenantMixin, Base):
    __tablename__ = "training_acknowledgements"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint(
            "organization_id",
            "campaign_id",
            "email",
            "own_link",
            name="uq_training_acknowledgements_once",
        ),
        ForeignKeyConstraint(
            ["organization_id", "campaign_id"],
            ["training_campaigns.organization_id", "training_campaigns.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(full_name)) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("length(email) BETWEEN 3 AND 320", name="email_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID]
    full_name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    # False: through the shared link, where whoever answers types the name and the email.
    own_link: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    acknowledged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Incident(TenantMixin, Base):
    """An incident and when the organization became aware of it. Never changed: its history is
    its updates, and its reporting clocks come from framework packs (rule 9)."""

    __tablename__ = "incidents"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text)
    aware_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    significant: Mapped[bool] = mapped_column(Boolean)
    personal_data: Mapped[bool] = mapped_column(Boolean)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IncidentUpdate(TenantMixin, Base):
    """A note, a reporting clock met (once per clock), the classification as significant (once),
    a situation of a framework pack and when it was known (once each),
    the closing (once), or its class and impact under a framework's incident file (latest wins)."""

    __tablename__ = "incident_updates"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "kind IN ('note', 'clock', 'closed', 'classified', 'rated', 'situation')", name="kind"
        ),
        CheckConstraint(
            "num_nonnulls(situation_ref, known_at)"
            " = CASE WHEN kind = 'situation' THEN 2 ELSE 0 END",
            name="situation_for_situation",
        ),
        Index(
            "uq_incident_updates_situation",
            "organization_id",
            "incident_id",
            "situation_ref",
            unique=True,
            postgresql_where=text("situation_ref IS NOT NULL"),
        ),
        CheckConstraint(
            "num_nonnulls(framework_key, incident_class, impact)"
            " = CASE WHEN kind = 'rated' THEN 3 ELSE 0 END",
            name="rating_for_rated",
        ),
        CheckConstraint("(kind = 'clock') = (clock_ref IS NOT NULL)", name="clock_ref_for_clocks"),
        CheckConstraint(
            "(kind = 'classified') = (classified_at IS NOT NULL)",
            name="classified_at_for_classified",
        ),
        CheckConstraint("length(note) <= 2000", name="note_length"),
        Index(
            "uq_incident_updates_clock",
            "organization_id",
            "incident_id",
            "clock_ref",
            unique=True,
            postgresql_where=text("clock_ref IS NOT NULL"),
        ),
        Index(
            "uq_incident_updates_closed",
            "organization_id",
            "incident_id",
            unique=True,
            postgresql_where=text("kind = 'closed'"),
        ),
        Index(
            "uq_incident_updates_classified",
            "organization_id",
            "incident_id",
            unique=True,
            postgresql_where=text("kind = 'classified'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    clock_ref: Mapped[str | None] = mapped_column(Text)
    # When the organization classified the incident as significant (#224); may be backdated.
    classified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # `<framework>:<situation>` and when it was known (incident-situations spec).
    situation_ref: Mapped[str | None] = mapped_column(Text)
    known_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Class and impact, in the framework pack's words (status-report-exchange spec).
    framework_key: Mapped[str | None] = mapped_column(Text)
    incident_class: Mapped[str | None] = mapped_column(Text)
    impact: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


SUPPLIER_CRITICALITIES = ("low", "important", "critical")
SUPPLIER_OUTCOMES = ("acceptable", "with_measures", "not_acceptable")
CONTRACT_TERMS = (
    "service_levels",
    "responsibilities",
    "security_requirements",
    "incident_notice",
    "audit_right",
    "subcontracting",
    "vulnerabilities",
    "continuity",
    "exit",
)


def _sql_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class Supplier(TenantMixin, Base):
    """A supplier's identity (supplier-register spec); what is known of it is in its versions."""

    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_supplier() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "supplier_id"],
        ["suppliers.organization_id", "suppliers.id"],
        ondelete="RESTRICT",
    )


class SupplierVersion(TenantMixin, Base):
    """Append-only: the latest version of a supplier is the current one."""

    __tablename__ = "supplier_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_supplier(),
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("length(btrim(service)) BETWEEN 1 AND 500", name="service_length"),
        CheckConstraint(
            f"criticality IN ({_sql_list(SUPPLIER_CRITICALITIES)})", name="criticality"
        ),
        CheckConstraint("length(data_location) <= 200", name="data_location_length"),
        CheckConstraint("length(subcontractors) <= 1000", name="subcontractors_length"),
        CheckConstraint("length(security_contact) <= 320", name="security_contact_length"),
        CheckConstraint("review_months BETWEEN 1 AND 36", name="review_months"),
        Index("ix_supplier_versions_latest", "organization_id", "supplier_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    supplier_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(Text)
    service: Mapped[str] = mapped_column(Text)
    criticality: Mapped[str] = mapped_column(Text)
    cloud: Mapped[bool] = mapped_column(Boolean)
    personal_data: Mapped[bool] = mapped_column(Boolean)
    data_location: Mapped[str] = mapped_column(Text, server_default="")
    subcontractors: Mapped[str] = mapped_column(Text, server_default="")
    security_contact: Mapped[str] = mapped_column(Text, server_default="")
    review_months: Mapped[int]
    ended_on: Mapped[date | None] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SupplierDocument(TenantMixin, Base):
    """A contract or a certificate. Updated once, to withdraw it."""

    __tablename__ = "supplier_documents"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_supplier(),
        CheckConstraint("kind IN ('contract', 'certificate')", name="kind"),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(scope) <= 1000", name="scope_length"),
        CheckConstraint("length(issuer) <= 200", name="issuer_length"),
        CheckConstraint("kind = 'certificate' OR issuer = ''", name="issuer_for_certificates"),
        CheckConstraint(
            "location_url IS NULL"
            " OR (left(location_url, 8) = 'https://' AND length(location_url) <= 2000)",
            name="location_https",
        ),
        CheckConstraint("expires_on IS NULL OR expires_on >= starts_on", name="dates_in_order"),
        CheckConstraint(f"terms <@ ARRAY[{_sql_list(CONTRACT_TERMS)}]::text[]", name="terms"),
        CheckConstraint("kind = 'contract' OR cardinality(terms) = 0", name="terms_for_contracts"),
        CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)", name="withdrawn_together"
        ),
        Index("ix_supplier_documents_supplier", "organization_id", "supplier_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    supplier_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text, server_default="")
    issuer: Mapped[str] = mapped_column(Text, server_default="")
    location_url: Mapped[str | None] = mapped_column(Text)
    starts_on: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    terms: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_EMPTY_ARRAY)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[uuid.UUID | None]


class LawChangeReview(TenantMixin, Base):
    """Append-only: what a person decided about an amendment in catalog/law_watch.yaml (law-watch
    spec). change_id comes from that file, which no table holds, so there is no foreign key."""

    __tablename__ = "law_change_reviews"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("outcome IN ('no_action', 'action_needed')", name="outcome"),
        CheckConstraint("length(note) <= 2000", name="note_length"),
        CheckConstraint("outcome = 'no_action' OR btrim(note) <> ''", name="note_when_needed"),
        CheckConstraint(
            "(outcome = 'action_needed') = (action_id IS NOT NULL)", name="action_when_needed"
        ),
        ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_law_change_reviews_latest", "organization_id", "change_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    change_id: Mapped[uuid.UUID]
    outcome: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, server_default="")
    action_id: Mapped[uuid.UUID | None]  # the corrective action it opened
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SupplierReview(TenantMixin, Base):
    """Append-only: a person's review of a supplier. Grulla never chooses the outcome (ADR-005)."""

    __tablename__ = "supplier_reviews"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_supplier(),
        CheckConstraint(f"outcome IN ({_sql_list(SUPPLIER_OUTCOMES)})", name="outcome"),
        CheckConstraint("length(btrim(impact)) BETWEEN 1 AND 2000", name="impact_length"),
        CheckConstraint("length(measures) <= 2000", name="measures_length"),
        CheckConstraint(
            "outcome = 'acceptable' OR btrim(measures) <> ''", name="measures_when_needed"
        ),
        Index("ix_supplier_reviews_latest", "organization_id", "supplier_id", "reviewed_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    supplier_id: Mapped[uuid.UUID]
    reviewed_on: Mapped[date] = mapped_column(Date)
    outcome: Mapped[str] = mapped_column(Text)
    impact: Mapped[str] = mapped_column(Text)
    measures: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- Internal audits (internal-audits spec). Append-only except a finding, updated once. --------

FINDING_KINDS = ("major", "minor", "observation")


AUDIT_KINDS = ("internal", "certification", "surveillance", "renewal")


class InternalAudit(TenantMixin, Base):
    """An audit's identity, internal or external (external-audits spec); its plan is in its
    versions and its outcome in its report."""

    __tablename__ = "internal_audits"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint(f"kind IN ({_sql_list(AUDIT_KINDS)})", name="kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(Text, server_default="internal")  # never changes
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_audit() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "audit_id"],
        ["internal_audits.organization_id", "internal_audits.id"],
        ondelete="RESTRICT",
    )


class InternalAuditVersion(TenantMixin, Base):
    """Append-only: the whole plan at one moment; the latest row is the current one."""

    __tablename__ = "internal_audit_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_audit(),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(btrim(scope)) BETWEEN 1 AND 2000", name="scope_length"),
        CheckConstraint("length(btrim(criteria)) BETWEEN 1 AND 2000", name="criteria_length"),
        CheckConstraint("length(auditor) <= 200", name="auditor_length"),
        CheckConstraint("length(cancelled_reason) <= 1000", name="cancelled_reason_length"),
        Index("ix_internal_audit_versions_latest", "organization_id", "audit_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    audit_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text)
    criteria: Mapped[str] = mapped_column(Text)
    frameworks: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_EMPTY_ARRAY)
    auditor: Mapped[str] = mapped_column(Text, server_default="")
    planned_on: Mapped[date] = mapped_column(Date)
    cancelled_reason: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class InternalAuditFinding(TenantMixin, Base):
    """What an audit found. Updated once: to withdraw it, or to name its corrective action."""

    __tablename__ = "internal_audit_findings"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "action_id"),
        _of_audit(),
        ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"kind IN ({_sql_list(FINDING_KINDS)})", name="kind"),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(btrim(detail)) BETWEEN 1 AND 2000", name="detail_length"),
        CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)", name="withdrawn_together"
        ),
        CheckConstraint("withdrawn_at IS NULL OR action_id IS NULL", name="withdrawn_or_actioned"),
        Index("ix_internal_audit_findings_audit", "organization_id", "audit_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    audit_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text)
    action_id: Mapped[uuid.UUID | None]
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[uuid.UUID | None]


class InternalAuditFollowup(TenantMixin, Base):
    """Append-only: the cause of a nonconformity, or a check of whether its correction worked. A
    person states both; the latest of each kind is current (external-audits spec)."""

    __tablename__ = "internal_audit_followups"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "finding_id"],
            ["internal_audit_findings.organization_id", "internal_audit_findings.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("kind IN ('cause', 'check')", name="kind"),
        CheckConstraint("length(btrim(note)) BETWEEN 1 AND 2000", name="note_length"),
        CheckConstraint("(kind = 'check') = (worked IS NOT NULL)", name="check_has_result"),
        Index(
            "ix_internal_audit_followups_finding", "organization_id", "finding_id", "recorded_at"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    finding_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text)
    worked: Mapped[bool | None]
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class InternalAuditReport(TenantMixin, Base):
    """Append-only, one per audit: who audited, why they are independent, and the conclusion.
    A person states it; Grulla never grades an audit or an auditor (ADR-005)."""

    __tablename__ = "internal_audit_reports"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "audit_id"),
        _of_audit(),
        CheckConstraint("length(btrim(auditor)) BETWEEN 1 AND 200", name="auditor_length"),
        CheckConstraint("length(independence) <= 1000", name="independence_length"),
        CheckConstraint("length(btrim(conclusion)) BETWEEN 1 AND 3000", name="conclusion_length"),
        CheckConstraint(
            "report_url IS NULL"
            " OR (left(report_url, 8) = 'https://' AND length(report_url) <= 2000)",
            name="report_https",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    audit_id: Mapped[uuid.UUID]
    finished_on: Mapped[date] = mapped_column(Date)
    auditor: Mapped[str] = mapped_column(Text)
    independence: Mapped[str] = mapped_column(Text)  # empty only for an external audit
    conclusion: Mapped[str] = mapped_column(Text)
    report_url: Mapped[str | None] = mapped_column(Text)
    answers_due_on: Mapped[date | None] = mapped_column(Date)  # external audits only
    certificate_until: Mapped[date | None] = mapped_column(Date)  # external audits only
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- Business continuity (business-continuity spec). Append-only. -------------------------------

IMPACTS = ("none", "low", "moderate", "severe")
CONTINUITY_TESTS = ("restore", "switch", "desk")
TEST_OUTCOMES = ("worked", "with_problems", "failed")
YEAR_MINUTES = 527040  # 366 days


REHEARSAL_KINDS = (
    "unanswered",
    "gap_without_plan",
    "no_evidence",
    "only_words",
    "old_evidence",
    "review_says_no",
    "review_expired",
    "check_fails",
    "accounts_to_remove",
    "accounts_still_listed",
    "training_reach",
    "training_missing",
    "policy_unapproved",
    "policy_review_due",
    "supplier_unreviewed",
    "supplier_review_due",
    "supplier_not_acceptable",
    "supplier_no_contract",
    "supplier_document_expired",
    "continuity_unapproved",
    "continuity_untested",
    "continuity_test_failed",
    "risk_unaccepted",
    "risk_review_due",
    "incident_notice_late",
    "audit_unanswered",
    "one_person",
    "expected",
)


class AuditRehearsal(TenantMixin, Base):
    """A rehearsal of an audit (audit-rehearsal spec): which measures it asked about, and why each.
    Append-only. `seed` names the draw; repeating a sample keeps the seed of the first."""

    __tablename__ = "audit_rehearsals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "repeats_id"],
            ["audit_rehearsals.organization_id", "audit_rehearsals.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("jsonb_typeof(sample) = 'array'", name="sample_array"),
        Index("ix_audit_rehearsals_framework", "organization_id", "framework_key", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    framework_version: Mapped[str] = mapped_column(Text)
    seed: Mapped[uuid.UUID]
    repeats_id: Mapped[uuid.UUID | None]
    # In order: code, reason and whether it was declared done, so its registers were read.
    sample: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    started_by: Mapped[uuid.UUID]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditRehearsalQuestion(TenantMixin, Base):
    """What a rehearsal asks. Fixed when it starts; updated only to answer it and to name the
    corrective action it opened. The answer is what a person says: Grulla does not check it."""

    __tablename__ = "audit_rehearsal_questions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "action_id"),
        UniqueConstraint("organization_id", "rehearsal_id", "position"),
        ForeignKeyConstraint(
            ["organization_id", "rehearsal_id"],
            ["audit_rehearsals.organization_id", "audit_rehearsals.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"kind IN ({_sql_list(REHEARSAL_KINDS)})", name="kind"),
        CheckConstraint("answer IN ('shown', 'missing')", name="answer"),
        CheckConstraint(
            "num_nonnulls(answer, answered_by, answered_at) IN (0, 3)", name="answered_together"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rehearsal_id: Mapped[uuid.UUID]
    position: Mapped[int]
    requirement_code: Mapped[str | None] = mapped_column(Text)  # None: about the whole sample
    kind: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB)
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[uuid.UUID | None]
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    action_id: Mapped[uuid.UUID | None]


class ClientQuestionnaire(TenantMixin, Base):
    """A security questionnaire that a client of the organization sent (client-questionnaires spec).
    Updated: its names, its date and its state. The file is never kept: `file` says what it was
    called, its hash and in which columns the answers go."""

    __tablename__ = "client_questionnaires"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("char_length(client) BETWEEN 1 AND 200", name="client_length"),
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("lang IN ('es', 'en')", name="lang"),
        CheckConstraint("status IN ('open', 'sent', 'dropped')", name="status"),
        CheckConstraint("(status = 'sent') = (sent_on IS NOT NULL)", name="sent_together"),
        CheckConstraint("file IS NULL OR jsonb_typeof(file) = 'object'", name="file_object"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    client: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    due_on: Mapped[date | None]
    lang: Mapped[str] = mapped_column(Text)  # of the texts Grulla proposes
    status: Mapped[str] = mapped_column(Text, server_default="open")
    sent_on: Mapped[date | None]
    file: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClientQuestion(TenantMixin, Base):
    """A question as the client wrote it. Updated only to keep the topic a person chose: NULL is
    the one Grulla recognises, and an empty one is none."""

    __tablename__ = "client_questions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "questionnaire_id", "position"),
        ForeignKeyConstraint(
            ["organization_id", "questionnaire_id"],
            ["client_questionnaires.organization_id", "client_questionnaires.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("char_length(text) BETWEEN 1 AND 4000", name="text_length"),
        CheckConstraint(
            "given_value IN ('yes', 'partly', 'no', 'not_applicable')", name="given_value"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    questionnaire_id: Mapped[uuid.UUID]
    position: Mapped[int]
    section: Mapped[str] = mapped_column(Text, server_default="")
    reference: Mapped[str] = mapped_column(Text, server_default="")  # the client's own number
    text: Mapped[str] = mapped_column(Text)
    place: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))  # sheet, row
    given_value: Mapped[str | None] = mapped_column(Text)  # what the file already answered
    given_text: Mapped[str] = mapped_column(Text, server_default="")
    topic: Mapped[str | None] = mapped_column(Text)


class ClientAnswer(TenantMixin, Base):
    """What a person answered. Append-only; the latest of each question counts."""

    __tablename__ = "client_answers"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "question_id"],
            ["client_questions.organization_id", "client_questions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("value IN ('yes', 'partly', 'no', 'not_applicable')", name="value"),
        CheckConstraint("value IS NOT NULL OR text <> ''", name="says_something"),
        CheckConstraint("char_length(text) <= 4000", name="text_length"),
        Index("ix_client_answers_latest", "organization_id", "question_id", "answered_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    question_id: Mapped[uuid.UUID]
    value: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, server_default="")
    answered_by: Mapped[uuid.UUID]
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class ContinuityService(TenantMixin, Base):
    """A service's identity; its impact analysis and its plan are in its versions."""

    __tablename__ = "continuity_services"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_service_version() -> ForeignKeyConstraint:
    """The version and its service together, so an approval or a test cannot mix two services."""
    return ForeignKeyConstraint(
        ["organization_id", "service_id", "version_id"],
        [
            "continuity_service_versions.organization_id",
            "continuity_service_versions.service_id",
            "continuity_service_versions.id",
        ],
        ondelete="RESTRICT",
    )


class ContinuityServiceVersion(TenantMixin, Base):
    """The impact analysis and the plan at one moment; the latest row is the current one."""

    __tablename__ = "continuity_service_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "service_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "service_id"],
            ["continuity_services.organization_id", "continuity_services.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("length(btrim(purpose)) BETWEEN 1 AND 1000", name="purpose_length"),
        *(
            CheckConstraint(f"{column} IN ({_sql_list(IMPACTS)})", name=column)
            for column in ("impact_4h", "impact_1d", "impact_3d", "impact_1w")
        ),
        CheckConstraint(f"tolerated_minutes BETWEEN 0 AND {YEAR_MINUTES}", name="tolerated"),
        CheckConstraint("rto_minutes BETWEEN 0 AND tolerated_minutes", name="rto"),
        CheckConstraint(f"rpo_minutes BETWEEN 0 AND {YEAR_MINUTES}", name="rpo"),
        CheckConstraint("length(depends_on) <= 2000", name="depends_on_length"),
        CheckConstraint("length(btrim(leader)) BETWEEN 1 AND 200", name="leader_length"),
        CheckConstraint("length(btrim(plan)) BETWEEN 1 AND 4000", name="plan_length"),
        CheckConstraint(
            "plan_url IS NULL OR (left(plan_url, 8) = 'https://' AND length(plan_url) <= 2000)",
            name="plan_https",
        ),
        CheckConstraint("review_months BETWEEN 1 AND 36", name="review_months"),
        CheckConstraint("test_months BETWEEN 1 AND 36", name="test_months"),
        Index(
            "ix_continuity_service_versions_latest", "organization_id", "service_id", "recorded_at"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)
    impact_4h: Mapped[str] = mapped_column(Text)
    impact_1d: Mapped[str] = mapped_column(Text)
    impact_3d: Mapped[str] = mapped_column(Text)
    impact_1w: Mapped[str] = mapped_column(Text)
    tolerated_minutes: Mapped[int]
    rto_minutes: Mapped[int]
    rpo_minutes: Mapped[int]
    depends_on: Mapped[str] = mapped_column(Text, server_default="")
    leader: Mapped[str] = mapped_column(Text)
    plan: Mapped[str] = mapped_column(Text)
    plan_url: Mapped[str | None] = mapped_column(Text)
    review_months: Mapped[int]
    test_months: Mapped[int]
    ended_on: Mapped[date | None] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ContinuityApproval(TenantMixin, Base):
    """Who approved a version of the analysis and the plan; a periodic review approves again."""

    __tablename__ = "continuity_approvals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_service_version(),
        CheckConstraint("length(btrim(approver_name)) BETWEEN 1 AND 200", name="approver_length"),
        Index("ix_continuity_approvals_service", "organization_id", "service_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID]
    version_id: Mapped[uuid.UUID]
    approver_name: Mapped[str] = mapped_column(Text)
    approved_on: Mapped[date] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ContinuityTest(TenantMixin, Base):
    """A test of the plan as it stood then. A person chooses the outcome (ADR-005)."""

    __tablename__ = "continuity_tests"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_service_version(),
        CheckConstraint(f"kind IN ({_sql_list(CONTINUITY_TESTS)})", name="kind"),
        CheckConstraint(f"outcome IN ({_sql_list(TEST_OUTCOMES)})", name="outcome"),
        CheckConstraint("length(btrim(scenario)) BETWEEN 1 AND 2000", name="scenario_length"),
        CheckConstraint(f"recovery_minutes BETWEEN 0 AND {YEAR_MINUTES}", name="recovery"),
        CheckConstraint(f"data_loss_minutes BETWEEN 0 AND {YEAR_MINUTES}", name="data_loss"),
        CheckConstraint(
            "kind = 'desk' OR num_nulls(recovery_minutes, data_loss_minutes) = 0",
            name="measured_unless_desk",
        ),
        CheckConstraint("length(improvements) <= 2000", name="improvements_length"),
        CheckConstraint(
            "outcome = 'worked' OR btrim(improvements) <> ''", name="improvements_when_needed"
        ),
        Index("ix_continuity_tests_latest", "organization_id", "service_id", "tested_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID]
    version_id: Mapped[uuid.UUID]
    tested_on: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(Text)
    scenario: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    recovery_minutes: Mapped[int | None]
    data_loss_minutes: Mapped[int | None]
    improvements: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- The asset inventory and the links between records (linked-records spec). Append-only.

# From what depends on it, or is about it, to what it names.
RECORD_LINKS = {
    "continuity": ("supplier", "asset"),
    "asset": ("supplier", "asset"),
    "incident": ("supplier", "continuity", "asset", "risk"),
}
_LINK_PAIRS = " OR ".join(
    f"(from_kind = '{source}' AND to_kind IN ({_sql_list(targets)}))"
    for source, targets in RECORD_LINKS.items()
)


class Asset(TenantMixin, Base):
    """An asset's identity; what is known of it is in its versions. A risk analysis that takes it
    from here keeps this id in its own revisions."""

    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AssetVersion(TenantMixin, Base):
    """The latest version of an asset is the current one."""

    __tablename__ = "asset_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "asset_id"],
            ["assets.organization_id", "assets.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("length(description) <= 1000", name="description_length"),
        CheckConstraint("length(owner) <= 200", name="owner_length"),
        CheckConstraint("length(location) <= 200", name="location_length"),
        CheckConstraint(
            f"criticality IN ({_sql_list(SUPPLIER_CRITICALITIES)})", name="criticality"
        ),
        Index("ix_asset_versions_latest", "organization_id", "asset_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    asset_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(Text)
    asset_type: Mapped[str] = mapped_column(Text)  # a key of the risk method
    description: Mapped[str] = mapped_column(Text, server_default="")
    owner: Mapped[str] = mapped_column(Text, server_default="")
    location: Mapped[str] = mapped_column(Text, server_default="")
    criticality: Mapped[str | None] = mapped_column(Text)  # None until somebody says it
    ended_on: Mapped[date | None] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AssetReview(TenantMixin, Base):
    """A person reviewed the whole inventory. Grulla counts; the person says it is right."""

    __tablename__ = "asset_reviews"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(btrim(reviewer_name)) BETWEEN 1 AND 200", name="reviewer_length"),
        CheckConstraint("length(note) <= 2000", name="note_length"),
        CheckConstraint("unowned BETWEEN 0 AND in_use", name="counts"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    reviewer_name: Mapped[str] = mapped_column(Text)
    reviewed_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, server_default="")
    in_use: Mapped[int]
    unowned: Mapped[int]
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RecordLink(TenantMixin, Base):
    """One record names another. The latest row of each pair says whether the link stands. The
    records' existence is checked when it is written: they live in several tables, as those of
    RecordOwner do."""

    __tablename__ = "record_links"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint(_LINK_PAIRS, name="kinds"),
        CheckConstraint("from_id <> to_id", name="not_itself"),
        Index(
            "ix_record_links_latest",
            "organization_id",
            "from_kind",
            "from_id",
            "to_kind",
            "to_id",
            "recorded_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    from_kind: Mapped[str] = mapped_column(Text)
    from_id: Mapped[uuid.UUID]
    to_kind: Mapped[str] = mapped_column(Text)
    to_id: Mapped[uuid.UUID]
    removed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- Risk analysis (risk-analysis spec).


class RiskAnalysis(TenantMixin, Base):
    """One analysis under a method. Updated once, to record who accepted the residual risk."""

    __tablename__ = "risk_analyses"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "copied_from"],
            ["risk_analyses.organization_id", "risk_analyses.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(scope) <= 2000", name="scope_length"),
        CheckConstraint(
            "num_nonnulls(approved_at, approved_by, approver_name, accepted_on, review_on)"
            " IN (0, 5)",
            name="approved_together",
        ),
        CheckConstraint("review_on > accepted_on", name="review_after_acceptance"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text, server_default="")
    method: Mapped[str] = mapped_column(Text)
    copied_from: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    approver_name: Mapped[str | None] = mapped_column(Text)
    accepted_on: Mapped[date | None] = mapped_column(Date)
    review_on: Mapped[date | None] = mapped_column(Date)
    approved_by: Mapped[uuid.UUID | None]
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RiskAssetRevision(TenantMixin, Base):
    """The latest revision of an asset wins; a removal is a revision."""

    __tablename__ = "risk_asset_revisions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "analysis_id", "asset_id", "revision"),
        ForeignKeyConstraint(
            ["organization_id", "analysis_id"],
            ["risk_analyses.organization_id", "risk_analyses.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="name_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID]
    asset_id: Mapped[uuid.UUID]
    revision: Mapped[int]
    removed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    name: Mapped[str] = mapped_column(Text)
    asset_type: Mapped[str] = mapped_column(Text)
    owner: Mapped[str] = mapped_column(Text, server_default="")
    values: Mapped[dict[str, str]] = mapped_column(JSONB)  # dimension -> level
    depends_on: Mapped[list[str]] = mapped_column(JSONB)  # asset ids
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RiskThreatRevision(TenantMixin, Base):
    """A threat to an asset, before and after safeguards. The latest revision wins."""

    __tablename__ = "risk_threat_revisions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "analysis_id", "asset_id", "threat", "revision"),
        ForeignKeyConstraint(
            ["organization_id", "analysis_id"],
            ["risk_analyses.organization_id", "risk_analyses.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "treatment IS NULL OR treatment IN ('mitigate', 'avoid', 'share', 'finance', 'accept')",
            name="treatment",
        ),
        CheckConstraint(
            "(residual_likelihood IS NULL) = (residual_degradation IS NULL)",
            name="residual_together",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID]
    asset_id: Mapped[uuid.UUID]
    threat: Mapped[str] = mapped_column(Text)
    revision: Mapped[int]
    removed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    likelihood: Mapped[str] = mapped_column(Text)
    degradation: Mapped[dict[str, str]] = mapped_column(JSONB)  # dimension -> degradation
    safeguards: Mapped[str] = mapped_column(Text, server_default="")
    control_keys: Mapped[list[str]] = mapped_column(JSONB)
    residual_likelihood: Mapped[str | None] = mapped_column(Text)
    residual_degradation: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    treatment: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text, server_default="")
    responsible: Mapped[str] = mapped_column(Text, server_default="")
    due_on: Mapped[date | None] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- Risk register (risk-register spec). Append-only: the latest row is the current one.

RISK_CATEGORIES = ("legal", "financial", "operational", "technology")


class Risk(TenantMixin, Base):
    """A risk's identity; what is known of it is in its versions and evaluations."""

    __tablename__ = "risks"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    supplier_id: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_risk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "risk_id"], ["risks.organization_id", "risks.id"], ondelete="RESTRICT"
    )


class RiskVersion(TenantMixin, Base):
    """owner_user_id has no FK to users (ADR-008); membership is checked when it is written."""

    __tablename__ = "risk_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_risk(),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(description) <= 2000", name="description_length"),
        CheckConstraint(f"category IN ({_sql_list(RISK_CATEGORIES)})", name="category"),
        CheckConstraint("status IN ('open', 'closed')", name="status"),
        CheckConstraint("length(note) <= 2000", name="note_length"),
        CheckConstraint("status = 'open' OR btrim(note) <> ''", name="closed_with_note"),
        Index("ix_risk_versions_latest", "organization_id", "risk_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    risk_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default="")
    category: Mapped[str] = mapped_column(Text)
    owner_user_id: Mapped[uuid.UUID | None]
    control_keys: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_EMPTY_ARRAY)
    status: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RiskEvaluation(TenantMixin, Base):
    """A person's judgement before and after the controls. The levels come from the method's table
    when they are read (ADR-005)."""

    __tablename__ = "risk_evaluations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_risk(),
        CheckConstraint(
            "treatment IN ('mitigate', 'avoid', 'share', 'finance', 'accept')", name="treatment"
        ),
        CheckConstraint("length(rationale) <= 2000", name="rationale_length"),
        CheckConstraint(
            "(treatment = 'accept') = (accepted_by IS NOT NULL)", name="accepted_by_someone"
        ),
        CheckConstraint("length(btrim(accepted_by)) BETWEEN 1 AND 200", name="accepted_by_length"),
        CheckConstraint("review_on > evaluated_on", name="review_after_evaluation"),
        Index("ix_risk_evaluations_latest", "organization_id", "risk_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    risk_id: Mapped[uuid.UUID]
    method: Mapped[str] = mapped_column(Text)
    impact: Mapped[str] = mapped_column(Text)
    likelihood: Mapped[str] = mapped_column(Text)
    residual_impact: Mapped[str] = mapped_column(Text)
    residual_likelihood: Mapped[str] = mapped_column(Text)
    treatment: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text, server_default="")
    accepted_by: Mapped[str | None] = mapped_column(Text)
    evaluated_on: Mapped[date] = mapped_column(Date)
    review_on: Mapped[date] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RiskAppetite(TenantMixin, Base):
    """The highest acceptable residual level per category, as management approved it."""

    __tablename__ = "risk_appetites"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(statement) <= 2000", name="statement_length"),
        CheckConstraint(
            "length(btrim(approver_name)) BETWEEN 1 AND 200", name="approver_name_length"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    method: Mapped[str] = mapped_column(Text)
    limits: Mapped[dict[str, str]] = mapped_column(JSONB)  # category -> risk level
    statement: Mapped[str] = mapped_column(Text, server_default="")
    approver_name: Mapped[str] = mapped_column(Text)
    approved_on: Mapped[date] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- Governance (governance spec). Append-only except a decision, updated once. ------------------

OBJECTIVE_SOURCES = ("manual", "implemented", "assessed")
OBJECTIVE_OUTCOMES = ("achieved", "not_achieved", "dropped")
MEETING_KINDS = ("meeting", "management_review")


class Objective(TenantMixin, Base):
    """An objective's identity; what it is and how it ended are in its versions."""

    __tablename__ = "objectives"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_objective() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "objective_id"],
        ["objectives.organization_id", "objectives.id"],
        ondelete="RESTRICT",
    )


class ObjectiveVersion(TenantMixin, Base):
    """The whole objective at one moment; the latest row is the current one. `source` says who
    gives the value: a person, or the self-assessment of `framework_key`."""

    __tablename__ = "objective_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_objective(),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(btrim(indicator)) BETWEEN 1 AND 300", name="indicator_length"),
        CheckConstraint("length(btrim(unit)) BETWEEN 1 AND 30", name="unit_length"),
        CheckConstraint(f"source IN ({_sql_list(OBJECTIVE_SOURCES)})", name="source"),
        CheckConstraint("(source = 'manual') = (framework_key IS NULL)", name="framework_if_read"),
        CheckConstraint("direction IN ('at_least', 'at_most')", name="direction"),
        CheckConstraint(
            "check_months IS NULL OR (source = 'manual' AND check_months BETWEEN 1 AND 12)",
            name="check_months",
        ),
        CheckConstraint(
            f"outcome IS NULL OR outcome IN ({_sql_list(OBJECTIVE_OUTCOMES)})", name="outcome"
        ),
        CheckConstraint("length(outcome_note) <= 1000", name="outcome_note_length"),
        Index("ix_objective_versions_latest", "organization_id", "objective_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    objective_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(Text)
    indicator: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    framework_key: Mapped[str | None] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(Text)
    target: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    due_on: Mapped[date] = mapped_column(Date)
    owner_user_id: Mapped[uuid.UUID | None]  # users.id; no FK (ADR-008)
    check_months: Mapped[int | None]
    outcome: Mapped[str | None] = mapped_column(Text)  # None while it is open
    outcome_note: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ObjectiveMeasurement(TenantMixin, Base):
    """A value a person gave; for one date, the latest row corrects the earlier ones."""

    __tablename__ = "objective_measurements"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_objective(),
        CheckConstraint("length(note) <= 1000", name="note_length"),
        Index("ix_objective_measurements_latest", "organization_id", "objective_id", "measured_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    objective_id: Mapped[uuid.UUID]
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    measured_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Committee(TenantMixin, Base):
    """A committee's identity; its purpose and members are in its versions."""

    __tablename__ = "committees"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_committee() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "committee_id"],
        ["committees.organization_id", "committees.id"],
        ondelete="RESTRICT",
    )


class CommitteeVersion(TenantMixin, Base):
    """Append-only: the latest version of a committee is the current one."""

    __tablename__ = "committee_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_committee(),
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("length(purpose) <= 2000", name="purpose_length"),
        CheckConstraint("length(btrim(members)) BETWEEN 1 AND 4000", name="members_length"),
        Index("ix_committee_versions_latest", "organization_id", "committee_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    committee_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text, server_default="")
    members: Mapped[str] = mapped_column(Text)  # one per line, as people write them
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Meeting(TenantMixin, Base):
    """A meeting, or a management review, which is a meeting with figures from the records."""

    __tablename__ = "meetings"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint(f"kind IN ({_sql_list(MEETING_KINDS)})", name="kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_meeting() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "meeting_id"],
        ["meetings.organization_id", "meetings.id"],
        ondelete="RESTRICT",
    )


class MeetingVersion(TenantMixin, Base):
    """Append-only: the meeting and its minutes as last saved."""

    __tablename__ = "meeting_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_meeting(),
        _of_committee(),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(attendees) <= 4000", name="attendees_length"),
        CheckConstraint("length(agenda) <= 5000", name="agenda_length"),
        CheckConstraint("length(minutes) <= 20000", name="minutes_length"),
        CheckConstraint("length(context_changes) <= 5000", name="context_changes_length"),
        CheckConstraint("length(feedback) <= 5000", name="feedback_length"),
        CheckConstraint("length(improvements) <= 5000", name="improvements_length"),
        CheckConstraint("length(cancelled_reason) <= 1000", name="cancelled_reason_length"),
        Index("ix_meeting_versions_latest", "organization_id", "meeting_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    meeting_id: Mapped[uuid.UUID]
    committee_id: Mapped[uuid.UUID | None]
    title: Mapped[str] = mapped_column(Text)
    held_on: Mapped[date] = mapped_column(Date)  # the planned date until it is held
    attendees: Mapped[str] = mapped_column(Text, server_default="")
    agenda: Mapped[str] = mapped_column(Text, server_default="")
    minutes: Mapped[str] = mapped_column(Text, server_default="")
    # What a person adds to a management review; empty in any other meeting.
    context_changes: Mapped[str] = mapped_column(Text, server_default="")
    feedback: Mapped[str] = mapped_column(Text, server_default="")
    improvements: Mapped[str] = mapped_column(Text, server_default="")
    cancelled_reason: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class MeetingDecision(TenantMixin, Base):
    """What was decided. Updated once: to withdraw it, or to name its corrective action."""

    __tablename__ = "meeting_decisions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "action_id"),
        _of_meeting(),
        ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(detail) <= 2000", name="detail_length"),
        CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)", name="withdrawn_together"
        ),
        CheckConstraint("withdrawn_at IS NULL OR action_id IS NULL", name="withdrawn_or_actioned"),
        Index("ix_meeting_decisions_meeting", "organization_id", "meeting_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    meeting_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, server_default="")
    action_id: Mapped[uuid.UUID | None]
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[uuid.UUID | None]


class MeetingApproval(TenantMixin, Base):
    """Append-only, one per meeting: who approved the minutes, and for a management review the
    figures it was shown, as they were that day."""

    __tablename__ = "meeting_approvals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "meeting_id"),
        _of_meeting(),
        CheckConstraint("length(btrim(approver_name)) BETWEEN 1 AND 200", name="approver_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    meeting_id: Mapped[uuid.UUID]
    approver_name: Mapped[str] = mapped_column(Text)
    approved_on: Mapped[date] = mapped_column(Date)
    figures: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SupplierQuestionnaire(TenantMixin, Base):
    """A questionnaire's identity (supplier-assessment spec); its content is in its versions."""

    __tablename__ = "supplier_questionnaires"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SupplierQuestionnaireVersion(TenantMixin, Base):
    """Append-only: the latest version is the current one; an assessment keeps its own."""

    __tablename__ = "supplier_questionnaire_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "questionnaire_id"],
            ["supplier_questionnaires.organization_id", "supplier_questionnaires.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(intro) <= 2000", name="intro_length"),
        CheckConstraint(
            "CASE WHEN jsonb_typeof(questions) = 'array'"
            " THEN jsonb_array_length(questions) BETWEEN 1 AND 100 ELSE false END",
            name="questions_count",
        ),
        Index(
            "ix_supplier_questionnaire_versions_latest",
            "organization_id",
            "questionnaire_id",
            "recorded_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    questionnaire_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(Text)
    intro: Mapped[str] = mapped_column(Text, server_default="")
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    retired: Mapped[bool] = mapped_column(Boolean)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SupplierAssessment(TenantMixin, Base):
    """A questionnaire sent to a supplier. Updated only to replace its link or to cancel it."""

    __tablename__ = "supplier_assessments"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_supplier(),
        ForeignKeyConstraint(
            ["organization_id", "version_id"],
            [
                "supplier_questionnaire_versions.organization_id",
                "supplier_questionnaire_versions.id",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name="token_format"),
        CheckConstraint(
            "(cancelled_at IS NULL) = (cancelled_by IS NULL)", name="cancelled_together"
        ),
        Index("ix_supplier_assessments_supplier", "organization_id", "supplier_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    supplier_id: Mapped[uuid.UUID]
    version_id: Mapped[uuid.UUID]
    token_sha256: Mapped[str] = mapped_column(CHAR(64), index=True)
    answer_by: Mapped[date] = mapped_column(Date)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None]


def _of_assessment() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "assessment_id"],
        ["supplier_assessments.organization_id", "supplier_assessments.id"],
        ondelete="RESTRICT",
    )


class SupplierResponse(TenantMixin, Base):
    """What the supplier declared, once and append-only. Untrusted data (rule 5)."""

    __tablename__ = "supplier_responses"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "assessment_id"),
        _of_assessment(),
        CheckConstraint("length(btrim(full_name)) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("length(email) BETWEEN 3 AND 320", name="email_length"),
        CheckConstraint("jsonb_typeof(answers) = 'array'", name="answers_array"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    assessment_id: Mapped[uuid.UUID]
    full_name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    answers: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SupplierEvaluation(TenantMixin, Base):
    """Append-only: the risk computed with a supplier review, and the corrections behind it."""

    __tablename__ = "supplier_evaluations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_assessment(),
        ForeignKeyConstraint(
            ["organization_id", "review_id"],
            ["supplier_reviews.organization_id", "supplier_reviews.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("jsonb_typeof(corrections) = 'array'", name="corrections_array"),
        CheckConstraint(
            f"criticality IN ({_sql_list(SUPPLIER_CRITICALITIES)})", name="criticality"
        ),
        CheckConstraint("exposure BETWEEN 1 AND 4", name="exposure_range"),
        CheckConstraint("gap_percent BETWEEN 0 AND 100", name="gap_percent_range"),
        CheckConstraint("gap_level BETWEEN 1 AND 4", name="gap_level_range"),
        CheckConstraint("score = exposure * gap_level", name="score_product"),
        CheckConstraint("level IN ('low', 'medium', 'high', 'very_high')", name="level"),
        Index("ix_supplier_evaluations_latest", "organization_id", "assessment_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    assessment_id: Mapped[uuid.UUID]
    review_id: Mapped[uuid.UUID]
    corrections: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    method_version: Mapped[int]
    criticality: Mapped[str] = mapped_column(Text)  # the supplier's, when it was evaluated
    personal_data: Mapped[bool] = mapped_column(Boolean)
    exposure: Mapped[int]
    gap_percent: Mapped[float] = mapped_column(Double)
    gap_level: Mapped[int]
    raised_by_essential: Mapped[bool] = mapped_column(Boolean)
    score: Mapped[int]
    level: Mapped[str] = mapped_column(Text)
    contributions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SupplierFollowup(TenantMixin, Base):
    """What is pending from a supplier, fixed once written; its changes are in its updates."""

    __tablename__ = "supplier_followups"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of_supplier(),
        _of_assessment(),
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="title"),
        CheckConstraint("char_length(detail) <= 2000", name="detail"),
        CheckConstraint(
            "question IS NULL OR (assessment_id IS NOT NULL AND question BETWEEN 1 AND 100)",
            name="question_of_assessment",
        ),
        Index("ix_supplier_followups_supplier", "organization_id", "supplier_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    supplier_id: Mapped[uuid.UUID]
    assessment_id: Mapped[uuid.UUID | None]
    question: Mapped[int | None]
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, server_default="")
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SupplierFollowupUpdate(TenantMixin, Base):
    """Append-only: the latest row is the follow-up's current state."""

    __tablename__ = "supplier_followup_updates"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "followup_id"],
            ["supplier_followups.organization_id", "supplier_followups.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('open', 'done', 'dropped')", name="status"),
        CheckConstraint("char_length(note) <= 2000", name="note"),
        CheckConstraint("status = 'open' OR char_length(note) > 0", name="closed_with_note"),
        Index(
            "ix_supplier_followup_updates_latest", "organization_id", "followup_id", "recorded_at"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    followup_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(Text)
    owner_user_id: Mapped[uuid.UUID | None]
    due_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, server_default="")
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# --- Official forms (official-forms spec). Append-only. ----------------------------------------


class FormRow(TenantMixin, Base):
    """A row of an official form (official-forms spec); what it holds is in its versions.

    framework_key has no FK to the global catalog, as in framework_scopes. A row brought in from
    the supplier register keeps which supplier or contract it came from."""

    __tablename__ = "form_rows"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["supplier_documents.organization_id", "supplier_documents.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("num_nonnulls(supplier_id, document_id) <= 1", name="one_origin"),
        Index("ix_form_rows_form", "organization_id", "framework_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    table_code: Mapped[str] = mapped_column(Text)
    supplier_id: Mapped[uuid.UUID | None]
    document_id: Mapped[uuid.UUID | None]
    position: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FormRowVersion(TenantMixin, Base):
    """Append-only: the latest version of a row is the current one, and may say it was removed."""

    __tablename__ = "form_row_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "row_id"],
            ["form_rows.organization_id", "form_rows.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("jsonb_typeof(cells) = 'object'", name="cells_object"),
        Index("ix_form_row_versions_latest", "organization_id", "row_id", "number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    row_id: Mapped[uuid.UUID]
    number: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    cells: Mapped[dict[str, str]] = mapped_column(JSONB)
    removed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AuthorityReport(TenantMixin, Base):
    """A report for an authority (incident-reports spec); its answers are in its versions.

    framework_key has no FK to the global catalog, as in framework_scopes. A report about an
    incident is the only one of its kind for that incident."""

    __tablename__ = "authority_reports"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"],
            ondelete="RESTRICT",
        ),
        Index(
            "uq_authority_reports_incident",
            "organization_id",
            "incident_id",
            "framework_key",
            "report_code",
            unique=True,
            postgresql_where=text("incident_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    framework_key: Mapped[str] = mapped_column(Text)
    report_code: Mapped[str] = mapped_column(Text)
    incident_id: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuthorityReportVersion(TenantMixin, Base):
    """Append-only: the highest number is the current one. Two people who save over the same
    version ask for the same number, and the second is refused."""

    __tablename__ = "authority_report_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "report_id", "number"),
        ForeignKeyConstraint(
            ["organization_id", "report_id"],
            ["authority_reports.organization_id", "authority_reports.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("jsonb_typeof(answers) = 'object'", name="answers_object"),
        CheckConstraint("number > 0", name="number_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID]
    number: Mapped[int] = mapped_column(Integer)
    answers: Mapped[dict[str, str | list[str]]] = mapped_column(JSONB)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


TRUST_LISTS = {"frameworks": 20, "certificates": 20, "policies": 100, "controls": 200}


class TrustPage(TenantMixin, Base):
    """What an organization shows in public (trust-page spec): what an admin picked, one row per
    organization. Whether each thing still holds is worked out on read. The address is public, so
    it is stored as it is; it is indexed, not unique, as every tenant key leads with the
    organization, and has 128 random bits."""

    __tablename__ = "trust_pages"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id"),
        CheckConstraint("address ~ '^[A-Za-z0-9_-]{22}$'", name="address_format"),
        CheckConstraint("length(intro) <= 2000", name="intro_length"),
        CheckConstraint("length(contact_email) <= 320", name="contact_length"),
        *(
            CheckConstraint(
                f"CASE WHEN jsonb_typeof({c}) = 'array' THEN jsonb_array_length({c}) <= {n}"
                " ELSE false END",
                name=f"{c}_count",
            )
            for c, n in TRUST_LISTS.items()
        ),
    )

    address: Mapped[str] = mapped_column(Text, index=True)
    published: Mapped[bool] = mapped_column(server_default=false())
    intro: Mapped[str] = mapped_column(Text, server_default="")
    contact_email: Mapped[str] = mapped_column(Text, server_default="")
    frameworks: Mapped[list[str]] = mapped_column(JSONB)
    certificates: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    policies: Mapped[list[str]] = mapped_column(JSONB)
    controls: Mapped[list[str]] = mapped_column(JSONB)
    version: Mapped[int]
    updated_by: Mapped[uuid.UUID]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
