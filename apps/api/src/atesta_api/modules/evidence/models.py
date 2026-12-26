"""Evidence tables (control-model spec, NFR-05, ADR-005). Append-only for atesta_app."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from atesta_api.platform.db import Base, TenantMixin

# A stored file always has hash, type and size; scan evidence names its scan; uploads and
# attestations name their human author. The key lives under the tenant's S3 prefix (ADR-004).
EVIDENCE_CHECKS = {
    "kind": "kind IN ('scan_output', 'document', 'attestation')",
    "source_type": "source_type IN ('scan', 'upload', 'user', 'api')",
    "file_described": "num_nulls(storage_key, sha256, media_type, size_bytes) IN (0, 4)",
    "file_required": "kind = 'attestation' OR storage_key IS NOT NULL",
    "sha256_format": "sha256 ~ '^[0-9a-f]{64}$'",
    "size_positive": "size_bytes >= 0",
    "scan_named": "source_type <> 'scan' OR source_id IS NOT NULL",
    "api_named": "source_type <> 'api' OR source_id IS NOT NULL",
    "author_named": "source_type = 'scan' OR created_by IS NOT NULL",
    "storage_key_in_tenant_prefix": (
        "storage_key IS NULL OR (left(storage_key, 37) = organization_id::text || '/'"
        " AND storage_key ~ '^[0-9a-f-]{36}(/[A-Za-z0-9_.-]+)+$'"
        " AND storage_key !~ '(^|/)\\.{1,2}(/|$)')"
    ),
}


class Evidence(TenantMixin, Base):
    __tablename__ = "evidence"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        *(CheckConstraint(sql, name=name) for name, sql in EVIDENCE_CHECKS.items()),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(CHAR(64))
    media_type: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    source_type: Mapped[str] = mapped_column(Text)
    source_id: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID | None]  # users.id; no cross-module FK (ADR-008)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvidenceControl(TenantMixin, Base):
    """One piece of evidence serves every framework mapped to the control (MF-02)."""

    __tablename__ = "evidence_controls"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", "evidence_id", "control_key"),
        ForeignKeyConstraint(
            ["organization_id", "evidence_id"],
            ["evidence.organization_id", "evidence.id"],
            ondelete="RESTRICT",
        ),
    )

    evidence_id: Mapped[uuid.UUID]
    control_key: Mapped[str] = mapped_column(Text)  # validated through compliance.api


SCAN_STATUSES = (
    "no_threats_found",
    "threats_found",
    "unsupported",
    "access_denied",
    "failed",
    "not_scanned",
)


class EvidenceFileScan(TenantMixin, Base):
    """The malware scan result of one uploaded file (evidence-malware-scanning spec). Append-only:
    the first result is final (D4); no row means the file is still pending."""

    __tablename__ = "evidence_file_scans"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", "evidence_id"),
        ForeignKeyConstraint(
            ["organization_id", "evidence_id"],
            ["evidence.organization_id", "evidence.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in SCAN_STATUSES) + ")", name="status"
        ),
        CheckConstraint(
            "object_version IS NULL OR length(object_version) BETWEEN 1 AND 1024",
            name="object_version_length",
        ),
    )

    evidence_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(Text)
    object_version: Mapped[str | None] = mapped_column(Text)  # the S3 version GuardDuty read
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EvidenceStatement(TenantMixin, Base):
    __tablename__ = "evidence_statements"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", "evidence_id"),
        UniqueConstraint("organization_id", "submission_id"),
        ForeignKeyConstraint(
            ["organization_id", "evidence_id"],
            ["evidence.organization_id", "evidence.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(statement)) BETWEEN 1 AND 10000", name="statement_length"),
        CheckConstraint(
            "reference_url IS NULL OR length(reference_url) <= 2048", name="url_length"
        ),
        CheckConstraint("payload_hash ~ '^[0-9a-f]{64}$'", name="payload_hash"),
    )

    evidence_id: Mapped[uuid.UUID]
    submission_id: Mapped[uuid.UUID]
    payload_hash: Mapped[str] = mapped_column(CHAR(64))
    statement: Mapped[str] = mapped_column(Text)
    reference_url: Mapped[str | None] = mapped_column(Text)


class ApiIngestion(TenantMixin, Base):
    """Evidence written through an API token (evidence-ingestion-api spec). Append-only; the
    external id makes a tool's retries idempotent per token. token_id has no FK to the identity
    module's table (ADR-008); it comes from an accepted token."""

    __tablename__ = "api_ingestions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "token_id", "external_id"),
        ForeignKeyConstraint(
            ["organization_id", "evidence_id"],
            ["evidence.organization_id", "evidence.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(source)) BETWEEN 1 AND 50", name="source_length"),
        CheckConstraint(
            "external_id IS NULL OR length(external_id) BETWEEN 1 AND 200",
            name="external_id_length",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_id: Mapped[uuid.UUID]
    evidence_id: Mapped[uuid.UUID]
    source: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EvidenceRequest(TenantMixin, Base):
    """One piece of evidence asked for through a secret link (evidence-requests spec). The API
    keeps only the token's SHA-256; it is indexed, not unique, because tenant unique keys lead with
    organization_id. Updated to replace its link, and once to close it."""

    __tablename__ = "evidence_requests"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "evidence_id"],
            ["evidence.organization_id", "evidence.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("length(detail) <= 2000", name="detail_length"),
        CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name="token_format"),
        CheckConstraint("outcome IN ('accepted', 'discarded')", name="outcome"),
        CheckConstraint("num_nulls(outcome, closed_at, closed_by) IN (0, 3)", name="closed"),
        CheckConstraint(
            "(outcome IS NOT DISTINCT FROM 'accepted') = (evidence_id IS NOT NULL)",
            name="accepted_as_evidence",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    control_key: Mapped[str] = mapped_column(Text)  # validated through compliance.api
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, server_default="")
    expires_on: Mapped[date] = mapped_column(Date)
    token_sha256: Mapped[str] = mapped_column(CHAR(64), index=True)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    outcome: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None]
    evidence_id: Mapped[uuid.UUID | None]


class EvidenceRequestAnswer(TenantMixin, Base):
    """What someone without an account answered, once. Append-only, and not evidence by itself."""

    __tablename__ = "evidence_request_answers"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "request_id"),
        ForeignKeyConstraint(
            ["organization_id", "request_id"],
            ["evidence_requests.organization_id", "evidence_requests.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(btrim(full_name)) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("length(email) BETWEEN 3 AND 320", name="email_length"),
        CheckConstraint("length(btrim(statement)) BETWEEN 1 AND 4000", name="statement_length"),
        CheckConstraint(
            "left(reference_url, 8) = 'https://' AND length(reference_url) <= 2000",
            name="reference_https",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID]
    full_name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    statement: Mapped[str] = mapped_column(Text)
    reference_url: Mapped[str | None] = mapped_column(Text)
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EvidenceRenewal(TenantMixin, Base):
    """When to upload again what was uploaded by hand with a guide (manual-evidence-guides spec).
    Append-only: one row per upload, and one without evidence says that the
    organization stopped uploading it."""

    __tablename__ = "evidence_renewals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "evidence_id"],
            ["evidence.organization_id", "evidence.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("num_nulls(evidence_id, renew_on) IN (0, 2)", name="renewed_or_stopped"),
        CheckConstraint("service ~ '^[a-z][a-z0-9]{1,31}$'", name="service_format"),
        CheckConstraint("document ~ '^[a-z][a-z0-9_]{0,39}$'", name="document_format"),
        Index(
            "ix_evidence_renewals_latest", "organization_id", "service", "document", "recorded_at"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    service: Mapped[str] = mapped_column(Text)  # a file of catalog/by_hand
    document: Mapped[str] = mapped_column(Text)
    evidence_id: Mapped[uuid.UUID | None]
    renew_on: Mapped[date | None] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
