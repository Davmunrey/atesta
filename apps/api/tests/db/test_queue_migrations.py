"""Procrastinate queue schema migrations (issue #123): verbatim release SQL, pinned by digest."""

import hashlib
from pathlib import Path

import procrastinate
from sqlalchemy import Engine, text

SQL = Path(__file__).resolve().parents[2] / "migrations" / "sql"
PINNED = {
    # Copied from the procrastinate wheels on PyPI
    # (3.10.0: sha256 949ad25b…, 3.11.0: 97e143ad…, 3.12.0: 14c28c3d…).
    "procrastinate-3.10.0-schema.sql": (
        "c70ec4b400a60ad9592787653aae5ae77ae41bf801d56b5bd2712751a07f2009"
    ),
    "procrastinate-3.11.0-03.11.00_01_pre_fetch_job_skip_null_lock.sql": (
        "0d305a337820e3b2369b06e82df462094fdfbb417808fb982c9b91d0c42a0de6"
    ),
    "procrastinate-3.12.0-03.12.00_01_pre_add_lock_mode.sql": (
        "66d5117bfbf13c5d462b978cd1e58307a0c25265a067e10f154ddd6672674864"
    ),
    "procrastinate-3.12.0-03.12.00_02_pre_retry_job_fail_on_queueing_lock_conflict.sql": (
        "d85abd4a6c2b4bfbbbc55a19e15cbcf15fbb36d918412f67ec3740e53e090163"
    ),
    "procrastinate-3.12.0-03.12.00_03_pre_add_todo_doing_lock_index.sql": (
        "2c63597473aeaa1aa2f6a378a3c6b86d414d6c1d3ebe94bcb1009982bdeeb133"
    ),
    "procrastinate-3.12.0-03.12.00_50_post_add_lock_mode.sql": (
        "419b7181f707140a205f0df9afa5c1e3e20e0f276930d9dffa04a86ce6c61736"
    ),
    "procrastinate-3.12.0-03.12.00_51_post_drop_id_lock_index.sql": (
        "d4755202bd16ee87bbe2cb8cde828d8fe9b836deb2046c385837cd81f7d9d5dc"
    ),
}


def test_vendored_queue_sql_is_the_release_text() -> None:
    assert sorted(p.name for p in SQL.glob("*.sql")) == sorted(PINNED)
    for name, digest in PINNED.items():
        assert hashlib.sha256((SQL / name).read_bytes()).hexdigest() == digest, name


APPLIED_UP_TO = "03.12.00"  # the newest procrastinate migration script an Alembic migration applies


def test_the_installed_procrastinate_ships_no_queue_migration_we_have_not_applied() -> None:
    """A version bump that changes the queue schema fails here until a migration vendors it."""
    shipped = (Path(procrastinate.__file__).with_name("sql") / "migrations").glob("*.sql")
    newer = sorted(p.name for p in shipped if p.name[:8] > APPLIED_UP_TO)
    assert newer == [], (
        f"procrastinate ships queue migrations without an Alembic migration: {newer}"
    )
    vendored = {
        name.split("-", 2)[2] for name in PINNED if name.count("-") >= 2 and "schema" not in name
    }
    latest = {
        p.name
        for p in (Path(procrastinate.__file__).with_name("sql") / "migrations").glob("*.sql")
        if p.name.startswith(APPLIED_UP_TO)
    }
    assert latest <= vendored


def test_a_fresh_database_runs_the_3_11_fetch_function_with_frozen_grants(
    superuser: Engine,
) -> None:
    with superuser.connect() as conn:
        source = conn.scalar(
            text("SELECT prosrc FROM pg_proc WHERE proname = 'procrastinate_fetch_job_v2'")
        )
        assert source is not None and "jobs.lock IS NULL" in source
        signature = "procrastinate_fetch_job_v2(character varying[], bigint)"
        assert conn.scalar(
            text("SELECT has_function_privilege('atesta_app', :f, 'EXECUTE')"), {"f": signature}
        )
        public = conn.scalar(
            text(
                "SELECT bool_or(a.grantee = 0) FROM pg_proc p,"
                " aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a"
                " WHERE p.proname = 'procrastinate_fetch_job_v2'"
            )
        )
        assert public is False
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) >= "0018"


def test_a_fresh_database_has_the_3_12_lock_mode_schema_with_frozen_grants(
    superuser: Engine,
) -> None:
    """Issue #514: the 3.12.0 pre and post scripts ran; the new functions keep ADR-012's grants."""
    with superuser.connect() as conn:
        column = conn.execute(
            text(
                "SELECT udt_name, column_default, is_nullable FROM information_schema.columns"
                " WHERE table_name = 'procrastinate_jobs' AND column_name = 'lock_mode'"
            )
        ).one()
        assert column == ("procrastinate_lock_mode", "'ordered'::procrastinate_lock_mode", "NO")

        for signature in (
            "procrastinate_defer_jobs_v2(procrastinate_job_to_defer_v2[])",
            "procrastinate_defer_periodic_job_v3(character varying, character varying,"
            " procrastinate_lock_mode, character varying, character varying, integer,"
            " character varying, bigint, jsonb)",
        ):
            assert conn.scalar(
                text("SELECT has_function_privilege('atesta_app', :f, 'EXECUTE')"),
                {"f": signature},
            ), signature
        public = conn.scalar(
            text(
                "SELECT bool_or(a.grantee = 0) FROM pg_proc p,"
                " aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a"
                " WHERE p.proname LIKE 'procrastinate\\_%'"
            )
        )
        assert public is False

        # The post scripts dropped what 3.11 code called, and the index it searched.
        gone = conn.execute(
            text(
                "SELECT proname FROM pg_proc WHERE proname IN"
                " ('procrastinate_defer_jobs_v1', 'procrastinate_defer_periodic_job_v2')"
                " UNION ALL SELECT typname FROM pg_type"
                " WHERE typname = 'procrastinate_job_to_defer_v1'"
                " UNION ALL SELECT relname FROM pg_class"
                " WHERE relname = 'procrastinate_jobs_id_lock_idx_v1'"
            )
        ).all()
        assert gone == []
        valid = conn.scalar(
            text(
                "SELECT i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid"
                " WHERE c.relname = 'procrastinate_jobs_todo_doing_lock_idx_v1'"
            )
        )
        assert valid is True
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) >= "0037"
