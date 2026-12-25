"""Frozen grants on the tenant root, version 1 (ADR-012 amendments 8 and 17).

Never edit after merge. atesta_app updates `organizations` one column at a time: the operator's
columns and `trial_ends_at` stay out of its reach. operator_v1 granted the first ones; an owner's
pause and the extension of the trial come through here.
"""

OWNER_COLUMNS = frozenset({"paused_at", "trial_extended_at"})


def app_update(column: str) -> str:
    if column not in OWNER_COLUMNS:
        raise ValueError(f"column must come from {sorted(OWNER_COLUMNS)}")
    return f"GRANT UPDATE ({column}) ON organizations TO atesta_app"
