"""The supplier list from a spreadsheet (spreadsheet-import spec)."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Annotated, Any, cast

from atesta_core.spreadsheet import fold
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from atesta_api.modules.compliance import suppliers
from atesta_api.modules.compliance.imports import (
    IMPORT_BODY,
    UPLOAD_BYTES,
    XLSX,
    Choice,
    ImportField,
    ImportPreview,
    ImportResult,
    Refusal,
    RefusedError,
    Target,
    Values,
    apply_import,
    choice,
    labelled,
    names_of,
    preview_import,
    template,
    yes_no,
)
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import message
from atesta_api.platform.limits import reads_up_to

router = APIRouter(prefix="/api/v1/orgs/{org_id}/suppliers/import", tags=["compliance"])

_YES_NO = ("cloud", "personal_data")
_PERIODS = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "yearly": 12, "two_yearly": 24}


def _identity(name: str) -> str:
    return fold(name) or name


class SupplierTarget:
    kind = "suppliers"
    key_field = "name"

    def __init__(self, session: Session, member: Member) -> None:
        self._session, self._member = session, member
        self._recorded: dict[str, list[suppliers._Row]] = defaultdict(list)
        for row in suppliers._rows(session, member.organization_id):
            self._recorded[_identity(row.profile.name)].append(row)
        levels = tuple(choice(k, k) for k in ("low", "important", "critical"))
        periods = tuple(
            Choice(str(months), str(months), names_of("values", key))
            for key, months in _PERIODS.items()
        )

        def spec(key: str, **more: Any) -> ImportField:
            return labelled("supplier", key, **more)

        self.fields: list[ImportField] = [
            spec("name"),
            spec("service", required=True, max_length=500),
            spec("criticality", kind="choice", choices=levels, required=True),
            *(spec(k, kind="choice", choices=yes_no(), required=True) for k in _YES_NO),
            spec("data_location"),
            spec("subcontractors", max_length=1000),
            spec("security_contact", max_length=320),
            spec("review_months", kind="number", bounds=(1, 36), choices=periods, required=True),
            spec("ended_on", kind="date", past=True),
        ]

    def identify(self, values: Values) -> tuple[str, str]:
        name = str(values["name"])
        same = self._recorded.get(_identity(name), [])
        if len(same) > 1:
            raise RefusedError(Refusal("supplier_ambiguous", "name"))
        return _identity(name), same[0].profile.name if same else name

    def current(self, identity: str) -> Values | None:
        same = self._recorded.get(identity)
        return self._values(same[0]) if same else None

    @staticmethod
    def _values(row: suppliers._Row) -> Values:
        out: Values = {}
        for key in suppliers._PROFILE:
            value = getattr(row.profile, key)
            if key in _YES_NO:
                out[key] = "yes" if value else "no"
            elif value not in (None, ""):
                out[key] = value
        return out

    def settle(self, values: Values, current: Values | None) -> Values | None:
        # A match keeps the name it has: the file may write it with other capitals.
        return values if current is None else {**current, **values, "name": current["name"]}

    def check(self, identity: str, values: Values, current: Values | None) -> object:
        fields: dict[str, Any] = {**values, **{k: values[k] == "yes" for k in _YES_NO}}
        fields["ended_on"] = cast(date | None, values.get("ended_on"))
        try:
            return suppliers.SupplierIn.model_validate(fields)
        except ValidationError as refused:
            named = {str(e["loc"][0]) for e in refused.errors() if e["loc"]}
            raise RefusedError(*(Refusal("invalid", n) for n in sorted(named))) from None

    def together(self, items: Mapping[str, Values]) -> dict[str, Refusal]:
        return {}  # no row names another one

    def write(self, identity: str, checked: object, current: Values | None) -> None:
        body = cast(suppliers.SupplierIn, checked)
        if current is None:
            suppliers.record_new(self._session, self._member, body)
        else:
            suppliers.record_change(self._session, self._member, self._recorded[identity][0], body)

    def existing(self) -> Iterable[tuple[Values, str]]:
        for same in self._recorded.values():
            for row in same:
                yield self._values(row), ""


type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]


@router.get("/template.xlsx", response_class=Response)
def supplier_template(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> Response:
    name = message("import.template.supplier_file")
    return Response(
        template(SupplierTarget(session, member)),
        media_type=XLSX,
        headers={"content-disposition": f'attachment; filename="{name}.xlsx"'},
    )


@router.post("/preview", openapi_extra={"requestBody": IMPORT_BODY})
@reads_up_to(UPLOAD_BYTES)
async def preview_suppliers(
    request: Request, member: Contributor, session: DbSession
) -> ImportPreview:
    def target() -> Target:
        return SupplierTarget(session, member)

    return await preview_import(request, target)


@router.post("/apply", openapi_extra={"requestBody": IMPORT_BODY})
@reads_up_to(UPLOAD_BYTES)
async def apply_suppliers(
    request: Request, member: Contributor, session: DbSession
) -> ImportResult:
    def target() -> Target:
        return SupplierTarget(session, member)

    return await apply_import(
        request,
        target,
        session=session,
        member=member,
        audit_target=("organization", str(member.organization_id)),
    )
