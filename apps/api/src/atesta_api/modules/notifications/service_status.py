"""How the service is (customer-experience spec, #721): what the team publishes, not a monitor.

`GET /api/v1/status` is public: whoever cannot sign in is who needs it most. It says nothing about
any customer. The operator service opens an incident and adds updates; nobody edits one.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, get_args

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, func, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from atesta_api.modules.identity.api import OperatorError
from atesta_api.platform.db import Base, DbSession

router = APIRouter(prefix="/api/v1", tags=["status"])

type Part = Literal["app", "sign_in", "files", "scans", "email", "api"]
type Severity = Literal["degraded", "down"]
type UpdateState = Literal["investigating", "fixing", "solved"]
PARTS: tuple[Part, ...] = get_args(Part.__value__)
MAX_BODY = 1000
SOLVED_FOR = timedelta(days=30)  # how long a solved one stays on the page


class ServiceIncident(Base):
    """A problem with one part of the service. Global, append-only (ADR-012 amendment 17)."""

    __tablename__ = "service_incidents"
    __table_args__ = (
        CheckConstraint(
            "part IN ('app', 'sign_in', 'files', 'scans', 'email', 'api')", name="part"
        ),
        CheckConstraint("severity IN ('degraded', 'down')", name="sev"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    part: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class ServiceIncidentUpdate(Base):
    """What the team wrote about it, in both languages. The latest one is its state."""

    __tablename__ = "service_incident_updates"
    __table_args__ = (
        CheckConstraint("state IN ('investigating', 'fixing', 'solved')", name="state"),
        CheckConstraint(
            "char_length(body_es) BETWEEN 1 AND 1000 AND char_length(body_en) BETWEEN 1 AND 1000",
            name="body",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("service_incidents.id"), index=True)
    state: Mapped[str] = mapped_column(Text)
    body_es: Mapped[str] = mapped_column(Text)
    body_en: Mapped[str] = mapped_column(Text)
    written_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class StatusUpdateOut(BaseModel):
    state: UpdateState
    body_es: str
    body_en: str
    written_at: datetime


class StatusIncidentOut(BaseModel):
    id: uuid.UUID
    part: Part
    severity: Severity
    started_at: datetime
    solved_at: datetime | None
    updates: list[StatusUpdateOut]  # the latest first


class StatusOut(BaseModel):
    parts: list[Part]  # every part, in the order they are shown
    open: list[StatusIncidentOut]
    solved: list[StatusIncidentOut]  # in the last 30 days, the latest first


def service_status(session: Session, *, now: datetime) -> StatusOut:
    updates: dict[uuid.UUID, list[ServiceIncidentUpdate]] = {}
    for u in session.scalars(
        select(ServiceIncidentUpdate).order_by(ServiceIncidentUpdate.written_at.desc())
    ):
        updates.setdefault(u.incident_id, []).append(u)
    found = [
        _shown(incident, updates.get(incident.id, []))
        for incident in session.scalars(
            select(ServiceIncident).order_by(ServiceIncident.started_at.desc())
        )
    ]
    solved = [i for i in found if i.solved_at and i.solved_at > now - SOLVED_FOR]
    return StatusOut(
        parts=list(PARTS),
        open=[i for i in found if i.solved_at is None],
        solved=sorted(solved, key=lambda i: i.solved_at or now, reverse=True),
    )


def _shown(
    incident: ServiceIncident, updates: Sequence[ServiceIncidentUpdate]
) -> StatusIncidentOut:
    said = [StatusUpdateOut.model_validate(u, from_attributes=True) for u in updates]
    return StatusIncidentOut.model_validate(
        {
            "id": incident.id,
            "part": incident.part,
            "severity": incident.severity,
            "started_at": incident.started_at,
            "solved_at": said[0].written_at if said and said[0].state == "solved" else None,
            "updates": said,
        }
    )


@router.get("/status")
def read_status(session: DbSession) -> StatusOut:
    return service_status(session, now=datetime.now(UTC))


@dataclass(frozen=True, slots=True)
class Said:
    """One text in both languages: the page never shows half of it."""

    es: str
    en: str


def _one_at_a_time(session: Session) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('service_status', 0))"))


def _state(session: Session, incident_id: uuid.UUID) -> str | None:
    return session.scalars(
        select(ServiceIncidentUpdate.state)
        .where(ServiceIncidentUpdate.incident_id == incident_id)
        .order_by(ServiceIncidentUpdate.written_at.desc())
        .limit(1)
    ).one_or_none()


def _say(session: Session, incident_id: uuid.UUID, state: UpdateState, said: Said) -> None:
    session.add(
        ServiceIncidentUpdate(
            incident_id=incident_id, state=state, body_es=said.es, body_en=said.en
        )
    )
    session.flush()


def open_service_incident(
    session: Session, part: Part, severity: Severity, said: Said
) -> uuid.UUID:
    """One open incident for each part at most: more news about it is an update."""
    _one_at_a_time(session)
    same = session.scalars(select(ServiceIncident.id).where(ServiceIncident.part == part))
    if any(_state(session, i) != "solved" for i in same):
        raise OperatorError("incident_open")
    incident = ServiceIncident(part=part, severity=severity)
    session.add(incident)
    session.flush()
    _say(session, incident.id, "investigating", said)
    return incident.id


def update_service_incident(
    session: Session, incident_id: uuid.UUID, state: UpdateState, said: Said
) -> None:
    _one_at_a_time(session)
    current = _state(session, incident_id)
    if current is None:
        raise OperatorError("not_found")
    if current == "solved":
        raise OperatorError("incident_solved")
    _say(session, incident_id, state, said)
