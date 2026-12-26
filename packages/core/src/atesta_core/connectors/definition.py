"""Connector definitions: what Grulla reads from a product, as data (connector-definitions spec).

A definition names the product's API, the read-only credential the customer creates, the GET
requests Grulla makes and the checks over their answers. It is written by hand from the vendor's
own documentation and validated here, before anything runs. The rules that keep it safe are
structural, so no definition can break them:

- requests are GET: a definition has nowhere to say otherwise (rule 1);
- the host is fixed, or one label or one choice of a closed list under a fixed domain, so a value
  typed by a customer never sends a credential to another host;
- credentials go only in headers, never in an address;
- every definition says how the credential is known to be read-only.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlsplit

_KEY = re.compile(r"[a-z][a-z0-9]{1,31}")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_FIELD = re.compile(r"[A-Za-z0-9_@$-]+(\.[A-Za-z0-9_@$-]+)*")
_PATH = re.compile(r"[A-Za-z0-9_@$*-]+(\.[A-Za-z0-9_@$*-]+)*")  # `*`: every item of a list
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
_CONTROL = re.compile(r"ctl\.[a-z][a-z0-9_]{0,59}")
_HEADER = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,63}")
LABEL_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_PART = r"[a-z0-9-]+(?:\.[a-z0-9-]+)*"
# A host the engine reaches; `*` is exactly one label, and the last two are the vendor's own.
_HOST_FAMILY = re.compile(r"(?:(?:\*|[a-z0-9-]+)\.)*[a-z0-9-]+\.[a-z0-9-]+")
SEVERITIES = ("low", "medium", "high", "critical")
CATEGORIES = (
    *("cloud", "code", "communication", "crm", "data", "devices", "finance", "hr", "identity"),
    *("monitoring", "network", "productivity", "security", "support"),
)
OPERATORS = (
    *("is", "in", "not_in", "contains", "contains_any", "present", "at_least", "at_most"),
    *("older_than_days", "newer_than_days"),
)
AUTH_KINDS = ("header", "basic", "digest", "client_credentials", "session")
# `named`: a cursor that keeps its name while it advances. `after`: the last row's own id.
# `whole`: the vendor does not say how to ask for more, so a full page is not read as the list.
PAGINATION = ("none", "link", "cursor", "page", "offset", "named", "after", "whole")
MODES = ("each", "none", "one", "count")
TOKEN_ANSWER = "token"  # noqa: S105 - the name of an answer, not a secret
PROOFS = ("scopes", "role", "key_type")
# What Prowler reads for a definition with `scan`.
CLOUDS = ("aws", "azure", "gcp", "github", "okta")
# Where the engine exchanges the key for one that lasts an hour, the only one Prowler receives.
EXCHANGED = {"gcp": "access_token"}
CLOUD_LIMITS = (
    *("resource_policies_not_readable", "directory_roles_not_readable"),
    *("resource_roles_not_readable", "vault_policies_not_readable"),
)


class DefinitionError(ValueError):
    """The definition is not one Grulla runs."""


@dataclass(frozen=True, slots=True)
class Field:
    """Something the customer types: an account detail, or part of the credential."""

    id: str
    label: str
    pattern: str | None = None
    choices: tuple[str, ...] = ()
    multiline: bool = False  # a private key: line breaks are part of it


@dataclass(frozen=True, slots=True)
class Auth:
    kind: str
    headers: tuple[tuple[str, str], ...] = ()  # name and template, such as "Bearer {token}"
    username: str = ""  # basic and digest: templates
    password: str = ""
    token_path: str = ""  # client_credentials: the one POST, to the vendor's token endpoint
    client_id: str = ""
    client_secret: str = ""
    audience: str = ""
    token_host: str = ""  # when the vendor signs in at another of its hosts
    grant: tuple[tuple[str, str], ...] = ()  # fields of the exchange, in place of the usual one
    basic: bool = False  # the client's id and secret go in the Authorization header
    # session: a GET with Basic answers a token and the address to use, one label away.
    token_field: str = ""
    url_field: str = ""


@dataclass(frozen=True, slots=True)
class Pagination:
    kind: str = "none"
    parameter: str = ""  # the query parameter that asks for the next page
    field: str = ""  # cursor: where the answer names the next one
    size_parameter: str = ""
    size: int = 0
    first: int = 1  # the number of the first page


@dataclass(frozen=True, slots=True)
class Request:
    id: str
    path: str
    query: tuple[tuple[str, str], ...]  # a name may repeat
    items: str  # where the rows are in the answer; "" when the answer itself is the list
    single: bool  # one object, not a list
    pagination: Pagination
    for_each: str | None  # another request whose rows fill {item.<field>} in the path


@dataclass(frozen=True, slots=True)
class Refusal:
    """How a vendor that answers 200 to everything says no: `field` is anything but true."""

    field: str
    error: str  # where the answer names the reason
    revoked: tuple[str, ...]  # reasons that mean the credential is no longer good
    transient: tuple[str, ...]  # reasons that pass


@dataclass(frozen=True, slots=True)
class Condition:
    field: str
    operator: str
    value: Any
    default: Any = None  # what an absent field means, only where the vendor documents it
    has_default: bool = False


@dataclass(frozen=True, slots=True)
class Check:
    id: str
    title: str
    severity: str
    control: str  # the common control its results count for (ADR-011)
    request: str
    mode: str
    where: tuple[Condition, ...]
    passes: tuple[Condition, ...]
    minimum: int
    maximum: int | None
    resource_type: str
    resource_id: str
    resource_name: str


@dataclass(frozen=True, slots=True)
class Accounts:
    """Which list holds the accounts, and where each of their fields is (account-reading spec)."""

    request: str
    id: str
    name: tuple[str, ...]  # read one after another: some vendors split it in two
    email: str
    roles: tuple[str, ...]  # each a text or a list of texts
    flags: tuple[tuple[str, Condition], ...]  # a role the vendor says with a condition
    opened: str
    where: tuple[Condition, ...]  # rows that are not accounts are left out
    enabled: tuple[Condition, ...]  # none: the vendor does not say which are active


@dataclass(frozen=True, slots=True)
class ReadOnly:
    """How the credential is known to read and never write (rule 1).

    - `scopes`: the vendor says which scopes it holds. Anything outside `allowed` refuses it.
      With client credentials, `request: token` reads them from the token endpoint's answer.
    - `role`: the vendor says which role it has. Any other refuses it.
    - `key_type`: the vendor offers a read-only kind and no way to ask which kind this one is.
      Grulla says so on the screen and in every verification.

    A product whose credential could write whatever the customer does has no definition.
    """

    proof: str
    request: str | None
    field: str
    header: str
    separator: str
    required: tuple[str, ...]
    allowed: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CloudScan:
    """A product Prowler reads: its own calls are the pinned engine's, not this file's.

    `atesta_scanner` holds one verifier per provider, which compares what the credential holds with
    `read_only` before Prowler starts. The checks are the ones listed here and no other.
    """

    provider: str
    environment: tuple[tuple[str, str], ...]  # variable and template: how the credential travels
    arguments: tuple[str, ...]  # templates over the account; a secret is never an argument
    hosts: tuple[str, ...]  # where the engine's checks connect; `*` stands for one label
    limits: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Definition:
    key: str
    name: str
    category: str
    version: str
    sources: tuple[str, ...]
    openapi: tuple[str, ...]  # the vendor's own machine-readable descriptions, to check against
    setup: tuple[str, ...]
    base_url: str
    headers: tuple[tuple[str, str], ...]
    account: tuple[Field, ...]
    credential: tuple[Field, ...]
    auth: Auth
    read_only: ReadOnly
    pin_request: str | None  # which account the credential belongs to, as the vendor says it
    pin_field: str  # a field of that answer, or without a request the account field typed
    requests: Mapping[str, Request]
    checks: tuple[Check, ...]
    scan: CloudScan | None = None
    refusal: Refusal | None = None
    accounts: Accounts | None = None  # None: the vendor lists no account, or its scan cannot
    tested: date | None = None  # when it was run against a real account; None: never

    @property
    def check_ids(self) -> list[str]:
        return sorted(check.id for check in self.checks)

    @property
    def reads(self) -> list[Check]:
        """What a person is told Grulla reads: one entry per sentence, however many checks."""
        return list({check.title: check for check in reversed(self.checks)}.values())[::-1]

    @property
    def scan_limits(self) -> tuple[str, ...]:
        return () if self.scan is None else self.scan.limits

    @property
    def hosts(self) -> tuple[str, ...]:
        """Every host a run connects to, for the egress allowlist. `*` is one label: what the
        customer types, or a region or resource name the engine finds."""
        if self.scan is not None:
            return self.scan.hosts
        found = [urlsplit(self.base_url).netloc]
        for field in self.account:
            values = field.choices or ("*",)
            found = [host.replace("{" + field.id + "}", v) for host in found for v in values]
        if self.auth.url_field:
            found = ["*." + found[0].partition(".")[2]]
        return tuple(sorted({*found, self.auth.token_host} - {""}))

    def engine_id(self, check_id: str) -> str:
        """The scan engine's own id of a check of this definition."""
        return check_id.removeprefix(f"{self.key}_")


def _take(
    data: object, where: str, required: Sequence[str], optional: Sequence[str] = ()
) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise DefinitionError(f"{where} is not an object")
    missing = [k for k in required if k not in data]
    unknown = sorted(str(k) for k in data.keys() - set(required) - set(optional))
    if missing or unknown:
        raise DefinitionError(f"{where}: missing {missing}, unknown {unknown}")
    return data


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DefinitionError(f"{where} is not text")
    return value


def _texts(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise DefinitionError(f"{where} is not a list with entries")
    return tuple(_text(item, where) for item in value)


def _match(pattern: re.Pattern[str], value: object, where: str) -> str:
    text = _text(value, where)
    if not pattern.fullmatch(text):
        raise DefinitionError(f"{where} is malformed")
    return text


def _one_of(value: object, choices: Sequence[str], where: str) -> str:
    if value not in choices:
        raise DefinitionError(f"{where} is not one of {', '.join(choices)}")
    return str(value)


def _fields(data: object, where: str) -> tuple[Field, ...]:
    if not isinstance(data, list):
        raise DefinitionError(f"{where} is not a list")
    fields = []
    for item in data:
        row = _take(item, where, ("id", "label"), ("pattern", "choices", "multiline"))
        name = _match(_NAME, row["id"], f"{where} id")
        pattern = row.get("pattern")
        if pattern is not None:
            try:
                re.compile(_text(pattern, f"{where}.{name} pattern"))
            except re.error:
                raise DefinitionError(f"{where}.{name} pattern does not compile") from None
        choices = _texts(row["choices"], f"{where}.{name}") if "choices" in row else ()
        fields.append(
            Field(
                name,
                _text(row["label"], f"{where}.{name} label"),
                pattern,
                choices,
                row.get("multiline") is True,
            )
        )
    return tuple(fields)


def placeholders(template: str) -> list[str]:
    return _PLACEHOLDER.findall(template)


def _only(template: str, names: set[str], where: str) -> str:
    if set(placeholders(template)) - names or "{" in _PLACEHOLDER.sub("", template):
        raise DefinitionError(f"{where} names something that is not one of its fields")
    return template


def _labels(host: str) -> int:
    return host.count(".") + 1


def _base_url(value: object, account: Sequence[Field]) -> str:
    """https, a host nobody can move elsewhere, and nothing after it but a fixed path.

    The host may start with one free label, and any other field in it is a closed list. So what is
    typed only chooses among the vendor's own addresses.
    """
    url = _text(value, "base_url")
    parts = urlsplit(url)
    host = parts.netloc
    if parts.scheme != "https" or parts.query or parts.fragment or url.endswith("/"):
        raise DefinitionError("base_url is not a plain https address")
    if "{" in parts.path or "@" in host or ":" in host:
        raise DefinitionError("base_url takes no field outside its host, no user and no port")
    fields = {field.id: field for field in account}
    names = placeholders(host)
    if len(set(names)) != len(names) or set(names) - fields.keys():
        raise DefinitionError("base_url names something that is not an account field")
    sample = host
    for index, name in enumerate(names):
        field = fields[name]
        if field.choices:
            if not all(re.fullmatch(_HOST_PART, choice) for choice in field.choices):
                raise DefinitionError("a host choice is not a host")
            sample = sample.replace("{" + name + "}", min(field.choices, key=_labels))
        elif index == 0 and host.startswith("{" + name + "}."):
            if field.pattern != LABEL_PATTERN:
                raise DefinitionError("the host field must take one host label only")
        else:
            raise DefinitionError("a free host field must be the first label")
    # Whatever is chosen, two labels are the vendor's own: nobody types a domain.
    fixed = sample.split("}.", 1)[-1]
    if not re.fullmatch(_HOST_PART, fixed) or _labels(fixed) < 2:
        raise DefinitionError("base_url must stay under the vendor's domain")
    return url


def _headers(data: object, where: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(data, dict):
        raise DefinitionError(f"{where} is not an object")
    return tuple(
        sorted((_match(_HEADER, k, where), _text(v, f"{where} value")) for k, v in data.items())
    )


def _token_host(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(_HOST_PART, value):
        raise DefinitionError("auth token_host is a fixed host")
    return value


def _token_path(value: object) -> str:
    path = _text(value, "auth token_path")
    if not path.startswith("/") or "{" in path or "?" in path or "//" in path:
        raise DefinitionError("auth token_path is a fixed path")
    return path


def _auth(data: object, names: set[str]) -> Auth:
    if not isinstance(data, dict):
        raise DefinitionError("auth is not an object")
    kind = _one_of(data.get("kind"), AUTH_KINDS, "auth kind")
    if kind == "header":
        row = _take(data, "auth", ("kind", "headers"))
        auth = Auth(kind, headers=_headers(row["headers"], "auth headers"))
        if not auth.headers:
            raise DefinitionError("auth headers is empty")
        templates = [value for _, value in auth.headers]
    elif kind in ("basic", "digest"):
        row = _take(data, "auth", ("kind", "username", "password"))
        password = row["password"]
        if not isinstance(password, str):  # some vendors take the key as the user, no password
            raise DefinitionError("auth password is not text")
        auth = Auth(kind, username=_text(row["username"], "auth username"), password=password)
        templates = [auth.username, auth.password]
    elif kind == "session":
        row = _take(
            data,
            "auth",
            (
                *("kind", "token_host", "token_path", "username", "password"),
                *("token_field", "url_field"),
            ),
        )
        auth = Auth(
            kind,
            username=_text(row["username"], "auth username"),
            password=_text(row["password"], "auth password"),
            token_host=_token_host(row["token_host"]),
            token_path=_token_path(row["token_path"]),
            token_field=_match(re.compile(r"[A-Za-z_]+"), row["token_field"], "auth token_field"),
            url_field=_match(_FIELD, row["url_field"], "auth url_field"),
        )
        templates = [auth.username, auth.password]
    else:
        row = _take(
            data,
            "auth",
            ("kind", "token_path", "client_id", "client_secret"),
            ("audience", "token_host", "grant", "basic"),
        )
        host = _token_host(row["token_host"]) if "token_host" in row else ""
        grant = row.get("grant", {})
        if not isinstance(grant, dict) or not isinstance(row.get("basic", False), bool):
            raise DefinitionError("auth grant is an object and basic is true or false")
        auth = Auth(
            kind,
            token_path=_token_path(row["token_path"]),
            client_id=_text(row["client_id"], "auth client_id"),
            client_secret=_text(row["client_secret"], "auth client_secret"),
            audience=row.get("audience", ""),
            token_host=host,
            grant=tuple((str(k), _text(v, "auth grant")) for k, v in grant.items()),
            basic=row.get("basic", False),
        )
        templates = [auth.client_id, auth.client_secret, auth.audience]
        templates += [value for _, value in auth.grant]
    for template in templates:
        _only(template, names, "auth")
    return auth


def _pagination(data: object, where: str) -> Pagination:
    row = _take(data, where, ("kind",), ("parameter", "field", "size_parameter", "size", "first"))
    kind = _one_of(row["kind"], PAGINATION, where)
    page = Pagination(
        kind,
        row.get("parameter", ""),
        row.get("field", ""),
        row.get("size_parameter", ""),
        row.get("size", 0),
        row.get("first", 1),
    )
    if kind in ("cursor", "page", "offset", "named", "after") and not page.parameter:
        raise DefinitionError(f"{where} names no parameter")
    if kind in ("cursor", "named", "after") and not page.field:
        raise DefinitionError(f"{where} names no field for the next page")
    if kind in ("page", "offset", "named", "after", "whole") and (
        not page.size_parameter or page.size < 1
    ):
        raise DefinitionError(f"{where} needs a page size: a short page is how the list ends")
    return page


def _query(data: object, names: set[str], session: bool, where: str) -> tuple[tuple[str, str], ...]:
    """The query as pairs. `{token.<field>}` is something the sign-in answered, never the token."""
    if not isinstance(data, dict):
        raise DefinitionError(f"{where} query is not an object")
    pairs = []
    for name, value in data.items():
        texts = value if isinstance(value, list) and value else [value]
        if not isinstance(name, str) or not all(isinstance(text, str) for text in texts):
            raise DefinitionError(f"{where} query is not text")
        for text in texts:
            answered = {
                field
                for field in placeholders(text)
                if session and _FIELD.fullmatch(field) and field.startswith(f"{TOKEN_ANSWER}.")
            }
            pairs.append((name, _only(text, names | answered, f"{where} query")))
    return tuple(sorted(pairs))


def _requests(
    data: object, account: set[str], secrets: set[str], session: bool = False
) -> dict[str, Request]:
    if not isinstance(data, dict) or not data:
        raise DefinitionError("requests is not an object with entries")
    found: dict[str, Request] = {}
    for key, value in data.items():
        where = f"request {key}"
        _match(_NAME, key, where)
        if key == TOKEN_ANSWER:
            raise DefinitionError("a request cannot be named token")
        row = _take(value, where, ("path",), ("query", "items", "single", "pagination", "for_each"))
        path = _text(row["path"], f"{where} path")
        parent = row.get("for_each")
        if parent is not None and (parent not in found or found[parent].single):
            raise DefinitionError(f"{where} repeats over a list defined before it")
        if parent is not None and found[parent].for_each is not None:
            raise DefinitionError(f"{where} repeats over a request that already repeats")
        if not path.startswith("/") or "//" in path or "?" in path or "#" in path or ".." in path:
            raise DefinitionError(f"{where} path is not a plain path")
        for name in placeholders(path):
            item = name.removeprefix("item.")
            if name in secrets or not (
                name in account or (parent is not None and item != name and _FIELD.fullmatch(item))
            ):
                raise DefinitionError(f"{where} path names an unknown field")
        query = _query(row.get("query", {}), account, session, where)
        single = row.get("single", False)
        if not isinstance(single, bool) or (single and ("items" in row or "pagination" in row)):
            raise DefinitionError(f"{where} is one object or a list, not both")
        found[key] = Request(
            key,
            path,
            query,
            row.get("items", ""),
            single,
            _pagination(row.get("pagination", {"kind": "none"}), f"{where} pagination"),
            parent,
        )
    return found


def _condition(data: object, where: str) -> Condition:
    if not isinstance(data, dict):
        raise DefinitionError(f"{where} is not an object")
    operators = [k for k in data if k in OPERATORS]
    if len(operators) != 1:
        raise DefinitionError(f"{where} needs one operator")
    operator = operators[0]
    row = _take(data, where, ("field", operator), ("default",))
    field = _match(_FIELD, row["field"], f"{where} field")
    value = row[operator]
    if operator in ("in", "not_in", "contains_any") and not (isinstance(value, list) and value):
        raise DefinitionError(f"{where} needs a list")
    if operator == "present" and not isinstance(value, bool):
        raise DefinitionError(f"{where} present is true or false")
    if operator in ("at_least", "at_most", "older_than_days", "newer_than_days") and (
        isinstance(value, bool) or not isinstance(value, int)
    ):
        raise DefinitionError(f"{where} needs a whole number")
    return Condition(field, operator, value, row.get("default"), "default" in row)


def _conditions(data: object, where: str) -> tuple[Condition, ...]:
    if not isinstance(data, list) or not data:
        raise DefinitionError(f"{where} is not a list with entries")
    return tuple(_condition(item, where) for item in data)


def _check(data: object, key: str, requests: Mapping[str, Request]) -> Check:
    row = _take(
        data,
        "check",
        ("id", "title", "severity", "control", "request", "mode", "resource"),
        ("where", "passes", "minimum", "maximum"),
    )
    check_id = _match(re.compile(key + r"(_[a-z0-9]+)+"), row["id"], "check id")
    where = f"check {check_id}"
    request = requests.get(row["request"])
    if request is None:
        raise DefinitionError(f"{where} names an unknown request")
    mode = _one_of(row["mode"], MODES, f"{where} mode")
    if (mode == "one") != request.single:
        raise DefinitionError(f"{where}: `one` reads one object, the other modes read a list")
    if (mode in ("each", "one")) != ("passes" in row):
        raise DefinitionError(f"{where}: `each` and `one` say what passes, and only they")
    if (mode == "count") != ("maximum" in row or "minimum" in row):
        raise DefinitionError(f"{where}: `count` has limits, and only it")
    if mode == "one" and "where" in row:
        raise DefinitionError(f"{where}: `one` has no rows to choose from")
    minimum, maximum = row.get("minimum", 0), row.get("maximum")
    for limit in (minimum, maximum):
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)):
            raise DefinitionError(f"{where} limits are whole numbers")
    if maximum is not None and maximum < minimum:
        raise DefinitionError(f"{where} limits are the wrong way round")
    resource = _take(row["resource"], f"{where} resource", ("type",), ("id", "name"))
    if mode in ("each", "none") and "id" not in resource:
        raise DefinitionError(f"{where} names no id for its rows")
    return Check(
        check_id,
        _text(row["title"], f"{where} title"),
        _one_of(row["severity"], SEVERITIES, f"{where} severity"),
        _match(_CONTROL, row["control"], f"{where} control"),
        request.id,
        mode,
        _conditions(row["where"], f"{where} where") if "where" in row else (),
        _conditions(row["passes"], f"{where} passes") if "passes" in row else (),
        minimum,
        maximum,
        _text(resource["type"], f"{where} resource type"),
        resource.get("id", ""),
        resource.get("name", resource.get("id", "")),
    )


_WRITES = re.compile(r"write|manage|admin|create|delete|update|edit|full|\*", re.IGNORECASE)


def _read_only(data: object, requests: Mapping[str, Request], auth: Auth) -> ReadOnly:
    if not isinstance(data, dict):
        raise DefinitionError("read_only is not an object")
    proof = _one_of(data.get("proof"), PROOFS, "read_only proof")
    if proof == "key_type":
        _take(data, "read_only", ("proof",))
        return ReadOnly(proof, None, "", "", "", (), ())
    row = _take(
        data,
        "read_only",
        ("proof", "request", "required"),
        ("field", "header", "separator", "allowed", "reads_despite_its_name"),
    )
    asked = row["request"]
    if asked == TOKEN_ANSWER:
        if auth.kind not in ("client_credentials", "session") or "header" in row:
            raise DefinitionError("only a sign-in that gives a token has an answer to read")
    elif asked not in requests or requests[asked].for_each is not None:
        raise DefinitionError("read_only names an unknown request")
    if ("field" in row) == ("header" in row):
        raise DefinitionError("read_only reads a field or a header")
    required = _texts(row["required"], "read_only required")
    allowed = _texts(row["allowed"], "read_only allowed") if "allowed" in row else ()
    # A vendor may name a reading scope with one of these words ("user:read:admin"): the
    # definition then says so itself, one scope at a time, where a reviewer sees it.
    excused = row.get("reads_despite_its_name", [])
    named = [s for s in (*required, *allowed) if _WRITES.search(s) and s not in excused]
    if named:
        raise DefinitionError(f"read_only accepts what sounds like a write: {', '.join(named)}")
    return ReadOnly(
        proof,
        asked,
        row.get("field", ""),
        row.get("header", ""),
        row.get("separator", ""),
        required,
        allowed,
    )


_VARIABLE = re.compile(r"[A-Z][A-Z0-9_]{1,63}")


def _cloud(
    row: Mapping[str, Any], key: str, account: set[str], secrets: set[str]
) -> tuple[CloudScan, ReadOnly, tuple[Check, ...]]:
    scan = _take(
        row["scan"],
        "scan",
        ("provider", "environment", "hosts", "required"),
        ("arguments", "limits"),
    )
    environment = scan["environment"]
    if not isinstance(environment, dict) or not environment:
        raise DefinitionError("scan environment is not an object with entries")
    provider = _one_of(scan["provider"], CLOUDS, "scan provider")
    carried = {EXCHANGED[provider]} if provider in EXCHANGED else secrets
    used: set[str] = set()
    for variable, template in environment.items():
        _match(_VARIABLE, variable, "scan environment")
        used |= set(placeholders(_only(_text(template, variable), account | carried, variable)))
    if not carried <= used:
        raise DefinitionError("scan environment leaves out part of the credential")
    arguments = _texts(scan["arguments"], "scan arguments") if "arguments" in scan else ()
    for argument in arguments:
        _only(argument, account, "scan arguments")
    limits = tuple(_one_of(item, CLOUD_LIMITS, "scan limits") for item in scan.get("limits", []))
    cloud = CloudScan(
        provider,
        tuple(sorted(environment.items())),
        arguments,
        tuple(_match(_HOST_FAMILY, h, "scan hosts") for h in _texts(scan["hosts"], "scan hosts")),
        limits,
    )
    required = _texts(scan["required"], "scan required")
    checks = []
    for item in row["reads"] if isinstance(row["reads"], list) else []:
        read = _take(item, "reads", ("control", "title", "checks"))
        for name in _texts(read["checks"], "reads checks"):
            checks.append(
                Check(
                    _match(re.compile(key + r"(_[a-z0-9]+)+"), f"{key}_{name}", "check id"),
                    _text(read["title"], "reads title"),
                    "",  # the engine says how severe each finding is
                    _match(_CONTROL, read["control"], "reads control"),
                    *("", "", (), (), 0, None, "", "", ""),
                )
            )
    return cloud, ReadOnly("cloud", None, "", "", "", required, ()), tuple(checks)


def load_definition(data: object) -> Definition:
    """The definition in `data`, or DefinitionError naming what is wrong with it."""
    common = ("key", "name", "category", "version", "sources", "setup")
    if isinstance(data, dict) and "scan" in data:
        row = _take(
            data, "definition", (*common, "account", "credential", "scan", "reads"), ("tested",)
        )
    else:
        row = _own(data, common)
    key = _match(_KEY, row["key"], "key")
    account = _fields(row["account"], "account")
    credential = _fields(row["credential"], "credential")
    names = [field.id for field in (*account, *credential)]
    if len(set(names)) != len(names) or "item" in names:
        raise DefinitionError("a field is named twice")
    if not credential:
        raise DefinitionError("credential has no field")
    if any(field.choices for field in credential):
        raise DefinitionError("a secret is not chosen from a list")
    if any(field.pattern is None and not field.choices for field in account):
        raise DefinitionError("every account field has a pattern or a list")
    secrets = {field.id for field in credential}
    typed = set(names) - secrets
    rest: dict[str, Any]
    if "scan" in row:
        scan, read_only, checks = _cloud(row, key, typed, secrets)
        rest = {
            **{"base_url": "", "headers": (), "auth": Auth("header"), "openapi": ()},
            **{"read_only": read_only, "pin_request": None, "pin_field": "", "requests": {}},
            **{"checks": checks, "scan": scan},
        }
    else:
        rest = _described(row, key, account, typed, secrets)
    ids = [check.id for check in rest["checks"]]
    if not ids or len(set(ids)) != len(ids):
        raise DefinitionError("checks are missing or repeated")
    tested = row.get("tested")
    if tested is not None and type(tested) is not date:
        raise DefinitionError("tested is the date of a run against a real account")
    sources = _texts(row["sources"], "sources")
    if not all(source.startswith("https://") for source in sources):
        raise DefinitionError("a source is the vendor's own https address")
    return Definition(
        key=key,
        name=_text(row["name"], "name"),
        category=_one_of(row["category"], CATEGORIES, "category"),
        version=_match(re.compile(key + r"-v[1-9][0-9]*"), row["version"], "version"),
        sources=sources,
        setup=_texts(row["setup"], "setup"),
        account=account,
        credential=credential,
        tested=tested,
        **rest,
    )


def _own(data: object, common: tuple[str, ...]) -> dict[str, Any]:
    """The keys of a definition whose requests are written in it."""
    return _take(
        data,
        "definition",
        (
            *common,
            *("base_url", "account", "credential", "auth", "read_only", "pin"),
            *("requests", "checks"),
        ),
        ("headers", "openapi", "tested", "refusal", "accounts"),
    )


def _refusal(data: object) -> Refusal:
    row = _take(data, "refusal", ("field", "error", "revoked", "transient"))
    return Refusal(
        _match(_FIELD, row["field"], "refusal field"),
        _match(_FIELD, row["error"], "refusal error"),
        _texts(row["revoked"], "refusal revoked"),
        _texts(row["transient"], "refusal transient"),
    )


def _accounts(data: object, requests: Mapping[str, Request]) -> Accounts:
    row = _take(
        data,
        "accounts",
        ("request", "id"),
        ("name", "email", "roles", "flags", "opened", "where", "enabled"),
    )
    request = requests.get(row["request"])
    if request is None or request.single or request.for_each is not None:
        raise DefinitionError("accounts reads one list")
    flags = row.get("flags", {})
    if not isinstance(flags, dict):
        raise DefinitionError("accounts flags is not an object")

    def paths(name: str) -> tuple[str, ...]:
        if name not in row:
            return ()
        return tuple(
            _match(_PATH, p, f"accounts {name}") for p in _texts(row[name], f"accounts {name}")
        )

    def path(name: str) -> str:
        return _match(_FIELD, row[name], f"accounts {name}") if name in row else ""

    def conditions(name: str) -> tuple[Condition, ...]:
        return _conditions(row[name], f"accounts {name}") if name in row else ()

    return Accounts(
        request.id,
        path("id"),
        paths("name"),
        path("email"),
        paths("roles"),
        tuple(
            (_text(k, "accounts flag"), _condition(v, "accounts flag")) for k, v in flags.items()
        ),
        path("opened"),
        conditions("where"),
        conditions("enabled"),
    )


def _described(
    row: Mapping[str, Any], key: str, account: Sequence[Field], typed: set[str], secrets: set[str]
) -> dict[str, Any]:
    """The part of a definition that says what to ask and how to read the answers."""
    auth = _auth(row["auth"], typed | secrets)
    session = auth.kind == "session"
    requests = _requests(row["requests"], typed, secrets, session)
    headers = _headers(row.get("headers", {}), "headers")
    for _, value in headers:
        _only(value, typed, "headers")
    pin = _take(row["pin"], "pin", (), ("request", "field", "account"))
    if set(pin) not in ({"request", "field"}, {"account"}):
        raise DefinitionError("pin is a request and its field, or an account field")
    if "account" in pin and pin["account"] not in typed:
        raise DefinitionError("pin names an unknown account field")
    signed_in = session and pin.get("request") == TOKEN_ANSWER
    if (
        "request" in pin
        and not signed_in
        and (pin["request"] not in requests or requests[pin["request"]].for_each is not None)
    ):
        raise DefinitionError("pin names an unknown request")
    return {
        "base_url": _base_url(row["base_url"], account),
        "headers": headers,
        "auth": auth,
        "refusal": _refusal(row["refusal"]) if "refusal" in row else None,
        "openapi": _texts(row["openapi"], "openapi") if "openapi" in row else (),
        "read_only": _read_only(row["read_only"], requests, auth),
        "pin_request": pin.get("request"),
        "pin_field": _match(_FIELD, pin.get("account", pin.get("field")), "pin field"),
        "requests": requests,
        "checks": tuple(_check(item, key, requests) for item in row["checks"]),
        "accounts": _accounts(row["accounts"], requests) if "accounts" in row else None,
    }


def index_definitions(files: Iterable[tuple[str, object]]) -> dict[str, Definition]:
    """{key: definition} of (file name without its ending, content) pairs."""
    found: dict[str, Definition] = {}
    for name, data in files:
        definition = load_definition(data)
        if definition.key != name:
            raise DefinitionError(f"{name} is named after another connector")
        found[definition.key] = definition
    return found


def check_values(fields: Sequence[Field], values: Mapping[str, str]) -> list[str]:
    """The ids of the fields whose value is missing, malformed or unknown. Never a value."""
    wrong = {name for name in values if name not in {field.id for field in fields}}
    for field in fields:
        value = values.get(field.id, "")
        if (
            not value
            or len(value) > 4096
            or not (
                value.replace("\r\n", "").replace("\n", "") if field.multiline else value
            ).isprintable()
            or (field.choices and value not in field.choices)
            or (field.pattern is not None and not re.fullmatch(field.pattern, value))
        ):
            wrong.add(field.id)
    return sorted(wrong)


def check_credential(definition: Definition, values: Mapping[str, str]) -> list[str]:
    """The same for the credential, which travels in a header: one line of it is ASCII."""
    wrong = set(check_values(definition.credential, values))
    for field in definition.credential:
        if not field.multiline and not values.get(field.id, "").isascii():
            wrong.add(field.id)
    return sorted(wrong)
