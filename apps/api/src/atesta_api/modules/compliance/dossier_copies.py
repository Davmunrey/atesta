"""Verifiable copies of a dossier (verifiable-dossier spec, #726; ADR-021).

A copy is a signed file that a third party checks in their own browser, with no account. It holds
what the dossier page shows, through a closed list of fields, and nothing that the page leaves
out: the dossier's own answer carries ids of people, internal notes and links. The copy is not kept.
"""

import hashlib
import json
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from atesta_api.modules.compliance.copy_keys import copy_keys
from atesta_api.modules.compliance.dossier import Dossier, build_dossier
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.identity.api import (
    Member,
    Role,
    organization_profile,
    prepared_by,
    require_member,
    require_role,
)
from atesta_api.platform.audit import AuditEvent, record
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}/dossier/copies",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)
public_router = APIRouter(tags=["compliance"])

FORMAT = 1  # the check page reads every format for good; see the spec before changing it
ISSUED = "framework.copy_issued"
LISTED = 20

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


class SignedCopy(BaseModel):
    """A flattened JSON Web Signature (RFC 7515, 7.2.2): the file itself."""

    payload: str
    protected: str
    signature: str


class CopySummary(BaseModel):
    issued_at: datetime
    contents: Contents
    sha256: str  # of the signed payload: the copy's fingerprint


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


@router.post("", status_code=201)
def issue_copy(
    framework_key: str,
    body: CopyIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CopyOut:
    key = copy_keys().signing
    if key is None:
        raise HTTPException(503, detail={"code": "dossier.copies_unavailable"})
    org = member.organization_id
    dossier = build_dossier(framework_key, member, session)
    payload = json.dumps(
        {
            "format": FORMAT,
            "contents": body.contents,
            "organization": organization_profile(session, org).name,
            "prepared_by": prepared_by(session, org),
            "dossier": shown(dossier, body.contents),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    fingerprint = hashlib.sha256(payload).hexdigest()
    signed, protected, signature = key.sign(payload)
    record(
        session,
        organization_id=org,
        action=ISSUED,
        target_type="framework",
        target_id=framework_key,
        actor_user_id=member.user_id,
        metadata={"contents": body.contents, "sha256": fingerprint},
    )
    return CopyOut(
        issued_at=dossier.generated_at,
        contents=body.contents,
        sha256=fingerprint,
        file=SignedCopy(payload=signed, protected=protected, signature=signature),
    )


@router.get("")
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
