"""The worker's two lanes: their settings and the queues each one serves (issue 779)."""

import re
from pathlib import Path

import atesta_api
import pytest
from atesta_api.modules.scanning.api import RUN_QUEUE, RUN_TASK
from atesta_worker.app import build_app
from atesta_worker.lanes import DEFAULT_SCANS_AT_ONCE, other_queues, scans_at_once

URL = "postgresql+psycopg://atesta_app:pw@db.example.com:5432/atesta"


def test_scans_at_once_has_a_default_and_refuses_what_makes_no_sense() -> None:
    assert scans_at_once({}) == DEFAULT_SCANS_AT_ONCE == 1
    assert scans_at_once({"ATESTA_SCANS_AT_ONCE": "20"}) == 20
    for wrong in ("0", "21", "-1", "two", ""):
        with pytest.raises(ValueError, match="1 to 20"):
            scans_at_once({"ATESTA_SCANS_AT_ONCE": wrong})


def test_only_scan_runs_have_the_lane_of_scans() -> None:
    app = build_app(URL, "disable")
    assert [name for name, t in app.tasks.items() if t.queue == RUN_QUEUE] == [RUN_TASK]
    assert RUN_QUEUE not in other_queues(app)


def test_every_queue_the_api_writes_to_is_served() -> None:
    """A job on a queue no lane reads would wait for ever and nobody would be told."""
    written: set[str] = set()
    for path in Path(atesta_api.__file__).parent.rglob("*.py"):
        source = path.read_text()
        written |= set(re.findall(r'\bqueue="([^"]+)"', source))
        written |= set(re.findall(r'\b\w*QUEUE = "([^"]+)"', source))
    assert {"scans", "notifications", "webhooks", RUN_QUEUE} <= written
    assert written <= {*other_queues(build_app(URL, "disable")), RUN_QUEUE}
