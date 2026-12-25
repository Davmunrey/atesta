"""Policies written in Atesta (written-policies spec), on real PostgreSQL with RLS."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from atesta_api.modules.notifications.api import WebhookKeys, configure_webhooks
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_api_keys_v2 import bearer, make_key
from .test_members import org_with
from .test_rbac import _add, _future

TODAY = local_today().isoformat()
Json = dict[str, Any]


def _org(client: TestClient, superuser: Engine) -> tuple[str, dict[str, dict[str, str]]]:
    org, subs = org_with(client, superuser, ana="member", root="admin")
    return org, {name: auth(sub) for name, sub in subs.items()}


def _create(client: TestClient, org: str, who: dict[str, str], **body: object) -> Json:
    response = client.post(f"/api/v1/orgs/{org}/policies", json=body, headers=who)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _save(
    client: TestClient, org: str, policy: str, who: dict[str, str], body: str, based_on: int
) -> Any:
    return client.post(
        f"/api/v1/orgs/{org}/policies/{policy}/texts",
        json={"body": body, "based_on": based_on},
        headers=who,
    )


def _approve(
    client: TestClient, org: str, policy: str, who: dict[str, str], number: int | None, **over: Any
) -> Any:
    body = {"version": "1.0", "approver_name": "Dirección", "approved_on": TODAY, **over}
    return client.post(
        f"/api/v1/orgs/{org}/policies/{policy}/approvals",
        json={**body, "text_number": number},
        headers=who,
    )


def _code(response: Any) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


def test_a_template_becomes_a_first_text_with_the_organizations_name(
    client: TestClient, superuser: Engine
) -> None:
    org, who = _org(client, superuser)
    name = client.get("/api/v1/me", headers=who["owner"]).json()["memberships"][0][
        "organization_name"
    ]
    listed = client.get(
        f"/api/v1/orgs/{org}/policy-templates", params={"locale": "en"}, headers=who["ana"]
    ).json()
    assert len(listed) == 10 and all(t["reviewed_by"] is None for t in listed)
    access = next(t for t in listed if t["key"] == "access_control")
    assert access["title"] == "Access control policy" and name in access["body"]
    policy = _create(client, org, who["root"], template_key="access_control", locale="es")
    assert policy["title"] == "Política de control de acceso"
    assert (policy["location_url"], policy["text_number"]) == (None, 1)
    detail = client.get(f"/api/v1/orgs/{org}/policies/{policy['id']}", headers=who["ana"]).json()
    assert name in detail["text"]["body"] and "Responsable de seguridad" in detail["text"]["gaps"]
    assert detail["template_reviewed_by"] is None


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"template_key": "access_control", "location_url": "https://example.com/p"}, 422),
        ({}, 422),
        ({"title": "   "}, 422),
        ({"template_key": "nope"}, 404),
    ],
)
def test_a_policy_starts_one_way(
    client: TestClient, superuser: Engine, body: Json, status: int
) -> None:
    org, who = _org(client, superuser)
    url = f"/api/v1/orgs/{org}/policies"
    assert client.post(url, json=body, headers=who["owner"]).status_code == status
    assert client.get(url, headers=who["owner"]).json() == []


def test_a_text_is_written_approved_changed_and_approved_again(
    client: TestClient, superuser: Engine
) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], title="Copias")["id"]
    url = f"/api/v1/orgs/{org}/policies/{policy}"
    # A contributor writes; only an admin approves.
    saved = _save(client, org, policy, who["ana"], "## Copias\r\n\r\nCada día.  ", 0)
    assert saved.status_code == 201, saved.text
    assert saved.json()["text"]["body"] == "## Copias\n\nCada día.\n"
    assert _approve(client, org, policy, who["ana"], 1).status_code == 403
    approved = _approve(client, org, policy, who["root"], 1)
    assert approved.status_code == 201, approved.text
    expected = hashlib.sha256("## Copias\n\nCada día.\n".encode()).hexdigest()
    assert approved.json()["latest"]["sha256"] == expected

    changed = _save(client, org, policy, who["ana"], "## Copias\n\nCada hora.", 1).json()
    assert (changed["text_number"], changed["latest"]["text_number"]) == (2, 1)  # 1 is in force
    old = client.get(f"{url}/texts/1", headers=who["ana"]).json()
    assert old["body"] == "## Copias\n\nCada día.\n" and old["sha256"] == expected
    # The same label cannot name two texts, and an approval names the latest text only.
    assert _code(_approve(client, org, policy, who["root"], 2)) == (
        409,
        "compliance.policy_version_used",
    )
    for number in (None, 1, 3):
        assert _code(_approve(client, org, policy, who["root"], number, version="2.0")) == (
            409,
            "compliance.policy_text_stale",
        )
    assert _approve(client, org, policy, who["root"], 2, version="2.0").status_code == 201
    detail = client.get(url, headers=who["ana"]).json()
    assert [(a["version"], a["text_number"]) for a in detail["approvals"]] == [
        ("2.0", 2),
        ("1.0", 1),
    ]
    assert [t["number"] for t in detail["texts"]] == [2, 1]
    assert client.get(f"{url}/texts/9", headers=who["ana"]).status_code == 404


def test_a_text_with_gaps_or_a_future_date_is_not_approved(
    client: TestClient, superuser: Engine
) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], title="Accesos")["id"]
    _save(client, org, policy, who["owner"], "Lo revisa [[Responsable]].", 0)
    assert _code(_approve(client, org, policy, who["owner"], 1)) == (
        409,
        "compliance.policy_has_gaps",
    )
    _save(client, org, policy, who["owner"], "Lo revisa Ana.", 1)
    later = (local_today() + timedelta(days=3)).isoformat()
    assert _code(_approve(client, org, policy, who["owner"], 2, approved_on=later)) == (
        422,
        "compliance.policy_approval_future",
    )


def test_two_people_saving_never_overwrite_each_other(
    client: TestClient, superuser: Engine
) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], title="Uso")["id"]
    assert _save(client, org, policy, who["ana"], "uno", 0).status_code == 201
    assert _save(client, org, policy, who["ana"], " uno\n", 1).json()["text_number"] == 2
    assert _save(client, org, policy, who["ana"], " uno\n\n", 2).json()["text_number"] == 2
    assert _code(_save(client, org, policy, who["root"], "dos", 1)) == (
        409,
        "compliance.policy_text_stale",
    )
    with ThreadPoolExecutor(4) as pool:
        results = list(
            pool.map(lambda i: _save(client, org, policy, who["ana"], f"a{i}", 2), range(4))
        )
    assert sorted(r.status_code for r in results) == [201, 409, 409, 409]


@pytest.mark.parametrize("body", ["", "  \n ", "a" * 60_001, "a\u0000b"])
def test_an_unusable_text_is_refused(client: TestClient, superuser: Engine, body: str) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], title="Uso")["id"]
    assert _save(client, org, policy, who["owner"], body, 0).status_code == 422


def test_the_longest_text_fits(client: TestClient, superuser: Engine) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], title="Uso")["id"]
    assert _save(client, org, policy, who["owner"], "a" * 60_000, 0).status_code == 201


def test_a_link_moves_into_atesta_with_its_history(client: TestClient, superuser: Engine) -> None:
    org, who = _org(client, superuser)
    link = "https://example.sharepoint.com/pol.pdf"
    policy = _create(client, org, who["owner"], title="Seguridad", location_url=link)["id"]
    assert _approve(client, org, policy, who["owner"], None, sha256="a" * 64).status_code == 201
    moved = _save(client, org, policy, who["owner"], "Texto", 0).json()
    assert (moved["latest"]["version"], moved["latest"]["text_number"]) == ("1.0", None)
    assert _code(_approve(client, org, policy, who["owner"], None, version="2.0"))[0] == 409
    assert _approve(client, org, policy, who["owner"], 1, version="2.0").status_code == 201


def test_a_retired_policy_leaves_the_register_and_stays_readable(
    client: TestClient, superuser: Engine
) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], title="Antigua")["id"]
    _save(client, org, policy, who["owner"], "Texto", 0)
    base = f"/api/v1/orgs/{org}"
    url = f"{base}/policies/{policy}/retirement"
    reason = {"reason": "La sustituye la política de copias"}
    assert client.post(url, json=reason, headers=who["ana"]).status_code == 403
    assert client.post(url, json={"reason": " "}, headers=who["owner"]).status_code == 422
    assert client.get(f"{base}/routines/due", headers=who["owner"]).json() != []
    assert client.post(url, json=reason, headers=who["owner"]).status_code == 201
    assert client.get(f"{base}/policies", headers=who["owner"]).json() == []
    assert client.get(f"{base}/routines/due", headers=who["owner"]).json() == []
    [retired] = client.get(f"{base}/retired-policies", headers=who["ana"]).json()
    assert retired["retired"]["reason"] == reason["reason"]
    detail = client.get(f"{base}/policies/{policy}", headers=who["ana"]).json()
    assert detail["text"]["body"] == "Texto\n"
    for response in (
        _save(client, org, policy, who["owner"], "Otro", 1),
        _approve(client, org, policy, who["owner"], 1),
        client.post(url, json=reason, headers=who["owner"]),
    ):
        assert _code(response) == (409, "compliance.policy_retired")


def test_an_auditor_reads_and_never_writes(client: TestClient, superuser: Engine) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], template_key="acceptable_use")["id"]
    auditor = auth(_add(superuser, client, org, "auditor", _future()))
    assert client.get(f"/api/v1/orgs/{org}/policies/{policy}", headers=auditor).status_code == 200
    assert _save(client, org, policy, auditor, "x", 1).status_code == 403


def test_a_policy_outlives_whoever_wrote_and_approved_it(
    client: TestClient, superuser: Engine
) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], title="Uso")["id"]
    _save(client, org, policy, who["root"], "Texto", 0)
    _approve(client, org, policy, who["root"], 1)
    members = client.get(f"/api/v1/orgs/{org}/members", headers=who["owner"]).json()
    root = next(m["user_id"] for m in members if m["role"] == "admin")
    gone = client.delete(f"/api/v1/orgs/{org}/members/{root}", headers=who["owner"])
    assert gone.status_code == 204, gone.text
    url = f"/api/v1/orgs/{org}/policies/{policy}"
    detail = client.get(url, headers=who["owner"])
    assert detail.status_code == 200, detail.text
    assert detail.json()["text"]["written_by"] is None
    assert detail.json()["approvals"][0]["recorded_by"] is None
    assert client.get(f"{url}/texts/1", headers=who["owner"]).json()["written_by"] is None


def test_another_organization_reaches_nothing(client: TestClient, superuser: Engine) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], template_key="acceptable_use")["id"]
    other, them = _org(client, superuser)
    for path in ("", "/texts/1"):
        response = client.get(
            f"/api/v1/orgs/{other}/policies/{policy}{path}", headers=them["owner"]
        )
        assert response.status_code == 404
    assert _save(client, other, policy, them["owner"], "x", 1).status_code == 404
    assert client.get(f"/api/v1/orgs/{other}/retired-policies", headers=them["owner"]).json() == []


def test_approval_leaves_evidence_and_no_event_carries_text(
    client: TestClient, superuser: Engine
) -> None:
    org, who = _org(client, superuser)
    policy = _create(client, org, who["owner"], title="Título reservado")["id"]
    _save(client, org, policy, who["owner"], "Contenido reservado", 0)
    _approve(client, org, policy, who["owner"], 1)
    client.post(
        f"/api/v1/orgs/{org}/policies/{policy}/retirement",
        json={"reason": "Motivo reservado"},
        headers=who["owner"],
    )
    with superuser.begin() as conn:
        statement = conn.scalar(
            text("SELECT statement FROM evidence_statements WHERE organization_id = :o"),
            {"o": org},
        )
        events = conn.execute(
            text(
                "SELECT action, metadata::text FROM audit_events WHERE organization_id = :o"
                " AND action LIKE 'policy.%' ORDER BY occurred_at"
            ),
            {"o": org},
        ).all()
    digest = hashlib.sha256(b"Contenido reservado\n").hexdigest()
    assert statement and digest in statement and "number 1" in statement
    assert [e[0] for e in events] == [
        "policy.created",
        "policy.text_saved",
        "policy.approved",
        "policy.retired",
    ]
    assert "reservado" not in "".join(e[1] for e in events)


@pytest.mark.parametrize("table", ["policy_texts", "policy_retirements"])
def test_the_new_records_are_append_only(superuser: Engine, table: str) -> None:
    with superuser.begin() as conn:
        grants = set(
            conn.scalars(
                text(
                    "SELECT privilege_type FROM information_schema.role_table_grants"
                    " WHERE grantee = 'atesta_app' AND table_name = :t"
                ),
                {"t": table},
            )
        )
    assert grants == {"SELECT", "INSERT"}


def test_a_key_reads_a_written_policy_with_a_link_to_its_page(
    client: TestClient, superuser: Engine
) -> None:
    """v1 promises integrators a link (api-integrators spec, part C), and never the text."""
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    policy = _create(client, org, owner, title="Copias")
    linked = _create(client, org, owner, title="Uso", location_url="https://example.test/uso")
    assert _save(client, org, policy["id"], owner, "## Secreto", 0).status_code == 201
    key = make_key(client, org, subs["owner"], ["routines:read"])["token"]
    response = client.get("/api/v1/policies", headers=bearer(key))
    found = {p["title"]: p for p in response.json()}
    assert found["Copias"]["location_url"].endswith(f"/app/policy?org={org}&id={policy['id']}")
    assert found["Copias"]["location_url"].startswith("http")
    assert found["Uso"]["location_url"] == linked["location_url"]
    assert "Secreto" not in response.text


def test_approving_a_written_text_tells_the_webhooks_that_chose_it(
    client: TestClient, superuser: Engine
) -> None:
    configure_webhooks(WebhookKeys(bytes(range(32))))
    try:
        org, subs = org_with(client, superuser)
        owner = auth(subs["owner"])
        hook = {
            "url": "https://hooks.example.com/in",
            "description": "SIEM",
            "events": ["policy.approved"],
        }
        assert client.post(f"/api/v1/orgs/{org}/webhooks", json=hook, headers=owner).is_success
        policy = _create(client, org, owner, title="Copias")["id"]
        assert _save(client, org, policy, owner, "Texto", 0).status_code == 201
        assert _approve(client, org, policy, owner, 1).status_code == 201
    finally:
        configure_webhooks(None)
    with superuser.connect() as conn:
        told = conn.execute(
            text("SELECT * FROM webhook_deliveries WHERE organization_id = :o"), {"o": org}
        ).all()
    assert len(told) == 1  # the approval, not the text saved before it
    assert "policy.approved" in str(told[0]) and policy in str(told[0])
