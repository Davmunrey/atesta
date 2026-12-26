#!/usr/bin/python3
"""Looks at one server every 5 minutes and tells a person when something changes (eu-hosting spec).

    watch.py app | jobs           look, tell, and say this server is alive
    watch.py app | jobs --print   look and print, telling nobody

Each run sends one "alive" mark to CloudWatch, in the AWS account that sign-in and email already
use. An alarm there speaks when the marks stop, so a server that is off cannot stay silent. What it
sends is the server's name and the sentences below: counts and ages, never a customer's data
(rule 2).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

STATE = Path("/var/lib/atesta-watch/problems.json")
UNITS = {
    "app": ("docker", "postgresql@18-main"),
    "jobs": ("docker", "atesta-clamd", "atesta-launcher", "clamav-freshclam"),
}
CONTAINERS = {"app": ("web", "api", "operator"), "jobs": ("worker", "egress")}
GIB = 1024**3
LEAST_FREE = 2 * GIB
MOST_5XX = 5  # in 5 minutes
MOST_P95 = 1.5  # seconds, over 15 minutes
FEWEST_REQUESTS = 20  # fewer say nothing about the 95th percentile
FEWEST_SCANS = 20
MOST_RESTARTS = 3  # of the worker's queues, in 30 minutes: one short fault is not news
OLDEST_COPY = 26 * 3600
OLDEST_SIGNATURES = 3 * 86400  # the worker stops trusting them at 7 days (antivirus.py)
OLDEST_PENDING_MINUTES = 60


def web_problems(entries: Iterable[dict[str, Any]], now: float) -> list[str]:
    """From Caddy's access log: server errors of the last 5 minutes and how slow the last 15 were.
    Only what a service answered counts: a page from the disk is always fast."""
    errors, slow = 0, []
    for entry in entries:
        request = entry.get("request")
        if not isinstance(request, dict) or not request.get("uri", "").startswith(
            ("/api/", "/auth/")
        ):
            continue
        age = now - float(entry.get("ts", 0))
        if entry.get("status", 0) >= 500 and age <= 300:
            errors += 1
        if age <= 900:
            slow.append(float(entry.get("duration", 0)))
    found = []
    if errors >= MOST_5XX:
        found.append(f"{errors} server errors in 5 minutes")
    if len(slow) >= FEWEST_REQUESTS:
        p95 = sorted(slow)[int(len(slow) * 0.95)]
        if p95 > MOST_P95:
            found.append(f"1 in 20 requests takes more than {MOST_P95} s")
    return found


def copy_problems(info: list[dict[str, Any]], now: float) -> list[str]:
    """From `pgbackrest info --output=json`."""
    copies = [b for stanza in info for b in stanza.get("backup", []) if not b.get("error")]
    if not copies:
        return ["the database has no copy"]
    age = now - max(b["timestamp"]["stop"] for b in copies)
    return (
        [f"the last copy of the database is {age / 3600:.0f} hours old"]
        if age > OLDEST_COPY
        else []
    )


def erasure_problems(lines: Iterable[str]) -> list[str]:
    """From the last 24 hours of the erasure task, whose last line is its result (ops/erase.py)."""
    results = [e.get("status") for e in _events(lines) if e.get("event") == "erasure.run"]
    if "failed" in results:
        return ["an erasure of an organization failed"]
    return [] if "finished" in results else ["the erasure task finished no run in 24 hours"]


def evidence_copy_problems(lines: Iterable[str]) -> list[str]:
    """From the last 24 hours of the check of the files' copy (ops/evidence_copy.py): its newest."""
    checks = [e for e in _events(lines) if e.get("event") == "evidence_copy.checked"]
    if not checks:
        return ["nobody has checked the copy of the evidence files in 24 hours"]
    match checks[-1].get("status"):
        case "complete":
            return []
        case "missing":
            return [f"{checks[-1].get('missing')} evidence files are not in their copy"]
    return ["the copy of the evidence files cannot be checked"]


def worker_problems(lines: Iterable[str]) -> list[str]:
    """From the worker's last 24 hours. One scan can fail because of a customer's own settings, so
    scans count as in AWS (scan_failure_rate): more than 5% of 20 or more."""
    events = list(_events(lines))
    files = [e.get("status") for e in events if e.get("event") == "file_scans.scanned"]
    scans = [e.get("status") for e in events if e.get("event") == "scan.finished"]
    found = []
    if "failed" in files:
        found.append(f"{files.count('failed')} uploaded files are missing or not the ones recorded")
    if len(scans) >= FEWEST_SCANS and scans.count("failed") > len(scans) * 0.05:
        found.append(f"{scans.count('failed')} of {len(scans)} scans failed in 24 hours")
    return found


def queue_problems(lines: Iterable[str]) -> list[str]:
    """From the worker's last 30 minutes. A queue that stops starts again by itself after 5 seconds
    (lanes.py), so the container stays up while nothing is done: only the log says it."""
    stops = sum(line.startswith(("worker.lane_failed", "worker.lane_ended")) for line in lines)
    return (
        [f"the worker's queues stopped {stops} times in 30 minutes"]
        if stops >= MOST_RESTARTS
        else []
    )


def _events(lines: Iterable[str]) -> Iterable[dict[str, Any]]:
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def change(before: list[str], now: list[str]) -> str | None:
    """The message to send, or None. A number that moves inside the same sentence is not news."""

    def kinds(problems: list[str]) -> set[str]:
        return {re.sub(r"\d+", "#", p) for p in problems}

    if kinds(before) == kinds(now):
        return None
    return "\n".join(f"- {p}" for p in now) if now else "Everything is back to normal."


def _run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, timeout=60, check=True).stdout  # noqa: S603


def _log(container: str, since: str) -> list[str]:
    name = f"CONTAINER_NAME={container}"
    return _run("journalctl", name, "--since", since, "-o", "cat", "--no-pager").splitlines()


def _units(role: str) -> list[str]:
    names = [
        *UNITS[role],
        *_run("systemctl", "list-units", "--failed", "--plain", "--no-legend").split(),
    ]
    names = [n for n in names if n in UNITS[role] or n.startswith("atesta-")]
    down = []
    for name in dict.fromkeys(names):
        state = subprocess.run(  # noqa: S603
            ["systemctl", "is-active", name],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        if state not in ("active", "inactive") or (state == "inactive" and name in UNITS[role]):
            down.append(f"{name} is {state}")
    return down


def _containers(role: str) -> list[str]:
    up = set(_run("docker", "ps", "--format", "{{.Names}}").split())
    return [
        f"the {name} is not running" for name in CONTAINERS[role] if f"atesta-{name}-1" not in up
    ]


def _disks(role: str) -> list[str]:
    paths = {"/": "the disk"} | (
        {"/var/lib/postgresql": "the database disk"} if role == "app" else {}
    )
    free = {name: shutil.disk_usage(path).free for path, name in paths.items()}
    return [
        f"{name} has {size / GIB:.1f} GB left" for name, size in free.items() if size < LEAST_FREE
    ]


def _sql(query: str) -> str:
    return _run("runuser", "-u", "postgres", "--", "psql", "-d", "atesta", "-Atqc", query).strip()


def _archive() -> list[str]:
    failing = _sql(
        "SELECT coalesce(last_failed_time > coalesce(last_archived_time, '-infinity'), false)"
        " FROM pg_stat_archiver"
    )
    return ["the database's changes are not reaching the copies"] if failing == "t" else []


def _pending() -> list[str]:
    count = int(
        _sql(
            "SELECT count(*) FROM evidence e WHERE source_type = 'upload'"  # noqa: S608 - a constant
            f" AND created_at < now() - interval '{OLDEST_PENDING_MINUTES} minutes'"
            " AND NOT EXISTS (SELECT 1 FROM evidence_file_scans s"
            " WHERE s.organization_id = e.organization_id AND s.evidence_id = e.id)"
        )
    )
    return [f"{count} files have waited more than an hour for the antivirus"] if count else []


def _signatures() -> list[str]:
    files = [*Path("/var/lib/clamav").glob("daily.c[lv]d")]
    age = time.time() - max((f.stat().st_mtime for f in files), default=0)
    return ["the antivirus signatures are more than 3 days old"] if age > OLDEST_SIGNATURES else []


def _copies() -> list[str]:
    raw = _run(
        "runuser", "-u", "postgres", "--", "pgbackrest", "--stanza=atesta", "--output=json", "info"
    )
    return copy_problems(json.loads(raw), time.time())


CHECKS: dict[str, tuple[tuple[str, Callable[[], list[str]]], ...]] = {
    "app": (
        ("the web", lambda: web_problems(_events(_log("atesta-web-1", "-15min")), time.time())),
        ("the copies", _copies),
        ("the changes on their way to the copies", _archive),
        ("the files waiting", _pending),
    ),
    "jobs": (
        ("the worker", lambda: worker_problems(_log("atesta-worker-1", "-24h"))),
        ("the worker's queues", lambda: queue_problems(_log("atesta-worker-1", "-30min"))),
        ("the signatures", _signatures),
        ("the erasures", lambda: erasure_problems(_unit_log("atesta-erasure"))),
        (
            "the copy of the files",
            lambda: evidence_copy_problems(_unit_log("atesta-evidence-copy")),
        ),
    ),
}


def _unit_log(unit: str) -> list[str]:
    since = ("--since", "-24h", "-o", "cat", "--no-pager")
    return _run("journalctl", "-u", f"{unit}.service", *since).splitlines()


def look(role: str) -> list[str]:
    """Every check answers: one that cannot is itself a problem, never a pass."""
    checks = (
        ("the services", lambda: _units(role)),
        ("the containers", lambda: _containers(role)),
        ("the disks", lambda: _disks(role)),
        *CHECKS[role],
    )
    found: list[str] = []
    for name, check in checks:
        try:
            found += check()
        except Exception as error:  # noqa: BLE001 - said, never hidden
            found.append(f"could not check {name} ({type(error).__name__})")
    return found


def tell(role: str, message: str | None) -> None:
    import boto3  # type: ignore[import-untyped]  # Debian's python3-boto3, on the server only

    region = os.environ["AWS_DEFAULT_REGION"]
    if message is not None:
        boto3.client("sns", region_name=region).publish(
            TopicArn=os.environ["ATESTA_ALERT_TOPIC"],
            Subject=f"Atesta: server {role}",
            Message=f"{message}\n\nOn the server: sudo /opt/atesta/watch.py {role} --print",
        )
    boto3.client("cloudwatch", region_name=region).put_metric_data(
        Namespace="Atesta/ovh",
        MetricData=[
            {"MetricName": "Alive", "Dimensions": [{"Name": "Server", "Value": role}], "Value": 1.0}
        ],
    )


def main(role: str, only_print: bool) -> None:
    found = look(role)
    print("\n".join(found) or "nothing to report")
    if only_print:
        return
    before = json.loads(STATE.read_text()) if STATE.exists() else []
    tell(role, change(before, found))
    STATE.write_text(
        json.dumps(found)
    )  # after telling: a message that did not leave is tried again


if __name__ == "__main__":
    main(sys.argv[1], "--print" in sys.argv[2:])
