"""Every uploaded evidence file of an organization, in one ZIP (organization-closure spec, #705).

Owners only: it is how a customer takes the files before they are erased. Each file passes the
same checks as a single download. One that does not is left out, and `files.json`, the last entry,
says why. The ZIP is built while it is sent, after the request's transaction has ended: a long
download holds no database connection, and a slow one holds a file on disk, not in memory.
The auditor's package (auditor-package spec, #872) sends the documents of one dossier the same way.
"""

import io
import json
import tempfile
import uuid
import zipfile
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import chain
from typing import IO, Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.evidence.files import (
    TamperedFileError,
    evidence_store,
    read_verified,
    record_integrity_failure,
    record_refused_download,
    refused_detail,
)
from atesta_api.modules.evidence.malware import PENDING
from atesta_api.modules.evidence.models import Evidence, EvidenceFileScan
from atesta_api.modules.evidence.store import (
    EvidenceStore,
    ObjectRefusedError,
    StoreUnavailableError,
)
from atesta_api.modules.identity.api import (
    ContextReason,
    CurrentCaller,
    Member,
    Role,
    enter_org_context,
    member_read,
    require_role,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession, transaction

FORMAT = "grulla-files-export/1"
MALWARE = "evidence.file_malware_found"  # as a single download answers
_CHUNK = 1024 * 1024
router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["evidence"])


@dataclass(frozen=True, slots=True)
class _File:
    id: uuid.UUID
    title: str
    path: str  # in the ZIP
    created_at: datetime
    key: str
    size: int
    sha256: str
    version: str | None
    left_out: str | None  # the code that a single download would answer


class _Sent(io.RawIOBase):
    """Where the ZIP is written: it cannot seek, and hands over what it holds."""

    def __init__(self) -> None:
        self._held = bytearray()

    def writable(self) -> bool:
        return True

    def write(self, data: object) -> int:
        view = memoryview(data)  # type: ignore[arg-type]  # zipfile writes bytes
        self._held += view
        return view.nbytes

    def take(self) -> bytes:
        held = bytes(self._held)
        self._held.clear()
        return held


def _verified(store: EvidenceStore, file: _File) -> IO[bytes]:
    """The checked file, on disk: memory is free again before the client takes a byte."""
    spooled = tempfile.TemporaryFile()  # noqa: SIM115 - the caller closes it
    spooled.write(read_verified(store, file.key, file.size, file.sha256, file.version))
    spooled.seek(0)
    return spooled


def _zip(
    store: EvidenceStore,
    files: list[_File],
    org: uuid.UUID,
    user: uuid.UUID,
    still_allowed: Callable[[], None],
    first: tuple[str, bytes] | None = None,
    last: Callable[[list[dict[str, object]]], tuple[str, bytes]] | None = None,
    once: bool = False,
) -> Iterator[bytes]:
    """The request checks its caller before the first file. Each later part checks again. With
    `once`, a document uploaded several times goes in one time: the first that can be read."""
    sent = _Sent()
    listed: list[dict[str, object]] = []
    included = refused = read = 0
    held: set[str] = set()
    with zipfile.ZipFile(sent, "w", zipfile.ZIP_DEFLATED) as archive:
        if first:
            archive.writestr(*first)
        for file in files:
            if once and file.sha256 in held:
                continue
            left_out = file.left_out
            if left_out is None:
                if read:
                    still_allowed()
                read += 1
                try:
                    stored = _verified(store, file)
                except ObjectRefusedError:  # the others can still be taken
                    refused += 1
                    left_out = "evidence.storage_unavailable"
                    with transaction() as session:
                        enter_org_context(session, org, ContextReason.MEMBERSHIP)
                        record_refused_download(session, org, file.id, user, "not_readable")
                except TamperedFileError as error:
                    left_out = "evidence.file_integrity_failed"
                    with transaction() as session:
                        enter_org_context(session, org, ContextReason.MEMBERSHIP)
                        record_integrity_failure(session, org, file.id, user, error.reason)
                else:
                    included += 1
                    held.add(file.sha256)
                    stamp = file.created_at.astimezone(UTC).timetuple()[:6]
                    info = zipfile.ZipInfo(file.path, date_time=stamp)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with stored, archive.open(info, "w") as entry:
                        while piece := stored.read(_CHUNK):
                            entry.write(piece)
                            yield sent.take()
            listed.append(
                {
                    "evidence_id": str(file.id),
                    "title": file.title,
                    "sha256": file.sha256,
                    "size_bytes": file.size,
                    "path": file.path if left_out is None else None,
                    "left_out": left_out,
                }
            )
            if included:
                yield sent.take()
        if refused and not included:  # nothing is sent yet: an outage, not a ZIP without files
            raise StoreUnavailableError("every object refused")
        if read:
            still_allowed()
        if last:
            archive.writestr(*last(listed))
    yield sent.take()


def _contents(listed: list[dict[str, object]]) -> tuple[str, bytes]:
    contents = {
        "format": FORMAT,
        "exported_at": datetime.now(UTC).isoformat(),
        "files": listed,
    }
    return "files.json", json.dumps(contents, ensure_ascii=False, indent=1).encode()


def _uploads(
    session: Session,
    org: uuid.UUID,
    store: EvidenceStore,
    path: Callable[[Evidence, str], str],
    sha256s: Collection[str] | None = None,
) -> list[_File]:
    """The uploaded files, oldest first, each with why a download would refuse it. `path` takes
    the last part of the key, which is ASCII and safe."""
    query = (
        select(Evidence, EvidenceFileScan)
        .outerjoin(
            EvidenceFileScan,
            (EvidenceFileScan.organization_id == Evidence.organization_id)
            & (EvidenceFileScan.evidence_id == Evidence.id),
        )
        .where(
            Evidence.organization_id == org,
            Evidence.kind == "document",
            Evidence.source_type == "upload",
            Evidence.storage_key.is_not(None),
        )
        .order_by(Evidence.created_at, Evidence.id)
    )
    if sha256s is not None:
        query = query.where(Evidence.sha256.in_(sha256s))
    files = []
    for row, scan in session.execute(query):
        refused = refused_detail(scan.status if scan else PENDING, store)
        key = row.storage_key or ""
        files.append(
            _File(
                id=row.id,
                title=row.title,
                path=path(row, key.rsplit("/", 1)[1]),
                created_at=row.created_at,
                key=key,
                size=row.size_bytes or 0,
                sha256=row.sha256 or "",
                version=scan.object_version if scan else None,
                left_out=refused["code"] if refused else None,
            )
        )
    return files


def _response(parts: Iterator[bytes], name: str) -> StreamingResponse:
    return StreamingResponse(
        parts,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{name}.zip"',
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


def documents_zip(
    session: Session,
    store: EvidenceStore,
    member: Member,
    sha256s: Collection[str],
    *,
    name: str,
    first: tuple[str, bytes],
    still_allowed: Callable[[], None],
    issued: Callable[[Session, int], None],
) -> StreamingResponse:
    """The auditor's package (#872): `first`, and the documents with those SHA-256, each once and
    only if a single download would give it and the scan blocked no other upload of it. `issued`
    records it, once something is on its way, with how many documents were asked for. Ends the
    request's transaction."""
    org = member.organization_id
    uploads = _uploads(
        session, org, store, lambda e, n: f"documents/{(e.sha256 or '')[:12]}/{n}", sha256s
    )
    blocked = {file.sha256 for file in uploads if file.left_out == MALWARE}
    files = [f for f in uploads if f.left_out is None and f.sha256 not in blocked]
    session.commit()  # the store can be slow, and the parts below take a connection of their own
    parts = _zip(store, files, org, member.user_id, still_allowed, first, once=True)
    try:
        begun = next(parts)
    except StoreUnavailableError:
        raise HTTPException(503, detail={"code": "evidence.storage_unavailable"}) from None
    with transaction() as audit:
        enter_org_context(audit, org, ContextReason.MEMBERSHIP)
        issued(audit, len({file.sha256 for file in files}))
    return _response(chain([begun], parts), name)


@router.get("/export/files", response_class=StreamingResponse)
def export_files(
    request: Request,
    caller: CurrentCaller,
    member: Annotated[Member, Depends(require_role(Role.OWNER))],
    session: DbSession,
) -> StreamingResponse:
    org = member.organization_id
    store = evidence_store(request)
    if store is None:
        raise HTTPException(503, detail={"code": "evidence.storage_unavailable"})
    files = _uploads(session, org, store, lambda e, name: f"files/{e.id}/{name}")
    left_out = sum(1 for file in files if file.left_out)
    session.commit()  # the store can be slow, and the parts below take a connection of their own
    path = request.url.path

    def still_owner() -> None:
        with member_read(caller.sub, caller.user_id, org, path=path, minimum=Role.OWNER):
            pass

    parts = _zip(store, files, org, member.user_id, still_owner, last=_contents)
    try:  # an outage at the first file is an answer; a later one breaks the download
        first = next(parts)
    except StoreUnavailableError:
        raise HTTPException(503, detail={"code": "evidence.storage_unavailable"}) from None
    with transaction() as audit:  # an outage at the first file delivers nothing, so it is no export
        enter_org_context(audit, org, ContextReason.MEMBERSHIP)
        record(
            audit,
            organization_id=org,
            action="organization.files_exported",
            target_type="organization",
            target_id=str(org),
            actor_user_id=member.user_id,
            # Asked for: a file that then cannot be delivered has an event of its own.
            metadata={"files_requested": len(files) - left_out, "left_out": left_out},
        )
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return _response(chain([first], parts), f"grulla-files-{org}-{stamp}")
