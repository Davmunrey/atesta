"""The asset inventory (linked-records spec, #735), on real PostgreSQL with RLS and the catalog's
risk method."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import events, org_with
from .test_risk_analysis import TODAY, Workspace
from .test_routines import _statements

SERVER: dict[str, Any] = {"name": "Servidor ERP", "asset_type": "HW", "owner": "Sistemas"}


class Inventory:
    """The inventory of a workspace: an organization with an open analysis."""

    def __init__(self, client: TestClient, superuser: Engine) -> None:
        self.client, self.work = client, Workspace(client, superuser)
        self.org, self.subs = self.work.org, self.work.subs
        self.url = f"/api/v1/orgs/{self.org}/assets"

    def send(self, method: str, path: str = "", who: str = "ana", **body: Any) -> Any:
        sub = self.work.auditor if who == "auditor" else self.subs[who]
        return self.client.request(method, self.url + path, json=body, headers=auth(sub))

    def ok(self, method: str, path: str = "", **body: Any) -> Any:
        response = self.send(method, path, **body)
        assert response.status_code in (200, 201), response.text
        return response.json()

    def refused(self, method: str, path: str = "", **body: Any) -> tuple[int, str]:
        response = self.send(method, path, **body)
        return response.status_code, response.json()["detail"]["code"]

    def names(self) -> list[str]:
        return [a["name"] for a in self.ok("GET")["assets"]]

    def analysis(self, **body: Any) -> str:
        """Another analysis, now the workspace's open one."""
        made = self.work.post(self.work.base, title="Otro", **body)
        assert made.status_code == 201, made.text
        self.work.url = f"{self.work.base}/{made.json()['id']}"
        return str(made.json()["id"])

    def take(self, *ids: str) -> Any:
        return self.work.post(self.work.url + "/assets/from-inventory", asset_ids=list(ids))


def test_every_change_is_kept_and_a_name_is_used_once(
    client: TestClient, superuser: Engine
) -> None:
    inventory = Inventory(client, superuser)
    made = inventory.ok("POST", **SERVER, location=" CPD  Madrid ", criticality="critical")
    assert (made["location"], made["criticality"], made["analyses"]) == (
        "CPD Madrid",
        "critical",
        0,
    )
    one = f"/{made['id']}"
    change = {**SERVER, "name": "Servidor central", "version_id": made["version_id"]}
    changed = inventory.ok("PUT", one, **change)
    assert [v["name"] for v in changed["versions"]] == ["Servidor central", "Servidor ERP"]
    again = {**change, "version_id": changed["version_id"]}
    assert len(inventory.ok("PUT", one, **again)["versions"]) == 2  # nothing changed
    assert inventory.refused("PUT", one, **change) == (409, "compliance.asset_changed")
    same = {**SERVER, "name": "  SERVIDOR   céntral"}
    assert inventory.refused("POST", **same) == (409, "compliance.asset_name_taken")
    assert inventory.refused("POST", name="x", asset_type="nope") == (
        422,
        "compliance.risk_invalid",
    )
    # Once out of use it stays, and its name is free; it cannot come back while another has it.
    ended = {**again, "ended_on": TODAY.isoformat()}
    now = inventory.ok("PUT", one, **ended)
    inventory.ok("POST", **same)
    assert len(inventory.names()) == 2
    back = {**again, "version_id": now["version_id"]}
    assert inventory.refused("PUT", one, **back) == (409, "compliance.asset_name_taken")
    assert events(superuser, inventory.org, "asset.created") == 2
    assert events(superuser, inventory.org, "asset.updated") == 2


def test_two_people_adding_one_name_at_once_add_one_asset(
    client: TestClient, superuser: Engine
) -> None:
    inventory = Inventory(client, superuser)
    with ThreadPoolExecutor(2) as pool:
        sent = [pool.submit(inventory.send, "POST", who=w, **SERVER) for w in ("owner", "ana")]
    assert sorted(s.result().status_code for s in sent) == [201, 409]


def test_an_asset_of_an_analysis_joins_the_inventory_with_its_id(
    client: TestClient, superuser: Engine
) -> None:
    inventory = Inventory(client, superuser)
    inventory.ok("POST", **SERVER)
    erp = inventory.work.asset("ERP", owner="Finanzas")
    typed = inventory.work.asset("servidor erp", asset_type="HW")
    found = {a["name"]: a for a in inventory.ok("GET")["assets"]}
    assert found.keys() == {"ERP", "Servidor ERP"}
    assert (found["ERP"]["id"], found["ERP"]["owner"]) == (erp, "Finanzas")
    assert found["Servidor ERP"]["id"] != typed  # used by its name
    assert [a["analyses"] for a in found.values()] == [1, 1]
    # Renamed in the inventory, it is still the one typed there.
    server = found["Servidor ERP"]
    change = {**SERVER, "name": "Servidor central", "version_id": server["version_id"]}
    assert inventory.ok("PUT", f"/{server['id']}", **change)["analyses"] == 1
    assert inventory.ok("GET")["missing"] == 0
    # Changing it in the analysis leaves the inventory alone, and the other way round.
    changed = inventory.work.post(
        inventory.work.url + "/assets", asset_id=erp, revision=1, name="ERP 2", asset_type="S"
    )
    assert changed.status_code == 201, changed.text
    assert "ERP" in inventory.names()
    detail = inventory.ok("GET", f"/{erp}")
    assert [(u["title"], u["accepted"]) for u in detail["used_in"]] == [("ERP 2026", False)]


def test_a_draft_takes_assets_with_the_values_they_had(
    client: TestClient, superuser: Engine
) -> None:
    inventory = Inventory(client, superuser)
    work = inventory.work
    server = work.asset("Servidor", asset_type="HW", values={"D": "A"})
    erp = work.asset("ERP", values={"D": "MA"}, depends_on=[server])
    work.threat(erp)
    new = inventory.ok("POST", name="Portátiles", asset_type="HW", owner="IT")["id"]
    first = work.url
    inventory.analysis()
    taken = inventory.take(erp, server, new, erp)
    assert taken.status_code == 201, taken.text
    rows = {a["name"]: a for a in taken.json()["asset_rows"]}
    assert (rows["ERP"]["asset_id"], rows["ERP"]["values"]) == (erp, {"D": "MA"})
    assert rows["ERP"]["depends_on"] == [server]
    assert (rows["Portátiles"]["owner"], rows["Portátiles"]["values"]) == ("IT", {})
    assert taken.json()["threat_rows"] == []
    assert len(inventory.take(erp, server).json()["asset_rows"]) == 3  # already there
    assert len(inventory.names()) == 3
    assert {a["name"]: a["analyses"] for a in inventory.ok("GET")["assets"]}["ERP"] == 2
    # Removed and taken again, it comes back without the threats it had.
    work.threat(erp)
    assert work.post(f"{work.url}/assets/{erp}/remove").status_code == 201
    back = inventory.take(erp).json()
    assert ({a["name"] for a in back["asset_rows"]}, back["threat_rows"]) == (set(rows), [])
    # The first analysis did not move, and an accepted one takes nothing.
    assert len(work.get(first).json()["asset_rows"]) == 2
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE risk_analyses SET approver_name = 'x', accepted_on = CURRENT_DATE,"
                " review_on = CURRENT_DATE + 20, approved_by = created_by, approved_at = now()"
                " WHERE organization_id = :o"
            ),
            {"o": inventory.org},
        )
    assert inventory.take(new).status_code == 409


def test_a_circle_between_two_analyses_is_not_taken(client: TestClient, superuser: Engine) -> None:
    inventory = Inventory(client, superuser)
    a = inventory.work.asset("A")
    b = inventory.work.asset("B", depends_on=[a])
    inventory.analysis()
    # Here A depends on B: taking A after B must not close the circle the two analyses make.
    inventory.work.asset("A", depends_on=[inventory.work.asset("B")])
    inventory.analysis()
    response = inventory.take(b, a)
    assert response.status_code == 201, response.text
    assert sum(len(r["depends_on"]) for r in response.json()["asset_rows"]) == 1


def test_only_assets_in_use_of_the_organization_are_taken(
    client: TestClient, superuser: Engine
) -> None:
    inventory, other = Inventory(client, superuser), Inventory(client, superuser)
    foreign = other.ok("POST", **SERVER)["id"]
    made = inventory.ok("POST", **SERVER)
    inventory.ok(
        "PUT",
        f"/{made['id']}",
        **SERVER,
        version_id=made["version_id"],
        ended_on=TODAY.isoformat(),
    )
    for wrong in (foreign, made["id"], str(uuid.uuid4())):
        response = inventory.take(wrong)
        assert response.json()["detail"]["code"] == "compliance.asset_not_found"
    assert inventory.refused("GET", f"/{foreign}") == (404, "compliance.asset_not_found")


def test_assets_recorded_before_the_inventory_are_brought_in(
    client: TestClient, superuser: Engine
) -> None:
    inventory = Inventory(client, superuser)
    old = inventory.work.asset("ERP", owner="Finanzas")
    inventory.work.asset("Servidor", asset_type="HW")
    original = inventory.work.url
    inventory.analysis(copy_from=original.rsplit("/", 1)[1])  # where the same asset has a new name
    renamed = inventory.work.post(
        inventory.work.url + "/assets", asset_id=old, revision=1, name="ERP nuevo", asset_type="S"
    )
    assert renamed.status_code == 201, renamed.text
    with superuser.begin() as conn:  # as they were before this version
        for statement in (
            "DELETE FROM asset_versions WHERE organization_id = :o",
            "DELETE FROM assets WHERE organization_id = :o",
        ):
            conn.execute(text(statement), {"o": inventory.org})
    assert inventory.ok("GET")["missing"] == 2
    inventory.ok("POST", name="servidor", asset_type="HW")
    assert inventory.ok("GET")["missing"] == 1
    after = inventory.ok("POST", "/bring-in")
    assert (after["missing"], [a["id"] for a in after["assets"]][0]) == (0, old)
    assert len(inventory.ok("POST", "/bring-in")["assets"]) == 2


def test_a_review_writes_evidence_with_what_it_counted(
    client: TestClient, superuser: Engine
) -> None:
    inventory = Inventory(client, superuser)
    review = {"reviewer_name": "Marta {Ruiz}", "reviewed_on": TODAY.isoformat(), "note": "Al día"}
    assert inventory.refused("POST", "/reviews", **review) == (
        409,
        "compliance.asset_inventory_empty",
    )
    inventory.ok("POST", **SERVER)
    inventory.ok("POST", name="Portátiles", asset_type="HW")
    [done] = inventory.ok("POST", "/reviews", **review)["reviews"]
    assert (done["in_use"], done["unowned"], done["note"]) == (2, 1, "Al día")
    [statement] = _statements(superuser, inventory.org, "ctl.asset_inventory")
    assert "Marta {Ruiz}" in statement
    assert events(superuser, inventory.org, "asset_inventory.reviewed") == 1


def test_who_may(client: TestClient, superuser: Engine) -> None:
    inventory = Inventory(client, superuser)
    made = inventory.ok("POST", **SERVER)
    assert inventory.send("GET", who="auditor").status_code == 200
    assert inventory.send("GET", f"/{made['id']}", who="auditor").status_code == 200
    review = {"reviewer_name": "x", "reviewed_on": TODAY.isoformat()}
    for method, path, body in (
        ("POST", "", SERVER),
        ("PUT", f"/{made['id']}", {**SERVER, "version_id": made["version_id"]}),
        ("POST", "/bring-in", {}),
        ("POST", "/reviews", review),
    ):
        assert inventory.send(method, path, who="auditor", **body).status_code == 403, path
    used = client.get(
        f"/api/v1/orgs/{inventory.org}/record-use", headers=auth(inventory.subs["ana"])
    ).json()
    assert next(u["used"] for u in used if u["key"] == "assets") is True
    org, subs = org_with(client, superuser)
    empty = client.get(f"/api/v1/orgs/{org}/assets", headers=auth(subs["owner"])).json()
    assert empty == {"assets": [], "missing": 0, "reviews": []}
