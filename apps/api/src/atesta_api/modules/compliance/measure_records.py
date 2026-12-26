"""What the organization has recorded about the measures of a framework, read once: how it declared
each one, its evidence, the reviews and checks of its controls. The audit rehearsal asks about it
and the answers to clients cite it (audit-rehearsal and client-questionnaires specs).
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date

from atesta_core.dates import local_day
from atesta_core.rehearsal import ControlFacts, MeasureFacts, Piece, is_old
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.catalog_shape import FrameworkShape
from atesta_api.modules.compliance.corrective import open_actions
from atesta_api.modules.compliance.detail_schema import FrameworkDetail, RequirementDetail
from atesta_api.modules.compliance.register import (
    AssessmentOut,
    _assessments,
    _assignments,
    _scope,
)
from atesta_api.modules.evidence.api import PieceView, pieces_by_control, pieces_by_id


@dataclass(frozen=True, slots=True)
class MeasureRecords:
    """What the organization has recorded about the framework, read once."""

    assessments: dict[str, AssessmentOut]
    planned: set[str]
    measures: dict[str, RequirementDetail]
    by_control: dict[str, dict[uuid.UUID, PieceView]]
    cited: dict[uuid.UUID, PieceView]

    def pieces(self, code: str) -> list[PieceView]:
        found: dict[uuid.UUID, PieceView] = {}
        for control in self.measures[code].controls:
            found |= self.by_control.get(control.key, {})
        if code in self.assessments:
            ids = self.assessments[code].evidence_statement_ids
            found |= {i: self.cited[i] for i in ids if i in self.cited}
        return list(found.values())

    def facts(self, code: str) -> MeasureFacts:
        assessment = self.assessments.get(code)
        return MeasureFacts(
            implementation=assessment.implementation if assessment else None,
            planned=code in self.planned,
            pieces=[Piece(local_day(p.collected_at), p.opens) for p in self.pieces(code)],
            controls=[
                ControlFacts(
                    c.key,
                    check_failed=c.observed_status == "fail",
                    review_passed=c.review.status == "pass" if c.review else None,
                    review_until=c.review.valid_until if c.review else None,
                )
                for c in self.measures[code].controls
            ],
        )

    def old_evidence(self, code: str, today: date) -> bool:
        """Declared implemented, and its newest evidence is over a year old."""
        assessment = self.assessments.get(code)
        dates = [local_day(p.collected_at) for p in self.pieces(code)]
        return bool(
            assessment
            and assessment.applicability == "applies"
            and assessment.implementation == "implemented"
            and dates
            and is_old(max(dates), today)
        )

    def one_person(self, code: str) -> bool:
        """The same person declared the measure, reviewed its controls and wrote its evidence."""
        assessment = self.assessments.get(code)
        reviewers = {c.review.reviewed_by for c in self.measures[code].controls if c.review}
        authors = {p.author for p in self.pieces(code)}
        return bool(
            assessment
            and assessment.applicability == "applies"
            and assessment.implementation == "implemented"
            and reviewers == authors == {assessment.recorded_by}
        )


def read_measures(
    session: Session, org: uuid.UUID, detail: FrameworkDetail, codes: Collection[str]
) -> MeasureRecords:
    framework_key = detail.key
    measures = {r.code: r for r in detail.requirements if r.code in codes}
    assessments = _assessments(session, org, framework_key)
    actions = {
        a.requirement_code
        for a, _ in open_actions(session, org)
        if a.framework_key == framework_key and a.requirement_code
    }
    dated = {c for c, a in _assignments(session, org, framework_key).items() if a.due_on}
    return MeasureRecords(
        assessments=assessments,
        planned=actions | dated,
        measures=measures,
        by_control=pieces_by_control(
            session, org, {c.key for r in measures.values() for c in r.controls}
        ),
        cited=pieces_by_id(
            session,
            org,
            {i for c, a in assessments.items() if c in codes for i in a.evidence_statement_ids},
        ),
    )


def applicable_codes(session: Session, org: uuid.UUID, shape: FrameworkShape) -> set[str]:
    """What may be picked: what neither a person nor the recorded scope leaves out."""
    assessments = _assessments(session, org, shape.key)
    scope = _scope(session, org, shape.key)
    out = shape.excluded(scope.axis_values if scope else None) - assessments.keys()
    out |= {c for c, a in assessments.items() if a.applicability == "not_applicable"}
    return set(shape.codes - out)
