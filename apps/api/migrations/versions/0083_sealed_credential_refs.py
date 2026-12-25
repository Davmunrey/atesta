"""Connectors' keys kept sealed outside AWS (connector-definitions spec, The credential; ADR-023).

A connector's reference may also be `sealed:connector/<organization>/<connection>`. As with the
others, it names its own organization and connection only, and the row never holds a key.

Revision ID: 0083
Revises: 0082
"""

from alembic import op

revision = "0083"
down_revision = "0082"
branch_labels = None
depends_on = None

_ARN = "aws-sm:arn:aws:secretsmanager:eu-south-2:[0-9]{12}:secret:"


def _format(column: str) -> str:
    return (
        f"{column} ~ '^({_ARN}[A-Za-z0-9/_+=.@-]+|(file|local):[a-z0-9][a-z0-9-]{{0,62}}"
        f"|sealed:connector/[0-9a-f-]{{36}}/[0-9a-f-]{{36}})$' AND char_length({column}) <= 573"
    )


CHECKS = {
    "ck_connections_credential_ref_format": _format("credential_ref"),
    "ck_connections_verifier_credential_ref_format": _format("verifier_credential_ref"),
    "ck_connections_connector_ref_own": (
        "provider IN ('m365', 'google_workspace') OR credential_ref IS NULL OR credential_ref ~ ("
        f"'^({_ARN}atesta/[a-z0-9-]+/connector/' || organization_id::text || '/' || id::text"
        " || '-[A-Za-z0-9]{6}|local:connector-' || id::text"
        " || '|sealed:connector/' || organization_id::text || '/' || id::text || ')$')"
    ),
}


def upgrade() -> None:
    for name, check in CHECKS.items():
        op.drop_constraint(op.f(name), "connections", type_="check")
        op.create_check_constraint(op.f(name), "connections", check)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
