"""Supplier register (supplier-register spec, #548).

Tenant tables with the standard RLS policy. supplier_documents is updated once, to withdraw a
document; the others are append-only.

Revision ID: 0039
Revises: 0038
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

APPEND_ONLY = ("suppliers", "supplier_versions", "supplier_reviews")

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_suppliers_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suppliers")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_suppliers_organization_id_id")),
    )
    op.create_index(
        op.f("ix_suppliers_organization_id"), "suppliers", ["organization_id"], unique=False
    )
    op.create_table(
        "supplier_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), server_default="", nullable=False),
        sa.Column("issuer", sa.Text(), server_default="", nullable=False),
        sa.Column("location_url", sa.Text(), nullable=True),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column(
            "terms",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_by", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind = 'certificate' OR issuer = ''",
            name=op.f("ck_supplier_documents_issuer_for_certificates"),
        ),
        sa.CheckConstraint(
            "kind = 'contract' OR cardinality(terms) = 0",
            name=op.f("ck_supplier_documents_terms_for_contracts"),
        ),
        sa.CheckConstraint(
            "kind IN ('contract', 'certificate')", name=op.f("ck_supplier_documents_kind")
        ),
        sa.CheckConstraint(
            "location_url IS NULL"
            " OR (left(location_url, 8) = 'https://' AND length(location_url) <= 2000)",
            name=op.f("ck_supplier_documents_location_https"),
        ),
        sa.CheckConstraint(
            "terms <@ ARRAY['service_levels', 'responsibilities', 'security_requirements',"
            " 'incident_notice', 'audit_right', 'subcontracting', 'vulnerabilities', 'continuity',"
            " 'exit']::text[]",
            name=op.f("ck_supplier_documents_terms"),
        ),
        sa.CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)",
            name=op.f("ck_supplier_documents_withdrawn_together"),
        ),
        sa.CheckConstraint(
            "expires_on IS NULL OR expires_on >= starts_on",
            name=op.f("ck_supplier_documents_dates_in_order"),
        ),
        sa.CheckConstraint(
            "length(btrim(title)) BETWEEN 1 AND 200",
            name=op.f("ck_supplier_documents_title_length"),
        ),
        sa.CheckConstraint(
            "length(issuer) <= 200", name=op.f("ck_supplier_documents_issuer_length")
        ),
        sa.CheckConstraint(
            "length(scope) <= 1000", name=op.f("ck_supplier_documents_scope_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_supplier_documents_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_documents_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_documents")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_documents_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_supplier_documents_organization_id"),
        "supplier_documents",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_supplier_documents_supplier",
        "supplier_documents",
        ["organization_id", "supplier_id"],
        unique=False,
    )
    op.create_table(
        "supplier_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("reviewed_on", sa.Date(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("impact", sa.Text(), nullable=False),
        sa.Column("measures", sa.Text(), server_default="", nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "outcome = 'acceptable' OR btrim(measures) <> ''",
            name=op.f("ck_supplier_reviews_measures_when_needed"),
        ),
        sa.CheckConstraint(
            "outcome IN ('acceptable', 'with_measures', 'not_acceptable')",
            name=op.f("ck_supplier_reviews_outcome"),
        ),
        sa.CheckConstraint(
            "length(btrim(impact)) BETWEEN 1 AND 2000",
            name=op.f("ck_supplier_reviews_impact_length"),
        ),
        sa.CheckConstraint(
            "length(measures) <= 2000", name=op.f("ck_supplier_reviews_measures_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_supplier_reviews_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_reviews_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_reviews")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_reviews_organization_id_id")
        ),
    )
    op.create_index(
        "ix_supplier_reviews_latest",
        "supplier_reviews",
        ["organization_id", "supplier_id", "reviewed_on"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_reviews_organization_id"),
        "supplier_reviews",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "supplier_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("service", sa.Text(), nullable=False),
        sa.Column("criticality", sa.Text(), nullable=False),
        sa.Column("cloud", sa.Boolean(), nullable=False),
        sa.Column("personal_data", sa.Boolean(), nullable=False),
        sa.Column("data_location", sa.Text(), server_default="", nullable=False),
        sa.Column("subcontractors", sa.Text(), server_default="", nullable=False),
        sa.Column("security_contact", sa.Text(), server_default="", nullable=False),
        sa.Column("review_months", sa.Integer(), nullable=False),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "criticality IN ('low', 'important', 'critical')",
            name=op.f("ck_supplier_versions_criticality"),
        ),
        sa.CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 200", name=op.f("ck_supplier_versions_name_length")
        ),
        sa.CheckConstraint(
            "length(btrim(service)) BETWEEN 1 AND 500",
            name=op.f("ck_supplier_versions_service_length"),
        ),
        sa.CheckConstraint(
            "length(data_location) <= 200", name=op.f("ck_supplier_versions_data_location_length")
        ),
        sa.CheckConstraint(
            "length(security_contact) <= 320",
            name=op.f("ck_supplier_versions_security_contact_length"),
        ),
        sa.CheckConstraint(
            "length(subcontractors) <= 1000",
            name=op.f("ck_supplier_versions_subcontractors_length"),
        ),
        sa.CheckConstraint(
            "review_months BETWEEN 1 AND 36", name=op.f("ck_supplier_versions_review_months")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_supplier_versions_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_versions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_supplier_versions_latest",
        "supplier_versions",
        ["organization_id", "supplier_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_versions_organization_id"),
        "supplier_versions",
        ["organization_id"],
        unique=False,
    )
    for table in (*APPEND_ONLY, "supplier_documents"):
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    for table in APPEND_ONLY:
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))
    op.execute(rls_v1.grant("supplier_documents", "SELECT", "INSERT", "UPDATE"))  # withdrawal only


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
