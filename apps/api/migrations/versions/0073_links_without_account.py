"""Evidence asked for through a link, and the public trust page (#654, #737; ADR-012 am. 18).

- evidence_requests: what is asked, for which control and until when. Updated to replace its link
  and to close it. Named read policy evidence_request_token_read.
- evidence_request_answers: what the person wrote, once. Append-only.
- trust_pages: what an organization picked for its public page, one row each. Named read policy
  trust_page_read, only while it is published.

Revision ID: 0073
Revises: 0072
"""

from typing import Any

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None

REQUESTS = "evidence_requests"
ANSWERS = "evidence_request_answers"
PAGES = "trust_pages"
LISTS = {"frameworks": 20, "certificates": 20, "policies": 100, "controls": 200}
POLICIES = (
    "CREATE POLICY evidence_request_token_read ON evidence_requests FOR SELECT"
    " USING (token_sha256 = app_setting_text('app.evidence_request_token_sha256'))",
    "CREATE POLICY trust_page_read ON trust_pages FOR SELECT"
    " USING (published AND address = app_setting_text('app.trust_address'))",
)


def _organization(table: str) -> list[Any]:
    return [
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
    ]


def _identified(table: str) -> list[Any]:
    return [
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{table}_organization_id_id")),
    ]


def _now(column: str) -> "sa.Column[Any]":
    return sa.Column(
        column, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    op.create_table(
        REQUESTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("control_key", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=False),
        sa.Column("token_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        _now("created_at"),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        *_organization(REQUESTS),
        *_identified(REQUESTS),
        sa.ForeignKeyConstraint(
            ["organization_id", "evidence_id"],
            ["evidence.organization_id", "evidence.id"],
            name=op.f("fk_evidence_requests_organization_id_evidence_id_evidence"),
            ondelete="RESTRICT",
        ),
        _check(REQUESTS, "title_length", "length(btrim(title)) BETWEEN 1 AND 200"),
        _check(REQUESTS, "detail_length", "length(detail) <= 2000"),
        _check(REQUESTS, "token_format", "token_sha256 ~ '^[0-9a-f]{64}$'"),
        _check(REQUESTS, "outcome", "outcome IN ('accepted', 'discarded')"),
        _check(REQUESTS, "closed", "num_nulls(outcome, closed_at, closed_by) IN (0, 3)"),
        _check(
            REQUESTS,
            "accepted_as_evidence",
            "(outcome IS NOT DISTINCT FROM 'accepted') = (evidence_id IS NOT NULL)",
        ),
    )
    op.create_index(op.f("ix_evidence_requests_token_sha256"), REQUESTS, ["token_sha256"])
    op.create_table(
        ANSWERS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("reference_url", sa.Text(), nullable=True),
        _now("answered_at"),
        *_organization(ANSWERS),
        *_identified(ANSWERS),
        sa.UniqueConstraint(
            "organization_id",
            "request_id",
            name=op.f("uq_evidence_request_answers_organization_id_request_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "request_id"],
            ["evidence_requests.organization_id", "evidence_requests.id"],
            name=op.f("fk_evidence_request_answers_organization_id_request_id_evidence_requests"),
            ondelete="RESTRICT",
        ),
        _check(ANSWERS, "name_length", "length(btrim(full_name)) BETWEEN 1 AND 200"),
        _check(ANSWERS, "email_length", "length(email) BETWEEN 3 AND 320"),
        _check(ANSWERS, "statement_length", "length(btrim(statement)) BETWEEN 1 AND 4000"),
        _check(
            ANSWERS,
            "reference_https",
            "left(reference_url, 8) = 'https://' AND length(reference_url) <= 2000",
        ),
    )
    op.create_table(
        PAGES,
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("published", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("intro", sa.Text(), server_default="", nullable=False),
        sa.Column("contact_email", sa.Text(), server_default="", nullable=False),
        *(sa.Column(name, postgresql.JSONB(), nullable=False) for name in LISTS),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        *_organization(PAGES),
        sa.PrimaryKeyConstraint("organization_id", name=op.f("pk_trust_pages")),
        _check(PAGES, "address_format", "address ~ '^[A-Za-z0-9_-]{22}$'"),
        _check(PAGES, "intro_length", "length(intro) <= 2000"),
        _check(PAGES, "contact_length", "length(contact_email) <= 320"),
        *(
            _check(
                PAGES,
                f"{name}_count",
                f"CASE WHEN jsonb_typeof({name}) = 'array'"
                f" THEN jsonb_array_length({name}) <= {most} ELSE false END",
            )
            for name, most in LISTS.items()
        ),
    )
    op.create_index(op.f("ix_trust_pages_address"), PAGES, ["address"])
    for table, privileges in (
        (REQUESTS, ("SELECT", "INSERT", "UPDATE")),
        (ANSWERS, ("SELECT", "INSERT")),
        (PAGES, ("SELECT", "INSERT", "UPDATE")),
    ):
        op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, *privileges))
    for policy in POLICIES:
        op.execute(policy)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
