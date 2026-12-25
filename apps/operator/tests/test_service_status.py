"""The service's incidents (customer-experience spec, #721), on real Postgres: the team publishes
as atesta_operator and anybody reads, without an account, as atesta_app."""

import threading
import uuid
from collections.abc import Iterator

import pytest
from atesta_api.main import create_app as create_customer_app
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from . import seed
from .conftest import Issuer, MakeStaff, bearer

URL = "/api/v1/service-status"
SAID = {"body_es": "Los escaneos tardan más.", "body_en": "Scans are slow."}
OPEN = {"part": "scans", "severity": "degraded", **SAID}


@pytest.fixture
def support(staff_pool: Issuer, make_staff: MakeStaff) -> dict[str, str]:
    return bearer(staff_pool.token(make_staff("support")))


@pytest.fixture(autouse=True)
def nothing_open(superuser: Engine) -> Iterator[None]:
    yield
    seed.run(superuser, "TRUNCATE service_incident_updates, service_incidents")


def test_an_incident_is_opened_updated_solved_and_read_without_an_account(
    client: TestClient, support: dict[str, str]
) -> None:
    public = TestClient(create_customer_app())
    calm = public.get("/api/v1/status").json()
    assert (calm["open"], calm["solved"]) == ([], [])
    assert calm["parts"] == ["app", "sign_in", "files", "scans", "email", "api"]

    opened = client.post(f"{URL}/incidents", json=OPEN, headers=support)
    assert opened.status_code == 201, opened.text
    (incident,) = public.get("/api/v1/status").json()["open"]
    assert (incident["part"], incident["severity"]) == ("scans", "degraded")
    assert incident["updates"][0]["state"] == "investigating"

    updates = f"{URL}/incidents/{incident['id']}/updates"
    for state in ("fixing", "solved"):
        done = client.post(updates, json={"state": state, **SAID}, headers=support)
        assert done.status_code == 201, done.text
    after = public.get("/api/v1/status").json()
    assert after["open"] == [] and after["solved"][0]["solved_at"]
    assert [u["state"] for u in after["solved"][0]["updates"]] == [
        "solved",
        "fixing",
        "investigating",
    ]
    again = client.post(updates, json={"state": "fixing", **SAID}, headers=support)
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "operator.incident_solved")
    reopened = client.post(f"{URL}/incidents", json=OPEN, headers=support)
    assert reopened.status_code == 201  # a solved one does not block the next


def test_a_double_click_opens_one_incident(
    client: TestClient, superuser: Engine, support: dict[str, str]
) -> None:
    codes: list[int] = []

    def press() -> None:
        codes.append(client.post(f"{URL}/incidents", json=OPEN, headers=support).status_code)

    presses = [threading.Thread(target=press) for _ in range(2)]
    for p in presses:
        p.start()
    for p in presses:
        p.join()
    assert sorted(codes) == [201, 409]
    actions = seed.run(
        superuser,
        "SELECT count(*) FROM operator_audit_events WHERE action = 'status.incident_opened'"
        " AND organization_id IS NULL AND target_id IN (SELECT id::text FROM service_incidents)",
    ).scalar_one()
    assert actions == 1


@pytest.mark.parametrize(
    "body",
    [
        {**OPEN, "body_en": " "},
        {**OPEN, "body_es": "x" * 1001},
        {**OPEN, "part": "billing"},
        {k: v for k, v in OPEN.items() if k != "body_en"},
    ],
)
def test_half_a_text_or_an_unknown_part_is_refused(
    client: TestClient, support: dict[str, str], body: dict[str, str]
) -> None:
    assert client.post(f"{URL}/incidents", json=body, headers=support).status_code == 422


def test_an_unknown_incident_is_not_found(client: TestClient, support: dict[str, str]) -> None:
    url = f"{URL}/incidents/{uuid.uuid4()}/updates"
    done = client.post(url, json={"state": "fixing", **SAID}, headers=support)
    assert (done.status_code, done.json()["detail"]["code"]) == (404, "operator.not_found")


def test_neither_role_rewrites_what_was_published(superuser: Engine) -> None:
    for role in ("SET LOCAL ROLE atesta_app", "SET LOCAL ROLE atesta_operator"):
        with pytest.raises(DBAPIError, match="permission denied"), superuser.begin() as conn:
            conn.execute(text(role))
            conn.execute(text("UPDATE service_incident_updates SET body_es = 'x'"))
