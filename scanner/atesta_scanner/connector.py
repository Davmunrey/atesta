"""One run of a connector definition: verify the credential, then the checks (ADR-005, rule 1).

The credential is checked before every scan, like the other providers'. A request the vendor
denies leaves its checks without a finding, so ingest stores them as not evaluated; a request
that fails for a passing reason ends the attempt, so half a list is never scored.
"""

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from atesta_core.connectors.definition import TOKEN_ANSWER, Check, Definition
from atesta_core.connectors.evaluate import (
    Observation,
    UnansweredError,
    check_read_only,
    evaluate,
    granted,
    limits,
    read_field,
)

from atesta_scanner.rest import Rest, RestDeniedError

PARENT = "_parent"  # the row a repeated request was made for, under this name in each of its rows


def report(verdict: str, **fields: Any) -> dict[str, Any]:
    empty: dict[str, Any] = {
        "tenant_id": None,
        "granted": {},
        "missing": [],
        "extra": [],
        "limits": [],
    }
    return {"verdict": verdict, **empty, **fields}


def refused(verdict: str) -> dict[str, Any]:
    return report(verdict)


def _tenant(definition: Definition, rest: Rest, account: Mapping[str, str]) -> str | None:
    if definition.pin_request is None:
        return account[definition.pin_field]
    if definition.pin_request == TOKEN_ANSWER:
        body: Any = rest.token_answer
    else:
        body, _ = rest.first(definition.requests[definition.pin_request])
    value = read_field(body, definition.pin_field)
    if isinstance(value, bool) or not isinstance(value, str | int) or value == "":
        return None
    text = str(value)
    # The database holds neither, and a cleaned identifier could name another account.
    whole = "\x00" not in text and text.encode(errors="ignore").decode() == text
    return text if whole else None


def _asked(definition: Definition) -> bool:
    """Whether verifying already read something from the API itself."""
    return definition.pin_request is not None or definition.read_only.request not in (
        None,
        TOKEN_ANSWER,
    )


def verify(definition: Definition, rest: Rest, account: Mapping[str, str]) -> dict[str, Any]:
    """The report the worker records. Anything the vendor does not say is not an `ok`."""
    rule = definition.read_only
    held: list[str] = []
    value: object = None
    try:
        if rule.request == TOKEN_ANSWER:
            value = read_field(rest.token_answer, rule.field)
        elif rule.request is not None:
            body, headers = rest.first(definition.requests[rule.request])
            value = headers.get(rule.header) if rule.header else read_field(body, rule.field)
        tenant = _tenant(definition, rest, account)
    except RestDeniedError:
        return report("incomplete", missing=["account_not_readable"])
    result = check_read_only(definition, value)
    if rule.proof != "key_type":
        try:
            held = granted(rule, value)
        except UnansweredError:
            held = []
    if tenant is None and result.verdict == "ok":
        return report("incomplete", missing=["account_not_readable"])
    if result.verdict == "ok" and not _asked(definition):
        # Nothing has used the credential on the account that was typed: one answer from it.
        try:
            rest.first(next(r for r in definition.requests.values() if r.for_each is None))
        except RestDeniedError:
            return report("incomplete", missing=["account_not_readable"])
    return report(
        str(result.verdict),
        tenant_id=tenant,
        granted={rule.proof: sorted(held)[:200]},
        missing=list(result.missing),
        extra=list(result.extra),
        limits=limits(definition),
    )


class _Rows:
    """Each request once per run, however many checks read it."""

    def __init__(self, definition: Definition, rest: Rest) -> None:
        self._definition, self._rest = definition, rest
        self._kept: dict[str, list[Any] | None] = {}

    def of(self, name: str) -> list[Any] | None:
        """The rows, or None when the vendor denies them."""
        if name not in self._kept:
            try:
                self._kept[name] = self._read(name)
            except RestDeniedError:
                self._kept[name] = None
        return self._kept[name]

    def _read(self, name: str) -> list[Any] | None:
        request = self._definition.requests[name]
        if request.for_each is None:
            return self._rest.one(request) if request.single else self._rest.rows(request)
        parents = self.of(request.for_each)
        if parents is None:
            return None
        return [
            {**row, PARENT: parent} if isinstance(row, dict) else row
            for parent in parents
            for row in self._rest.rows(request, parent)
        ]


def _finding(check: Check, seen: Observation, service: str, tenant: str) -> dict[str, Any]:
    """The part of an OCSF Detection Finding that Grulla reads (atesta_core.ocsf)."""
    return {
        "metadata": {"event_code": check.id},
        "status_code": seen.status.upper(),
        "status": "New",
        "severity": seen.severity.capitalize(),
        "status_detail": check.title,
        "cloud": {"account": {"uid": tenant}},
        "resources": [
            {
                "uid": seen.resource_id,
                "name": seen.resource_name,
                "type": seen.resource_type,
                "region": "global",
                "group": {"name": service},
            }
        ],
    }


def findings(
    definition: Definition, rest: Rest, tenant: str, now: datetime
) -> tuple[bytes, list[str]]:
    """The findings, and the checks that read their whole list and had nothing to look at."""
    rows, found, empty = _Rows(definition, rest), [], []
    for check in definition.checks:
        read: Sequence[object] | None = rows.of(check.request)
        if read is None:
            continue
        try:
            observations = evaluate(check, read, tenant, now)
        except UnansweredError:
            continue  # not evaluated, never a pass
        # Only an empty list: rows that a check leaves out may be what the key cannot see.
        if not read and not observations:
            empty.append(check.id)
        found += [_finding(check, seen, definition.key, tenant) for seen in observations]
    return json.dumps(found, separators=(",", ":")).encode(), empty
