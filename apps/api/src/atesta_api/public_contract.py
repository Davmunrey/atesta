"""The published contract of `/api/v1` for API keys, and what may not change in it
(api-integrators spec, part C).

`public_document` cuts the app's OpenAPI document down to what a key can call, plus the webhook
notices. `breaking_changes` names each difference that could break an integration written against
an older copy. Atesta may add; it may not take away or ask for more.
"""

import json
from collections.abc import Iterator
from typing import Any

from atesta_api.main import create_app
from atesta_api.modules.notifications.api import EVENT_TYPES

type Json = dict[str, Any]

KEY_TAG = "api-keys"
SCOPE = "x-grulla-scope"
_REF = "#/components/schemas/"
# The body every refused request answers with. FastAPI documents its own 422 body, which
# Atesta replaces, so the published file states the real one.
_ERROR: Json = {
    "type": "object",
    "properties": {
        "detail": {
            "type": "object",
            "properties": {"code": {"type": "string"}, "message": {"type": "string"}},
            "required": ["code"],
        }
    },
    "required": ["detail"],
}
_NOTICE: Json = {
    "type": "object",
    "properties": {
        "type": {"type": "string"},
        "timestamp": {"type": "string", "format": "date-time"},
        "data": {
            "type": "object",
            "properties": {
                "object": {"type": "string"},
                "id": {"type": "string"},
                "organization_id": {"type": "string", "format": "uuid"},
                "url": {"type": "string", "format": "uri"},  # where a person reads it
            },
            "required": ["object", "id", "organization_id"],
        },
    },
    "required": ["type", "timestamp", "data"],
}
_NOTICE_HEADERS = ("webhook-id", "webhook-timestamp", "webhook-signature")
# A lower limit that rises, or an upper limit that falls, accepts fewer values.
_LOWER = ("minimum", "exclusiveMinimum", "minLength", "minItems")
_UPPER = ("maximum", "exclusiveMaximum", "maxLength", "maxItems")


def public_document() -> str:
    return json.dumps(_public(create_app().openapi()), indent=2, sort_keys=True) + "\n"


def _public(full: Json) -> Json:
    paths: Json = {}
    for path, operations in full["paths"].items():
        for method, operation in operations.items():
            if KEY_TAG in operation.get("tags", []):
                answers = {k: v for k, v in operation["responses"].items() if k.startswith("2")}
                answers["default"] = _json_body("Error", "The request was refused")
                kept = {k: v for k, v in operation.items() if k != "tags"}
                paths.setdefault(path, {})[method] = {
                    **kept,
                    "responses": answers,
                    "security": [{"apiKey": []}],
                }
    every: Json = {**full["components"]["schemas"], "Error": _ERROR, "WebhookNotice": _NOTICE}
    return {
        "openapi": full["openapi"],
        "info": {"title": full["info"]["title"], "version": "v1"},
        "paths": paths,
        "webhooks": {event: {"post": _notice(event)} for event in EVENT_TYPES},
        "components": {
            "schemas": _used(paths, every) | {"WebhookNotice": _NOTICE},
            "securitySchemes": {"apiKey": {"type": "http", "scheme": "bearer"}},
        },
    }


def _json_body(schema: str, description: str) -> Json:
    return {
        "description": description,
        "content": {"application/json": {"schema": {"$ref": _REF + schema}}},
    }


def _notice(event: str) -> Json:
    return {
        "operationId": f"webhook_{event.replace('.', '_')}",
        "parameters": [
            {"name": name, "in": "header", "required": True, "schema": {"type": "string"}}
            for name in _NOTICE_HEADERS
        ],
        "requestBody": {"required": True, **_json_body("WebhookNotice", "Ids only")},
        "responses": {"2XX": {"description": "The notice was received"}},
        "security": [],
    }


def _refs(node: object) -> Iterator[str]:
    if isinstance(node, dict):
        if isinstance(ref := node.get("$ref"), str):
            yield ref.removeprefix(_REF)
        for value in node.values():
            yield from _refs(value)
    elif isinstance(node, list):
        for value in node:
            yield from _refs(value)


def _used(paths: Json, schemas: Json) -> Json:
    found: set[str] = set()
    waiting = set(_refs(paths))
    while waiting:
        found.add(name := waiting.pop())
        waiting |= set(_refs(schemas[name])) - found
    return {name: schemas[name] for name in sorted(found)}


def breaking_changes(old: Json, new: Json) -> list[str]:
    """What an integration written against `old` could trip over in `new`, one line each."""
    return sorted(set(_Comparison(old, new).run()))


class _Comparison:
    def __init__(self, old: Json, new: Json) -> None:
        self.old, self.new = old, new

    def run(self) -> Iterator[str]:
        for path, operations in self.old["paths"].items():
            for method, before in operations.items():
                where = f"{method.upper()} {path}"
                after = self.new["paths"].get(path, {}).get(method)
                if after is None:
                    yield f"{where}: removed"
                else:
                    yield from self._operation(where, before, after)
        for event, before in self.old.get("webhooks", {}).items():
            after = self.new.get("webhooks", {}).get(event)
            if after is None:
                yield f"webhook {event}: removed"
            else:  # the customer reads a notice, so its body follows the rules of an answer
                yield from self._schema(
                    f"webhook {event}",
                    _content(before["post"]["requestBody"]),
                    _content(after["post"]["requestBody"]),
                    sent=False,
                )

    def _operation(self, where: str, before: Json, after: Json) -> Iterator[str]:
        if before["operationId"] != after["operationId"]:
            yield f"{where}: operationId renamed"  # generated clients name their methods by it
        if before.get(SCOPE) != after.get(SCOPE):
            yield f"{where}: asks for another scope"
        yield from self._parameters(where, before, after)
        asked, asks = before.get("requestBody"), after.get("requestBody")
        if asks is None:
            if asked is not None:
                yield f"{where}: request body removed"
        elif asked is None:
            if asks.get("required"):
                yield f"{where}: request body now required"
        else:
            if asks.get("required") and not asked.get("required"):
                yield f"{where}: request body now required"
            yield from self._schema(f"{where} request", _content(asked), _content(asks), sent=True)
        for status, answer in before["responses"].items():
            answers = after["responses"].get(status)
            if answers is None:
                yield f"{where}: answer {status} removed"
            elif "content" in answer:
                yield from self._schema(
                    f"{where} answer", _content(answer), _content(answers), sent=False
                )

    def _parameters(self, where: str, before: Json, after: Json) -> Iterator[str]:
        had = {(p["in"], p["name"]): p for p in before.get("parameters", [])}
        has = {(p["in"], p["name"]): p for p in after.get("parameters", [])}
        for key, parameter in has.items():
            name = f"{where} {key[1]}"
            if key not in had:
                if parameter.get("required"):
                    yield f"{name}: new required parameter"
                continue
            if parameter.get("required") and not had[key].get("required"):
                yield f"{name}: now required"
            yield from self._schema(name, had[key]["schema"], parameter["schema"], sent=True)
        for key in had.keys() - has.keys():
            yield f"{where} {key[1]}: parameter removed"

    def _variants(self, document: Json, schema: Json) -> list[Json]:
        """The plain schemas a value may match, with references and unions opened."""
        if ref := schema.get("$ref"):
            name = ref.removeprefix(_REF)
            target = document["components"]["schemas"][name]
            return self._variants(document, {**target, "x-name": name})
        if options := schema.get("anyOf") or schema.get("oneOf"):
            return [v for option in options for v in self._variants(document, option)]
        return [schema]

    def _schema(
        self,
        where: str,
        old: Json,
        new: Json,
        *,
        sent: bool,
        seen: frozenset[tuple[str, str]] = frozenset(),
    ) -> Iterator[str]:
        """`sent`: the customer writes this value, so it may only accept more. Otherwise the
        customer reads it, so it may only promise more."""
        before = _by_type(self._variants(self.old, old))
        after = _by_type(self._variants(self.new, new))
        lost = before.keys() - after.keys() if sent else after.keys() - before.keys()
        if lost or (not before.keys() & after.keys()):
            yield f"{where}: type changed ({_types(before)} to {_types(after)})"
        for kind in before.keys() & after.keys():
            if len(before[kind]) != len(after[kind]):
                yield f"{where}: type changed ({kind} variants)"
            for was, now in zip(before[kind], after[kind], strict=False):
                pair = (was.get("x-name", ""), now.get("x-name", ""))
                if all(pair) and pair in seen:
                    continue  # a schema that contains itself
                yield from self._values(where, was, now, sent=sent, seen=seen | {pair})

    def _values(
        self, where: str, was: Json, now: Json, *, sent: bool, seen: frozenset[tuple[str, str]]
    ) -> Iterator[str]:
        if was.get("format") != now.get("format"):
            yield f"{where}: format changed"
        if sent:
            yield from _narrowed(where, was, now)
        if "items" in was and "items" in now:
            yield from self._schema(f"{where}[]", was["items"], now["items"], sent=sent, seen=seen)
        extra, extras = was.get("additionalProperties"), now.get("additionalProperties")
        if isinstance(extra, dict) and isinstance(extras, dict):
            yield from self._schema(f"{where}{{}}", extra, extras, sent=sent, seen=seen)
        elif isinstance(extra, dict) or (sent and extras is False and extra is not False):
            yield f"{where}: other fields no longer allowed"
        fields, field_now = was.get("properties", {}), now.get("properties", {})
        needed, needs = set(was.get("required", [])), set(now.get("required", []))
        for name, field in fields.items():
            if name not in field_now:
                yield f"{where}.{name}: field removed"
            else:
                yield from self._schema(
                    f"{where}.{name}", field, field_now[name], sent=sent, seen=seen
                )
        if sent:
            yield from (f"{where}.{name}: now required" for name in needs - needed)
        else:
            gone = (needed - needs) & field_now.keys()
            yield from (f"{where}.{name}: no longer always present" for name in gone)


def _content(body: Json) -> Json:
    schema: Json = body.get("content", {}).get("application/json", {}).get("schema", {})
    return schema


def _by_type(variants: list[Json]) -> dict[str, list[Json]]:
    found: dict[str, list[Json]] = {}
    for variant in variants:
        found.setdefault(str(variant.get("type", "any")), []).append(variant)
    return found


def _types(variants: dict[str, list[Json]]) -> str:
    return " or ".join(sorted(variants))


def _narrowed(where: str, was: Json, now: Json) -> Iterator[str]:
    """Ways a value the customer already sends could stop being accepted."""
    accepts = _enum(now)
    if accepts is not None:
        accepted = _enum(was)
        if accepted is None:
            yield f"{where}: accepts only listed values"
        else:
            yield from (
                f"{where}: value {value} removed" for value in accepted if value not in accepts
            )
    if "pattern" in now and now["pattern"] != was.get("pattern"):
        yield f"{where}: pattern changed"
    for limit in _LOWER:
        if limit in now and (limit not in was or now[limit] > was[limit]):
            yield f"{where}: {limit} raised"
    for limit in _UPPER:
        if limit in now and (limit not in was or now[limit] < was[limit]):
            yield f"{where}: {limit} lowered"


def _enum(schema: Json) -> list[Any] | None:
    return [schema["const"]] if "const" in schema else schema.get("enum")
