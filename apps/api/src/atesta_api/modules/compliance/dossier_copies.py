"""Verifiable copies of a dossier (verifiable-dossier spec, #726; ADR-021).

A copy is a signed file that a third party checks in their own browser, with no account. It holds
what the dossier page shows, through a closed list of fields, and nothing that the page leaves
out: the dossier's own answer carries ids of people, internal notes and links. The copy is not kept.
With the documents that it lists it is the auditor's package (auditor-package spec, #872).
"""

import hashlib
import json
from datetime import datetime
from typing import Annotated, Any, Literal

from atesta_core.dates import local_day
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.copy_keys import copy_keys
from atesta_api.modules.compliance.dossier import Dossier, DossierMonths, build_dossier
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.evidence.api import documents_zip, evidence_store
from atesta_api.modules.identity.api import (
    CurrentCaller,
    Member,
    Role,
    member_read,
    organization_profile,
    prepared_by,
    require_member,
    require_role,
    require_writer,
)
from atesta_api.platform.audit import AuditEvent, record
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}/dossier",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)
public_router = APIRouter(tags=["compliance"])

FORMAT = 1  # the check page reads every format for good; see the spec before changing it
ISSUED = "framework.copy_issued"
LISTED = 20
COPY_FILE = "verifiable-copy.json"  # the check page looks for this name inside the ZIP

type Contents = Literal["complete", "applicability"]
type Fields = dict[Any, Any] | bool  # the shape of Pydantic's `include`


def _each(*names: str, **nested: Fields) -> dict[Any, Any]:
    """These fields of every item of a list."""
    return {"__all__": _of(*names, **nested)}


def _of(*names: str, **nested: Fields) -> dict[Any, Any]:
    return {**dict.fromkeys(names, True), **nested}


_IDENTITY = _of(
    "framework_key",
    "framework_name",
    "framework_version",
    "framework_status",
    "catalog_version",
    "generated_at",
)
_COUNTS = _of(
    "total",
    "to_confirm",
    "assessed",
    "implemented",
    "partial",
    "not_implemented",
    "not_applicable",
    "overdue",
)
_APPLICABILITY = _each("code", "title_es", "decision", "implementation", "justification")
_REVIEW = _of("status", "reviewed_at", "valid_until", "expired", "rationale")
_CONTROL = _of(
    "key",
    "title_es",
    "title_en",
    "manual",
    "observed_status",
    "observed_at",
    "reviewed_by",
    "evidence",
    "evidence_total",
    review={**_REVIEW, "evidence": _each("title")},
    readings=True,
)
_ROUTINES = _of(
    policies=_each(
        "id", "title", "next_review_on", latest=_of("version", "approver_name", "approved_on")
    ),
    access_reviews=_each(
        "id",
        "title",
        "system",
        "total",
        "keep",
        "revoke",
        "closed_at",
        "removed",
        "kept_after_all",
        "removals_pending",
        "removals_read",
        "removals_contradicted",
    ),
    trainings=_each("id", "title", "acknowledged", "completed", "closed_at"),
    incidents=_each("id", "title", "aware_at", "closed_at"),
    suppliers=_each(
        "id",
        "name",
        "service",
        "criticality",
        "contracts",
        "certificates",
        "expired",
        "next_review_on",
        last_review=_of("reviewed_on", "outcome"),
    ),
    audits=_each(
        "id",
        "title",
        "scope",
        "planned_on",
        "major",
        "minor",
        "observations",
        "without_action",
        report=_of("finished_on", "auditor", "independence", "conclusion"),
    ),
    continuity=_each(
        "id",
        "name",
        "purpose",
        "rto_minutes",
        "rpo_minutes",
        approval=_of("approver_name", "approved_on"),
        last_test=_of("tested_on", "outcome", "recovery_minutes", "data_loss_minutes"),
    ),
    risks=_each(
        "id",
        "title",
        "category",
        "above_appetite",
        evaluation=_of("treatment", "evaluated_on", "review_on"),
    ),
    risk_analyses=_each(
        "id",
        "title",
        "method_name",
        "threats",
        acceptance=_of("approver_name", "accepted_on", "review_on"),
    ),
    processing_activities=_each("id", "name", "role", "purpose", "missing", impact=_of("state")),
    privacy_requests=_each("id", "reference", "late", "received_on", "answered_on", "due_on"),
    objectives=_each(
        "id",
        "title",
        "indicator",
        "unit",
        "target",
        "direction",
        "last",
        "due_on",
        "on_target",
        "outcome",
    ),
    meetings=_each(
        "id", "title", "held_on", "decisions", approval=_of("approver_name", "approved_on")
    ),
)
# What the dossier page shows, field by field: a field added to the page is added here, and a test
# in the web fails until it is.
SHOWN: dict[Contents, dict[str, Any]] = {
    "complete": {
        **_IDENTITY,
        "period": True,
        "summary": _of(
            "routines",
            "review_overlap",
            counts=_COUNTS,
            review=_of("reviewer_name", "reviewer_role", "reviewed_on", "conclusions"),
            corrective_actions=_each(
                "id", "title", "status", "requirement_code", "due_on", history={0: _of("note")}
            ),
        ),
        "applicability": _APPLICABILITY,
        "groups_es": True,
        "requirements": _each(
            "code",
            "title_es",
            "title_en",
            "decision",
            "implementation",
            "assessed_by",
            "assessed_at",
            "has_evidence",
            "one_person",
            "old_evidence",
            "expected_evidence",
            controls={"__all__": _CONTROL},
        ),
        "routines": _ROUTINES,
        "samples": _each(
            "id",
            "title",
            "created_at",
            "method",
            "seed",
            "population",
            measures=_each("code", "state"),
        ),
    },
    "applicability": {
        **_IDENTITY,
        "summary": _of(counts=_COUNTS),
        "applicability": _APPLICABILITY,
    },
}


def shown(dossier: Dossier, contents: Contents) -> dict[str, Any]:
    fields = dossier.model_dump(mode="json", include=SHOWN[contents])
    for action in fields["summary"].get("corrective_actions", []):
        if action["status"] == "open":  # the page shows how an action ended, never its notes
            action["history"] = []
    return fields


class CopyIn(BaseModel):
    contents: Contents
    months: DossierMonths = DossierMonths.YEAR  # the period of a complete one


class SignedCopy(BaseModel):
    """A flattened JSON Web Signature (RFC 7515, 7.2.2): the file itself."""

    payload: str
    protected: str
    signature: str


class CopySummary(BaseModel):
    issued_at: datetime
    contents: Contents
    sha256: str  # of the signed payload: the copy's fingerprint
    documents: int | None = None  # that went with it in one file; None: the copy alone


class CopyOut(CopySummary):
    file: SignedCopy


class CopiesOut(BaseModel):
    available: bool  # False where this installation has no signing key
    copies: list[CopySummary]  # the newest ones


class CopyKey(BaseModel):
    """A public JSON Web Key (RFC 7517)."""

    kty: Literal["EC"] = "EC"
    crv: Literal["P-256"] = "P-256"
    alg: Literal["ES256"] = "ES256"
    use: Literal["sig"] = "sig"
    kid: str
    x: str
    y: str


class CopyKeySet(BaseModel):
    keys: list[CopyKey]


def _signed(
    framework_key: str, member: Member, session: Session, contents: Contents, months: DossierMonths
) -> tuple[CopyOut, dict[str, Any]]:
    """The copy, and what it holds of the dossier."""
    key = copy_keys().signing
    if key is None:
        raise HTTPException(503, detail={"code": "dossier.copies_unavailable"})
    org = member.organization_id
    dossier = build_dossier(framework_key, member, session, months)
    held = shown(dossier, contents)
    payload = json.dumps(
        {
            "format": FORMAT,
            "contents": contents,
            "organization": organization_profile(session, org).name,
            "prepared_by": prepared_by(session, org),
            "dossier": held,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    signed, protected, signature = key.sign(payload)
    copy = CopyOut(
        issued_at=dossier.generated_at,
        contents=contents,
        sha256=hashlib.sha256(payload).hexdigest(),
        file=SignedCopy(payload=signed, protected=protected, signature=signature),
    )
    return copy, held


def _record(session: Session, framework_key: str, member: Member, copy: CopySummary) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=ISSUED,
        target_type="framework",
        target_id=framework_key,
        actor_user_id=member.user_id,
        metadata=copy.model_dump(include={"contents", "sha256", "documents"}, exclude_none=True),
    )


@router.post("/copies", status_code=201)
def issue_copy(
    framework_key: str,
    body: CopyIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CopyOut:
    copy, _ = _signed(framework_key, member, session, body.contents, body.months)
    _record(session, framework_key, member, copy)
    return copy


@router.get("/package", response_class=StreamingResponse)
def auditor_package(
    request: Request,
    framework_key: str,
    caller: CurrentCaller,
    member: Annotated[Member, Depends(require_writer(Role.ADMIN))],
    session: DbSession,
    months: Annotated[DossierMonths, Query()] = DossierMonths.YEAR,
) -> StreamingResponse:
    """A complete copy and the documents it lists, in one ZIP (auditor-package spec)."""
    if request.headers.get("sec-fetch-site") == "cross-site":
        # It issues a copy, so a link on somebody else's page does not start it.
        raise HTTPException(403, detail={"code": "auth.bad_origin"})
    store = evidence_store(request)
    if store is None:
        raise HTTPException(503, detail={"code": "evidence.storage_unavailable"})
    copy, held = _signed(framework_key, member, session, "complete", months)
    listed = {
        piece["sha256"]
        for measure in held["requirements"]
        for control in measure["controls"]
        for piece in control["evidence"]
        if piece["file_name"] is not None and piece["sha256"] is not None
    }

    def still_allowed() -> None:
        with member_read(caller.sub, caller.user_id, member.organization_id, minimum=Role.ADMIN):
            pass

    def issued(audit: Session, documents: int) -> None:
        summary = copy.model_copy(update={"documents": documents})
        _record(audit, framework_key, member, summary)

    return documents_zip(
        session,
        store,
        member,
        listed,
        name=f"grulla-dossier-{framework_key}-{local_day(copy.issued_at):%Y%m%d}",
        first=(COPY_FILE, copy.file.model_dump_json().encode()),
        still_allowed=still_allowed,
        issued=issued,
    )


@router.get("/copies")
def issued_copies(
    framework_key: str, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> CopiesOut:
    """What was issued, from the audit log: a member can tell whether a copy is one of theirs."""
    events = session.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.organization_id == member.organization_id,
            AuditEvent.action == ISSUED,
            AuditEvent.target_id == framework_key,
        )
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id)
        .limit(LISTED)
    )
    return CopiesOut(
        available=copy_keys().signing is not None,
        copies=[
            CopySummary.model_validate({"issued_at": e.occurred_at, **e.details}) for e in events
        ],
    )


@public_router.get("/api/v1/dossier-copy-keys")
def dossier_copy_keys() -> CopyKeySet:
    """The public keys that check a copy. About no customer, so it needs no session."""
    return CopyKeySet(keys=[CopyKey(kid=k.kid, x=k.x, y=k.y) for k in copy_keys().public])
