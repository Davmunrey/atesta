"""The comparison with a vendor's published description notices what it does not document."""

from pathlib import Path
from typing import Any

import pytest
from atesta_scanner.definitions import read_definitions
from tools.check_definitions import compare, documents, read_description

CATALOG = Path(__file__).resolve().parents[2] / "catalog" / "connectors"
DEFINITION = read_definitions(CATALOG)["tailscale"]


def _answer(definition: Any, request: Any) -> dict[str, Any]:
    """A schema that documents exactly the fields the definition reads from this request."""
    root: dict[str, Any] = {}

    def put(node: dict[str, Any], path: str) -> None:
        for part in path.split("."):
            node = node.setdefault("properties", {}).setdefault(part, {})

    row: dict[str, Any] = {}
    for check in definition.checks:
        if check.request == request.id:
            for name in (check.resource_id, check.resource_name):
                if name:
                    put(row, name)
            for condition in (*check.where, *check.passes):
                put(row, condition.field)
    accounts = definition.accounts
    if accounts is not None and accounts.request == request.id:
        for name in (accounts.id, *accounts.name, accounts.email, *accounts.roles, accounts.opened):
            put(row, name)
        for condition in (*accounts.where, *accounts.enabled):
            put(row, condition.field)
    if definition.pin_request == request.id:
        put(root, definition.pin_field)
    if definition.read_only.request == request.id and definition.read_only.field:
        put(root, definition.read_only.field)
    if request.single:
        for name, schema in row.get("properties", {}).items():
            root.setdefault("properties", {})[name] = schema
    elif request.items:
        put(root, request.items)
        node = root
        for part in request.items.split("."):
            node = node["properties"][part]
        node["items"] = row
    else:
        root["items"] = row
    return root


def _spec() -> dict[str, Any]:
    return {
        "paths": {
            request.path: {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {"schema": _answer(DEFINITION, request)}
                            }
                        }
                    }
                }
            }
            for request in DEFINITION.requests.values()
        }
    }


def test_a_definition_its_vendor_documents_matches() -> None:
    assert compare(DEFINITION, [_spec()]) == []


def test_an_answer_documented_only_as_the_default_is_read_too() -> None:
    spec = _spec()
    for path in spec["paths"].values():
        path["get"]["responses"] = {"default": path["get"]["responses"]["200"]}
    assert compare(DEFINITION, [spec]) == []


@pytest.mark.parametrize("request_id", sorted(DEFINITION.requests))
def test_a_path_the_vendor_does_not_document_is_reported(request_id: str) -> None:
    spec = _spec()
    path = DEFINITION.requests[request_id].path
    del spec["paths"][path]
    assert compare(DEFINITION, [spec]) == [f"{request_id}: no GET {path}"]


def test_a_field_the_vendor_does_not_document_is_reported() -> None:
    spec = _spec()
    check = DEFINITION.checks[0]
    path = DEFINITION.requests[check.request].path
    operation = spec["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]
    field = check.passes[0].field

    def drop(node: Any) -> None:
        if isinstance(node, dict):
            (node.get("properties") or {}).pop(field.split(".")[0], None)
            for value in node.values():
                drop(value)

    drop(operation)
    assert f"{check.request}: {field} undocumented" in compare(DEFINITION, [spec])


def test_a_reference_and_a_combined_schema_are_followed() -> None:
    spec = {"components": {"schemas": {"User": {"properties": {"mfa": {"type": "boolean"}}}}}}
    schema = {"allOf": [{"$ref": "#/components/schemas/User"}]}
    assert documents(spec, schema, "mfa")
    assert not documents(spec, schema, "two_factor")


def test_a_page_that_is_not_a_description_is_refused() -> None:
    with pytest.raises(ValueError, match="OpenAPI"):
        read_description('{"error": "moved"}')
