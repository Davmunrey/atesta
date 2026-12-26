"""The register of AI systems (ai-systems spec, issue 878): each system, its versions and what an
administrator decided about it, all append-only with the standard RLS policy; and a person in
charge of each system, as of any other record.

Revision ID: 0091
Revises: 0090
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None


RECORD_KINDS = (
    "record_kind IN ('policy', 'access_review', 'training', 'supplier', 'internal_audit',"
    " 'continuity', 'risk_analysis', 'incident', 'meeting', 'privacy_request',"
    " 'processing_activity', 'client_questionnaire', 'ai_system')"
)


def _tenant_table(name: str, *columns: sa.schema.SchemaItem) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Uuid(), nullable=False),
        *columns,
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{name}_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{name}_organization_id_id")),
    )
    op.create_index(op.f(f"ix_{name}_organization_id"), name, ["organization_id"])
    for statement in rls_v1.tenant_rls(name):
        op.execute(statement)
    op.execute(rls_v1.grant(name, "SELECT", "INSERT"))  # append-only


def _text(name: str) -> sa.Column[str]:
    return sa.Column(name, sa.Text(), server_default="", nullable=False)


def _keys(name: str) -> sa.Column[list[str]]:
    empty = sa.text("'{}'::text[]")
    return sa.Column(name, postgresql.ARRAY(sa.Text()), server_default=empty, nullable=False)


def _at(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _filled(table: str, column: str, limit: int) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        f"length(btrim({column})) BETWEEN 1 AND {limit}", name=op.f(f"ck_{table}_{column}_length")
    )


def _short(table: str, column: str, limit: int) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        f"length({column}) <= {limit}", name=op.f(f"ck_{table}_{column}_length")
    )


def upgrade() -> None:
    _tenant_table(
        "ai_systems", sa.Column("created_by", sa.Uuid(), nullable=False), _at("created_at")
    )
    versions = "ai_system_versions"
    _tenant_table(
        versions,
        sa.Column("system_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        _keys("roles"),
        sa.Column("supplier_id", sa.Uuid(), nullable=True),
        _text("model"),
        _text("data"),
        sa.Column("personal_data", sa.Boolean(), nullable=True),
        _text("people"),
        _text("owner"),
        _text("oversight"),
        sa.Column("started_on", sa.Date(), nullable=True),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        _at("recorded_at"),
        _filled(versions, "name", 200),
        _filled(versions, "purpose", 2000),
        _short(versions, "model", 200),
        _short(versions, "data", 2000),
        _short(versions, "people", 1000),
        _short(versions, "owner", 200),
        _short(versions, "oversight", 1000),
        sa.CheckConstraint(
            "ended_on IS NULL OR started_on IS NULL OR ended_on >= started_on",
            name=op.f("ck_ai_system_versions_dates_in_order"),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "system_id",
            "id",
            name=op.f("uq_ai_system_versions_organization_id_system_id_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "system_id"],
            ["ai_systems.organization_id", "ai_systems.id"],
            name=op.f("fk_ai_system_versions_organization_id_system_id_ai_systems"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_ai_system_versions_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_ai_system_versions_latest", versions, ["organization_id", "system_id", "recorded_at"]
    )
    assessments = "ai_system_assessments"
    _tenant_table(
        assessments,
        sa.Column("system_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        _keys("categories"),
        sa.Column("effects", sa.Text(), nullable=False),
        _text("measures"),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("decided_on", sa.Date(), nullable=False),
        sa.Column("next_review_on", sa.Date(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        _at("recorded_at"),
        _filled(assessments, "effects", 5000),
        _short(assessments, "measures", 5000),
        _filled(assessments, "reasoning", 2000),
        sa.CheckConstraint(
            "outcome IN ('proceed', 'stop')", name=op.f("ck_ai_system_assessments_outcome")
        ),
        sa.CheckConstraint(
            "next_review_on IS NULL OR next_review_on > decided_on",
            name=op.f("ck_ai_system_assessments_dates_in_order"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "system_id", "version_id"],
            [
                "ai_system_versions.organization_id",
                "ai_system_versions.system_id",
                "ai_system_versions.id",
            ],
            name=op.f(
                "fk_ai_system_assessments_organization_id_system_id_version_id_ai_system_versions"
            ),
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_ai_system_assessments_latest",
        assessments,
        ["organization_id", "system_id", "recorded_at"],
    )
    op.drop_constraint(op.f("ck_record_owners_record_kind"), "record_owners", type_="check")
    op.create_check_constraint(op.f("ck_record_owners_record_kind"), "record_owners", RECORD_KINDS)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
