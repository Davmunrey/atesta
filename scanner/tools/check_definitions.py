"""Compare each connector definition with the vendor's published OpenAPI description.

    cd scanner && uv run python -m tools.check_definitions [key ...]

Needs the network, so CI does not run it: it is run when a definition is written or changed and
once a month, and its output goes in the pull request. It says whether every path exists for GET
and whether every field a check reads is in the documented answer. It says nothing about what a
real account answers: only a run against one does. The descriptions are read, never stored.
"""

import json
import re
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx
import yaml
from atesta_core.connectors.definition import Definition, Request
from atesta_scanner.connector import PARENT
from atesta_scanner.definitions import read_definitions

ROOT = Path(__file__).resolve().parents[2] / "catalog" / "connectors"


class _Loader(yaml.CSafeLoader):
    """Safe YAML, with `=` read as the text it is (YAML 1.1 gives it a type of its own)."""


def _scalar(loader: yaml.CSafeLoader, node: yaml.ScalarNode) -> object:
    return loader.construct_scalar(node)


_Loader.add_constructor("tag:yaml.org,2002:value", _scalar)


def read_description(text: str) -> dict[str, Any]:
    data = json.loads(text) if text.lstrip().startswith("{") else yaml.load(text, _Loader)  # noqa: S506 - a safe loader
    if not isinstance(data, dict) or "paths" not in data:
        raise ValueError("not an OpenAPI description")
    return data


def _resolve(spec: dict[str, Any], node: Any) -> Any:
    for _ in range(50):
        if not (isinstance(node, dict) and "$ref" in node):
            return node
        if not node["$ref"].startswith("#/"):
            return {}
        found: Any = spec
        for part in node["$ref"][2:].split("/"):
            name = unquote(part).replace("~1", "/").replace("~0", "~")
            found = found[int(name)] if isinstance(found, list) else found[name]
        node = found
    return {}


def _variants(spec: dict[str, Any], schema: Any, depth: int = 0) -> Iterator[dict[str, Any]]:
    schema = _resolve(spec, schema)
    if not isinstance(schema, dict) or depth > 8:
        return
    yield schema
    for word in ("allOf", "anyOf", "oneOf"):
        for part in schema.get(word, []):
            yield from _variants(spec, part, depth + 1)


def documents(spec: dict[str, Any], schema: Any, path: str) -> bool:
    """Whether the schema documents a value at this dotted path."""
    if not path:
        return True
    head, _, rest = path.partition(".")
    for variant in _variants(spec, schema):
        if (
            (head.isdigit() or head == "*")
            and "items" in variant
            and documents(spec, variant["items"], rest)
        ):
            return True
        properties = variant.get("properties") or {}
        if head in properties and documents(spec, properties[head], rest):
            return True
    return False


def _at(spec: dict[str, Any], schema: Any, path: str) -> Iterator[Any]:
    head, _, rest = path.partition(".")
    for variant in _variants(spec, schema):
        found = (variant.get("properties") or {}).get(head)
        if found is not None:
            yield from _at(spec, found, rest) if rest else iter([found])


def _operation(spec: dict[str, Any], base: str, path: str) -> dict[str, Any] | None:
    """The GET at this path, with or without the base the description may leave to its servers."""

    def shape(text: str) -> str:
        return re.sub(r"\{[^}]*\}", "{}", text).rstrip("/")

    wanted = [shape(path), shape(base + path)]
    reads = {shape(name): row["get"] for name, row in spec["paths"].items() if "get" in row}
    for name in wanted:
        if name in reads:
            return dict(reads[name])
    # A fixed word may stand where the vendor writes a field, such as "@current" or a version.
    for name, operation in reads.items():
        pattern = re.escape(name).replace(re.escape("{}"), "[^/{}]+")
        if any(re.fullmatch(pattern, path) for path in wanted):
            return dict(operation)
    return None


def _answer(spec: dict[str, Any], operation: dict[str, Any]) -> Any:
    documented = operation["responses"].items()
    good = [r for code, r in documented if str(code).startswith("2")]
    # Some vendors document only the `default` answer.
    for response in good or [r for code, r in documented if code == "default"]:
        body = _resolve(spec, response)
        for media in (body.get("content") or {}).values():
            return media.get("schema", {})
        return body.get("schema", {})
    return {}


def _fields(definition: Definition, request: Request) -> set[str]:
    found = {
        condition.field
        for check in definition.checks
        if check.request == request.id
        for condition in (*check.where, *check.passes)
    }
    for check in definition.checks:
        if check.request == request.id:
            found |= {check.resource_id, check.resource_name}
    accounts = definition.accounts
    if accounts is not None and accounts.request == request.id:
        found |= {accounts.id, *accounts.name, accounts.email, *accounts.roles, accounts.opened}
        found |= {c.field for c in (*accounts.where, *accounts.enabled)}
        found |= {condition.field for _, condition in accounts.flags}
    return {field for field in found if field and not field.startswith(PARENT)}


def compare(definition: Definition, specs: Sequence[dict[str, Any]]) -> list[str]:
    """What the definition reads and none of the vendor's descriptions documents."""
    wrong = []
    base = urlsplit(definition.base_url).path
    for request in definition.requests.values():
        operation = None
        for spec in specs:
            operation = _operation(spec, base, request.path)
            if operation is not None:
                break
        if operation is None:
            wrong.append(f"{request.id}: no GET {request.path}")
            continue
        schema = _answer(spec, operation)
        whole = set()
        if definition.pin_request == request.id:
            whole.add(definition.pin_field)
        if definition.read_only.request == request.id and definition.read_only.field:
            whole.add(definition.read_only.field)
        wrong += [
            f"{request.id}: {f} undocumented" for f in whole if not documents(spec, schema, f)
        ]
        rows = [schema]
        if not request.single:
            lists = list(_at(spec, schema, request.items)) if request.items else [schema]
            rows = [v["items"] for one in lists for v in _variants(spec, one) if "items" in v]
            if not rows:
                wrong.append(f"{request.id}: no list at {request.items or 'the top'}")
                continue
        wrong += [
            f"{request.id}: {field} undocumented"
            for field in sorted(_fields(definition, request))
            if not any(documents(spec, row, field) for row in rows)
        ]
    return wrong


def main(keys: list[str]) -> int:
    failed = 0
    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        for key, definition in read_definitions(ROOT).items():
            if keys and key not in keys:
                continue
            if not definition.openapi:
                print(f"{key}: no published description, checked by hand against its sources")
                continue
            specs = [
                read_description(client.get(url).raise_for_status().text)
                for url in definition.openapi
            ]
            wrong = compare(definition, specs)
            failed += bool(wrong)
            print(f"{key}: " + ("; ".join(wrong) if wrong else "matches"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
