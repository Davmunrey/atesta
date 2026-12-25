"""Job definitions. Arguments are ids only: queue tables have no RLS (ADR-012 amendment 2)."""

import json
import logging
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from atesta_api.modules.compliance.api import (
    assigned_measures,
    due_items,
    expire_accounts,
    incident_clocks,
    law_notices,
    mail_training,
    monthly_facts,
    owed_training_mail,
    queue_training_mail,
    queue_training_reminders,
    weekly_compliance,
)
from atesta_api.modules.connections.api import inactive_connection_count
from atesta_api.modules.evidence.api import StoreUnavailableError
from atesta_api.modules.identity.api import expire_key_usage
from atesta_api.modules.notifications.api import (
    ChatNotice,
    ChatWork,
    MailSendError,
    WeeklyFacts,
    assigned_notice,
    assignment_windows,
    clock_notice,
    compose_request,
    defer_assigned,
    defer_daily,
    due_for,
    due_notice,
    email_closure,
    email_support_team,
    finish_chat,
    finish_delivery,
    handle_event,
    is_report_day,
    is_retry_slot,
    is_send_slot,
    notice_days,
    open_delivery,
    owed_notices,
    pending_service_notices,
    queue_assigned_chat,
    queue_clock_chat,
    queue_due_chat,
    queue_weekly_chat,
    read_clock_key,
    remind_closure,
    remind_trial,
    reported_month,
    retry_daily_mail,
    sample_notice,
    send_chat,
    send_clock_notices,
    send_due_digest,
    send_invitation,
    send_law_notices,
    send_monthly_report,
    send_service_notice,
    send_webhook,
    send_weekly_summary,
    take_delivery,
    week_key,
    weekly_notice,
)
from atesta_api.modules.scanning.api import (
    RUN_QUEUE,
    ScanNotFoundError,
    ScanTransientError,
    abandon_scan,
    ended_event,
    finish_attempt,
    ingest_collected,
    scan_counts,
    scheduled_scan,
    start_attempt,
)
from atesta_api.modules.scanning.api import rescore_reviews as rescore_org
from atesta_api.modules.scanning.api import snapshot_scores as score_scan
from atesta_core.dates import local_day
from procrastinate import Blueprint, JobContext, RetryStrategy
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from atesta_worker import antivirus, file_scans
from atesta_worker.context import org_session, outbox_session
from atesta_worker.scans import scan_config

SCAN_RETRIES = 3  # after 300, 600 and 900 s (scanner-connectors spec, Retries)
TRAINING_MAILS = 50  # in one job: about ten seconds of the lane every other job shares
DONE_JOBS_HOURS = 7 * 24  # what a finished job says is in the audit log and the events above
FAILED_JOBS_HOURS = 90 * 24  # long enough to investigate one
RUNNER_ERROR_EXIT = 20  # a runner that raises counts as a failed engine run: transient
scan_events = logging.getLogger("atesta.scan")
retention_events = logging.getLogger("atesta.retention")
file_scan_events = logging.getLogger("atesta.file_scans")


def _report(event: Mapping[str, str | int | None] | None) -> None:
    """Log scan.finished after its transaction committed. Ids and codes only (rule 2)."""
    if event is not None:
        scan_events.info(json.dumps(dict(event), sort_keys=True))


async def retry_stalled_jobs(context: JobContext, timestamp: int) -> None:
    """Retry jobs whose worker stopped sending heartbeats (scanner-connectors spec)."""
    manager = context.app.job_manager
    for job in await manager.get_stalled_jobs():
        await manager.retry_job(job)


async def forget_finished_jobs(context: JobContext, timestamp: int) -> None:
    """Delete old finished jobs with their events (issue 780): 3,168 periodic jobs a day would
    otherwise stay for good. A job that waits or runs is never deleted, whatever its age."""
    manager = context.app.job_manager
    await manager.delete_old_jobs(nb_hours=DONE_JOBS_HOURS)
    await manager.delete_old_jobs(
        nb_hours=FAILED_JOBS_HOURS,
        include_failed=True,
        include_cancelled=True,
        include_aborted=True,
    )


def snapshot_scores(organization_id: str, scan_id: str) -> None:
    """One snapshot per scoreable framework for an ingested scan. Idempotent per scan."""
    with org_session(organization_id, isolation_level="REPEATABLE READ") as session:
        score_scan(session, uuid.UUID(scan_id))


def _attempt(organization_id: str, scan_id: str, *, attempt: int, final: bool) -> None:
    """run_scan steps 1 to 3: two short transactions around a runner call with none open."""
    config = scan_config()
    org, scan = uuid.UUID(organization_id), uuid.UUID(scan_id)
    with org_session(organization_id) as session:
        started = start_attempt(
            session,
            org,
            scan,
            attempt=attempt,
            store=config.store,
            expected_root=config.expected_root,
            m365_credential_ref=config.m365_credential_ref,
        )
    _report(started.finished)
    if started.job is None:
        return  # past running, or blocked for good: never retried
    try:
        exit_code = config.runner.run(started.job)
    except Exception as error:  # noqa: BLE001 - any runner fault is one failed engine run
        scan_events.warning("scan runner raised %s", type(error).__name__)
        exit_code = RUNNER_ERROR_EXIT
    with org_session(organization_id) as session:
        outcome = finish_attempt(session, started.job, exit_code, final=final, store=config.store)
    _report(outcome.finished)
    if outcome.retry:
        raise ScanTransientError(f"scan {scan_id} attempt {attempt} exited {exit_code}")


def run_scan(context: JobContext, organization_id: str, scan_id: str) -> None:
    """One attempt of a scan. A job that ends without a result fails its scan, so no scan stays
    queued or running for good; ids that do not match find no scan and are never retried."""
    previous = context.job.attempts
    final = previous >= SCAN_RETRIES
    try:
        _attempt(organization_id, scan_id, attempt=previous + 1, final=final)
    except (ScanTransientError, ScanNotFoundError):
        raise
    except Exception as error:
        if isinstance(error, OperationalError) and not final:
            raise  # retried like a transient engine failure
        with org_session(organization_id) as session:
            event = abandon_scan(session, uuid.UUID(scan_id))
        _report(event)
        raise


def ingest_scan(organization_id: str, scan_id: str) -> None:
    """Ingest a collected scan; scan.finished is logged once, by the call that closed it."""
    config = scan_config()
    org, scan = uuid.UUID(organization_id), uuid.UUID(scan_id)
    with org_session(organization_id) as session:
        already = ended_event(session, scan)
        ingest_collected(session, org, scan, store=config.store, root=config.expected_root)
        event = None if already is not None else ended_event(session, scan)
    _report(event)


def schedule_scan(organization_id: str, connection_id: str) -> None:
    """Daily scan of an active connection; defers itself 24 h ahead (queueing_lock sched:<id>)."""
    with org_session(organization_id) as session:
        scheduled_scan(session, uuid.UUID(organization_id), uuid.UUID(connection_id))


def rescore_reviews(organization_id: str) -> None:
    """A correction of the latest scan's snapshots after a review. A retry adds one more link."""
    with org_session(organization_id, isolation_level="REPEATABLE READ") as session:
        rescore_org(session, uuid.UUID(organization_id))


def notify_event(organization_id: str, event_id: str) -> None:
    """Email owners and admins about one audit event (notifications spec PR 2)."""
    with org_session(organization_id) as session:
        handle_event(
            session, uuid.UUID(organization_id), uuid.UUID(event_id), now=datetime.now(UTC)
        )


def email_invitation(organization_id: str, invitation_id: str) -> None:
    """Email one invitation (customer-experience spec). A mail error rolls back and is retried."""
    with org_session(organization_id) as session:
        send_invitation(
            session, uuid.UUID(organization_id), uuid.UUID(invitation_id), now=datetime.now(UTC)
        )


def email_closure_event(organization_id: str, event_id: str) -> None:
    """Tell the owners that their closure started or was cancelled (customer-experience spec).
    Who was emailed is committed first, so the retry reaches only those who were not."""
    with org_session(organization_id) as session:
        done = email_closure(
            session, uuid.UUID(organization_id), uuid.UUID(event_id), now=datetime.now(UTC)
        )
    if not done:
        raise MailSendError("mail_down", retry=True)


def notify_support_team(organization_id: str, message_id: str) -> None:
    """Tell the team that a customer waits for an answer (customer-experience spec)."""
    with org_session(organization_id) as session:
        email_support_team(session, uuid.UUID(organization_id), uuid.UUID(message_id))


def email_training(organization_id: str, campaign_id: str) -> None:
    """A training's emails, first or reminder (employee-training spec). Each is sent and marked in
    a transaction of its own; a long list gives way to other jobs between batches."""
    org = uuid.UUID(organization_id)
    with org_session(organization_id) as session:
        owed = owed_training_mail(session, org, uuid.UUID(campaign_id), now=datetime.now(UTC))
    for recipient in owed[:TRAINING_MAILS]:
        with org_session(organization_id) as session:
            mail_training(session, org, recipient, now=datetime.now(UTC))
    if len(owed) > TRAINING_MAILS:
        with org_session(organization_id) as session:
            queue_training_mail(session, org, uuid.UUID(campaign_id))


def notify_clock(organization_id: str, incident_id: str) -> None:
    """Email the incident clock milestones owed now; recomputed, so a met clock sends nothing."""
    with org_session(organization_id) as session:
        view = incident_clocks(session, uuid.UUID(organization_id), uuid.UUID(incident_id))
        if view is not None:
            now = datetime.now(UTC)
            queue_clock_chat(session, uuid.UUID(organization_id), view, now=now)
            send_clock_notices(session, uuid.UUID(organization_id), view, now=now)


def _weekly_facts(session: Session, org: uuid.UUID, now: datetime) -> WeeklyFacts:
    week = weekly_compliance(session, org, today=local_day(now))
    return WeeklyFacts(
        frameworks=week.frameworks,
        scans=scan_counts(session, org, since=now - timedelta(days=7)),
        inactive_connections=inactive_connection_count(session),
        due_soon=week.due_soon,
        overdue=week.overdue,
    )


def _daily_mail(session: Session, org: uuid.UUID, now: datetime) -> None:
    """What the service owes first (a closure, the trial's end); then the due digest, new
    amendments, on Monday the weekly summary and, at the start of a month, the report on the one
    that ended. Whatever mail could not take is tried again: an amendment
    every day until someone reviews it, the rest later the same day. Trainings
    write in jobs of their own."""
    remind_closure(session, org, now=now)
    remind_trial(session, org, now=now)
    today = local_day(now)
    items = due_items(session, org, notice_days(today))
    queue_due_chat(session, org, items, now=now)
    send_due_digest(session, org, items, now=now)
    amendments = law_notices(session, org)
    send_law_notices(session, org, amendments, now=now)
    if today.weekday() == 0:
        queue_weekly_chat(session, org, now=now)
        send_weekly_summary(session, org, _weekly_facts(session, org, now), now=now)
    if is_report_day(today):
        report = monthly_facts(session, org, reported_month(today))
        if report is not None:
            send_monthly_report(session, org, report, now=now)
    queue_training_reminders(session, org, now=now)
    retry_daily_mail(session, org, now=now, amendments=[a.id for a in amendments])


def retry_daily(organization_id: str) -> None:
    """The day's digest and summary again, for whoever mail did not reach at 08:00."""
    now = datetime.now(UTC)
    if is_retry_slot(now):
        with org_session(organization_id) as session:
            _daily_mail(session, uuid.UUID(organization_id), now)


def notify_daily(organization_id: str) -> None:
    """The organization's daily job. 08:00 in Madrid: the due digest, new amendments, the weekly
    summary on Monday and the monthly report at the start of a month; then re-arm. After that, in
    its own transaction, the key usage log loses the rows older than 90 days (issue 353), and in
    another the accounts last seen 24 months ago go (account-reading spec), so mail and retention
    never hold each other back."""
    org = uuid.UUID(organization_id)
    now = datetime.now(UTC)
    with org_session(organization_id) as session:
        if is_send_slot(now):  # a chain started at another hour only re-arms
            _daily_mail(session, org, now)
        defer_daily(session, org, now=now)
    with org_session(organization_id) as session:
        expired = expire_key_usage(session, org, now=now)
    if expired:  # ids and counts only (rule 2), logged after the delete committed
        retention_events.info(
            json.dumps(
                {"event": "key_usage.expired", "organization_id": organization_id, "rows": expired},
                sort_keys=True,
            )
        )
    with org_session(organization_id) as session:
        erased = expire_accounts(session, org, now=now)
    if erased:
        retention_events.info(
            json.dumps(
                {"event": "accounts.expired", "organization_id": organization_id, "rows": erased},
                sort_keys=True,
            )
        )


def deliver_webhook(organization_id: str, delivery_id: str) -> None:
    """One attempt at one webhook notice (api-integrators spec): two short transactions around a
    request to an address the customer chose. The outcome defers the next attempt, if any."""
    org, delivery = uuid.UUID(organization_id), uuid.UUID(delivery_id)
    with org_session(organization_id) as session:
        request = take_delivery(session, org, delivery, now=datetime.now(UTC))
    if request is None:
        return
    outcome = send_webhook(request)
    with org_session(organization_id) as session:
        finish_delivery(session, org, delivery, outcome, now=datetime.now(UTC))


def notify_assigned(organization_id: str) -> None:
    """Tell each linked person what others assigned to them since they were last told
    (chat-notices spec)."""
    org = uuid.UUID(organization_id)
    with org_session(organization_id) as session:
        now, again = datetime.now(UTC), False
        for person, since, until in assignment_windows(session, org, now=now):
            if person.user_id is not None:
                found = assigned_measures(session, org, person.user_id, since, until)
                queue_assigned_chat(session, person, since, until, bool(found))
                again |= bool(assigned_measures(session, org, person.user_id, since, now))
        if again:  # what was assigned while this job waited asked for no job of its own
            defer_assigned(session, org)


def _chat_notice(session: Session, work: ChatWork, now: datetime) -> ChatNotice | None:
    """What a chat message says now, from the same facts as the emails; None when it no longer
    applies: another day, a deadline met, a measure passed on."""
    org, profile = work.organization_id, work.profile
    if work.kind == "due_digest":
        today = local_day(now)
        if work.key != today.isoformat():
            return None
        items = due_items(session, org, notice_days(today))
        return due_notice(due_for(items, work.user_id, work.role), profile, org)
    if work.kind == "weekly_summary":
        if work.key != week_key(local_day(now)):
            return None
        return weekly_notice(_weekly_facts(session, org, now), profile, org)
    if work.kind == "incident_clock":
        incident_id, told = read_clock_key(work.key)
        view = incident_clocks(session, org, incident_id)
        if view is None or view.closed:
            return None
        still = told & owed_notices(view, now)
        return clock_notice(view, still, profile, org, named=work.user_id is not None)
    if work.kind == "assignment" and work.user_id is not None:
        since, until = (datetime.fromisoformat(moment) for moment in work.key.split("/"))
        measures = assigned_measures(session, org, work.user_id, since, until)
        return assigned_notice(measures, profile, org)
    return sample_notice(profile, org, channel=work.user_id is None)


def deliver_chat(organization_id: str, delivery_id: str) -> None:
    """One attempt at one Slack or Teams message (chat-notices spec): two short transactions
    around a request to the platform. The outcome defers the next attempt, if any."""
    org, delivery = uuid.UUID(organization_id), uuid.UUID(delivery_id)
    now = datetime.now(UTC)
    with org_session(organization_id) as session:
        work = open_delivery(session, org, delivery, now=now)
        if work is None:
            return
        request = compose_request(session, work, _chat_notice(session, work, now), now=now)
    if request is None:
        return
    outcome = send_chat(request)
    with org_session(organization_id) as session:
        finish_chat(session, org, delivery, outcome, now=datetime.now(UTC))


def poll_file_scans(timestamp: int) -> None:
    """Drain GuardDuty's malware scan results (evidence-malware-scanning spec). Counts only."""
    config = file_scans.file_scan_config()
    if config is None:
        return
    counts = file_scans.drain(config.queue, lambda body: file_scans.handle(body, config.bucket))
    if any(counts.values()):
        file_scan_events.info(json.dumps({"event": "file_scans.polled", **counts}, sort_keys=True))


def scan_file(organization_id: str, evidence_id: str) -> None:
    """Scan one uploaded file with our own antivirus (eu-hosting spec). It keeps no transaction open
    while the antivirus reads. An outage raises, and the file stays pending until a retry works."""
    status = antivirus.scan(organization_id, evidence_id)
    if status is not None:  # never the key or what was found: names are the customer's (rule 2)
        event = {
            "event": "file_scans.scanned",
            "status": status,
            "organization_id": organization_id,
        }
        file_scan_events.info(json.dumps(event, sort_keys=True))


def send_service_notices(timestamp: int) -> None:
    """Drain the service notice outbox (ADR-012 amendment 12): each notice in its organization's
    own transaction, so one failure leaves the others sent and itself pending for the next run.
    While mail is down the run stops at the first notice it cannot send, instead of waiting on
    each of them."""
    with outbox_session() as session:
        pending = pending_service_notices(session)
    for notice in pending:
        with org_session(str(notice.organization_id)) as session:
            if not send_service_notice(session, notice, now=datetime.now(UTC)):
                return


def make_blueprint() -> Blueprint:
    """A fresh blueprint per app: Procrastinate renames task objects when an app adds them.

    Task names are explicit, so the task_name stored with each job never depends on the
    module path.
    """
    blueprint = Blueprint()
    task = blueprint.task(name="retry_stalled_jobs", queue="maintenance", pass_context=True)
    blueprint.periodic(cron="*/5 * * * *")(task(retry_stalled_jobs))
    # At night, after the database's backup window (infra/modules/rds).
    forget = blueprint.task(name="forget_finished_jobs", queue="maintenance", pass_context=True)
    blueprint.periodic(cron="17 3 * * *")(forget(forget_finished_jobs))
    # Transient database errors only (serialization failures, lost connections). A scan the
    # ids do not find is never retried.
    transient = RetryStrategy(max_attempts=3, retry_exceptions={OperationalError})
    blueprint.task(name="snapshot_scores", queue="scans", retry=transient)(snapshot_scores)
    blueprint.task(name="rescore_reviews", queue="scans", retry=transient)(rescore_reviews)
    blueprint.task(name="ingest_scan", queue="scans", retry=transient)(ingest_scan)
    # A lost schedule job would end the daily chain for good: transient database errors retry.
    blueprint.task(name="schedule_scan", queue="scans", retry=transient)(schedule_scan)
    scan_retry = RetryStrategy(
        max_attempts=SCAN_RETRIES,
        wait=300,
        linear_wait=300,
        retry_exceptions={ScanTransientError, OperationalError},
    )
    run = blueprint.task(name="run_scan", queue=RUN_QUEUE, retry=scan_retry, pass_context=True)
    run(run_scan)
    # Each delivery is claimed once, so a retried notification job never emails twice.
    blueprint.task(name="notify_event", queue="notifications", retry=transient)(notify_event)
    blueprint.task(name="notify_clock", queue="notifications", retry=transient)(notify_clock)
    # Mail down for a while: tried again for about an hour, then the copied link is what is left.
    mail = RetryStrategy(
        max_attempts=6, exponential_wait=5, retry_exceptions={MailSendError, OperationalError}
    )
    blueprint.task(name="email_invitation", queue="notifications", retry=mail)(email_invitation)
    blueprint.task(name="email_closure", queue="notifications", retry=mail)(email_closure_event)
    blueprint.task(name="email_support_team", queue="notifications", retry=mail)(
        notify_support_team
    )
    blueprint.task(name="email_training", queue="notifications", retry=mail)(email_training)
    # A lost daily job would end the chain: transient database errors retry, as schedule_scan.
    blueprint.task(name="notify_daily", queue="notifications", retry=transient)(notify_daily)
    blueprint.task(name="retry_daily_mail", queue="notifications", retry=transient)(retry_daily)
    # A failed attempt defers the next one itself; only lost database work is retried here.
    blueprint.task(name="deliver_webhook", queue="webhooks", retry=transient)(deliver_webhook)
    blueprint.task(name="notify_assigned", queue="notifications", retry=transient)(notify_assigned)
    blueprint.task(name="deliver_chat", queue="notifications", retry=transient)(deliver_chat)
    # Every minute; an unfinished message stays in SQS, so the job itself is never retried.
    poll = blueprint.task(name="poll_file_scans", queue="files")
    blueprint.periodic(cron="* * * * *")(poll(poll_file_scans))
    # Until it works: a file without a result cannot be downloaded. Each wait is a minute longer.
    until_scanned = RetryStrategy(
        wait=60,
        linear_wait=60,
        retry_exceptions={
            antivirus.AntivirusUnavailableError,
            StoreUnavailableError,
            OperationalError,
        },
    )
    blueprint.task(name="scan_file", queue="files", retry=until_scanned)(scan_file)
    # Every minute; an unsent notice stays in the outbox, so the job itself is never retried.
    # One run waits at a time, so they do not pile up while mail is down.
    notices = blueprint.task(
        name="send_service_notices", queue="notifications", queueing_lock="send_service_notices"
    )
    blueprint.periodic(cron="* * * * *")(notices(send_service_notices))
    return blueprint
