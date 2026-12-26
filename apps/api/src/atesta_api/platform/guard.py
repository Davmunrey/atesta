"""Startup guard: refuse to run with a runtime role that could bypass tenant isolation.

Conditions are listed in the tenant-data-layer spec ("Startup guard"). The API and the worker run
as atesta_app; the operator service runs as atesta_operator (ADR-017), and each refuses the
other's role (ADR-012 amendment 8). has_table_privilege
counts grants to PUBLIC and inherited roles but not column grants, so column-level privileges
are checked with has_any_column_privilege.
"""

from sqlalchemy import Connection, Engine, text

from atesta_api.platform.context import SETTING_NAMES
from atesta_api.platform.tables import (
    AGED_OUT,
    APPEND_ONLY,
    CATALOG,
    OPERATOR_APPEND_ONLY,
    RETENTION_DAYS,
    SERVICE_STATUS,
)

APP_ROLE = "atesta_app"

_PUBLIC = "SELECT c.oid, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
_CHECKS = {
    "is superuser or has BYPASSRLS": (
        "SELECT 1 FROM pg_roles WHERE rolname = current_user AND (rolsuper OR rolbypassrls)"
    ),
    "is a member of another role": (
        "SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member"
        " WHERE r.rolname = current_user"
    ),
    "has owner privileges on objects in public": (
        f"SELECT 1 FROM ({_PUBLIC} WHERE n.nspname = 'public'"  # noqa: S608 - constant SQL, no input
        "   AND pg_has_role(current_user, c.relowner, 'USAGE')) t"
        " UNION ALL SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
        " WHERE n.nspname = 'public' AND pg_has_role(current_user, p.proowner, 'USAGE')"
        " UNION ALL SELECT 1 FROM pg_namespace WHERE nspname = 'public'"
        "   AND pg_has_role(current_user, nspowner, 'USAGE')"
    ),
    "has CREATE on schema public": "SELECT 1 WHERE has_schema_privilege('public', 'CREATE')",
    "holds TRUNCATE, REFERENCES or TRIGGER on a table": (
        f"{_PUBLIC} WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')"  # noqa: S608 - constant SQL, no input
        " AND (has_table_privilege(c.oid, 'TRUNCATE, REFERENCES, TRIGGER')"
        "   OR has_any_column_privilege(c.oid, 'REFERENCES'))"
    ),
    "can write an append-only or catalog table": (
        f"{_PUBLIC} WHERE n.nspname = 'public' AND ("  # noqa: S608 - constant SQL, no input
        " (c.relname = ANY(:append_only) AND (has_table_privilege(c.oid, 'UPDATE, DELETE')"
        "   OR has_any_column_privilege(c.oid, 'UPDATE')))"
        " OR (c.relname = ANY(:catalog) AND (has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE')"
        "   OR has_any_column_privilege(c.oid, 'INSERT, UPDATE'))))"
    ),
    "can change a retention table, or delete from it without an age limit": (
        f"{_PUBLIC} WHERE n.nspname = 'public' AND c.relname = ANY(:retention) AND ("  # noqa: S608 - constant SQL, no input
        " has_table_privilege(c.oid, 'UPDATE') OR has_any_column_privilege(c.oid, 'UPDATE')"
        " OR NOT EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid"
        "   AND p.polname = 'retention' AND p.polcmd = 'd' AND NOT p.polpermissive"
        "   AND 0 = ANY(p.polroles)))"
    ),
    "can delete from a table with an age limit before its age": (
        f"{_PUBLIC} WHERE n.nspname = 'public' AND c.relname = ANY(:aged) AND"  # noqa: S608 - constant SQL, no input
        " NOT EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid"
        "   AND p.polname = 'retention' AND p.polcmd = 'd' AND NOT p.polpermissive"
        "   AND 0 = ANY(p.polroles))"
    ),
    "has a privilege on alembic_version": (
        f"{_PUBLIC} WHERE n.nspname = 'public' AND c.relname = 'alembic_version'"  # noqa: S608 - constant SQL, no input
        " AND (has_table_privilege(c.oid, 'DELETE')"
        "   OR has_any_column_privilege(c.oid, 'SELECT, INSERT, UPDATE'))"
    ),
    "has an app.* default for its role or database": (
        "SELECT 1 FROM pg_db_role_setting s, unnest(s.setconfig) AS cfg"
        " WHERE cfg LIKE 'app.%'"
        " AND s.setrole IN (0, (SELECT oid FROM pg_roles WHERE rolname = current_user))"
        " AND s.setdatabase IN"
        "   (0, (SELECT oid FROM pg_database WHERE datname = current_database()))"
    ),
}


def startup_problems(conn: Connection, *, require_tls: bool, role: str = APP_ROLE) -> list[str]:
    params = {
        "append_only": sorted(APPEND_ONLY | OPERATOR_APPEND_ONLY | SERVICE_STATUS),
        # The operator service publishes the status of the service; the customer API only reads it.
        "catalog": sorted(CATALOG | SERVICE_STATUS if role == APP_ROLE else CATALOG),
        "retention": sorted(RETENTION_DAYS),
        "aged": sorted(AGED_OUT),
    }
    problems = [
        f"runtime role {label}"
        for label, sql in _CHECKS.items()
        if conn.execute(text(sql), params).first() is not None
    ]
    current = conn.execute(text("SELECT current_user")).scalar()
    if current != role:
        problems.append(f"runtime role is {current}, not {role}")
    for _, name in SETTING_NAMES:
        if conn.execute(text("SELECT current_setting(:n, true)"), {"n": name}).scalar() not in (
            None,
            "",
        ):
            problems.append(f"fresh connection already carries {name}")
    if require_tls:
        version = conn.execute(
            text("SELECT version FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl")
        ).scalar()
        if version not in ("TLSv1.2", "TLSv1.3"):
            problems.append("connection is not TLS 1.2 or later")
    return problems


def assert_safe_runtime_role(engine: Engine, *, require_tls: bool, role: str = APP_ROLE) -> None:
    """Raise at startup if isolation could be bypassed. Run on a fresh pooled connection."""
    with engine.connect() as conn:
        problems = startup_problems(conn, require_tls=require_tls, role=role)
        conn.rollback()
    if problems:
        raise RuntimeError("unsafe database setup: " + "; ".join(problems))
