"""What a linked person does from Slack and Teams (chat-desk spec, issue 670), on real PostgreSQL
with RLS. The API and its clients run against the simulator, which signs its requests as the
platforms document and refuses a view that crosses Slack's published limits."""

import json
import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.notifications import chat_slack_desk
from atesta_api.modules.notifications.chat import queue_weekly_chat
from atesta_api.modules.notifications.chat_desk import Field, Form, Option
from atesta_api.modules.notifications.chat_forms import (
    plain_words,
    slack_modal,
    slack_words,
    teams_form,
)
from atesta_api.platform import db
from atesta_api.platform.clock import local_today
from atesta_core.dates import MADRID
from chat_support import fake_chat, link_in, press
from sqlalchemy import create_engine, text

from .conftest import auth
from .test_billing import _plan
from .test_chat import SLACK_CHANNEL, TEAMS_CHANNEL, Chat, review
from .test_chat import chat as chat
from .test_members import events, org_with, uid
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import BASIC, SCOPE, assessment
from .test_requirement_register import base as register
from .test_requirement_register import pack as pack
from .test_routines_b import clock_pack as clock_pack


@pytest.fixture
def desk(chat: Chat, pack: str) -> Iterator[Chat]:
    """A scoped framework, Slack connected, Ana linked as the owner and Luis as a member."""
    scoped = chat.client.post(
        register(chat.org, pack) + "/scope",
        json={"axis_values": SCOPE},
        headers=auth(chat.subs["owner"]),
    )
    assert scoped.status_code == 201, scoped.text
    review(chat)
    chat.slack()
    link_slack(chat, "owner", "ana")
    link_slack(chat, "mem", "luis")
    yield chat


def link_slack(chat: Chat, who: str, person: str) -> None:
    """From `/grulla` without an account to linked."""
    assert chat.sim.slash(person).status_code == 200
    link = link_in(chat.sim.messages("slack", SLACK_CHANNEL, person)[-1])
    made = chat.call("POST", "/links", who, {"link": link})
    assert made.status_code == 201, made.text


def link_teams(chat: Chat, who: str, person: str) -> None:
    assert chat.sim.say_teams(person, "hola").status_code == 200
    link = link_in(chat.sim.messages("teams", f"a:{person}")[-1])
    made = chat.call("POST", "/links", who, {"link": link})
    assert made.status_code == 201, made.text


def answered(chat: Chat, person: str, typed: str = "") -> Any:
    assert chat.sim.slash(person, typed).status_code == 200
    return chat.sim.messages("slack", SLACK_CHANNEL, person)[-1]


def assignments(chat: Chat) -> list[Any]:
    return chat.rows(
        "SELECT requirement_code, owner_user_id, due_on, assigned_by FROM requirement_assignments"
        " WHERE organization_id = :o ORDER BY assigned_at, requirement_code"
    )


def incidents(chat: Chat) -> list[Any]:
    return chat.rows("SELECT * FROM incidents WHERE organization_id = :o ORDER BY created_at")


def aware(minutes: int = 5) -> str:
    return (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(timespec="minutes")


# --- seeing ---------------------------------------------------------------------------------------


def test_the_command_shows_what_is_due_and_how_each_framework_stands(desk: Chat) -> None:
    message = answered(desk, "ana")
    said = fake_chat.words(message)
    assert message.to == "ana" and "Accesos Q4" in said
    assert re.search(r"0 of 3 measures assessed; implemented: 0", said)
    labels = [b["text"]["text"] for b in fake_chat.buttons(message)]
    assert "Assign or change date" in labels and "Report an incident" in labels


def test_a_member_sees_only_their_own_and_cannot_assign(desk: Chat) -> None:
    message = answered(desk, "luis")
    said = fake_chat.words(message)
    assert "Accesos Q4" not in said and "Nothing is due" in said
    assert "Assign" not in said
    # The channel's own button reaches the same check.
    desk.due()
    desk.work()
    press(desk.sim, desk.shown("slack", SLACK_CHANNEL)[-1], "Assign or change date", "luis")
    refused = desk.sim.messages("slack", SLACK_CHANNEL, "luis")[-1]
    assert refused.to == "luis" and "Only an owner or admin" in fake_chat.words(refused)
    assert "luis" not in desk.sim.modals


def test_the_home_tab_shows_the_same_and_reports_an_incident(desk: Chat) -> None:
    assert desk.sim.open_home("ana").status_code == 200
    home = desk.sim.homes["ana"]
    assert "Accesos Q4" in json.dumps(home, ensure_ascii=False)
    button = next(
        e
        for b in home["blocks"]
        if b["type"] == "actions"
        for e in b["elements"]
        if e["action_id"] == "atesta_incident"
    )
    assert desk.sim.press_home("ana", button).status_code == 200
    assert desk.sim.modals["ana"]["callback_id"] == "atesta_incident_save"


def test_who_is_not_linked_gets_a_link_and_no_data(chat: Chat) -> None:
    review(chat)
    chat.slack()
    said = fake_chat.words(answered(chat, "luis"))
    assert "Link your account" in said and "Accesos" not in said
    assert chat.sim.open_home("luis").status_code == 200
    assert chat.sim.homes == {}


# --- assigning ------------------------------------------------------------------------------------


def test_an_admin_assigns_from_a_form_and_what_is_empty_stays(desk: Chat, pack: str) -> None:
    press(desk.sim, answered(desk, "ana"), "Assign or change date", "ana")
    assert incidents(desk) == [] and assignments(desk) == []  # opening writes nothing
    due = (local_today() + timedelta(days=20)).isoformat()
    member = uid(desk.client, desk.subs["mem"])
    done = desk.sim.submit_slack(
        "ana", {"measure": f"{pack}|m.cat", "owner": str(member), "due_on": due}
    )
    assert done["response_action"] == "update"
    assert "Saved" in json.dumps(done, ensure_ascii=False)
    # Only the date, later: the owner stays.
    press(desk.sim, answered(desk, "ana"), "Assign or change date", "ana")
    later = (local_today() + timedelta(days=25)).isoformat()
    desk.sim.submit_slack("ana", {"measure": f"{pack}|m.cat", "due_on": later})
    rows = assignments(desk)
    assert [(r.requirement_code, str(r.owner_user_id), r.due_on.isoformat()) for r in rows] == [
        ("m.cat", member, due),
        ("m.cat", member, later),
    ]
    assert {str(r.assigned_by) for r in rows} == {uid(desk.client, desk.subs["owner"])}
    assert "slack" in {
        r.metadata.get("via")
        for r in desk.rows(
            "SELECT metadata FROM audit_events WHERE organization_id = :o"
            " AND action = 'requirement.assigned'"
        )
    }
    assert "m.cat" in fake_chat.words(answered(desk, "luis"))  # now it is due for them
    assert "m.cat" in json.dumps(desk.sim.homes["ana"])  # the Home tab is up to date


def test_a_finished_measure_is_no_longer_due(desk: Chat, pack: str) -> None:
    owner, base = auth(desk.subs["owner"]), register(desk.org, pack)
    body = {
        "requirement_codes": ["m.cat"],
        "owner_user_id": uid(desk.client, desk.subs["owner"]),
        "due_on": (local_today() - timedelta(days=40)).isoformat(),
    }
    assert desk.client.post(base + "/assignments", json=body, headers=owner).status_code == 201
    assert "m.cat" in fake_chat.words(answered(desk, "ana"))
    for implementation, due in (("implemented", False), ("not_implemented", True)):
        done = assessment(implementation=implementation)
        made = desk.client.post(base + "/register/m.cat", json=done, headers=owner)
        assert made.status_code == 201, made.text
        assert ("m.cat" in fake_chat.words(answered(desk, "ana"))) is due


def test_only_what_is_left_to_do_is_offered(desk: Chat, pack: str) -> None:
    def offered() -> str:
        press(desk.sim, answered(desk, "ana"), "Assign or change date", "ana")
        return json.dumps(desk.sim.modals.pop("ana", {}), ensure_ascii=False)

    owner = auth(desk.subs["owner"])
    base = register(desk.org, pack)
    assert f"{pack}|m.cat" in offered()
    desk.client.post(base + "/scope", json={"axis_values": BASIC}, headers=owner)
    left = offered()  # the scope leaves m.cat out and nobody has assessed it
    assert f"{pack}|m.cat" not in left and f"{pack}|m.dim" in left
    goal = {"followed": False, "audit_on": None}
    assert desk.client.post(base + "/goal", json=goal, headers=owner).status_code == 201
    assert offered() == "{}"
    said = fake_chat.words(desk.sim.messages("slack", SLACK_CHANNEL, "ana")[-1])
    assert "There are no measures left" in said
    assert "No framework has been started" in fake_chat.words(answered(desk, "ana"))


@pytest.mark.usefixtures("small_plan_limited")
def test_a_framework_outside_the_plan_is_neither_shown_nor_written(desk: Chat, pack: str) -> None:
    dated = {
        "requirement_codes": ["m.dim"],
        "owner_user_id": uid(desk.client, desk.subs["owner"]),
        "due_on": (local_today() + timedelta(days=7)).isoformat(),
    }
    url = register(desk.org, pack) + "/assignments"
    made = desk.client.post(url, json=dated, headers=auth(desk.subs["owner"]))
    assert made.status_code == 201, made.text
    assert "m.dim" in fake_chat.words(answered(desk, "ana"))
    press(desk.sim, answered(desk, "ana"), "Assign or change date", "ana")  # open meanwhile
    _plan(desk.superuser, desk.org, "under_20")
    owner = uid(desk.client, desk.subs["owner"])
    refused = desk.sim.submit_slack("ana", {"measure": f"{pack}|m.cat", "owner": owner})
    assert "There are no measures left" in json.dumps(refused, ensure_ascii=False)
    assert [r.requirement_code for r in assignments(desk)] == ["m.dim"]
    seen = fake_chat.words(answered(desk, "ana"))
    assert "No framework has been started" in seen and "m.dim" not in seen
    desk.sim.modals.pop("ana", None)
    press(desk.sim, answered(desk, "ana"), "Assign or change date", "ana")
    assert "ana" not in desk.sim.modals


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"measure": "{pack}|m.cat"}, "owner"),
        ({"measure": "{pack}|m.cat", "due_on": "2027-01-10"}, "owner"),  # nobody owns it yet
        ({"measure": "{pack}|nope", "due_on": "2027-01-10"}, "measure"),
        ({"measure": "nope|m.cat", "due_on": "2027-01-10"}, "measure"),
        ({"measure": "{pack}|m.cat", "owner": "00000000-0000-4000-8000-000000000000"}, "owner"),
        ({"measure": "{pack}|m.cat", "owner": "somebody"}, "owner"),
    ],
)
def test_a_wrong_answer_is_said_on_its_field_and_nothing_is_written(
    desk: Chat, pack: str, values: dict[str, str], field: str
) -> None:
    press(desk.sim, answered(desk, "ana"), "Assign or change date", "ana")
    sent = {k: v.replace("{pack}", pack) for k, v in values.items()}
    answer = desk.sim.submit_slack("ana", sent)
    assert (answer["response_action"], list(answer["errors"])) == ("errors", [field])
    assert assignments(desk) == []


def test_a_form_open_while_the_role_is_lost_is_refused(desk: Chat, pack: str) -> None:
    press(desk.sim, answered(desk, "ana"), "Assign or change date", "ana")
    with desk.superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE memberships SET role = 'member' WHERE organization_id = :o AND user_id=:u"
            ),
            {"o": desk.org, "u": uid(desk.client, desk.subs["owner"])},
        )
    done = desk.sim.submit_slack("ana", {"measure": f"{pack}|m.cat", "due_on": "2027-01-10"})
    assert "Only an owner or admin" in json.dumps(done, ensure_ascii=False)
    assert assignments(desk) == []


# --- incidents ------------------------------------------------------------------------------------


def test_an_incident_starts_from_a_message_and_only_what_is_sent_is_kept(
    desk: Chat, clock_pack: str
) -> None:
    desk.sim.choose_slack("luis", "<@U0ANA> han cifrado el servidor &amp; piden rescate")
    form = desk.sim.modals["luis"]
    typed = next(b["element"] for b in form["blocks"] if b.get("block_id") == "title")
    assert typed["initial_value"] == "@U0ANA han cifrado el servidor & piden rescate"
    assert incidents(desk) == []
    done = desk.sim.submit_slack(
        "luis", {"title": "Servidor cifrado", "aware_at": aware(), "significant": "true"}
    )
    assert "First reporting deadline" in json.dumps(done, ensure_ascii=False)
    (row,) = incidents(desk)
    assert (row.title, row.significant, row.personal_data) == ("Servidor cifrado", True, False)
    assert str(row.created_by) == uid(desk.client, desk.subs["mem"])
    kept = json.dumps(
        [r.row for r in desk.rows("SELECT row_to_json(a) AS row FROM audit_events a")]
    )
    assert "rescate" not in kept and "Servidor cifrado" not in kept


def test_the_answer_names_the_frameworks_not_followed(desk: Chat, clock_pack: str) -> None:
    dropped = desk.client.post(
        f"/api/v1/orgs/{desk.org}/frameworks/{clock_pack}/goal",
        json={"followed": False},
        headers=auth(desk.subs["owner"]),
    )
    assert dropped.status_code == 201, dropped.text
    desk.sim.slash("luis", "incidente")
    done = desk.sim.submit_slack(
        "luis", {"title": "Servidor cifrado", "aware_at": aware(), "significant": "true"}
    )
    said = json.dumps(done, ensure_ascii=False)
    assert "Synthetic" in said.split("Not followed by your organization")[1]


def test_a_form_sent_twice_is_one_incident(desk: Chat, clock_pack: str) -> None:
    desk.sim.slash("luis", "incidente")
    form = desk.sim.modals["luis"]
    values = {"title": "Servidor cifrado", "aware_at": aware(), "significant": "true"}
    first = desk.sim.submit_slack("luis", values)
    desk.sim.modals["luis"] = form  # Slack saw no answer in three seconds: the form is still open
    assert desk.sim.submit_slack("luis", values) == first
    assert len(incidents(desk)) == 1
    desk.sim.slash("luis", "incidente")
    desk.sim.submit_slack("luis", values)
    assert len(incidents(desk)) == 2  # a new form is a new incident
    other = {**values, "title": "Correo sospechoso"}
    desk.sim.modals["luis"] = {**form, "id": "VOLD"}
    desk.sim.submit_slack("luis", values)
    desk.sim.modals["luis"] = {**form, "id": "VOLD"}
    desk.sim.submit_slack("luis", other)  # the same form with other answers is another incident
    assert [i.title for i in incidents(desk)][-1] == "Correo sospechoso"
    assert len(incidents(desk)) == 4


def test_the_time_of_an_incident_is_checked(desk: Chat) -> None:
    desk.sim.slash("luis", "incidente")
    later = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    answer = desk.sim.submit_slack("luis", {"title": "Prueba", "aware_at": later})
    assert list(answer["errors"]) == ["aware_at"]
    answer = desk.sim.submit_slack("luis", {"title": " ", "aware_at": aware()})
    assert list(answer["errors"]) == ["title"]
    assert incidents(desk) == []


# --- Teams ----------------------------------------------------------------------------------------


def test_teams_does_the_same_in_the_personal_chat(chat: Chat, pack: str) -> None:
    chat.client.post(
        register(chat.org, pack) + "/scope",
        json={"axis_values": SCOPE},
        headers=auth(chat.subs["owner"]),
    )
    review(chat)
    chat.teams()
    link_teams(chat, "owner", "ana")
    chat.sim.say_teams("ana", "Mis pendientes")
    panel = chat.shown("teams", "a:ana")[-1]
    assert "Accesos Q4" in fake_chat.words(panel)
    press(chat.sim, panel, "Assign or change date", "ana")
    form = chat.sim.messages("teams", "a:ana", "ana")[-1]
    send = next(b for b in fake_chat.buttons(form) if b.get("verb") == "atesta_assign_save")
    wrong = chat.sim.press_teams(form, send, "ana", {"measure": f"{pack}|m.cat"})
    assert "Choose" in json.dumps(wrong, ensure_ascii=False)
    owner = str(uid(chat.client, chat.subs["mem"]))
    values = {"measure": f"{pack}|m.cat", "owner": owner, "due_on": "2027-01-10"}
    done = chat.sim.press_teams(form, send, "ana", values)
    assert "Saved" in json.dumps(done, ensure_ascii=False)
    assert [r.requirement_code for r in assignments(chat)] == ["m.cat"]


def test_teams_reports_an_incident_from_a_message(chat: Chat, clock_pack: str) -> None:
    chat.teams()
    link_teams(chat, "mem", "luis")
    opened = chat.sim.choose_teams("luis", "<div>Correo <b>sospechoso</b></div>")
    card = opened["task"]["value"]["card"]["content"]
    fields = {f["id"]: f for f in card["body"] if "id" in f}
    assert fields["title"]["value"] == "Correo sospechoso"
    send = card["actions"][0]
    assert send["type"] == "Action.Submit"
    local = datetime.now(MADRID) - timedelta(minutes=5)
    values = {
        **send["data"],
        "title": "Phishing",
        "aware_at": f"{local:%Y-%m-%d}",
        "aware_at_time": f"{local:%H:%M}",
        "significant": "true",
        "personal_data": "false",
    }
    done = chat.sim.choose_teams("luis", "", values)
    assert chat.sim.choose_teams("luis", "", values) == done  # sent twice, it is one incident
    assert done["task"]["type"] == "message" and "First reporting deadline" in done["task"]["value"]
    (row,) = incidents(chat)
    assert (row.title, row.significant, row.personal_data) == ("Phishing", True, False)
    assert abs(row.aware_at - local) < timedelta(minutes=1)


def test_linking_from_a_message_does_not_keep_the_chat_it_was_in(chat: Chat) -> None:
    """The message may be in a chat with somebody else, where no notice can go."""
    chat.teams()
    opened = chat.sim.choose_teams("luis", "Correo sospechoso", place="a:ana")
    card = json.dumps(opened, ensure_ascii=False)
    link = re.search(r'/app/chat#link=([^"]+)', card)
    assert link is not None, card
    assert chat.call("POST", "/links", "mem", {"link": link[1]}).status_code == 201
    (row,) = chat.rows(
        "SELECT conversation_id FROM chat_destinations WHERE scope = 'person'"
        " AND organization_id = :o"
    )
    assert row.conversation_id is None


def test_a_mention_in_a_teams_channel_is_answered_without_data(chat: Chat) -> None:
    review(chat)
    chat.teams()
    link_teams(chat, "owner", "ana")
    chat.sim.say_teams("ana", "<at>Grulla</at> ¿qué vence?", TEAMS_CHANNEL)
    said = chat.said(TEAMS_CHANNEL, "teams")[-1]
    assert "in private" in said and "Accesos" not in said


# --- limits ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (
            "UPDATE organizations SET suspended_at = now(), suspension_reason = 'other'"
            " WHERE id = :o",
            "suspended",
        ),
        (
            "UPDATE organizations SET company_sign_in_since = now() WHERE id = :o",
            "with Microsoft or Google",
        ),
        (
            "DELETE FROM memberships WHERE organization_id = :o AND user_id = :u",
            "Link your account",
        ),
        (
            "UPDATE memberships SET role = 'auditor', access_expires_at = now() + interval '1 day'"
            " WHERE organization_id = :o AND user_id = :u",
            "Link your account",
        ),
    ],
)
def test_who_lost_access_sees_nothing(desk: Chat, change: str, says: str) -> None:
    params = {"o": desk.org, "u": uid(desk.client, desk.subs["mem"])}
    with desk.superuser.begin() as conn:
        conn.execute(text(change), {k: v for k, v in params.items() if f":{k}" in change})
    said = fake_chat.words(answered(desk, "luis"))
    assert says in said and "framework" not in said


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (
            "UPDATE organizations SET trial_ends_at = now() - interval '1 day',"
            " created_at = now() - interval '9 days' WHERE id = :o",
            "is read-only",
        ),
        ("UPDATE organizations SET paused_at = now() WHERE id = :o", "is paused"),
    ],
)
def test_a_read_only_organization_reads_and_does_not_write(
    desk: Chat, change: str, says: str
) -> None:
    with desk.superuser.begin() as conn:
        conn.execute(text(change), {"o": desk.org})
    assert "Accesos Q4" in fake_chat.words(answered(desk, "ana"))
    desk.sim.slash("ana", "incidente")
    done = desk.sim.submit_slack("ana", {"title": "Prueba", "aware_at": aware()})
    assert says in json.dumps(done, ensure_ascii=False)
    assert incidents(desk) == []


def test_a_button_never_falls_back_to_another_organization(desk: Chat) -> None:
    other, _ = org_with(desk.client, desk.superuser)
    button = {"type": "button", "action_id": "atesta_incident", "value": other}
    desk.sim.press_slack(answered(desk, "ana"), button, "ana")
    assert "ana" not in desk.sim.modals
    assert "Link your account" in fake_chat.words(
        desk.sim.messages("slack", SLACK_CHANNEL, "ana")[-1]
    )


def test_a_form_whose_link_is_gone_is_refused_and_writes_nothing(desk: Chat) -> None:
    link_second(desk)
    desk.sim.slash("ana", "incidente")  # for the second, linked last
    with desk.superuser.begin() as conn:
        gone = """UPDATE chat_destinations SET removed_at = now()
            WHERE scope = 'person' AND organization_id = :o"""
        conn.execute(text(gone), {"o": desk.sim.modals["ana"]["private_metadata"]})
    done = desk.sim.submit_slack("ana", {"title": "Del segundo", "aware_at": aware()})
    assert "no longer has access" in json.dumps(done, ensure_ascii=False)
    with desk.superuser.begin() as conn:
        found = conn.execute(text("SELECT title FROM incidents WHERE title = 'Del segundo'"))
        assert found.all() == []


def test_losing_one_organization_leaves_the_others(desk: Chat) -> None:
    second = link_second(desk)
    with desk.superuser.begin() as conn:
        conn.execute(text("DELETE FROM memberships WHERE organization_id = :o"), {"o": second})
    message = answered(desk, "ana")
    assert "Accesos Q4" in fake_chat.words(message)
    labels = [b["text"]["text"] for b in fake_chat.buttons(message)]
    assert "Switch organization" not in labels


def test_the_home_tab_is_emptied_when_access_is_lost(desk: Chat) -> None:
    desk.sim.open_home("luis")
    old = next(
        e
        for b in desk.sim.homes["luis"]["blocks"]
        if b["type"] == "actions"
        for e in b["elements"]
        if e["action_id"] == "atesta_incident"
    )
    with desk.superuser.begin() as conn:
        gone = "DELETE FROM memberships WHERE organization_id = :o AND user_id = :u"
        conn.execute(text(gone), {"o": desk.org, "u": uid(desk.client, desk.subs["mem"])})
    desk.sim.press_home("luis", old)  # pressed before the tab is opened again
    assert "no longer has access" in json.dumps(desk.sim.modals["luis"], ensure_ascii=False)
    desk.sim.open_home("luis")
    home = json.dumps(desk.sim.homes["luis"], ensure_ascii=False)
    assert "no longer has access" in home and "framework" not in home


@pytest.mark.parametrize("scope", ["person", "channel"])
def test_the_home_tab_is_emptied_when_the_link_is_removed(
    desk: Chat, scope: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat_slack_desk, "FORGET_WAITS", (0, 0))
    desk.sim.open_home("ana")
    desk.sim.fail_once["slack_home"] = True  # Slack is busy the first time
    assert "Accesos Q4" in json.dumps(desk.sim.homes["ana"], ensure_ascii=False)
    linked = desk.rows("SELECT id, scope, label FROM chat_destinations WHERE organization_id = :o")
    row = next(r for r in linked if r.scope == scope and r.label != "luis")
    assert desk.call("DELETE", f"/{row.id}", "owner").status_code == 204
    assert "Accesos Q4" not in json.dumps(desk.sim.homes["ana"], ensure_ascii=False)


def test_the_home_tab_of_an_account_left_for_another_is_emptied(desk: Chat) -> None:
    desk.sim.open_home("ana")
    with desk.superuser.begin() as conn:  # Luis leaves his account free
        gone = "UPDATE chat_destinations SET removed_at = now() WHERE label = 'luis'"
        conn.execute(text(gone))
    link_slack(desk, "owner", "luis")
    assert "Accesos Q4" not in json.dumps(desk.sim.homes["ana"], ensure_ascii=False)


def test_who_has_two_organizations_never_needs_two_connections(desk: Chat) -> None:
    link_second(desk)
    engine = create_engine(desk.factory.kw["bind"].url, pool_size=1, max_overflow=0, pool_timeout=1)
    before = db._factory
    db.configure(engine)
    try:
        assert "Accesos" in fake_chat.words(answered(desk, "ana"))
    finally:
        db._factory = before
        engine.dispose()


def link_second(desk: Chat) -> str:
    """Ana, owner of a second organization too, links the same account there."""
    first, subs = desk.org, desk.subs
    second, _ = org_with(desk.client, desk.superuser)
    with desk.superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO memberships (organization_id, user_id, role) VALUES (:o, :u, 'owner')"
            ),
            {"o": second, "u": uid(desk.client, subs["owner"])},
        )
    desk.org = second
    desk.slack(channel="C0SISTEMAS")
    desk.sim.slash("ana")
    # Already linked in the first: the notice of the second links the same account there.
    review(desk, "Accesos de la segunda")
    desk.due()
    desk.work()
    press(desk.sim, desk.shown("slack", "C0SISTEMAS")[-1], "Got it", "ana")
    link = link_in(desk.sim.messages("slack", "C0SISTEMAS", "ana")[-1])
    assert desk.call("POST", "/links", "owner", {"link": link}).status_code == 201
    desk.org = first
    return second


def test_somebody_in_two_organizations_can_switch(desk: Chat) -> None:
    link_second(desk)
    message = answered(desk, "ana")
    assert "Accesos de la segunda" in fake_chat.words(message)
    press(desk.sim, message, "Switch organization", "ana")
    switched = fake_chat.words(desk.sim.messages("slack", SLACK_CHANNEL, "ana")[-1])
    assert "Accesos Q4" in switched and "segunda" not in switched


def test_the_account_policy_reads_only_its_own_links(desk: Chat) -> None:
    """The policy itself, with no filter in the query (ADR-012 amendment 16)."""
    session = desk.factory()
    with session.begin():
        read = "SELECT external_user_id FROM chat_destinations"
        session.execute(text("SET LOCAL ROLE atesta_app"))
        assert session.execute(text(read)).all() == []
        account = f"slack:{fake_chat.SLACK_TEAM}:U0ANA"
        session.execute(text("SELECT set_config('app.chat_account', :a, true)"), {"a": account})
        assert [r[0] for r in session.execute(text(read))] == ["U0ANA"]
        changed = session.execute(text("UPDATE chat_destinations SET label = 'x'"))
        assert changed.rowcount == 0  # type: ignore[attr-defined]
    session.close()


def test_a_request_not_signed_by_slack_does_nothing(desk: Chat) -> None:
    for path, body in (("commands", b"command=/grulla"), ("events", b'{"type":"event_callback"}')):
        headers = {**desk.sim.sign_slack(body), "x-slack-signature": "v0=00"}
        address = f"/api/v1/chat/slack/{path}"
        assert desk.client.post(address, content=body, headers=headers).status_code == 401
        old = desk.sim.sign_slack(body, stamp=1)
        assert desk.client.post(address, content=body, headers=old).status_code == 401
    assert desk.sim.homes == {}


def test_slack_checks_the_address_with_a_signed_question(desk: Chat) -> None:
    body = json.dumps({"type": "url_verification", "challenge": "abc"}).encode()
    headers = {**desk.sim.sign_slack(body), "content-type": "application/json"}
    answer = desk.client.post("/api/v1/chat/slack/events", content=body, headers=headers)
    assert (answer.status_code, answer.json()) == (200, {"challenge": "abc"})


# --- the week -------------------------------------------------------------------------------------


def test_a_channel_gets_the_week_once(desk: Chat) -> None:
    for _ in range(2):
        with desk.in_org() as session:
            queue_weekly_chat(session, uuid.UUID(desk.org), now=datetime.now(UTC))
            session.commit()
    desk.work()
    (said,) = desk.said()
    assert "this week" in said and "Due in the next 7 days" in said
    assert [k for k, _ in desk.deliveries()] == ["weekly_summary"]
    assert events(desk.superuser, desk.org, "chat.channel_connected") == 1


# --- a message as a title -------------------------------------------------------------------------


def test_a_chosen_message_becomes_one_plain_line() -> None:
    assert plain_words("<p>Uno<br>dos</p>\n<at id='0'>Ana</at> &amp; tres") == "Uno dos Ana & tres"
    assert plain_words(None) == "" and len(plain_words("x " * 500)) <= 200
    assert slack_words("<https://x.es|enlace>\n&lt;b&gt;") == "https://x.es|enlace <b>"


def test_a_long_list_fits_in_both_platforms() -> None:
    options = tuple(Option(f"iso|A.{n}", f"A.{n} " + "ñ" * 90, "ISO 27001") for n in range(250))
    people = tuple(Option(str(uuid.uuid4()), f"persona{n}@x.es") for n in range(130))
    form = Form(
        verb="atesta_assign_save",
        org=uuid.uuid4(),
        title="Assign a measure",
        intro="Org.",
        submit="Save",
        fields=(
            Field("measure", "Measure", "select", options=options),
            Field("owner", "Owner", "select", required=False, options=people),
        ),
    )
    view = slack_modal(form)
    assert fake_chat._invalid_view(view) == []
    groups = view["blocks"][1]["element"]["option_groups"]
    assert sum(len(g["options"]) for g in groups) == 250  # Slack shows them all
    card = teams_form(form)
    assert len(json.dumps(card, ensure_ascii=False).encode()) < 28_000
    assert "Not every option fits here" in json.dumps(card, ensure_ascii=False)
