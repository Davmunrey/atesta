"""Accounts read from the connected systems, and what changed in them (account-reading spec).

`system_accounts` holds people's names, so it is the first table that both changes and is erased by
age: 24 months after an account was last seen, with its changes (ADR-012). The database refuses to
delete one sooner. `scans.accounts_key` opens one attempt's sealed list and lives while it runs.

Revision ID: 0089
Revises: 0088
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None

_KINDS = "('joined', 'returned', 'left', 'disabled', 'enabled', 'role_gained', 'role_lost')"
_REASONS = "('denied', 'transient', 'unanswered', 'too_many', 'empty', 'unsealed')"
# What the retention policies read never moves back, or a row could be made old and then deleted.
_KEPT = (
    ("system_accounts", "NEW.last_seen_at < OLD.last_seen_at"),
    ("account_changes", "NEW.account_id IS DISTINCT FROM OLD.account_id"),
)


def _keys(table: str) -> list[sa.Constraint]:
    return [
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("organization_id", "id", name=op.f(f"uq_{table}_organization_id_id")),
    ]


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _when(name: str, nullable: bool = False) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _roles() -> sa.Column[object]:
    return sa.Column(
        "roles",
        postgresql.ARRAY(sa.Text()),
        server_default=sa.text("'{}'::text[]"),
        nullable=False,
    )


def upgrade() -> None:
    table = "account_readings"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("scan_id", sa.Uuid(), nullable=False),
        _when("read_at"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        _check(table, "reason", f"reason IN {_REASONS}"),
        _check(table, "total", "total >= 0 AND (reason IS NULL OR total = 0)"),
        sa.UniqueConstraint(
            "organization_id", "scan_id", name=op.f("uq_account_readings_organization_id_scan_id")
        ),
        *_keys(table),
    )
    op.create_index(
        "ix_account_readings_latest",
        table,
        ["organization_id", "connection_id", "read_at"],
    )
    table = "system_accounts"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=True),
        sa.Column("opened_on", sa.Date(), nullable=True),
        _roles(),
        _when("first_seen_at"),
        _when("last_seen_at"),
        _when("gone_at", nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        _check(table, "external_id_length", "char_length(external_id) BETWEEN 1 AND 200"),
        _check(table, "name_length", "char_length(name) <= 200"),
        _check(table, "email_length", "char_length(email) <= 320"),
        _check(table, "seen_in_order", "first_seen_at <= last_seen_at"),
        sa.UniqueConstraint(
            "organization_id",
            "connection_id",
            "external_id",
            name="uq_system_accounts_external",
        ),
        *_keys(table),
    )
    op.create_index("ix_system_accounts_email", table, ["organization_id", sa.text("lower(email)")])
    table = "account_changes"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("reading_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        _roles(),
        _when("detected_at"),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("happened_on", sa.Date(), nullable=True),
        sa.Column("action_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        _when("reviewed_at", nullable=True),
        _when("settled_at", nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        _check(table, "kind", f"kind IN {_KINDS}"),
        _check(table, "outcome", "outcome IN ('confirmed', 'unexpected')"),
        _check(
            table,
            "reviewed_together",
            "num_nonnulls(outcome, reviewed_by, reviewed_at) IN (0, 3)",
        ),
        _check(
            table,
            "unexpected_has_action",
            "(outcome IS NOT DISTINCT FROM 'unexpected') = (action_id IS NOT NULL)",
        ),
        _check(table, "settled_when_reviewed", "settled_at IS NULL OR outcome IS NOT NULL"),
        sa.ForeignKeyConstraint(
            ["organization_id", "account_id"],
            ["system_accounts.organization_id", "system_accounts.id"],
            name=op.f("fk_account_changes_organization_id_account_id_system_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reading_id"],
            ["account_readings.organization_id", "account_readings.id"],
            name=op.f("fk_account_changes_organization_id_reading_id_account_readings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "action_id"],
            ["corrective_actions.organization_id", "corrective_actions.id"],
            name=op.f("fk_account_changes_organization_id_action_id_corrective_actions"),
            ondelete="RESTRICT",
        ),
        *_keys(table),
    )
    op.create_index(
        "ix_account_changes_open",
        table,
        ["organization_id", "connection_id"],
        postgresql_where=sa.text("outcome IS NULL"),
    )
    op.create_index("ix_account_changes_account", table, ["organization_id", "account_id"])

    for table in ("account_readings", "system_accounts", "account_changes"):
        op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
    op.execute(rls_v1.grant("account_readings", "SELECT", "INSERT"))
    for table in ("system_accounts", "account_changes"):
        op.execute(rls_v1.grant(table, "SELECT", "INSERT", "UPDATE", "DELETE"))
    op.execute(
        "CREATE POLICY retention ON system_accounts AS RESTRICTIVE FOR DELETE"
        " USING (last_seen_at < now() - interval '24 months')"
    )
    op.execute(
        "CREATE POLICY retention ON account_changes AS RESTRICTIVE FOR DELETE USING (EXISTS ("
        " SELECT 1 FROM system_accounts a WHERE a.organization_id = account_changes.organization_id"
        " AND a.id = account_changes.account_id"
        " AND a.last_seen_at < now() - interval '24 months'))"
    )

    for table, moved in _KEPT:
        op.execute(
            f"CREATE FUNCTION {table}_keep_age() RETURNS trigger LANGUAGE plpgsql"
            f" SET search_path = pg_catalog AS $$ BEGIN IF {moved} THEN"
            f" RAISE EXCEPTION '{table}: the age of a row never goes back'"
            " USING ERRCODE = 'check_violation'; END IF; RETURN NEW; END $$"
        )
        op.execute(
            f"CREATE TRIGGER {table}_keep_age BEFORE UPDATE ON {table}"
            f" FOR EACH ROW EXECUTE FUNCTION {table}_keep_age()"
        )

    op.add_column("access_reviews", sa.Column("connection_id", sa.Uuid()))
    op.add_column("access_reviews", sa.Column("reading_id", sa.Uuid()))
    op.create_foreign_key(
        op.f("fk_access_reviews_organization_id_reading_id_account_readings"),
        "access_reviews",
        "account_readings",
        ["organization_id", "reading_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_access_reviews_reading_together"),
        "access_reviews",
        "(connection_id IS NULL) = (reading_id IS NULL)",
    )
    op.add_column("scans", sa.Column("accounts_key", sa.Text()))
    op.create_check_constraint(
        op.f("ck_scans_accounts_key_while_open"),
        "scans",
        "accounts_key IS NULL OR status IN ('queued', 'running', 'collected')",
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
