"""An erasure is executed once no stored file is left (issue 690).

The receipt is linked when the rows are erased; executed_at comes later, when the files are gone.

Revision ID: 0064
Revises: 0063
"""

from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None

# (old name, new name, old check, new check)
CHANGES = (
    (
        "executed_together",
        "executed_receipt",
        "(executed_at IS NULL) = (receipt_id IS NULL)",
        "executed_at IS NULL OR receipt_id IS NOT NULL",
    ),
    (
        "executed_only_approved",
        "executed_only_approved",
        "executed_at IS NULL OR (approved_at IS NOT NULL AND cancelled_at IS NULL)",
        "receipt_id IS NULL OR (approved_at IS NOT NULL AND cancelled_at IS NULL)",
    ),
)


def _replace(old: str, new: str, check: str) -> None:
    op.drop_constraint(op.f(f"ck_erasure_requests_{old}"), "erasure_requests", type_="check")
    op.create_check_constraint(op.f(f"ck_erasure_requests_{new}"), "erasure_requests", check)


def upgrade() -> None:
    for old, new, _, check in CHANGES:
        _replace(old, new, check)


def downgrade() -> None:
    for old, new, check, _ in CHANGES:
        _replace(new, old, check)
