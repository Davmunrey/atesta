"""The Prowler invocation contract (scanner-connectors spec, Prowler invocation).

The argv is fixed per provider; only the excluded check ids vary, and each must be a plain check
id so none can pass as a flag. The child process environment is built from scratch: the parent's
environment (task role, AWS settings) never reaches Prowler, and the credential reaches it only
here, never on argv or disk.
"""

import os
import re
from collections.abc import Iterable, Mapping

from atesta_core.connectors.definition import Definition, placeholders

_PROWLER_PROVIDER = {"m365": "m365", "google_workspace": "googleworkspace"}
_AUTH = {"m365": ["--certificate-auth"], "google_workspace": []}
_CHECK_ID = re.compile(r"[a-z0-9]+(_[a-z0-9]+)+")
# Prowler 5.52.0: certificate auth reads AZURE_CLIENT_ID, AZURE_TENANT_ID and
# M365_CERTIFICATE_CONTENT (m365_provider.py:494); the Google provider reads only
# GOOGLEWORKSPACE_* (googleworkspace_provider.py:247, :307-362). The M365 secret is Grulla's one
# certificate for every tenant (D5), so it never names a tenant: AZURE_TENANT_ID comes from the
# job's pin, and a scan can only reach the tenant the connection pinned.
# The Google subject is connection data, not a secret: the wrapper sets it from job.json (issue
# 390). The verifier key (D7) is never a Prowler variable, so a scan run refuses a credential
# that holds it.
GOOGLE_SCAN_KEY = "GOOGLEWORKSPACE_CREDENTIALS_CONTENT"
GOOGLE_VERIFIER_KEY = "ATESTA_GOOGLE_VERIFIER_CREDENTIALS_CONTENT"
_CREDENTIAL = {
    "m365": frozenset({"AZURE_CLIENT_ID", "M365_CERTIFICATE_CONTENT"}),
    "google_workspace": frozenset({GOOGLE_SCAN_KEY}),
}
_TENANT_VARIABLE = {"m365": "AZURE_TENANT_ID"}
_SUBJECT_VARIABLE = {"google_workspace": "GOOGLEWORKSPACE_DELEGATED_USER"}
_GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_BASE_ENV = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "HOME": "/home/scanner",  # tmpfs: PowerShell caches on a read-only root filesystem
    "TMPDIR": "/work/tmp",
    "LANG": "C.UTF-8",
    "POWERSHELL_TELEMETRY_OPTOUT": "1",
}


def _provider(provider: str) -> str:
    if provider not in _PROWLER_PROVIDER:
        raise ValueError("unknown provider")
    return provider


def _output(work: str) -> list[str]:
    return [
        *("-M", "json-ocsf", "-o", f"{work}/out", "-F", "prowler", "--no-banner"),
        *("--log-level", "ERROR", "--log-file", f"{work}/prowler.log", "-z"),
    ]


def prowler_argv(provider: str, excluded: Iterable[str], work: str = "/work") -> list[str]:
    checks = sorted(excluded)
    for check in checks:
        if not _CHECK_ID.fullmatch(check):
            raise ValueError("excluded entry is not a check id")
    argv = [
        "prowler",
        _PROWLER_PROVIDER[_provider(provider)],
        *_AUTH[provider],
        *_output(work),
    ]
    return [*argv, "--excluded-checks", *checks] if checks else argv


def child_env(
    provider: str, credential: Mapping[str, str], tenant: str, subject: str | None = None
) -> dict[str, str]:
    """The whole environment of the Prowler process. Errors name variables, never values."""
    expected = _CREDENTIAL[_provider(provider)]
    if set(credential) != expected:
        names = ", ".join(sorted(set(credential) ^ expected))
        raise ValueError(f"credential must hold exactly the {provider} variables: {names}")
    empty = sorted(name for name, value in credential.items() if not value)
    if empty:
        raise ValueError(f"credential variables are empty: {', '.join(empty)}")
    env = {**_BASE_ENV, **credential}
    if proxy := os.environ.get("HTTPS_PROXY"):  # not a secret, and the container's only way out
        env["HTTPS_PROXY"] = proxy
    variable = _TENANT_VARIABLE.get(provider)
    if variable is not None:
        if not _GUID.fullmatch(tenant):
            raise ValueError("the job's M365 tenant pin is not a tenant id")
        env[variable] = tenant
    subject_variable = _SUBJECT_VARIABLE.get(provider)
    if subject_variable is not None:
        if not subject:
            raise ValueError("the job names no Google subject")
        env[subject_variable] = subject
    return env


def _filled(template: str, values: Mapping[str, str]) -> str:
    for name in placeholders(template):
        template = template.replace("{" + name + "}", values[name])
    return template


def cloud_argv(definition: Definition, account: Mapping[str, str], work: str) -> list[str]:
    """A cloud definition's run: the checks it lists and no other, and never a secret (the
    definition cannot name one here). Values were matched with their fields' patterns."""
    if definition.scan is None:
        raise ValueError("the definition names no cloud")
    checks = [definition.engine_id(check) for check in definition.check_ids]
    if not all(_CHECK_ID.fullmatch(check) for check in checks):
        raise ValueError("listed entry is not a check id")
    arguments = [_filled(argument, account) for argument in definition.scan.arguments]
    if any(value.startswith("-") for value in account.values()):
        raise ValueError("an account value cannot be a flag")
    return ["prowler", definition.scan.provider, *arguments, *_output(work), "--checks", *checks]


def cloud_env(definition: Definition, values: Mapping[str, str]) -> dict[str, str]:
    """The whole environment of a cloud run's Prowler process."""
    if definition.scan is None:
        raise ValueError("the definition names no cloud")
    own = {name: _filled(value, values) for name, value in definition.scan.environment}
    return {**_BASE_ENV, **own}
