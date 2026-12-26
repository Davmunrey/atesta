"""What an organization decided about AI drafts and what each one cost (ai-drafts spec).

Neither table holds a text: what is sent to the model and what it writes are never stored.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from atesta_api.platform.db import Base, TenantMixin


class AiSetting(TenantMixin, Base):
    """Append-only: the latest row says whether drafts are on, and none means off."""

    __tablename__ = "ai_settings"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        Index("ix_ai_settings_latest", "organization_id", "set_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    enabled: Mapped[bool]
    provider: Mapped[str] = mapped_column(Text)  # the one shown when it was decided
    set_by: Mapped[uuid.UUID]
    set_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class AiRequest(TenantMixin, Base):
    """One draft asked for (AI-06). Written before the call with the most it can cost, and updated
    once with what it did; a call that never ended keeps `started` and its reservation."""

    __tablename__ = "ai_requests"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("purpose IN ('policy', 'client_answer', 'audit')", name="purpose"),
        CheckConstraint(
            "state IN ('started', 'answered', 'insufficient', 'rejected', 'failed')", name="state"
        ),
        CheckConstraint("cost_micros >= 0", name="cost"),
        CheckConstraint("(state = 'started') = (settled_at IS NULL)", name="settled"),
        Index("ix_ai_requests_month", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    purpose: Mapped[str] = mapped_column(Text)
    target_id: Mapped[uuid.UUID]  # the policy, the question or the audit
    prompt_version: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    passage_keys: Mapped[list[str]] = mapped_column(ARRAY(Text))  # ids and codes, never a title
    state: Mapped[str] = mapped_column(Text)
    tokens_in: Mapped[int] = mapped_column(Integer, server_default="0")
    tokens_out: Mapped[int] = mapped_column(Integer, server_default="0")
    cost_micros: Mapped[int] = mapped_column(BigInteger)  # millionths of the prices' currency
    requested_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
