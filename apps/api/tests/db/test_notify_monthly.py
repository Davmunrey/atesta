"""The monthly report by email (management-report spec, amendment 1; #607)."""

import uuid
from datetime import UTC, date, datetime, timedelta

from atesta_api.modules.compliance.api import monthly_facts
from atesta_api.modules.notifications.api import (
    FrameworkMonth,
    MemoryMailer,
    MonthlyFacts,
    is_report_day,
    reported_month,
    send_monthly_report,
)
from atesta_api.platform.clock import local_today
from atesta_core.dates import add_months
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import org_with
from .test_notify_daily import in_org
from .test_notify_daily import mailer as mailer
from .test_notify_outage import Flaky, statuses
from .test_notify_outage import flaky as flaky
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import assessment, base
from .test_requirement_register import pack as pack

FIRST = datetime(2027, 1, 1, 7, 0, tzinfo=UTC)
FACTS = MonthlyFacts(
    month=date(2026, 12, 1),
    frameworks=[FrameworkMonth(name="Marco", total=73, assessed=50, implemented=30, change=-2)],
    done=12,
    done_before=9,
    actions=(4, 1, 3),
    register=(7, 3),
    risks=(2, 1),
    objectives=(1, 3),
    due_soon=5,
    undated=8,
    overdue=2,
)


def test_the_first_three_days_report_on_the_month_that_ended() -> None:
    assert [is_report_day(date(2027, 1, d)) for d in (1, 3, 4)] == [True, True, False]
    assert reported_month(date(2027, 1, 1)) == "2026-12"
    assert reported_month(date(2027, 3, 31)) == "2027-02"


def test_owners_and_administrators_get_one_email_a_month(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], mailer: MemoryMailer
) -> None:
    org, subs = org_with(client, superuser, adm="admin", mem="member")
    later = MonthlyFacts(month=date(2027, 1, 1), done=1)
    with in_org(db_commit, org) as session:
        for now in (FIRST, FIRST + timedelta(days=1)):  # made up for, never sent twice
            send_monthly_report(session, uuid.UUID(org), FACTS, now=now)
        session.commit()
    assert len(mailer.sent) == 2
    mail = mailer.sent[0]
    assert "diciembre de 2026" in mail.subject
    for figure in ("30 de 73", "2 menos", "12", "9", "7 abiertos y 3 por encima", "sin fecha: 8"):
        assert figure in mail.body, mail.body
    assert f"/app/report?org={org}&month=2026-12" in mail.body
    assert "evaluación de conformidad" in mail.body
    root = f"/api/v1/orgs/{org}/notifications/preferences"
    off = client.put(
        root, json={"kind": "monthly_report", "enabled": False}, headers=auth(subs["adm"])
    )
    assert off.status_code == 200, off.text
    with in_org(db_commit, org) as session:
        send_monthly_report(session, uuid.UUID(org), later, now=datetime(2027, 2, 1, 7, tzinfo=UTC))
        session.commit()
    assert len(mailer.sent) == 3  # only the owner
    assert "Riesgos" not in mailer.sent[-1].body and "Objetivos" not in mailer.sent[-1].body


def test_two_days_without_mail_do_not_lose_the_report(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], flaky: Flaky
) -> None:
    org, _ = org_with(client, superuser)

    def job() -> None:
        with in_org(db_commit, org) as session:
            send_monthly_report(session, uuid.UUID(org), FACTS, now=FIRST)
            session.commit()

    job()
    with superuser.begin() as conn:
        # Delivery rows are fixed once written: the trigger is off only to backdate this one.
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(
            text(
                "UPDATE notification_deliveries SET created_at = now() - interval '47 hours'"
                " WHERE organization_id = :o"
            ),
            {"o": org},
        )
    job()
    assert statuses(superuser, org) == ["queued"]
    flaky.down = False
    job()
    assert (len(flaky.sent), statuses(superuser, org)) == (1, ["sent"])


def test_the_email_says_what_the_page_says_and_nothing_when_there_is_nothing(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], pack: str
) -> None:
    org, subs = org_with(client, superuser)
    month = local_today().strftime("%Y-%m")
    with in_org(db_commit, org) as session:
        assert monthly_facts(session, uuid.UUID(org), "2020-01") is None
    client.post(base(org, pack) + "/register/m.cat", json=assessment(), headers=auth(subs["owner"]))
    with in_org(db_commit, org) as session:
        found = monthly_facts(session, uuid.UUID(org), month)
    last_month = add_months(local_today(), -1).strftime("%Y-%m")
    with in_org(db_commit, org) as session:  # it joined this month
        assert monthly_facts(session, uuid.UUID(org), last_month) is None
    assert found is not None and found.month == local_today().replace(day=1)
    [framework] = found.frameworks
    assert (framework.assessed, framework.implemented, framework.change) == (1, 1, 1)
    assert (found.actions, found.risks, found.objectives) == (None, None, None)
    assert found.register is None
    page = client.get(f"/api/v1/orgs/{org}/report?month={month}", headers=auth(subs["owner"]))
    assert sum(page.json()["done"].values()) == found.done
