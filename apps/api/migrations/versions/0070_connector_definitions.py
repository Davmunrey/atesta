"""Connections and scans of any connector definition (connector-definitions spec, ADR-022).

The database knows the shape of a provider's name, not the list. A connector's key is a reference
named after its own organization and connection, so one organization's connection can never name
another's key. `account` holds what the customer typed about the account, never a secret.

Revision ID: 0070
Revises: 0069
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None

_PROVIDER = "provider = 'google_workspace' OR provider ~ '^[a-z][a-z0-9]{1,31}$'"
_CONSENTED = "provider IN ('m365', 'google_workspace')"
_ENGINE = "engine IN ('prowler', 'atesta')"
_NEW = {
    "account_object": "jsonb_typeof(account) = 'object'",
    "consented_no_account": f"NOT ({_CONSENTED}) OR account = '{{}}'::jsonb",
    "connector_ref_own": (
        f"{_CONSENTED} OR credential_ref IS NULL OR credential_ref ~ ("
        "'^(aws-sm:arn:aws:secretsmanager:eu-south-2:[0-9]{12}:secret:atesta/[a-z0-9-]+/"
        "connector/' || organization_id::text || '/' || id::text || '-[A-Za-z0-9]{6}"
        "|local:connector-' || id::text || ')$')"
    ),
    "connector_no_consent": (
        f"{_CONSENTED} OR num_nonnulls(verifier_credential_ref, ms_tenant_id, consented_by_oid,"
        " primary_domain, google_subject_email, google_client_id, google_verifier_client_id,"
        " google_unique_id, google_verifier_unique_id) = 0"
    ),
    "active_connector_has_key": (
        f"{_CONSENTED} OR status <> 'active' OR credential_ref IS NOT NULL"
    ),
}


def _replace(table: str, name: str, check: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, check)


def upgrade() -> None:
    op.add_column(
        "connections",
        sa.Column(
            "account",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    _replace("connections", "provider", _PROVIDER)
    for name, check in _NEW.items():
        op.create_check_constraint(op.f(f"ck_connections_{name}"), "connections", check)
    _replace("scans", "provider", _PROVIDER)
    for table in ("scans", "scan_check_results", "findings"):
        _replace(table, "engine", _ENGINE)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
