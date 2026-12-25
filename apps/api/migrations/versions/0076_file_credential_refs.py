"""Google credentials kept in a file on the scan server (eu-hosting spec, ADR-022).

A reference may also be `file:<name>`. As with the others, a Google connection names its own
organization's file only, and the row never holds a secret.

Revision ID: 0076
Revises: 0075
"""

from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None

_ARN = "aws-sm:arn:aws:secretsmanager:eu-south-2:[0-9]{12}:secret:"


def _format(column: str) -> str:
    return (
        f"{column} ~ '^({_ARN}[A-Za-z0-9/_+=.@-]+|(file|local):[a-z0-9][a-z0-9-]{{0,62}})$'"
        f" AND char_length({column}) <= 573"
    )


# The colon stays inside the group: after a bracket, SQLAlchemy reads `:google` as a parameter.
def _in_tenant(column: str, name: str) -> str:
    return (
        f"provider <> 'google_workspace' OR {column} IS NULL OR {column} ~ ("
        f"'^({_ARN}atesta/[a-z0-9-]+/{name}/' || organization_id::text"
        f" || '-[A-Za-z0-9]{{6}}|(file:|local:){name}-' || organization_id::text || ')$')"
    )


CHECKS = {
    "ck_connections_credential_ref_format": _format("credential_ref"),
    "ck_connections_verifier_credential_ref_format": _format("verifier_credential_ref"),
    "ck_connections_google_ref_in_tenant": _in_tenant("credential_ref", "google"),
    "ck_connections_google_verifier_ref_in_tenant": _in_tenant(
        "verifier_credential_ref", "google-verifier"
    ),
}


def upgrade() -> None:
    for name, check in CHECKS.items():
        op.drop_constraint(op.f(name), "connections", type_="check")
        op.create_check_constraint(op.f(name), "connections", check)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
