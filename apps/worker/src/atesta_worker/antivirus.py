"""Our own antivirus, where no cloud service scans the bucket (eu-hosting spec, ADR-022).

clamd runs unmodified as its own process; the worker talks to it over a Unix socket and links none
of its code. A file is clean only when clamd read every byte of the recorded file and answered OK
with fresh signatures. An outage raises, so the job is tried again and the file stays blocked.
"""

import hashlib
import socket
import struct
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from atesta_api.modules.evidence.api import (
    EvidenceStore,
    ObjectMissingError,
    UploadedFile,
    file_to_scan,
    record_file_scan,
    store_from_env,
)
from atesta_api.modules.notifications.api import queue_event

from atesta_worker.context import org_session

MAX_SIGNATURE_AGE = timedelta(days=7)
TIMEOUT_SECONDS = 180.0  # clamd gives up on a file after 120 (infra/ovh/files/jobs/clamd.conf)
_CHUNK = 64 * 1024
_MAX_ANSWER = 4096
# What clamd reports when it could not look inside: a password, or a limit it reached. Neither is
# malware, and neither is clean.
_UNREADABLE = ("Heuristics.Encrypted.", "Heuristics.Limits.Exceeded")


class AntivirusUnavailableError(Exception):
    """clamd is not there, did not answer as expected, or its signatures are old."""


@dataclass(frozen=True, slots=True)
class Clamd:
    path: str  # its Unix socket
    timeout: float = TIMEOUT_SECONDS

    def _ask(self, command: bytes, body: bytes | None = None) -> str:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(self.timeout)
                connection.connect(self.path)
                connection.sendall(b"z" + command + b"\0")
                if body is not None:
                    for start in range(0, len(body), _CHUNK):
                        chunk = body[start : start + _CHUNK]
                        connection.sendall(struct.pack("!I", len(chunk)) + chunk)
                    connection.sendall(struct.pack("!I", 0))
                answer = b""
                while not answer.endswith(b"\0"):
                    part = connection.recv(_MAX_ANSWER)
                    if not part or len(answer) > _MAX_ANSWER:
                        raise AntivirusUnavailableError("answer")
                    answer += part
        except OSError as error:
            raise AntivirusUnavailableError(type(error).__name__) from None
        return answer[:-1].decode("utf-8", "replace")

    def check_signatures(self, now: datetime) -> None:
        """Its answer: `ClamAV 1.5.5/27863/Thu Dec 25 09:26:01 2026`, in the server's UTC."""
        parts = self._ask(b"VERSION").split("/", 2)
        try:
            built = datetime.strptime(parts[2], "%a %b %d %H:%M:%S %Y").replace(tzinfo=UTC)
        except (IndexError, ValueError):
            raise AntivirusUnavailableError("signatures") from None
        if now - built > MAX_SIGNATURE_AGE:
            raise AntivirusUnavailableError("old signatures")

    def scan(self, data: bytes) -> str:
        """The result as the evidence record names it. Anything but OK or FOUND raises."""
        answer = self._ask(b"INSTREAM", data)
        if answer == "stream: OK":
            return "no_threats_found"
        if answer.startswith("stream: ") and answer.endswith(" FOUND"):
            found = answer.removeprefix("stream: ")
            return "unsupported" if found.startswith(_UNREADABLE) else "threats_found"
        raise AntivirusUnavailableError("answer")


@dataclass(frozen=True, slots=True)
class AntivirusConfig:
    clamd: Clamd
    store: EvidenceStore


_config: AntivirusConfig | None = None


def configure(config: AntivirusConfig | None) -> None:
    global _config
    _config = config


def config_from_env(env: Mapping[str, str]) -> AntivirusConfig | None:
    path = env.get("ATESTA_CLAMD_SOCKET")
    if path is None:
        return None
    store = store_from_env(env)
    if store is None or not store.scan_queued:
        raise ValueError(
            "ATESTA_CLAMD_SOCKET needs ATESTA_EVIDENCE_STORE=s3 and ATESTA_EVIDENCE_SCANNER=clamd"
        )
    return AntivirusConfig(Clamd(path), store)


def hides_a_part(data: bytes) -> bool:
    """A zip (an Office file is one) with a part whose size is only in its ZIP64 field.

    clamd 1.4 and 1.5 skip such a part and still answer OK (seen with the EICAR file, 2026-12-25). A
    file of 25 MiB never needs that field. Only the fixed fields of each header are read here: at a
    local header the flags are at 6 and the sizes at 18; at a central one, the sizes are at 20. With
    the flag 8 the sizes come after the data, which clamd does read."""
    if not data.startswith(b"PK"):
        return False
    full = b"\xff" * 4
    for signature, sizes in ((b"PK\x03\x04", 18), (b"PK\x01\x02", 20)):
        at = data.find(signature)
        while at >= 0:
            later = signature == b"PK\x03\x04" and data[at + 6 : at + 7] and data[at + 6] & 8
            if not later and full in (
                data[at + sizes : at + sizes + 4],
                data[at + sizes + 4 : at + sizes + 8],
            ):
                return True
            at = data.find(signature, at + 1)
    return False


def _result(config: AntivirusConfig, file: UploadedFile) -> tuple[str, str | None]:
    """The status and the version read. Bytes that are not the recorded ones are never clean."""
    try:
        data, version = config.store.read_latest(file.storage_key, file.size + 1)
    except ObjectMissingError:
        return "failed", None
    if len(data) != file.size or hashlib.sha256(data).hexdigest() != file.sha256:
        return "failed", version
    status = config.clamd.scan(data)
    if status == "no_threats_found" and hides_a_part(data):
        status = "unsupported"
    return status, version


def scan(organization_id: str, evidence_id: str) -> str | None:
    """Scan the file and record its result; None when there is nothing left to record."""
    if _config is None:
        raise AntivirusUnavailableError("not configured")
    org, evidence = uuid.UUID(organization_id), uuid.UUID(evidence_id)
    with org_session(organization_id) as session:
        file = file_to_scan(session, org, evidence)
    if file is None:
        return None
    _config.clamd.check_signatures(datetime.now(UTC))
    status, version = _result(_config, file)
    with org_session(organization_id) as session:
        recorded = record_file_scan(
            session,
            org,
            evidence,
            storage_key=file.storage_key,
            status=status,
            object_version=version,
        )
        if recorded is None:  # another run of the same job was first: its result stands
            return None
        queue_event(session, org, recorded.event_id, recorded.action)
    return status
