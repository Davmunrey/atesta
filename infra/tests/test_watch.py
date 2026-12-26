"""What makes the servers on OVHcloud speak (infra/ovh/files/both/watch.py, eu-hosting spec)."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

NOW = 1_800_000_000.0


def load() -> ModuleType:
    path = Path(__file__).parents[1] / "ovh" / "files" / "both" / "watch.py"
    spec = importlib.util.spec_from_file_location("atesta_watch", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


watch = load()


def hit(age: float, *, status: int = 200, took: float = 0.1, service: str = "api:8000") -> Any:
    line = {"ts": NOW - age, "status": status, "duration": took, "request": {"uri": "/api/v1/me"}}
    return line | ({"service": service} if service else {})


def test_five_server_errors_in_five_minutes_speak_and_four_do_not() -> None:
    errors = [hit(10 * i, status=502) for i in range(5)]
    assert watch.web_problems(errors, NOW) == ["5 server errors in 5 minutes"]
    assert watch.web_problems(errors[:4] + [hit(400, status=500)], NOW) == []
    assert watch.web_problems([hit(1, status=404)] * 9, NOW) == []


def test_slowness_is_the_95th_percentile_of_what_a_service_answered() -> None:
    quick, slow = [hit(600)] * 18, [hit(600, took=2)] * 2
    assert len(watch.web_problems(quick + slow, NOW)) == 1
    assert watch.web_problems([hit(600)] * 99 + [hit(600, took=9)], NOW) == []
    assert watch.web_problems([hit(600, took=9)] * 19, NOW) == []  # too few to say
    assert watch.web_problems([hit(600, took=9, service="")] * 50, NOW) == []
    unasked = [
        hit(600, took=0.001, service="")
    ] * 1000  # what Caddy refuses by itself hides nothing
    assert len(watch.web_problems(unasked + quick + slow, NOW)) == 1
    assert watch.web_problems([hit(1000, took=9)] * 50, NOW) == []  # too old


def test_an_old_a_broken_or_no_copy_speaks() -> None:
    def info(age_hours: float, **more: Any) -> Any:
        return [{"backup": [{"timestamp": {"stop": NOW - age_hours * 3600}, **more}]}]

    assert watch.copy_problems(info(25), NOW) == []
    assert watch.copy_problems(info(30), NOW) == ["the last copy of the database is 30 hours old"]
    assert watch.copy_problems(info(1, error=True), NOW) == ["the database has no copy"]
    assert watch.copy_problems([], NOW) == ["the database has no copy"]


def test_an_erasure_that_failed_or_never_ran_speaks() -> None:
    done, failed = (
        json.dumps({"event": "erasure.run", "status": s}) for s in ("finished", "failed")
    )
    assert watch.erasure_problems(["not json", done]) == []
    assert watch.erasure_problems([failed, done]) == ["an erasure of an organization failed"]
    assert len(watch.erasure_problems(["[1, 2]"])) == 1


def test_a_file_that_is_not_in_its_copy_speaks_and_so_does_no_check() -> None:
    def check(**result: Any) -> str:
        return json.dumps({"event": "evidence_copy.checked", **result})

    missing, done = check(status="missing", missing=3), check(status="complete", missing=0)
    assert watch.evidence_copy_problems([missing, done]) == []  # it arrived since
    assert watch.evidence_copy_problems([done, missing]) == [
        "3 evidence files are not in their copy"
    ]
    assert len(watch.evidence_copy_problems([check(status="failed")])) == 1
    assert len(watch.evidence_copy_problems(["not json"])) == 1


def test_the_worker_speaks_of_files_that_changed_and_of_many_failed_scans() -> None:
    file = json.dumps({"event": "file_scans.scanned", "status": "failed"})
    bad, good = (json.dumps({"event": "scan.finished", "status": s}) for s in ("failed", "scored"))
    assert len(watch.worker_problems([file])) == 1
    assert watch.worker_problems([bad] * 3) == []
    assert watch.worker_problems([bad] + [good] * 19) == []
    assert watch.worker_problems([bad] * 2 + [good] * 18) == ["2 of 20 scans failed in 24 hours"]


def test_the_worker_speaks_when_its_queues_keep_stopping() -> None:
    stops = ["worker.lane_failed scans", "Traceback (most recent call last):"]
    stops += ["worker.lane_ended other", "worker.lane_failed scans"]
    assert watch.queue_problems(stops[:3]) == []
    assert watch.queue_problems(stops) == ["the worker's queues stopped 3 times in 30 minutes"]


def test_only_what_changes_is_news() -> None:
    assert watch.change([], []) is None
    assert watch.change([], ["the web has 5 errors"]) == "- the web has 5 errors"
    assert watch.change(["the web has 5 errors"], ["the web has 9 errors"]) is None
    assert watch.change(["the web has 5 errors"], []) == "Everything is back to normal."
    assert watch.change(["a is failed"], ["a is failed", "b is failed"]) is not None


@pytest.mark.parametrize("role", ["app", "jobs"])
def test_a_check_that_cannot_answer_is_a_problem(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*command: str) -> str:
        raise OSError("a detail that stays here")

    monkeypatch.setattr(watch, "_run", broken)
    found = watch.look(role)
    assert len(found) >= len(watch.CHECKS[role])
    assert "could not check the containers (OSError)" in found
    assert "a detail" not in " ".join(found)
