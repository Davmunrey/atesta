"""Public interface of the evidence module. Planned: store_evidence, build_pack."""

import os
import re
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import cast

from fastapi import FastAPI
from sqlalchemy import case, exists, func, insert, or_, select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.api import active_control_keys, control_is_active
from atesta_api.modules.evidence.by_hand import Renewal, renewals
from atesta_api.modules.evidence.links import (
    CredentialLinkError,
    carries_credential,
    refuse_credential_link,
)
from atesta_api.modules.evidence.malware import (
    MALWARE_FOUND,
    PENDING,
    SCAN_RESULTS,
    RecordedScan,
    ScanEvent,
    UploadedFile,
    file_to_scan,
    has_file_scan,
    parse_scan_result,
    record_file_scan,
)
from atesta_api.modules.evidence.models import (
    Evidence,
    EvidenceControl,
    EvidenceFileScan,
    EvidenceRequest,
    EvidenceRequestAnswer,
)
from atesta_api.modules.evidence.schemas import ScanStatus
from atesta_api.modules.evidence.store import (
    EvidenceStore,
    FilesErased,
    LocalEvidenceStore,
    ObjectMissingError,
    ObjectRefusedError,
    S3EvidenceStore,
    StoreUnavailableError,
    erasure_stores,
    store_from_env,
)

_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def install_evidence(app: FastAPI) -> None:
    from atesta_api.modules.evidence.by_hand_routes import router as by_hand_router
    from atesta_api.modules.evidence.files import router as files_router
    from atesta_api.modules.evidence.files_export import router as files_export_router
    from atesta_api.modules.evidence.ingest import router as ingest_router
    from atesta_api.modules.evidence.requests import public_router as request_link_router
    from atesta_api.modules.evidence.requests import router as requests_router
    from atesta_api.modules.evidence.routes import router
    from atesta_api.modules.evidence.token_routes import token_router

    app.include_router(router)
    app.include_router(files_router)
    app.include_router(files_export_router)
    app.include_router(by_hand_router)
    app.include_router(ingest_router)
    app.include_router(token_router)
    app.include_router(requests_router)
    app.include_router(request_link_router)


def wire_evidence(app: FastAPI) -> None:
    """The file store named by the environment; without one, uploads are disabled."""
    app.state.evidence_store = store_from_env(os.environ)


def controls_with_evidence(session: Session, organization_id: uuid.UUID) -> dict[str, datetime]:
    """The controls this organization has evidence for, and when the first was recorded. A file with
    malware is none: nobody can open it."""
    rows = session.execute(
        select(EvidenceControl.control_key, func.min(Evidence.created_at))
        .join(
            Evidence,
            (Evidence.organization_id == EvidenceControl.organization_id)
            & (Evidence.id == EvidenceControl.evidence_id),
        )
        .where(
            EvidenceControl.organization_id == organization_id,
            ~exists().where(
                EvidenceFileScan.organization_id == organization_id,
                EvidenceFileScan.evidence_id == Evidence.id,
                EvidenceFileScan.status == "threats_found",
            ),
        )
        .group_by(EvidenceControl.control_key)
    )
    return {control: first for control, first in rows}


def statements_in_org(
    session: Session, organization_id: uuid.UUID, evidence_ids: Iterable[uuid.UUID]
) -> set[uuid.UUID]:
    """The given evidence ids that are statements of this organization (requirement register)."""
    ids = set(evidence_ids)
    if not ids:
        return set()
    from atesta_api.modules.evidence.models import EvidenceStatement

    rows = session.scalars(
        select(EvidenceStatement.evidence_id).where(
            EvidenceStatement.organization_id == organization_id,
            EvidenceStatement.evidence_id.in_(ids),
        )
    )
    return set(rows)


@dataclass(frozen=True, slots=True)
class EvidenceView:
    """One piece of evidence as an auditor reads it (auditor-dossier spec): a written statement, or
    an uploaded document with its file name, hash and malware scan."""

    title: str
    statement: str | None
    reference_url: str | None
    collected_at: datetime
    source_type: str
    file_name: str | None
    sha256: str | None
    scan_status: ScanStatus | None
    author: uuid.UUID | None  # None: a tool sent it


@dataclass(frozen=True, slots=True)
class ControlEvidence:
    """The newest evidence of one control, and how much it has in all."""

    total: int
    items: list[EvidenceView]


def evidence_by_control(
    session: Session, organization_id: uuid.UUID, control_keys: Iterable[str], limit: int = 20
) -> dict[str, ControlEvidence]:
    """The statements and uploaded documents linked to each control, at most `limit` of each."""
    from atesta_api.modules.evidence.models import EvidenceFileScan, EvidenceStatement

    keys = set(control_keys)
    if not keys:
        return {}
    rows = session.execute(
        select(EvidenceControl.control_key, Evidence, EvidenceStatement, EvidenceFileScan.status)
        .join(
            Evidence,
            (Evidence.organization_id == EvidenceControl.organization_id)
            & (Evidence.id == EvidenceControl.evidence_id),
        )
        .outerjoin(
            EvidenceStatement,
            (EvidenceStatement.organization_id == Evidence.organization_id)
            & (EvidenceStatement.evidence_id == Evidence.id),
        )
        .outerjoin(
            EvidenceFileScan,
            (EvidenceFileScan.organization_id == Evidence.organization_id)
            & (EvidenceFileScan.evidence_id == Evidence.id),
        )
        .where(
            EvidenceControl.organization_id == organization_id,
            EvidenceControl.control_key.in_(keys),
            or_(EvidenceStatement.evidence_id.is_not(None), Evidence.source_type == "upload"),
        )
        .order_by(EvidenceControl.control_key, Evidence.collected_at.desc(), Evidence.id)
    )
    totals: Counter[str] = Counter()
    out: dict[str, list[EvidenceView]] = {}
    for key, evidence, statement, status in rows:
        totals[key] += 1
        found = out.setdefault(key, [])
        if len(found) >= limit:
            continue
        file_key = evidence.storage_key if evidence.source_type == "upload" else None
        found.append(
            EvidenceView(
                title=evidence.title,
                statement=statement.statement if statement else None,
                reference_url=statement.reference_url if statement else None,
                collected_at=evidence.collected_at,
                source_type=evidence.source_type,
                file_name=file_key.rsplit("/", 1)[1] if file_key else None,
                sha256=evidence.sha256 if file_key else None,
                scan_status=cast(ScanStatus, status or PENDING) if file_key else None,
                author=None if evidence.source_type == "api" else evidence.created_by,
            )
        )
    return {key: ControlEvidence(totals[key], items) for key, items in out.items()}


@dataclass(frozen=True, slots=True)
class PieceView:
    """When a piece of evidence is from, who added it and whether there is anything to open
    (audit-rehearsal spec). Never its content."""

    collected_at: datetime
    author: uuid.UUID | None  # None: a scan, or a tool sent it
    opens: bool  # a link, a file that can be downloaded or a scan; a statement alone does not


def pieces_by_control(
    session: Session, organization_id: uuid.UUID, control_keys: Iterable[str]
) -> dict[str, dict[uuid.UUID, PieceView]]:
    """Every usable piece of each control, by its id."""
    keys = set(control_keys)
    if not keys:
        return {}
    links = session.execute(
        select(EvidenceControl.control_key, EvidenceControl.evidence_id).where(
            EvidenceControl.organization_id == organization_id,
            EvidenceControl.control_key.in_(keys),
        )
    ).all()
    pieces = pieces_by_id(session, organization_id, {evidence_id for _, evidence_id in links})
    out: dict[str, dict[uuid.UUID, PieceView]] = {}
    for key, evidence_id in links:
        if evidence_id in pieces:
            out.setdefault(key, {})[evidence_id] = pieces[evidence_id]
    return out


def pieces_by_id(
    session: Session, organization_id: uuid.UUID, evidence_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, PieceView]:
    """The usable ones. A file with malware is none: nobody can open it."""
    from atesta_api.modules.evidence.models import EvidenceStatement

    rows = session.execute(
        select(
            Evidence.id,
            Evidence.collected_at,
            case((Evidence.source_type != "api", Evidence.created_by)),
            EvidenceStatement.reference_url.is_not(None)
            | (Evidence.source_type != "upload") & Evidence.storage_key.is_not(None)
            # The download serves these two only; `not_scanned` is the development store's.
            | EvidenceFileScan.status.in_(("no_threats_found", "not_scanned")),
        )
        .outerjoin(
            EvidenceStatement,
            (EvidenceStatement.organization_id == Evidence.organization_id)
            & (EvidenceStatement.evidence_id == Evidence.id),
        )
        .outerjoin(
            EvidenceFileScan,
            (EvidenceFileScan.organization_id == Evidence.organization_id)
            & (EvidenceFileScan.evidence_id == Evidence.id),
        )
        .where(
            Evidence.organization_id == organization_id,
            Evidence.id.in_(set(evidence_ids)),
            EvidenceFileScan.status.is_distinct_from("threats_found"),
        )
    )
    return {
        i: PieceView(collected_at, author, bool(opens)) for i, collected_at, author, opens in rows
    }


@dataclass(frozen=True, slots=True)
class CitedEvidence:
    """An evidence item a manual review cites (manual-control-review spec, #262)."""

    id: uuid.UUID
    title: str
    kind: str
    collected_at: datetime


def cited_evidence(
    session: Session,
    organization_id: uuid.UUID,
    evidence_ids: Iterable[uuid.UUID],
    control_key: str | None = None,
) -> dict[uuid.UUID, CitedEvidence]:
    """The given ids that are evidence of this org, linked to `control_key` when one is given."""
    ids = set(evidence_ids)
    if not ids:
        return {}
    query = select(Evidence).where(
        Evidence.organization_id == organization_id, Evidence.id.in_(ids)
    )
    if control_key is not None:
        query = query.where(
            select(EvidenceControl.evidence_id)
            .where(
                EvidenceControl.organization_id == Evidence.organization_id,
                EvidenceControl.evidence_id == Evidence.id,
                EvidenceControl.control_key == control_key,
            )
            .exists()
        )
    return {
        row.id: CitedEvidence(row.id, row.title, row.kind, row.collected_at)
        for row in session.scalars(query)
    }


@dataclass(frozen=True, slots=True)
class WaitingRequest:
    """Evidence asked for through a link that somebody has to look at (evidence-requests spec)."""

    id: uuid.UUID
    title: str
    unanswered_since: date | None  # its date passed with no answer; None: an answer to decide on
    asked_by: uuid.UUID


def waiting_requests(
    session: Session, organization_id: uuid.UUID, today: date
) -> list[WaitingRequest]:
    rows = session.execute(
        select(EvidenceRequest, EvidenceRequestAnswer.id)
        .outerjoin(
            EvidenceRequestAnswer,
            (EvidenceRequestAnswer.organization_id == EvidenceRequest.organization_id)
            & (EvidenceRequestAnswer.request_id == EvidenceRequest.id),
        )
        .where(
            EvidenceRequest.organization_id == organization_id,
            EvidenceRequest.outcome.is_(None),
            or_(EvidenceRequestAnswer.id.is_not(None), EvidenceRequest.expires_on < today),
        )
        .order_by(EvidenceRequest.expires_on, EvidenceRequest.id)
    )
    return [
        WaitingRequest(r.id, r.title, None if answer else r.expires_on, r.created_by)
        for r, answer in rows
    ]


def evidence_count(session: Session, organization_id: uuid.UUID) -> int:
    """Count tenant records without loading document contents or storage metadata."""
    return session.execute(
        select(func.count())
        .select_from(Evidence)
        .where(Evidence.organization_id == organization_id)
    ).scalar_one()


def storage_key_for(organization_id: uuid.UUID, evidence_id: uuid.UUID, filename: str) -> str:
    """Server-built S3 key under the tenant prefix (ADR-004). Never accept a client key."""
    name = _UNSAFE.sub("_", filename).strip("._") or "file"
    return f"{organization_id}/evidence/{evidence_id}/{name[:120]}"


def link_evidence(
    session: Session, organization_id: uuid.UUID, evidence_id: uuid.UUID, control_key: str
) -> None:
    """Link evidence to an active control; the control key is checked through compliance.api."""
    if not control_is_active(session, control_key):
        raise ValueError(f"unknown or retired control: {control_key}")
    session.add(
        EvidenceControl(
            organization_id=organization_id, evidence_id=evidence_id, control_key=control_key
        )
    )
    session.flush()


def record_attestation(
    session: Session,
    *,
    organization_id: uuid.UUID,
    author: uuid.UUID,
    control_key: str,
    title: str,
    statement: str,
    reference_url: str | None = None,
    source_type: str = "user",
    source_id: uuid.UUID | None = None,
    more_controls: Iterable[str] = (),
) -> uuid.UUID:
    """A statement written by a recorded routine (recorded-routines spec) or an API token
    (evidence-ingestion-api spec, source "api" naming the token). It is linked to the control
    when the control is active in the catalog; the statement itself is always kept. A policy may
    evidence several controls, so `more_controls` are linked under the same rule.

    A reference link that carries a credential is refused before anything is written (#256):
    callers validate their input, this is the last barrier."""
    import hashlib
    import json

    if reference_url is not None and carries_credential(reference_url):
        raise CredentialLinkError("the link carries a signature or a token")

    from atesta_api.modules.evidence.models import EvidenceStatement

    evidence_id = uuid.uuid4()
    session.add(
        Evidence(
            id=evidence_id,
            organization_id=organization_id,
            kind="attestation",
            title=title[:200],
            source_type=source_type,
            source_id=source_id,
            created_by=author,
            collected_at=datetime.now().astimezone(),
        )
    )
    session.flush()
    payload = {
        "control": control_key,
        "title": title,
        "statement": statement,
        "author": str(author),
    }
    session.add(
        EvidenceStatement(
            organization_id=organization_id,
            evidence_id=evidence_id,
            submission_id=uuid.uuid4(),
            payload_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
            statement=statement,
            reference_url=reference_url,
        )
    )
    for key in dict.fromkeys((control_key, *more_controls)):
        if control_is_active(session, key):
            session.add(
                EvidenceControl(
                    organization_id=organization_id, evidence_id=evidence_id, control_key=key
                )
            )
    session.flush()
    return evidence_id


@dataclass(frozen=True, slots=True)
class ScanOutputFile:
    storage_key: str  # under <org_id>/scans/<scan_id>/attempt-<n>/out/, checked by the table
    sha256: str
    size_bytes: int
    media_type: str


def register_scan_output(
    session: Session,
    *,
    organization_id: uuid.UUID,
    scan_id: uuid.UUID,
    files: Sequence[ScanOutputFile],
    control_keys: Iterable[str],
    collected_at: datetime,
) -> list[uuid.UUID]:
    """Scan output files as evidence, each linked to every given control (active ones only)."""
    keys = set(control_keys)
    unknown = keys - active_control_keys(session, keys)
    if unknown:
        raise ValueError(f"unknown or retired controls: {sorted(unknown)}")
    ids = [uuid.uuid4() for _ in files]
    if not files:
        return ids
    session.execute(
        insert(Evidence),
        [
            {
                "id": evidence_id,
                "organization_id": organization_id,
                "kind": "scan_output",
                "title": f.storage_key.rsplit("/", 1)[1],
                "storage_key": f.storage_key,
                "sha256": f.sha256,
                "media_type": f.media_type,
                "size_bytes": f.size_bytes,
                "source_type": "scan",
                "source_id": scan_id,
                "collected_at": collected_at,
            }
            for evidence_id, f in zip(ids, files, strict=True)
        ],
    )
    links = [
        {"organization_id": organization_id, "evidence_id": evidence_id, "control_key": key}
        for evidence_id in ids
        for key in sorted(keys)
    ]
    if links:
        session.execute(insert(EvidenceControl), links)
    return ids


__all__ = [
    "CredentialLinkError",
    "EvidenceStore",
    "FilesErased",
    "LocalEvidenceStore",
    "MALWARE_FOUND",
    "ObjectMissingError",
    "ObjectRefusedError",
    "RecordedScan",
    "Renewal",
    "SCAN_RESULTS",
    "ScanEvent",
    "ScanStatus",
    "S3EvidenceStore",
    "StoreUnavailableError",
    "UploadedFile",
    "carries_credential",
    "erasure_stores",
    "file_to_scan",
    "has_file_scan",
    "parse_scan_result",
    "record_attestation",
    "record_file_scan",
    "refuse_credential_link",
    "renewals",
    "store_from_env",
    "wire_evidence",
]
