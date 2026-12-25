"""Webhooks (api-integrators spec, part B; ADR-018), on real PostgreSQL with RLS: what is queued,
for whom, and what happens to each notice. The posting itself is in tests/test_webhook_send.py."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.identity.api import ContextReason, enter_org_context
from atesta_api.modules.notifications.api import (
    WebhookKeys,
    WebhookOutcome,
    WebhookRequest,
    configure_webhooks,
    finish_delivery,
    take_delivery,
)
from atesta_api.modules.notifications.models import WebhookDelivery
from atesta_api.modules.notifications.webhooks import (
    EVENT_TYPES,
    PUBLISHED,
    RETRIES,
    notice_body,
)
from atesta_api.platform.audit import record
from atesta_worker import context, jobs
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_api_keys_v2 import bearer, make_key
from .test_corrective_actions import Actions
from .test_members import events, org_with
from .test_notify_events import mailer as mailer
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import pack as pack

KEYS = WebhookKeys(bytes(range(32)))
URL = "https://hooks.example.com/in/s3cret-path?token=abc"
OK, FAIL = WebhookOutcome(204, None), WebhookOutcome(500, "http_status")


@pytest.fixture(autouse=True)
def webhooks_on() -> Iterator[None]:
    configure_webhooks(KEYS, "https://app.example.com/")
    yield
    configure_webhooks(None)


@pytest.fixture
def worker(app_engine: Engine) -> Iterator[None]:
    context.configure(app_engine)
    yield
    context._factory = None


def base(org: str) -> str:
    return f"/api/v1/orgs/{org}/webhooks"


def add(client: TestClient, org: str, sub: str, *chosen: str) -> dict[str, Any]:
    body = {"url": URL, "description": "SIEM", "events": list(chosen or EVENT_TYPES)}
    response = client.post(base(org), json=body, headers=auth(sub))
    assert response.status_code == 201, response.text
    return dict(response.json())


def incident(client: TestClient, org: str, sub: str, title: str = "Caída") -> str:
    aware = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    body = {"title": title, "aware_at": aware, "significant": True, "personal_data": False}
    response = client.post(f"/api/v1/orgs/{org}/incidents", json=body, headers=auth(sub))
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def deliveries(superuser: Engine, org: str) -> list[Any]:
    query = "SELECT * FROM webhook_deliveries WHERE organization_id = :o ORDER BY created_at, id"
    with superuser.connect() as conn:
        return list(conn.execute(text(query), {"o": org}).all())


def queued_jobs(superuser: Engine, delivery: object) -> list[Any]:
    with superuser.connect() as conn:
        return list(
            conn.execute(
                text(
                    "SELECT priority, queue_name, args, scheduled_at FROM procrastinate_jobs"
                    " WHERE task_name = 'atesta:deliver_webhook' AND args->>'delivery_id' = :d"
                    " ORDER BY id"
                ),
                {"d": str(delivery)},
            ).all()
        )


class Clock:
    """Runs the attempts of one delivery with a given answer, moving time to each one's turn."""

    def __init__(self, factory: sessionmaker[Session], org: str, delivery: uuid.UUID) -> None:
        self.factory, self.org, self.delivery = factory, uuid.UUID(org), delivery
        self.now = datetime.now(UTC) + timedelta(seconds=1)

    def _session(self) -> Session:
        session = self.factory()
        session.begin()
        enter_org_context(session, self.org, ContextReason.JOB)
        return session

    def take(self) -> WebhookRequest | None:
        with self._session() as session, session.begin_nested():
            request = take_delivery(session, self.org, self.delivery, now=self.now)
            session.commit()
        return request

    def finish(self, outcome: WebhookOutcome) -> None:
        with self._session() as session:
            finish_delivery(session, self.org, self.delivery, outcome, now=self.now)
            session.commit()

    def attempt(self, outcome: WebhookOutcome) -> WebhookRequest | None:
        request = self.take()
        if request is not None:
            self.finish(outcome)
        return request


# --- registering an address ----------------------------------------------------------------


def test_an_admin_adds_an_address_and_sees_its_secret_once(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, adm="admin", mem="member")
    made = add(client, org, subs["adm"], "scan.failed", "incident.created")
    assert made["secret"] == KEYS.secret(uuid.UUID(made["endpoint"]["id"]), 1)
    assert made["endpoint"]["events"] == ["incident.created", "scan.failed"]
    listed = client.get(base(org), headers=auth(subs["owner"]))
    assert listed.json() == {"enabled": True, "limit": 5, "endpoints": [made["endpoint"]]}
    assert "whsec_" not in listed.text
    assert client.get(base(org), headers=auth(subs["mem"])).status_code == 403
    with superuser.connect() as conn:
        stored = conn.execute(
            text(
                "SELECT row_to_json(w)::text || (SELECT string_agg(metadata::text, '') FROM"
                " audit_events WHERE organization_id = :o) FROM webhook_endpoints w"
                " WHERE organization_id = :o"
            ),
            {"o": org},
        ).scalar_one()
        audited = conn.execute(
            text("SELECT metadata FROM audit_events WHERE action = 'webhook.created'"),
        ).scalars()
        assert made["secret"].removeprefix("whsec_") not in stored
        assert all("s3cret-path" not in json.dumps(m) for m in audited)


@pytest.mark.parametrize(
    "change",
    [
        {"url": "http://hooks.example.com"},
        {"url": "https://10.0.0.1/"},
        {"url": "https://localhost/"},
        {"events": []},
        {"events": ["scan.failed", "scan.failed"]},
        {"events": ["webhook.test"]},
        {"events": ["requirement.assessed"]},
        {"description": "  "},
    ],
)
def test_a_bad_address_or_event_is_refused(
    client: TestClient, superuser: Engine, change: dict[str, object]
) -> None:
    org, subs = org_with(client, superuser)
    body = {"url": URL, "description": "SIEM", "events": ["scan.failed"], **change}
    refused = client.post(base(org), json=body, headers=auth(subs["owner"]))
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "request.invalid")
    assert "s3cret-path" not in refused.text


def test_five_addresses_at_most_and_removing_one_makes_room(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    made = [add(client, org, subs["owner"], "scan.failed") for _ in range(5)]
    body = {"url": URL, "description": "SIEM", "events": ["scan.failed"]}
    refused = client.post(base(org), json=body, headers=auth(subs["owner"]))
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        409,
        "notifications.webhook_limit",
    )
    url = f"{base(org)}/{made[0]['endpoint']['id']}"
    assert client.delete(url, headers=auth(subs["owner"])).status_code == 204
    assert client.delete(url, headers=auth(subs["owner"])).status_code == 404
    add(client, org, subs["owner"], "scan.failed")


def test_without_the_key_nothing_is_offered_or_queued(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    made = add(client, org, subs["owner"])
    configure_webhooks(None)
    assert client.get(base(org), headers=auth(subs["owner"])).json()["enabled"] is False
    body = {"url": URL, "description": "SIEM", "events": ["scan.failed"]}
    for path, sent in (("", body), (f"/{made['endpoint']['id']}/test", None)):
        refused = client.post(base(org) + path, json=sent, headers=auth(subs["owner"]))
        assert refused.json()["detail"]["code"] == "notifications.webhooks_off"
    incident(client, org, subs["owner"])
    assert deliveries(superuser, org) == []


# --- what is queued ------------------------------------------------------------------------


def test_a_change_queues_one_notice_for_each_address_that_chose_it(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    wants = add(client, org, subs["owner"], "incident.created")["endpoint"]["id"]
    add(client, org, subs["owner"], "scan.failed")
    add(client, other, other_subs["owner"], "incident.created")
    made = incident(client, org, subs["owner"], "Nombre de cliente")
    [row] = deliveries(superuser, org)
    assert (str(row.endpoint_id), row.event_type, row.object_type, row.object_id, row.status) == (
        wants,
        "incident.created",
        "incident",
        made,
        "pending",
    )
    assert deliveries(superuser, other) == []
    [job] = queued_jobs(superuser, row.id)
    assert (job.priority, job.queue_name) == (-10, "webhooks")
    assert job.args == {"organization_id": org, "delivery_id": str(row.id)}


def test_a_corrective_action_is_told_when_it_opens_and_when_it_closes(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    """What a rule in the customer's own Jira turns into an issue (#754)."""
    org, subs = org_with(client, superuser)
    add(client, org, subs["owner"], "corrective_action.created", "corrective_action.closed")
    actions = Actions(client, org, pack)
    made = actions.post(subs["owner"], {"title": "Activar MFA en Contoso"})
    actions.post(subs["owner"], {"outcome": "done", "note": "Hecho"}, f"/{made['id']}/close")
    general = client.post(  # a task of nobody's failure is not a corrective action
        f"/api/v1/orgs/{org}/tasks", json={"title": "Order chairs"}, headers=auth(subs["owner"])
    )
    assert general.status_code == 201, general.text
    told = {row.event_type: row for row in deliveries(superuser, org)}
    assert set(told) == {"corrective_action.created", "corrective_action.closed"}
    assert {(r.object_type, r.object_id) for r in told.values()} == {
        ("corrective_action", made["id"])
    }


def test_a_change_made_with_an_api_key_is_told_too(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    add(client, org, subs["owner"], "access_review.created")
    key = make_key(client, org, subs["owner"], ["routines:write"])
    review = {"title": "T", "system": "S", "accounts": [{"account": "ana"}]}
    created = client.post("/api/v1/access-reviews", json=review, headers=bearer(key["token"]))
    assert created.status_code == 201
    assert [d.object_id for d in deliveries(superuser, org)] == [created.json()["id"]]


def test_a_change_rolled_back_queues_nothing(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    add(client, org, subs["owner"])
    with db_commit() as session:
        enter_org_context(session, uuid.UUID(org), ContextReason.JOB)
        record(
            session,
            organization_id=uuid.UUID(org),
            action="scan.failed",
            target_type="scan",
            target_id="x",
        )
        session.rollback()
    assert deliveries(superuser, org) == []


def test_every_public_event_has_a_source_and_every_source_is_public() -> None:
    assert set(PUBLISHED.values()) == set(EVENT_TYPES)


# --- delivery ------------------------------------------------------------------------------


def pending(client: TestClient, superuser: Engine) -> tuple[str, str, str, uuid.UUID]:
    """An organization with one address and one notice waiting: org, owner, address, delivery."""
    org, subs = org_with(client, superuser)
    endpoint = add(client, org, subs["owner"], "incident.created")["endpoint"]["id"]
    incident(client, org, subs["owner"], "Nombre de cliente")
    [row] = deliveries(superuser, org)
    return org, subs["owner"], endpoint, row.id


def test_a_notice_carries_ids_only_and_its_signature(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, _, endpoint, delivery = pending(client, superuser)
    request = Clock(db_commit, org, delivery).attempt(OK)
    assert request is not None and request.url == URL
    [row] = deliveries(superuser, org)
    body = json.loads(request.body)
    assert body == {
        "type": "incident.created",
        "timestamp": row.occurred_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "data": {
            "object": "incident",
            "id": row.object_id,
            "organization_id": org,
            "url": f"https://app.example.com/app/incident?org={org}&id={row.object_id}",
        },
    }
    assert request.headers["webhook-id"] == str(row.event_id)
    signed = f"{row.event_id}.{request.headers['webhook-timestamp']}.".encode() + request.body
    assert request.headers["webhook-signature"] == KEYS.sign(uuid.UUID(endpoint), 1, signed)
    assert (row.status, row.attempts, row.last_status_code, row.next_attempt_at) == (
        "delivered",
        1,
        204,
        None,
    )


def test_the_link_of_each_kind_of_notice_holds_ids_only() -> None:
    org, target = uuid.uuid4(), str(uuid.uuid4())

    def data(kind: str) -> dict[str, str]:
        notice = WebhookDelivery(
            organization_id=org,
            event_type="x",
            object_type=kind,
            object_id=target,
            occurred_at=datetime.now(UTC),
        )
        return dict(json.loads(notice_body(notice))["data"])

    assert data("corrective_action")["url"] == f"https://app.example.com/app/plan?org={org}"
    assert data("measure")["url"] == f"https://app.example.com/app/org?org={org}"
    configure_webhooks(KEYS)
    assert "url" not in data("measure")  # no address of the web: no link, never half of one


def test_a_failure_is_retried_on_the_published_schedule_then_ends_and_pauses(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    mailer: Any,
) -> None:
    org, owner, endpoint, delivery = pending(client, superuser)
    clock = Clock(db_commit, org, delivery)
    ids = set()
    for wait in RETRIES:
        request = clock.attempt(FAIL)
        assert request is not None
        ids.add(request.headers["webhook-id"])
        [row] = deliveries(superuser, org)
        planned = (row.next_attempt_at - clock.now).total_seconds()
        assert row.status == "pending" and wait <= planned <= wait * 1.1
        clock.now = row.next_attempt_at
    assert clock.attempt(FAIL) is not None
    [row] = deliveries(superuser, org)
    assert (row.status, row.attempts, row.last_error) == ("failed", 9, "http_status")
    assert len(ids) == 1
    assert len(queued_jobs(superuser, delivery)) == 9
    [shown] = client.get(base(org), headers=auth(owner)).json()["endpoints"]
    assert shown["paused_reason"] == "failing"
    assert events(superuser, org, "webhook.paused") == 1
    # The admins are told, by the host and never the address.
    with superuser.connect() as conn:
        event = conn.execute(
            text(
                "SELECT args->>'event_id' FROM procrastinate_jobs"
                " WHERE task_name = 'atesta:notify_event' AND args->>'organization_id' = :o"
            ),
            {"o": org},
        ).scalar_one()
    context.configure(db_commit.kw["bind"])
    jobs.notify_event(org, event)
    [message] = mailer.sent
    content = str(message)
    assert "hooks.example.com" in content and "s3cret-path" not in content
    # Nothing new is queued until a person turns it back on.
    incident(client, org, owner)
    assert len(deliveries(superuser, org)) == 1
    resumed = client.post(f"{base(org)}/{endpoint}/resume", headers=auth(owner)).json()
    assert (resumed["paused_at"], resumed["failing_since"]) == (None, None)
    incident(client, org, owner)
    assert len(deliveries(superuser, org)) == 2


def test_a_success_in_between_keeps_the_address_active(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, owner, _, first = pending(client, superuser)
    clock = Clock(db_commit, org, first)
    for _ in RETRIES:
        clock.attempt(FAIL)
        clock.now = deliveries(superuser, org)[0].next_attempt_at
    incident(client, org, owner)
    second = Clock(db_commit, org, deliveries(superuser, org)[1].id)
    second.now = clock.now
    second.attempt(OK)
    clock.attempt(FAIL)
    [shown] = client.get(base(org), headers=auth(owner)).json()["endpoints"]
    assert deliveries(superuser, org)[0].status == "failed" and shown["paused_at"] is None


def test_a_receiver_that_says_gone_is_paused_and_its_other_notices_cancelled(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, owner, _, first = pending(client, superuser)
    incident(client, org, owner)
    second = deliveries(superuser, org)[1].id
    Clock(db_commit, org, first).attempt(WebhookOutcome(410, "http_status"))
    [shown] = client.get(base(org), headers=auth(owner)).json()["endpoints"]
    assert shown["paused_reason"] == "gone"
    assert Clock(db_commit, org, second).attempt(OK) is None
    assert [d.status for d in deliveries(superuser, org)] == ["failed", "cancelled"]


@pytest.mark.parametrize("why", ["removed", "suspended", "off"])
def test_a_pending_notice_is_cancelled_when_it_may_no_longer_go(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], why: str
) -> None:
    org, owner, endpoint, delivery = pending(client, superuser)
    if why == "removed":
        client.delete(f"{base(org)}/{endpoint}", headers=auth(owner))
    elif why == "suspended":
        with superuser.begin() as conn:
            conn.execute(
                text(
                    "UPDATE organizations SET suspended_at = now(),"
                    " suspension_reason = 'non_payment' WHERE id = :o"
                ),
                {"o": org},
            )
    else:
        configure_webhooks(None)
    assert Clock(db_commit, org, delivery).take() is None
    assert [d.status for d in deliveries(superuser, org)] == ["cancelled"]


def test_a_worker_that_dies_midway_leaves_the_notice_to_be_sent_again(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, _, _, delivery = pending(client, superuser)
    clock = Clock(db_commit, org, delivery)
    first = clock.take()  # and the worker dies before recording the outcome
    assert first is not None
    clock.now += timedelta(seconds=30)
    assert clock.take() is None  # the retried job waits for the lease and defers itself
    assert len(queued_jobs(superuser, delivery)) == 2
    clock.now += timedelta(minutes=5)
    again = clock.attempt(OK)
    assert again is not None and again.headers["webhook-id"] == first.headers["webhook-id"]
    assert clock.take() is None  # delivered: a leftover job sends nothing


def test_a_rotated_secret_signs_beside_the_old_one_for_a_day(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, owner, endpoint, delivery = pending(client, superuser)
    rotated = client.post(f"{base(org)}/{endpoint}/secret", headers=auth(owner))
    assert rotated.json()["secret"] == KEYS.secret(uuid.UUID(endpoint), 2)
    again = client.post(f"{base(org)}/{endpoint}/secret", headers=auth(owner))
    assert (again.status_code, again.json()["detail"]["code"]) == (
        409,
        "notifications.webhook_rotating",
    )
    clock = Clock(db_commit, org, delivery)
    both = clock.attempt(FAIL)
    assert both is not None and len(both.headers["webhook-signature"].split(" ")) == 2
    clock.now += timedelta(hours=25)
    one = clock.attempt(OK)
    assert one is not None and len(one.headers["webhook-signature"].split(" ")) == 1


# --- the log, by hand ----------------------------------------------------------------------


def test_the_test_button_queues_one_test_notice_at_a_time(
    client: TestClient, superuser: Engine, monkeypatch: pytest.MonkeyPatch, worker: None
) -> None:
    org, subs = org_with(client, superuser)
    endpoint = add(client, org, subs["owner"], "scan.failed")["endpoint"]["id"]
    url = f"{base(org)}/{endpoint}"
    sent = client.post(f"{url}/test", headers=auth(subs["owner"]))
    assert (sent.status_code, sent.json()["event_type"]) == (202, "webhook.test")
    waiting = client.post(f"{url}/test", headers=auth(subs["owner"]))
    assert waiting.json()["detail"]["code"] == "notifications.webhook_pending"
    seen: list[WebhookRequest] = []

    def answer(request: WebhookRequest) -> WebhookOutcome:
        seen.append(request)
        return WebhookOutcome(None, "address")

    monkeypatch.setattr(jobs, "send_webhook", answer)
    jobs.deliver_webhook(org, sent.json()["id"])  # the worker's own job, end to end
    assert json.loads(seen[0].body)["type"] == "webhook.test"
    [shown] = client.get(f"{url}/deliveries", headers=auth(subs["owner"])).json()
    assert (shown["status"], shown["attempts"], shown["last_error"]) == ("pending", 1, "address")


def test_a_finished_notice_is_sent_again_with_the_same_id(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, owner, endpoint, delivery = pending(client, superuser)
    url = f"{base(org)}/{endpoint}/deliveries/{delivery}/resend"
    early = client.post(url, headers=auth(owner))
    assert early.json()["detail"]["code"] == "notifications.webhook_pending"
    clock = Clock(db_commit, org, delivery)
    first = clock.attempt(OK)
    assert client.post(url, headers=auth(owner)).status_code == 202
    second = clock.attempt(OK)
    assert first is not None and second is not None
    assert first.headers["webhook-id"] == second.headers["webhook-id"]
    [row] = deliveries(superuser, org)
    assert (row.status, row.attempts) == ("delivered", 1)


def test_nobody_reaches_another_organizations_webhooks(
    client: TestClient, superuser: Engine
) -> None:
    org, _, endpoint, delivery = pending(client, superuser)
    mine, subs = org_with(client, superuser)
    for method, path in (
        ("DELETE", ""),
        ("POST", "/secret"),
        ("POST", "/resume"),
        ("POST", "/test"),
        ("GET", "/deliveries"),
        ("POST", f"/deliveries/{delivery}/resend"),
    ):
        response = client.request(
            method, f"{base(mine)}/{endpoint}{path}", headers=auth(subs["owner"])
        )
        assert response.status_code == 404, path
    assert [d.status for d in deliveries(superuser, org)] == ["pending"]
