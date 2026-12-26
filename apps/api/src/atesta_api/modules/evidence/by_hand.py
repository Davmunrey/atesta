"""Evidence uploaded by hand from services without a connector (manual-evidence-guides spec, #766).

The guides are data in `catalog/by_hand`. What a person uploads with one is ordinary evidence of
its control: here is only which guide it followed and when to upload it again. Nothing in this file
says whether a control passes (ADR-005).
"""

import uuid
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from itertools import groupby, takewhile
from pathlib import Path

import yaml
from atesta_core.by_hand import Document, Service, index_services
from atesta_core.dates import add_months, local_day
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.evidence.models import EvidenceFileScan, EvidenceRenewal
from atesta_api.platform.clock import local_today
from atesta_api.platform.content import catalog_dir


@lru_cache(maxsize=4)
def _read(folder: Path) -> dict[str, Service]:
    return index_services(
        (path.stem, yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in sorted(folder.glob("*.yaml"))
    )


def services() -> dict[str, Service]:
    return _read(catalog_dir() / "by_hand")


def find_document(service_key: str, document_id: str) -> tuple[Service, Document] | None:
    service = services().get(service_key)
    document = service.document(document_id) if service else None
    return (service, document) if service and document else None


@dataclass(frozen=True, slots=True)
class Renewal:
    """The last evidence uploaded with one guide, and when to upload it again."""

    evidence_id: uuid.UUID
    service: Service
    document: Document
    uploaded_on: date
    renew_on: date
    uploaded_by: uuid.UUID

    @property
    def title(self) -> str:
        return f"{self.service.name}: {self.document.title}"


def renewals(session: Session, org: uuid.UUID) -> list[Renewal]:
    """Of each guide in use. A file with malware does not count: the last good one keeps its date,
    and with none it is due the day it came. A guide no longer shipped asks for nothing."""
    rows = session.execute(
        select(EvidenceRenewal, EvidenceFileScan.status)
        .outerjoin(
            EvidenceFileScan,
            (EvidenceFileScan.organization_id == EvidenceRenewal.organization_id)
            & (EvidenceFileScan.evidence_id == EvidenceRenewal.evidence_id),
        )
        .where(EvidenceRenewal.organization_id == org)
        .order_by(
            EvidenceRenewal.service,
            EvidenceRenewal.document,
            EvidenceRenewal.recorded_at.desc(),
            EvidenceRenewal.id.desc(),
        )
    )
    found = []
    for (service, document), history in groupby(rows, key=lambda r: (r[0].service, r[0].document)):
        guide = find_document(service, document)
        # Newest first, back to where the organization last stopped uploading it.
        uploads = list(takewhile(lambda r: r[0].evidence_id is not None, history))
        if guide is None or not uploads:
            continue
        good = next((row for row, scan in uploads if scan != "threats_found"), None)
        row = good or uploads[0][0]
        if row.evidence_id is None or row.renew_on is None:  # the table's check forbids it
            continue
        uploaded_on = local_day(row.recorded_at)
        found.append(
            Renewal(
                evidence_id=row.evidence_id,
                service=guide[0],
                document=guide[1],
                uploaded_on=uploaded_on,
                renew_on=row.renew_on if good else uploaded_on,
                uploaded_by=row.recorded_by,
            )
        )
    return found


def record_renewal(
    session: Session,
    org: uuid.UUID,
    user_id: uuid.UUID,
    guide: tuple[Service, Document],
    evidence_id: uuid.UUID,
) -> None:
    service, document = guide
    session.add(
        EvidenceRenewal(
            organization_id=org,
            service=service.key,
            document=document.id,
            evidence_id=evidence_id,
            renew_on=add_months(local_today(), document.every_months),
            recorded_by=user_id,
        )
    )
