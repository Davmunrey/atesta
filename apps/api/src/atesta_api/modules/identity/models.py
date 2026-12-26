"""Identity tables (identity-auth spec). Private to the identity module."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from atesta_api.platform.db import Base, TenantMixin


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    AUDITOR = "auditor"  # read-only and time-boxed (rbac spec)


_ROLES = "role IN ('owner', 'admin', 'member', 'auditor')"


def _now(onupdate: bool = False) -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now() if onupdate else None,
    )


class User(Base):
    """Global identity (ADR-012). Identity is cognito_sub; email is a cache of the provider.

    cognito_sub is Cognito's subject, or `microsoft:<tid>:<oid>` or `google:<sub>` (ADR-019).
    """

    __tablename__ = "users"
    __table_args__ = (Index("ix_users_lower_email", text("lower(email)")),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cognito_sub: Mapped[str] = mapped_column(Text, unique=True)
    email: Mapped[str] = mapped_column(Text)
    email_verified: Mapped[bool] = mapped_column(Boolean)
    display_name: Mapped[str | None] = mapped_column(Text)
    # Microsoft and Google sessions that started before this are over (sign-out).
    sessions_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The erasure command deletes the account from then on (account-deletion spec).
    deletion_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now(onupdate=True)


class Membership(TenantMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", "user_id"),
        CheckConstraint(_ROLES, name="role"),
        CheckConstraint(
            "(role = 'auditor') = (access_expires_at IS NOT NULL)", name="auditor_end_date"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    role: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrganizationBrand(TenantMixin, Base):
    """Who prepares the organization's work: name, contact and logo (consultancy-brand spec).

    Append-only; the latest row is current, and one with no name means that it was removed.
    `set_by` has no FK to users (ADR-008)."""

    __tablename__ = "organization_brands"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 80", name="name_length"),
        CheckConstraint("char_length(contact) <= 120", name="contact_length"),
        CheckConstraint("octet_length(logo) <= 100000", name="logo_size"),
        Index("ix_organization_brands_latest", "organization_id", "set_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str | None] = mapped_column(Text)
    contact: Mapped[str] = mapped_column(Text)
    logo: Mapped[bytes | None] = mapped_column(LargeBinary)
    set_by: Mapped[uuid.UUID]
    set_at: Mapped[datetime] = _now()


class Invitation(TenantMixin, Base):
    """token_sha256 is indexed, not unique: tenant unique keys lead with organization_id."""

    __tablename__ = "invitations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint(_ROLES, name="role"),
        CheckConstraint(
            "(role = 'auditor') = (access_expires_on IS NOT NULL)", name="auditor_end_date"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    token_sha256: Mapped[str] = mapped_column(Text, index=True)
    invited_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    access_expires_on: Mapped[date | None] = mapped_column(Date)
    # Whether Grulla emails it (the day's limit, #716), and when it did.
    email_due: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# API key scopes (api-keys-v2 and api-integrators specs). Reads never imply writes; there is no
# default for new keys. New data gets a new scope: adding it to an old one would widen old keys.
READ_SCOPES = (
    "compliance:read",
    "incidents:read",
    "evidence:read",
    "routines:read",
    "reports:read",
    "scans:read",
    "activity:read",
)
WRITE_SCOPES = ("evidence:write", "assessment:propose", "routines:write")
SCOPES = READ_SCOPES + WRITE_SCOPES
_SCOPE_LIST = ", ".join(f"'{s}'" for s in SCOPES)


class ApiToken(TenantMixin, Base):
    """An API key for a customer's own tools and agents (api-keys-v2 spec). Only the SHA-256
    is kept, indexed and not unique: tenant unique keys lead with organization_id.

    A row of kind `oauth` is an agent's grant (mcp-oauth spec): no secret exists, and the
    SHA-256 is of the verified issuer, client id and person (ADR-016 amendment 1)."""

    __tablename__ = "api_tokens"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 100", name="name_length"),
        CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name="token_format"),
        CheckConstraint("length(prefix) = 12", name="prefix_length"),
        CheckConstraint(
            f"cardinality(scopes) >= 1 AND scopes <@ ARRAY[{_SCOPE_LIST}]::text[]",
            name="scopes_known",
        ),
        CheckConstraint("rate_limit_per_minute BETWEEN 1 AND 600", name="rate_limit_range"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        CheckConstraint("(revoked_at IS NULL) = (revoked_by IS NULL)", name="revoked_together"),
        CheckConstraint("kind IN ('key', 'oauth')", name="kind"),
        CheckConstraint(
            "(kind = 'oauth') = (oauth_client_id IS NOT NULL)"
            " AND (oauth_client_id IS NULL OR oauth_client_id ~ '^[A-Za-z0-9_+.-]{1,128}$')",
            name="oauth_client",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text)
    prefix: Mapped[str] = mapped_column(Text)
    token_sha256: Mapped[str] = mapped_column(Text, index=True)
    kind: Mapped[str] = mapped_column(Text, server_default="key")
    oauth_client_id: Mapped[str | None] = mapped_column(Text)
    scopes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{evidence:write}'::text[]")
    )
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, server_default="60")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )


class ApiTokenUsage(TenantMixin, Base):
    """One accepted request of a key (api-keys-v2 spec): the route template and the scope, never
    a body, query or customer content (rule 2). Never updated; deleted once 90 days old (ADR-012
    amendment 9). The rate limit counts these rows."""

    __tablename__ = "api_token_usage"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "token_id"],
            ["api_tokens.organization_id", "api_tokens.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("method IN ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')", name="method"),
        CheckConstraint(
            "route ~ '^/api/v1/[a-z0-9/{}_.-]+$' AND length(route) <= 200", name="route_template"
        ),
        Index(
            "ix_api_token_usage_organization_id_token_id_at", "organization_id", "token_id", "at"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_id: Mapped[uuid.UUID]
    at: Mapped[datetime] = _now()
    method: Mapped[str] = mapped_column(Text)
    route: Mapped[str] = mapped_column(Text)
    scope: Mapped[str | None] = mapped_column(Text)


EMPTIED = "deleted:"  # the subject of a user row that an organization's records still name

# Operator tables (ADR-012 amendments 3 and 8): no RLS, no privilege for atesta_app, no foreign
# key to organizations, so they outlive an erased organization.
STAFF_ROLES = "role IN ('admin', 'billing', 'support')"


class OperatorStaff(Base):
    """Operator-portal staff and their role (ADR-017). The account itself lives in Cognito."""

    __tablename__ = "operator_staff"
    __table_args__ = (CheckConstraint(STAFF_ROLES, name="role"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cognito_sub: Mapped[str] = mapped_column(Text, unique=True)
    email: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# Beside the tables in a receipt's row_counts: stored versions, never table names (issue 690).
FILE_COUNTS = ("files_erased", "files_left")
ACCOUNTS_MARKED = "accounts_marked"  # people left with no organization; `ops.erase` deletes them
NOT_ROWS = (*FILE_COUNTS, ACCOUNTS_MARKED)


class ErasureReceipt(Base):
    """Row counts of an erased organization (organization-closure spec). Written as atesta_owner."""

    __tablename__ = "erasure_receipts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[uuid.UUID]
    closure_requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    erased_at: Mapped[datetime] = _now()
    note: Mapped[str] = mapped_column(Text)
    row_counts: Mapped[dict[str, int]] = mapped_column(JSONB)


class ErasureRequest(Base):
    """An admin's request to erase a closed organization (operator-portal spec, "Erasure").

    A second admin approves within 7 days; a sole admin may approve their own request after 72
    hours (owner answer 3). Only the erasure runner, as atesta_owner, sets executed_at.
    """

    __tablename__ = "erasure_requests"
    __table_args__ = (
        CheckConstraint("(approved_by IS NULL) = (approved_at IS NULL)", name="approved_together"),
        CheckConstraint(
            "(cancelled_by IS NULL) = (cancelled_at IS NULL)", name="cancelled_together"
        ),
        # The receipt comes with the rows; executed_at, once no stored file is left (issue 690).
        CheckConstraint("executed_at IS NULL OR receipt_id IS NOT NULL", name="executed_receipt"),
        CheckConstraint(
            "receipt_id IS NULL OR (approved_at IS NOT NULL AND cancelled_at IS NULL)",
            name="executed_only_approved",
        ),
        CheckConstraint(
            "approved_at IS NULL OR (approved_at >= requested_at"
            " AND approved_at <= requested_at + interval '7 days')",
            name="approval_window",
        ),
        CheckConstraint(
            "approved_by IS NULL OR approved_by <> requested_by"
            " OR approved_at >= requested_at + interval '72 hours'",
            name="second_admin_or_cooling_off",
        ),
        CheckConstraint(
            "approved_at IS NULL OR cancelled_at IS NULL OR approved_at <= cancelled_at",
            name="not_approved_after_cancel",
        ),
        Index(
            "ux_erasure_requests_open",
            "organization_id",
            unique=True,
            postgresql_where=text("cancelled_at IS NULL AND executed_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    requested_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("operator_staff.id", ondelete="RESTRICT")
    )
    requested_at: Mapped[datetime] = _now()
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("operator_staff.id", ondelete="RESTRICT")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("operator_staff.id", ondelete="RESTRICT")
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    receipt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("erasure_receipts.id", ondelete="RESTRICT")
    )


class ErasureCertificate(Base):
    """Whom the erasure command emails once an erasure is complete (customer-experience spec).

    The owners' addresses outlive their organization only here: atesta_owner alone reads them, and
    the row goes once everybody has been emailed, or 30 days after the erasure."""

    __tablename__ = "erasure_certificates"

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("erasure_requests.id", ondelete="RESTRICT"), primary_key=True
    )
    organization_name: Mapped[str] = mapped_column(Text)
    recipients: Mapped[list[str]] = mapped_column(ARRAY(Text))
