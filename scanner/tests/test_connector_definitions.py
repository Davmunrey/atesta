"""Every shipped definition against synthetic answers, end to end (connector-definitions spec)."""

import base64
import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from atesta_core.accounts import read_listing
from atesta_core.manifest import verify_manifest
from atesta_core.ocsf import parse_findings, pin_tenant
from atesta_scanner import run as run_module
from atesta_scanner.accounts import ACCOUNTS_FILE
from atesta_scanner.definitions import read_definitions
from atesta_scanner.exits import ExitCode
from atesta_scanner.job import Job, JobError, load_job
from atesta_scanner.run import (
    CONNECTOR_FILE,
    EMPTY_FILE,
    VERIFICATION_FILE,
    DirectorySink,
    run_connector,
)
from connector_answers import ACCOUNTS, ANSWERS, HEADERS, NOW, as_sent
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.hpke import AEAD, KDF, KEM, Suite

SHIPPED = read_definitions(Path(__file__).resolve().parents[2] / "catalog" / "connectors")
DEFINITIONS = {k: d for k, d in SHIPPED.items() if d.scan is None}  # test_clouds has the others
SECRET = "s3cret-value"  # noqa: S105 - a fixture
PATTERNED = {  # vendors whose keys have a shape the definition checks
    ("slack", "token"): f"xoxp-{SECRET}",
    ("posthog", "key"): f"phx_{SECRET}{'0' * 20}",
}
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
        return httpx.Response(200, json=answers[path], headers=answers.get(HEADERS))

    return handler


def execute(
    key: str, out: Path, handler: Handler, tenant: str = "", **changes: Any
) -> tuple[ExitCode, dict[str, Any]]:
    credential = {
        field.id: PATTERNED.get((key, field.id), SECRET) for field in DEFINITIONS[key].credential
    }
    client = httpx.Client(transport=as_sent(handler))
    task = job(key, tenant, **changes)
    code = run_connector(task, DEFINITIONS[key], credential, DirectorySink(out), client)
    report = json.loads((out / VERIFICATION_FILE).read_bytes())
    return code, report


def statuses(out: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for finding in parse_findings((out / CONNECTOR_FILE).read_bytes()):
        found.setdefault(finding.check_id, set()).add(finding.status)
    return found


def empty(out: Path) -> list[str]:
    found: list[str] = json.loads((out / EMPTY_FILE).read_bytes())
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
    auth = DEFINITIONS[key].auth
    signs_in_with = "GET" if auth.kind == "session" else "POST"
    methods = Counter((r.method, r.url.path == auth.token_path) for r in seen)
    assert set(methods) <= {("GET", False), (signs_in_with, True)}
    assert methods[(signs_in_with, True)] <= 1
    assert all(r.url.scheme == "https" and SECRET not in str(r.url) for r in seen)
    asked, signed_in = (
        {r.url.host for r in seen if (r.url.path == auth.token_path) is exchange}
        for exchange in (False, True)
    )
    assert len(asked) == 1 and (not auth.token_host or signed_in == {auth.token_host})
    assert not any(SECRET in path.read_text() for path in tmp_path.iterdir())


@pytest.mark.parametrize(
    "key", sorted(k for k, d in DEFINITIONS.items() if d.read_only.proof == "scopes")
)
def test_a_credential_that_can_write_is_refused_and_nothing_is_read(
    key: str, tmp_path: Path
) -> None:
    rule = DEFINITIONS[key].read_only
    answers = ANSWERS[key](True)
    if rule.header:
        held = answers[HEADERS][rule.header]
        answers[HEADERS] = {rule.header: f"{held}{rule.separator}write:all"}
    *parents, last = rule.field.removesuffix(".*").split(".")
    for node in answers.values() if not rule.header else ():
        for part in parents:
            node = node.get(part, {}) if isinstance(node, dict) else {}
        held = node.get(last) if isinstance(node, dict) else None
        if isinstance(held, str):
            node[last] = f"{held}{rule.separator}write:all"
        elif isinstance(held, list):
            node[last] = [*held, "write:all"]
        elif isinstance(held, dict):  # a second place where it may do more
            node[last] = {**held, "7": ["write:all"]}
    code, report = execute(key, tmp_path, vendor(answers, []))
    assert (code, report["verdict"]) == (ExitCode.VERIFICATION_REFUSED, "over_privileged")
    assert not (tmp_path / CONNECTOR_FILE).exists()


@pytest.mark.parametrize(
    ("key", "path", "more"),
    [
        ("mist", "/api/v1/self", {"privileges": [{"role": "read"}, {"role": "admin"}]}),
        ("mist", "/api/v1/self", {"privileges": []}),
        ("mist", "/api/v1/self", {"privileges": [{"scope": "org"}]}),
        ("netbird", "/api/users/current", {"role": "network_admin"}),
        ("mongodbatlas", "/api/atlas/v2", {"apiKey": {"roles": [{"roleName": "ORG_OWNER"}]}}),
        ("mongodbatlas", "/api/atlas/v2", {"apiKey": None}),
        ("posthog", "/api/personal_api_keys/@current/", {"scopes": ["*"]}),
        ("posthog", "/api/personal_api_keys/@current/", {"scopes": None}),
    ],
)
def test_a_role_that_writes_or_is_not_said_reads_nothing(
    key: str, path: str, more: dict[str, Any], tmp_path: Path
) -> None:
    code, report = execute(key, tmp_path, vendor({**ANSWERS[key](True), path: more}, []))
    assert code is ExitCode.VERIFICATION_REFUSED
    assert report["verdict"] in ("over_privileged", "incomplete")
    assert not (tmp_path / CONNECTOR_FILE).exists()


def test_a_kind_of_key_nobody_can_ask_about_is_said_so(tmp_path: Path) -> None:
    _, report = execute("hetzner", tmp_path, vendor(ANSWERS["hetzner"](True), []))
    assert report["limits"] == ["credential_kind_not_readable", "account_not_readable"]


@pytest.mark.parametrize("key", ["hetzner", "auth0", "tailscale", "zoom", "ninjaone"])
def test_an_account_only_typed_is_asked_for_before_the_key_is_accepted(
    key: str, tmp_path: Path
) -> None:
    """These never say whose the key is, so an `ok` needs one answer from the account."""
    answers = ANSWERS[key](True)
    token = DEFINITIONS[key].auth.token_path
    only_token = {path: answers[path] for path in answers if path in (token, HEADERS)}
    code, report = execute(key, tmp_path, vendor(only_token, []))
    assert (code, report["verdict"]) == (ExitCode.VERIFICATION_REFUSED, "incomplete")
    assert report["missing"] == ["account_not_readable"]


def test_a_hetzner_key_that_does_not_exist_is_revoked(tmp_path: Path) -> None:
    code, report = execute("hetzner", tmp_path, lambda _: httpx.Response(401))
    assert (code, report["verdict"]) == (ExitCode.VERIFICATION_REFUSED, "revoked")


@pytest.mark.parametrize(
    ("error", "verdict"),
    [
        ("invalid_auth", "revoked"),
        ("token_revoked", "revoked"),
        ("account_inactive", "revoked"),
        ("ratelimited", "transient"),
        ("internal_error", "transient"),
        ("missing_scope", "incomplete"),
        (None, "incomplete"),
    ],
)
def test_slack_says_no_with_a_200(error: str | None, verdict: str, tmp_path: Path) -> None:
    answers = {**ANSWERS["slack"](True), "/api/auth.test": {"ok": False, "error": error}}
    _, report = execute("slack", tmp_path, vendor(answers, []))
    assert report["verdict"] == verdict


def test_a_list_slack_refuses_is_not_evaluated(tmp_path: Path) -> None:
    refusal = {"ok": False, "error": "missing_scope"}
    answers = {**ANSWERS["slack"](True), "/api/users.list": refusal}
    code, _ = execute("slack", tmp_path, vendor(answers, []))
    assert code is ExitCode.DONE and statuses(tmp_path) == {}


@pytest.mark.parametrize("anywhere", ["0.0.0.0/0", "::/0"])
def test_a_linode_database_open_by_either_protocol_fails(anywhere: str, tmp_path: Path) -> None:
    answers = ANSWERS["linode"](True)
    answers["/v4/databases/mysql/instances"]["data"][0]["allow_list"] = [anywhere]
    execute("linode", tmp_path, vendor(answers, []))
    assert statuses(tmp_path)["linode_mysql_not_open_to_the_internet"] == {"fail"}


def test_a_whole_list_nobody_can_finish_is_not_evaluated(tmp_path: Path) -> None:
    """KnowBe4 does not document how to ask for the page after 500 rows."""
    answers = ANSWERS["knowbe4"](True)
    answers["/v1/users"] *= 500
    code, _ = execute("knowbe4", tmp_path, vendor(answers, []))
    assert code is ExitCode.DONE
    assert "knowbe4_people_have_entered" not in statuses(tmp_path)
    assert statuses(tmp_path)["knowbe4_phishing_tested"] == {"pass"}


@pytest.mark.parametrize("key", ["auth0", "jamf"])
def test_a_tenant_that_does_not_exist_is_told_and_not_a_crash(key: str, tmp_path: Path) -> None:
    code, report = execute(key, tmp_path, lambda _: httpx.Response(404))
    assert code is ExitCode.VERIFICATION_REFUSED
    assert (report["verdict"], report["missing"]) == ("incomplete", ["account_not_readable"])


def test_what_backblaze_hides_from_the_key_is_left_out(tmp_path: Path) -> None:
    answers = ANSWERS["backblaze"](True)
    hidden = {"isClientAuthorizedToRead": False, "value": None}
    answers["/b2api/v4/b2_list_buckets"]["buckets"][0]["defaultServerSideEncryption"] = hidden
    execute("backblaze", tmp_path, vendor(answers, []))
    assert "backblaze_buckets_encrypted" not in statuses(tmp_path)
    assert empty(tmp_path) == []  # there is a bucket, and the key cannot see how it is


def test_an_empty_list_read_whole_is_told_apart_from_one_that_was_denied(tmp_path: Path) -> None:
    """#810: an account with no servers."""
    servers = [c.id for c in DEFINITIONS["hetzner"].checks if c.request == "servers"]
    answers = ANSWERS["hetzner"](True)
    path = next(p for p in answers if p.endswith("/servers"))
    none = {**answers, path: {"servers": []}}
    code, _ = execute("hetzner", tmp_path / "none", vendor(none, []))
    assert code is ExitCode.DONE
    assert empty(tmp_path / "none") == servers
    assert not set(servers) & statuses(tmp_path / "none").keys()
    execute("hetzner", tmp_path / "some", vendor(answers, []))
    assert empty(tmp_path / "some") == []


def test_what_the_vendor_denies_is_not_evaluated_never_a_pass(tmp_path: Path) -> None:
    answers = ANSWERS["meraki"](True)
    del answers["/api/v1/organizations/123/admins"]
    code, _ = execute("meraki", tmp_path, vendor(answers, []))
    assert code is ExitCode.DONE
    assert "meraki_admins_two_factor_enabled" not in statuses(tmp_path)
    assert empty(tmp_path) == []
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


@pytest.mark.parametrize("key", sorted(k for k, d in DEFINITIONS.items() if d.accounts))
def test_every_account_list_is_read_whole_and_leaves_sealed(key: str, tmp_path: Path) -> None:
    private = X25519PrivateKey.generate()
    public = base64.b64encode(private.public_key().public_bytes_raw()).decode()
    seen: list[httpx.Request] = []
    code, _ = execute(key, tmp_path, vendor(ANSWERS[key](True), seen), accounts_key=public)
    assert code == ExitCode.DONE
    data = (tmp_path / ACCOUNTS_FILE).read_bytes()
    suite = Suite(KEM.X25519, KDF.HKDF_SHA256, AEAD.AES_256_GCM)
    task = job(key)
    info = f"accounts/{task.scan_id}/{task.attempt}".encode()
    found = read_listing(suite.decrypt(data, private, info=info))
    assert found.reason is None and found.accounts
    assert any("@fixture.example" in a.email for a in found.accounts)
    # The checks already read the list: it is not asked for again.
    without: list[httpx.Request] = []
    execute(key, tmp_path / "without", vendor(ANSWERS[key](True), without))
    assert len(seen) == len(without)


def test_no_account_list_is_read_unless_the_job_asks(tmp_path: Path) -> None:
    execute("sentry", tmp_path, vendor(ANSWERS["sentry"](True), []))
    assert not (tmp_path / ACCOUNTS_FILE).exists()
