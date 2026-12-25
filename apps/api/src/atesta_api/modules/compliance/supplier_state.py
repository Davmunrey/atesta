"""What is known of each supplier's assessments and follow-ups (supplier-assessment spec).

Reads only, over the models, so the register (suppliers.py) can say what is pending and the
routes that write (assessments.py, supplier_followups.py) can build on the register.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import (
    SupplierAssessment,
    SupplierEvaluation,
    SupplierFollowup,
    SupplierFollowupUpdate,
    SupplierQuestionnaireVersion,
    SupplierResponse,
)


@dataclass(frozen=True, slots=True)
class AssessmentState:
    assessment: SupplierAssessment
    version: SupplierQuestionnaireVersion
    response: SupplierResponse | None
    evaluation: SupplierEvaluation | None  # the latest

    @property
    def unanswered(self) -> bool:
        return self.response is None and self.assessment.cancelled_at is None


def assessment_states(
    session: Session, org: uuid.UUID, supplier_id: uuid.UUID | None = None
) -> list[AssessmentState]:
    """Newest first."""
    query = (
        select(SupplierAssessment, SupplierQuestionnaireVersion, SupplierResponse)
        .join(
            SupplierQuestionnaireVersion,
            (SupplierQuestionnaireVersion.organization_id == SupplierAssessment.organization_id)
            & (SupplierQuestionnaireVersion.id == SupplierAssessment.version_id),
        )
        .outerjoin(
            SupplierResponse,
            (SupplierResponse.organization_id == SupplierAssessment.organization_id)
            & (SupplierResponse.assessment_id == SupplierAssessment.id),
        )
        .where(SupplierAssessment.organization_id == org)
        .order_by(SupplierAssessment.created_at.desc(), SupplierAssessment.id)
    )
    if supplier_id is not None:
        query = query.where(SupplierAssessment.supplier_id == supplier_id)
    rows = session.execute(query).all()
    latest = {
        e.assessment_id: e
        for e in session.scalars(
            select(SupplierEvaluation)
            .where(
                SupplierEvaluation.organization_id == org,
                SupplierEvaluation.assessment_id.in_([a.id for a, _, _ in rows]),
            )
            .ext(distinct_on(SupplierEvaluation.assessment_id))
            .order_by(
                SupplierEvaluation.assessment_id,
                SupplierEvaluation.recorded_at.desc(),
                SupplierEvaluation.id.desc(),
            )
        )
    }
    return [AssessmentState(a, v, r, latest.get(a.id)) for a, v, r in rows]


def current_evaluations(states: list[AssessmentState]) -> dict[uuid.UUID, SupplierEvaluation]:
    """The evaluation recorded last for each supplier, whichever assessment it belongs to."""
    out: dict[uuid.UUID, SupplierEvaluation] = {}
    for state in states:
        found, supplier = state.evaluation, state.assessment.supplier_id
        if found is not None and (
            supplier not in out or found.recorded_at > out[supplier].recorded_at
        ):
            out[supplier] = found
    return out


def open_followups(
    session: Session, org: uuid.UUID
) -> list[tuple[SupplierFollowup, SupplierFollowupUpdate]]:
    """Every open follow-up with its current state."""
    latest = session.scalars(
        select(SupplierFollowupUpdate)
        .where(SupplierFollowupUpdate.organization_id == org)
        .ext(distinct_on(SupplierFollowupUpdate.followup_id))
        .order_by(
            SupplierFollowupUpdate.followup_id,
            SupplierFollowupUpdate.recorded_at.desc(),
            SupplierFollowupUpdate.id.desc(),
        )
    )
    current = {u.followup_id: u for u in latest if u.status == "open"}
    rows = session.scalars(
        select(SupplierFollowup)
        .where(SupplierFollowup.organization_id == org, SupplierFollowup.id.in_(list(current)))
        .order_by(SupplierFollowup.created_at, SupplierFollowup.id)
    )
    return [(f, current[f.id]) for f in rows]
