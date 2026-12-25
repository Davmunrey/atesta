"""Act from Slack and Teams (chat-desk spec, issue 670).

- chat_account_read: a signed request names an account, and this policy lets it read that
  account's own links before the organization is known (ADR-012 amendment 16). Read only.
- weekly_summary: one more notice a channel can ask for.

Revision ID: 0063
Revises: 0062
"""

import sqlalchemy as sa
from alembic import op

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None

ACCOUNT = "(platform || ':' || workspace_id || ':' || external_user_id)"
LINKED = "scope = 'person' AND removed_at IS NULL"


def upgrade() -> None:
    op.execute(
        "CREATE POLICY chat_account_read ON chat_destinations FOR SELECT"
        f" USING ({LINKED} AND {ACCOUNT} = app_setting_text('app.chat_account'))"
    )
    op.create_index(
        "ix_chat_destinations_account",
        "chat_destinations",
        ["workspace_id", "external_user_id"],
        postgresql_where=sa.text(LINKED),
    )
    op.drop_constraint(op.f("ck_chat_destinations_kinds_known"), "chat_destinations")
    op.create_check_constraint(
        op.f("ck_chat_destinations_kinds_known"),
        "chat_destinations",
        "kinds <@ ARRAY['due_digest', 'incident_clock', 'weekly_summary', 'assignment']::text[]",
    )
    op.drop_constraint(op.f("ck_chat_deliveries_kind"), "chat_deliveries")
    op.create_check_constraint(
        op.f("ck_chat_deliveries_kind"),
        "chat_deliveries",
        "kind IN ('due_digest', 'incident_clock', 'weekly_summary', 'assignment', 'test')",
    )


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
