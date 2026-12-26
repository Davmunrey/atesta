"""Frozen grants on the tenant root, version 2 (company-sign-in spec, issue 846).

Never edit after merge. Like organizations_v1, one column at a time: who may enter is an owner's
decision too.
"""

OWNER_COLUMNS = frozenset({"company_sign_in_since"})


def app_update(column: str) -> str:
    if column not in OWNER_COLUMNS:
        raise ValueError(f"column must come from {sorted(OWNER_COLUMNS)}")
    return f"GRANT UPDATE ({column}) ON organizations TO atesta_app"
