"""One wrapper run, end to end, with a fake Prowler (scanner-connectors spec, Wrapper)."""

import base64
import hashlib
import io
import json
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
from atesta_core.accounts import Account
from atesta_core.manifest import verify_manifest
from atesta_scanner import __main__ as cli
from atesta_scanner import run as run_module
from atesta_scanner.accounts import ACCOUNTS_FILE
from atesta_scanner.exits import ExitCode
from atesta_scanner.job import Job, JobError, load_job
from atesta_scanner.run import (
    VERIFICATION_FILE,
    DirectorySink,
    OutputExistsError,
    Verifier,
    read_credential,
    run_scan,
)
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic" / "m365"
GOOGLE_FIXTURES = FIXTURES.parent / "googleworkspace"
TENANT = "11111111-1111-4111-8111-111111111111"
SECRET = {  # Grulla's one M365 certificate: the tenant comes from the job (D5)
    "AZURE_CLIENT_ID": "22222222-aaaa-4bbb-8ccc-333333333333",
    "M365_CERTIFICATE_CONTENT": "TUlJS0h5LXRlc3QtY2VydGlmaWNhdGUtY29udGVudA==",
}
JOB = {
    "organization_id": "aaaaaaaa-0000-4000-8000-000000000001",
    "scan_id": "dddddddd-0000-4000-8000-000000000001",
    "attempt": 1,
    "provider": "m365",
    "tenant": TENANT,
    "excluded": ["teams_meeting_recording_disabled"],
    "allowlist_version": "m365-v1",
}

FAKE = """#!{python}
import json, os, sys
argv = sys.argv[1:]
out = argv[argv.index("-o") + 1]
log = argv[argv.index("--log-file") + 1]
with open(log, "w") as f:
    f.write("env " + " ".join(sorted(os.environ)) + "\\n")
    f.write("argv " + " ".join(argv) + "\\n")
    cert = os.environ.get("M365_CERTIFICATE_CONTENT", "")
    f.write("ERROR pwsh: [Convert]::FromBase64String(" + cert + ")\\n")
print("stdout never reaches the container log", os.environ.get("M365_CERTIFICATE_CONTENT"))
{body}
"""
WRITE_OUTPUT = """
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "prowler.ocsf.json"), "wb") as f:
    f.write(open({fixture!r}, "rb").read())
sys.exit(0)
"""


REAL_VERIFY_JOB = run_module.verify_job  # before the autouse stand-in replaces it


def verdict(name: str, **fields: object) -> Verifier:
    """A verifier standing in for Entra and Graph (test_verify_m365 covers the real one)."""

    def verifier(job: Job, credential: Mapping[str, str], full: bool) -> dict[str, object]:
        return {"verdict": name, "tenant_id": job.tenant, **fields}

    return verifier


@pytest.fixture(autouse=True)
def verified(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every run here verifies `ok` unless a test passes its own verifier."""
    monkeypatch.setattr(run_module, "verify_job", verdict("ok"))


def fake_prowler(tmp_path: Path, body: str) -> str:
    path = tmp_path / "prowler"
    path.write_text(FAKE.format(python=sys.executable, body=body))
    path.chmod(0o755)
    return str(path)


def with_metadata(tmp_path: Path, fixture: str = "scan.ocsf.json") -> Path:
    findings = json.loads((FIXTURES / fixture).read_bytes())
    for finding in findings:
        for resource in finding["resources"]:
            resource["data"] = {"metadata": {"userPrincipalName": "person@fixture.example"}}
    path = tmp_path / "raw.ocsf.json"
    path.write_text(json.dumps(findings))
    return path


def scan(tmp_path: Path, body: str, credential: dict[str, str] | None = None) -> ExitCode:
    work, output = tmp_path / "work", tmp_path / "output"
    executable = fake_prowler(tmp_path, body)
    sink = DirectorySink(output)
    return run_scan(
        load_job(json.dumps(JOB).encode()), credential or SECRET, sink, work, executable
    )


def files(tmp_path: Path) -> list[str]:
    return sorted(p.name for p in (tmp_path / "output").iterdir())


def test_a_successful_run_writes_stripped_output_scrubbed_log_and_manifest_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HTTPS_PROXY", raising=False)  # test_clouds.py has the run behind a proxy
    raw = with_metadata(tmp_path)
    assert scan(tmp_path, WRITE_OUTPUT.format(fixture=str(raw))) is ExitCode.DONE
    output = tmp_path / "output"
    assert files(tmp_path) == [
        "manifest.json",
        "prowler.log",
        "prowler.ocsf.json",
        VERIFICATION_FILE,
    ]
    assert (output / "manifest.json").stat().st_mtime_ns >= (
        output / "prowler.ocsf.json"
    ).stat().st_mtime_ns
    manifest = (output / "manifest.json").read_bytes()
    verified = verify_manifest(manifest, lambda name: (output / name).read_bytes(), 10**8)
    assert set(verified) == {"prowler.log", "prowler.ocsf.json"}
    entry = next(e for e in json.loads(manifest)["files"] if e["name"] == "prowler.ocsf.json")
    assert entry["raw_sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest()
    assert b"person@fixture.example" not in (output / "prowler.ocsf.json").read_bytes()
    log = (output / "prowler.log").read_text()
    assert SECRET["M365_CERTIFICATE_CONTENT"] not in log
    # The child saw exactly the minimal environment, and the exact argv.
    env_line = next(line for line in log.splitlines() if line.startswith("env "))
    observed_keys = env_line.split()[1:]
    # macOS adds this during Python startup, even when absent from subprocess.run(env=...).
    if sys.platform == "darwin" and "__CF_USER_TEXT_ENCODING" in observed_keys:
        observed_keys.remove("__CF_USER_TEXT_ENCODING")
    assert observed_keys == sorted(
        [
            "AZURE_CLIENT_ID",
            "AZURE_TENANT_ID",
            "HOME",
            "LANG",
            "M365_CERTIFICATE_CONTENT",
            "PATH",
            "POWERSHELL_TELEMETRY_OPTOUT",
            "TMPDIR",
        ]
    )
    assert "--excluded-checks teams_meeting_recording_disabled" in log


def test_a_failed_prowler_keeps_only_the_scrubbed_log(tmp_path: Path) -> None:
    assert scan(tmp_path, "sys.exit(1)") is ExitCode.PROWLER_FAILED
    assert files(tmp_path) == ["prowler.log", VERIFICATION_FILE]
    assert (
        SECRET["M365_CERTIFICATE_CONTENT"] not in (tmp_path / "output" / "prowler.log").read_text()
    )


@pytest.mark.parametrize(
    "body",
    [
        "sys.exit(0)",  # no output file
        "os.makedirs(out, exist_ok=True)\n"
        "open(os.path.join(out, 'prowler.ocsf.json'), 'w').write('{')\n"
        "sys.exit(0)",
    ],
)
def test_missing_or_broken_output_is_invalid(tmp_path: Path, body: str) -> None:
    assert scan(tmp_path, body) is ExitCode.OUTPUT_INVALID
    assert files(tmp_path) == ["prowler.log", VERIFICATION_FILE]


def test_a_finding_from_another_tenant_is_invalid_output(tmp_path: Path) -> None:
    raw = with_metadata(tmp_path, "wrong-tenant.ocsf.json")
    assert scan(tmp_path, WRITE_OUTPUT.format(fixture=str(raw))) is ExitCode.OUTPUT_INVALID
    assert files(tmp_path) == ["prowler.log", VERIFICATION_FILE]


def test_an_incomplete_credential_never_starts_prowler(tmp_path: Path) -> None:
    partial = {k: v for k, v in SECRET.items() if k != "M365_CERTIFICATE_CONTENT"}
    assert scan(tmp_path, "sys.exit(0)", partial) is ExitCode.CREDENTIAL_UNAVAILABLE
    assert not (tmp_path / "output").exists() or files(tmp_path) == []
    assert not (tmp_path / "work" / "prowler.log").exists()


def test_outputs_are_write_once(tmp_path: Path) -> None:
    sink = DirectorySink(tmp_path / "output")
    sink.write("prowler.log", b"x")
    with pytest.raises(OutputExistsError):
        sink.write("prowler.log", b"y")
    with pytest.raises(ValueError, match="name"):
        sink.write("../escape", b"x")


BAD_JOBS = {
    "not json": b"{",
    "unknown key": json.dumps({**JOB, "secret": "x"}).encode(),
    "missing tenant": json.dumps({k: v for k, v in JOB.items() if k != "tenant"}).encode(),
    "empty tenant": json.dumps({**JOB, "tenant": ""}).encode(),
    "bad uuid": json.dumps({**JOB, "scan_id": "nope"}).encode(),
    "attempt zero": json.dumps({**JOB, "attempt": 0}).encode(),
    "unknown provider": json.dumps({**JOB, "provider": "aws"}).encode(),
    "excluded flag": json.dumps({**JOB, "excluded": ["--fixer"]}).encode(),
    "no allowlist": json.dumps({k: v for k, v in JOB.items() if k != "allowlist_version"}).encode(),
    "other provider's allowlist": json.dumps({**JOB, "allowlist_version": "google-v1"}).encode(),
}


@pytest.mark.parametrize("name", sorted(BAD_JOBS))
def test_a_malformed_job_is_refused(name: str) -> None:
    with pytest.raises(JobError):
        load_job(BAD_JOBS[name])


def test_an_activation_job_carries_the_consenting_admin_only_as_a_guid() -> None:
    """admin_oid: the activation scan's binding check (#331); never present otherwise."""
    admin = "8e8e8e8e-0000-4000-8000-000000000005"
    assert load_job(json.dumps({**JOB, "admin_oid": admin}).encode()).admin_oid == admin
    assert load_job(json.dumps(JOB).encode()).admin_oid is None
    for bad in ("not-a-guid", 7, ""):
        with pytest.raises(JobError):
            load_job(json.dumps({**JOB, "admin_oid": bad}).encode())


def test_a_job_reads_back() -> None:
    assert load_job(json.dumps(JOB).encode()) == Job(
        organization_id=JOB["organization_id"],
        scan_id=JOB["scan_id"],
        attempt=1,
        provider="m365",
        tenant=TENANT,
        excluded=("teams_meeting_recording_disabled",),
        allowlist_version="m365-v1",
    )


@pytest.mark.parametrize("raw", [b"", b"[]", b'{"A": 1}', b"not json"])
def test_an_unreadable_credential_is_refused_without_echoing_it(raw: bytes) -> None:
    with pytest.raises(ValueError, match="credential") as error:
        read_credential(raw)
    assert raw.decode() not in str(error.value) or not raw


def test_the_command_line_logs_ids_and_codes_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    raw = with_metadata(tmp_path)
    (tmp_path / "job.json").write_text(json.dumps(JOB))
    monkeypatch.setenv("ATESTA_SCAN_JOB", str(tmp_path / "job.json"))
    monkeypatch.setenv("ATESTA_SCAN_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("ATESTA_SCAN_WORK", str(tmp_path / "work"))
    fake = fake_prowler(tmp_path, WRITE_OUTPUT.format(fixture=str(raw)))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(SECRET).encode())))
    with pytest.raises(SystemExit) as exit_:
        cli.main(["scan"], executable=fake)
    assert exit_.value.code == 0
    out = capfd.readouterr().out
    assert not any(value in out for value in SECRET.values())
    events = [json.loads(line) for line in out.splitlines()]
    assert events[-1] == {
        "event": "scan.wrapper_finished",
        "scan_id": JOB["scan_id"],
        "organization_id": JOB["organization_id"],
        "attempt": 1,
        "exit_code": 0,
    }


def test_the_command_line_exits_with_the_run_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "job.json").write_text(json.dumps(JOB))
    monkeypatch.setenv("ATESTA_SCAN_JOB", str(tmp_path / "job.json"))
    monkeypatch.setenv("ATESTA_SCAN_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("ATESTA_SCAN_WORK", str(tmp_path / "work"))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"not a credential")))
    with pytest.raises(SystemExit) as exit_:
        cli.main(["scan"], executable=fake_prowler(tmp_path, "sys.exit(0)"))
    assert exit_.value.code == ExitCode.CREDENTIAL_UNAVAILABLE
    event = json.loads(capfd.readouterr().out.splitlines()[-1])
    assert event["exit_code"] == ExitCode.CREDENTIAL_UNAVAILABLE


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("incomplete", ExitCode.VERIFICATION_REFUSED),
        ("over_privileged", ExitCode.VERIFICATION_REFUSED),
        ("revoked", ExitCode.VERIFICATION_REFUSED),
        ("transient", ExitCode.VERIFICATION_TRANSIENT),
    ],
)
def test_prowler_never_runs_unless_verification_is_ok(
    tmp_path: Path, name: str, code: ExitCode
) -> None:
    work, output = tmp_path / "work", tmp_path / "output"
    executable = fake_prowler(tmp_path, "sys.exit(0)")
    job = load_job(json.dumps(JOB).encode())
    got = run_scan(job, SECRET, DirectorySink(output), work, executable, verdict(name))
    assert got == code
    assert files(tmp_path) == [VERIFICATION_FILE]  # the report, and no Prowler output or log
    assert json.loads((output / VERIFICATION_FILE).read_text())["verdict"] == name


def test_an_ok_verification_is_kept_beside_the_scan_output(tmp_path: Path) -> None:
    raw = with_metadata(tmp_path)
    assert scan(tmp_path, WRITE_OUTPUT.format(fixture=str(raw))) == ExitCode.DONE
    assert VERIFICATION_FILE in files(tmp_path)


def test_an_unusable_credential_during_verification_is_exit_11(tmp_path: Path) -> None:
    def unusable(job: Job, credential: Mapping[str, str], full: bool) -> dict[str, object]:
        raise run_module.TokenUnavailableError("refused")

    work, output = tmp_path / "work", tmp_path / "output"
    executable = fake_prowler(tmp_path, "sys.exit(0)")
    job = load_job(json.dumps(JOB).encode())
    got = run_scan(job, SECRET, DirectorySink(output), work, executable, unusable)
    assert got == ExitCode.CREDENTIAL_UNAVAILABLE
    assert files(tmp_path) == []


GOOGLE_JOB = {
    **JOB,
    "provider": "google_workspace",
    "tenant": "C0fixture1",
    "excluded": [],
    "allowlist_version": "google-v1",
    "google_subject": "admin@example.es",
    "google_service_accounts": ["333333333333333333333", "444444444444444444444"],
}
SCAN_KEY = {"GOOGLEWORKSPACE_CREDENTIALS_CONTENT": '{"type": "service_account"}'}
VERIFY_KEYS = {**SCAN_KEY, "ATESTA_GOOGLE_VERIFIER_CREDENTIALS_CONTENT": '{"type": "x"}'}


def google_job(**changes: object) -> Job:
    return load_job(json.dumps({**GOOGLE_JOB, **changes}).encode())


def test_a_google_job_carries_its_subject_service_accounts_and_last_verification() -> None:
    job = google_job(verified_since="2026-11-20T09:00:00+00:00")
    assert job.google_subject == "admin@example.es"
    assert job.google_service_accounts == ("333333333333333333333", "444444444444444444444")
    assert job.verified_since is not None and job.verified_since.utcoffset() is not None
    assert google_job().verified_since is None
    assert google_job(tenant="example.es").tenant == "example.es"  # before the first `ok`
    assert "admin@example.es" not in repr(job)  # never logged with the job (rule 2)


BAD_GOOGLE_JOBS = {
    "no subject": {"google_subject": None},
    "subject not an email": {"google_subject": "admin"},
    "subject with a path": {"google_subject": "../admin@example.es"},
    "one service account": {"google_service_accounts": ["333333333333333333333"]},
    "the same account twice": {
        "google_service_accounts": ["333333333333333333333", "333333333333333333333"]
    },
    "an account that is not a number": {"google_service_accounts": ["x" * 21, "4" * 21]},
    "a tenant that is neither": {"tenant": "C0 fixture"},
    "an M365 binding": {"admin_oid": "8e8e8e8e-0000-4000-8000-000000000005"},
    "a time without a zone": {"verified_since": "2026-11-20T09:00:00"},
    "a time that is not one": {"verified_since": "yesterday"},
}


@pytest.mark.parametrize("name", sorted(BAD_GOOGLE_JOBS))
def test_a_malformed_google_job_is_refused(name: str) -> None:
    data = {**GOOGLE_JOB, **BAD_GOOGLE_JOBS[name]}
    data = {k: v for k, v in data.items() if v is not None}
    with pytest.raises(JobError):
        load_job(json.dumps(data).encode())


def test_m365_jobs_never_carry_google_fields() -> None:
    with pytest.raises(JobError):
        load_job(json.dumps({**JOB, "google_subject": "admin@example.es"}).encode())


@pytest.mark.parametrize(("full", "credential"), [(True, VERIFY_KEYS), (False, SCAN_KEY)])
def test_google_verification_uses_the_keys_of_its_run(
    monkeypatch: pytest.MonkeyPatch, full: bool, credential: dict[str, str]
) -> None:
    """verify holds both keys and runs step 3; a scan run holds the scan key only (D7)."""
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(run_module, "load_key", lambda raw: f"key:{raw}")

    def verify_google(mint: object, read: object, target: object, scan: object, verifier: object):
        calls.append({"target": target, "scan": scan, "verifier": verifier})
        return {"verdict": "ok"}

    monkeypatch.setattr(run_module, "verify_google", verify_google)
    assert REAL_VERIFY_JOB(google_job(), credential, full) == {"verdict": "ok"}
    [call] = calls
    assert call["scan"] == "key:" + SCAN_KEY["GOOGLEWORKSPACE_CREDENTIALS_CONTENT"]
    assert (call["verifier"] is None) is (not full)
    target = call["target"]
    assert isinstance(target, run_module.GoogleTarget)
    assert (target.subject, target.tenant) == ("admin@example.es", "C0fixture1")


@pytest.mark.parametrize(("full", "credential"), [(True, SCAN_KEY), (False, VERIFY_KEYS)])
def test_a_google_run_without_exactly_its_keys_is_exit_11(
    tmp_path: Path, full: bool, credential: dict[str, str]
) -> None:
    """A verify run never falls back to the scan key's checks; a scan run never holds both."""
    with pytest.raises(run_module.TokenUnavailableError):
        REAL_VERIFY_JOB(google_job(), credential, full)


def test_a_google_scan_sets_the_subject_from_the_job_and_pins_the_verified_customer(
    tmp_path: Path,
) -> None:
    """Before the pin the job names the primary domain; findings must carry the customer id."""
    work, output = tmp_path / "work", tmp_path / "output"
    fixture = GOOGLE_FIXTURES / "scan.ocsf.json"
    executable = fake_prowler(tmp_path, WRITE_OUTPUT.format(fixture=str(fixture)))
    job = google_job(tenant="example.es")
    got = run_scan(
        job, SCAN_KEY, DirectorySink(output), work, executable, verdict_for("C0fixture1")
    )
    assert got == ExitCode.DONE
    # The verify run already wrote verification.json into this write-once out/ (issue 398).
    assert run_module.SCAN_VERIFICATION_FILE in files(tmp_path)
    assert VERIFICATION_FILE not in files(tmp_path)
    log = (output / "prowler.log").read_text()
    assert "GOOGLEWORKSPACE_DELEGATED_USER" in log and "ATESTA_GOOGLE_VERIFIER" not in log
    other = tmp_path / "other"
    again = run_scan(
        job,
        SCAN_KEY,
        DirectorySink(other / "output"),
        other / "work",
        executable,
        verdict_for("C0another1"),
    )
    assert again == ExitCode.OUTPUT_INVALID  # findings of a customer the verifier did not read


def verdict_for(tenant_id: str) -> Verifier:
    def verifier(job: Job, credential: Mapping[str, str], full: bool) -> dict[str, object]:
        assert full is False  # the scan run re-checks steps 1 and 2 only
        return {"verdict": "ok", "tenant_id": tenant_id}

    return verifier


def test_a_scan_seals_its_accounts_and_lists_them_in_the_manifest(tmp_path: Path) -> None:
    public = base64.b64encode(X25519PrivateKey.generate().public_key().public_bytes_raw()).decode()
    job = load_job(json.dumps({**JOB, "accounts_key": public}).encode())
    asked: list[str] = []

    def accounts(job: Job, credential: Mapping[str, str], tenant: str) -> list[Account]:
        asked.append(tenant)
        return [Account("1", "Ana Gil")]

    body = WRITE_OUTPUT.format(fixture=str(FIXTURES / "scan.ocsf.json"))
    sink = DirectorySink(tmp_path / "output")
    code = run_scan(
        job, SECRET, sink, tmp_path / "work", fake_prowler(tmp_path, body), accounts=accounts
    )
    assert (code, asked) == (ExitCode.DONE, [TENANT])
    output = tmp_path / "output"
    listed = verify_manifest(
        (output / "manifest.json").read_bytes(), lambda name: (output / name).read_bytes(), 10**6
    )
    assert ACCOUNTS_FILE in listed and b"Ana" not in listed[ACCOUNTS_FILE]
