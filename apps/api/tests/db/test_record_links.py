"""What depends on what (linked-records spec, #736), on real PostgreSQL with RLS."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_assets import SERVER
from .test_continuity import SERVICE, TEST, day
from .test_members import events
from .test_risk_register import Register
from .test_suppliers import PROFILE

INCIDENT: dict[str, Any] = {
    "title": "Corte del correo",
    "aware_at": "2026-12-01T08:30:00+01:00",
    "significant": False,
    "personal_data": False,
}


class Records(Register):
    """Records of one organization that name each other."""

    def supplier(self, name: str = "Nube Ejemplo", **over: Any) -> str:
        return str(self.post("/suppliers", **{**PROFILE, "name": name, **over})["id"])

    def asset(self, name: str = "Servidor ERP") -> str:
        return str(self.post("/assets", **{**SERVER, "name": name})["id"])

    def service(self, name: str = "Tienda", tolerated: int = 1440, **over: Any) -> str:
        body = {**SERVICE, "name": name, "tolerated_minutes": tolerated, **over}
        return str(self.post("/continuity", **body)["id"])

    def incident(self) -> str:
        return str(self.post("/incidents", **INCIDENT)["id"])

    def link(self, source: tuple[str, str], target: tuple[str, str], **over: Any) -> Any:
        body = {
            "from_kind": source[0],
            "from_id": source[1],
            "to_kind": target[0],
            "to_id": target[1],
            "linked": True,
        }
        return self.post("/record-links", **{"who": "ana", **body, **over})

    def of(self, kind: str, one: str, who: str = "ana") -> Any:
        return self.get(f"/record-links/{kind}/{one}", who)

    def stops(self, kind: str, one: str) -> list[tuple[str, list[str]]]:
        return [(s["name"], s["through"]) for s in self.of(kind, one)["stops"]]


@pytest.fixture
def records(client: TestClient, superuser: Engine) -> Records:
    return Records(client, superuser)


def test_a_failure_reaches_the_services_directly_and_through_assets(records: Records) -> None:
    cloud, server, app = records.supplier(), records.asset(), records.asset("Portal")
    shop, desk = records.service("Tienda", 1440), records.service("Soporte", 240, rto_minutes=60)
    records.service("Nóminas")
    records.link(("asset", server), ("supplier", cloud))
    records.link(("asset", app), ("asset", server))
    records.link(("continuity", shop), ("asset", app))
    records.link(("continuity", desk), ("supplier", cloud))
    # The soonest tolerated downtime first, each with what the failure passes through.
    assert records.stops("supplier", cloud) == [
        ("Soporte", []),
        ("Tienda", ["Servidor ERP", "Portal"]),
    ]
    assert records.stops("asset", app) == [("Tienda", [])]
    assert records.of("continuity", shop)["stops"] == []
    assert [r["name"] for r in records.of("asset", server)["linked_from"]] == ["Portal"]


def test_what_would_stop_says_the_state_of_its_plan(records: Records) -> None:
    cloud, shop = records.supplier(), records.service()
    records.link(("continuity", shop), ("supplier", cloud))
    (found,) = records.of("supplier", cloud)["stops"]
    assert (found["approved"], found["last_test"], found["rto_minutes"]) == (False, None, 480)
    version = records.get(f"/continuity/{shop}")["version_id"]
    approval = {"version_id": version, "approver_name": "Dirección", "approved_on": day(0)}
    records.post(f"/continuity/{shop}/approvals", **approval)
    records.post(f"/continuity/{shop}/tests", **TEST)
    (found,) = records.of("supplier", cloud)["stops"]
    assert (found["approved"], found["last_test"]) == (True, "with_problems")


def test_what_is_no_longer_in_use_stops_nothing(records: Records) -> None:
    cloud, server = records.supplier(), records.asset()
    shop, old = records.service(), records.service("Fax")
    records.link(("asset", server), ("supplier", cloud))
    records.link(("continuity", shop), ("asset", server))
    records.link(("continuity", old), ("supplier", cloud))
    for path, body in (
        (f"/continuity/{old}", {**SERVICE, "name": "Fax"}),
        (f"/assets/{server}", SERVER),
    ):
        version = records.get(path)["version_id"]
        ended = records.put(path, **body, version_id=version, ended_on=day(0))
        assert ended.status_code == 200, ended.text
    assert records.stops("supplier", cloud) == []
    assert records.of("asset", server)["linked_from"][0]["ended"] is False
    # It is not offered, and cannot be named, but the links it had stay.
    assert server not in {r["id"] for r in records.of("continuity", old)["choices"]}
    late = records.link(("continuity", old), ("asset", server), expect=409)
    assert late == "compliance.link_ended"
    (link,) = records.of("continuity", shop)["links"]
    assert (link["id"], link["ended"]) == (server, True)


def test_an_incident_says_which_services_it_reaches(records: Records) -> None:
    cloud, incident = records.supplier(), records.incident()
    shop, desk = records.service(), records.service("Soporte")
    risk = records.risk()
    for service in (shop, desk):
        records.link(("continuity", service), ("supplier", cloud))
    for target in (("supplier", cloud), ("continuity", desk), ("risk", risk)):
        records.link(("incident", incident), target)
    assert records.stops("incident", incident) == [("Tienda", [])]  # it names the other itself
    assert [r["kind"] for r in records.of("incident", incident)["links"]] == [
        "continuity",
        "risk",
        "supplier",
    ]
    (about,) = records.of("risk", risk)["linked_from"]
    assert (about["name"], about["ended"]) == ("Corte del correo", False)
    records.post(f"/incidents/{incident}/updates", kind="closed", note="")
    assert records.of("risk", risk)["linked_from"][0]["ended"] is True
    left = records.link(("incident", incident), ("risk", risk), linked=False)
    assert len(left["links"]) == 2  # the cause is often known after it closed


def test_links_are_added_once_and_kept_when_removed(records: Records, superuser: Engine) -> None:
    cloud, shop = records.supplier(), records.service()
    pair = ("continuity", shop), ("supplier", cloud)
    assert cloud in {r["id"] for r in records.of("continuity", shop)["choices"]}
    for linked in (True, True, False, False, True):
        found = records.link(*pair, linked=linked)
        assert [r["id"] for r in found["links"]] == ([cloud] if linked else [])
        assert (cloud in {r["id"] for r in found["choices"]}) is not linked
    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT removed FROM record_links WHERE organization_id = :o ORDER BY recorded_at"
            ),
            {"o": records.org},
        )
        assert [r.removed for r in rows] == [False, True, False]
        said = conn.execute(
            text(
                "SELECT metadata::text FROM audit_events WHERE organization_id = :o"
                " AND action LIKE 'record_link.%'"
            ),
            {"o": records.org},
        ).scalars()
        assert not any("Nube" in s or "Tienda" in s for s in said)
    assert events(superuser, records.org, "record_link.added") == 2
    assert events(superuser, records.org, "record_link.removed") == 1


def test_assets_never_depend_on_each_other_in_a_circle(records: Records) -> None:
    a, b, c = (records.asset(n) for n in ("A", "B", "C"))
    records.link(("asset", a), ("asset", b))
    records.link(("asset", b), ("asset", c))
    assert records.of("asset", c)["choices"] == []
    assert records.link(("asset", c), ("asset", a), expect=422) == "compliance.link_circle"
    assert records.link(("asset", a), ("asset", a), expect=422) == "compliance.link_invalid"
    # Two people closing a circle at once: one of them is refused.
    x, y = records.asset("X"), records.asset("Y")

    def send(pair: tuple[str, str]) -> int:
        body = {"from_kind": "asset", "from_id": pair[0], "to_kind": "asset", "to_id": pair[1]}
        url, headers = f"{records.base}/record-links", auth(records.subs["ana"])
        body = {**body, "linked": True}
        return records.client.post(url, json=body, headers=headers).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(send, [(x, y), (y, x)])) == [201, 422]


def test_an_analysis_takes_the_dependencies_linked_in_the_inventory(records: Records) -> None:
    app, server, other = records.asset("Portal"), records.asset(), records.asset("Fax")
    records.link(("asset", app), ("asset", server))
    records.link(("asset", app), ("asset", other))
    analysis = records.post("/risk-analyses", title="Portal")["id"]
    path = f"/risk-analyses/{analysis}/assets/from-inventory"
    taken = records.post(path, asset_ids=[app, server])
    rows = {a["asset_id"]: a["depends_on"] for a in taken["asset_rows"]}
    assert rows == {app: [server], server: []}  # only among the assets that are there


def test_only_known_pairs_of_the_organization(records: Records) -> None:
    cloud, shop = records.supplier(), records.service()
    backwards = records.link(("supplier", cloud), ("continuity", shop), expect=422)
    assert backwards == "compliance.link_invalid"
    nobody = str(uuid.uuid4())
    for source, target in ((shop, nobody), (nobody, cloud)):
        missing = records.link(("continuity", source), ("supplier", target), expect=404)
        assert missing == "compliance.record_not_found"


def test_an_auditor_reads_and_another_organization_sees_nothing(
    client: TestClient, superuser: Engine, records: Records
) -> None:
    cloud, shop = records.supplier(), records.service()
    records.link(("continuity", shop), ("supplier", cloud))
    seen = records.of("supplier", cloud, "auditor")
    assert (len(seen["stops"]), seen["choices"]) == (1, [])
    assert records.of("continuity", shop, "auditor")["choices"] == []
    pair = ("continuity", shop), ("supplier", cloud)
    assert records.link(*pair, who="auditor", linked=False, expect=403)
    other = Records(client, superuser)
    theirs = other.service()
    assert other.link(("continuity", theirs), ("supplier", cloud), expect=404)
    read = client.get(
        f"{other.base}/record-links/supplier/{cloud}", headers=auth(other.subs["ana"])
    )
    assert read.status_code == 404
