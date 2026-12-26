"""The public trust page (trust-page spec, #737, FR-21), on real PostgreSQL with RLS."""

import uuid
from typing import Any

import pytest
from atesta_api.modules.identity.api import enter_trust_address_context
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_billing import _plan
from .test_control_reviews import manual as manual
from .test_control_reviews import passing, reviews_url
from .test_framework_detail import detail_catalog as detail_catalog
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_supplier_assessments import call, ok, refused
from .test_suppliers import day
from .test_written_policies import _approve, _create, _save

EMPTY: dict[str, Any] = {
    "intro": "",
    "contact_email": "",
    "frameworks": [],
    "certificates": [],
    "policies": [],
    "controls": [],
}
CERTIFICATE = {
    "title": "ISO/IEC 27001",
    "issuer": "A body",
    "valid_until": day(90),
    "url": "https://body.example/123",
}
NOT_FOUND = (404, "compliance.trust_page_not_found")


def page(client: TestClient, org: str, sub: str) -> dict[str, Any]:
    return dict(ok(call(client, "GET", org, sub, "trust-page", None), 200))


def save(client: TestClient, org: str, sub: str, version: int, **over: object) -> Response:
    return call(client, "PUT", org, sub, "trust-page", {**EMPTY, **over, "version": version})


def act(client: TestClient, org: str, sub: str, what: str, body: object = None) -> Response:
    return call(client, "POST", org, sub, f"trust-page/{what}", body)


def public(client: TestClient, address: str) -> Response:
    return client.get(f"/api/v1/trust/{address.split('?id=')[1]}")


@pytest.fixture
def held(client: TestClient, superuser: Engine, manual: dict[str, str]) -> dict[str, Any]:
    """An organization with one approved policy, one draft policy and one supported control."""
    org, subs = org_with(client, superuser, ana="member", root="admin")
    root = subs["root"]
    control = manual["manual"]
    review = passing(client, org, root, control)
    ok(client.post(reviews_url(org, control), json=review, headers=auth(root)))
    policies = [
        _create(client, org, auth(root), title=title)["id"]
        for title in ("Access policy", "Draft policy")
    ]
    assert _save(client, org, policies[0], auth(root), "Text.", 0).status_code == 201
    assert _approve(client, org, policies[0], auth(root), 1).status_code == 201
    return {
        "org": org,
        "subs": subs,
        "root": root,
        "control": control,
        "framework": manual["active"],
        "policy": policies[0],
        "draft": policies[1],
    }


def _replan(superuser: Engine, org: str, plan: str | None) -> None:
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM subscriptions WHERE organization_id = :o"), {"o": org})
    if plan:
        _plan(superuser, org, plan)


@pytest.fixture
def published(client: TestClient, superuser: Engine, held: dict[str, Any]) -> dict[str, Any]:
    org, root = held["org"], held["root"]
    _plan(superuser, org, "from_50")
    picked = {
        "intro": "We look after what you trust us with.",
        "contact_email": "security@example.com",
        "frameworks": [held["framework"]],
        "certificates": [CERTIFICATE],
        "policies": [held["policy"]],
        "controls": [held["control"]],
    }
    saved = ok(save(client, org, root, 0, **picked), 200)
    live = ok(act(client, org, root, "publish", {"version": 1}), 200)
    assert (saved["published"], live["published"]) == (False, True)
    return {**held, "picked": picked, "address": live["address"]}


def test_nothing_is_picked_or_public_beforehand(
    client: TestClient, superuser: Engine, held: dict[str, Any]
) -> None:
    _plan(superuser, held["org"], "from_50")
    org, root = held["org"], held["root"]
    first = page(client, org, root)
    assert (first["version"], first["published"], first["address"]) == (0, False, None)
    assert first["picked"] == EMPTY
    assert held["framework"] in [f["key"] for f in first["frameworks"]]
    assert [p["id"] for p in first["policies"]] == [held["policy"]]
    assert [c["key"] for c in first["controls"]] == [held["control"]]
    refused(act(client, org, root, "publish", {"version": 1}), 409, "compliance.trust_page_changed")
    refused(act(client, org, root, "withdraw"), 409, "compliance.trust_page_unsaved")
    saved = ok(save(client, org, root, 0, controls=[held["control"]]), 200)
    refused(public(client, saved["address"]), *NOT_FOUND)


def test_a_framework_that_is_not_validated_says_so_to_whoever_reads_the_page(
    client: TestClient, superuser: Engine, published: dict[str, Any]
) -> None:
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET status = 'draft' WHERE key = :key"),
            {"key": published["framework"]},
        )
    [shown] = ok(public(client, published["address"]), 200)["frameworks"]
    assert shown == {"name": "Synthetic active", "status": "draft"}
    choices = page(client, published["org"], published["root"])["frameworks"]
    assert {c["key"]: c["status"] for c in choices}[published["framework"]] == "draft"


def test_a_trial_prepares_the_page_and_publishes_only_with_a_plan(
    client: TestClient, superuser: Engine, held: dict[str, Any]
) -> None:
    """Publishing is part of the contracted plans."""
    org, root = held["org"], held["root"]
    saved = ok(save(client, org, root, 0, intro="Hello"), 200)
    assert (saved["can_publish"], saved["preview"]["intro"]) == (False, "Hello")
    refused(
        act(client, org, root, "publish", {"version": 1}), 403, "compliance.trust_page_needs_plan"
    )
    refused(public(client, saved["address"]), *NOT_FOUND)
    assert events(superuser, org, "trust_page.published") == 0
    _plan(superuser, org, "from_50")
    assert page(client, org, root)["can_publish"] is True
    ok(act(client, org, root, "publish", {"version": 1}), 200)
    assert public(client, saved["address"]).status_code == 200


def test_a_published_page_shows_what_was_picked_and_nothing_else(
    client: TestClient, superuser: Engine, published: dict[str, Any]
) -> None:
    shown = ok(public(client, published["address"]), 200)
    assert shown.pop("updated_on")
    assert shown == {
        "organization_name": "Org",
        "intro": published["picked"]["intro"],
        "contact_email": "security@example.com",
        "frameworks": [{"name": "Synthetic active", "status": "released"}],
        "certificates": [CERTIFICATE],
        "policies": [{"title": "Access policy", "approved_on": day(0)}],
        "controls": [{"title_es": "Revisión", "title_en": "Review"}],
    }
    editor = page(client, published["org"], published["subs"]["ana"])
    assert {k: v for k, v in editor["preview"].items() if k != "updated_on"} == shown
    assert editor["left_out"] == []
    with superuser.connect() as conn:
        logged = conn.execute(
            text(
                "SELECT metadata::text FROM audit_events WHERE organization_id = :o"
                " AND action LIKE 'trust_page.%'"
            ),
            {"o": published["org"]},
        ).scalars()
        assert all("look after" not in m and "ISO" not in m for m in logged)
    assert events(superuser, published["org"], "trust_page.published") == 1


def test_what_stops_holding_leaves_the_page_and_comes_back(
    client: TestClient, superuser: Engine, published: dict[str, Any]
) -> None:
    org, root = published["org"], published["root"]
    control = published["control"]
    goal = f"/api/v1/orgs/{org}/frameworks/{published['framework']}/goal"
    off = {"followed": False, "audit_on": None}
    owner = auth(published["subs"]["owner"])
    assert client.post(goal, json=off, headers=owner).status_code == 201
    failing = {"status": "fail", "valid_until": day(30), "rationale": "The last test did not work."}
    ok(client.post(reviews_url(org, control), json=failing, headers=auth(root)))
    retire = f"/api/v1/orgs/{org}/policies/{published['policy']}/retirement"
    retired = client.post(retire, json={"reason": "Replaced"}, headers=auth(root))
    assert retired.status_code == 201, retired.text
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE trust_pages SET certificates = jsonb_set(certificates, '{0,valid_until}',"
                " to_jsonb((current_date - 2)::text)) WHERE organization_id = :o"
            ),
            {"o": org},
        )
    shown = ok(public(client, published["address"]), 200)
    assert not any(shown[k] for k in ("frameworks", "certificates", "policies", "controls"))
    editor = page(client, org, root)
    assert {(x["kind"], x["reason"]) for x in editor["left_out"]} == {
        ("framework", "not_followed"),
        ("certificate", "expired"),
        ("policy", "retired"),
        ("control", "not_supported"),
    }
    # It stays picked: saving again is allowed, and it returns when the records support it.
    kept = {**editor["picked"], "intro": "New words"}
    ok(save(client, org, root, editor["version"], **kept), 200)
    ok(
        client.post(
            reviews_url(org, control), json=passing(client, org, root, control), headers=auth(root)
        )
    )
    assert len(ok(public(client, published["address"]), 200)["controls"]) == 1


def test_a_control_no_visible_framework_reaches_is_neither_offered_nor_public(
    client: TestClient, superuser: Engine, published: dict[str, Any]
) -> None:
    """The console hides it, so the public page does too, however well the records support it."""
    org, root = published["org"], published["root"]
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE mappings SET retired_at = now() WHERE control_key = :c"),
            {"c": published["control"]},
        )
    assert ok(public(client, published["address"]), 200)["controls"] == []
    editor = page(client, org, root)
    assert editor["controls"] == []
    assert [x["reason"] for x in editor["left_out"]] == ["not_supported"]


def test_only_what_holds_can_be_picked(client: TestClient, held: dict[str, Any]) -> None:
    org, root = held["org"], held["root"]
    for bad in (
        {"policies": [held["draft"]]},
        {"policies": [str(uuid.uuid4())]},
        {"controls": ["none"]},
        {"frameworks": ["none"]},
    ):
        refused(save(client, org, root, 0, **bad), 422, "compliance.trust_page_choice_invalid")


@pytest.mark.parametrize(
    "bad",
    [
        {"intro": "x" * 2001},
        {"intro": "a\u0000b"},
        {"contact_email": "nobody"},
        {"certificates": [{**CERTIFICATE, "url": "javascript:alert(1)"}]},
        {"certificates": [{**CERTIFICATE, "url": "https://a.example@evil.example/"}]},
        {"certificates": [{**CERTIFICATE, "url": "https://a:b"}]},
        {"certificates": [{**CERTIFICATE, "url": "https://s3.example/a?X-Amz-Signature=abc"}]},
        {"certificates": [{**CERTIFICATE, "title": " "}]},
        {"certificates": [CERTIFICATE] * 21},
    ],
)
def test_unsafe_or_oversized_words_are_refused(
    client: TestClient, held: dict[str, Any], bad: dict[str, object]
) -> None:
    assert save(client, held["org"], held["root"], 0, **bad).status_code == 422


def test_a_version_somebody_replaced_is_neither_saved_nor_published(
    client: TestClient, superuser: Engine, held: dict[str, Any]
) -> None:
    org, root = held["org"], held["root"]
    _plan(superuser, org, "from_50")
    ok(save(client, org, root, 0, intro="One"), 200)
    refused(save(client, org, root, 0, intro="Two"), 409, "compliance.trust_page_changed")
    ok(save(client, org, held["subs"]["owner"], 1, intro="Three"), 200)
    refused(act(client, org, root, "publish", {"version": 1}), 409, "compliance.trust_page_changed")
    assert page(client, org, root)["picked"]["intro"] == "Three"


def test_withdrawing_and_a_new_address_work_at_once(
    client: TestClient, published: dict[str, Any]
) -> None:
    org, root, address = published["org"], published["root"], published["address"]
    withdrawn = ok(act(client, org, root, "withdraw"), 200)
    refused(public(client, address), *NOT_FOUND)
    ok(act(client, org, root, "publish", {"version": withdrawn["version"]}), 200)
    assert public(client, address).status_code == 200
    fresh = ok(act(client, org, root, "address"), 200)["address"]
    refused(public(client, address), *NOT_FOUND)
    assert public(client, fresh).status_code == 200
    refused(public(client, "x?id=unknown"), *NOT_FOUND)


@pytest.mark.parametrize("why", ["suspended", "paused", "no plan", "plan"])
def test_a_stopped_organization_shows_no_page(
    client: TestClient,
    superuser: Engine,
    published: dict[str, Any],
    why: str,
    request: pytest.FixtureRequest,
) -> None:
    org = published["org"]
    if why == "plan":
        request.getfixturevalue("small_plan_limited")
        _replan(superuser, org, "under_20")
        response = call(client, "GET", org, published["root"], "trust-page", None)
        assert (response.status_code, response.json()["detail"]["code"]) == (
            403,
            "billing.plan_limit",
        )
    elif why == "paused":
        owner = published["subs"]["owner"]
        response = call(client, "POST", org, owner, "pause", None)
        assert response.status_code < 300, response.text
    elif why == "no plan":
        _replan(superuser, org, None)
    else:
        with superuser.begin() as conn:
            conn.execute(
                text(
                    "UPDATE organizations SET suspended_at = now(), suspension_reason = 'other'"
                    " WHERE id = :o"
                ),
                {"o": org},
            )
    refused(public(client, published["address"]), *NOT_FOUND)


def test_roles_and_other_organizations(
    client: TestClient, superuser: Engine, published: dict[str, Any]
) -> None:
    org, ana = published["org"], published["subs"]["ana"]
    auditor = _add(superuser, client, org, "auditor", _future())
    assert call(client, "GET", org, auditor, "trust-page", None).status_code == 403
    assert save(client, org, ana, 1).status_code == 403
    for what in ("publish", "withdraw", "address"):
        assert act(client, org, ana, what, {"version": 1}).status_code == 403
    other, others = org_with(client, superuser)
    assert page(client, other, others["owner"])["version"] == 0
    assert call(client, "GET", org, others["owner"], "trust-page", None).status_code in (403, 404)


def test_the_address_policy_opens_one_published_page(
    client: TestClient, db_commit: sessionmaker[Session], published: dict[str, Any]
) -> None:
    address = published["address"].split("?id=")[1]

    def seen(value: str) -> int:
        with db_commit() as session, session.begin():
            enter_trust_address_context(session, value)
            return int(session.execute(text("SELECT count(*) FROM trust_pages")).scalar_one())

    assert (seen(address), seen("other")) == (1, 0)
    ok(act(client, published["org"], published["root"], "withdraw"), 200)
    assert seen(address) == 0
