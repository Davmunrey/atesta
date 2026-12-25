"""Talking to clamd (eu-hosting spec): what counts as clean, and what never does. A stand-in answers
over a real Unix socket; infra/tests/test_clamd.py runs the real clamd where it is installed."""

import io
import socket
import struct
import threading
import zipfile
from collections.abc import Buffer, Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from atesta_worker.antivirus import (
    AntivirusUnavailableError,
    Clamd,
    config_from_env,
    hides_a_part,
)
from atesta_worker.jobs import make_blueprint

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


class StandIn:
    """One answer per connection. Keeps what it was sent."""

    def __init__(self, path: Path, answer: bytes) -> None:
        self.received = b""
        self.command = b""
        self._answer = answer
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._socket.bind(str(path))
        self._socket.listen()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        connection, _ = self._socket.accept()
        with connection, connection.makefile("rb") as stream:
            while (byte := stream.read(1)) not in (b"\0", b""):
                self.command += byte
            if self.command == b"zINSTREAM":
                while size := struct.unpack("!I", stream.read(4))[0]:
                    self.received += stream.read(size)
            connection.sendall(self._answer)

    def close(self) -> None:
        self._socket.close()


Serve = Callable[[bytes], tuple[Clamd, StandIn]]


@pytest.fixture
def serve(tmp_path: Path) -> Iterator[Serve]:
    servers: list[StandIn] = []

    def start(answer: bytes) -> tuple[Clamd, StandIn]:
        path = tmp_path / f"{len(servers)}.sock"
        servers.append(StandIn(path, answer))
        return Clamd(str(path), timeout=5), servers[-1]

    yield start
    for server in servers:
        server.close()


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (b"stream: OK\0", "no_threats_found"),
        (b"stream: Win.Test.EICAR_HDB-1 FOUND\0", "threats_found"),
        (b"stream: Heuristics.Encrypted.PDF FOUND\0", "unsupported"),
        (b"stream: Heuristics.Limits.Exceeded.MaxScanSize FOUND\0", "unsupported"),
    ],
)
def test_each_answer_has_one_result(serve: Serve, answer: bytes, status: str) -> None:
    clamd, server = serve(answer)
    data = bytes(range(256)) * 1000  # several chunks
    assert clamd.scan(data) == status
    assert server.command == b"zINSTREAM" and server.received == data


@pytest.mark.parametrize(
    "answer",
    [
        b"INSTREAM size limit exceeded. ERROR\0",
        b"stream: Can't allocate memory ERROR\0",
        b"stream: OK",  # cut short
        b"",
        b"OK\0",
        b"x" * 10_000,
    ],
)
def test_any_other_answer_is_an_outage_and_never_clean(serve: Serve, answer: bytes) -> None:
    clamd, _ = serve(answer)
    with pytest.raises(AntivirusUnavailableError):
        clamd.scan(b"data")


def test_no_antivirus_is_an_outage(tmp_path: Path) -> None:
    with pytest.raises(AntivirusUnavailableError):
        Clamd(str(tmp_path / "none.sock")).scan(b"data")


def test_signatures_up_to_seven_days_old_are_accepted(serve: Serve) -> None:
    clamd, server = serve(b"ClamAV 1.5.5/27863/Fri Dec 18 12:00:01 2026\0")
    clamd.check_signatures(NOW)
    assert server.command == b"zVERSION"


@pytest.mark.parametrize(
    "answer",
    [b"ClamAV 1.5.5/27863/Fri Dec 18 11:59:59 2026\0", b"ClamAV 1.5.5\0", b"UNKNOWN COMMAND\0"],
)
def test_old_or_missing_signatures_stop_the_scan(serve: Serve, answer: bytes) -> None:
    clamd, _ = serve(answer)
    with pytest.raises(AntivirusUnavailableError):
        clamd.check_signatures(NOW)


def test_it_is_off_unless_a_socket_is_named() -> None:
    assert config_from_env({}) is None


def test_it_starts_only_with_a_store_that_queues_its_scans() -> None:
    env = {
        "ATESTA_CLAMD_SOCKET": "/run/clamav/clamd.sock",
        "ATESTA_EVIDENCE_STORE": "s3",
        "ATESTA_EVIDENCE_BUCKET": "b",
        "AWS_DEFAULT_REGION": "gra",
    }
    with pytest.raises(ValueError, match="ATESTA_EVIDENCE_SCANNER"):
        config_from_env(env)
    config = config_from_env({**env, "ATESTA_EVIDENCE_SCANNER": "clamd"})
    assert config is not None and config.clamd.path == "/run/clamav/clamd.sock"


def test_an_outage_is_retried_without_end_and_a_bug_is_not() -> None:
    task = make_blueprint().tasks["scan_file"]
    assert task.queue == "files" and task.retry_strategy is not None
    strategy = task.retry_strategy
    assert strategy.max_attempts is None  # type: ignore[attr-defined]
    retried = strategy.retry_exceptions  # type: ignore[attr-defined]
    assert AntivirusUnavailableError in retried and ValueError not in retried


class Stream(io.RawIOBase):
    """Cannot go back, so zipfile writes the sizes after the data (flag 8), as some tools do."""

    def __init__(self) -> None:
        self.data = b""

    def writable(self) -> bool:
        return True

    def write(self, chunk: Buffer, /) -> int:
        self.data += bytes(chunk)
        return len(bytes(chunk))


def office(*, zip64: bool, streamed: bool = False) -> bytes:
    target = Stream() if streamed else io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        with archive.open("word/document.xml", "w", force_zip64=zip64) as part:
            part.write(b"text" * 100)
    return target.data if isinstance(target, Stream) else target.getvalue()


def test_a_part_that_clamd_skips_is_seen_and_ordinary_files_are_not() -> None:
    assert hides_a_part(office(zip64=True))
    assert not hides_a_part(office(zip64=False))
    assert not hides_a_part(office(zip64=False, streamed=True))
    assert not hides_a_part(office(zip64=True, streamed=True))  # clamd reads this one
    assert not hides_a_part(b"%PDF-1.7 PK\x03\x04" + b"\xff" * 40)
    assert not hides_a_part(b"PK\x03\x04")  # cut short


def test_a_hidden_size_in_the_directory_counts_too() -> None:
    data = bytearray(office(zip64=False))
    at = data.rfind(b"PK\x01\x02")
    data[at + 24 : at + 28] = b"\xff" * 4
    assert hides_a_part(bytes(data))
