"""The scan launcher's client (eu-hosting spec, ADR-022): outside AWS, a scan is a request to the
service that owns the containers (infra/scan-launcher), over a Unix socket.

The worker sends ids and the job file and gets the outputs back, which it stores write-once, the
manifest last. It never sees a credential: a connector's key goes along sealed, and only the
launcher opens it (ADR-023).
"""

import json
import re
import socket
from pathlib import Path
from typing import BinaryIO

from atesta_api.modules.scanning.runners import (
    CREDENTIAL_UNAVAILABLE,
    JOB_FILE,
    MANIFEST_FILE,
    ScanJob,
    ScanStore,
    output_prefix,
)

MAX_HEADER = 64 * 1024
MAX_OUTPUT = 128 * 1024 * 1024
RUNS = {"m365": 1, "google_workspace": 2}  # containers per attempt: Google verifies first (D7)
_SEALED = re.compile(r"sealed:(connector/([0-9a-f-]{36})/([0-9a-f-]{36}))")
MARGIN_SECONDS = 120
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


class LauncherError(OSError):
    """The launcher did not answer, or its answer is not what it writes."""


def _answer(stream: BinaryIO) -> tuple[int, list[tuple[str, bytes]]]:
    try:
        head = json.loads(stream.readline(MAX_HEADER))
        code = head["exit_code"]
        listed = [(item["name"], item["size"]) for item in head["files"]]
    except (ValueError, KeyError, TypeError):
        raise LauncherError("the launcher's answer is malformed") from None
    if type(code) is not int or not all(
        isinstance(name, str) and _NAME.fullmatch(name) and type(size) is int and size >= 0
        for name, size in listed
    ):
        raise LauncherError("the launcher's answer is malformed")
    if sum(size for _, size in listed) > MAX_OUTPUT:
        raise LauncherError("the launcher's answer is too large")
    files = []
    for name, size in listed:
        data = stream.read(size)
        if len(data) != size:
            raise LauncherError("the launcher's answer is cut short")
        files.append((name, data))
    return code, files


class LauncherRunner:
    def __init__(
        self,
        socket_path: Path,
        store: ScanStore,
        *,
        timeout_seconds: int,
        keys: ScanStore | None = None,
    ) -> None:
        self._path, self._store, self._timeout = socket_path, store, timeout_seconds
        self._keys = keys  # where the connectors' sealed keys are, if any can be connected

    def _sealed(self, job: ScanJob) -> tuple[str, bytes] | None:
        """The connection's id and its sealed key. None when it is not there: deleted since the
        database was copied, or never written."""
        match = _SEALED.fullmatch(job.credential_ref or "")
        if match is None or self._keys is None or match[2] != str(job.organization_id):
            return None
        try:
            return match[3], self._keys.read(match[1])
        except FileNotFoundError:
            return None

    def run(self, job: ScanJob) -> int:
        own: dict[str, object] = {}
        key = b""
        if job.provider not in RUNS:
            sealed = self._sealed(job)
            if sealed is None:
                return CREDENTIAL_UNAVAILABLE
            connection, key = sealed
            own = {"connection_id": connection, "key_size": len(key)}
        out = output_prefix(job.organization_id, job.scan_id, job.attempt)
        body = self._store.read(out.removesuffix("out/") + JOB_FILE)
        head = {
            "organization_id": str(job.organization_id),
            "scan_id": str(job.scan_id),
            "attempt": job.attempt,
            "provider": job.provider,
            "job_size": len(body),
            **own,
        }
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(self._timeout * RUNS.get(job.provider, 1) + MARGIN_SECONDS)
            client.connect(str(self._path))
            client.sendall(json.dumps(head).encode() + b"\n" + body + key)
            with client.makefile("rb") as stream:
                code, files = _answer(stream)
        # Whatever the order in the answer: a manifest in the store means every output is there.
        for name, data in sorted(files, key=lambda item: item[0] == MANIFEST_FILE):
            self._store.write(out + name, data)
        return code
