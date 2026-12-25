"""What a connector definition may never say, and what a check may never conclude."""

import copy
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from atesta_core.connectors.definition import (
    LABEL_PATTERN,
    Condition,
    DefinitionError,
    Field,
    check_credential,
    check_values,
    load_definition,
)
from atesta_core.connectors.evaluate import (
    UnansweredError,
    check_read_only,
    evaluate,
    granted,
    holds,
    read_field,
)
from atesta_core.connectors.readonly import Verdict

NOW = datetime(2026, 12, 25, tzinfo=UTC)
GOOD: dict[str, Any] = {
    "key": "acme",
    "name": "Acme",
    "category": "code",
    "version": "acme-v1",
    "sources": ["https://acme.example/docs"],
    "setup": ["Create a token."],
    "base_url": "https://{org}.acme.example/api",
    "account": [
        {"id": "org", "label": "Org", "pattern": LABEL_PATTERN},
        {"id": "zone", "label": "Z", "choices": ["eu.acme.example", "x"]},
    ],
    "credential": [{"id": "token", "label": "Token"}],
    "auth": {"kind": "header", "headers": {"Authorization": "Bearer {token}"}},
    "read_only": {
        "proof": "scopes",
        "request": "me",
        "field": "scopes",
        "required": ["users:read"],
        "allowed": ["teams:read"],
    },
    "pin": {"request": "me", "field": "id"},
    "requests": {
        "me": {"path": "/me", "single": True},
        "users": {"path": "/users"},
        "keys": {"path": "/users/{item.id}/keys", "for_each": "users"},
    },
    "checks": [
        {
            "id": "acme_users_mfa",
            "title": "t",
            "severity": "high",
            "control": "ctl.app_mfa",
            "request": "users",
            "mode": "each",
            "where": [{"field": "active", "is": True}],
            "passes": [{"field": "mfa", "is": True}],
            "resource": {"type": "User", "id": "id", "name": "email"},
        }
    ],
}


def changed(path: str, value: Any) -> dict[str, Any]:
    data = copy.deepcopy(GOOD)
    *parents, last = path.split(".")
    node: Any = data
    for part in parents:
        node = node[int(part)] if part.isdigit() else node[part]
    node[int(last) if last.isdigit() else last] = value
    return data


def test_the_definition_loads() -> None:
    assert load_definition(GOOD).check_ids == ["acme_users_mfa"]


@pytest.mark.parametrize(
    ("path", "value"),
    [
        # A host the customer could move, or a credential outside a header.
        ("base_url", "http://api.acme.example"),
        ("base_url", "https://{org}"),
        ("base_url", "https://{org}.example"),
        ("base_url", "https://api.{org}.acme.example"),
        ("base_url", "https://{org}.{zone}"),  # one of the choices is a bare label
        ("base_url", "https://{token}.acme.example"),
        ("base_url", "https://user@acme.example"),
        ("base_url", "https://acme.example/{org}"),
        ("account.0.pattern", ".*"),
        ("requests.users", {"path": "/users/{token}"}),
        ("requests.users", {"path": "/users", "query": {"key": "{token}"}}),
        ("requests.users", {"path": "//evil.example/users"}),
        ("requests.users", {"path": "/../users"}),
        # Nowhere to ask for anything but a read.
        ("requests.users", {"path": "/users", "method": "POST"}),
        ("read_only.required", ["users:write"]),
        ("read_only.allowed", ["admin"]),
        ("read_only.allowed", ["*"]),
        ("read_only", {}),
        ("read_only", {"proof": "trust"}),
        # Checks that could pass without looking.
        ("checks.0.passes", []),
        ("checks.0.request", "me"),
        ("checks.0.id", "other_users_mfa"),
        ("checks.0.passes", [{"field": "mfa", "is": True, "in": [1]}]),
        ("checks.0.resource", {"type": "User"}),
        ("requests.keys", {"path": "/keys/{item.id}"}),
        ("requests.keys", {"path": "/keys/{item.id}", "for_each": "me"}),
        ("pin", {"request": "nobody", "field": "id"}),
        ("pin", {}),
        ("version", "v1"),
        ("extra", 1),
    ],
)
def test_what_a_definition_may_not_say(path: str, value: Any) -> None:
    with pytest.raises(DefinitionError):
        load_definition(changed(path, value))


def test_a_vendors_reading_scope_with_a_writing_name_is_excused_one_by_one() -> None:
    data = changed("read_only.required", ["user:read:admin"])
    with pytest.raises(DefinitionError):
        load_definition(data)
    data["read_only"]["reads_despite_its_name"] = ["user:read:admin"]
    assert load_definition(data).read_only.required == ("user:read:admin",)


@pytest.mark.parametrize(
    ("answer", "verdict"),
    [
        (["users:read"], Verdict.OK),
        (["users:read", "teams:read"], Verdict.OK),
        (["users:read", "users:write"], Verdict.OVER_PRIVILEGED),
        (["teams:read"], Verdict.INCOMPLETE),
        ([], Verdict.INCOMPLETE),
        (None, Verdict.INCOMPLETE),
        ({"users": "read"}, Verdict.INCOMPLETE),
    ],
)
def test_the_verdict_on_a_credential_fails_closed(answer: object, verdict: Verdict) -> None:
    assert check_read_only(load_definition(GOOD), answer).verdict is verdict


def test_a_role_is_one_of_the_accepted_ones() -> None:
    data = changed("read_only", {**GOOD["read_only"], "proof": "role", "required": ["viewer"]})
    of = load_definition(data)
    assert check_read_only(of, "viewer").verdict is Verdict.OK
    assert check_read_only(of, "owner").verdict is Verdict.OVER_PRIVILEGED
    assert check_read_only(of, None).verdict is Verdict.INCOMPLETE


def users(*rows: dict[str, Any], **check: Any) -> list[tuple[str, str]]:
    data = copy.deepcopy(GOOD)
    data["checks"][0].update(check)
    data["checks"][0] = {k: v for k, v in data["checks"][0].items() if v is not None}
    one = load_definition(data).checks[0]
    return [(o.resource_id, o.status) for o in evaluate(one, rows, "acct", NOW)]


def test_each_row_chosen_passes_or_fails_and_the_others_are_left_out() -> None:
    rows = [
        {"id": 1, "active": True, "mfa": True},
        {"id": 2, "active": True, "mfa": False},
        {"id": 3, "active": False, "mfa": False},
    ]
    assert users(*rows) == [("1", "pass"), ("2", "fail")]
    assert users() == []  # nobody to look at: not evaluated, not a pass


def test_one_of_several_values_in_a_list() -> None:
    open_to_all = Condition("allow", "contains_any", ["0.0.0.0/0", "::/0"])
    assert holds(open_to_all, {"allow": ["10.0.0.0/8", "::/0"]}, NOW)
    assert not holds(open_to_all, {"allow": ["10.0.0.0/8"]}, NOW)
    with pytest.raises(UnansweredError):
        holds(open_to_all, {"allow": "::/0"}, NOW)


@pytest.mark.parametrize("more", [{}, {"revoked": []}, {"field": "a b"}, {"other": 1}])
def test_a_refusal_inside_a_200_says_everything_or_does_not_load(more: dict[str, Any]) -> None:
    whole = {"field": "ok", "error": "error", "revoked": ["gone"], "transient": ["busy"]}
    loaded = load_definition({**GOOD, "refusal": whole}).refusal
    assert loaded is not None and loaded.revoked == ("gone",)
    with pytest.raises(DefinitionError):
        load_definition({**GOOD, "refusal": {**whole, **more} if more else {"field": "ok"}})


@pytest.mark.parametrize("value", [None, 1, "true"])
def test_an_absent_or_different_value_is_not_an_answer(value: object) -> None:
    with pytest.raises(UnansweredError):
        users({"id": 1, "active": True, "mfa": value})


def test_none_and_count_speak_about_the_whole_account() -> None:
    row = {"id": 1, "active": True}
    assert users(row, mode="none", passes=None) == [("1", "fail")]
    assert users(mode="none", passes=None) == [("acct", "pass")]
    count = {"mode": "count", "passes": None, "minimum": 1, "maximum": 2}
    assert users(row, **count) == [("acct", "pass")]
    assert users(**count) == [("acct", "fail")]
    assert users(row, row, row, **count) == [("acct", "fail")]


@pytest.mark.parametrize(
    ("value", "recent"),
    [
        ("2026-12-20T00:00:00Z", True),
        ("2026-01-01", False),
        (1766966400, False),
        (1797638400000, True),
        ("1797638400000", True),
    ],
)
def test_dates_in_the_forms_vendors_use(value: object, recent: bool) -> None:
    data = changed("checks.0.passes", [{"field": "seen", "newer_than_days": 90}])
    condition = load_definition(data).checks[0].passes[0]
    assert holds(condition, {"seen": value}, NOW) is recent


def test_never_seen_means_what_the_definition_says_or_nothing() -> None:
    data = changed("checks.0.passes", [{"field": "seen", "newer_than_days": 90}])
    with pytest.raises(UnansweredError):
        holds(load_definition(data).checks[0].passes[0], {"seen": None}, NOW)
    data["checks"][0]["passes"][0]["default"] = False
    assert holds(load_definition(data).checks[0].passes[0], {"seen": None}, NOW) is False


def test_the_fields_a_person_fills_are_checked_without_repeating_them() -> None:
    fields = load_definition(GOOD).account
    assert check_values(fields, {"org": "acme", "zone": "x"}) == []
    assert check_values(fields, {"org": "acme.evil", "zone": "y", "more": "1"}) == [
        "more",
        "org",
        "zone",
    ]
    assert check_values(fields, {}) == ["org", "zone"]


CLOUD: dict[str, Any] = {
    **{name: GOOD[name] for name in ("key", "name", "category", "version", "sources")},
    **{name: GOOD[name] for name in ("setup", "account")},
    "credential": [{"id": "pem", "label": "Key", "multiline": True}],
    "scan": {
        "provider": "aws",
        "environment": {"CLOUD_KEY": "{pem}"},
        "arguments": ["--organization", "{org}"],
        "hosts": ["api.acme.com", "*.vault.acme.com"],
        "required": ["ReadOnly"],
        "limits": ["resource_policies_not_readable"],
    },
    "reads": [
        {
            "control": "ctl.app_mfa",
            "title": "Second factor",
            "checks": ["root_mfa", "user_mfa"],
        }
    ],
}


def test_a_cloud_says_which_checks_of_the_engine_run_and_what_a_person_is_told() -> None:
    cloud = load_definition(CLOUD)
    assert cloud.check_ids == ["acme_root_mfa", "acme_user_mfa"]
    assert [cloud.engine_id(check) for check in cloud.check_ids] == ["root_mfa", "user_mfa"]
    assert [read.title for read in cloud.reads] == ["Second factor"]
    assert cloud.scan_limits == ("resource_policies_not_readable",)
    assert load_definition(GOOD).scan_limits == ()


@pytest.mark.parametrize(
    ("part", "value"),
    [
        ("provider", "gcp"),
        ("arguments", ["--key", "{pem}"]),  # a secret on a command line
        ("environment", {"CLOUD_KEY": "{org}"}),  # the credential would be left out
        ("environment", {"lower": "{pem}"}),
        ("environment", {}),
        ("limits", ["anything"]),
        ("hosts", []),
        ("hosts", ["*.com"]),  # the vendor's own domain, never anybody's
        ("hosts", ["*"]),
        ("hosts", ["https://api.acme.com"]),
        ("hosts", ["api.acme.com:8443"]),
        ("hosts", ["ec2-*.acme.com"]),
        ("required", []),
    ],
)
def test_what_a_cloud_may_not_say(part: str, value: Any) -> None:
    with pytest.raises(DefinitionError):
        load_definition({**CLOUD, "scan": {**CLOUD["scan"], part: value}})


ZONES = [
    GOOD["account"][0],
    {**GOOD["account"][1], "choices": ["eu.acme.example", "us.acme.example"]},
]


def test_the_hosts_of_a_run_are_every_one_it_may_reach_and_no_other() -> None:
    """The egress allowlist is built from this (issue 743)."""
    assert load_definition(CLOUD).hosts == ("api.acme.com", "*.vault.acme.com")
    assert load_definition(GOOD).hosts == ("*.acme.example",)
    chosen = load_definition({**GOOD, "base_url": "https://{org}.{zone}"} | {"account": ZONES})
    assert chosen.hosts == ("*.eu.acme.example", "*.us.acme.example")


def test_only_a_multiline_field_takes_line_breaks_and_never_a_control_character() -> None:
    (pem,) = load_definition(CLOUD).credential
    assert check_values([pem], {"pem": "a\nb\r\nc\n"}) == []
    assert check_values([pem], {"pem": "a\x00b"}) == ["pem"]
    (org, *_) = load_definition(GOOD).account
    assert check_values([org], {"org": "ac\nme"}) == ["org"]


@pytest.mark.parametrize(
    "said", ["user:read,org:read", "user:read org:read", "user:read, org:read"]
)
def test_scopes_come_apart_at_spaces_and_commas(said: str) -> None:
    rule = replace(load_definition(GOOD).read_only, separator=",")
    assert granted(rule, said) == ["user:read", "org:read"]


def test_every_item_of_a_list_is_read_and_one_that_says_nothing_is_not_skipped() -> None:
    roles = {"roles": [{"name": "read"}, {"name": "admin"}, {}]}
    assert read_field(roles, "roles.*.name") == ["read", "admin", None]
    assert read_field({"roles": "admin"}, "roles.*.name") is None


@pytest.mark.parametrize(
    "more", [{"token_host": "{org}.acme.example"}, {"grant": []}, {"basic": "yes"}]
)
def test_what_a_token_exchange_may_not_say(more: dict[str, Any]) -> None:
    auth = {
        "kind": "client_credentials",
        "token_path": "/token",
        "client_id": "{token}",
        "client_secret": "{token}",
    }
    load_definition(changed("auth", auth))
    with pytest.raises(DefinitionError):
        load_definition(changed("auth", {**auth, **more}))


SESSION = {
    "kind": "session",
    "token_host": "api.acme.example",
    "token_path": "/sign-in",
    "username": "me",
    "password": "{token}",
    "token_field": "session",
    "url_field": "url",
}


@pytest.mark.parametrize(
    "more",
    [
        {"token_host": "{zone}"},
        {"token_path": "/sign-in?key={token}"},
        {"token_field": "a.b"},  # it could then be asked for inside a query
        {"url_field": ""},
        {"password": "{other}"},
    ],
)
def test_what_a_session_may_not_say(more: dict[str, Any]) -> None:
    load_definition({**GOOD, "auth": SESSION})
    with pytest.raises(DefinitionError):
        load_definition({**GOOD, "auth": {**SESSION, **more}})


@pytest.mark.parametrize(
    "query", [{"a": "{token.account}"}, {"a": []}, {"a": [1]}, {"a": "{token}"}]
)
def test_a_query_takes_from_the_sign_in_only_where_there_is_one(query: dict[str, Any]) -> None:
    with pytest.raises(DefinitionError):
        load_definition(changed("requests.users.query", query))
    with pytest.raises(DefinitionError):
        load_definition({**changed("requests.users.query", {"a": "{token}"}), "auth": SESSION})


def test_the_privileges_of_every_place_count() -> None:
    rule = load_definition(GOOD).read_only
    held = read_field({"by": {"1": ["users:read"], "2": ["teams:read", "x"]}}, "by.*")
    assert granted(rule, held) == ["users:read", "teams:read", "x"]
    with pytest.raises(UnansweredError):
        granted(rule, [["users:read"], [None]])


def test_a_key_travels_in_a_header_so_it_is_ascii_and_an_account_may_not_be() -> None:
    """An en dash is what a document makes of the hyphen in a pasted key."""
    of = load_definition(GOOD)
    assert check_credential(of, {"token": "ab-c"}) == []
    assert check_credential(of, {"token": "ab\u2013c"}) == ["token"]
    name = Field("project", "Project")
    assert check_values([name], {"project": "Producci\u00f3n"}) == []


def test_a_name_the_database_cannot_hold_is_cleaned() -> None:
    row = {"id": "a\ud800b\x00c", "active": True, "mfa": True}
    assert users(row) == [("a?bc", "pass")]
