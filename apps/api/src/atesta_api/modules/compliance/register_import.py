"""The self-assessment from a spreadsheet (spreadsheet-import spec), for any framework (rule 9)."""

from collections.abc import Iterable, Mapping
from datetime import date
from typing import Annotated, Any, cast

from atesta_core.spreadsheet import fold
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from atesta_api.modules.compliance import register
from atesta_api.modules.compliance.imports import (
    IMPORT_BODY,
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
    preview_import,
    template,
    yes_no,
)
from atesta_api.modules.compliance.models import Requirement
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}/import",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)

_REFUSED = {
    "compliance.justification_required": Refusal("justification_required", "justification"),
    "compliance.evidence_not_found": Refusal("evidence_gone"),
    "compliance.not_owner": Refusal("not_owner"),
}


class RegisterTarget:
    kind = "register"
    key_field = "code"

    def __init__(self, session: Session, member: Member, framework_key: str, lang: Locale) -> None:
        self._session, self._member = session, member
        self._framework = register._framework(session, framework_key)
        self._requirements = register._requirements(session, framework_key)
        self._by_code = {r.code: r for r in self._requirements}
        self._by_name = {r.code.casefold(): r.code for r in self._requirements}
        self._recorded = register._assessments(session, member.organization_id, framework_key)
        self._english = lang == "en"
        scale = register.maturity_scale(self._framework)
        levels = [
            Choice(v.key, f"{v.key} {v.en if self._english else v.es}", (v.es, v.en))
            for v in (scale.levels if scale else [])
        ]
        applies, exempt = (
            choice(lang, "applies", "applies"),
            choice(lang, "not_applicable", "not_applicable"),
        )
        blank = choice(lang, "", "undecided")
        states = ("implemented", "partially_implemented", "not_implemented")
        self.fields: list[ImportField] = [
            labelled(lang, "register", "code"),
            labelled(
                lang, "register", "applicability", kind="choice", choices=(applies, exempt, blank)
            ),
            labelled(
                lang,
                "register",
                "implementation",
                kind="choice",
                choices=(
                    *(choice(lang, s, s) for s in states),
                    # "No" in this column is a level; only an explicit "No aplica" exempts.
                    Choice("not_applicable", exempt.label, _explicit(exempt.names)),
                    blank,
                ),
            ),
            labelled(lang, "register", "regularly_reviewed", kind="choice", choices=yes_no(lang)),
            labelled(lang, "register", "justification", max_length=2000, whole=True),
            labelled(lang, "register", "performed_by"),
            labelled(lang, "register", "performed_on", kind="date"),
            labelled(lang, "register", "notes", max_length=2000, whole=True),
        ]
        if levels:
            self.fields.append(
                labelled(lang, "register", "maturity", kind="choice", choices=tuple(levels))
            )

    def _title(self, requirement: Requirement) -> str:
        title = requirement.title_en if self._english else None
        return title or requirement.title_es

    def identify(self, values: Values) -> tuple[str, str]:
        """The code alone, in brackets, or followed by the measure's title."""
        written = str(values["code"]).casefold().strip("[]() ")
        words = written.split()
        first = words[0].strip("[]():.;,-") if words else ""
        code = self._by_name.get(written) or self._by_name.get(first)
        if code is None:
            raise RefusedError(Refusal("measure_unknown", "code"))
        return code, f"{code} {self._title(self._by_code[code])}"

    def current(self, identity: str) -> Values | None:
        found = self._recorded.get(identity)
        if found is None:
            return None
        applies = found.applicability == "applies"
        values: dict[str, Any] = {
            "code": identity,
            "applicability": found.applicability,
            "implementation": found.implementation if applies else None,
            "regularly_reviewed": "yes" if found.regularly_reviewed else "no",
            "justification": found.justification or None,
            "performed_by": found.performed_by or None,
            "performed_on": found.performed_on,
            "notes": found.notes or None,
            "maturity": found.maturity if applies else None,
        }
        return {k: v for k, v in values.items() if v is not None}

    def settle(self, values: Values, current: Values | None) -> Values | None:
        given = dict(values)
        level, decision = given.get("implementation"), given.get("applicability")
        if level == "not_applicable":
            if decision == "applies":
                raise RefusedError(Refusal("contradiction", "implementation"))
            decision = "not_applicable"
        elif level is not None and decision is None:
            decision = "applies"
        # A level written beside "No aplica" is what most sheets leave in every row: it is dropped.
        if decision == "not_applicable":
            given.pop("implementation", None)
            if "maturity" in given:
                raise RefusedError(Refusal("maturity_not_applicable", "maturity"))
        if decision is not None:
            given["applicability"] = decision
        after = {**(current or {"regularly_reviewed": "no"}), **given}
        after["code"] = self.identify(values)[0]
        if after.get("applicability") == "not_applicable":
            after.pop("implementation", None)
            after.pop("maturity", None)
        elif "implementation" not in after:
            if current is None and not set(given) - {"code", "applicability", "performed_by"}:
                return None  # a measure listed and not assessed
            raise RefusedError(Refusal("missing", "implementation"))
        return after

    def check(self, identity: str, values: Values, current: Values | None) -> object:
        recorded = self._recorded.get(identity)
        body = register.AssessmentIn(
            applicability=cast(Any, values["applicability"]),
            implementation=cast(Any, values.get("implementation", "not_implemented")),
            regularly_reviewed=values.get("regularly_reviewed") == "yes",
            justification=str(values.get("justification", "")),
            performed_by=str(values.get("performed_by", "")),
            performed_on=cast(date | None, values.get("performed_on")),
            evidence_statement_ids=recorded.evidence_statement_ids if recorded else [],
            notes=str(values.get("notes", "")),
            maturity=cast(str | None, values.get("maturity")),
        )
        session, org = self._session, self._member.organization_id
        try:
            register.may_assess(session, self._member, self._framework.key, identity)
            differs = register.check_assessment(
                session, org, self._framework, self._by_code[identity], body
            )
        except HTTPException as refused:
            detail = cast(dict[str, str], refused.detail)
            raise RefusedError(_REFUSED.get(detail["code"], Refusal("invalid"))) from None
        return body, differs

    def together(self, items: Mapping[str, Values]) -> dict[str, Refusal]:
        return {}  # no row names another one

    def write(self, identity: str, checked: object, current: Values | None) -> None:
        body, differs = cast(tuple[register.AssessmentIn, bool], checked)
        member = self._member
        register.write_assessment(
            self._session,
            member.organization_id,
            self._by_code[identity],
            body,
            member.user_id,
            differs,
        )

    def existing(self) -> Iterable[tuple[Values, str]]:
        for requirement in self._requirements:
            values = self.current(requirement.code) or {"code": requirement.code}
            yield values, self._title(requirement)


def _explicit(names: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(n for n in names if len(fold(n).split()) > 1 or fold(n) in ("na", "excluida"))


type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]


@router.get("/template.xlsx", response_class=Response)
def register_template(
    framework_key: str,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
    lang: Locale = "es",
) -> Response:
    target = RegisterTarget(session, member, framework_key, lang)
    name = message(lang, "import.template.register_file")
    return Response(
        template(target, lang, message(lang, "import.template.title")),
        media_type=XLSX,
        headers={"content-disposition": f'attachment; filename="{framework_key}-{name}.xlsx"'},
    )


@router.post("/preview", openapi_extra={"requestBody": IMPORT_BODY})
async def preview_register(
    framework_key: str, request: Request, member: Contributor, session: DbSession
) -> ImportPreview:
    def target(lang: Locale) -> Target:
        return RegisterTarget(session, member, framework_key, lang)

    return await preview_import(request, target)


@router.post("/apply", openapi_extra={"requestBody": IMPORT_BODY})
async def apply_register(
    framework_key: str, request: Request, member: Contributor, session: DbSession
) -> ImportResult:
    def target(lang: Locale) -> Target:
        return RegisterTarget(session, member, framework_key, lang)

    return await apply_import(
        request, target, session=session, member=member, audit_target=("framework", framework_key)
    )
