"""Procrastinate queue on the real database: grants, ids-only rows, jobs in org context."""

import asyncio
import threading
import time
import uuid
from typing import Any

import pytest
from atesta_api.modules.scanning.api import RUN_QUEUE
from atesta_worker import context, lanes
from atesta_worker.app import build_app
from atesta_worker.lanes import serve
from procrastinate import Blueprint
from sqlalchemy import Engine, text
from sqlalchemy.engine import URL

from .conftest import APP_PASSWORD, ORG_A, ORG_B

QUEUE_TABLES = (
    "procrastinate_jobs",
    "procrastinate_events",
    "procrastinate_periodic_defers",
    "procrastinate_workers",
)


def test_queue_tables_have_no_rls_and_functions_are_not_public(superuser: Engine) -> None:
    with superuser.connect() as conn:
        rls = conn.execute(
            text("SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(:t)"),
            {"t": list(QUEUE_TABLES)},
        ).all()
        functions = conn.execute(
            text(
                "SELECT p.proname, p.prosecdef,"
                " has_function_privilege('atesta_app', p.oid, 'EXECUTE'),"
                " EXISTS (SELECT 1 FROM aclexplode(p.proacl) x WHERE x.grantee = 0)"
                " FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace"
                " AND p.proname LIKE 'procrastinate\\_%'"
            )
        ).all()
    assert sorted(r[0] for r in rls) == sorted(QUEUE_TABLES)
    assert not any(r[1] for r in rls)
    assert len(functions) >= 10
    assert [f for f in functions if f[1] or not f[2] or f[3]] == []


def _app_url(database: URL) -> URL:
    return database.set(username="atesta_app", password=APP_PASSWORD)


def test_worker_runs_jobs_in_their_own_org_context(
    database: URL, app_engine: Engine, superuser: Engine, probe: dict[uuid.UUID, uuid.UUID]
) -> None:
    seen: list[tuple[str, list[str], bool]] = []
    jobs = Blueprint()

    @jobs.task(name="read_probe", queue="test")
    def read_probe(organization_id: str, probe_id: str) -> None:
        with context.org_session(organization_id) as session:
            values = session.execute(text("SELECT v FROM probe ORDER BY v")).scalars().all()
            found = session.execute(
                text("SELECT 1 FROM probe WHERE id = :i"), {"i": uuid.UUID(probe_id)}
            ).first()
        seen.append((organization_id, list(values), found is not None))

    context.configure(app_engine)
    app = build_app(_app_url(database), "disable", extra=(jobs,))
    task = app.tasks["atesta1:read_probe"]

    async def run() -> None:
        async with app.open_async():
            await task.defer_async(organization_id=str(ORG_A), probe_id=str(probe[ORG_A]))
            # Org B's job names org A's row: RLS hides it, the job still succeeds empty-handed.
            await task.defer_async(organization_id=str(ORG_B), probe_id=str(probe[ORG_A]))
            await app.run_worker_async(queues=["test"], wait=False)

    asyncio.run(run())

    assert seen == [(str(ORG_A), ["a"], True), (str(ORG_B), ["b"], False)]
    with superuser.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT args, status::text FROM procrastinate_jobs"
                " WHERE task_name = 'atesta1:read_probe' ORDER BY id"
            )
        ).all()
        conn.execute(text("DELETE FROM procrastinate_jobs WHERE queue_name = 'test'"))
    assert [set(args) for args, _ in rows] == [{"organization_id", "probe_id"}] * 2
    assert [status for _, status in rows] == ["succeeded", "succeeded"]


def test_a_waiting_scan_holds_back_no_other_job(database: URL) -> None:
    """Issue 779: the run waits for its container until the other job has run."""
    other_ran, order = threading.Event(), list[str]()
    jobs = Blueprint()

    @jobs.task(name="wait_for_container", queue=RUN_QUEUE)
    def wait_for_container(scan_id: str) -> None:
        assert other_ran.wait(timeout=20), "the other job waited behind the scan"
        order.append("scan")

    @jobs.task(name="tell_someone", queue="notifications")
    def tell_someone(incident_id: str) -> None:
        order.append("notice")
        other_ran.set()

    app = build_app(_app_url(database), "disable", extra=(jobs,))

    async def run() -> None:
        async with app.open_async():
            await app.tasks["atesta1:wait_for_container"].defer_async(scan_id="s")
            await app.tasks["atesta1:tell_someone"].defer_async(incident_id="i")
            await serve(app, 1, wait=False)

    asyncio.run(run())
    assert order == ["notice", "scan"]


def test_stopping_lets_the_running_job_finish_and_starts_no_other(
    database: URL, superuser: Engine
) -> None:
    started, finished = threading.Event(), list[str]()
    jobs = Blueprint()

    @jobs.task(name="slow", queue="notifications")
    def slow(job_id: str) -> None:
        started.set()
        time.sleep(0.5)
        finished.append(job_id)

    app = build_app(_app_url(database), "disable", extra=(jobs,))

    async def run() -> None:
        async with app.open_async():
            for name in ("first", "second"):
                await app.tasks["atesta1:slow"].defer_async(job_id=name)
            serving = asyncio.create_task(serve(app, 1))
            assert await asyncio.to_thread(started.wait, 20)
            serving.cancel()
            await asyncio.wait([serving], timeout=20)
            assert serving.cancelled()

    asyncio.run(run())
    assert finished == ["first"]
    with superuser.begin() as conn:
        left = conn.execute(
            text(
                "DELETE FROM procrastinate_jobs WHERE task_name = 'atesta1:slow'"
                " RETURNING args ->> 'job_id', status::text"
            )
        )
        # Its result is saved too: the lane with no job must not close the pool before.
        assert {job: status for job, status in left} == {"first": "succeeded", "second": "todo"}


def test_a_lane_that_ends_by_itself_starts_again_while_a_scan_runs(
    database: URL, superuser: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One failed database call ends a Procrastinate worker: the scan goes on, and so do notices."""
    started, noticed, scanned = threading.Event(), threading.Event(), threading.Event()
    jobs = Blueprint()

    @jobs.task(name="long_scan", queue=RUN_QUEUE)
    def long_scan(scan_id: str) -> None:
        started.set()
        if noticed.wait(timeout=20):
            scanned.set()

    @jobs.task(name="late_notice", queue="notifications")
    def late_notice(incident_id: str) -> None:
        noticed.set()

    app = build_app(_app_url(database), "disable", extra=(jobs,))
    real, ends = app.run_worker_async, ["with an error", "without one"]

    async def run_worker(**options: Any) -> None:
        if options["name"] == "scans" or not ends:
            return await real(**options)
        await asyncio.to_thread(started.wait, 20)
        if ends.pop(0) == "with an error":
            raise RuntimeError("the database went away")

    monkeypatch.setattr(app, "run_worker_async", run_worker)
    monkeypatch.setattr(lanes, "_RESTART_SECONDS", 0.01)

    async def run() -> None:
        async with app.open_async():
            await app.tasks["atesta1:long_scan"].defer_async(scan_id="s")
            await app.tasks["atesta1:late_notice"].defer_async(incident_id="i")
            serving = asyncio.create_task(serve(app, 1))
            assert await asyncio.to_thread(scanned.wait, 25)
            serving.cancel()
            await asyncio.wait([serving], timeout=20)
            assert serving.cancelled()

    asyncio.run(run())
    assert ends == []
    with superuser.begin() as conn:
        conn.exec_driver_sql(
            "DELETE FROM procrastinate_jobs"
            " WHERE task_name IN ('atesta1:long_scan', 'atesta1:late_notice')"
        )


def test_old_finished_jobs_are_deleted_and_no_waiting_one(database: URL, superuser: Engine) -> None:
    """Issue 780: succeeded after 7 days, failed after 90, never one that waits or runs."""
    ages = {
        ("succeeded", 6): True,
        ("succeeded", 8): False,
        ("failed", 89): True,
        ("failed", 91): False,
        ("cancelled", 91): False,
        ("todo", 400): True,
        ("doing", 400): True,
    }
    with superuser.begin() as conn:
        for status, days in ages:
            conn.execute(
                text(
                    "INSERT INTO procrastinate_jobs (queue_name, task_name, status)"
                    " VALUES ('old', :name, CAST(:status AS procrastinate_job_status))"
                ),
                {"name": f"{status} {days}", "status": status},
            )
            conn.execute(
                text(
                    "UPDATE procrastinate_events SET at = now() - make_interval(days => :days)"
                    " WHERE job_id = (SELECT id FROM procrastinate_jobs WHERE task_name = :name)"
                ),
                {"name": f"{status} {days}", "days": days},
            )
            # A finished job always has an event; one inserted as finished gets it here.
            conn.execute(
                text(
                    "INSERT INTO procrastinate_events (job_id, type, at)"
                    " SELECT id, 'started', now() - make_interval(days => :days)"
                    " FROM procrastinate_jobs WHERE task_name = :name"
                ),
                {"name": f"{status} {days}", "days": days},
            )
    app = build_app(_app_url(database), "disable")

    async def run() -> None:
        async with app.open_async():
            await app.tasks["atesta:forget_finished_jobs"].defer_async(timestamp=0)
            await app.run_worker_async(queues=["maintenance"], wait=False)

    asyncio.run(run())
    with superuser.begin() as conn:
        left = conn.execute(
            text("DELETE FROM procrastinate_jobs WHERE queue_name = 'old' RETURNING task_name")
        ).scalars()
        kept = set(left)
        conn.execute(text("DELETE FROM procrastinate_jobs WHERE queue_name = 'maintenance'"))
    assert kept == {f"{status} {days}" for (status, days), stays in ages.items() if stays}
