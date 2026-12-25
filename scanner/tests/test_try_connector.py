"""The command that runs one connector against a real account (docs/runbooks/real-account.md)."""

import json
import sys
from pathlib import Path

import pytest
from atesta_core.connectors.definition import DefinitionError
from tools import try_connector

SECRET = "-----BEGIN RSA PRIVATE KEY-----\ns3cret-line\n-----END RSA PRIVATE KEY-----\n"
ACCOUNT = ["--account", "organization=acme", "--account", "app_id=42"]

FAKE = """#!{python}
import json, sys
argv = sys.argv[1:]
mounts = [argv[i + 1] for i, a in enumerate(argv) if a == "-v"]
job, out = mounts[0].split(":")[0], mounts[1].split(":")[0]
seen = {{"argv": argv, "job": json.load(open(job)), "stdin": sys.stdin.read()}}
open({seen!r}, "w").write(json.dumps(seen))
open(out + "/verification.json", "w").write(json.dumps({verification!r}))
rows = {rows!r}
if rows:
    json.dump(rows, open(out + "/atesta.ocsf.json", "w"))
sys.exit({code})
"""


def _finding(check: str, status: str, name: str) -> dict[str, object]:
    root = Path(__file__).resolve().parents[2]
    row = json.loads(
        (root / "scanner/fixtures/synthetic/googleworkspace/scan.ocsf.json").read_bytes()
    )[0]
    row["metadata"]["event_code"], row["status_code"] = check, status
    row["resources"][0]["name"] = name
    return dict(row)


@pytest.fixture
def key(tmp_path: Path) -> Path:
    path = tmp_path / "app.pem"
    path.write_text(SECRET)
    return path


def _docker(tmp_path: Path, code: int = 0, rows: object = (), verdict: str = "ok") -> Path:
    path = tmp_path / "docker"
    verification = {
        "verdict": verdict,
        "tenant_id": "Acme",
        "missing": [],
        "extra": [] if verdict == "ok" else ["contents:write"],
        "limits": [],
        "granted": {},
    }
    text = FAKE.format(
        python=sys.executable,
        seen=str(tmp_path / "seen.json"),
        verification=verification,
        rows=list(rows),  # type: ignore[call-overload]
        code=code,
    )
    path.write_text(text)
    path.chmod(0o755)
    return path


def _run(tmp_path: Path, key: Path, docker: Path, *more: str) -> int:
    return try_connector.main(
        [
            *("github", *ACCOUNT, "--secret", f"private_key={key}", "--docker", str(docker)),
            *("--work", str(tmp_path / "work"), *more),
        ]
    )


def test_the_key_travels_on_stdin_and_nowhere_else(
    tmp_path: Path, key: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [
        _finding("github_organization_members_mfa_required", "PASS", "acme-secret-name"),
        _finding("github_organization_members_mfa_required", "FAIL", "other-name"),
    ]
    assert _run(tmp_path, key, _docker(tmp_path, rows=rows)) == 0
    seen = json.loads((tmp_path / "seen.json").read_text())
    assert json.loads(seen["stdin"]) == {"private_key": SECRET}
    assert "s3cret" not in json.dumps([seen["argv"], seen["job"]])
    assert seen["job"]["account"] == {"organization": "acme", "app_id": "42"}
    shown = capsys.readouterr().out
    assert "verdict: ok" in shown
    assert "github_organization_members_mfa_required: 1 passed, 1 failed" in shown
    assert "s3cret" not in shown and "acme-secret-name" not in shown
    assert "github_repository_secret_scanning_enabled: no result" in shown
    assert not (tmp_path / "work").exists()


def test_a_key_that_writes_is_shown_as_refused(
    tmp_path: Path, key: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docker = _docker(tmp_path, code=10, verdict="over_privileged")
    assert _run(tmp_path, key, docker, "--keep") == 1
    shown = capsys.readouterr().out
    assert "verdict: over_privileged" in shown and "contents:write" in shown
    assert (tmp_path / "work").exists()


def test_an_image_that_is_not_built_is_said(
    tmp_path: Path, key: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(tmp_path, key, _docker(tmp_path, code=125)) == 1
    assert "build it first" in capsys.readouterr().out


@pytest.mark.parametrize(
    "arguments",
    [
        ["github", *ACCOUNT],
        ["github", "--account", "organization=-x", "--account", "app_id=42"],
        ["unknown"],
    ],
    ids=["no key", "malformed account", "unknown connector"],
)
def test_what_is_not_asked_for_stops_before_docker(
    tmp_path: Path, key: Path, arguments: list[str]
) -> None:
    docker = _docker(tmp_path)
    secret = ["--secret", f"private_key={key}"] if "organization=-x" in arguments else []
    with pytest.raises((SystemExit, DefinitionError)):
        try_connector.main([*arguments, *secret, "--docker", str(docker)])
    assert not (tmp_path / "seen.json").exists()


def test_a_key_inside_a_repository_is_refused(tmp_path: Path) -> None:
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    inside = tmp_path / "repo" / "app.pem"
    inside.write_text(SECRET)
    with pytest.raises(SystemExit, match="outside"):
        _run(tmp_path, inside, _docker(tmp_path))
