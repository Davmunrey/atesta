"""Tasks that keep the failure they came from, the asset inventory and the links between records
(linked-records spec, issues 734, 735 and 736).

- corrective_actions.control_key and continuity_test_id: at most one origin or parent.
- assets, asset_versions, asset_reviews and record_links: append-only, with the standard RLS policy.

Revision ID: 0072
Revises: 0071
"""

import rls_v1
import sqlalchemy as sa
from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

PAIRS = (
    "(from_kind = 'continuity' AND to_kind IN ('supplier', 'asset'))"
    " OR (from_kind = 'asset' AND to_kind IN ('supplier', 'asset'))"
    " OR (from_kind = 'incident' AND to_kind IN ('supplier', 'continuity', 'asset', 'risk'))"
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


def _at(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.add_column("corrective_actions", sa.Column("control_key", sa.Text(), nullable=True))
    op.add_column("corrective_actions", sa.Column("continuity_test_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_corrective_actions_organization_id_continuity_test_id_continuity_tests"),
        "corrective_actions",
        "continuity_tests",
        ["organization_id", "continuity_test_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        op.f("ck_corrective_actions_one_parent"), "corrective_actions", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_corrective_actions_one_parent"),
        "corrective_actions",
        "num_nonnulls(framework_key, risk_id, control_key, continuity_test_id) <= 1",
    )
    op.create_index(
        "ix_corrective_actions_control", "corrective_actions", ["organization_id", "control_key"]
    )
    op.create_index(
        "ix_corrective_actions_test",
        "corrective_actions",
        ["organization_id", "continuity_test_id"],
    )
    _tenant_table("assets", sa.Column("created_by", sa.Uuid(), nullable=False), _at("created_at"))
    _tenant_table(
        "asset_versions",
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("asset_type", sa.Text(), nullable=False),
        _text("description"),
        _text("owner"),
        _text("location"),
        sa.Column("criticality", sa.Text(), nullable=True),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        _at("recorded_at"),
        sa.CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 200", name=op.f("ck_asset_versions_name_length")
        ),
        sa.CheckConstraint(
            "length(description) <= 1000", name=op.f("ck_asset_versions_description_length")
        ),
        sa.CheckConstraint("length(owner) <= 200", name=op.f("ck_asset_versions_owner_length")),
        sa.CheckConstraint(
            "length(location) <= 200", name=op.f("ck_asset_versions_location_length")
        ),
        sa.CheckConstraint(
            "criticality IN ('low', 'important', 'critical')",
            name=op.f("ck_asset_versions_criticality"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "asset_id"],
            ["assets.organization_id", "assets.id"],
            name=op.f("fk_asset_versions_organization_id_asset_id_assets"),
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_asset_versions_latest", "asset_versions", ["organization_id", "asset_id", "recorded_at"]
    )
    _tenant_table(
        "asset_reviews",
        sa.Column("reviewer_name", sa.Text(), nullable=False),
        sa.Column("reviewed_on", sa.Date(), nullable=False),
        _text("note"),
        sa.Column("in_use", sa.Integer(), nullable=False),
        sa.Column("unowned", sa.Integer(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        _at("recorded_at"),
        sa.CheckConstraint(
            "length(btrim(reviewer_name)) BETWEEN 1 AND 200",
            name=op.f("ck_asset_reviews_reviewer_length"),
        ),
        sa.CheckConstraint("length(note) <= 2000", name=op.f("ck_asset_reviews_note_length")),
        sa.CheckConstraint("unowned BETWEEN 0 AND in_use", name=op.f("ck_asset_reviews_counts")),
    )
    _tenant_table(
        "record_links",
        sa.Column("from_kind", sa.Text(), nullable=False),
        sa.Column("from_id", sa.Uuid(), nullable=False),
        sa.Column("to_kind", sa.Text(), nullable=False),
        sa.Column("to_id", sa.Uuid(), nullable=False),
        sa.Column("removed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        _at("recorded_at"),
        sa.CheckConstraint(PAIRS, name=op.f("ck_record_links_kinds")),
        sa.CheckConstraint("from_id <> to_id", name=op.f("ck_record_links_not_itself")),
    )
    op.create_index(
        "ix_record_links_latest",
        "record_links",
        [
            "organization_id",
            "from_kind",
            "from_id",
            "to_kind",
            "to_id",
            "recorded_at",
        ],
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
