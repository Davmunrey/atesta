"""The published contract and its guard (api-integrators spec, part C)."""

import copy
import json
import os
from pathlib import Path
from typing import Any

import pytest
from atesta_api.modules.notifications.api import EVENT_TYPES
from atesta_api.public_contract import breaking_changes, public_document

PUBLISHED = Path(__file__).resolve().parents[3] / "apps/web/public/openapi/grulla-v1.json"
UPDATE = os.environ.get("ATESTA_UPDATE_API_CONTRACT") == "1"


def test_the_published_contract_is_fresh_and_breaks_nobody() -> None:
    """Also when regenerating: a breaking change is never written to the file."""
    fresh = public_document()
    if PUBLISHED.exists():
        broken = breaking_changes(json.loads(PUBLISHED.read_text()), json.loads(fresh))
        assert broken == [], "breaks v1 (docs/specs/api-integrators.md, part C)"
    if UPDATE:
        PUBLISHED.parent.mkdir(exist_ok=True)
        PUBLISHED.write_text(fresh)
    assert PUBLISHED.read_text() == fresh, "stale; regenerate (see test_api_contract.py)"


def test_it_holds_what_a_key_can_call_and_nothing_else() -> None:
    document = json.loads(public_document())
    assert "/api/v1/incidents" in document["paths"]
    assert not [p for p in document["paths"] if "/orgs/" in p or "/auth/" in p or p == "/api/v1/me"]
    assert set(document["webhooks"]) == set(EVENT_TYPES)
    names = document["components"]["schemas"]
    assert "Error" in names and "TokenIn" not in names and "HTTPValidationError" not in names


SELF = {"$ref": "#/components/schemas/Out"}


def _document() -> dict[str, Any]:
    def ref(name: str) -> dict[str, Any]:
        schema = {"$ref": f"#/components/schemas/{name}"}
        return {"content": {"application/json": {"schema": schema}}}

    return {
        "paths": {
            "/a/{id}": {
                "post": {
                    "operationId": "make",
                    "x-grulla-scope": "a:write",
                    "parameters": [
                        {"in": "path", "name": "id", "required": True, "schema": {"type": "string"}}
                    ],
                    "requestBody": {"required": True, **ref("In")},
                    "responses": {"201": ref("Out")},
                }
            }
        },
        "webhooks": {"a.made": {"post": {"requestBody": ref("Notice")}}},
        "components": {
            "schemas": {
                "In": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "minLength": 1, "maxLength": 100},
                        "kind": {"type": "string", "enum": ["x", "y"]},
                        "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                    },
                    "required": ["title"],
                },
                "Out": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "format": "uuid"},
                        "kind": {"type": "string", "enum": ["x", "y"]},
                        "count": {"type": "integer"},
                        "children": {
                            "type": "array",
                            "items": SELF,
                        },
                    },
                    "required": ["id", "count"],
                },
                "Notice": {
                    "type": "object",
                    "properties": {"type": {"type": "string"}},
                    "required": ["type"],
                },
            }
        },
    }


OPERATION = "paths./a/{id}.post"
IN, OUT = "components.schemas.In", "components.schemas.Out"
GONE = object()


def _changed(where: str, value: object) -> dict[str, Any]:
    document = copy.deepcopy(_document())
    *path, last = where.split(".") if "a.made" not in where else ["webhooks", "a.made"]
    node: Any = document
    for step in path:
        node = node[step]
    if value is GONE:
        del node[last]
    else:
        node[last] = value
    return document


@pytest.mark.parametrize(
    ("where", "value", "named"),
    [
        (OPERATION, GONE, "POST /a/{id}: removed"),
        (f"{OPERATION}.operationId", "create", "POST /a/{id}: operationId renamed"),
        (f"{OPERATION}.x-grulla-scope", "b:write", "POST /a/{id}: asks for another scope"),
        (f"{OPERATION}.requestBody", GONE, "POST /a/{id}: request body removed"),
        (f"{OPERATION}.responses", {"200": {}}, "POST /a/{id}: answer 201 removed"),
        (
            f"{OPERATION}.parameters",
            [
                {"in": "path", "name": "id", "required": True, "schema": {"type": "string"}},
                {"in": "header", "name": "x", "required": True, "schema": {"type": "string"}},
            ],
            "POST /a/{id} x: new required parameter",
        ),
        (
            f"{OPERATION}.parameters",
            [{"in": "path", "name": "id", "required": True, "schema": {"type": "integer"}}],
            "POST /a/{id} id: type changed (string to integer)",
        ),
        ("webhooks.a.made", GONE, "webhook a.made: removed"),
        (f"{IN}.properties.kind", GONE, "POST /a/{id} request.kind: field removed"),
        (f"{IN}.required", ["title", "kind"], "POST /a/{id} request.kind: now required"),
        (f"{IN}.properties.kind.enum", ["x"], "POST /a/{id} request.kind: value y removed"),
        (f"{IN}.properties.title.enum", ["x"], "POST /a/{id} request.title: accepts only"),
        (f"{IN}.properties.title.maxLength", 50, "POST /a/{id} request.title: maxLength lowered"),
        (f"{IN}.properties.title.minLength", 5, "POST /a/{id} request.title: minLength raised"),
        (f"{IN}.properties.title.pattern", "^a", "POST /a/{id} request.title: pattern changed"),
        (f"{IN}.additionalProperties", False, "POST /a/{id} request: other fields no longer"),
        (
            f"{IN}.properties.note",
            {"type": "string"},
            "POST /a/{id} request.note: type changed (null or string to string)",
        ),
        (f"{OUT}.properties.count", GONE, "POST /a/{id} answer.count: field removed"),
        (f"{OUT}.required", ["id"], "POST /a/{id} answer.count: no longer always present"),
        (f"{OUT}.properties.id.format", "uri", "POST /a/{id} answer.id: format changed"),
        (
            f"{OUT}.properties.count",
            {"anyOf": [{"type": "integer"}, {"type": "null"}]},
            "POST /a/{id} answer.count: type changed (integer to integer or null)",
        ),
        (
            f"{OUT}.properties.children.items",
            {"type": "string"},
            "POST /a/{id} answer.children[]: type changed (object to string)",
        ),
        ("components.schemas.Notice.properties", {}, "webhook a.made.type: field removed"),
    ],
)
def test_a_breaking_change_is_named(where: str, value: object, named: str) -> None:
    found = breaking_changes(_document(), _changed(where, value))
    assert found and any(line.startswith(named) for line in found), found


@pytest.mark.parametrize(
    ("where", "value"),
    [
        ("paths./b", {"get": {"operationId": "b", "responses": {}}}),
        ("webhooks", {**_document()["webhooks"], "b.made": {"post": {}}}),
        (f"{IN}.properties.extra", {"type": "string"}),
        (f"{IN}.properties.kind.enum", ["x", "y", "z"]),
        (f"{IN}.properties.title.maxLength", 200),
        (f"{IN}.required", []),
        (f"{OUT}.properties.extra", {"type": "string"}),
        (f"{OUT}.properties.kind.enum", ["x", "y", "z"]),
        (f"{OUT}.required", ["id", "count", "kind"]),
    ],
)
def test_an_addition_is_not_breaking(where: str, value: object) -> None:
    assert breaking_changes(_document(), _changed(where, value)) == []
