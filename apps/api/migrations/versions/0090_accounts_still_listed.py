"""A rehearsal asks about an account recorded as removed that a later reading still finds (#858).

Revision ID: 0090
Revises: 0089
"""

from alembic import op

revision = "0090"
down_revision = "0089"
branch_labels = None
depends_on = None

_TABLE = "audit_rehearsal_questions"
_KINDS = (
    "kind IN ('unanswered', 'gap_without_plan', 'no_evidence', 'only_words', 'old_evidence',"
    " 'review_says_no', 'review_expired', 'check_fails', 'accounts_to_remove',"
    " 'accounts_still_listed', 'training_reach', 'training_missing',"
    " 'policy_unapproved', 'policy_review_due', 'supplier_unreviewed', 'supplier_review_due',"
    " 'supplier_not_acceptable', 'supplier_no_contract', 'supplier_document_expired',"
    " 'continuity_unapproved', 'continuity_untested', 'continuity_test_failed', 'risk_unaccepted',"
    " 'risk_review_due', 'incident_notice_late', 'audit_unanswered', 'one_person', 'expected')"
)


def upgrade() -> None:
    op.drop_constraint(op.f(f"ck_{_TABLE}_kind"), _TABLE, type_="check")
    op.create_check_constraint(op.f(f"ck_{_TABLE}_kind"), _TABLE, _KINDS)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
