"""Every shipped definition against synthetic answers, end to end (connector-definitions spec)."""

import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from atesta_core.manifest import verify_manifest
from atesta_core.ocsf import parse_findings, pin_tenant
from atesta_scanner import run as run_module
from atesta_scanner.definitions import read_definitions
from atesta_scanner.exits import ExitCode
from atesta_scanner.job import Job, JobError, load_job
from atesta_scanner.run import CONNECTOR_FILE, VERIFICATION_FILE, DirectorySink, run_connector
from connector_answers import ACCOUNTS, ANSWERS, NOW

SHIPPED = read_definitions(Path(__file__).resolve().parents[2] / "catalog" / "connectors")
DEFINITIONS = {k: d for k, d in SHIPPED.items() if d.scan is None}  # test_clouds has the others
SECRET = "s3cret-value"  # noqa: S105 - a fixture
type Handler = Callable[[httpx.Request], httpx.Response]


class _Clock:
    @staticmethod
    def now(zone: object) -> Any:
        return NOW


@pytest.fixture(autouse=True)
def today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_module, "datetime", _Clock)


def job(key: str, tenant: str = "", **changes: Any) -> Job:
    data = {
        "organization_id": "aaaaaaaa-0000-4000-8000-000000000001",
        "scan_id": "dddddddd-0000-4000-8000-000000000001",
        "attempt": 1,
        "provider": key,
        "tenant": tenant,
        "excluded": [],
        "allowlist_version": DEFINITIONS[key].version,
        "account": ACCOUNTS[key],
        "credential_ref": "local:connector-1",
        **changes,
    }
    return load_job(json.dumps(data).encode(), DEFINITIONS)


def vendor(answers: dict[str, Any], seen: list[httpx.Request]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.raw_path.decode().split("?")[0]
        if path not in answers:
            return httpx.Response(404)
        return httpx.Response(200, json=answers[path])

    return handler


def execute(
    key: str, out: Path, handler: Handler, tenant: str = "", **changes: Any
) -> tuple[ExitCode, dict[str, Any]]:
    credential = {field.id: SECRET for field in DEFINITIONS[key].credential}
    client = httpx.Client(transport=httpx.MockTransport(handler))
    task = job(key, tenant, **changes)
    code = run_connector(task, DEFINITIONS[key], credential, DirectorySink(out), client)
    report = json.loads((out / VERIFICATION_FILE).read_bytes())
    return code, report


def statuses(out: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for finding in parse_findings((out / CONNECTOR_FILE).read_bytes()):
        found.setdefault(finding.check_id, set()).add(finding.status)
    return found


def test_every_definition_has_answers_to_run_against() -> None:
    assert DEFINITIONS.keys() == ANSWERS.keys() == ACCOUNTS.keys()


@pytest.mark.parametrize("key", sorted(DEFINITIONS))
@pytest.mark.parametrize("good", [True, False])
def test_every_check_tells_an_account_in_order_from_one_that_is_not(
    key: str, good: bool, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []
    code, report = execute(key, tmp_path, vendor(ANSWERS[key](good), seen))
    assert (code, report["verdict"]) == (ExitCode.DONE, "ok")
    expected = {check.id: {"pass" if good else "fail"} for check in DEFINITIONS[key].checks}
    assert statuses(tmp_path) == expected
    findings = parse_findings((tmp_path / CONNECTOR_FILE).read_bytes())
    pin_tenant(findings, key, report["tenant_id"])
    verify_manifest(
        (tmp_path / "manifest.json").read_bytes(), lambda n: (tmp_path / n).read_bytes(), 10**6
    )
    # Rule 1: only GET, but for the token exchange; rule 2: no secret in an address or an output.
    token_path = DEFINITIONS[key].auth.token_path
    methods = Counter((r.method, r.url.path == token_path) for r in seen)
    assert set(methods) <= {("GET", False), ("POST", True)} and methods[("POST", True)] <= 1
    assert all(r.url.scheme == "https" and SECRET not in str(r.url) for r in seen)
    assert len({r.url.host for r in seen}) == 1
    assert not any(SECRET in path.read_text() for path in tmp_path.iterdir())


@pytest.mark.parametrize(
    "key", sorted(k for k, d in DEFINITIONS.items() if d.read_only.proof == "scopes")
)
def test_a_credential_that_can_write_is_refused_and_nothing_is_read(
    key: str, tmp_path: Path
) -> None:
    rule = DEFINITIONS[key].read_only
    answers = ANSWERS[key](True)
    for path, answer in answers.items():
        if isinstance(answer, dict) and rule.field in answer:
            held = answer[rule.field]
            more = (
                held + f"{rule.separator}write:all" if isinstance(held, str) else [*held, "w:all"]
            )
            answers[path] = {**answer, rule.field: more}
    code, report = execute(key, tmp_path, vendor(answers, []))
    assert (code, report["verdict"]) == (ExitCode.VERIFICATION_REFUSED, "over_privileged")
    assert not (tmp_path / CONNECTOR_FILE).exists()


def test_a_kind_of_key_nobody_can_ask_about_is_said_so(tmp_path: Path) -> None:
    _, report = execute("hetzner", tmp_path, vendor(ANSWERS["hetzner"](True), []))
    assert report["limits"] == ["credential_kind_not_readable", "account_not_readable"]


def test_what_the_vendor_denies_is_not_evaluated_never_a_pass(tmp_path: Path) -> None:
    answers = ANSWERS["meraki"](True)
    del answers["/api/v1/organizations/123/admins"]
    code, _ = execute("meraki", tmp_path, vendor(answers, []))
    assert code is ExitCode.DONE
    assert "meraki_admins_two_factor_enabled" not in statuses(tmp_path)
    assert statuses(tmp_path)["meraki_two_factor_required"] == {"pass"}


def test_a_field_the_vendor_leaves_out_is_not_evaluated(tmp_path: Path) -> None:
    answers = ANSWERS["fastly"](True)
    del answers["/customer/abc/users"][0]["two_factor_auth_enabled"]
    execute("fastly", tmp_path, vendor(answers, []))
    assert "fastly_users_two_factor_enabled" not in statuses(tmp_path)


def test_another_account_than_the_pinned_one_is_not_read(tmp_path: Path) -> None:
    code, _ = execute("fastly", tmp_path, vendor(ANSWERS["fastly"](True), []), tenant="other")
    assert code is ExitCode.DONE and not (tmp_path / CONNECTOR_FILE).exists()


@pytest.mark.parametrize(
    ("status", "code", "verdict"),
    [
        (401, ExitCode.VERIFICATION_REFUSED, "revoked"),
        (403, ExitCode.VERIFICATION_REFUSED, "incomplete"),
        (302, ExitCode.VERIFICATION_TRANSIENT, "transient"),
    ],
)
def test_a_refused_credential(status: int, code: ExitCode, verdict: str, tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.fastly.com"  # a redirect is never followed
        return httpx.Response(status, headers={"Location": "https://elsewhere.example/"})

    found, report = execute("fastly", tmp_path, handler)
    assert (found, report["verdict"]) == (code, verdict)


@pytest.mark.parametrize(
    "changes",
    [
        {"account": {"organization": "../admin", "region": "de"}},
        {"account": {"organization": "acme", "region": "evil.example/"}},
        {"account": {"organization": "acme"}},
        {"allowlist_version": "sentry-v0"},
        {"excluded": ["sentry_owners_limited"]},
        {"credential_ref": "the-token-itself"},
        {"tenant": None},
    ],
)
def test_a_job_that_is_not_what_the_worker_writes_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(JobError):
        job("sentry", **changes)
