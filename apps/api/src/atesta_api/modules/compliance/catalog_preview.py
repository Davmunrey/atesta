"""Immutable local projection of validated draft content; never a release command."""

from typing import Any, cast

from sqlalchemy import Connection, Table, select
from sqlalchemy.dialects.postgresql import insert

from atesta_api.modules.compliance.catalog import Catalog
from atesta_api.modules.compliance.catalog_rows import pack_rows
from atesta_api.platform.db import Base
from atesta_api.platform.devenv import require_dev


def _store(conn: Connection, model: type[Base], rows: list[dict[str, Any]]) -> None:
    table = cast(Table, model.__table__)
    for row in rows:
        conn.execute(insert(table).values(**row).on_conflict_do_nothing())
        query = select(table).where(*(c == row[c.name] for c in table.primary_key))
        existing = conn.execute(query).mappings().one()
        if any(existing[key] != value for key, value in row.items()) or existing.get("retired_at"):
            raise ValueError(
                f"catalog content conflict in {table.name}; explicit migration required"
            )


def import_preview(conn: Connection, catalog: Catalog) -> list[str]:
    """Add drafts atomically; exact reimports are no-ops and conflicts preserve existing data."""
    require_dev("catalog preview")
    if conn.exec_driver_sql("SELECT current_user").scalar_one() != "atesta_owner":
        raise RuntimeError("catalog preview requires the catalog owner role")
    with conn.begin_nested():
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(hashtext('atesta.catalog.preview'))")
        for pack in catalog.packs:
            for model, rows in pack_rows(catalog, pack):
                _store(conn, model, rows)
    return [p.metadata.id for p in catalog.packs]
