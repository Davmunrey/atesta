"""Atesta speaks English only (english-only spec, #731): nobody has a language to keep.

The language of people and of erasure certificates goes, and an update of the service status is
written once. An organization keeps one, now the language of what its employees, auditors and
clients read; it starts in English, and staff do not read it.
PostgreSQL moves the column grants with the renamed column and drops those of a dropped one.
 client_questionnaires.lang stays: it is the client's language.

Revision ID: 0071
Revises: 0070
"""

import sqlalchemy as sa
from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None

UPDATES = "service_incident_updates"


def upgrade() -> None:
    for table in ("users", "erasure_certificates"):
        op.drop_constraint(op.f(f"ck_{table}_locale"), table, type_="check")
        op.drop_column(table, "locale")
    op.alter_column("organizations", "locale", server_default="en")
    op.execute("REVOKE SELECT (locale) ON organizations FROM atesta_operator")
    op.drop_constraint(op.f(f"ck_{UPDATES}_body"), UPDATES, type_="check")
    op.drop_column(UPDATES, "body_es")
    op.alter_column(UPDATES, "body_en", new_column_name="body")
    op.execute(  # PostgreSQL 18 names it after the column, and keeps the old name on a rename
        "ALTER TABLE service_incident_updates RENAME CONSTRAINT"
        " service_incident_updates_body_en_not_null TO service_incident_updates_body_not_null"
    )
    op.create_check_constraint(
        op.f(f"ck_{UPDATES}_body"), UPDATES, sa.text("char_length(body) BETWEEN 1 AND 1000")
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
