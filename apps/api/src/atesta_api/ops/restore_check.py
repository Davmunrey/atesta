"""Check a restored database before any service uses it (launch-readiness spec, #774).

    python -m atesta_api.ops.restore_check

Runs as atesta_owner against ATESTA_MIGRATION_DATABASE_URL, pointed at the restored instance. It
only reads. It checks that the schema is at the migration this code expects, that every table,
policy and grant is the reviewed one, and that the service roles exist and cannot bypass row-level
security. A restore can lose a role or a grant without losing a row, and then tenants would no
longer be apart. It prints how many rows each table holds and when the last audit event was, so
that a person can compare them with what they expect, and exits non-zero on any problem.
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, func, select, table, text

from atesta_api.ops import owner_engine
from atesta_api.platform.schema_check import problems
from atesta_api.platform.tables import QUEUE, table_classes

MIGRATIONS = Path("apps/api/alembic.ini")  # relative to the image's /app, as in the migrate task
ROLES = ("atesta_app", "atesta_operator", "atesta_owner")
_ROLES = (
    "SELECT rolname, rolsuper OR rolbypassrls OR rolcreaterole FROM pg_roles"
    " WHERE rolname IN ('atesta_app', 'atesta_operator', 'atesta_owner')"
)


def expected_version(ini: Path = MIGRATIONS) -> str | None:
    return ScriptDirectory.from_config(Config(str(ini))).get_current_head()


def check(conn: Connection, version: str | None) -> dict[str, Any]:
    """What was found; `problems` is empty when the services may use this database."""
    found: list[str] = []
    roles = {name: strong for name, strong in conn.execute(text(_ROLES)).all()}
    found += [f"role {name} does not exist" for name in ROLES if name not in roles]
    found += [f"role {name} is too powerful" for name, strong in sorted(roles.items()) if strong]
    if len(roles) == len(ROLES):  # its queries name the roles
        found += problems(conn)
    existing = set(
        conn.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
    )
    restored = None
    if "alembic_version" in existing:
        restored = conn.scalar(text("SELECT version_num FROM alembic_version"))
    if restored != version:
        found.append(f"schema at {restored}, this code expects {version}")
    rows = {
        name: conn.scalar(select(func.count()).select_from(table(name)))
        for name in sorted((set(table_classes()) & existing) - QUEUE)
    }
    last: datetime | None = None
    if "audit_events" in existing:
        last = conn.scalar(text("SELECT max(occurred_at) FROM audit_events"))
    return {
        "version": restored,
        "problems": found,
        "rows": rows,
        "last_audit_event": last.isoformat() if last else None,
    }


def main() -> None:
    engine = owner_engine()
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")
            result = check(conn, expected_version())
    finally:
        engine.dispose()
    print(json.dumps({"event": "restore.check", **result}))
    sys.exit(1 if result["problems"] else 0)


if __name__ == "__main__":
    main()
