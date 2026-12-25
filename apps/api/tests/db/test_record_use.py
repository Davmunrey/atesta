"""Which records the console menu keeps in their section (console-navigation spec), on Postgres."""

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import org_with
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import pack as pack


def _use(client: TestClient, org: str, sub: str) -> dict[str, tuple[bool, bool]]:
    response = client.get(f"/api/v1/orgs/{org}/record-use", headers=auth(sub))
    assert response.status_code == 200, response.text
    return {r["key"]: (r["needed"], r["used"]) for r in response.json()}


def test_a_record_is_needed_while_a_followed_framework_maps_its_control(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    assert _use(client, org, subs["ana"])["suppliers"] == (False, False)  # nothing asks for it
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO controls (key, title_es, title_en, description_es, description_en)"
                " VALUES ('ctl.supplier_cloud_review', 'x', 'x', 'x', 'x')"
                " ON CONFLICT DO NOTHING"
            )
        )
        conn.execute(
            text(
                "INSERT INTO mappings"
                " (framework_key, requirement_code, control_key, rationale, source)"
                " VALUES (:k, 'm.none', 'ctl.supplier_cloud_review', 'x', 'synthetic')"
            ),
            {"k": pack},
        )
    assert _use(client, org, subs["ana"])["suppliers"] == (True, False)

    goal = f"/api/v1/orgs/{org}/frameworks/{pack}/goal"
    off = {"followed": False, "audit_on": None}
    assert client.post(goal, json=off, headers=auth(subs["owner"])).status_code == 201
    assert _use(client, org, subs["ana"])["suppliers"] == (False, False)
    with superuser.begin() as conn:  # the fixture removes the pack's requirements next
        conn.execute(text("DELETE FROM mappings WHERE framework_key = :k"), {"k": pack})


def test_a_record_with_a_row_is_used_in_its_own_organization_only(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    url = f"/api/v1/orgs/{org}"
    created = client.post(
        f"{url}/suppliers",
        json={
            "name": "Synthetic",
            "service": "x",
            "criticality": "low",
            "review_months": 12,
            "cloud": False,
            "personal_data": False,
        },
        headers=auth(subs["owner"]),
    )
    assert created.status_code == 201, created.text
    assert _use(client, org, subs["owner"])["suppliers"][1] is True
    assert _use(client, other, other_subs["owner"])["suppliers"][1] is False
    outsider = client.get(f"{url}/record-use", headers=auth(other_subs["owner"]))
    assert outsider.status_code in (403, 404)


def test_any_table_of_a_record_counts_as_its_use(client: TestClient, superuser: Engine) -> None:
    """Governance, privacy and risks are one menu entry over several tables."""
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    before = _use(client, org, subs["owner"])
    assert not any(used for _, used in before.values())
    starts: dict[str, tuple[str, dict[str, object]]] = {
        "governance": ("committees", {"name": "x", "purpose": "", "members": "y", "active": True}),
        "risks": ("risk-analyses", {"title": "x", "scope": "", "copy_from": None}),
    }
    for key, (path, body) in starts.items():
        response = client.post(f"/api/v1/orgs/{org}/{path}", json=body, headers=owner)
        assert response.status_code == 201, response.text
        after = _use(client, org, subs["owner"])
        assert after[key][1] is True
        assert after["privacy"][1] is False
