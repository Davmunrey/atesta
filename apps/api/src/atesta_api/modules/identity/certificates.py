"""Certificates of finished erasures (customer-experience spec, #719), for the erasure command.

`keep_certificate` runs in the transaction that erases an organization's rows, before they go: it
keeps its name, its language and its owners' addresses. Once the erasure is complete the command
emails each owner and `certificate_sent` drops their address; the last one takes the row with it.
Everything here runs as atesta_owner, the only role that can read the table.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Connection, delete, insert, select, update

from atesta_api.modules.identity.models import (
    FILE_COUNTS,
    ErasureCertificate,
    ErasureReceipt,
    ErasureRequest,
    Membership,
    Role,
    User,
)
from atesta_api.platform.i18n import Locale
from atesta_api.platform.tenancy import Organization

KEEP_FOR = timedelta(days=30)  # the addresses go then, sent or not


@dataclass(frozen=True, slots=True)
class Certificate:
    request_id: uuid.UUID
    receipt_id: uuid.UUID
    organization_name: str
    locale: Locale
    recipients: tuple[str, ...]
    closure_requested_at: datetime
    erased_at: datetime
    confirmed_at: datetime  # a later run found nothing left
    rows: int
    files: int


def keep_certificate(conn: Connection, request_id: uuid.UUID, org_id: uuid.UUID) -> None:
    organization = conn.execute(
        select(Organization.name, Organization.locale).where(Organization.id == org_id)
    ).one()
    owners = conn.scalars(
        select(User.email)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == org_id, Membership.role == Role.OWNER)
        .order_by(User.email)
    ).all()
    if owners:
        conn.execute(
            insert(ErasureCertificate).values(
                request_id=request_id,
                organization_name=organization.name,
                locale=organization.locale,
                recipients=list(owners),
            )
        )


def pending_certificates(conn: Connection) -> list[Certificate]:
    """Those of finished erasures, oldest first."""
    rows = conn.execute(
        select(
            ErasureCertificate.request_id,
            ErasureReceipt.id,
            ErasureCertificate.organization_name,
            ErasureCertificate.locale,
            ErasureCertificate.recipients,
            ErasureReceipt.closure_requested_at,
            ErasureReceipt.erased_at,
            ErasureRequest.executed_at,
            ErasureReceipt.row_counts,
        )
        .join(ErasureRequest, ErasureRequest.id == ErasureCertificate.request_id)
        .join(ErasureReceipt, ErasureReceipt.id == ErasureRequest.receipt_id)
        .where(ErasureRequest.executed_at.is_not(None))
        .order_by(ErasureRequest.executed_at, ErasureRequest.id)
    ).all()
    return [
        Certificate(
            request_id=request,
            receipt_id=receipt,
            organization_name=name,
            locale="en" if locale == "en" else "es",
            recipients=tuple(recipients),
            closure_requested_at=closed,
            erased_at=erased,
            confirmed_at=confirmed,
            rows=sum(int(n) for table, n in counts.items() if table not in FILE_COUNTS),
            files=int(counts.get("files_erased") or 0),
        )
        for request, receipt, name, locale, recipients, closed, erased, confirmed, counts in rows
        if confirmed is not None
    ]


def certificate_sent(conn: Connection, request_id: uuid.UUID, recipient: str) -> None:
    left = conn.scalar(
        select(ErasureCertificate.recipients)
        .where(ErasureCertificate.request_id == request_id)
        .with_for_update()
    )
    mine = ErasureCertificate.request_id == request_id
    others = [address for address in left or [] if address != recipient]
    if others:
        conn.execute(update(ErasureCertificate).where(mine).values(recipients=others))
    else:
        conn.execute(delete(ErasureCertificate).where(mine))


def expire_certificates(conn: Connection, now: datetime | None = None) -> int:
    """Drop the addresses nobody could email in time; how many certificates were lost."""
    late = select(ErasureRequest.id).where(
        ErasureRequest.executed_at < (now or datetime.now(UTC)) - KEEP_FOR
    )
    gone = conn.execute(
        delete(ErasureCertificate)
        .where(ErasureCertificate.request_id.in_(late))
        .returning(ErasureCertificate.request_id)
    )
    return len(gone.all())
