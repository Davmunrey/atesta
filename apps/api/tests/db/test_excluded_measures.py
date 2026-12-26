"""A measure the scope excludes is not open work in any list (requirement-register spec, #621)."""

import uuid
from datetime import timedelta

import pytest
from atesta_api.modules.compliance.api import due_items, weekly_compliance
from atesta_api.platform.clock import local_today
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_api_keys_v2 import bearer, make_key
from .test_billing import _plan
from .test_members import org_with
from .test_notify_daily import in_org
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import BASIC, _uid, assessment, base
from .test_requirement_register import pack as pack


def test_an_excluded_measure_is_not_open_work_anywhere(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], pack: str
) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    due = local_today() + timedelta(days=7)
    assigned = client.post(
        base(org, pack) + "/assignments",
        json={
            "requirement_codes": ["m.cat", "m.dim"],
            "owner_user_id": _uid(client, subs["owner"]),
            "due_on": due.isoformat(),
        },
        headers=owner,
    )
    assert assigned.status_code == 201, assigned.text
    key = make_key(client, org, subs["owner"], ["compliance:read"])

    def open_work() -> list[set[str]]:
        mine = client.get(f"/api/v1/orgs/{org}/my-work", headers=owner).json()
        gaps = client.get("/api/v1/gaps", headers=bearer(key["token"])).json()
        with in_org(db_commit, org) as session:
            notices = due_items(session, uuid.UUID(org), frozenset({due}))
        return [
            {i["code"] for i in mine},
            {g["code"] for g in gaps if g["framework_key"] == pack} - {"m.none"},
            {i.title_es.split(":")[0].split()[-1] for i in notices if i.kind == "assignment"},
        ]

    assert open_work() == [{"m.cat", "m.dim"}] * 3
    client.post(base(org, pack) + "/scope", json={"axis_values": BASIC}, headers=owner)
    assert open_work() == [{"m.dim"}] * 3


def test_a_finished_measure_raises_no_reminder_until_it_gets_worse(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], pack: str
) -> None:
    """Whatever its date, past ones included (issue 691)."""
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    due = local_today() - timedelta(days=3)
    body = {
        "requirement_codes": ["m.cat"],
        "owner_user_id": _uid(client, subs["owner"]),
        "due_on": due.isoformat(),
    }
    client.post(base(org, pack) + "/assignments", json=body, headers=owner)

    def reminded() -> bool:
        with in_org(db_commit, org) as session:
            return bool(due_items(session, uuid.UUID(org), frozenset({due})))

    assert reminded()
    for change, expected in (
        ({"implementation": "implemented"}, False),
        ({"implementation": "not_implemented"}, True),
        ({"applicability": "not_applicable", "justification": "No hay"}, False),
    ):
        url = base(org, pack) + "/register/m.cat"
        made = client.post(url, json=assessment(**change), headers=owner)
        assert made.status_code == 201, made.text
        assert reminded() is expected


@pytest.mark.usefixtures("small_plan_limited")
def test_a_measure_outside_the_plan_raises_no_reminder(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session], pack: str
) -> None:
    """Its framework no longer opens, so nobody could finish it or change its date (issue 670)."""
    org, subs = org_with(client, superuser)
    due = local_today() + timedelta(days=7)
    body = {
        "requirement_codes": ["m.cat"],
        "owner_user_id": _uid(client, subs["owner"]),
        "due_on": due.isoformat(),
    }
    made = client.post(base(org, pack) + "/assignments", json=body, headers=auth(subs["owner"]))
    assert made.status_code == 201, made.text

    def reminded() -> tuple[int, int]:
        with in_org(db_commit, org) as session:
            daily = due_items(session, uuid.UUID(org), frozenset({due}))
            week = weekly_compliance(session, uuid.UUID(org), today=local_today())
        return len(daily), week.due_soon

    assert reminded() == (1, 1)
    _plan(superuser, org, "under_20")
    assert reminded() == (0, 0)
