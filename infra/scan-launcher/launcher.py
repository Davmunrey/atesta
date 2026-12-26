"""Starts one scan container per request, on the jobs server (eu-hosting spec, ADR-022).

It is the only process that controls containers and the only one that reads the connectors'
credentials. The worker talks to it over a Unix socket and can name an organization, a scan, an
attempt and a provider, nothing else: the image, the limits, the network and the credential files
are decided here. Standard library only, run by the server's own Python under systemd.

Request:  one JSON line {organization_id, scan_id, attempt, provider, job_size}, then the job file.
Answer:   one JSON line {exit_code, files: [{name, size}]}, then the files' bytes, manifest last.
"""

import json
import logging
import os
import re
import shutil
import socketserver
import stat
import subprocess
import tempfile
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

CREDENTIAL_UNAVAILABLE = 11  # scanner/atesta_scanner/exits.py
ENGINE_FAILED = 20
TIMEOUT = 21
OUTPUT_INVALID = 30
MAX_HEADER = 4096
MAX_JOB = 1024 * 1024
MAX_OUTPUT = 128 * 1024 * 1024  # the ingestion reads 100 MiB at most
MANIFEST = "manifest.json"
MODES = {"m365": ("scan",), "google_workspace": ("verify", "scan")}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_IMAGE = re.compile(r"[a-z0-9./:_-]+@sha256:[0-9a-f]{64}")
# The same limits as scanning/local.py, which infra/tests/test_scan_launcher.py compares.
HARDENING = (
    *("--user", "10001", "--read-only", "--tmpfs", "/work", "--tmpfs", "/home/scanner"),
    *("--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--cpus", "2", "--memory", "4g"),
)
log = logging.getLogger("atesta.launcher")


class RequestError(ValueError):
    """The request is not one the worker writes."""


@dataclass(frozen=True)
class Settings:
    image: str  # pinned by digest
    credentials: Path  # root only: m365-scanner.json, google-<org>.json, google-verifier-<org>.json
    spool: Path  # a tmpfs: scan outputs never reach the disk of this server
    network: str = "atesta-scan"  # internal: only the egress proxy is on it
    proxy: str = "http://egress:3128"
    timeout: int = 3600  # per container run
    docker: str = "docker"

    def __post_init__(self) -> None:
        if not _IMAGE.fullmatch(self.image):
            raise ValueError("the scan image must be pinned by digest")


@dataclass(frozen=True)
class Request:
    organization_id: str
    scan_id: str
    attempt: int
    provider: str
    job: bytes


def _uuid(value: object) -> str:
    try:
        if isinstance(value, str) and str(uuid.UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise RequestError("malformed id")


def _size(value: object, most: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= most:
        raise RequestError("malformed number")
    return value


def read_request(stream: BinaryIO) -> Request:
    line = stream.readline(MAX_HEADER)
    try:
        data: Any = json.loads(line)
    except ValueError:
        raise RequestError("not JSON") from None
    keys = {"organization_id", "scan_id", "attempt", "provider", "job_size"}
    if not isinstance(data, dict) or data.keys() != keys or data["provider"] not in tuple(MODES):
        raise RequestError("unexpected request")
    size = _size(data["job_size"], MAX_JOB)
    job = stream.read(size)
    if len(job) != size:
        raise RequestError("the job file is cut short")
    return Request(
        _uuid(data["organization_id"]),
        _uuid(data["scan_id"]),
        _size(data["attempt"], 1000),
        data["provider"],
        job,
    )


def _secret(path: Path) -> dict[str, object] | None:
    """A credential file nobody else can read, or None. Never echoes the file (rule 2)."""
    try:
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            return None
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def credential(root: Path, request: Request, mode: str) -> bytes | None:
    """What this run needs, found by the organization's id and never by a name in the request.
    A Google verify run holds both keys; its scan run holds the scan key only (D7)."""
    org = request.organization_id
    names = ["m365-scanner"] if request.provider == "m365" else [f"google-{org}"]
    if mode == "verify":
        names.append(f"google-verifier-{org}")
    merged: dict[str, object] = {}
    for name in names:
        part = _secret(root / f"{name}.json")
        if part is None or merged.keys() & part.keys():
            return None
        merged.update(part)
    return json.dumps(merged).encode()


def command(settings: Settings, request: Request, mode: str, folder: Path) -> tuple[str, list[str]]:
    name = f"atesta-scan-{request.scan_id}-{request.attempt}-{mode}"
    return name, [
        *(settings.docker, "run", "-i", "--rm", "--name", name, *HARDENING),
        *("--pids-limit", "512", "--network", settings.network),
        *("--env", f"HTTPS_PROXY={settings.proxy}"),
        *("-v", f"{folder / 'job.json'}:/job/job.json:ro", "-v", f"{folder / 'out'}:/output:rw"),
        *(settings.image, mode),
    ]


def _run(settings: Settings, request: Request, mode: str, folder: Path) -> int:
    secret = credential(settings.credentials, request, mode)
    if secret is None:
        return CREDENTIAL_UNAVAILABLE
    name, argv = command(settings, request, mode, folder)
    try:
        # nosemgrep: subprocess-injection
        return subprocess.run(  # noqa: S603 - fixed argv, no shell, checked ids
            argv,
            input=secret,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=settings.timeout,
            check=False,
        ).returncode
    except subprocess.TimeoutExpired:  # the client died with the timeout, the container did not
        # nosemgrep: subprocess-injection
        subprocess.run(  # noqa: S603 - fixed argv, no shell
            [settings.docker, "kill", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return TIMEOUT
    except OSError:
        return ENGINE_FAILED


def collect(out: Path) -> list[tuple[str, bytes]] | None:
    """The run's files, manifest last, or None when they are not plain files of a bounded size.
    The container wrote them, so a link is never followed."""
    found: list[tuple[str, bytes]] = []
    total = 0
    for entry in sorted(os.scandir(out), key=lambda e: (e.name == MANIFEST, e.name)):
        if not _NAME.fullmatch(entry.name) or not entry.is_file(follow_symlinks=False):
            return None
        try:
            handle = os.open(entry.path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            return None
        with os.fdopen(handle, "rb") as stream:
            data = stream.read(MAX_OUTPUT - total + 1)
        total += len(data)
        if total > MAX_OUTPUT:
            return None
        found.append((entry.name, data))
    return found


def handle(settings: Settings, request: Request) -> tuple[int, list[tuple[str, bytes]]]:
    folder = Path(tempfile.mkdtemp(prefix="scan-", dir=settings.spool))
    try:
        folder.chmod(0o711)  # the container's user reaches its own two paths and lists nothing
        (folder / "job.json").write_bytes(request.job)
        (folder / "job.json").chmod(0o444)
        (folder / "out").mkdir()
        (folder / "out").chmod(0o777)  # user 10001 writes here; the folder's name is random
        code = ENGINE_FAILED
        for mode in MODES[request.provider]:
            code = _run(settings, request, mode, folder)
            if code != 0:
                break  # a refused or failed verify never starts the scan
        files = collect(folder / "out")
        return (OUTPUT_INVALID, []) if files is None else (code, files)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def clean(settings: Settings) -> None:
    """At start: a scan left by the launcher before this one has nobody to stop it at its limit or
    to take its results. The worker tries that attempt again."""
    listed = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [settings.docker, "ps", "-aq", "--filter", "name=^atesta-scan-"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    if listed:
        subprocess.run(  # noqa: S603 - fixed argv, no shell
            [settings.docker, "rm", "-f", *listed], stdout=subprocess.DEVNULL, check=True
        )
    for folder in settings.spool.glob("scan-*"):
        shutil.rmtree(folder)


class _Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path: str, settings: Settings, at_once: int) -> None:
        self.settings, self.slots = settings, threading.BoundedSemaphore(at_once)
        super().__init__(path, _Handler)


class _Handler(socketserver.StreamRequestHandler):
    server: _Server

    def handle(self) -> None:
        self.connection.settimeout(60)
        try:
            request = read_request(self.rfile)  # type: ignore[arg-type]
        except (RequestError, OSError):
            log.warning(json.dumps({"event": "launcher.request_refused"}))
            return
        if not self.server.slots.acquire(blocking=False):
            code, files = ENGINE_FAILED, []  # transient: the worker tries again later
        else:
            try:
                code, files = handle(self.server.settings, request)
            finally:
                self.server.slots.release()
        log.info(
            json.dumps(
                {
                    "event": "launcher.finished",
                    "organization_id": request.organization_id,
                    "scan_id": request.scan_id,
                    "attempt": request.attempt,
                    "exit_code": code,
                }
            )
        )
        listed = [{"name": name, "size": len(data)} for name, data in files]
        self.wfile.write(json.dumps({"exit_code": code, "files": listed}).encode() + b"\n")
        for _, data in files:
            self.wfile.write(data)


def serve(path: Path, settings: Settings, *, at_once: int = 1, group: int | None = None) -> _Server:
    """A socket only its owner and the worker's group can open."""
    path.unlink(missing_ok=True)
    before = os.umask(0o177)
    try:
        server = _Server(str(path), settings, at_once)
    finally:
        os.umask(before)
    if group is not None:
        os.chown(path, -1, group)
        path.chmod(0o660)
    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    env = os.environ
    settings = Settings(
        image=env["ATESTA_SCAN_IMAGE"],
        credentials=Path(env["ATESTA_SCAN_CREDENTIALS_DIR"]),
        spool=Path(env["ATESTA_SCAN_SPOOL_DIR"]),
        timeout=int(env.get("ATESTA_SCAN_TIMEOUT_SECONDS", "3600")),
    )
    clean(settings)
    serve(
        Path(env["ATESTA_SCAN_SOCKET"]),
        settings,
        at_once=int(env.get("ATESTA_SCANS_AT_ONCE", "1")),
        group=int(env["ATESTA_SCAN_SOCKET_GROUP"]),
    ).serve_forever()


if __name__ == "__main__":
    main()
