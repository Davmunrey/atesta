"""The scan launcher and its client together, over a real socket, with a stand-in `docker` that
records what it is given (eu-hosting spec, "Scans")."""

import base64
import importlib.util
import io
import json
import socket
import sys
import threading
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from atesta_api.modules.connections.sealing import seal
from atesta_api.modules.scanning import local
from atesta_api.modules.scanning.api import LauncherRunner, ScanJob

SOURCE = Path(__file__).resolve().parents[1] / "scan-launcher" / "launcher.py"
ORG = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
OTHER = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
SCAN = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
PREFIX = f"{ORG}/scans/{SCAN}/attempt-1/"
CONNECTION = uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
REF = f"sealed:connector/{ORG}/{CONNECTION}"
IMAGE = "registry.example/atesta-scan@sha256:" + "a" * 64
EGRESS = "registry.example/egress@sha256:" + "b" * 64
DOCKER = """#!{python}
import json, pathlib, sys, time
calls = pathlib.Path({calls!r})
with calls.open("a") as handle:
    handle.write(json.dumps({{"argv": sys.argv[1:], "stdin": sys.stdin.read()
                              if sys.argv[1:3] == ["run", "-i"] else ""}}) + "\\n")
if sys.argv[1] == "logs":
    print("all dependencies initialized. starting workers", file=sys.stderr)
if sys.argv[1] == "run" and "-d" not in sys.argv:
    out = pathlib.Path(next(a for a in sys.argv if a.endswith(":/output:rw")).split(":")[0])
    mode = sys.argv[-1]
    {behaviour}
"""
WRITES = '(out / "manifest.json").write_text("m"); (out / "a.json").write_text("a" + mode)'


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("atesta_scan_launcher", SOURCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


launcher = _load()


class MemoryStore:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {PREFIX + "job.json": b'{"job": true}'}

    def write(self, key: str, data: bytes) -> None:
        assert key not in self.data
        self.data[key] = data

    def read(self, key: str) -> bytes:
        if key not in self.data:
            raise FileNotFoundError(key)
        return self.data[key]

    def list(self, prefix: str) -> list[str]:
        return [key for key in self.data if key.startswith(prefix)]


class Rig:
    def __init__(self, root: Path, behaviour: str, timeout: int) -> None:
        self.calls_file, self.store = root / "calls", MemoryStore()
        docker = root / "docker"
        docker.write_text(
            DOCKER.format(python=sys.executable, calls=str(self.calls_file), behaviour=behaviour)
        )
        docker.chmod(0o755)
        self.credentials, self.spool = root / "credentials", root / "spool"
        self.credentials.mkdir()
        self.keys, self.sealed = root / "keys", MemoryStore()
        self.keys.mkdir()
        self.public = base64.b64decode(launcher.new_key(self.keys))
        self.spool.mkdir()
        self.secret("m365-scanner", {"AZURE_CLIENT_ID": "id"})
        self.secret(f"google-{ORG}", {"SCAN_KEY": "s"})
        self.secret(f"google-verifier-{ORG}", {"VERIFY_KEY": "v"})
        settings = launcher.Settings(
            IMAGE,
            self.credentials,
            self.spool,
            keys=self.keys,
            egress=EGRESS,
            timeout=timeout,
            docker=str(docker),
        )
        self.socket = root / "s"
        self.settings = settings
        self.server = launcher.serve(self.socket, settings)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def secret(self, name: str, value: dict[str, str], mode: int = 0o600) -> None:
        path = self.credentials / f"{name}.json"
        path.write_text(json.dumps(value))
        path.chmod(mode)

    def run(self, provider: str = "m365", org: uuid.UUID = ORG) -> int:
        if org != ORG:
            self.store.data[f"{org}/scans/{SCAN}/attempt-1/job.json"] = b"{}"
        runner = LauncherRunner(self.socket, self.store, timeout_seconds=5)
        return runner.run(ScanJob(org, SCAN, 1, provider))

    def seal(self, value: dict[str, str], **owner: object) -> None:
        """What the API leaves in the bucket for this connection, sealed for `owner`."""
        who = {"organization": ORG, "connection": CONNECTION, "provider": "okta", **owner}
        whose = "{organization}/{connection}/{provider}".format(**who)
        self.sealed.data[REF.removeprefix("sealed:")] = seal(
            self.public, whose, json.dumps(value).encode()
        )

    def connector(self, provider: str = "okta", ref: str | None = REF) -> int:
        runner = LauncherRunner(self.socket, self.store, timeout_seconds=5, keys=self.sealed)
        return runner.run(ScanJob(ORG, SCAN, 1, provider, ref))

    @property
    def calls(self) -> list[dict[str, Any]]:
        if not self.calls_file.exists():
            return []
        return [json.loads(line) for line in self.calls_file.read_text().splitlines()]


type Start = Callable[..., Rig]


@pytest.fixture
def start(tmp_path: Path) -> Iterator[Start]:
    rigs: list[Rig] = []

    def make(behaviour: str = WRITES, timeout: int = 5) -> Rig:
        rigs.append(Rig(tmp_path, behaviour, timeout))
        return rigs[-1]

    yield make
    for rig in rigs:
        rig.server.shutdown()
        rig.server.server_close()


def test_a_scan_runs_hardened_and_its_outputs_are_stored_manifest_last(start: Start) -> None:
    rig = start()
    assert rig.run() == 0
    [call] = rig.calls
    argv = call["argv"]
    assert launcher.HARDENING == local._HARDENING  # the local runner's limits, unchanged
    assert " ".join(launcher.HARDENING) in " ".join(argv)
    assert argv[-2:] == [IMAGE, "scan"]
    assert argv[argv.index("--network") + 1] == "atesta-scan"
    assert json.loads(call["stdin"]) == {"AZURE_CLIENT_ID": "id"}
    assert "AZURE_CLIENT_ID" not in " ".join(argv)
    assert list(rig.store.data)[1:] == [PREFIX + "out/a.json", PREFIX + "out/manifest.json"]
    assert list(rig.spool.iterdir()) == []


def test_google_verifies_with_both_keys_then_scans_with_one(start: Start) -> None:
    rig = start()
    assert rig.run("google_workspace") == 0
    assert [call["argv"][-1] for call in rig.calls] == ["verify", "scan"]
    assert [sorted(json.loads(call["stdin"])) for call in rig.calls] == [
        ["SCAN_KEY", "VERIFY_KEY"],
        ["SCAN_KEY"],
    ]


def test_a_refused_verify_never_starts_the_scan(start: Start) -> None:
    rig = start("sys.exit(10)")
    assert rig.run("google_workspace") == 10
    assert len(rig.calls) == 1


def test_an_organization_without_its_own_credential_starts_nothing(start: Start) -> None:
    rig = start()
    assert rig.run("google_workspace", OTHER) == launcher.CREDENTIAL_UNAVAILABLE
    assert rig.calls == []


def test_a_credential_others_can_read_is_refused(start: Start) -> None:
    rig = start()
    rig.secret("m365-scanner", {"AZURE_CLIENT_ID": "id"}, mode=0o644)
    assert rig.run() == launcher.CREDENTIAL_UNAVAILABLE
    assert rig.calls == []


def test_a_link_in_the_outputs_is_never_followed(start: Start) -> None:
    rig = start('(out / "a.json").symlink_to("/etc/passwd")')
    assert rig.run() == launcher.OUTPUT_INVALID
    assert list(rig.store.data) == [PREFIX + "job.json"]


def test_a_run_that_takes_too_long_is_killed(start: Start) -> None:
    rig = start("time.sleep(30)", timeout=1)
    assert rig.run() == launcher.TIMEOUT
    assert rig.calls[-1]["argv"] == ["kill", f"atesta-scan-{SCAN}-1-scan"]


def test_only_so_many_scans_at_once(start: Start) -> None:
    rig = start()
    assert rig.server.slots.acquire(blocking=False)
    assert rig.run() == launcher.ENGINE_FAILED
    assert rig.calls == []


GOOD = {
    "organization_id": str(ORG),
    "scan_id": str(SCAN),
    "attempt": 1,
    "provider": "m365",
    "job_size": 2,
}


@pytest.mark.parametrize(
    "change",
    [
        {"organization_id": "../../etc"},
        {"scan_id": str(SCAN).upper()},
        {"attempt": 0},
        {"attempt": True},
        {"provider": "aws"},
        {"provider": ["m365"]},
        {"job_size": 10**9},
        {"image": "another"},
    ],
)
def test_anything_but_checked_ids_is_refused(change: dict[str, object]) -> None:
    line = json.dumps({**GOOD, **change}).encode() + b"\n{}"
    with pytest.raises(launcher.RequestError):
        launcher.read_request(io.BytesIO(line))


def test_a_job_file_cut_short_is_refused() -> None:
    with pytest.raises(launcher.RequestError):
        launcher.read_request(io.BytesIO(json.dumps(GOOD).encode() + b"\n{"))


def test_an_image_without_a_digest_is_refused(tmp_path: Path) -> None:
    for scan, egress in (("atesta-scan:latest", EGRESS), (IMAGE, "egress:latest")):
        with pytest.raises(ValueError, match="digest"):
            launcher.Settings(scan, tmp_path, tmp_path, tmp_path, egress)


def test_the_socket_is_closed_to_other_users(start: Start) -> None:
    assert start().socket.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "answer",
    [
        b"",
        b"[]\n",
        b'{"exit_code": "0", "files": []}\n',
        b'{"exit_code": 0, "files": [{"name": "../x", "size": 1}]}\nx',
        b'{"exit_code": 0, "files": [{"name": "x", "size": 5}]}\nx',
    ],
)
def test_the_client_refuses_an_answer_it_cannot_trust(tmp_path: Path, answer: bytes) -> None:
    path, store = tmp_path / "s", MemoryStore()
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        server.listen()

        def reply() -> None:
            peer, _ = server.accept()
            with peer:
                peer.recv(65536)
                peer.sendall(answer)

        threading.Thread(target=reply, daemon=True).start()
        with pytest.raises(OSError, match="launcher"):
            LauncherRunner(path, store, timeout_seconds=5).run(ScanJob(ORG, SCAN, 1, "m365"))
    assert list(store.data) == [PREFIX + "job.json"]


def test_a_restart_ends_the_scan_nobody_watches_any_more(start: Start) -> None:
    rig = start(WRITES)
    docker = Path(rig.settings.docker)
    log = rig.calls_file
    docker.write_text(
        f'#!/bin/sh\necho "$@" >>{log}\n[ "$1" = ps ] && printf "aaa\\nbbb\\n" || true\n'
    )
    (rig.spool / "scan-old").mkdir()
    (rig.spool / "scan-old" / "result.json").write_text("a customer's results")
    launcher.clean(rig.settings)
    assert log.read_text().splitlines() == [
        "ps -aq --filter name=^atesta-scan-",
        "rm -f aaa bbb",
        "network ls -q --filter name=^atesta-scan-",
    ]
    assert list(rig.spool.iterdir()) == []


def test_a_connectors_key_is_opened_here_and_its_scan_has_a_way_out_of_its_own(
    start: Start,
) -> None:
    rig = start()
    rig.seal({"token": "s3cret-value"})
    assert rig.connector() == 0
    name = f"atesta-scan-{SCAN}-1"
    verbs = [call["argv"][:2] for call in rig.calls]
    assert verbs == [
        ["network", "create"],
        ["run", "-d"],
        ["logs", f"{name}-egress"],
        ["run", "-i"],
        ["rm", "-f"],
        ["network", "rm"],
    ]
    network, proxy, _, scan, removed, gone = (call["argv"] for call in rig.calls)
    assert "--internal" in network and network[-1] == name
    assert "com.docker.network.bridge.gateway_mode_ipv4=isolated" in network
    assert proxy[proxy.index(EGRESS) + 1 :][:2] == ["-c", "/etc/envoy/connectors/okta.yaml"]
    assert f"name={name},alias=egress" in proxy and "name=atesta_out" in proxy
    assert scan[scan.index("--network") + 1] == name
    assert removed[2:] == [f"{name}-egress", f"{name}-scan"] and gone[-1] == name
    assert json.loads(rig.calls[3]["stdin"]) == {"token": "s3cret-value"}
    assert not any("s3cret-value" in " ".join(call["argv"]) for call in rig.calls)


def test_a_scan_that_takes_too_long_leaves_no_network_nor_proxy(start: Start) -> None:
    rig = start("time.sleep(30)", timeout=1)
    rig.seal({"token": "t"})
    assert rig.connector() == launcher.TIMEOUT
    assert [call["argv"][0] for call in rig.calls][-3:] == ["kill", "rm", "network"]


def test_a_scan_does_not_start_without_its_own_way_out(start: Start) -> None:
    rig = start()
    rig.seal({"token": "t"})
    docker = Path(rig.settings.docker)
    docker.write_text(f'#!/bin/sh\necho "$1 $2" >>{rig.calls_file}\n[ "$1" != run ]\n')
    assert rig.connector() == launcher.ENGINE_FAILED
    assert rig.calls_file.read_text().splitlines() == [
        "network create",
        "run -d",
        "rm -f",
        "network rm",
    ]


@pytest.mark.parametrize(
    "owner", [{"organization": OTHER}, {"connection": OTHER}, {"provider": "aws"}]
)
def test_a_key_sealed_for_another_is_never_opened(start: Start, owner: dict[str, object]) -> None:
    rig = start()
    rig.seal({"token": "t"}, **owner)
    assert rig.connector() == launcher.CREDENTIAL_UNAVAILABLE
    assert rig.calls == []


@pytest.mark.parametrize("position", [0, 5, 20, 60, -1])
def test_a_sealed_key_that_was_changed_is_never_opened(start: Start, position: int) -> None:
    rig = start()
    rig.seal({"token": "t"})
    [key] = rig.sealed.data.keys() - {PREFIX + "job.json"}
    changed = bytearray(rig.sealed.data[key])
    changed[position] ^= 1
    rig.sealed.data[key] = bytes(changed)
    assert rig.connector() == launcher.CREDENTIAL_UNAVAILABLE
    assert rig.calls == []


def test_a_private_key_others_can_read_opens_nothing(start: Start) -> None:
    rig = start()
    rig.seal({"token": "t"})
    [path] = rig.keys.glob("*.key")
    path.chmod(0o644)
    assert rig.connector() == launcher.CREDENTIAL_UNAVAILABLE


def test_the_old_private_key_opens_what_it_sealed_after_a_new_one(start: Start) -> None:
    rig = start()
    rig.seal({"token": "t"})
    before = rig.public
    rig.public = base64.b64decode(launcher.new_key(rig.keys))
    assert rig.public != before
    assert rig.connector() == 0
    rig.store.data = {PREFIX + "job.json": b"{}"}
    rig.seal({"token": "t"})
    assert rig.connector() == 0


@pytest.mark.parametrize(
    "ref",
    [
        None,
        f"local:connector-{CONNECTION}",
        f"sealed:connector/{OTHER}/{CONNECTION}",
        f"sealed:connector/{ORG}/{OTHER}",  # deleted, or never written
    ],
)
def test_a_connection_without_a_key_of_its_own_starts_nothing(
    start: Start, ref: str | None
) -> None:
    rig = start()
    rig.seal({"token": "t"})
    assert rig.connector(ref=ref) == launcher.CREDENTIAL_UNAVAILABLE
    assert rig.calls == []


SEALED = GOOD | {"provider": "okta", "connection_id": str(CONNECTION), "key_size": 1}


@pytest.mark.parametrize(
    "change",
    [
        {"provider": "m365"},  # it has a credential of its own here
        {"provider": "../etc"},
        {"provider": "a" * 40},
        {"connection_id": "x"},
        {"key_size": 10**6},
        {"key": "x"},
    ],
)
def test_a_connectors_request_is_checked_too(change: dict[str, object]) -> None:
    assert launcher.read_request(io.BytesIO(json.dumps(SEALED).encode() + b"\n{}k")).key == b"k"
    line = json.dumps({**SEALED, **change}).encode() + b"\n{}k"
    with pytest.raises(launcher.RequestError):
        launcher.read_request(io.BytesIO(line))
