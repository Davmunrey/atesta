"""A dump of a real database, restored into an empty one, is still Atesta (issue 774).

RDS restores a whole instance to a point in time, which only AWS can rehearse. This proves the rest:
that the data, the policies and the grants survive leaving one database for another, and that the
command a person runs before switching the services notices when they did not.
"""

import json
import os
import re
import secrets
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from atesta_api.ops import restore_check
from atesta_api.platform.db import make_engine
from sqlalchemy import Engine, text
from sqlalchemy.engine import URL

from .conftest import API_DIR, APP_PASSWORD, ORG_A, ORG_B

REPO = API_DIR.parents[1]
INI = API_DIR / "alembic.ini"


def _run(command: list[str], stdin: bytes | None = None) -> bytes:
    done = subprocess.run(command, input=stdin, capture_output=True)  # noqa: S603  fixed commands
    assert done.returncode == 0, done.stderr.decode()
    return done.stdout


def _client(tool: str, major: int) -> list[str]:
    """`pg_dump` or `pg_restore` of the server's own major: an older one refuses the server. From
    the machine, or from the image that CI and compose.yaml already run the server with."""
    for path in (shutil.which(tool), f"/usr/lib/postgresql/{major}/bin/{tool}"):
        if path and Path(path).exists():
            found = _run([path, "--version"]).decode()
            if re.search(rf"\) {major}\.", found):
                return [path]
    if shutil.which("docker"):
        image = re.search(r"image: (postgres:\S+)", (REPO / "compose.yaml").read_text())
        assert image
        return ["docker", "run", "--rm", "-i", "--network", "host", image[1], tool]
    if os.environ.get("CI"):
        pytest.fail(f"no {tool} {major}: the restore was not rehearsed")
    pytest.skip(f"needs {tool} {major} or docker")


def _libpq(url: URL) -> str:
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


@pytest.fixture(scope="module")
def filled(superuser: Engine) -> Engine:
    with superuser.begin() as conn:
        for org, name in ((ORG_A, "first"), (ORG_B, "second")):
            conn.execute(
                text("INSERT INTO organizations (id, name) VALUES (:o, :n)"), {"o": org, "n": name}
            )
            conn.execute(
                text(
                    "INSERT INTO audit_events (id, organization_id, action, target_type,"
                    " target_id)"
                    " VALUES (gen_random_uuid(), :o, 'organization.created', 'organization', 'x')"
                ),
                {"o": org},
            )
    return superuser


@pytest.fixture
def restored(filled: Engine, database: URL) -> Iterator[URL]:
    with filled.connect() as conn:
        major = conn.scalar(text("SELECT current_setting('server_version_num')::int / 10000"))
    name = f"atesta_restored_{secrets.token_hex(4)}"
    server = make_engine(database.set(database="postgres"), sslmode="disable", null_pool=True)
    admin = server.execution_options(isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    target = database.set(database=name)
    try:
        dump = _run([*_client("pg_dump", major), "--format=custom", _libpq(database)])
        restore = [*_client("pg_restore", major), "--exit-on-error", f"--dbname={_libpq(target)}"]
        _run(restore, dump)
        yield target
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')


def test_a_restored_database_is_complete_and_keeps_tenants_apart(
    filled: Engine, restored: URL
) -> None:
    version = restore_check.expected_version(INI)
    copy = make_engine(restored, sslmode="disable", null_pool=True)
    with filled.connect() as before, copy.connect() as after:
        original, result = restore_check.check(before, version), restore_check.check(after, version)
    assert result["problems"] == []
    assert result["rows"] == original["rows"]
    assert result["rows"]["organizations"] == 2
    assert result["last_audit_event"] == original["last_audit_event"] is not None

    app = make_engine(
        restored.set(username="atesta_app", password=APP_PASSWORD),
        sslmode="disable",
        null_pool=True,
    )
    count = text("SELECT organization_id FROM audit_events")
    with app.begin() as conn:
        assert conn.scalars(count).all() == []  # no context, no rows
        conn.execute(text("SELECT set_config('app.organization_id', :o, true)"), {"o": str(ORG_A)})
        assert conn.scalars(count).all() == [ORG_A]


FAULTS = {
    "a policy lost": ("DROP POLICY tenant_isolation ON audit_events", "differ from"),
    "row security off": ("ALTER TABLE evidence DISABLE ROW LEVEL SECURITY", "RLS disabled"),
    "a table lost": ("DROP TABLE billing_profiles", "billing_profiles is registered but"),
    "an older schema": ("UPDATE alembic_version SET version_num = '0001'", "schema at 0001"),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_the_check_notices_what_a_restore_can_lose(filled: Engine, fault: str) -> None:
    damage, expected = FAULTS[fault]
    with filled.connect() as conn:
        conn.execute(text(damage))
        found = restore_check.check(conn, restore_check.expected_version(INI))["problems"]
        conn.rollback()
    assert any(expected in problem for problem in found), found


def test_a_server_without_the_roles_is_refused(filled: Engine) -> None:
    """Roles belong to the server: an instance built from a dump alone does not have them."""
    with filled.connect() as conn:
        conn.exec_driver_sql(
            "CREATE TEMP VIEW pg_roles AS SELECT * FROM pg_catalog.pg_roles LIMIT 0"
        )
        conn.exec_driver_sql("SET LOCAL search_path = pg_temp, pg_catalog, public")
        found = restore_check.check(conn, None)["problems"]
        conn.rollback()
    assert "role atesta_app does not exist" in found


def test_the_command_only_reads_and_says_what_it_found(
    filled: Engine,
    database: URL,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(
        "ATESTA_MIGRATION_DATABASE_URL", database.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("ATESTA_DB_SSLMODE", "disable")
    monkeypatch.chdir(REPO)
    with pytest.raises(SystemExit) as done:
        restore_check.main()
    line = json.loads(capsys.readouterr().out)
    assert (done.value.code, line["problems"]) == (0, [])
    assert "first" not in json.dumps(line)  # counts, never names (rule 2)
