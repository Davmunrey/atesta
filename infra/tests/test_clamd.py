"""The real clamd with the settings of the server (infra/ovh/files/jobs/clamd.conf), one signature.

Skipped where clamd is not installed. The signature is written here, so nothing is downloaded: this
proves the protocol and the settings, not how much malware the public signatures catch."""

import hashlib
import io
import re
import secrets
import shutil
import subprocess
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from atesta_worker.antivirus import AntivirusUnavailableError, Clamd, hides_a_part

CONF = Path(__file__).parents[1] / "ovh" / "files" / "jobs" / "clamd.conf"
MARK = b"atesta-antivirus-test-" + b"0123456789abcdef" * 4


def test_it_listens_on_a_socket_only_and_reports_what_it_could_not_read() -> None:
    settings = dict(
        line.split(" ", 1)
        for line in CONF.read_text().splitlines()
        if line and not line.startswith("#")
    )
    assert not {"TCPSocket", "TCPAddr"} & set(settings)
    assert settings["LocalSocketMode"] == "660"
    assert settings["AlertExceedsMax"] == settings["AlertEncrypted"] == "yes"
    assert int(settings["MaxFileSize"][:-1]) > int(settings["MaxScanSize"][:-1])  # both in M
    assert settings["LogClean"] == settings["LeaveTemporaryFiles"] == "no"


@pytest.fixture(scope="module")
def clamd(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Clamd]:
    program = shutil.which("clamd")
    if program is None:
        pytest.skip("clamd is not installed")
    root = tmp_path_factory.mktemp("clamav")
    (root / "db").mkdir()
    (root / "tmp").mkdir()
    (root / "db" / "test.hdb").write_text(
        f"{hashlib.md5(MARK, usedforsecurity=False).hexdigest()}:{len(MARK)}:Atesta.Test\n"
    )
    text = CONF.read_text()
    for old, new in (
        ("/run/atesta-antivirus/clamd.sock", str(root / "clamd.sock")),
        ("/run/atesta-antivirus/tmp", str(root / "tmp")),
        ("/var/lib/clamav", str(root / "db")),
        ("OfficialDatabaseOnly yes", "OfficialDatabaseOnly no"),
    ):
        assert old in text
        text = text.replace(old, new)
    text = re.sub(r"^(User|LocalSocketGroup) .*\n", "", text, flags=re.M)
    (root / "clamd.conf").write_text(text)
    process = subprocess.Popen(  # noqa: S603 - the installed antivirus, on files made here
        [program, "--config-file", str(root / "clamd.conf")],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            if (root / "clamd.sock").exists():
                break
            assert process.poll() is None, "clamd stopped"
            time.sleep(0.1)
        yield Clamd(str(root / "clamd.sock"), timeout=30)
    finally:
        process.terminate()
        process.wait(10)


def zipped(data: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", data)
    return buffer.getvalue()


def test_the_real_one_tells_clean_from_malware_also_inside_an_office_file(clamd: Clamd) -> None:
    assert clamd.scan(b"%PDF-1.7 a policy") == "no_threats_found"
    assert clamd.scan(MARK) == "threats_found"
    assert clamd.scan(zipped(MARK)) == "threats_found"


def test_the_largest_evidence_file_is_scanned_whole(clamd: Clamd) -> None:
    assert clamd.scan(secrets.token_bytes(25 * 1024 * 1024)) == "no_threats_found"


@pytest.mark.parametrize("megabytes", [201, 230, 450])  # between the two limits, and past both
def test_a_file_that_unfolds_past_the_limits_is_not_clean(clamd: Clamd, megabytes: int) -> None:
    assert clamd.scan(zipped(b"\0" * (megabytes * 1024 * 1024))) == "unsupported"


def test_malware_past_the_point_where_the_scan_stops_is_not_clean(clamd: Clamd) -> None:
    hidden = b"\0" * (205 * 1024 * 1024) + MARK
    assert clamd.scan(zipped(hidden)) == "unsupported"


def test_why_the_worker_looks_for_hidden_parts_itself(clamd: Clamd) -> None:
    """When this fails because clamd found it, `hides_a_part` is no longer needed."""
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(buffer, "w") as archive,
        archive.open("word/document.xml", "w", force_zip64=True) as part,
    ):
        part.write(MARK)
    assert clamd.scan(buffer.getvalue()) == "no_threats_found"
    assert hides_a_part(buffer.getvalue())


def test_more_than_the_stream_takes_is_an_outage_not_a_clean_file(clamd: Clamd) -> None:
    with pytest.raises(AntivirusUnavailableError):
        clamd.scan(b"x" * (27 * 1024 * 1024))
