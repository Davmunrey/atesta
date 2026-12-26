"""The thread an auditor follows (audit-rehearsal spec): from a picked measure to the records its
common control keeps. Each register says what it would be asked about; none names a framework
(rule 9), and the controls are the ones the registers already write to.
"""

import uuid
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass
from datetime import date

from atesta_core.dates import add_months, local_day
from atesta_core.rehearsal import chosen
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.audits import AUDIT_CONTROL, list_internal_audits
from atesta_api.modules.compliance.continuity import CONTINUITY_CONTROL, list_continuity
from atesta_api.modules.compliance.incidents import INCIDENT_CONTROL, late_notices
from atesta_api.modules.compliance.policies import POLICY_CONTROL, policies
from atesta_api.modules.compliance.record_owners import RecordKind
from atesta_api.modules.compliance.risk import RISK_CONTROL, analyses
from atesta_api.modules.compliance.routines import ACCESS_CONTROL, access_reviews
from atesta_api.modules.compliance.suppliers import SUPPLIER_CONTROL, list_suppliers
from atesta_api.modules.compliance.training import TRAINING_CONTROL, campaigns
from atesta_api.modules.identity.api import Member

PER_REGISTER = 2  # records an auditor pulls from one register
INCIDENT_MONTHS = 12  # how far back a late notice is asked about


@dataclass(frozen=True, slots=True)
class Asked:
    kind: str
    record_kind: RecordKind
    record_id: uuid.UUID
    title: str
    count: int | None = None
    on: date | None = None


@dataclass(frozen=True, slots=True)
class _Look:
    session: Session
    member: Member
    framework_key: str
    today: date
    seed: str
    before: Collection[uuid.UUID]  # the records the rehearsal it repeats asked about

    def pick[T](self, register: str, rows: Sequence[T], key: Callable[[T], uuid.UUID]) -> list[T]:
        """The same records for the same seed, whatever else the register holds, and always the
        ones asked about before: what is still wrong is asked again."""
        picked = chosen(PER_REGISTER, (str(key(row)) for row in rows), self.seed, register)
        return [row for row in rows if str(key(row)) in picked or key(row) in self.before]


def _access(look: _Look) -> Iterator[Asked]:
    closed = [r for r in access_reviews(look.session, look.member.organization_id) if r.closed_at]
    last = max(closed, key=lambda r: r.closed_at or r.created_at, default=None)
    for r in closed:
        if r.closed_at and (r is last or r.id in look.before):
            on = local_day(r.closed_at)
            if n := r.removals_pending:
                yield Asked("accounts_to_remove", "access_review", r.id, r.title, n, on)
            if n := r.removals_contradicted:
                yield Asked("accounts_still_listed", "access_review", r.id, r.title, n, on)


def _training(look: _Look) -> Iterator[Asked]:
    closed = [c for c in campaigns(look.session, look.member.organization_id) if c.closed_at]
    last = max(closed, key=lambda c: c.closed_at or c.created_at, default=None)
    for c in closed:
        if c.closed_at and (c is last or c.id in look.before):
            on = local_day(c.closed_at)
            if c.expected is None:
                yield Asked("training_reach", "training", c.id, c.title, c.acknowledged, on)
            elif c.missing:
                yield Asked("training_missing", "training", c.id, c.title, c.missing, on)


def _policies(look: _Look) -> Iterator[Asked]:
    rows = policies(look.session, look.member.organization_id)
    for p in look.pick("policies", rows, lambda p: p.id):
        if p.latest is None:
            yield Asked("policy_unapproved", "policy", p.id, p.title)
        elif p.next_review_on and p.next_review_on < look.today:
            yield Asked("policy_review_due", "policy", p.id, p.title, on=p.next_review_on)


def _suppliers(look: _Look) -> Iterator[Asked]:
    rows = [s for s in list_suppliers(look.member, look.session) if s.ended_on is None]
    for s in look.pick("suppliers", rows, lambda s: s.id):
        if s.last_review is None:
            yield Asked("supplier_unreviewed", "supplier", s.id, s.name)
        elif s.last_review.outcome == "not_acceptable":
            on = s.last_review.reviewed_on
            yield Asked("supplier_not_acceptable", "supplier", s.id, s.name, on=on)
        elif s.next_review_on and s.next_review_on < look.today:
            yield Asked("supplier_review_due", "supplier", s.id, s.name, on=s.next_review_on)
        if s.contracts == 0:
            yield Asked("supplier_no_contract", "supplier", s.id, s.name)
        if s.expired:
            yield Asked("supplier_document_expired", "supplier", s.id, s.name, s.expired)


def _continuity(look: _Look) -> Iterator[Asked]:
    rows = [s for s in list_continuity(look.member, look.session) if s.ended_on is None]
    for s in look.pick("continuity", rows, lambda s: s.id):
        if s.approval is None:
            yield Asked("continuity_unapproved", "continuity", s.id, s.name)
        if s.last_test is None or add_months(s.last_test.tested_on, s.test_months) < look.today:
            on = s.last_test.tested_on if s.last_test else None
            yield Asked("continuity_untested", "continuity", s.id, s.name, on=on)
        elif s.last_test.outcome != "worked":
            on = s.last_test.tested_on
            yield Asked("continuity_test_failed", "continuity", s.id, s.name, on=on)


def _risk(look: _Look) -> Iterator[Asked]:
    rows = [a for a in analyses(look.session, look.member.organization_id) if not a.superseded]
    accepted = [a for a in rows if a.acceptance]
    for a in accepted:
        if a.acceptance and a.acceptance.review_on < look.today:
            on = a.acceptance.review_on
            yield Asked("risk_review_due", "risk_analysis", a.id, a.title, on=on)
    if rows and not accepted:
        yield Asked("risk_unaccepted", "risk_analysis", rows[0].id, rows[0].title)


def _incidents(look: _Look) -> Iterator[Asked]:
    since = add_months(look.today, -INCIDENT_MONTHS)
    for i, late in late_notices(
        look.session, look.member.organization_id, look.framework_key, since, look.before
    ):
        yield Asked("incident_notice_late", "incident", i.id, i.title, late)


def _audits(look: _Look) -> Iterator[Asked]:
    for a in list_internal_audits(look.member, look.session):
        named = not a.frameworks or look.framework_key in a.frameworks  # as in the dossier
        if named and a.report and a.without_action:
            on = a.report.finished_on
            yield Asked("audit_unanswered", "internal_audit", a.id, a.title, a.without_action, on)


_THREADS: dict[str, Callable[[_Look], Iterator[Asked]]] = {
    ACCESS_CONTROL: _access,
    TRAINING_CONTROL: _training,
    POLICY_CONTROL: _policies,
    SUPPLIER_CONTROL: _suppliers,
    CONTINUITY_CONTROL: _continuity,
    RISK_CONTROL: _risk,
    INCIDENT_CONTROL: _incidents,
    AUDIT_CONTROL: _audits,
}


def follow(  # noqa: PLR0913 - one rehearsal: whose, of what, when, and the draw it follows
    session: Session,
    member: Member,
    framework_key: str,
    controls: Collection[str],
    today: date,
    seed: str,
    before: Collection[uuid.UUID],
) -> dict[str, list[Asked]]:
    """By control, what its register would be asked. Registers no picked measure reaches are not
    read."""
    look = _Look(session, member, framework_key, today, seed, before)
    return {key: list(read(look)) for key, read in _THREADS.items() if key in controls}
