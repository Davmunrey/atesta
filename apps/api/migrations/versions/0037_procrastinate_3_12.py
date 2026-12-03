"""Procrastinate 3.11.0 -> 3.12.0 queue schema (ADR-003, ADR-012 amendment 2, issue #514).

Applies the release's five migration scripts, copied verbatim from the procrastinate 3.12.0 wheel
(sha256 14c28c3d24bf77d4a15dfcd8053c7db4a671011eefab337e666ce69290d33932 on PyPI) into
migrations/sql and checked by digest, so no hand-written queue SQL ever runs. They add the
lock_mode enum and column, the v2 defer type and functions, a lock index, and drop what 3.11 code
called (procrastinate_defer_jobs_v1, procrastinate_defer_periodic_job_v2, the (id, lock) index).

Pre and post scripts run in one revision, in release order. procrastinate's post scripts are
safe once no 3.11 code is left, and none runs: nothing is deployed yet
(docs/status/dashboard-readiness.md). The first deploy with live workers needs them split.

Two scripts build or drop an index CONCURRENTLY, which PostgreSQL refuses inside a transaction.
They run in Alembic's autocommit block, which first commits the revisions this run applied before
them. queue_v1.FUNCTIONS then gives the new functions the frozen grants: EXECUTE for atesta_app,
none for PUBLIC.

Revision ID: 0037
Revises: 0036
"""

import hashlib
from pathlib import Path

import queue_v1
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql"

# (script, sha256, runs outside a transaction), in procrastinate's own order: pre, then post.
SCRIPTS = (
    (
        "procrastinate-3.12.0-03.12.00_01_pre_add_lock_mode.sql",
        "66d5117bfbf13c5d462b978cd1e58307a0c25265a067e10f154ddd6672674864",
        False,
    ),
    (
        "procrastinate-3.12.0-03.12.00_02_pre_retry_job_fail_on_queueing_lock_conflict.sql",
        "d85abd4a6c2b4bfbbbc55a19e15cbcf15fbb36d918412f67ec3740e53e090163",
        False,
    ),
    (
        "procrastinate-3.12.0-03.12.00_03_pre_add_todo_doing_lock_index.sql",
        "2c63597473aeaa1aa2f6a378a3c6b86d414d6c1d3ebe94bcb1009982bdeeb133",
        True,
    ),
    (
        "procrastinate-3.12.0-03.12.00_50_post_add_lock_mode.sql",
        "419b7181f707140a205f0df9afa5c1e3e20e0f276930d9dffa04a86ce6c61736",
        False,
    ),
    (
        "procrastinate-3.12.0-03.12.00_51_post_drop_id_lock_index.sql",
        "d4755202bd16ee87bbe2cb8cde828d8fe9b836deb2046c385837cd81f7d9d5dc",
        True,
    ),
)


def script_sql(name: str, expected: str) -> str:
    raw = (SQL / name).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected:
        raise RuntimeError(f"procrastinate 3.12.0 script {name} changed (sha256 {digest})")
    return raw.decode("utf-8")


def _run(sql: str) -> None:
    driver = op.get_bind().connection.driver_connection
    if driver is None:
        raise RuntimeError("migration connection has no driver connection")
    driver.execute(sql)


def upgrade() -> None:
    for name, digest, outside_transaction in SCRIPTS:
        sql = script_sql(name, digest)
        if outside_transaction:
            with op.get_context().autocommit_block():
                _run(sql)
        else:
            _run(sql)
    op.execute(queue_v1.FUNCTIONS)


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
