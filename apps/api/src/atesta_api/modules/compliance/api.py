"""Public interface of the compliance module."""

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from fastapi import FastAPI
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.catalog import read_catalog
from atesta_api.modules.compliance.catalog_load import load_catalog
from atesta_api.modules.compliance.catalog_preview import import_preview
from atesta_api.modules.compliance.control_access import control_is_visible, control_titles
from atesta_api.modules.compliance.copy_keys import CopyKeys, configure_copies
from atesta_api.modules.compliance.fixtures import load_catalog_fixture
from atesta_api.modules.compliance.scoring import (
    FrameworkInfo,
    active_control_checks,
    active_control_keys,
    active_frameworks,
    control_is_active,
    include_drafts,
    reviewed_control_results,
    scoreable_framework_keys,
    snapshot_chain_tip,
    snapshot_framework,
)
from atesta_api.modules.notifications.api import set_chat_desk

if TYPE_CHECKING:
    from atesta_core.accounts import Listing

    from atesta_api.modules.compliance.accounts import AccountPresence
    from atesta_api.modules.compliance.due import ComplianceWeek
    from atesta_api.modules.notifications.api import (
        AssignedMeasure,
        DueItem,
        IncidentClocks,
        LawNotice,
        MonthlyFacts,
    )


def incident_clocks(
    session: Session, org: uuid.UUID, incident_id: uuid.UUID
) -> "IncidentClocks | None":
    """One incident's reporting clocks, for the notify_clock job (notifications spec PR 2)."""
    # Lazy, like the routers below: incidents imports module APIs initialized after this one.
    from atesta_api.modules.compliance.incidents import incident_clocks as read  # noqa: PLC0415 - see above

    return read(session, org, incident_id)


def lists_accounts(provider: str) -> bool:
    """Whether a scan of this system also reads who has an account in it."""
    from atesta_api.modules.compliance.accounts import lists_accounts as answer  # noqa: PLC0415 - see above

    return answer(provider)


def record_accounts(  # noqa: PLR0913 - one reading: where it comes from, when, and what it found
    session: Session,
    organization_id: uuid.UUID,
    *,
    connection_id: uuid.UUID,
    scan_id: uuid.UUID,
    read_at: datetime,
    found: "Listing",
) -> None:
    """Keep the accounts a scan read, and propose what changed (account-reading spec)."""
    from atesta_api.modules.compliance.accounts import record_accounts as keep  # noqa: PLC0415 - see above

    keep(
        session,
        organization_id,
        connection_id=connection_id,
        scan_id=scan_id,
        read_at=read_at,
        found=found,
    )


def expire_accounts(session: Session, organization_id: uuid.UUID, *, now: datetime) -> int:
    """Erase the accounts last seen 24 months ago, for the daily job (account-reading spec)."""
    from atesta_api.modules.compliance.accounts import expire_accounts as erase  # noqa: PLC0415 - see above

    return erase(session, organization_id, now=now)


def account_presence(
    session: Session, organization_id: uuid.UUID, connection_id: uuid.UUID, account: str
) -> "AccountPresence":
    """Whether the last whole reading of a system holds this account (account-reading spec)."""
    from atesta_api.modules.compliance.accounts import account_presence as look  # noqa: PLC0415 - see above

    return look(session, organization_id, connection_id, account)


def due_items(session: Session, org: uuid.UUID, dates: frozenset[date]) -> "list[DueItem]":
    """Items due on exactly these dates, for the daily digest (notifications spec PR 3)."""
    # Lazy, like incident_clocks: due reads the overview, which composes other module APIs.
    from atesta_api.modules.compliance.due import due_items as read  # noqa: PLC0415 - see above

    return read(session, org, dates)


def assigned_measures(
    session: Session, org: uuid.UUID, user_id: uuid.UUID, since: datetime, until: datetime
) -> "list[AssignedMeasure]":
    """What others assigned to this person in that time (chat-notices spec)."""
    from atesta_api.modules.compliance.due import assigned_measures as read  # noqa: PLC0415 - lazy, see due_items

    return read(session, org, user_id, since, until)


def weekly_compliance(session: Session, org: uuid.UUID, *, today: date) -> "ComplianceWeek":
    """Scores and due counts for the weekly summary (notifications spec PR 3)."""
    from atesta_api.modules.compliance.due import weekly_compliance as read  # noqa: PLC0415 - lazy, see due_items

    return read(session, org, today=today)


def law_notices(session: Session, org: uuid.UUID) -> "list[LawNotice]":
    """Amendments nobody in the organization has reviewed yet, for the daily job (law-watch)."""
    from atesta_api.modules.compliance.due import law_notices as read  # noqa: PLC0415 - lazy, see due_items

    return read(session, org)


def monthly_facts(session: Session, org: uuid.UUID, month: str) -> "MonthlyFacts | None":
    """The monthly report's figures for its email; None for a month with nothing to tell."""
    from atesta_api.modules.compliance.report import monthly_facts as read  # noqa: PLC0415 - lazy, see due_items

    return read(session, org, month)


def queue_training_mail(session: Session, org: uuid.UUID, campaign_id: uuid.UUID) -> None:
    from atesta_api.modules.compliance.training_people import queue_mail  # noqa: PLC0415 - lazy, see due_items

    queue_mail(session, org, campaign_id)


def owed_training_mail(
    session: Session, org: uuid.UUID, campaign_id: uuid.UUID, *, now: datetime
) -> list[uuid.UUID]:
    """Who a training owes an email, the first or a reminder (employee-training spec)."""
    from atesta_api.modules.compliance.training_mail import owed_training_mail as read  # noqa: PLC0415 - lazy, see due_items

    return read(session, org, campaign_id, now=now)


def mail_training(
    session: Session, org: uuid.UUID, recipient_id: uuid.UUID, *, now: datetime
) -> bool:
    """Send one of those emails and mark it, unless it is no longer owed."""
    from atesta_api.modules.compliance.training_mail import mail_training as send  # noqa: PLC0415 - lazy, see due_items

    return send(session, org, recipient_id, now=now)


def queue_training_reminders(session: Session, org: uuid.UUID, *, now: datetime) -> None:
    from atesta_api.modules.compliance.training_mail import queue_training_reminders as queue  # noqa: PLC0415 - lazy, see due_items

    queue(session, org, now=now)


def install_compliance(app: FastAPI) -> None:
    # Read routes compose module APIs; import after those interfaces are initialized.
    from atesta_api.modules.compliance.accounts import router as accounts_router
    from atesta_api.modules.compliance.ai_drafts import router as ai_drafts_router
    from atesta_api.modules.compliance.assessments import public_router as assessment_link_router
    from atesta_api.modules.compliance.assessments import router as assessments_router
    from atesta_api.modules.compliance.asset_import import router as asset_import_router
    from atesta_api.modules.compliance.assets import router as assets_router
    from atesta_api.modules.compliance.audit_preparation import router as audit_preparation_router
    from atesta_api.modules.compliance.audit_questions import router as audit_questions_router
    from atesta_api.modules.compliance.audit_samples import router as audit_samples_router
    from atesta_api.modules.compliance.audits import router as audits_router
    from atesta_api.modules.compliance.authority_reports import org_router as org_reports_router
    from atesta_api.modules.compliance.authority_reports import router as reports_for_authority
    from atesta_api.modules.compliance.breaches import router as breaches_router
    from atesta_api.modules.compliance.chat_desk import ComplianceDesk
    from atesta_api.modules.compliance.client_questionnaires import (
        router as client_questionnaires_router,
    )
    from atesta_api.modules.compliance.continuity import router as continuity_router
    from atesta_api.modules.compliance.corrective import my_router as my_actions_router
    from atesta_api.modules.compliance.corrective import router as corrective_router
    from atesta_api.modules.compliance.crosswalks import router as crosswalks_router
    from atesta_api.modules.compliance.detail import router as detail_router
    from atesta_api.modules.compliance.document_readings import router as documents_router
    from atesta_api.modules.compliance.dossier import router as dossier_router
    from atesta_api.modules.compliance.dossier_copies import public_router as copy_keys_router
    from atesta_api.modules.compliance.dossier_copies import router as copies_router
    from atesta_api.modules.compliance.employee_reports import (
        public_router as employee_report_link_router,
    )
    from atesta_api.modules.compliance.employee_reports import router as employee_reports_router
    from atesta_api.modules.compliance.forms import router as forms_router
    from atesta_api.modules.compliance.goals import router as goals_router
    from atesta_api.modules.compliance.handover import router as handover_router
    from atesta_api.modules.compliance.incident_exchange import router as exchange_router
    from atesta_api.modules.compliance.incidents import router as incidents_router
    from atesta_api.modules.compliance.law_changes import router as law_changes_router
    from atesta_api.modules.compliance.maturity import router as maturity_router
    from atesta_api.modules.compliance.meetings import router as meetings_router
    from atesta_api.modules.compliance.my_work import router as my_work_router
    from atesta_api.modules.compliance.objectives import router as objectives_router
    from atesta_api.modules.compliance.overview import router
    from atesta_api.modules.compliance.plan import router as plan_router
    from atesta_api.modules.compliance.policies import router as policies_router
    from atesta_api.modules.compliance.portfolio import router as portfolio_router
    from atesta_api.modules.compliance.privacy import router as privacy_router
    from atesta_api.modules.compliance.privacy_impact import router as impact_router
    from atesta_api.modules.compliance.privacy_requests import router as requests_router
    from atesta_api.modules.compliance.processors import router as processors_router
    from atesta_api.modules.compliance.proposals import router as proposals_router
    from atesta_api.modules.compliance.proposals import token_router as proposals_token_router
    from atesta_api.modules.compliance.questionnaires import router as questionnaires_router
    from atesta_api.modules.compliance.readiness import router as readiness_router
    from atesta_api.modules.compliance.record_links import router as record_links_router
    from atesta_api.modules.compliance.record_owners import router as record_owners_router
    from atesta_api.modules.compliance.records import router as records_router
    from atesta_api.modules.compliance.register import router as register_router
    from atesta_api.modules.compliance.register_import import router as register_import_router
    from atesta_api.modules.compliance.rehearsals import router as rehearsals_router
    from atesta_api.modules.compliance.report import router as report_router
    from atesta_api.modules.compliance.reviews import router as reviews_router
    from atesta_api.modules.compliance.risk import router as risk_router
    from atesta_api.modules.compliance.risk_register import router as risk_register_router
    from atesta_api.modules.compliance.routines import router as routines_router
    from atesta_api.modules.compliance.search import router as search_router
    from atesta_api.modules.compliance.start import router as start_router
    from atesta_api.modules.compliance.supplier_followups import router as followups_router
    from atesta_api.modules.compliance.supplier_import import router as supplier_import_router
    from atesta_api.modules.compliance.suppliers import router as suppliers_router
    from atesta_api.modules.compliance.task_proposals import router as task_proposals_router
    from atesta_api.modules.compliance.tasks import router as tasks_router
    from atesta_api.modules.compliance.token_routes import router as token_router
    from atesta_api.modules.compliance.training import public_router as training_link_router
    from atesta_api.modules.compliance.training import router as training_router
    from atesta_api.modules.compliance.training_people import router as training_people_router
    from atesta_api.modules.compliance.trust_page import public_router as trust_address_router
    from atesta_api.modules.compliance.trust_page import router as trust_page_router

    set_chat_desk(ComplianceDesk())
    app.include_router(router)
    app.include_router(detail_router)
    app.include_router(crosswalks_router)
    app.include_router(client_questionnaires_router)
    app.include_router(reviews_router)
    app.include_router(register_router)
    app.include_router(goals_router)
    app.include_router(start_router)
    app.include_router(records_router)
    app.include_router(register_import_router)
    app.include_router(my_work_router)
    app.include_router(corrective_router)
    app.include_router(my_actions_router)
    app.include_router(tasks_router)
    app.include_router(task_proposals_router)
    app.include_router(record_owners_router)
    app.include_router(record_links_router)
    app.include_router(plan_router)
    app.include_router(audit_questions_router)
    app.include_router(audit_samples_router)
    app.include_router(readiness_router)
    app.include_router(portfolio_router)
    app.include_router(search_router)
    app.include_router(routines_router)
    app.include_router(accounts_router)
    app.include_router(policies_router)
    app.include_router(ai_drafts_router)
    app.include_router(training_router)
    app.include_router(training_link_router)
    app.include_router(training_people_router)
    app.include_router(employee_reports_router)
    app.include_router(employee_report_link_router)
    app.include_router(exchange_router)  # before incidents: /incidents/exchanges is not an id
    app.include_router(incidents_router)
    app.include_router(handover_router)
    app.include_router(supplier_import_router)  # before suppliers: "import" is not an id
    app.include_router(suppliers_router)
    app.include_router(documents_router)
    app.include_router(law_changes_router)
    app.include_router(audits_router)
    app.include_router(rehearsals_router)
    app.include_router(audit_preparation_router)
    app.include_router(continuity_router)
    app.include_router(objectives_router)
    app.include_router(meetings_router)
    app.include_router(breaches_router)
    app.include_router(processors_router)
    app.include_router(privacy_router)
    app.include_router(impact_router)
    app.include_router(requests_router)
    app.include_router(questionnaires_router)
    app.include_router(assessments_router)
    app.include_router(assessment_link_router)
    app.include_router(followups_router)
    app.include_router(maturity_router)
    app.include_router(assets_router)
    app.include_router(risk_router)
    app.include_router(risk_register_router)
    app.include_router(forms_router)
    app.include_router(reports_for_authority)
    app.include_router(org_reports_router)
    app.include_router(asset_import_router)
    app.include_router(dossier_router)
    app.include_router(copies_router)
    app.include_router(copy_keys_router)
    app.include_router(report_router)
    app.include_router(token_router)
    app.include_router(proposals_router)
    app.include_router(proposals_token_router)
    app.include_router(trust_page_router)
    app.include_router(trust_address_router)


__all__ = [
    "CopyKeys",
    "configure_copies",
    "FrameworkInfo",
    "active_control_checks",
    "active_control_keys",
    "active_frameworks",
    "control_is_active",
    "control_is_visible",
    "control_titles",
    "include_drafts",
    "assigned_measures",
    "due_items",
    "incident_clocks",
    "law_notices",
    "monthly_facts",
    "weekly_compliance",
    "import_preview",
    "install_compliance",
    "load_catalog",
    "load_catalog_fixture",
    "read_catalog",
    "reviewed_control_results",
    "scoreable_framework_keys",
    "snapshot_chain_tip",
    "snapshot_framework",
]
