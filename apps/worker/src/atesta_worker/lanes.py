"""How the worker shares its time (scanner-connectors spec, Scan lifecycle; issue 779).

`run_scan` spends its whole job waiting for a container, up to an hour per attempt. It has a queue
and a lane of its own, so a waiting scan costs a thread and never holds back a notice, a webhook
or a file result. Every other job runs one at a time in the other lane, as before: an ingest reads
a whole scan output into memory, and two at once would need twice the memory.
"""

import asyncio
import logging
import signal
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor

from atesta_api.modules.scanning.api import RUN_QUEUE
from procrastinate import App

_logger = logging.getLogger(__name__)

# Each running scan is a 2 vCPU container, and an AWS account starts with 6 vCPU of Fargate for
# everything (Amazon ECS service quotas, "Fargate On-Demand vCPU resource count"). Two scans and a
# deploy, which doubles the services for a moment, would pass it: raise the quota first.
DEFAULT_SCANS_AT_ONCE = 1
_SCANS_RANGE = range(1, 21)
_SPARE_THREADS = 4  # for the other lane: a waiting scan never takes the last thread
_RESTART_SECONDS = 5.0  # between a lane that ended by itself and the next one


def scans_at_once(env: Mapping[str, str]) -> int:
    raw = env.get("ATESTA_SCANS_AT_ONCE", str(DEFAULT_SCANS_AT_ONCE))
    value = int(raw) if raw.isdigit() else 0
    if value not in _SCANS_RANGE:
        raise ValueError("ATESTA_SCANS_AT_ONCE must be 1 to 20")
    return value


def other_queues(app: App) -> list[str]:
    """Every queue a registered task uses, but the scans' own: a new queue is served at once."""
    return sorted({task.queue for task in app.tasks.values()} - {RUN_QUEUE})


async def _lane(app: App, name: str, queues: list[str], concurrency: int, *, wait: bool) -> None:
    """One lane, started again whenever it ends by itself.

    Procrastinate ends a worker when one database call fails. The other lane goes on meanwhile, so
    a short database fault costs a few seconds of notices, not the scan that is running."""
    while True:
        try:
            await app.run_worker_async(
                name=name,
                queues=queues,
                concurrency=concurrency,
                wait=wait,
                install_signal_handlers=False,  # two workers would replace each other's
            )
        except Exception:
            if not wait:
                raise
            _logger.exception("worker.lane_failed %s", name)
        else:
            if not wait:
                return
            _logger.error("worker.lane_ended %s", name)
        await asyncio.sleep(_RESTART_SECONDS)


async def serve(app: App, scans: int, *, wait: bool = True) -> None:
    """Both lanes until this is cancelled; each then finishes the jobs it is running.

    wait=False returns once both queues are empty (tests)."""
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(scans + _SPARE_THREADS))
    # Cancelled, a group waits for both; `gather` would leave a running scan behind when the idle
    # lane ends, and its result would never be saved.
    async with asyncio.TaskGroup() as lanes:
        lanes.create_task(_lane(app, "scans", [RUN_QUEUE], scans, wait=wait))
        lanes.create_task(_lane(app, "jobs", other_queues(app), 1, wait=wait))


async def _run(app: App, scans: int) -> None:
    async with app.open_async():
        serving = asyncio.create_task(serve(app, scans))
        loop = asyncio.get_running_loop()
        for number in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(number, serving.cancel)
        await asyncio.wait([serving])
        if not serving.cancelled():
            serving.result()


def run(app: App, scans: int) -> None:
    asyncio.run(_run(app, scans))
