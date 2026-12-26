"""Clouds read by Prowler, with a credential that proves it only reads (definitions spec)."""

import base64
import json
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import boto3
import httpx
import pytest
from atesta_core.connectors.definition import EXCHANGED, check_values
from atesta_core.manifest import verify_manifest
from atesta_core.ocsf import parse_findings
from atesta_scanner import run as run_module
from atesta_scanner.definitions import read_definitions
from atesta_scanner.exits import ExitCode
from atesta_scanner.invocation import cloud_argv, cloud_env
from atesta_scanner.job import Job, load_job
from atesta_scanner.rest import RestRevokedError
from atesta_scanner.run import CONNECTOR_FILE, VERIFICATION_FILE, DirectorySink, run_cloud
from atesta_scanner.verify_cloud import (
    GOOGLE_WRITES,
    _aws_session,
    exchanged,
    verify_aws,
    verify_azure,
    verify_gcp,
    verify_github,
    verify_okta,
)
from botocore.exceptions import EndpointConnectionError
from botocore.stub import Stubber
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[2]
SHIPPED = read_definitions(ROOT / "catalog" / "connectors")
CLOUDS = {key: d for key, d in SHIPPED.items() if d.scan is not None}
AWS, AZURE, GITHUB = CLOUDS["aws"], CLOUDS["azure"], CLOUDS["github"]
GCP, OKTA = CLOUDS["gcp"], CLOUDS["okta"]
SECRET = "s3cret-value"  # noqa: S105 - a fixture
NUMBER = "123456789012"
TENANT, APP, SUBSCRIPTION, OTHER, PRINCIPAL = (
    f"{n}{n}{n}{n}{n}{n}{n}{n}-0000-4000-8000-000000000001" for n in "12345"
)
READER, SECURITY_READER, OWNER = (
    "acdd72a7-3385-48ef-bd42-f606fba81ae7",
    "39bc4728-0917-49c7-9d2c-d95423bc2eb4",
    "8e3af657-a8ff-443c-a75c-2fe8c4bcb635",
)
ACCOUNTS: dict[str, dict[str, str]] = {
    "aws": {},
    "azure": {"tenant": TENANT, "subscription": SUBSCRIPTION},
    "gcp": {"project": "acme-prod-1"},
    "github": {"organization": "acme", "app_id": "42"},
    "okta": {"domain": "acme.okta.com", "client_id": "0oaATESTA12345"},
}
CREDENTIALS = {
    "aws": {"access_key_id": "AKIA" + "A" * 16, "secret_access_key": SECRET},
    "azure": {"client_id": APP, "client_secret": SECRET},
    "gcp": {"service_account_key": json.dumps({"private_key": SECRET})},
    "github": {"private_key": f"-----BEGIN\n{SECRET}\n-----END"},
    "okta": {"private_key": f"-----BEGIN\n{SECRET}\n-----END"},
}


@pytest.mark.parametrize("key", sorted(CLOUDS))
def test_every_check_exists_in_the_pinned_engine(key: str) -> None:
    listed = json.loads((ROOT / "scanner" / "expected" / "5.52.0" / f"{key}.json").read_bytes())
    assert {CLOUDS[key].engine_id(check) for check in CLOUDS[key].check_ids} <= set(listed[key])


@pytest.mark.parametrize("key", sorted(CLOUDS))
def test_the_run_names_its_checks_and_never_a_secret(key: str) -> None:
    argv = cloud_argv(CLOUDS[key], ACCOUNTS[key], "/work")
    assert argv[:2] == ["prowler", key]
    assert len(argv[argv.index("--checks") + 1 :]) == len(CLOUDS[key].checks)
    assert SECRET not in " ".join(argv)
    carried = {"access_token": "for-an-hour"} if key in EXCHANGED else CREDENTIALS[key]
    environment = cloud_env(CLOUDS[key], {**ACCOUNTS[key], **CREDENTIALS[key], **carried})
    assert set(carried.values()) <= set(environment.values())
    if key in EXCHANGED:  # Prowler never sees the customer's key
        assert SECRET not in " ".join(environment.values())


def test_github_never_runs_the_check_that_clones_the_code() -> None:
    assert not any("githubactions" in check for check in GITHUB.check_ids)


def test_an_account_value_is_never_read_as_a_flag() -> None:
    with pytest.raises(ValueError, match="flag"):
        cloud_argv(GITHUB, {"organization": "--config-file", "app_id": "42"}, "/work")


def test_prowler_leaves_through_the_proxy_and_gets_nothing_else_of_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In AWS the proxy is the only way out (issue 743)."""
    out = tmp_path / "environment"
    program = f"import json, os; open({str(out)!r}, 'w').write(json.dumps(dict(os.environ)))"
    monkeypatch.setenv("HTTPS_PROXY", "http://egress.test.internal:3128")
    monkeypatch.setenv("NO_PROXY", "amazonaws.com")
    monkeypatch.setenv("AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", "/the-task-role")
    assert run_module._prowler([sys.executable, "-c", program], {"ONLY": "this"}) == 0
    seen = json.loads(out.read_text())
    assert seen["HTTPS_PROXY"] == "http://egress.test.internal:3128"
    assert seen["ONLY"] == "this"
    assert "NO_PROXY" not in seen  # it would send the customer's AWS around the proxy
    assert "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI" not in seen


def test_the_aws_reading_takes_the_proxy_whatever_no_proxy_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NO_PROXY", "amazonaws.com")
    key = {"access_key_id": "AKIA" + "0" * 16, "secret_access_key": SECRET}
    monkeypatch.setenv("HTTPS_PROXY", "http://egress.test.internal:3128")
    client = _aws_session(key).client("iam")
    assert client.meta.config.proxies == {"https": "http://egress.test.internal:3128"}
    monkeypatch.delenv("HTTPS_PROXY")
    assert _aws_session(key).client("iam").meta.config.proxies is None


# --- AWS -----------------------------------------------------------------------------------


def _policy(name: str, path: str = "arn:aws:iam::aws:policy/") -> dict[str, str]:
    return {"PolicyName": name, "PolicyArn": f"{path}{name}"}


GOOD = [
    _policy("SecurityAudit"),
    _policy("ViewOnlyAccess", "arn:aws:iam::aws:policy/job-function/"),
]


def _aws(
    policies: list[dict[str, str]] | None = None,
    inline: list[str] | None = None,
    groups: list[str] | None = None,
    arn: str = f"arn:aws:iam::{NUMBER}:user/audit/atesta",
    error: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """The verifier against botocore's own clients, which check each answer's shape."""
    sts, iam = (
        boto3.client(
            name,
            region_name="us-east-1",
            aws_access_key_id="x",
            aws_secret_access_key="x",  # noqa: S106
        )
        for name in ("sts", "iam")
    )
    answers: list[tuple[Any, str, dict[str, Any]]] = [
        (
            sts,
            "get_caller_identity",
            {"Arn": arn, "Account": NUMBER, "UserId": "AIDAEXAMPLEEXAMPLE"},
        ),
        (
            iam,
            "list_attached_user_policies",
            {"AttachedPolicies": GOOD if policies is None else policies},
        ),
        (iam, "list_user_policies", {"PolicyNames": inline or []}),
        (
            iam,
            "list_groups_for_user",
            {
                "Groups": [
                    {
                        "GroupName": name,
                        "Path": "/",
                        "GroupId": "AGPAEXAMPLEEXAMPLE",
                        "Arn": f"arn:aws:iam::{NUMBER}:group/{name}",
                        "CreateDate": "2026-01-01T00:00:00Z",
                    }
                    for name in groups or []
                ]
            },
        ),
    ]
    stubs = {id(client): Stubber(client) for client in (sts, iam)}
    for client, operation, answer in answers:
        if error and error[0] == operation:
            stubs[id(client)].add_client_error(operation, error[1])
        else:
            stubs[id(client)].add_response(operation, answer)
    for stub in stubs.values():
        stub.activate()

    class Session:
        def client(self, name: str) -> Any:
            return {"sts": sts, "iam": iam}[name]

    return verify_aws(AWS, CREDENTIALS["aws"], lambda _: Session())


def test_an_aws_user_with_the_two_reading_policies_is_accepted() -> None:
    result = _aws()
    assert (result["verdict"], result["tenant_id"]) == ("ok", NUMBER)
    assert result["limits"] == ["resource_policies_not_readable"]


@pytest.mark.parametrize(
    ("changes", "extra"),
    [
        ({"policies": [*GOOD, _policy("AdministratorAccess")]}, ["AdministratorAccess"]),
        ({"inline": ["mine"]}, ["inline:mine"]),
        ({"groups": ["admins"]}, ["group:admins"]),
        (  # a policy of the customer's own that borrows the name
            {"policies": [GOOD[0], _policy("ViewOnlyAccess", f"arn:aws:iam::{NUMBER}:policy/")]},
            ["own:ViewOnlyAccess"],
        ),
        ({"arn": f"arn:aws:iam::{NUMBER}:root"}, ["not_an_iam_user"]),
        ({"arn": f"arn:aws:sts::{NUMBER}:assumed-role/admin/me"}, ["not_an_iam_user"]),
    ],
    ids=["admin", "inline", "group", "borrowed", "root", "role"],
)
def test_an_aws_key_that_may_write_is_refused(changes: dict[str, Any], extra: list[str]) -> None:
    result = _aws(**changes)
    assert (result["verdict"], result["extra"]) == ("over_privileged", extra)


def test_an_aws_key_short_of_a_policy_is_incomplete() -> None:
    result = _aws(policies=GOOD[:1])
    assert (result["verdict"], result["missing"]) == ("incomplete", ["ViewOnlyAccess"])


@pytest.mark.parametrize(
    ("operation", "code", "verdict"),
    [
        ("get_caller_identity", "InvalidClientTokenId", "revoked"),
        ("get_caller_identity", "Throttling", "transient"),
        ("list_groups_for_user", "AccessDenied", "incomplete"),
        ("list_user_policies", "ServiceFailure", "transient"),
    ],
)
def test_what_aws_does_not_answer_is_never_an_absence(
    operation: str, code: str, verdict: str
) -> None:
    assert _aws(error=(operation, code))["verdict"] == verdict


def test_aws_out_of_reach_is_transient() -> None:
    def unreachable(_: Mapping[str, str]) -> Any:
        raise EndpointConnectionError(endpoint_url="https://sts.amazonaws.com")

    assert verify_aws(AWS, CREDENTIALS["aws"], unreachable)["verdict"] == "transient"


# --- Azure ---------------------------------------------------------------------------------


def _token(**claims: Any) -> str:
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"e30.{body}.sig"


def _assignment(role: str) -> dict[str, Any]:
    where = f"/subscriptions/{SUBSCRIPTION}/providers/Microsoft.Authorization/roleDefinitions/"
    return {"properties": {"roleDefinitionId": where + role, "principalId": PRINCIPAL}}


def _azure(
    roles: Mapping[str, list[str]] | None = None,
    graph_roles: list[str] | None = None,
    directory_roles: list[str] | None = None,
    override: Callable[[httpx.Request], httpx.Response | None] = lambda _: None,
) -> dict[str, Any]:
    held = {SUBSCRIPTION: [READER, SECURITY_READER]} if roles is None else roles

    def handler(request: httpx.Request) -> httpx.Response:
        changed = override(request)
        if changed is not None:
            return changed
        assert SECRET not in str(request.url)
        if request.url.host == "login.microsoftonline.com":
            assert request.url.path == f"/{TENANT}/oauth2/v2.0/token"
            graph = b"graph.microsoft.com" in request.content
            claims = {"roles": graph_roles} if graph and graph_roles else {}
            if graph and directory_roles:
                claims["wids"] = directory_roles
            return httpx.Response(200, json={"access_token": _token(oid=PRINCIPAL, **claims)})
        assert (request.method, request.url.host) == ("GET", "management.azure.com")
        if request.url.path == "/subscriptions":
            return httpx.Response(200, json={"value": [{"subscriptionId": s} for s in held]})
        assert request.url.params["$filter"] == f"assignedTo('{PRINCIPAL}')"
        subscription = request.url.path.split("/")[2]
        return httpx.Response(200, json={"value": [_assignment(r) for r in held[subscription]]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return verify_azure(AZURE, {**ACCOUNTS["azure"], **CREDENTIALS["azure"]}, client)


def test_an_azure_application_that_only_reads_is_accepted() -> None:
    result = _azure()
    assert (result["verdict"], result["tenant_id"]) == ("ok", SUBSCRIPTION)


def test_an_azure_role_that_writes_is_refused_in_any_subscription_it_reaches() -> None:
    result = _azure({SUBSCRIPTION: [READER, SECURITY_READER], OTHER: [OWNER]})
    assert (result["verdict"], result["extra"]) == ("over_privileged", [f"role:{OWNER}"])


def test_an_azure_application_with_directory_permissions_is_refused() -> None:
    result = _azure(graph_roles=["Directory.ReadWrite.All"])
    assert result["extra"] == ["entra:Directory.ReadWrite.All"]


def test_an_azure_application_with_a_directory_role_is_refused() -> None:
    nobody = "0997a1d0-0d1d-4acb-b408-d5ca73121e90"  # what Entra writes for no role at all
    assert _azure(directory_roles=[nobody])["verdict"] == "ok"
    administrator = "62e90394-69f5-4237-9190-012177145e10"
    result = _azure(directory_roles=[nobody, administrator])
    assert (result["verdict"], result["extra"]) == (
        "over_privileged",
        [f"entra_role:{administrator}"],
    )


def test_azure_reads_every_page_and_sends_the_token_nowhere_else() -> None:
    def pages(following: str) -> Callable[[httpx.Request], httpx.Response | None]:
        def override(request: httpx.Request) -> httpx.Response | None:
            if request.url.path.endswith("/roleAssignments"):
                rows = [_assignment(READER), _assignment(SECURITY_READER)]
                return httpx.Response(200, json={"value": rows, "nextLink": following})
            if request.url.path == "/more":
                return httpx.Response(200, json={"value": [_assignment(OWNER)]})
            assert request.url.host != "elsewhere.example"
            return None

        return override

    found = _azure(override=pages("https://management.azure.com/more"))
    assert found["verdict"] == "over_privileged"
    assert _azure(override=pages("https://elsewhere.example/more"))["verdict"] == "transient"


@pytest.mark.parametrize(
    ("host", "status", "verdict"),
    [
        ("login.microsoftonline.com", 401, "revoked"),
        ("login.microsoftonline.com", 400, "revoked"),
        ("management.azure.com", 403, "incomplete"),
        ("management.azure.com", 503, "transient"),
    ],
)
def test_what_azure_does_not_answer_is_never_an_absence(
    host: str, status: int, verdict: str
) -> None:
    def override(request: httpx.Request) -> httpx.Response | None:
        return httpx.Response(status, json={}) if request.url.host == host else None

    assert _azure(override=override)["verdict"] == verdict


def test_a_subscription_the_application_does_not_reach_is_incomplete() -> None:
    assert _azure({OTHER: [READER, SECURITY_READER]})["verdict"] == "incomplete"


# --- GitHub --------------------------------------------------------------------------------

READS = {item.split(":")[0]: "read" for item in GITHUB.read_only.required}


@pytest.fixture(scope="module")
def pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()


def _github(
    pem: str,
    app: Mapping[str, str] = READS,
    installations: list[dict[str, Any]] | None = None,
    status: int = 200,
) -> dict[str, Any]:
    rows = [_installed("Acme", READS)] if installations is None else installations

    def handler(request: httpx.Request) -> httpx.Response:
        assert (request.method, request.url.host) == ("GET", "api.github.com")
        assert request.headers["authorization"].count(".") == 2
        if status != 200:
            return httpx.Response(status, json={})
        if request.url.path == "/app":
            return httpx.Response(200, json={"permissions": dict(app)})
        page = int(request.url.params["page"])
        return httpx.Response(200, json=rows[(page - 1) * 100 : page * 100])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return verify_github(GITHUB, {**ACCOUNTS["github"], "private_key": pem}, client)


def _installed(login: str, permissions: Mapping[str, str], **more: Any) -> dict[str, Any]:
    return {"account": {"login": login}, "permissions": dict(permissions), **more}


def test_a_github_app_that_only_reads_is_accepted_under_the_name_github_writes(pem: str) -> None:
    result = _github(pem)
    assert (result["verdict"], result["tenant_id"]) == ("ok", "Acme")


def test_a_github_app_that_reads_more_is_still_read_only(pem: str) -> None:
    more = {**READS, "issues": "read"}
    assert _github(pem, more, [_installed("Acme", more)])["verdict"] == "ok"


@pytest.mark.parametrize("where", ["app", "installation", "another installation"])
def test_a_github_app_that_writes_anywhere_is_refused(pem: str, where: str) -> None:
    writes = {**READS, "contents": "write"}
    others = [_installed(f"org{n}", READS) for n in range(100)]
    result = _github(
        pem,
        writes if where == "app" else READS,
        [
            *others,
            _installed("Acme", writes if where == "installation" else READS),
            _installed("last", writes if where == "another installation" else READS),
        ],
    )
    assert (result["verdict"], result["extra"]) == ("over_privileged", ["contents:write"])


def test_a_github_app_short_of_a_permission_is_incomplete(pem: str) -> None:
    less = {name: level for name, level in READS.items() if name != "contents"}
    result = _github(pem, less, [_installed("Acme", less)])
    assert (result["verdict"], result["missing"]) == ("incomplete", ["contents:read"])


def test_a_github_app_that_is_not_there_or_suspended(pem: str) -> None:
    assert _github(pem, installations=[_installed("other", READS)])["verdict"] == "incomplete"
    stopped = _installed("Acme", READS, suspended_at="2026-01-01T00:00:00Z")
    assert _github(pem, installations=[stopped])["verdict"] == "revoked"


def test_a_github_key_that_is_not_one_and_a_refusal(pem: str) -> None:
    assert _github("not a key")["verdict"] == "revoked"
    assert _github(pem, status=401)["verdict"] == "revoked"
    assert _github(pem, status=502)["verdict"] == "transient"


# --- Okta ----------------------------------------------------------------------------------

SCOPES = [item for item in OKTA.read_only.required if item.startswith("okta.")]


def _okta(
    pem: str,
    scopes: list[str] | None = None,
    roles: list[str] | None = None,
    override: Callable[[httpx.Request], httpx.Response | None] = lambda _: None,
) -> dict[str, Any]:
    app = ACCOUNTS["okta"]["client_id"]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "acme.okta.com"
        changed = override(request)
        if changed is not None:
            return changed
        if request.url.path == "/oauth2/v1/token":
            assert request.method == "POST" and not request.url.query
            return httpx.Response(200, json={"access_token": "t"})
        assert (request.method, request.headers["authorization"]) == ("GET", "Bearer t")
        if request.url.path == f"/api/v1/apps/{app}/grants":
            held = SCOPES if scopes is None else scopes
            return httpx.Response(200, json=[{"scopeId": s, "status": "ACTIVE"} for s in held])
        assert request.url.path == f"/oauth2/v1/clients/{app}/roles"
        given = ["READ_ONLY_ADMIN"] if roles is None else roles
        return httpx.Response(200, json=[{"type": r, "status": "ACTIVE"} for r in given])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return verify_okta(OKTA, {**ACCOUNTS["okta"], "private_key": pem}, client)


def test_an_okta_application_that_only_reads_is_accepted(pem: str) -> None:
    result = _okta(pem)
    assert (result["verdict"], result["tenant_id"]) == ("ok", "acme.okta.com")
    assert _okta(pem, [*SCOPES, "okta.users.read"])["verdict"] == "ok"  # it still only reads


def test_an_okta_application_that_may_write_is_refused(pem: str) -> None:
    result = _okta(pem, [*SCOPES, "okta.users.manage"])
    assert (result["verdict"], result["extra"]) == ("over_privileged", ["okta.users.manage"])
    result = _okta(pem, roles=["READ_ONLY_ADMIN", "CUSTOM"])
    assert (result["verdict"], result["extra"]) == ("over_privileged", ["role:CUSTOM"])


def test_an_okta_application_short_of_a_scope_or_the_role_is_incomplete(pem: str) -> None:
    assert _okta(pem, SCOPES[1:])["missing"] == SCOPES[:1]
    assert _okta(pem, roles=[])["missing"] == ["role:READ_ONLY_ADMIN"]


def test_okta_reads_every_page_and_sends_the_token_nowhere_else(pem: str) -> None:
    def pages(following: str) -> Callable[[httpx.Request], httpx.Response | None]:
        def override(request: httpx.Request) -> httpx.Response | None:
            if request.url.query:
                return httpx.Response(200, json=[{"scopeId": "okta.apps.manage"}])
            if request.url.path.endswith("/grants"):
                rows = [{"scopeId": s} for s in SCOPES]
                link = {"Link": f'<{following}>; rel="next"'}
                return httpx.Response(200, json=rows, headers=link)
            return None

        return override

    grants = "acme.okta.com/api/v1/apps/x/grants?after=1"
    assert _okta(pem, override=pages(f"https://{grants}"))["verdict"] == "over_privileged"
    assert _okta(pem, override=pages(f"http://{grants}"))["verdict"] == "transient"
    assert _okta(pem, override=pages("https://elsewhere.example/?a=1"))["verdict"] == "transient"


@pytest.mark.parametrize(
    ("path", "status", "verdict"),
    [
        ("/oauth2/v1/token", 401, "revoked"),
        ("/roles", 403, "incomplete"),
        ("/roles", 503, "transient"),
    ],
)
def test_what_okta_does_not_answer_is_never_an_absence(
    pem: str, path: str, status: int, verdict: str
) -> None:
    def override(request: httpx.Request) -> httpx.Response | None:
        return httpx.Response(status, json={}) if request.url.path.endswith(path) else None

    assert _okta(pem, override=override)["verdict"] == verdict
    assert _okta("not a key")["verdict"] == "revoked"


@pytest.mark.parametrize(
    ("error", "verdict"),
    [
        ("invalid_client", "revoked"),  # Okta answers an unknown application with 400
        ("invalid_scope", "incomplete"),
        ("invalid_dpop_proof", "incomplete"),
    ],
)
def test_okta_says_in_the_body_why_it_gives_no_token(pem: str, error: str, verdict: str) -> None:
    def override(request: httpx.Request) -> httpx.Response | None:
        token = request.url.path.endswith("/token")
        return httpx.Response(400, json={"error": error}) if token else None

    assert _okta(pem, override=override)["verdict"] == verdict


@pytest.mark.parametrize("domain", ["acme-admin.okta.com", "okta.com", "acme.okta.com.evil.test"])
def test_an_okta_address_is_only_the_customers_own(domain: str) -> None:
    values = {**ACCOUNTS["okta"], "domain": domain}
    assert check_values(OKTA.account, values) == ["domain"]


# --- Google Cloud --------------------------------------------------------------------------

EMAIL = "atesta@acme-prod-1.iam.gserviceaccount.com"
PROJECT = ACCOUNTS["gcp"]["project"]


def _google_file(pem: str, **more: Any) -> str:
    key = {"type": "service_account", "client_email": EMAIL, "client_id": "1234567890"}
    # A file may name another address to send the key to: it is never followed.
    other = {"token_uri": "https://elsewhere.example/token", "private_key_id": "k1"}
    return json.dumps({**key, **other, "private_key": pem, **more})


def _gcp(
    pem: str,
    roles: list[str] | None = None,
    may: Mapping[str, list[str]] | None = None,
    override: Callable[[httpx.Request], httpx.Response | None] = lambda _: None,
    key: str | None = None,
) -> dict[str, Any]:
    reached = {PROJECT: []} if may is None else may

    def handler(request: httpx.Request) -> httpx.Response:
        changed = override(request)
        if changed is not None:
            return changed
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t"})
        assert request.url.host == "cloudresourcemanager.googleapis.com"
        assert request.headers["authorization"] == "Bearer t"
        if request.url.path == "/v1/projects":
            assert request.method == "GET"
            rows = [{"projectId": p, "lifecycleState": "ACTIVE"} for p in reached]
            page = int(request.url.params.get("pageToken", "0"))
            more = {"nextPageToken": str(page + 1)} if page + 1 < len(rows) else {}
            return httpx.Response(200, json={"projects": rows[page : page + 1], **more})
        project, _, asked = request.url.path.rsplit("/", 1)[-1].partition(":")
        if asked == "testIamPermissions":
            tested = json.loads(request.content)["permissions"]
            assert len(tested) <= 100  # Google's limit
            held = [p for p in tested if p in reached[project]]
            return httpx.Response(200, json={"permissions": held} if held else {})
        assert (project, asked) == (PROJECT, "getIamPolicy")
        given = GCP.read_only.required if roles is None else roles
        bindings = [{"role": r, "members": [f"serviceAccount:{EMAIL}"]} for r in given]
        bindings.append({"role": "roles/owner", "members": ["user:person@acme.example"]})
        return httpx.Response(200, json={"bindings": bindings})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    values = {**ACCOUNTS["gcp"], "service_account_key": key or _google_file(pem)}
    return verify_gcp(GCP, values, client)


def test_a_google_account_with_the_reading_roles_is_accepted(pem: str) -> None:
    result = _gcp(pem)
    assert (result["verdict"], result["tenant_id"]) == ("ok", PROJECT)
    assert result["limits"] == ["resource_roles_not_readable"]


def test_a_google_account_with_another_role_is_refused(pem: str) -> None:
    result = _gcp(pem, [*GCP.read_only.required, "roles/editor"])
    assert (result["verdict"], result["extra"]) == ("over_privileged", ["roles/editor"])


@pytest.mark.parametrize("project", [PROJECT, "another-project"])
def test_a_google_account_that_may_write_in_any_project_is_refused(pem: str, project: str) -> None:
    """A role given above the project, or through a group, is in no list of the project's own."""
    result = _gcp(pem, may={PROJECT: [], "another-project": [], project: [GOOGLE_WRITES[0]]})
    assert (result["verdict"], result["extra"]) == (
        "over_privileged",
        [f"permission:{GOOGLE_WRITES[0]}"],
    )


def test_a_google_account_short_of_a_role_or_the_project_is_incomplete(pem: str) -> None:
    result = _gcp(pem, ["roles/viewer", "roles/iam.securityReviewer"])
    assert result["missing"] == ["roles/serviceusage.serviceUsageConsumer"]
    assert _gcp(pem, may={"another-project": []})["verdict"] == "incomplete"


@pytest.mark.parametrize(
    ("path", "status", "verdict"),
    [
        ("/token", 400, "revoked"),
        ("/token", 503, "transient"),
        ("/v1/projects", 403, "incomplete"),  # the API is off
        (":testIamPermissions", 400, "incomplete"),
        (":getIamPolicy", 500, "transient"),
    ],
)
def test_what_google_does_not_answer_is_never_an_absence(
    pem: str, path: str, status: int, verdict: str
) -> None:
    def override(request: httpx.Request) -> httpx.Response | None:
        return httpx.Response(status, json={}) if request.url.path.endswith(path) else None

    assert _gcp(pem, override=override)["verdict"] == verdict


def test_what_is_not_a_google_key_is_refused(pem: str) -> None:
    for key in ("{}", "not json", _google_file("no"), _google_file(pem, type="authorized_user")):
        assert _gcp(pem, key=key)["verdict"] == "revoked"


def test_only_google_cloud_gets_a_token_in_place_of_the_key(pem: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://oauth2.googleapis.com/token"
        return httpx.Response(200, json={"access_token": "for-an-hour"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    key = {"service_account_key": _google_file(pem)}
    assert exchanged(GCP, key, client) == {"access_token": "for-an-hour"}
    assert exchanged(AWS, CREDENTIALS["aws"], client) == {}


# --- The run -------------------------------------------------------------------------------

FAKE = """#!{python}
import json, os, sys
argv = sys.argv[1:]
out = argv[argv.index("-o") + 1]
with open(argv[argv.index("--log-file") + 1], "w") as f:
    f.write("ERROR " + os.environ["AWS_SECRET_ACCESS_KEY"] + " " + ",".join(sorted(os.environ)))
with open(os.path.join(out, "prowler.ocsf.json"), "w") as f:
    json.dump({findings!r}, f)
sys.exit({code})
"""


def _finding(check: str, account: str = NUMBER) -> dict[str, Any]:
    found = json.loads(
        (ROOT / "scanner/fixtures/synthetic/googleworkspace/scan.ocsf.json").read_bytes()
    )[0]
    found["metadata"]["event_code"] = check
    found["cloud"]["account"]["uid"] = account
    found["resources"][0]["data"] = {"metadata": {"UserName": "person"}}
    return dict(found)


def _run(
    tmp_path: Path,
    findings: list[dict[str, Any]],
    verdict: str = "ok",
    tenant: str = "",
    code: int = 0,
    exchange: Callable[..., dict[str, str]] = lambda *_: {},
) -> ExitCode:
    executable = tmp_path / "prowler"
    executable.write_text(FAKE.format(python=sys.executable, findings=findings, code=code))
    executable.chmod(0o755)
    job: Job = load_job(
        json.dumps(
            {
                "organization_id": "aaaaaaaa-0000-4000-8000-000000000001",
                "scan_id": "dddddddd-0000-4000-8000-000000000001",
                "attempt": 1,
                "provider": "aws",
                "tenant": tenant,
                "excluded": [],
                "allowlist_version": AWS.version,
                "account": {},
                "credential_ref": "local:connector-1",
            }
        ).encode(),
        SHIPPED,
    )

    def verifier(*_: Any) -> dict[str, Any]:
        return {"verdict": verdict, "tenant_id": NUMBER}

    sink = DirectorySink(tmp_path / "output")
    work = tmp_path / "work"
    return run_cloud(job, AWS, CREDENTIALS["aws"], sink, work, str(executable), verifier, exchange)


def test_a_cloud_run_stores_its_own_check_ids_and_no_secret(tmp_path: Path) -> None:
    assert _run(tmp_path, [_finding("iam_root_mfa_enabled")]) is ExitCode.DONE
    output = tmp_path / "output"
    raw = (output / CONNECTOR_FILE).read_bytes()
    assert [f.check_id for f in parse_findings(raw)] == ["aws_iam_root_mfa_enabled"]
    assert b"UserName" not in raw
    log = (output / "prowler.log").read_text()
    assert SECRET not in log and "DATABASE" not in log
    manifest = (output / "manifest.json").read_bytes()
    verify_manifest(manifest, lambda name: (output / name).read_bytes(), 10**6)


def test_a_token_that_cannot_be_had_a_second_time_is_tried_again_later(tmp_path: Path) -> None:
    def gone(*_: Any) -> dict[str, str]:
        raise RestRevokedError

    code = _run(tmp_path, [_finding("iam_root_mfa_enabled")], exchange=gone)
    assert code is ExitCode.VERIFICATION_TRANSIENT
    report = json.loads((tmp_path / "output" / VERIFICATION_FILE).read_bytes())
    assert report["verdict"] == "transient"
    assert not (tmp_path / "output" / CONNECTOR_FILE).exists()


def test_the_token_prowler_receives_is_not_in_the_stored_log(tmp_path: Path) -> None:
    short = "lasts-an-hour-0123456789"
    # The fake Prowler writes this variable in its log.
    code = _run(tmp_path, [], exchange=lambda *_: {"secret_access_key": short})
    assert code is ExitCode.DONE
    assert short not in (tmp_path / "output" / "prowler.log").read_text()


@pytest.mark.parametrize(
    "finding",
    [_finding("iam_root_mfa_enabled", "999999999999"), _finding("iam_check_saml_providers_sts")],
    ids=["another account", "a check nobody asked for"],
)
def test_output_that_was_not_asked_for_is_refused(tmp_path: Path, finding: dict[str, Any]) -> None:
    assert _run(tmp_path, [finding]) is ExitCode.OUTPUT_INVALID
    assert not (tmp_path / "output" / CONNECTOR_FILE).exists()


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"verdict": "over_privileged"}, ExitCode.VERIFICATION_REFUSED),
        ({"verdict": "transient"}, ExitCode.VERIFICATION_TRANSIENT),
        ({"tenant": "999999999999"}, ExitCode.DONE),  # the worker refuses the other account
    ],
    ids=["writes", "transient", "moved"],
)
def test_prowler_does_not_start_unless_the_credential_is_right(
    tmp_path: Path, changes: dict[str, str], code: ExitCode
) -> None:
    assert _run(tmp_path, [_finding("iam_root_mfa_enabled")], **changes) is code
    assert [p.name for p in (tmp_path / "output").iterdir()] == [VERIFICATION_FILE]


def test_a_failed_prowler_keeps_its_scrubbed_log(tmp_path: Path) -> None:
    assert _run(tmp_path, [], code=1) is ExitCode.PROWLER_FAILED
    assert SECRET not in (tmp_path / "output" / "prowler.log").read_text()


@pytest.mark.parametrize("token", ["no-dots", "a.b.c", "a.!!!.c", "a.eyJ4Ijo.c"])
def test_an_azure_token_of_another_shape_is_asked_for_again(token: str) -> None:
    result = _azure(
        override=lambda r: (
            httpx.Response(200, json={"access_token": token})
            if r.url.host == "login.microsoftonline.com"
            else None
        )
    )
    assert result["verdict"] == "transient"


@pytest.mark.parametrize("body", [b"<html>maintenance</html>", b'["a"]', b"[null]"])
def test_a_page_instead_of_a_list_is_asked_for_again(pem: str, body: bytes) -> None:
    def okta(request: httpx.Request) -> httpx.Response | None:
        return httpx.Response(200, content=body) if request.url.path.endswith("/roles") else None

    assert _okta(pem, override=okta)["verdict"] == "transient"

    def github(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/app":
            return httpx.Response(200, json={"permissions": dict(READS)})
        return httpx.Response(200, content=body)

    client = httpx.Client(transport=httpx.MockTransport(github))
    result = verify_github(GITHUB, {**ACCOUNTS["github"], "private_key": pem}, client)
    assert result["verdict"] == "transient"
