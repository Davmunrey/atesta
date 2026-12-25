"""Loads the catalog into a hosted database (control-model-schema spec, issue 799).

The files are the truth and the tables a projection of them: a load adds what is new, updates what
changed and sets `retired_at` on what is gone. Nothing is deleted, because assessments and evidence
name these keys. It keeps the status that a framework has: releasing one is the owner's decision
(AGENTS.md), and a released one is never changed in place.
"""

from collections import defaultdict
from typing import Any, cast

from sqlalchemy import Connection, Table, and_, func, insert, select, tuple_, update

from atesta_api.modules.compliance.catalog import Catalog
from atesta_api.modules.compliance.catalog_rows import pack_rows
from atesta_api.modules.compliance.models import (
    Check,
    Control,
    ControlCheck,
    Framework,
    Mapping,
    Requirement,
    RequirementAssessment,
)
from atesta_api.platform.db import Base

type _Key = tuple[Any, ...]
type _Rows = dict[_Key, dict[str, Any]]

# In an order that satisfies the foreign keys.
_MODELS: tuple[type[Base], ...] = (Framework, Control, Check, ControlCheck, Requirement, Mapping)
# The rows that belong to one framework, and the column that says which.
_OWN: dict[type[Base], str] = {
    Framework: "key",
    Requirement: "framework_key",
    Mapping: "framework_key",
}
_STAMPS = ("catalog_version", "engine_version")


def _keyed(table: Table, rows: list[dict[str, Any]]) -> _Rows:
    names = [column.name for column in table.primary_key]
    return {tuple(row[name] for name in names): row for row in rows}


def _controls_of(rows: _Rows, framework: Any, stored: dict[str, Any]) -> set[str]:
    prepared = set(stored["attributes"].get("preparation_controls", []))
    return prepared | {key[2] for key, row in rows.items() if key[0] == framework and _on(row)}


def _on(row: dict[str, Any]) -> bool:
    return row["retired_at"] is None


def load_catalog(conn: Connection, catalog: Catalog) -> dict[str, str]:
    """What happened to each framework: added, changed, retired or unchanged. All or nothing: the
    caller's transaction commits it. ValueError when a released framework would change, or when a
    requirement that a customer has assessed would go."""
    if conn.exec_driver_sql("SELECT current_user").scalar_one() != "atesta_owner":
        raise RuntimeError("the catalog load needs the migration role")
    if not catalog.packs:
        raise ValueError("the catalog holds no packs: everything would be retired")
    conn.exec_driver_sql("SELECT pg_advisory_xact_lock(hashtext('atesta.catalog'))")
    wanted: dict[type[Base], list[dict[str, Any]]] = defaultdict(list)
    for pack in catalog.packs:
        for model, rows in pack_rows(catalog, pack):
            wanted[model] += rows
    # Locked, so that nobody releases a framework while its content is being changed.
    frameworks = conn.execute(
        select(Framework.key, Framework.status, Framework.retired_at)
        .order_by(Framework.key)
        .with_for_update(key_share=True)
    ).all()
    released = {key for key, status, retired in frameworks if status == "released" and not retired}
    # One that the owner released and later retired is history: its rows stay as they are.
    closed = {key for key, status, retired in frameworks if status == "released" and retired}
    stored: dict[type[Base], _Rows] = {}
    changes: dict[type[Base], dict[_Key, str]] = {}
    for model in _MODELS:
        table = cast(Table, model.__table__)
        rows = [dict(row) for row in conn.execute(select(table)).mappings()]
        if model in _OWN:
            rows = [row for row in rows if row[_OWN[model]] not in closed]
            wanted[model] = [row for row in wanted[model] if row[_OWN[model]] not in closed]
        stored[model] = _keyed(table, rows)
        changes[model] = _write(conn, table, stored[model], _keyed(table, wanted[model]))
    touched = _touched(stored, changes)
    if broken := sorted(released & touched):
        raise ValueError(
            f"released frameworks are never changed in place: {', '.join(broken)}."
            " A new version is a new framework"
        )
    if lost := _assessed_and_gone(conn, changes):
        raise ValueError(
            f"customers have assessed {', '.join(lost)}: retiring them would hide that work."
            " A new version is a new framework"
        )
    return {
        key: changes[Framework].get((key,), "changed" if key in touched else "unchanged")
        for key in sorted(
            {p.metadata.id for p in catalog.packs} | {k for (k,) in changes[Framework]}
        )
        if key not in closed
    }


def _assessed_and_gone(conn: Connection, changes: dict[type[Base], dict[_Key, str]]) -> list[str]:
    """Requirements that this load retires and somebody has assessed. Customers work with drafts
    too, and the register, the counts and the dossier read active requirements only."""
    gone = [key for key, change in changes[Requirement].items() if change == "retired"]
    work = select(RequirementAssessment.framework_key, RequirementAssessment.requirement_code)
    found = conn.execute(
        work.where(
            tuple_(RequirementAssessment.framework_key, RequirementAssessment.requirement_code).in_(
                gone
            )
        ).distinct()
    )
    return sorted(f"{framework} {code}" for framework, code in found)


def _write(conn: Connection, table: Table, stored: _Rows, wanted: _Rows) -> dict[_Key, str]:
    changed: dict[_Key, str] = {}
    for key, row in wanted.items():
        before = stored.get(key)
        if before is None:
            conn.execute(insert(table).values(**row))
            changed[key] = "added"
            continue
        # The status is the database's own once the row is there: only the owner moves it.
        row = {name: value for name, value in row.items() if name != "status"}
        if _on(before) and all(before[name] == value for name, value in row.items()):
            continue
        _update(conn, table, key, {**row, "retired_at": None})
        if not _on(before) or not all(
            _says_the_same(before[n], v) for n, v in _content(row, before).items()
        ):
            changed[key] = "changed"
    for key, before in stored.items():
        if key not in wanted and _on(before):
            _update(conn, table, key, {"retired_at": func.now()})
            changed[key] = "retired"
    return changed


def _content(row: dict[str, Any], before: dict[str, Any]) -> dict[str, Any]:
    """The row without its stamps, which also move with the pinned version of the scanner. A new
    scanner is not a new framework, so it must not lock out a released one."""
    content = {name: value for name, value in row.items() if name not in _STAMPS}
    if "preview_fingerprint" in content.get("attributes", {}):
        stamp = before["attributes"].get("preview_fingerprint")
        content["attributes"] = {**content["attributes"], "preview_fingerprint": stamp}
    return content


def _says_the_same(before: Any, now: Any) -> bool:
    """A field that is new in the code and that the file leaves empty is not a change of content."""
    if isinstance(before, dict) and isinstance(now, dict):
        return before.keys() <= now.keys() and all(
            _says_the_same(before[key], value) if key in before else not value
            for key, value in now.items()
        )
    if isinstance(before, list) and isinstance(now, list | tuple):
        return len(before) == len(now) and all(map(_says_the_same, before, now))
    return bool(before == now)


def _update(conn: Connection, table: Table, key: _Key, values: dict[str, Any]) -> None:
    same = and_(*(c == value for c, value in zip(table.primary_key, key, strict=True)))
    conn.execute(update(table).where(same).values(**values))


def _touched(
    stored: dict[type[Base], _Rows], changes: dict[type[Base], dict[_Key, str]]
) -> set[str]:
    """The frameworks whose content changed, also through a control they use."""
    touched = {key[0] for model in (Framework, Requirement, Mapping) for key in changes[model]}
    controls = {key[0] for model in (Control, ControlCheck) for key in changes[model]}
    for (key,), row in stored[Framework].items():
        if controls & _controls_of(stored[Mapping], key, row):
            touched.add(key)
    return touched
