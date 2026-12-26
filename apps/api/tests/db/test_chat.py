"""Notices in Slack and Teams (chat-notices spec, issues 629 and 630), on real PostgreSQL with RLS:
connecting, who is told what, what a press records and what happens when a platform fails.

The real API, worker and clients run against the simulator, which signs its requests as the
platforms document. What a request must prove is in tests/test_chat_apps.py.
"""

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from atesta_api.modules.compliance.api import due_items, incident_clocks
from atesta_api.modules.identity.api import ContextReason, enter_org_context
from atesta_api.modules.notifications.api import MemoryMailer, notice_days
from atesta_api.modules.notifications.chat import (
    RETRIES,
    configure_chat,
    queue_clock_chat,
    queue_due_chat,
)
from atesta_api.modules.notifications.chat_config import ChatConfig
from atesta_api.modules.notifications.chat_links import (
    MAX_CHANNELS,
    ChatLink,
    connect_slack,
    seal_link,
)
from atesta_api.modules.notifications.chat_slack import SlackInstall
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_core.dates import MADRID
from atesta_worker import context, jobs
from chat_support import WEB, fake_chat, link_in, press, simulated
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_members import events, org_with, uid
from .test_notify_events import mailer as mailer
from .test_org_standing import end_trial
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import SCOPE
from .test_requirement_register import base as register
from .test_requirement_register import pack as pack
from .test_routines_b import clock_pack as clock_pack

SLACK_CHANNEL = "C0CUMPLE"
TEAMS_CHANNEL = "19:cumplimiento@thread.tacv2"


@dataclass
class Chat:
    """One organization, its people and the platforms where they talk."""

    client: TestClient
    superuser: Engine
    factory: sessionmaker[Session]
    sim: Any
    config: ChatConfig
    org: str
    subs: dict[str, str]

    # --- the app ---------------------------------------------------------------------------

    def url(self, path: str = "", org: str | None = None) -> str:
        return f"/api/v1/orgs/{org or self.org}/chat{path}"

    def call(
        self, method: str, path: str, who: str, body: object = None, org: str | None = None
    ) -> Any:
        headers = auth(self.subs[who])
        return self.client.request(method, self.url(path, org), json=body, headers=headers)

    def slack(self, who: str = "owner", channel: str = SLACK_CHANNEL) -> Any:
        """From "Añadir a Slack" to connected, as the browser does it."""
        address = self.call("POST", "/slack/authorize", who).json()["url"]
        state = parse_qs(urlsplit(address).query)["state"][0]
        body = {"code": self.sim.slack_code(channel), "state": state}
        return self.call("POST", "/slack", who, body)

    def teams(self, who: str = "owner") -> Any:
        self.sim.add_teams("ana", TEAMS_CHANNEL)
        welcome = self.sim.messages("teams", TEAMS_CHANNEL)[-1]
        press(self.sim, welcome, "Connect to Grulla", "ana")
        private = self.sim.messages("teams", TEAMS_CHANNEL, "ana")[-1]
        return self.call("POST", "/links", who, {"link": link_in(private)})

    def link(self, who: str, person: str, platform: str = "slack") -> Any:
        """Press "Enterado" on a channel's message without being linked, then follow the link."""
        place = SLACK_CHANNEL if platform == "slack" else TEAMS_CHANNEL
        press(self.sim, self.shown(platform, place)[-1], "Got it", person)
        private = self.sim.messages(platform, place, person)[-1]
        assert private.to == person
        return self.call("POST", "/links", who, {"link": link_in(private)})

    # --- the worker ------------------------------------------------------------------------

    def in_org(self) -> Session:
        session = self.factory()
        session.begin()
        enter_org_context(session, uuid.UUID(self.org), ContextReason.JOB)
        return session

    def due(self) -> None:
        """The chat part of the daily job at 08:00."""
        now = datetime.now(UTC)
        with self.in_org() as session:
            org = uuid.UUID(self.org)
            items = due_items(session, org, notice_days(now.astimezone(MADRID).date()))
            queue_due_chat(session, org, items, now=now)
            session.commit()

    def clocks(self, incident: str) -> None:
        with self.in_org() as session:
            view = incident_clocks(session, uuid.UUID(self.org), uuid.UUID(incident))
            assert view is not None
            queue_clock_chat(session, uuid.UUID(self.org), view, now=datetime.now(UTC))
            session.commit()

    def work(self) -> int:
        """Run every waiting delivery once, whatever time it was put off to."""
        with self.superuser.begin() as conn:
            waiting = list(
                conn.execute(
                    text(
                        "UPDATE chat_deliveries SET next_attempt_at = now() - interval '1 second'"
                        " WHERE organization_id = :o AND status = 'pending' RETURNING id"
                    ),
                    {"o": self.org},
                ).scalars()
            )
        for delivery in waiting:
            jobs.deliver_chat(self.org, str(delivery))
        return len(waiting)

    # --- what can be seen ------------------------------------------------------------------

    def rows(self, query: str, **more: object) -> list[Any]:
        with self.superuser.connect() as conn:
            return list(conn.execute(text(query), {"o": self.org, **more}).all())

    def deliveries(self) -> list[tuple[str, str]]:
        found = self.rows(
            "SELECT kind, status FROM chat_deliveries WHERE organization_id = :o"
            " ORDER BY created_at, id"
        )
        return [(r.kind, r.status) for r in found]

    def shown(self, platform: str, place: str) -> list[Any]:
        """What everybody in the conversation sees."""
        return list(self.sim.messages(platform, place))

    def said(self, place: str = SLACK_CHANNEL, platform: str = "slack") -> list[str]:
        return [fake_chat.words(m) for m in self.shown(platform, place)]


@pytest.fixture
def chat(
    client: TestClient,
    superuser: Engine,
    app_engine: Engine,
    db_commit: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Chat]:
    monkeypatch.setenv("ATESTA_ENV", "test")
    context.configure(app_engine)
    sim, config = simulated(client)
    configure_chat(config)
    with superuser.begin() as conn:
        # Every test has the same simulated people: a link left behind would be theirs too.
        conn.execute(text("TRUNCATE chat_destinations CASCADE"))
    org, subs = org_with(client, superuser, adm="admin", mem="member", other="member")
    yield Chat(client, superuser, db_commit, sim, config, org, subs)
    configure_chat(None)
    context._factory = None


def review(chat: Chat, title: str = "Accesos Q4", days: int = 7) -> str:
    today = local_today()
    body = {
        "title": title,
        "system": "Microsoft 365",
        "accounts": [{"account": "a@x.es"}],
        "due_on": (today + timedelta(days=days)).isoformat(),
    }
    made = chat.client.post(
        f"/api/v1/orgs/{chat.org}/access-reviews", json=body, headers=auth(chat.subs["owner"])
    )
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def incident(chat: Chat, title: str = "Fuga en nóminas") -> str:
    aware = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    body = {"title": title, "aware_at": aware, "significant": True, "personal_data": True}
    made = chat.client.post(
        f"/api/v1/orgs/{chat.org}/incidents", json=body, headers=auth(chat.subs["owner"])
    )
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


# --- connecting -----------------------------------------------------------------------------------


def test_an_admin_adds_slack_and_its_credentials_are_stored_sealed(chat: Chat) -> None:
    made = chat.slack("adm")
    assert made.status_code == 201, made.text
    seen = {k: made.json()[k] for k in ("platform", "scope", "label", "workspace_name", "kinds")}
    assert seen == {
        "platform": "slack",
        "scope": "channel",
        "label": "#compliance",
        "workspace_name": "Empresa Demo",
        "kinds": ["due_digest", "incident_clock", "weekly_summary"],
    }
    kept = json.dumps(
        [
            r.row
            for r in chat.rows(
                "SELECT row_to_json(d) AS row FROM chat_destinations d WHERE organization_id = :o"
                " UNION ALL SELECT metadata::json FROM audit_events WHERE organization_id = :o"
            )
        ]
    )
    hook = next(iter(chat.sim.hooks))
    assert chat.sim.slack_token not in kept and hook not in kept
    assert "credential" not in made.text
    assert events(chat.superuser, chat.org, "chat.channel_connected") == 1


def test_only_owners_and_admins_manage_channels(chat: Chat) -> None:
    channel = chat.slack().json()["id"]
    assert chat.call("POST", "/slack/authorize", "mem").status_code == 403
    for method, path, body in (
        ("PUT", f"/{channel}", {"kinds": []}),
        ("DELETE", f"/{channel}", None),
        ("POST", f"/{channel}/test", None),
        ("GET", f"/{channel}/deliveries", None),
    ):
        assert chat.call(method, path, "mem", body).status_code == 404, (method, path)


def test_slacks_answer_counts_only_for_who_left_and_once(chat: Chat) -> None:
    address = chat.call("POST", "/slack/authorize", "owner").json()["url"]
    state = parse_qs(urlsplit(address).query)["state"][0]
    body = {"code": chat.sim.slack_code(SLACK_CHANNEL), "state": state}
    assert chat.call("POST", "/slack", "adm", body).json()["detail"]["code"] == (
        "notifications.chat_link_invalid"
    )
    tampered = {**body, "state": state[:-6] + "AAAAAA"}
    assert chat.call("POST", "/slack", "owner", tampered).status_code == 400
    assert chat.call("POST", "/slack", "owner", body).status_code == 201
    again = chat.call("POST", "/slack", "owner", body)
    assert (again.status_code, again.json()["detail"]["code"]) == (
        400,
        "notifications.chat_refused",
    )


def test_teams_is_connected_from_the_message_the_bot_leaves(chat: Chat) -> None:
    chat.sim.add_teams("ana", TEAMS_CHANNEL)
    (welcome,) = chat.shown("teams", TEAMS_CHANNEL)
    assert "I do not read conversations" in fake_chat.words(welcome)
    press(chat.sim, welcome, "Connect to Grulla", "ana")
    private = chat.sim.messages("teams", TEAMS_CHANNEL, "ana")[-1]
    link = {"link": link_in(private)}
    assert chat.sim.messages("teams", TEAMS_CHANNEL, "luis") == [welcome]  # only who pressed
    opened = chat.client.post("/api/v1/chat/link", json=link, headers=auth(chat.subs["owner"]))
    assert opened.json() == {
        "platform": "teams",
        "scope": "channel",
        "workspace_name": "Management",
        "label": "Compliance",
        "organization_id": None,
    }
    assert chat.call("GET", "", "owner").json()["channels"] == []  # looking connects nothing
    assert chat.call("POST", "/links", "mem", link).status_code == 403
    assert chat.call("POST", "/links", "owner", link).status_code == 201
    assert chat.call("GET", "", "owner").json()["channels"][0]["label"] == "Compliance"


def test_a_channel_connected_again_is_renewed_and_there_is_a_limit(chat: Chat) -> None:
    first = chat.slack().json()["id"]
    assert chat.slack("adm").json()["id"] == first
    for n in range(MAX_CHANNELS - 1):
        fake_chat.SLACK_CHANNELS[f"C{n}"] = f"#c{n}"
        assert chat.slack(channel=f"C{n}").status_code == 201
    refused = chat.slack(channel="C0SISTEMAS")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        409,
        "notifications.chat_limit",
    )
    for n in range(MAX_CHANNELS - 1):
        del fake_chat.SLACK_CHANNELS[f"C{n}"]


def test_a_person_is_linked_only_where_their_organization_has_a_channel(chat: Chat) -> None:
    review(chat)
    chat.slack()
    chat.due()
    chat.work()
    linked = chat.link("mem", "luis")
    assert linked.status_code == 201, linked.text
    assert (linked.json()["scope"], linked.json()["label"]) == ("person", "Luis Gil")
    # A link made by a message of this organization is not good for another.
    other, subs = org_with(chat.client, chat.superuser)
    chat.subs["stranger"] = subs["owner"]
    press(chat.sim, chat.shown("slack", SLACK_CHANNEL)[-1], "Got it", "ana")
    link = {"link": link_in(chat.sim.messages("slack", SLACK_CHANNEL, "ana")[-1])}
    assert chat.call("POST", "/links", "stranger", link, org=other).status_code == 400
    # In Teams the personal chat offers a link with no organization: this one has no channel there.
    chat.sim.add_teams("ana")
    press(chat.sim, chat.shown("teams", "a:ana")[-1], "Connect to Grulla", "ana")
    link = {"link": link_in(chat.sim.messages("teams", "a:ana", "ana")[-1])}
    refused = chat.call("POST", "/links", "adm", link)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        409,
        "notifications.chat_workspace_unknown",
    )


def test_an_account_belongs_to_one_person_and_each_manages_their_own(chat: Chat) -> None:
    review(chat)
    chat.slack()
    chat.due()
    chat.work()
    press(chat.sim, chat.shown("slack", SLACK_CHANNEL)[-1], "Got it", "luis")
    link = {"link": link_in(chat.sim.messages("slack", SLACK_CHANNEL, "luis")[-1])}
    mine = chat.call("POST", "/links", "mem", link).json()["id"]
    taken = chat.call("POST", "/links", "other", link)
    assert (taken.status_code, taken.json()["detail"]["code"]) == (
        409,
        "notifications.chat_account_taken",
    )
    assert [m["id"] for m in chat.call("GET", "", "mem").json()["mine"]] == [mine]
    assert chat.call("GET", "", "owner").json()["mine"] == []
    assert chat.call("DELETE", f"/{mine}", "owner").status_code == 404  # not even an owner
    changed = chat.call("PUT", f"/{mine}", "mem", {"kinds": ["assignment"]})
    assert changed.json()["kinds"] == ["assignment"]
    assert chat.call("DELETE", f"/{mine}", "mem").status_code == 204
    assert chat.call("GET", "", "mem").json()["mine"] == []


def test_a_link_expires_and_chat_can_be_off(chat: Chat) -> None:
    old = datetime.now(UTC) - timedelta(hours=1, seconds=1)
    channel = ChatLink("teams", "channel", "t", "Teams", "c", conversation_id="19:x")
    link = {"link": seal_link(chat.config, channel, now=old).split("#link=")[1]}
    refused = chat.call("POST", "/links", "owner", link)
    assert refused.json()["detail"]["code"] == "notifications.chat_link_invalid"
    configure_chat(None)
    seen = chat.call("GET", "", "owner").json()
    assert (seen["slack"], seen["teams"]) == (False, False)
    assert chat.call("POST", "/slack/authorize", "owner").json()["detail"]["code"] == (
        "notifications.chat_off"
    )
    assert chat.client.post("/api/v1/chat/slack/actions", content=b"").status_code == 503


# --- who is told what -----------------------------------------------------------------------------


@pytest.mark.parametrize("platform", ["slack", "teams"])
def test_a_channel_is_told_what_falls_due_once_a_day(chat: Chat, platform: str) -> None:
    review(chat)
    made = chat.slack() if platform == "slack" else chat.teams()
    assert made.status_code == 201, made.text
    place = SLACK_CHANNEL if platform == "slack" else TEAMS_CHANNEL
    before = len(chat.shown(platform, place))
    chat.due()
    chat.due()
    chat.work()
    assert len(chat.shown(platform, place)) == before + 1
    message = chat.shown(platform, place)[-1]
    assert "Accesos Q4" in fake_chat.words(message)
    urls = [b["url"] for b in fake_chat.buttons(message) if b.get("url")]
    assert urls == [f"{WEB}/app/my-work?org={chat.org}"]
    assert chat.deliveries() == [("due_digest", "sent")]


def test_nothing_is_sent_when_nothing_falls_due_or_the_type_is_off(chat: Chat) -> None:
    channel = chat.slack().json()["id"]
    chat.due()
    assert chat.deliveries() == []
    review(chat)
    chat.call("PUT", f"/{channel}", "owner", {"kinds": ["incident_clock"]})
    chat.due()
    assert chat.deliveries() == []
    refused = chat.call("PUT", f"/{channel}", "owner", {"kinds": ["assignment"]})
    assert refused.status_code == 409  # assignments go to a person, never to a channel


def test_an_item_solved_before_the_message_leaves_is_not_announced(chat: Chat) -> None:
    done = review(chat)
    chat.slack()
    chat.due()
    with chat.superuser.begin() as conn:
        conn.execute(
            text("UPDATE access_reviews SET due_on = due_on + 90 WHERE id = :i"), {"i": done}
        )
    chat.work()
    assert (chat.deliveries(), chat.said()) == ([("due_digest", "cancelled")], [])


def test_an_incidents_title_never_reaches_a_channel(chat: Chat, clock_pack: str) -> None:
    chat.slack()
    review(chat)
    chat.due()
    chat.work()
    assert chat.link("owner", "ana").status_code == 201
    assert chat.link("mem", "luis").status_code == 201
    chat.clocks(incident(chat))
    chat.work()
    channel = "\n".join(chat.said())
    assert "Synthetic" in channel and "nóminas" not in channel
    assert "Fuga en nóminas" in "\n".join(chat.said("DU0ANA"))
    assert chat.said("DU0LUIS") == []  # a member gets no incident clocks, as with the email


def test_what_an_incident_starts_together_is_one_message_and_is_told_once(
    chat: Chat, clock_pack: str
) -> None:
    chat.slack()
    found = incident(chat)
    chat.clocks(found)
    chat.clocks(found)
    chat.work()
    (message,) = chat.said()
    assert message.count("Synthetic") == 4  # the clocks of the pack that run from the start
    with chat.superuser.begin() as conn:  # the two clocks of 24 hours are about to end
        conn.execute(
            text("UPDATE incidents SET aware_at = now() - interval '19 hours' WHERE id = :i"),
            {"i": found},
        )
    chat.clocks(found)
    chat.work()
    assert len(chat.said()) == 2
    assert chat.said()[1].count("Synthetic") == 2  # only what is new


def test_a_deadline_met_meanwhile_is_not_announced(chat: Chat, clock_pack: str) -> None:
    chat.slack()
    found = incident(chat)
    chat.clocks(found)
    assert {s for _, s in chat.deliveries()} == {"pending"}
    closed = chat.client.post(
        f"/api/v1/orgs/{chat.org}/incidents/{found}/updates",
        json={"kind": "closed", "note": "Resuelto"},
        headers=auth(chat.subs["owner"]),
    )
    assert closed.status_code == 201, closed.text
    chat.work()
    assert chat.said() == [] and {s for _, s in chat.deliveries()} == {"cancelled"}


def test_measures_assigned_together_are_one_message_to_their_owner(chat: Chat, pack: str) -> None:
    chat.slack()
    review(chat)
    chat.due()
    chat.work()
    chat.link("mem", "luis")
    assert chat.said("DU0LUIS") == []

    def assign(codes: list[str], owner: str | None) -> None:
        body = {
            "requirement_codes": codes,
            "owner_user_id": uid(chat.client, chat.subs[owner]) if owner else None,
        }
        made = chat.client.post(
            register(chat.org, pack) + "/assignments",
            json=body,
            headers=auth(chat.subs["owner"]),
        )
        assert made.status_code == 201, made.text

    chat.client.post(
        register(chat.org, pack) + "/scope",
        json={"axis_values": SCOPE},
        headers=auth(chat.subs["owner"]),
    )
    assign(["m.cat", "m.dim"], "mem")
    assign(["m.dim"], "adm")  # passed on before the message
    waiting = chat.rows(
        "SELECT args FROM procrastinate_jobs WHERE task_name = 'atesta:notify_assigned'"
        " AND status = 'todo' AND args->>'organization_id' = :o"
    )
    assert len(waiting) == 1  # one job for both
    told(chat)
    chat.work()
    (message,) = chat.said("DU0LUIS")
    assert "measures assigned to you (1)" in message
    told(chat)  # nothing new
    assert chat.work() == 0


def told(chat: Chat) -> None:
    """The assignment job, once what was assigned is old enough to be told."""
    with chat.superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE requirement_assignments SET assigned_at = assigned_at - interval '40 s'"
                " WHERE organization_id = :o"
            ),
            {"o": chat.org},
        )
        conn.execute(
            text(
                "UPDATE chat_destinations SET assigned_through = assigned_through - interval '45 s'"
                " WHERE organization_id = :o"
            ),
            {"o": chat.org},
        )
    jobs.notify_assigned(chat.org)


def test_somebody_who_left_is_told_nothing_more(chat: Chat) -> None:
    review(chat)
    chat.slack()
    chat.due()
    chat.work()
    chat.link("owner", "ana")
    chat.link("adm", "luis")
    message = chat.shown("slack", SLACK_CHANNEL)[-1]
    gone = uid(chat.client, chat.subs["adm"])
    removed = chat.client.delete(
        f"/api/v1/orgs/{chat.org}/members/{gone}", headers=auth(chat.subs["owner"])
    )
    assert removed.status_code == 204
    review(chat, "Accesos VPN", 1)
    with chat.superuser.begin() as conn:
        conn.execute(
            text("UPDATE chat_deliveries SET dedupe_key = 'x' WHERE organization_id = :o"),
            {"o": chat.org},
        )
    chat.due()
    chat.work()
    assert chat.said("DU0LUIS") == [] and len(chat.said("DU0ANA")) == 1
    press(chat.sim, message, "Got it", "luis")
    # The account is free: whoever uses it now, if they belong to the organization, can link it.
    assert "link your account" in fake_chat.words(
        chat.sim.messages("slack", SLACK_CHANNEL, "luis")[-1]
    )
    assert events(chat.superuser, chat.org, "notification.acknowledged") == 0


# --- pressing "Got it" --------------------------------------------------------------------------


STATE = (
    "SELECT (SELECT count(*) FROM requirement_assessments WHERE organization_id = :o),"
    " (SELECT count(*) FROM access_reviews WHERE organization_id = :o AND closed_at IS NOT NULL),"
    " (SELECT count(*) FROM control_reviews WHERE organization_id = :o),"
    " (SELECT count(*) FROM evidence WHERE organization_id = :o)"
)


@pytest.mark.parametrize("platform", ["slack", "teams"])
def test_a_press_records_that_a_person_saw_it_and_nothing_else(chat: Chat, platform: str) -> None:
    review(chat)
    channel = (chat.slack() if platform == "slack" else chat.teams()).json()["id"]
    place = SLACK_CHANNEL if platform == "slack" else TEAMS_CHANNEL
    chat.due()
    chat.work()
    chat.link("owner", "ana", platform)
    chat.link("mem", "luis", platform)
    before = chat.rows(STATE)
    for person in ("ana", "luis", "ana"):
        press(chat.sim, chat.shown(platform, place)[-1], "Got it", person)
    everybody = fake_chat.words(chat.shown(platform, place)[-1])
    assert everybody.count("Seen by: Ana Pérez, Luis Gil") == 1
    assert "Accesos Q4" in everybody
    assert events(chat.superuser, chat.org, "notification.acknowledged") == 2
    assert chat.rows(STATE) == before
    listed = chat.call("GET", f"/{channel}/deliveries", "owner").json()
    emails = [
        chat.client.get("/api/v1/me", headers=auth(chat.subs[s])).json()["email"]
        for s in ("owner", "mem")
    ]
    assert [(m["kind"], m["status"], m["acknowledged_by"]) for m in listed] == [
        ("due_digest", "sent", emails)
    ]


def test_a_value_moved_to_another_place_or_changed_records_nothing(chat: Chat) -> None:
    review(chat)
    chat.slack()
    chat.due()
    chat.work()
    chat.link("owner", "ana")
    message = chat.shown("slack", SLACK_CHANNEL)[-1]
    good = next(b for b in fake_chat.buttons(message) if "value" in b)
    elsewhere = fake_chat.Posted("slack", "C0SISTEMAS", message.body)
    for place, action in (
        (elsewhere, good),
        (message, {**good, "value": good["value"][:-6] + "AAAAAA"}),
        (message, {**good, "value": ""}),
    ):
        assert chat.sim.press_slack(place, action, "ana") == 200
    assert events(chat.superuser, chat.org, "notification.acknowledged") == 0
    wrong = {"slack_signing_secret": "another"}
    chat.sim.settings = replace(chat.sim.settings, **wrong)
    assert chat.sim.press_slack(message, good, "ana") == 401
    assert events(chat.superuser, chat.org, "notification.acknowledged") == 0


def test_a_request_that_is_too_large_or_unsigned_is_refused(chat: Chat) -> None:
    url = "/api/v1/chat/slack/actions"
    assert chat.client.post(url, content=b"x" * (256 * 1024 + 1)).status_code == 413
    assert chat.client.post(url, content=b"payload=%7B%7D").status_code == 401
    assert chat.client.post("/api/v1/chat/teams/activities", content=b"[]").status_code == 403
    signed = chat.sim.sign_slack(b"payload=%5B1%5D")
    odd = chat.client.post(url, content=b"payload=%5B1%5D", headers=signed)
    assert (odd.status_code, odd.json()) == (200, {})


# --- when a platform fails ------------------------------------------------------------------------


def test_a_failure_is_retried_later_and_then_given_up(chat: Chat) -> None:
    chat.slack()
    review(chat)
    chat.due()
    chat.sim.fail["slack_channel"] = (500, "rollup_error")
    for _ in range(len(RETRIES) + 1):
        assert chat.work() == 1
    assert chat.work() == 0
    assert chat.deliveries() == [("due_digest", "failed")]
    waits = chat.rows(
        "SELECT round(extract(epoch FROM scheduled_at - now()))::int AS s FROM procrastinate_jobs"
        " WHERE task_name = 'atesta:deliver_chat' AND args->>'organization_id' = :o"
        " AND scheduled_at IS NOT NULL ORDER BY id"
    )
    assert all(
        base - 30 <= found.s <= base * 1.1 + 30 for base, found in zip(RETRIES, waits, strict=True)
    )
    assert chat.call("GET", "", "owner").json()["channels"][0]["paused_at"] is None


def test_a_channel_that_is_gone_is_paused_and_its_admins_are_emailed(
    chat: Chat, mailer: MemoryMailer
) -> None:
    channel = chat.slack().json()["id"]
    review(chat)
    chat.due()
    chat.sim.fail["slack_channel"] = (410, "channel_is_archived")
    chat.work()
    assert chat.deliveries() == [("due_digest", "failed")]
    assert chat.call("GET", "", "owner").json()["channels"][0]["paused_at"] is not None
    (event,) = chat.rows(
        "SELECT id FROM audit_events WHERE organization_id = :o AND action = 'chat.paused'"
    )
    jobs.notify_event(chat.org, str(event.id))
    assert len(mailer.sent) == 2 and "Slack" in mailer.sent[0].body
    # A test message brings it back.
    chat.sim.fail.clear()
    assert chat.call("POST", f"/{channel}/test", "owner").status_code == 202
    assert chat.call("POST", f"/{channel}/test", "owner").status_code == 409  # one at a time
    chat.work()
    assert "test message" in chat.said()[-1]
    assert chat.call("GET", "", "owner").json()["channels"][0]["paused_at"] is None


def test_removing_the_last_channel_erases_the_credential_and_unlinks_its_people(
    chat: Chat,
) -> None:
    review(chat)
    channel = chat.slack().json()["id"]
    chat.due()
    chat.work()
    chat.link("mem", "luis")
    assert chat.call("DELETE", f"/{channel}", "owner").status_code == 204
    assert chat.call("GET", "", "mem").json()["mine"] == []
    left = chat.rows(
        "SELECT credential, removed_at FROM chat_destinations WHERE organization_id = :o"
    )
    assert len(left) == 2 and all(r.credential is None and r.removed_at for r in left)
    press(chat.sim, chat.shown("slack", SLACK_CHANNEL)[-1], "Got it", "luis")
    assert events(chat.superuser, chat.org, "notification.acknowledged") == 0


def test_a_personal_chat_in_teams_is_opened_the_first_time_and_kept(chat: Chat) -> None:
    review(chat)
    chat.teams()
    chat.due()
    chat.work()
    mine = chat.link("mem", "luis", "teams").json()["id"]
    chat.call("POST", f"/{mine}/test", "mem")
    chat.work()
    assert len(chat.shown("teams", "a:luis")) == 1
    (row,) = chat.rows("SELECT conversation_id AS c FROM chat_destinations WHERE id = :i", i=mine)
    assert row.c == "a:luis"


def test_assignments_by_oneself_and_clearing_ask_for_no_job(chat: Chat) -> None:
    """The listener needs a linked person who asked for it; without one it does nothing."""
    with chat.in_org() as session:
        record(
            session,
            organization_id=uuid.UUID(chat.org),
            action="requirement.assigned",
            target_type="requirement",
            target_id="x:y",
            metadata={"has_owner": True},
        )
        session.commit()
    assert not chat.rows(
        "SELECT 1 FROM procrastinate_jobs WHERE task_name = 'atesta:notify_assigned'"
        " AND args->>'organization_id' = :o"
    )


# --- what a review found (2026-12-24) -------------------------------------------------------------


def linked(chat: Chat, who: str, person: str) -> str:
    """Slack connected, and this person linked from a notice in the channel."""
    review(chat)
    chat.slack()
    chat.due()
    chat.work()
    made = chat.link(who, person)
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def test_what_is_assigned_while_the_job_waits_is_told_by_the_next(chat: Chat, pack: str) -> None:
    linked(chat, "mem", "luis")
    base = register(chat.org, pack)
    owner = auth(chat.subs["owner"])
    chat.client.post(base + "/scope", json={"axis_values": SCOPE}, headers=owner)
    body = {"requirement_codes": ["m.cat"], "owner_user_id": uid(chat.client, chat.subs["mem"])}
    waiting = (
        "UPDATE procrastinate_jobs SET status = 'succeeded' WHERE status = 'todo'"
        " AND task_name = 'atesta:notify_assigned' AND args->>'organization_id' = :o RETURNING id"
    )
    assert chat.client.post(base + "/assignments", json=body, headers=owner).status_code == 201
    with chat.superuser.begin() as conn:
        linked_before = """UPDATE chat_destinations SET assigned_through = now() - interval '2 min'
            WHERE organization_id = :o"""
        conn.execute(text(linked_before), {"o": chat.org})
    for _ in range(2):  # seconds old: too soon to tell, so each run leaves another behind
        with chat.superuser.begin() as conn:
            assert conn.execute(text(waiting), {"o": chat.org}).rowcount == 1
        jobs.notify_assigned(chat.org)
    assert "assignment" not in dict(chat.deliveries())
    told(chat)
    assert "assignment" in dict(chat.deliveries())


def test_an_admin_made_a_member_meanwhile_gets_no_incident(chat: Chat, clock_pack: str) -> None:
    linked(chat, "adm", "luis")
    chat.clocks(incident(chat))
    with chat.superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE memberships SET role = 'member' WHERE organization_id = :o AND user_id = :u"
            ),
            {"o": chat.org, "u": uid(chat.client, chat.subs["adm"])},
        )
    chat.work()
    assert chat.said("DU0LUIS") == []


def test_people_still_get_theirs_when_the_only_channel_is_archived(
    chat: Chat, clock_pack: str
) -> None:
    linked(chat, "owner", "ana")
    chat.sim.fail["slack_channel"] = (410, "channel_is_archived")
    chat.clocks(incident(chat))
    chat.work()
    assert chat.call("GET", "", "owner").json()["channels"][0]["paused_at"] is not None
    chat.clocks(incident(chat, "Segundo incidente"))
    chat.work()
    assert "Segundo incidente" in chat.said("DU0ANA")[-1]


def test_a_deadline_that_never_arrived_is_told_when_the_channel_works_again(
    chat: Chat, clock_pack: str
) -> None:
    channel = chat.slack().json()["id"]
    chat.sim.fail["slack_channel"] = (410, "channel_is_archived")
    found = incident(chat)
    chat.clocks(found)
    chat.work()
    assert chat.said() == []
    chat.sim.fail.clear()
    chat.call("POST", f"/{channel}/test", "owner")
    chat.clocks(found)
    chat.work()
    chat.clocks(found)
    chat.work()
    assert len([m for m in chat.said() if "Synthetic" in m]) == 1


def test_a_changed_key_pauses_what_it_cannot_open_and_connecting_works(chat: Chat) -> None:
    chat.slack()
    chat.slack(channel="C0SISTEMAS")
    with chat.superuser.begin() as conn:
        conn.execute(
            text("UPDATE chat_destinations SET credential = 'x' WHERE organization_id = :o"),
            {"o": chat.org},
        )
    assert chat.slack().status_code == 201
    paused = {c["label"]: c["paused_at"] for c in chat.call("GET", "", "owner").json()["channels"]}
    assert paused["#compliance"] is None and paused["#systems"] is not None
    with chat.superuser.begin() as conn:
        conn.execute(
            text("UPDATE chat_destinations SET credential = 'x' WHERE organization_id = :o"),
            {"o": chat.org},
        )
    review(chat)
    chat.due()
    chat.work()
    assert chat.deliveries() == [("due_digest", "cancelled")]
    assert all(c["paused_at"] for c in chat.call("GET", "", "owner").json()["channels"])


def test_an_account_is_free_when_who_linked_it_has_left(chat: Chat) -> None:
    linked(chat, "adm", "luis")
    gone = uid(chat.client, chat.subs["adm"])
    removed = chat.client.delete(
        f"/api/v1/orgs/{chat.org}/members/{gone}", headers=auth(chat.subs["owner"])
    )
    assert removed.status_code == 204
    assert chat.link("mem", "luis").status_code == 201


def test_who_is_left_out_by_how_they_sign_in_is_told_nothing_more(chat: Chat) -> None:
    linked(chat, "adm", "luis")
    review(chat)
    with chat.superuser.begin() as conn:
        conn.execute(
            text("UPDATE organizations SET company_sign_in_since = now() WHERE id = :o"),
            {"o": chat.org},
        )
    chat.due()
    chat.work()
    assert chat.said("DU0LUIS") == [] and len(chat.said()) == 1  # the channel is the organization's


def test_a_channel_shared_by_two_workspaces_connects_in_both(chat: Chat) -> None:
    owner = uuid.UUID(uid(chat.client, chat.subs["owner"]))
    with chat.in_org() as session:
        for workspace in ("T1", "T2"):
            install = SlackInstall(workspace, workspace, "C0SHARED", "#socios", "https://x", "t")
            connect_slack(
                session, chat.config, uuid.UUID(chat.org), owner, install, now=datetime.now(UTC)
            )
        session.commit()
    assert len(chat.call("GET", "", "owner").json()["channels"]) == 2


def test_after_the_trial_a_person_can_still_turn_their_notices_off(chat: Chat) -> None:
    mine = linked(chat, "mem", "luis")
    end_trial(chat.superuser, chat.org)
    assert chat.call("PUT", f"/{mine}", "mem", {"kinds": []}).status_code == 200
    assert chat.call("DELETE", f"/{mine}", "mem").status_code == 204
    assert chat.call("POST", "/slack/authorize", "owner").status_code == 403


def test_messages_wait_behind_scans_and_emails(chat: Chat) -> None:
    chat.slack()
    review(chat)
    chat.due()
    (job,) = chat.rows(
        "SELECT priority FROM procrastinate_jobs WHERE task_name = 'atesta:deliver_chat'"
        " AND args->>'organization_id' = :o"
    )
    assert job.priority == -10


def test_an_absurd_timestamp_is_refused_as_unsigned(chat: Chat) -> None:
    for digits in (13, 400, 5000):
        headers = {"x-slack-request-timestamp": "9" * digits, "x-slack-signature": "v0=0"}
        answer = chat.client.post("/api/v1/chat/slack/actions", content=b"x", headers=headers)
        assert answer.status_code == 401
