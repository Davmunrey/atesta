"""Is a cloud credential read-only? (connector-definitions spec, Clouds; rule 1).

Each cloud says it in its own way, so each has its own reading, compared with what the definition
asks for. Everything the credential holds is listed: one policy, role or permission that is not
expected refuses it, and what cannot be read is never taken for an absence. The answers are used
here and dropped; the report carries names of policies, roles and permissions only.
"""

import base64
import json
import os
import re
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

import httpx
from atesta_core.connectors.definition import Definition
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from atesta_scanner.connector import refused, report
from atesta_scanner.rest import RestDeniedError, RestRevokedError, RestTransientError

MAX_PAGES = 50
_GUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_USER_ARN = re.compile(r"arn:aws[a-z-]*:iam::([0-9]{12}):user/(?:[^/]+/)*([^/]+)")
_AWS_REVOKED = frozenset(
    {"InvalidClientTokenId", "SignatureDoesNotMatch", "InvalidAccessKeyId", "ExpiredToken"}
)
_AWS_DENIED = frozenset({"AccessDenied", "AccessDeniedException"})
# Azure's built-in role ids are the same in every tenant.
_AZURE_ROLES = {
    "acdd72a7-3385-48ef-bd42-f606fba81ae7": "Reader",
    "39bc4728-0917-49c7-9d2c-d95423bc2eb4": "Security Reader",
}
# Entra writes this in `wids` for an identity with no directory role at all.
_NO_DIRECTORY_ROLE = "0997a1d0-0d1d-4acb-b408-d5ca73121e90"
ARM = "https://management.azure.com"
LOGIN = "https://login.microsoftonline.com"
GITHUB = "https://api.github.com"


def _judged(
    tenant: str | None, held: Sequence[str], expected: Sequence[str], limits: Sequence[str]
) -> dict[str, Any]:
    """`ok` only when the credential holds exactly what is asked for."""
    extra, missing = sorted(set(held) - set(expected)), sorted(set(expected) - set(held))
    verdict = "over_privileged" if extra else "incomplete" if missing or not tenant else "ok"
    return report(
        verdict,
        tenant_id=tenant,
        granted={"cloud": sorted(set(held))[:200]},
        missing=missing,
        extra=extra[:200],
        limits=list(limits),
    )


# --- AWS -----------------------------------------------------------------------------------


def _aws_session(credential: Mapping[str, str]) -> Any:
    import boto3  # type: ignore[import-untyped]  # noqa: PLC0415 - only a run needs it
    from botocore.config import Config  # type: ignore[import-untyped]  # noqa: PLC0415 - as above
    from botocore.session import get_session  # type: ignore[import-untyped]  # noqa: PLC0415 - as above

    # The customer's key and nothing else: never the task's own role. The proxy is given here
    # because the task's NO_PROXY sends AWS calls to its own VPC endpoints, not to the internet.
    core = get_session()
    if proxy := os.environ.get("HTTPS_PROXY"):
        core.set_default_client_config(Config(proxies={"https": proxy}))
    return boto3.Session(
        aws_access_key_id=credential["access_key_id"],
        aws_secret_access_key=credential["secret_access_key"],
        region_name="us-east-1",  # IAM and STS are global; their endpoint is there
        botocore_session=core,
    )


def verify_aws(
    definition: Definition,
    credential: Mapping[str, str],
    session: Callable[[Mapping[str, str]], Any] = _aws_session,
) -> dict[str, Any]:
    """An IAM user whose only permissions are the AWS managed policies the definition names."""
    from botocore.exceptions import (  # type: ignore[import-untyped]  # noqa: PLC0415 - as above
        BotoCoreError,
        ClientError,
    )

    try:
        aws = session(credential)
        arn = str(aws.client("sts").get_caller_identity()["Arn"])
        user = _USER_ARN.fullmatch(arn)
        if user is None:  # the root user, or a temporary session of some role
            return report("over_privileged", extra=["not_an_iam_user"])
        account, name = user.groups()
        iam = aws.client("iam")

        def listed(operation: str, field: str) -> list[Any]:
            pages = iam.get_paginator(operation).paginate(UserName=name)
            return [item for page in pages for item in page[field]]

        policies = listed("list_attached_user_policies", "AttachedPolicies")
        held = [
            p["PolicyName"]
            if re.fullmatch(r"arn:aws[a-z-]*:iam::aws:policy/.*", p["PolicyArn"])
            else f"own:{p['PolicyName']}"  # a customer policy may borrow a managed one's name
            for p in policies
        ]
        held += [f"inline:{p}" for p in listed("list_user_policies", "PolicyNames")]
        held += [f"group:{g['GroupName']}" for g in listed("list_groups_for_user", "Groups")]
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", ""))
        if code in _AWS_REVOKED:
            return refused("revoked")
        if code in _AWS_DENIED:
            return report("incomplete", missing=sorted(definition.read_only.required))
        return refused("transient")
    except BotoCoreError:
        return refused("transient")
    return _judged(account, held, definition.read_only.required, definition.scan_limits)


# --- HTTP, for the other two ---------------------------------------------------------------


def _send(client: httpx.Client, method: str, url: str, **options: Any) -> httpx.Response:
    try:
        response = client.request(method, url, follow_redirects=False, **options)
    except httpx.HTTPError:
        raise RestTransientError("the vendor is unreachable") from None
    status = response.status_code
    if status == 401:
        raise RestRevokedError
    limited = status == 403 and response.headers.get("x-ratelimit-remaining") == "0"
    if status == 429 or status >= 500 or limited or 300 <= status < 400:
        raise RestTransientError(f"the vendor answered {status}")
    if status >= 400:
        raise RestDeniedError(status)
    return response


def _object(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise RestTransientError("the vendor's answer is not an object")
    return body


def _guarded(read: Callable[[], dict[str, Any]], required: Sequence[str]) -> dict[str, Any]:
    try:
        return read()
    except RestRevokedError:
        return refused("revoked")
    except RestDeniedError:
        return report("incomplete", missing=sorted(required))
    except (RestTransientError, KeyError, TypeError):
        return refused("transient")


# --- Azure ---------------------------------------------------------------------------------


def _claims(token: str) -> dict[str, Any]:
    """What Microsoft wrote in the token it has just answered with. Not a check of its signature:
    the token came from Microsoft's own address, and Azure checks it on every request."""
    part = token.split(".")[1]
    data = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    if not isinstance(data, dict):
        raise TypeError("claims")
    return data


def _azure_token(client: httpx.Client, values: Mapping[str, str], resource: str) -> str:
    form = {
        "grant_type": "client_credentials",
        "client_id": values["client_id"],
        "client_secret": values["client_secret"],
        "scope": f"{resource}/.default",
    }
    try:
        answer = _send(client, "POST", f"{LOGIN}/{values['tenant']}/oauth2/v2.0/token", data=form)
    except RestDeniedError:  # 400: the secret expired, or the application is gone
        raise RestRevokedError from None
    return str(_object(answer)["access_token"])


def _azure_pages(client: httpx.Client, url: str, token: str, **query: str) -> Iterator[Any]:
    options: dict[str, Any] = {"params": query}
    for _ in range(MAX_PAGES):
        headers = {"Authorization": f"Bearer {token}"}
        body = _object(_send(client, "GET", url, headers=headers, **options))
        yield from body["value"]
        following = body.get("nextLink")
        if not following:
            return
        if not str(following).startswith(f"{ARM}/"):  # the token goes to Azure and nowhere else
            raise RestTransientError("the next page is at another address")
        url, options = str(following), {}
    raise RestTransientError("the list does not end")


def verify_azure(
    definition: Definition, values: Mapping[str, str], client: httpx.Client
) -> dict[str, Any]:
    """An application whose only Azure roles, in every subscription it reaches, only read.

    Roles given to a group it belongs to count too: `assignedTo` follows groups.
    """

    def read() -> dict[str, Any]:
        token = _azure_token(client, values, ARM)
        principal = str(_claims(token)["oid"])
        if not re.fullmatch(_GUID, principal):
            raise TypeError("oid")
        graph = _claims(_azure_token(client, values, "https://graph.microsoft.com"))
        # Entra application permissions: Azure reading needs none.
        held = [f"entra:{role}" for role in graph.get("roles", [])]
        # Directory roles, such as an administrator's, when the token names them.
        roles = {str(role).lower() for role in graph.get("wids", [])} - {_NO_DIRECTORY_ROLE}
        held += [f"entra_role:{role}" for role in roles]
        reached = [
            str(s["subscriptionId"]).lower()
            for s in _azure_pages(
                client, f"{ARM}/subscriptions", token, **{"api-version": "2022-12-01"}
            )
        ]
        subscription = values["subscription"].lower()
        if subscription not in reached:
            raise RestDeniedError(404)
        for one in reached:
            for assignment in _azure_pages(
                client,
                f"{ARM}/subscriptions/{one}/providers/Microsoft.Authorization/roleAssignments",
                token,
                **{"api-version": "2022-04-01", "$filter": f"assignedTo('{principal}')"},
            ):
                role = str(assignment["properties"]["roleDefinitionId"]).rsplit("/", 1)[-1].lower()
                held.append(_AZURE_ROLES.get(role, f"role:{role}"))
        return _judged(subscription, held, definition.read_only.required, definition.scan_limits)

    return _guarded(read, definition.read_only.required)


# --- GitHub --------------------------------------------------------------------------------


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def github_assertion(app_id: str, pem: str, now: int) -> str | None:
    """The JWT that proves the key is the app's (GitHub, "Generating a JWT"), or None when what
    was pasted is not an RSA private key."""
    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        return None
    if not isinstance(key, rsa.RSAPrivateKey):
        return None
    parts = [{"alg": "RS256", "typ": "JWT"}, {"iat": now - 60, "exp": now + 540, "iss": app_id}]
    text = ".".join(_b64(json.dumps(part, separators=(",", ":")).encode()) for part in parts)
    return f"{text}.{_b64(key.sign(text.encode(), padding.PKCS1v15(), hashes.SHA256()))}"


def verify_github(
    definition: Definition,
    values: Mapping[str, str],
    client: httpx.Client,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """A GitHub App of the customer's own, whose every permission, wherever it is installed, is
    `read`. The account is the organization's name as GitHub writes it, which findings carry."""

    def read() -> dict[str, Any]:
        token = github_assertion(values["app_id"], values["private_key"], int(clock()))
        if token is None:
            raise RestRevokedError
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        app = _object(_send(client, "GET", f"{GITHUB}/app", headers=headers))
        grants = [app["permissions"]]
        tenant = None
        for page in range(1, MAX_PAGES + 1):
            query = {"per_page": "100", "page": str(page)}
            rows = _send(
                client, "GET", f"{GITHUB}/app/installations", headers=headers, params=query
            ).json()
            if not isinstance(rows, list):
                raise RestTransientError("the vendor's answer is not a list")
            for row in rows:
                grants.append(row["permissions"])
                login = str(row["account"]["login"])
                if login.lower() == values["organization"].lower():
                    if row.get("suspended_at"):
                        raise RestRevokedError
                    tenant = login
                    asked = row["permissions"]
            if len(rows) < 100:
                break
        else:
            raise RestTransientError("the list does not end")
        if tenant is None:
            raise RestDeniedError(404)
        writes = {f"{name}:{level}" for g in grants for name, level in g.items() if level != "read"}
        held = {f"{name}:{level}" for name, level in asked.items()}
        required = definition.read_only.required
        # Reading more than is asked for is not a write: it is granted, not refused.
        return _judged(
            tenant,
            sorted((held & set(required)) | writes),
            required,
            definition.scan_limits,
        )

    return _guarded(read, definition.read_only.required)


def verify_cloud(
    definition: Definition,
    account: Mapping[str, str],
    credential: Mapping[str, str],
    client: httpx.Client,
) -> dict[str, Any]:
    provider = "" if definition.scan is None else definition.scan.provider
    if provider == "aws":
        return verify_aws(definition, credential)
    reader = {"azure": verify_azure, "github": verify_github}[provider]
    return reader(definition, {**account, **credential}, client)
