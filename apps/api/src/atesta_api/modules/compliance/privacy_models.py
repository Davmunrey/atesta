"""Tenant tables of the privacy registers (privacy-register spec). All are append-only: the
latest row is the current one. Keys of `privacy_rules.yaml` are checked by the API."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from atesta_api.platform.db import Base, TenantMixin

_NO_TEXTS = text("'{}'::text[]")
_NO_IDS = text("'{}'::uuid[]")


def _of(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", column],
        [f"{table}.organization_id", f"{table}.id"],
        ondelete="RESTRICT",
    )


def _filled(column: str, limit: int) -> CheckConstraint:
    return CheckConstraint(
        f"length(btrim({column})) BETWEEN 1 AND {limit}", name=f"{column}_length"
    )


def _short(column: str, limit: int) -> CheckConstraint:
    return CheckConstraint(f"length({column}) <= {limit}", name=f"{column}_length")


def _optional_text() -> Mapped[str]:
    return mapped_column(Text, server_default="")


class _Recorded(TenantMixin):
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PrivacyProfile(_Recorded, Base):
    """Who answers for the record of processing, and how often a person confirms it."""

    __tablename__ = "privacy_profiles"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _filled("controller", 200),
        _filled("contact", 500),
        _short("representative", 500),
        _short("officer", 200),
        _short("officer_contact", 320),
        CheckConstraint("review_months BETWEEN 1 AND 36", name="review_months"),
        Index("ix_privacy_profiles_latest", "organization_id", "recorded_at"),
    )

    controller: Mapped[str] = mapped_column(Text)
    contact: Mapped[str] = mapped_column(Text)
    representative: Mapped[str] = _optional_text()
    officer: Mapped[str] = _optional_text()
    officer_contact: Mapped[str] = _optional_text()
    review_months: Mapped[int]


class ProcessingActivity(TenantMixin, Base):
    """A processing activity's identity; what is known of it is in its versions."""

    __tablename__ = "processing_activities"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProcessingActivityVersion(_Recorded, Base):
    __tablename__ = "processing_activity_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of("activity_id", "processing_activities"),
        CheckConstraint("role IN ('controller', 'joint', 'processor')", name="role"),
        CheckConstraint("role = 'processor' OR legal_basis IS NOT NULL", name="basis_when_needed"),
        CheckConstraint("role = 'controller' OR btrim(others) <> ''", name="others_when_needed"),
        _filled("name", 200),
        _filled("purpose", 2000),
        _short("others", 1000),
        _short("people", 1000),
        _short("data", 2000),
        _short("basis_detail", 1000),
        _short("recipients", 2000),
        _short("transfers", 1000),
        _short("retention", 1000),
        _short("security", 2000),
        Index(
            "ix_processing_activity_versions_latest",
            "organization_id",
            "activity_id",
            "recorded_at",
        ),
    )

    activity_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    others: Mapped[str] = _optional_text()  # the joint controllers, or on whose behalf
    purpose: Mapped[str] = mapped_column(Text)
    people: Mapped[str] = _optional_text()
    data: Mapped[str] = _optional_text()
    special_data: Mapped[bool] = mapped_column(Boolean)
    criminal_data: Mapped[bool] = mapped_column(Boolean)
    legal_basis: Mapped[str | None] = mapped_column(Text)
    basis_detail: Mapped[str] = _optional_text()
    special_basis: Mapped[str | None] = mapped_column(Text)
    recipients: Mapped[str] = _optional_text()
    transfers: Mapped[str] = _optional_text()
    safeguard: Mapped[str | None] = mapped_column(Text)
    retention: Mapped[str] = _optional_text()
    security: Mapped[str] = _optional_text()
    # Suppliers of the register, checked by the API; a supplier is never deleted.
    supplier_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid), server_default=_NO_IDS)
    ended_on: Mapped[date | None] = mapped_column(Date)


class PrivacyReview(_Recorded, Base):
    """A person confirmed that the record of processing is current."""

    __tablename__ = "privacy_reviews"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _short("notes", 2000),
        Index("ix_privacy_reviews_latest", "organization_id", "reviewed_on"),
    )

    reviewed_on: Mapped[date] = mapped_column(Date)
    notes: Mapped[str] = _optional_text()


class ImpactScreening(_Recorded, Base):
    __tablename__ = "impact_screenings"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of("activity_id", "processing_activities"),
        _filled("reasoning", 2000),
        Index("ix_impact_screenings_latest", "organization_id", "activity_id", "recorded_at"),
    )

    activity_id: Mapped[uuid.UUID]
    criteria: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_NO_TEXTS)
    needed: Mapped[bool] = mapped_column(Boolean)
    reasoning: Mapped[str] = mapped_column(Text)


class ImpactAssessment(_Recorded, Base):
    """One saved text of an activity's impact assessment."""

    __tablename__ = "impact_assessments"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of("activity_id", "processing_activities"),
        _filled("description", 5000),
        _filled("necessity", 5000),
        _short("officer_advice", 2000),
        _short("people_views", 2000),
        CheckConstraint(
            "jsonb_typeof(risks) = 'array' AND jsonb_array_length(risks) BETWEEN 1 AND 50",
            name="risks",
        ),
        Index("ix_impact_assessments_latest", "organization_id", "activity_id", "recorded_at"),
    )

    activity_id: Mapped[uuid.UUID]
    description: Mapped[str] = mapped_column(Text)
    necessity: Mapped[str] = mapped_column(Text)
    risks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    officer_advice: Mapped[str] = _optional_text()
    people_views: Mapped[str] = _optional_text()


class ImpactDecision(_Recorded, Base):
    __tablename__ = "impact_decisions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of("assessment_id", "impact_assessments"),
        CheckConstraint("outcome IN ('proceed', 'consult', 'stop')", name="outcome"),
        CheckConstraint(
            "next_review_on IS NULL OR next_review_on > decided_on", name="dates_in_order"
        ),
        _filled("reasoning", 2000),
        Index("ix_impact_decisions_latest", "organization_id", "assessment_id", "recorded_at"),
    )

    assessment_id: Mapped[uuid.UUID]
    outcome: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    decided_on: Mapped[date] = mapped_column(Date)
    next_review_on: Mapped[date | None] = mapped_column(Date)


class PrivacyRequest(_Recorded, Base):
    """A request to exercise a right. It holds a reference, never who the person is."""

    __tablename__ = "privacy_requests"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of("activity_id", "processing_activities"),
        _filled("reference", 100),
        _short("channel", 200),
        CheckConstraint("due_on >= received_on", name="dates_in_order"),
        Index("ix_privacy_requests_received", "organization_id", "received_on"),
    )

    reference: Mapped[str] = mapped_column(Text)
    right: Mapped[str] = mapped_column(Text)
    received_on: Mapped[date] = mapped_column(Date)
    due_on: Mapped[date] = mapped_column(Date)  # before any extension
    channel: Mapped[str] = _optional_text()
    activity_id: Mapped[uuid.UUID | None]


class PrivacyRequestUpdate(_Recorded, Base):
    __tablename__ = "privacy_request_updates"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of("request_id", "privacy_requests"),
        CheckConstraint(
            "kind IN ('note', 'identity_asked', 'identity_confirmed', 'extended', 'answered')",
            name="kind",
        ),
        CheckConstraint("(kind = 'extended') = (due_on IS NOT NULL)", name="extension_has_due"),
        CheckConstraint("(kind = 'answered') = (outcome IS NOT NULL)", name="answer_has_outcome"),
        CheckConstraint(
            "outcome IN ('granted', 'partial', 'refused', 'no_data', 'forwarded')", name="outcome"
        ),
        CheckConstraint(
            "btrim(note) <> '' OR kind IN ('identity_asked', 'identity_confirmed')"
            " OR outcome = 'granted'",
            name="note_when_needed",
        ),
        _short("note", 2000),
        Index("ix_privacy_request_updates_request", "organization_id", "request_id"),
        Index(
            "uq_privacy_request_updates_once",
            "organization_id",
            "request_id",
            "kind",
            unique=True,
            postgresql_where=text("kind IN ('extended', 'answered')"),
        ),
    )

    request_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    happened_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = _optional_text()
    outcome: Mapped[str | None] = mapped_column(Text)
    due_on: Mapped[date | None] = mapped_column(Date)


class IncidentBreach(_Recorded, Base):
    """The personal data breach of an incident, as the organization documents it."""

    __tablename__ = "incident_breaches"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of("incident_id", "incidents"),
        CheckConstraint("role IN ('controller', 'processor')", name="role"),
        CheckConstraint(
            "cardinality(nature) > 0"
            " AND nature <@ ARRAY['confidentiality', 'integrity', 'availability']::text[]",
            name="nature",
        ),
        CheckConstraint("risk IN ('unlikely', 'likely', 'high')", name="risk"),
        CheckConstraint("risk IS NULL OR btrim(risk_reasoning) <> ''", name="risk_has_reasons"),
        CheckConstraint("people_count >= 0 AND records_count >= 0", name="counts"),
        CheckConstraint(
            "people_told_on IS NULL OR not_told_reason IS NULL", name="told_or_excepted"
        ),
        _filled("facts", 2000),
        _short("people", 1000),
        _short("data", 1000),
        _short("consequences", 2000),
        _short("measures", 2000),
        _short("risk_reasoning", 2000),
        Index("ix_incident_breaches_latest", "organization_id", "incident_id", "recorded_at"),
    )

    incident_id: Mapped[uuid.UUID]
    aware_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # else its incident
    role: Mapped[str] = mapped_column(Text)
    nature: Mapped[list[str]] = mapped_column(ARRAY(Text))
    facts: Mapped[str] = mapped_column(Text)
    people: Mapped[str] = _optional_text()
    people_count: Mapped[int | None]
    data: Mapped[str] = _optional_text()
    records_count: Mapped[int | None]
    consequences: Mapped[str] = _optional_text()
    measures: Mapped[str] = _optional_text()
    risk: Mapped[str | None] = mapped_column(Text)
    risk_reasoning: Mapped[str] = _optional_text()
    controller_told_on: Mapped[date | None] = mapped_column(Date)
    people_told_on: Mapped[date | None] = mapped_column(Date)
    not_told_reason: Mapped[str | None] = mapped_column(Text)


class SupplierProcessing(_Recorded, Base):
    """What a supplier is in the processing, and what its contract says about it."""

    __tablename__ = "supplier_processing"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _of("supplier_id", "suppliers"),
        _of("document_id", "supplier_documents"),
        CheckConstraint("role IN ('processor', 'controller', 'joint')", name="role"),
        CheckConstraint("subcontracting IN ('specific', 'general', 'none')", name="subcontracting"),
        CheckConstraint(
            "role = 'processor' OR (cardinality(terms) = 0 AND subcontracting IS NULL)",
            name="terms_for_processors",
        ),
        Index("ix_supplier_processing_latest", "organization_id", "supplier_id", "recorded_at"),
    )

    supplier_id: Mapped[uuid.UUID]
    role: Mapped[str] = mapped_column(Text)
    document_id: Mapped[uuid.UUID | None]
    terms: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_NO_TEXTS)
    subcontracting: Mapped[str | None] = mapped_column(Text)
