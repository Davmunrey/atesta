"""One wrapper run (scanner-connectors spec, Scanner image and wrapper; Logs and personal data).

Prowler runs as a child process with the minimal environment and its stdout and stderr
discarded. Its log is kept only scrubbed. The OCSF output must parse strictly and belong to the
job's tenant; it is stored stripped of resource dumps (D10). Outputs are write-once and the
manifest is written last, recording the raw OCSF hash: a run without a manifest is not ingested.
"""

import hashlib
import json
import os
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
from atesta_core.accounts import Account
from atesta_core.connectors.definition import Definition, check_credential
from atesta_core.manifest import build_manifest
from atesta_core.ocsf import OcsfError, TenantMismatchError, parse_findings, pin_tenant

from atesta_scanner import connector
from atesta_scanner.accounts import read_consented, read_described, sealed
from atesta_scanner.entra_token import (
    TokenRevokedError,
    TokenTransientError,
    TokenUnavailableError,
    m365_graph_token,
)
from atesta_scanner.exits import ExitCode, after_prowler
from atesta_scanner.google_api import GoogleApi
from atesta_scanner.google_token import delegated_token, load_key
from atesta_scanner.graph import Graph
from atesta_scanner.invocation import (
    GOOGLE_SCAN_KEY,
    GOOGLE_VERIFIER_KEY,
    child_env,
    cloud_argv,
    cloud_env,
    prowler_argv,
)
from atesta_scanner.job import Job
from atesta_scanner.rest import Rest, RestDeniedError, RestRevokedError, RestTransientError
from atesta_scanner.scrub import scrub
from atesta_scanner.strip import OutputInvalidError, strip_metadata
from atesta_scanner.verify_cloud import exchanged, verify_cloud
from atesta_scanner.verify_google import GoogleTarget, verify_google
from atesta_scanner.verify_m365 import report, verify_m365

OCSF_FILE, LOG_FILE, MANIFEST_FILE = "prowler.ocsf.json", "prowler.log", "manifest.json"
VERIFICATION_FILE = "verification.json"  # read by the worker on exit 10 (record_verification)
# A Google scan run follows the verify run into the same write-once out/ (issue 398).
SCAN_VERIFICATION_FILE = "scan-verification.json"
# (job, credential, full): `full` is False in a scan run, where Google re-checks steps 1 and 2
# with the scan key only (D7); M365 always runs every step.
type Verifier = Callable[[Job, Mapping[str, str], bool], dict[str, Any]]
type AccountReader = Callable[[Job, Mapping[str, str], str], list[Account]]
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


class OutputExistsError(FileExistsError):
    """Scan outputs are write-once."""


class Sink(Protocol):
    """Where a run's outputs go, write-once: a local folder, or S3 in AWS (issue 444)."""

    def write(self, name: str, data: bytes) -> None: ...


class DirectorySink:
    """The attempt's out/ folder (a local mount; S3 with if-none-match in AWS)."""

    def __init__(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self._root = root

    def write(self, name: str, data: bytes) -> None:
        if not _NAME.fullmatch(name):
            raise ValueError("unsafe output name")
        try:
            with (self._root / name).open("xb") as handle:
                handle.write(data)
        except FileExistsError:
            raise OutputExistsError(name) from None


def read_credential(raw: bytes) -> dict[str, str]:
    """The credential arrives on stdin as {variable: value}. Errors never echo it."""
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValueError("credential on stdin is not JSON") from None
    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        raise ValueError("credential on stdin must map variable names to strings")
    return data


def _prowler(argv: Sequence[str], env: Mapping[str, str]) -> int:
    # In AWS the only way out is the egress proxy (issue 454), and Prowler's environment is built
    # from scratch: without this it has no way to reach the vendor. NO_PROXY is not passed on, so
    # calls to a customer's own AWS account take the proxy too.
    proxy = {name: os.environ[name] for name in ("HTTPS_PROXY",) if name in os.environ}
    devnull = subprocess.DEVNULL  # stdout and stderr never reach the container log
    process = subprocess.run(  # noqa: S603 - fixed argv, validated check ids, no shell
        list(argv), env={**env, **proxy}, stdin=devnull, stdout=devnull, stderr=devnull, check=False
    )
    return process.returncode


def _verify_google(job: Job, credential: Mapping[str, str], full: bool) -> dict[str, Any]:
    """The mode is the command, never the credential: a verify run without the verifier key is
    exit 11, not a scan run's lighter check (issue 390)."""
    expected = {GOOGLE_SCAN_KEY, GOOGLE_VERIFIER_KEY} if full else {GOOGLE_SCAN_KEY}
    if set(credential) != expected or job.google_subject is None:
        raise TokenUnavailableError("the credential does not hold exactly this run's keys")
    scan_key = load_key(credential[GOOGLE_SCAN_KEY])
    verifier_key = load_key(credential[GOOGLE_VERIFIER_KEY]) if full else None
    subject = job.google_subject
    target = GoogleTarget(
        subject=subject,
        tenant=job.tenant,
        unique_ids=job.google_service_accounts,
        since=job.verified_since,
        version=job.allowlist_version,
    )
    with httpx.Client(timeout=30.0) as client:
        return verify_google(
            lambda key, scopes: delegated_token(client, key, subject, scopes),
            lambda token: GoogleApi(token, client),
            target,
            scan_key,
            verifier_key,
        )


def verify_job(job: Job, credential: Mapping[str, str], full: bool = True) -> dict[str, Any]:
    """Read-only verification (spec, Read-only verification): M365 steps 1 to 6, Google 1 to 3."""
    if job.provider == "google_workspace":
        return _verify_google(job, credential, full)
    client_id = credential["AZURE_CLIENT_ID"]
    try:
        token = m365_graph_token(client_id, job.tenant, credential["M365_CERTIFICATE_CONTENT"])
    except TokenRevokedError:
        return report("revoked")
    except TokenTransientError:
        return report("transient")
    with httpx.Client(timeout=30.0) as client:
        graph = Graph(token, client)
        return verify_m365(
            graph,
            app_id=client_id,
            tenant=job.tenant,
            version=job.allowlist_version,
            admin_oid=job.admin_oid,
        )


def _verified(
    job: Job,
    credential: Mapping[str, str],
    sink: Sink,
    verifier: Verifier | None,
    full: bool,
) -> tuple[ExitCode, dict[str, Any]]:
    try:
        result = (verifier or verify_job)(job, credential, full)
    except TokenUnavailableError:
        return ExitCode.CREDENTIAL_UNAVAILABLE, {}
    scan_run = not full and job.provider == "google_workspace"
    name = SCAN_VERIFICATION_FILE if scan_run else VERIFICATION_FILE
    sink.write(name, json.dumps(result, sort_keys=True).encode())
    if result["verdict"] == "ok":
        return ExitCode.DONE, result
    if result["verdict"] == "transient":
        return ExitCode.VERIFICATION_TRANSIENT, result
    return ExitCode.VERIFICATION_REFUSED, result


def run_verification(
    job: Job,
    credential: Mapping[str, str],
    sink: Sink,
    verifier: Verifier | None = None,
) -> ExitCode:
    """Write the verification report; DONE only for `ok`. Fails closed (rule 1)."""
    return _verified(job, credential, sink, verifier, full=True)[0]


def _write_all(sink: Sink, files: Mapping[str, bytes]) -> None:
    for name, data in files.items():
        sink.write(name, data)


def run_scan(
    job: Job,
    credential: Mapping[str, str],
    sink: Sink,
    work: Path,
    executable: str = "prowler",
    verifier: Verifier | None = None,
    accounts: AccountReader = read_consented,
) -> ExitCode:
    """Step 0 verifies; Prowler runs only after an `ok`."""
    try:
        env = child_env(job.provider, credential, job.tenant, job.google_subject)
    except ValueError:
        return ExitCode.CREDENTIAL_UNAVAILABLE
    verified, result = _verified(job, credential, sink, verifier, full=False)
    if verified is not ExitCode.DONE:
        return verified
    # Google findings carry the customer id the verifier read: before the first `ok` the job
    # names only the entered primary domain, which step 2 tied to that customer.
    pin = job.tenant if job.provider == "m365" else result.get("tenant_id")
    (work / "out").mkdir(parents=True, exist_ok=True)
    (work / "tmp").mkdir(exist_ok=True)
    argv = prowler_argv(job.provider, job.excluded, work=str(work))
    code = after_prowler(_prowler([executable, *argv[1:]], env))
    log_path = work / LOG_FILE
    text = log_path.read_text(errors="replace") if log_path.exists() else ""
    log = scrub(text, credential.values()).encode()
    sink.write(LOG_FILE, log)
    if code is not ExitCode.DONE:
        return code
    try:
        if not isinstance(pin, str) or not pin:
            raise TenantMismatchError("the verifier read no customer")
        raw = (work / "out" / OCSF_FILE).read_bytes()
        pin_tenant(parse_findings(raw), job.provider, pin)
        stripped = strip_metadata(raw)
    except (OSError, OcsfError, TenantMismatchError, OutputInvalidError):
        return ExitCode.OUTPUT_INVALID
    sink.write(OCSF_FILE, stripped)
    raw_sha256 = {OCSF_FILE: hashlib.sha256(raw).hexdigest()}
    people = sealed(job, lambda: accounts(job, credential, pin))
    _write_all(sink, people)
    outputs = {OCSF_FILE: stripped, LOG_FILE: log, **people}
    sink.write(MANIFEST_FILE, build_manifest(outputs, raw_sha256))
    return ExitCode.DONE


CONNECTOR_FILE = "atesta.ocsf.json"  # the findings of a connector definition's run
EMPTY_FILE = "empty.json"  # the checks that read their whole list and found it empty (#810)


def run_connector(
    job: Job,
    definition: Definition,
    credential: Mapping[str, str],
    sink: Sink,
    client: httpx.Client | None = None,
) -> ExitCode:
    """Verify, then read: one process, one client, the same outputs as a Prowler run."""
    if check_credential(definition, credential):
        return ExitCode.CREDENTIAL_UNAVAILABLE
    with client or httpx.Client(timeout=30.0, trust_env=True) as http:
        try:
            rest = Rest(definition, job.account, credential, http)
            result = connector.verify(definition, rest, job.account)
        except RestRevokedError:
            result = connector.refused("revoked")
        except RestDeniedError:  # no sign-in at the address that was typed
            result = connector.report("incomplete", missing=["account_not_readable"])
        except RestTransientError:
            result = connector.refused("transient")
        # The credential belongs to another account than the one pinned: nothing more is read, and
        # the worker refuses an `ok` from another tenant before it looks for findings.
        moved = bool(job.tenant) and result["tenant_id"] not in (None, job.tenant)
        sink.write(VERIFICATION_FILE, json.dumps(result, sort_keys=True).encode())
        if result["verdict"] == "transient":
            return ExitCode.VERIFICATION_TRANSIENT
        if result["verdict"] != "ok":
            return ExitCode.VERIFICATION_REFUSED
        if moved:
            return ExitCode.DONE
        try:
            now = datetime.now(UTC)
            rows = connector.Rows(definition, rest)
            output, empty = connector.findings(definition, rows, result["tenant_id"], now)
        except (RestTransientError, RestRevokedError):
            return ExitCode.PROWLER_FAILED
        people = {}
        if definition.accounts is not None:
            people = sealed(job, lambda: read_described(definition, rows.of, now))
    files = {CONNECTOR_FILE: output, EMPTY_FILE: json.dumps(empty).encode(), **people}
    _write_all(sink, files)
    sink.write(MANIFEST_FILE, build_manifest(files))
    return ExitCode.DONE


def _own_ids(raw: bytes, definition: Definition) -> bytes:
    """Prowler's output with each check named as this definition names it. A finding of a check
    that was not asked for is not output Grulla reads."""
    data = json.loads(raw)
    known = set(definition.check_ids)
    for finding in data:
        name = f"{definition.key}_{finding['metadata']['event_code']}"
        if name not in known:
            raise OutputInvalidError("a finding of a check that was not asked for")
        finding["metadata"]["event_code"] = name
    return json.dumps(data, separators=(",", ":")).encode()


def run_cloud(
    job: Job,
    definition: Definition,
    credential: Mapping[str, str],
    sink: Sink,
    work: Path,
    executable: str = "prowler",
    verifier: Callable[..., dict[str, Any]] = verify_cloud,
    exchange: Callable[..., dict[str, str]] = exchanged,
) -> ExitCode:
    """A cloud definition: verify what the credential holds, then Prowler with its checks only.

    The outputs are a connector's, so the worker reads both alike, plus Prowler's scrubbed log.
    """
    if check_credential(definition, credential):
        return ExitCode.CREDENTIAL_UNAVAILABLE
    with httpx.Client(timeout=30.0) as client:
        result = verifier(definition, job.account, credential, client)
        carried = dict(credential)
        if result["verdict"] == "ok":
            try:
                carried |= exchange(definition, credential, client)
            except (RestDeniedError, RestRevokedError, RestTransientError):
                result = connector.refused("transient")  # it answered a moment ago: try again
    sink.write(VERIFICATION_FILE, json.dumps(result, sort_keys=True).encode())
    if result["verdict"] == "transient":
        return ExitCode.VERIFICATION_TRANSIENT
    if result["verdict"] != "ok":
        return ExitCode.VERIFICATION_REFUSED
    if job.tenant and result["tenant_id"] != job.tenant:
        return ExitCode.DONE  # the worker refuses an `ok` from another account
    (work / "out").mkdir(parents=True, exist_ok=True)
    (work / "tmp").mkdir(exist_ok=True)
    argv = cloud_argv(definition, job.account, str(work))
    code = after_prowler(
        _prowler([executable, *argv[1:]], cloud_env(definition, {**job.account, **carried}))
    )
    log_path = work / LOG_FILE
    text = log_path.read_text(errors="replace") if log_path.exists() else ""
    # A private key is several lines, which a log may break apart or escape.
    lines = [line for value in carried.values() for line in value.splitlines()]
    log = scrub(text, lines).encode()
    sink.write(LOG_FILE, log)
    if code is not ExitCode.DONE:
        return code
    try:
        raw = (work / "out" / OCSF_FILE).read_bytes()
        pin_tenant(parse_findings(raw), job.provider, result["tenant_id"])
        output = _own_ids(strip_metadata(raw), definition)
    except (OSError, OcsfError, TenantMismatchError, OutputInvalidError):
        return ExitCode.OUTPUT_INVALID
    sink.write(CONNECTOR_FILE, output)
    raw_sha256 = {CONNECTOR_FILE: hashlib.sha256(raw).hexdigest()}
    sink.write(MANIFEST_FILE, build_manifest({CONNECTOR_FILE: output, LOG_FILE: log}, raw_sha256))
    return ExitCode.DONE
