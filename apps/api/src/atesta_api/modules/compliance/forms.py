"""Official forms (official-forms spec): the tables an authority asks for, filled in by the
organization and written in the authority's file format.

The form is catalog content and no framework is named here (rule 9). Atesta sends nothing to an
authority, and leaves empty what nobody recorded.
"""

import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from atesta_core.filing import Level, build
from atesta_core.forms import ITSELF, Problem, Register, Row, malformed
from atesta_core.forms import Table as FormTable
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.catalog_schema import BroughtRow, OfficialForm
from atesta_api.modules.compliance.models import FormRow, FormRowVersion, Framework
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.suppliers import current_suppliers, origin_names
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}/form",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)

MAX_ROWS = 5000
MADRID = ZoneInfo("Europe/Madrid")

type Origin = Literal["supplier", "contract"]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class FormRowIn(BaseModel):
    """Text by column; a reference holds a row's id, or "self". An empty text clears a column."""

    values: dict[str, str] = Field(max_length=60)

    @field_validator("values")
    @classmethod
    def trimmed(cls, values: dict[str, str]) -> dict[str, str]:
        return {code: text.strip() for code, text in values.items() if text.strip()}


class FormRowChangeIn(FormRowIn):
    version: int  # the row's version it was typed over


class NewFormRowIn(FormRowIn):
    table: str = Field(max_length=100)


class FormRowOut(BaseModel):
    id: uuid.UUID
    table: str
    version: int  # changes with each save of the row
    values: dict[str, str]  # as stored: a reference is a row's id
    shown: dict[str, str]  # as the authority reads it; a blank column is absent
    origin: Origin | None
    origin_name: str | None  # the supplier's name, or the contract's title and supplier
    recorded_at: datetime


class FormFindingOut(BaseModel):
    table: str
    problem: Problem
    blocking: bool
    row_id: uuid.UUID | None
    column: str | None


class FormRecordOut(BaseModel):
    rows: list[FormRowOut]
    findings: list[FormFindingOut]


class BroughtInOut(FormRecordOut):
    suppliers: int
    contracts: int


class FormPackageIn(BaseModel):
    reference_date: date
    level: Level

    @field_validator("reference_date")
    @classmethod
    def not_future(cls, value: date) -> date:
        if value > datetime.now(MADRID).date():
            raise ValueError("the date is in the future")
        return value


@lru_cache(maxsize=8)
def _parsed(framework_key: str, catalog_version: str, definition: str) -> OfficialForm:
    return OfficialForm.model_validate_json(definition)


def _form(session: Session, framework_key: str) -> OfficialForm:
    # As text: the cache then holds one entry for each content, not for each request.
    found = session.execute(
        select(Framework.catalog_version, Framework.attributes["form"].astext).where(
            Framework.key == framework_key
        )
    ).one_or_none()
    if found is None or found[1] is None:
        raise _error(404, "compliance.form_not_found")
    return _parsed(framework_key, found[0] or "", found[1])


type _Current = tuple[FormRow, FormRowVersion]


def _lock(session: Session, org: uuid.UUID, framework_key: str) -> None:
    """Changes to one form run one at a time: its rows point to each other and some tables hold
    a single one, so each change is checked on what the last one left."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"form:{org}:{framework_key}"},
    )


def _current(session: Session, org: uuid.UUID, framework_key: str) -> list[_Current]:
    latest = (
        select(FormRowVersion)
        .join(FormRow, FormRow.id == FormRowVersion.row_id)
        .where(
            FormRowVersion.organization_id == org,
            FormRow.organization_id == org,
            FormRow.framework_key == framework_key,
        )
        .ext(distinct_on(FormRowVersion.row_id))
        .order_by(FormRowVersion.row_id, FormRowVersion.number.desc())
    )
    versions = {v.row_id: v for v in session.scalars(latest) if not v.removed}
    rows = session.scalars(
        select(FormRow)
        .where(FormRow.organization_id == org, FormRow.framework_key == framework_key)
        .order_by(FormRow.position)
    )
    return [(r, versions[r.id]) for r in rows if r.id in versions]


def _register(form: OfficialForm, current: list[_Current]) -> Register:
    return Register(form.tables, [Row(str(r.id), r.table_code, v.cells) for r, v in current])


def _record(
    session: Session, org: uuid.UUID, form: OfficialForm, current: list[_Current]
) -> FormRecordOut:
    register = _register(form, current)
    names = origin_names(session, org, [r.supplier_id or r.document_id for r, _ in current])
    rows = []
    for (row, version), read in zip(current, register.rows, strict=True):
        table = register.tables[row.table_code]
        values = {c.code: register.value(read, c.code) for c in table.columns}
        origin: Origin | None = None
        if row.supplier_id or row.document_id:
            origin = "supplier" if row.supplier_id else "contract"
        rows.append(
            FormRowOut(
                id=row.id,
                table=row.table_code,
                version=version.number,
                values=version.cells,
                shown={code: value for code, value in values.items() if value is not None},
                origin=origin,
                origin_name=names.get(row.supplier_id or row.document_id),
                recorded_at=version.recorded_at,
            )
        )
    return FormRecordOut(
        rows=rows,
        findings=[
            FormFindingOut(
                table=f.table,
                problem=f.problem,
                blocking=f.blocking,
                row_id=uuid.UUID(f.row_id) if f.row_id else None,
                column=f.column,
            )
            for f in register.findings()
        ],
    )


def _checked(
    form: OfficialForm, table: FormTable, values: Mapping[str, str], current: list[_Current]
) -> dict[str, str]:
    options = {name: frozenset(o.code for o in items) for name, items in form.options.items()}
    tables = {str(r.id): r.table_code for r, _ in current}
    bad = set(malformed(table, values, options))
    for column in table.columns:
        held = values.get(column.code)
        if column.type == "reference" and column.via is None and held is not None:
            pointed = table.code if held == ITSELF else tables.get(held)
            if pointed != column.table:
                bad.add(column.code)
    if bad:
        raise HTTPException(422, detail={"code": "compliance.form_values", "columns": sorted(bad)})
    return dict(values)


def _store(
    session: Session,
    member: Member,
    row_id: uuid.UUID,
    cells: Mapping[str, str],
    *,
    removed: bool = False,
) -> None:
    session.add(
        FormRowVersion(
            organization_id=member.organization_id,
            row_id=row_id,
            cells=dict(cells),
            removed=removed,
            recorded_by=member.user_id,
        )
    )
    session.flush()


def _create(
    session: Session,
    member: Member,
    framework_key: str,
    table: str,
    cells: Mapping[str, str],
    *,
    supplier_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
) -> FormRow:
    row = FormRow(
        organization_id=member.organization_id,
        framework_key=framework_key,
        table_code=table,
        supplier_id=supplier_id,
        document_id=document_id,
        created_by=member.user_id,
    )
    session.add(row)
    session.flush()
    _store(session, member, row.id, cells)
    return row


def _audit(
    session: Session, member: Member, action: str, framework_key: str, **metadata: str | int
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="framework",
        target_id=framework_key,
        actor_user_id=member.user_id,
        metadata=metadata,
    )


# --- routes --------------------------------------------------------------------------------


@router.get("")
def read_form(framework_key: str, session: DbSession) -> OfficialForm:
    """The tables, columns and options: the same for every organization."""
    return _form(session, framework_key)


@router.get("/rows")
def read_form_rows(
    framework_key: str, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> FormRecordOut:
    form = _form(session, framework_key)
    org = member.organization_id
    return _record(session, org, form, _current(session, org, framework_key))


@router.post("/rows", status_code=201)
def add_form_row(
    framework_key: str,
    body: NewFormRowIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> FormRecordOut:
    org = member.organization_id
    form = _form(session, framework_key)
    table = next((t for t in form.tables if t.code == body.table), None)
    if table is None:
        raise _error(404, "compliance.form_table_not_found")
    _lock(session, org, framework_key)
    current = _current(session, org, framework_key)
    if len(current) >= MAX_ROWS:
        raise _error(409, "compliance.form_full")
    if table.single and any(r.table_code == table.code for r, _ in current):
        raise _error(409, "compliance.form_single_row")
    cells = _checked(form, table, body.values, current)
    row = _create(session, member, framework_key, table.code, cells)
    _audit(session, member, "form.row_added", framework_key, table=table.code, row=str(row.id))
    return _record(session, org, form, _current(session, org, framework_key))


def _found(current: list[_Current], row_id: uuid.UUID) -> _Current:
    found = next((c for c in current if c[0].id == row_id), None)
    if found is None:
        raise _error(404, "compliance.form_row_not_found")
    return found


@router.put("/rows/{row_id}")
def update_form_row(
    framework_key: str,
    row_id: uuid.UUID,
    body: FormRowChangeIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> FormRecordOut:
    """The whole row, as a new version; saving without a change records nothing."""
    org = member.organization_id
    form = _form(session, framework_key)
    _lock(session, org, framework_key)
    current = _current(session, org, framework_key)
    row, version = _found(current, row_id)
    table = next(t for t in form.tables if t.code == row.table_code)
    cells = _checked(form, table, body.values, current)
    if cells != version.cells:
        if body.version != version.number:
            raise _error(409, "compliance.form_row_changed")
        _store(session, member, row_id, cells)
        _audit(
            session, member, "form.row_updated", framework_key, table=table.code, row=str(row_id)
        )
        current = _current(session, org, framework_key)
    return _record(session, org, form, current)


@router.delete("/rows/{row_id}")
def remove_form_row(
    framework_key: str,
    row_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> FormRecordOut:
    org = member.organization_id
    form = _form(session, framework_key)
    _lock(session, org, framework_key)
    current = _current(session, org, framework_key)
    row, version = _found(current, row_id)
    references = {(t.code, c.code) for t in form.tables for c in t.columns if c.type == "reference"}
    if any(
        value == str(row_id) and (other.table_code, code) in references
        for other, held in current
        if other.id != row_id
        for code, value in held.cells.items()
    ):
        raise _error(409, "compliance.form_row_in_use")
    _store(session, member, row_id, version.cells, removed=True)
    _audit(
        session,
        member,
        "form.row_removed",
        framework_key,
        table=row.table_code,
        row=str(row_id),
    )
    return _record(session, org, form, _current(session, org, framework_key))


@router.post("/bring-in")
def bring_in(
    framework_key: str,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> BroughtInOut:
    """Rows for the suppliers and contracts of the supplier register that have none yet."""
    org = member.organization_id
    form = _form(session, framework_key)
    _lock(session, org, framework_key)
    current = _current(session, org, framework_key)
    options = {name: frozenset(o.code for o in items) for name, items in form.options.items()}
    tables = {t.code: t for t in form.tables}
    held: dict[uuid.UUID, dict[str, uuid.UUID]] = {}  # origin -> table -> row
    by_table: dict[str, list[uuid.UUID]] = {}
    for row, _ in current:
        by_table.setdefault(row.table_code, []).append(row.id)
        origin = row.supplier_id or row.document_id
        if origin is not None:
            held.setdefault(origin, {})[row.table_code] = row.id

    def make(
        rows: list[BroughtRow],
        known: Mapping[str, str],
        supplier: uuid.UUID,
        document: uuid.UUID | None,
    ) -> None:
        origin = document or supplier
        for made in rows:
            cells = {c: known[field] for c, field in made.values.items() if field in known}
            cells |= made.fixed
            for column, target in made.links.items():
                everyone = by_table.get(target, [])
                pointed = (
                    held.get(origin, {}).get(target)
                    or held.get(supplier, {}).get(target)
                    or (everyone[0] if len(everyone) == 1 else None)
                )
                if pointed is not None:
                    cells[column] = str(pointed)
            for column in malformed(tables[made.table], cells, options):
                del cells[column]
            row = _create(
                session,
                member,
                framework_key,
                made.table,
                cells,
                supplier_id=None if document else supplier,
                document_id=document,
            )
            held.setdefault(origin, {})[made.table] = row.id
            by_table.setdefault(made.table, []).append(row.id)

    suppliers = contracts = 0
    for found in current_suppliers(session, org):
        if found.id not in held:
            make(form.bring_in.supplier, {"name": found.name}, found.id, None)
            suppliers += 1
        for contract in found.contracts:
            if contract.id in held:
                continue
            known = {"starts_on": contract.starts_on.isoformat()}
            if contract.expires_on is not None:
                known["expires_on"] = contract.expires_on.isoformat()
            make(form.bring_in.contract, known, found.id, contract.id)
            contracts += 1
        if sum(map(len, by_table.values())) > MAX_ROWS:
            raise _error(409, "compliance.form_full")
    if suppliers or contracts:
        _audit(
            session,
            member,
            "form.brought_in",
            framework_key,
            suppliers=suppliers,
            contracts=contracts,
        )
        current = _current(session, org, framework_key)
    return BroughtInOut(
        **_record(session, org, form, current).model_dump(),
        suppliers=suppliers,
        contracts=contracts,
    )


@router.post("/package", response_class=Response)
def export_form(
    framework_key: str,
    body: FormPackageIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> Response:
    """The file for the authority. Atesta sends it to nobody."""
    form = _form(session, framework_key)
    register = _register(form, _current(session, member.organization_id, framework_key))
    if any(f.blocking for f in register.findings()):
        raise _error(409, "compliance.form_blocked")
    name, content = build(
        register,
        form.package,
        level=body.level,
        reference=body.reference_date,
        created=datetime.now(UTC),
    )
    _audit(
        session,
        member,
        "form.exported",
        framework_key,
        reference_date=body.reference_date.isoformat(),
        level=body.level,
    )
    return Response(
        content,
        media_type="application/zip",
        headers={"content-disposition": f'attachment; filename="{name}"'},
    )
