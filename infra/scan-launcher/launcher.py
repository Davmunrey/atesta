"""Starts one scan container per request, on the jobs server (eu-hosting spec, ADR-022).

It is the only process that controls containers and the only one that reads the connectors'
credentials. The worker talks to it over a Unix socket and can name an organization, a scan, an
attempt and a provider, nothing else: the image, the limits, the network and the credential files
are decided here. Run by the server's own Python under systemd, with Debian's python3-cryptography.

Request:  one JSON line {organization_id, scan_id, attempt, provider, job_size}, then the job file.
          A connector's adds {connection_id, key_size} and, last, its key as the API sealed it
          (connections/sealing.py), which opens for that organization, connection and provider only.
Answer:   one JSON line {exit_code, files: [{name, size}]}, then the files' bytes, manifest last.

A connector's scan runs on a network of its own, whose proxy knows that provider's hosts only.

    launcher.py --new-key <folder>    makes a private key that opens them, prints the public one
"""

import base64
import hashlib
import json
import logging
import os
import re
import shutil
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CREDENTIAL_UNAVAILABLE = 11  # scanner/atesta_scanner/exits.py
ENGINE_FAILED = 20
TIMEOUT = 21
OUTPUT_INVALID = 30
MAX_HEADER = 4096
MAX_JOB = 1024 * 1024
MAX_KEY = 64 * 1024
MAX_OUTPUT = 128 * 1024 * 1024  # the ingestion reads 100 MiB at most
MANIFEST = "manifest.json"
MODES = {"m365": ("scan",), "google_workspace": ("verify", "scan")}
_CONNECTOR = re.compile(r"[a-z][a-z0-9]{1,31}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_IMAGE = re.compile(r"[a-z0-9./:_-]+@sha256:[0-9a-f]{64}")
# The same limits as scanning/local.py, which infra/tests/test_scan_launcher.py compares.
HARDENING = (
    *("--user", "10001", "--read-only", "--tmpfs", "/work", "--tmpfs", "/home/scanner"),
    *("--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--cpus", "2", "--memory", "4g"),
)
# The API's half of this format is connections/sealing.py.
VERSION = b"\x01"
LABEL = b"grulla connector key v1"
HEAD = 41  # the version, 8 bytes that name the private key, and the message's own public key
# Nobody but the proxy is on a connector's network, not even this server.
ISOLATED = ("--internal", "--opt", "com.docker.network.bridge.gateway_mode_ipv4=isolated")
PROXY_READY = "starting workers"  # Envoy says so once it listens
log = logging.getLogger("atesta.launcher")


class RequestError(ValueError):
    """The request is not one the worker writes."""


@dataclass(frozen=True)
class Settings:
    image: str  # pinned by digest
    credentials: Path  # root only: m365-scanner.json, google-<org>.json, google-verifier-<org>.json
    spool: Path  # a tmpfs: scan outputs never reach the disk of this server
    keys: Path  # root only: <id>.key, the private keys that open the connectors' sealed ones
    egress: str  # the proxy's image, pinned by digest
    network: str = "atesta-scan"  # internal: only the egress proxy is on it
    outside: str = "atesta_out"  # the way out of a connector's own proxy (jobs/compose.yaml)
    proxy: str = "http://egress:3128"
    timeout: int = 3600  # per container run
    docker: str = "docker"

    def __post_init__(self) -> None:
        if not all(_IMAGE.fullmatch(image) for image in (self.image, self.egress)):
            raise ValueError("the images must be pinned by digest")


@dataclass(frozen=True)
class Request:
    organization_id: str
    scan_id: str
    attempt: int
    provider: str
    job: bytes
    connection_id: str = ""  # a connector's only, and its sealed key
    key: bytes = b""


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
    provider = data.get("provider") if isinstance(data, dict) else None
    if not isinstance(provider, str) or not (provider in MODES or _CONNECTOR.fullmatch(provider)):
        raise RequestError("unexpected request")
    connector = provider not in MODES
    if data.keys() != (keys | {"connection_id", "key_size"} if connector else keys):
        raise RequestError("unexpected request")
    connection = _uuid(data["connection_id"]) if connector else ""
    size = _size(data["job_size"], MAX_JOB)
    key_size = _size(data["key_size"], MAX_KEY) if connector else 0
    job, key = stream.read(size), stream.read(key_size)
    if (len(job), len(key)) != (size, key_size):
        raise RequestError("the request is cut short")
    return Request(
        _uuid(data["organization_id"]),
        _uuid(data["scan_id"]),
        _size(data["attempt"], 1000),
        provider,
        job,
        connection,
        key,
    )


def _private(path: Path) -> bytes | None:
    """A file nobody else can read, or None. Never echoes it (rule 2)."""
    try:
        return None if stat.S_IMODE(path.stat().st_mode) & 0o077 else path.read_bytes()
    except OSError:
        return None


def _secret(path: Path) -> dict[str, object] | None:
    try:
        data = json.loads(_private(path) or b"")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def new_key(folder: Path) -> str:
    """Makes one more private key and returns its public half, for ATESTA_CREDENTIAL_PUBLIC_KEY.
    The ones before stay: they open what was sealed for them."""
    made = X25519PrivateKey.generate()
    public = made.public_key().public_bytes_raw()
    path = folder / f"{hashlib.sha256(public).digest()[:8].hex()}.key"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(made.private_bytes_raw())
    return base64.b64encode(public).decode()


def unseal(keys: Path, request: Request) -> bytes | None:
    """A connector's key, or None when it was not sealed for this organization, connection and
    provider, or no private key here opens it."""
    head, body = request.key[:HEAD], request.key[HEAD:]
    if len(head) != HEAD or head[:1] != VERSION:
        return None
    private = _private(keys / f"{head[1:9].hex()}.key")
    if private is None:
        return None
    owner = f"{request.organization_id}/{request.connection_id}/{request.provider}"
    try:
        ours, once = X25519PrivateKey.from_private_bytes(private), head[9:]
        shared = ours.exchange(X25519PublicKey.from_public_bytes(once))
        info = LABEL + once + ours.public_key().public_bytes_raw()
        key = HKDF(SHA256(), 32, salt=None, info=info).derive(shared)
        return ChaCha20Poly1305(key).decrypt(bytes(12), body, head + owner.encode())
    except (InvalidTag, ValueError):
        return None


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


def _docker(settings: Settings, *arguments: str) -> tuple[bool, str]:
    """One command that must be quick: whether it worked, and what it said."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell, checked ids
            [settings.docker, *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, ""
    return done.returncode == 0, done.stdout.decode(errors="replace")


def _start_proxy(settings: Settings, provider: str, network: str) -> bool:
    name = f"{network}-egress"
    made, _ = _docker(
        settings,
        *("run", "-d", "--name", name, "--read-only", "--tmpfs", "/tmp"),  # noqa: S108 - its own
        *("--cap-drop", "ALL", "--security-opt", "no-new-privileges"),
        *("--memory", "128m", "--pids-limit", "128"),
        *("--network", f"name={settings.outside}"),
        *("--network", f"name={network},alias=egress"),
        *(settings.egress, "-c", f"/etc/envoy/connectors/{provider}.yaml"),
        *("--log-level", "info", "--concurrency", "1", "--disable-hot-restart"),
    )
    for _ in range(60 if made else 0):
        answered, said = _docker(settings, "logs", name)
        if PROXY_READY in said:
            return True
        if not answered:
            break
        time.sleep(0.5)
    return False


@contextmanager
def way_out(settings: Settings, request: Request) -> Iterator[str | None]:
    """The network of this scan, or None when it could not be made. A connector's is its own, with a
    proxy that knows that provider's hosts and no other, and both go when the scan ends."""
    if request.provider in MODES:
        yield settings.network
        return
    name = f"atesta-scan-{request.scan_id}-{request.attempt}"
    try:
        made, _ = _docker(settings, "network", "create", *ISOLATED, name)
        yield name if made and _start_proxy(settings, request.provider, name) else None
    finally:
        _docker(settings, "rm", "-f", f"{name}-egress", f"{name}-scan")
        for _ in range(5):  # a container that was killed can still be leaving it
            gone, _ = _docker(settings, "network", "rm", name)
            if gone:
                break
            time.sleep(1)
        else:
            log.warning(json.dumps({"event": "launcher.network_left", "scan_id": request.scan_id}))


def command(
    settings: Settings, request: Request, mode: str, folder: Path, network: str
) -> tuple[str, list[str]]:
    name = f"atesta-scan-{request.scan_id}-{request.attempt}-{mode}"
    return name, [
        *(settings.docker, "run", "-i", "--rm", "--name", name, *HARDENING),
        *("--pids-limit", "512", "--network", network),
        *("--env", f"HTTPS_PROXY={settings.proxy}"),
        *("-v", f"{folder / 'job.json'}:/job/job.json:ro", "-v", f"{folder / 'out'}:/output:rw"),
        *(settings.image, mode),
    ]


def _secret_of(settings: Settings, request: Request, mode: str) -> bytes | None:
    if request.provider in MODES:
        return credential(settings.credentials, request, mode)
    return unseal(settings.keys, request)


def _run(settings: Settings, request: Request, mode: str, folder: Path, network: str) -> int:
    secret = _secret_of(settings, request, mode)
    if secret is None:
        return CREDENTIAL_UNAVAILABLE
    name, argv = command(settings, request, mode, folder, network)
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
    modes = MODES.get(request.provider, ("scan",))
    if _secret_of(settings, request, modes[0]) is None:
        return CREDENTIAL_UNAVAILABLE, []
    folder = Path(tempfile.mkdtemp(prefix="scan-", dir=settings.spool))
    try:
        folder.chmod(0o711)  # the container's user reaches its own two paths and lists nothing
        (folder / "job.json").write_bytes(request.job)
        (folder / "job.json").chmod(0o444)
        (folder / "out").mkdir()
        (folder / "out").chmod(0o777)  # user 10001 writes here; the folder's name is random
        code = ENGINE_FAILED
        with way_out(settings, request) as network:
            for mode in modes if network else ():
                code = _run(settings, request, mode, folder, str(network))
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
    for network in _docker(settings, "network", "ls", "-q", "--filter", "name=^atesta-scan-")[
        1
    ].split():
        _docker(settings, "network", "rm", network)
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
    if sys.argv[1:2] == ["--new-key"]:
        print(new_key(Path(sys.argv[2])))
        return
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    env = os.environ
    settings = Settings(
        image=env["ATESTA_SCAN_IMAGE"],
        credentials=Path(env["ATESTA_SCAN_CREDENTIALS_DIR"]),
        spool=Path(env["ATESTA_SCAN_SPOOL_DIR"]),
        keys=Path(env["ATESTA_CONNECTOR_KEYS_DIR"]),
        egress=env["ATESTA_EGRESS_IMAGE"],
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
