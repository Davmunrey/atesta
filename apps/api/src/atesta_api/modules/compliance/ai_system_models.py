"""Tenant tables of the register of AI systems (ai-systems spec). All are append-only: the latest
row is the current one. Keys of `ai_rules.yaml` are checked by the API."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from atesta_api.modules.compliance.privacy_models import _filled, _of, _optional_text, _short
from atesta_api.platform.db import Base, TenantMixin

_NO_TEXTS = text("'{}'::text[]")


class AiSystem(TenantMixin, Base):
    """A system's identity; what is known of it is in its versions."""

    __tablename__ = "ai_systems"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AiSystemVersion(TenantMixin, Base):
    """The latest version of a system is the current one."""

    __tablename__ = "ai_system_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "system_id", "id"),
        _of("system_id", "ai_systems"),
        _of("supplier_id", "suppliers"),
        _filled("name", 200),
        _filled("purpose", 2000),
        _short("model", 200),
        _short("data", 2000),
        _short("people", 1000),
        _short("owner", 200),
        _short("oversight", 1000),
        CheckConstraint(
            "ended_on IS NULL OR started_on IS NULL OR ended_on >= started_on",
            name="dates_in_order",
        ),
        Index("ix_ai_system_versions_latest", "organization_id", "system_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    system_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)
    roles: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_NO_TEXTS)
    supplier_id: Mapped[uuid.UUID | None]
    model: Mapped[str] = _optional_text()
    data: Mapped[str] = _optional_text()
    personal_data: Mapped[bool | None] = mapped_column(Boolean)  # None until somebody says it
    people: Mapped[str] = _optional_text()  # whom it affects
    owner: Mapped[str] = _optional_text()
    oversight: Mapped[str] = _optional_text()  # who can stop it, and how
    started_on: Mapped[date | None] = mapped_column(Date)  # None: planned
    ended_on: Mapped[date | None] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AiSystemAssessment(TenantMixin, Base):
    """What an administrator decided about one version of a system. Grulla decides nothing."""

    __tablename__ = "ai_system_assessments"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "system_id", "version_id"],
            [
                "ai_system_versions.organization_id",
                "ai_system_versions.system_id",
                "ai_system_versions.id",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint("outcome IN ('proceed', 'stop')", name="outcome"),
        CheckConstraint(
            "next_review_on IS NULL OR next_review_on > decided_on", name="dates_in_order"
        ),
        _filled("effects", 5000),
        _short("measures", 5000),
        _filled("reasoning", 2000),
        Index("ix_ai_system_assessments_latest", "organization_id", "system_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    system_id: Mapped[uuid.UUID]
    version_id: Mapped[uuid.UUID]  # the one the person read
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=_NO_TEXTS)
    effects: Mapped[str] = mapped_column(Text)
    measures: Mapped[str] = _optional_text()
    outcome: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    decided_on: Mapped[date] = mapped_column(Date)
    next_review_on: Mapped[date | None] = mapped_column(Date)
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
