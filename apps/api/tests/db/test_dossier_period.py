"""How each automated control did over a period (auditor-package spec, #871), on real PostgreSQL."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from .conftest import auth
from .test_dossier import mapped as mapped
from .test_members import org_with
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import base
from .test_requirement_register import pack as pack
from .test_task_proposals import scan
from .test_task_proposals import scanned as scanned


def _days_ago(at: str) -> int:
    return round((datetime.now(UTC) - datetime.fromisoformat(at)) / timedelta(days=1))


def test_a_period_says_when_an_automated_control_was_read_and_when_it_failed(
    client: TestClient, superuser: Engine, scanned: tuple[str, str, str]
) -> None:
    framework, control, check = scanned
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    connection = uuid.uuid4()
    for status, days in (
        ("fail", 400),
        ("pass", 200),
        ("fail", 120),
        ("not_evaluated", 110),
        ("fail", 100),
        ("pass", 60),
        ("fail", 2),
    ):
        scan(superuser, org, check, status, connection, days=days)

    def read(sub: str, organization: str, query: str = "") -> tuple[Any, Any]:
        response = client.get(base(organization, framework) + "/dossier" + query, headers=auth(sub))
        assert response.status_code == 200, response.text
        found = response.json()
        measure = next(r for r in found["requirements"] if r["code"] == "m.cat")
        return found["period"], measure["controls"][0]["readings"]

    period, readings = read(subs["owner"], org)
    assert (period["months"], period["controls"], period["read"], period["failed"]) == (12, 1, 1, 1)
    # The one of 400 days ago is outside, and the one that could not tell is not a reading.
    assert (readings["readings"], readings["failed"], readings["stretches"]) == (5, 3, 2)
    first, last = readings["failures"]
    assert (_days_ago(first["since"]), _days_ago(first["until"])) == (120, 60)
    assert (_days_ago(last["since"]), last["until"]) == (2, None)
    assert _days_ago(readings["gap_until"]) == 200  # nothing before it in the period

    period, readings = read(subs["owner"], org, "?months=3")
    assert period["months"] == 3
    assert (readings["readings"], readings["failed"]) == (2, 1)
    assert _days_ago(readings["first_at"]) == 60

    period, readings = read(other_subs["owner"], other)  # nobody else's scans
    assert (period["read"], period["failed"], readings) == (0, 0, None)

    refused = client.get(base(org, framework) + "/dossier?months=5", headers=auth(subs["owner"]))
    assert refused.status_code == 422


def test_a_long_history_of_failures_lists_the_newest_and_counts_the_rest(
    client: TestClient, superuser: Engine, scanned: tuple[str, str, str]
) -> None:
    framework, _, check = scanned
    org, subs = org_with(client, superuser)
    connection = uuid.uuid4()
    for day in range(24):
        scan(superuser, org, check, "fail" if day % 2 else "pass", connection, days=day)
    found = client.get(base(org, framework) + "/dossier", headers=auth(subs["owner"])).json()
    measure = next(r for r in found["requirements"] if r["code"] == "m.cat")
    readings = measure["controls"][0]["readings"]
    assert (readings["stretches"], len(readings["failures"])) == (12, 10)
    assert _days_ago(readings["failures"][-1]["since"]) == 1
