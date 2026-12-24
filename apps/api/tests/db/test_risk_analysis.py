"""Risk analysis (risk-analysis spec), on real PostgreSQL with RLS and the catalog's method."""

import csv
import io
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.suppliers import MADRID
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import events, org_with
from .test_rbac import _add, _future
from .test_routines import _statements

TODAY = datetime.now(MADRID).date()


class Workspace:
    """An organization with an open analysis, and short ways to write to it."""

    def __init__(self, client: TestClient, superuser: Engine) -> None:
        self.client = client
        self.org, self.subs = org_with(client, superuser, ana="member")
        self.auditor = _add(superuser, client, self.org, "auditor", _future())
        self.base = f"/api/v1/orgs/{self.org}/risk-analyses"
        created = self.post(self.base, title="ERP  2026", scope="Sede electrónica")
        assert created.status_code == 201, created.text
        self.url = f"{self.base}/{created.json()['id']}"

    def post(self, url: str, who: str = "ana", **body: Any) -> Any:
        return self.client.post(url, json=body, headers=auth(self.subs[who]))

    def get(self, url: str) -> Any:
        return self.client.get(url, headers=auth(self.subs["ana"]))

    def asset(self, name: str, **over: Any) -> str:
        body = {"name": name, "asset_type": "S", **over}
        response = self.post(self.url + "/assets", **body)
        assert response.status_code == 201, response.text
        return next(str(a["asset_id"]) for a in response.json()["asset_rows"] if a["name"] == name)

    def threat(self, asset: str, code: str = "A.24", **over: Any) -> Any:
        body = {
            "asset_id": asset,
            "threat": code,
            "likelihood": "A",
            "degradation": {"D": "100"},
            "revision": self.revision(asset, code),
            **over,
        }
        return self.post(self.url + "/threats", **body)

    def revision(self, asset: str, code: str) -> int | None:
        rows = self.get(self.url).json()["threat_rows"]
        found = (t["revision"] for t in rows if (t["asset_id"], t["threat"]) == (asset, code))
        return next(found, None)

    def accept(self, who: str = "owner", **over: Any) -> Any:
        body = {
            "approver_name": "Marta Ruiz",
            "accepted_on": TODAY.isoformat(),
            "review_on": (TODAY + timedelta(days=20)).isoformat(),
            "version": self.get(self.url).json()["version"],
            **over,
        }
        return self.post(self.url + "/acceptance", who, **body)


SAFE: dict[str, Any] = {
    "safeguards": "Balanceo y copia",
    "residual_likelihood": "B",
    "residual_degradation": {"D": "10"},
    "treatment": "mitigate",
    "action": "Contratar mitigación",
}


@pytest.fixture
def work(client: TestClient, superuser: Engine) -> Workspace:
    return Workspace(client, superuser)


def _code(response: Any) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


def test_the_method_is_served_to_any_member(work: Workspace) -> None:
    url = f"/api/v1/orgs/{work.org}/risk-method"
    method = work.client.get(url, headers=auth(work.auditor)).json()
    assert (method["id"], method["reviewed_by"]) == ("magerit_v3", None)
    assert [level["key"] for level in method["levels"]] == ["MB", "B", "M", "A", "MA"]
    assert isinstance(method["controls"], list)


def test_value_and_risk_follow_dependencies_and_the_tables(
    work: Workspace, superuser: Engine
) -> None:
    server = work.asset("Servidor", asset_type="HW")
    service = work.asset("Portal", values={"D": "A", "C": "B"}, depends_on=[server])
    found = work.threat(server, degradation={"D": "100", "I": "100"}).json()
    rows = {a["asset_id"]: a for a in found["asset_rows"]}
    assert rows[server]["accumulated"] == {"D": "A", "C": "B"}
    assert rows[service]["depends_on"] == [server]
    threat = found["threat_rows"][0]
    # Value A at 100% is impact A; at likelihood A the risk is MA. Integrity has no value.
    assert threat["potential"] == {
        "risk": "MA",
        "dimensions": {"D": {"impact": "A", "risk": "MA"}},
    }
    assert (threat["residual"], threat["complete"], found["incomplete"]) == (None, False, 1)

    found = work.threat(server, **SAFE).json()  # the latest revision wins
    threat = found["threat_rows"][0]
    # Value A at 10% is impact M; at likelihood B the risk is M.
    assert threat["residual"]["dimensions"] == {"D": {"impact": "M", "risk": "M"}}
    assert (found["threats"], found["incomplete"], found["residual"]) == (1, 0, {"M": 1})
    assert events(superuser, work.org, "risk_analysis.threat_recorded") == 2


def test_wrong_entries_are_refused(work: Workspace) -> None:
    asset = work.asset("Portal", values={"D": "A"})
    invalid = (422, "compliance.risk_invalid")
    assert _code(work.threat(asset, "A.99")) == invalid
    assert _code(work.threat(asset, likelihood="X")) == invalid
    assert _code(work.threat(asset, degradation={"Z": "10"})) == invalid
    assert _code(work.threat(asset, degradation={"D": "50"})) == invalid
    assert _code(work.threat(asset, control_keys=["ctl.nope"])) == invalid
    bad = {"name": "x", "asset_type": "Z"}
    assert _code(work.post(work.url + "/assets", **bad)) == invalid
    bad = {"name": "x", "asset_type": "S", "values": {"D": "X"}}
    assert _code(work.post(work.url + "/assets", **bad)) == invalid
    higher = (422, "compliance.risk_residual_higher")
    assert _code(work.threat(asset, **{**SAFE, "residual_likelihood": "MA"})) == higher
    assert _code(work.threat(asset, **{**SAFE, "residual_degradation": {"C": "1"}})) == higher
    assert work.threat(asset, **{**SAFE, "action": " "}).status_code == 422
    assert work.threat(asset, residual_likelihood="B").status_code == 422
    unknown = (404, "compliance.risk_asset_not_found")
    assert _code(work.threat(str(uuid.uuid4()))) == unknown


def test_a_dependency_cycle_is_refused(work: Workspace) -> None:
    server = work.asset("Servidor")
    portal = work.asset("Portal", depends_on=[server])
    body = {"name": "Servidor", "asset_type": "HW", "asset_id": server, "revision": 1}
    body["depends_on"] = [portal]
    cycle = (422, "compliance.risk_dependency_cycle")
    assert _code(work.post(work.url + "/assets", **body)) == cycle
    assert _code(work.post(work.url + "/assets", **{**body, "depends_on": [server]})) == cycle


def test_removing_an_asset_takes_its_threats_and_links(work: Workspace) -> None:
    server = work.asset("Servidor", values={"D": "A"})
    portal = work.asset("Portal", depends_on=[server])
    work.threat(server)
    work.threat(portal)
    removed = work.post(work.url + f"/assets/{server}/remove").json()
    assert (removed["assets"], removed["threats"]) == (1, 1)
    assert removed["asset_rows"][0]["depends_on"] == []
    again = work.post(work.url + f"/assets/{server}/remove")
    assert _code(again) == (404, "compliance.risk_asset_not_found")

    ref = {"asset_id": portal, "threat": "A.24"}
    assert work.post(work.url + "/threats/remove", **ref).json()["threats"] == 0
    gone = work.post(work.url + "/threats/remove", **ref)
    assert _code(gone) == (404, "compliance.risk_threat_not_found")
    assert work.threat(portal).json()["threats"] == 1  # it can come back


def test_acceptance_locks_leaves_evidence_and_falls_due(work: Workspace, superuser: Engine) -> None:
    incomplete = (409, "compliance.risk_incomplete")
    assert _code(work.accept()) == incomplete
    asset = work.asset("Portal", values={"D": "A"})
    work.threat(asset)
    assert _code(work.accept()) == incomplete
    work.threat(asset, **SAFE)
    assert work.accept("ana").status_code == 403
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    assert work.accept(accepted_on=tomorrow).status_code == 422
    assert work.accept(review_on=TODAY.isoformat()).status_code == 422
    assert work.accept(review_on=(TODAY + timedelta(days=1200)).isoformat()).status_code == 422
    accepted = work.accept()
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["acceptance"]["approver_name"] == "Marta Ruiz"

    locked = (409, "compliance.risk_analysis_approved")
    assert _code(work.threat(asset)) == locked
    assert _code(work.accept()) == locked
    assert _code(work.post(work.url + f"/assets/{asset}/remove")) == locked
    (statement,) = _statements(superuser, work.org, "ctl.risk_analysis")
    assert "«ERP 2026» (MAGERIT v3). Activos: 1; amenazas valoradas: 1." in statement
    assert "apreciable 1" in statement
    assert "Marta Ruiz" in statement
    assert events(superuser, work.org, "risk_analysis.accepted") == 1

    due = work.get(f"/api/v1/orgs/{work.org}/routines/due").json()
    assert [(d["kind"], d["title"]) for d in due] == [("risk_review", "ERP 2026")]


def test_an_accepted_copy_replaces_the_earlier_analysis(work: Workspace) -> None:
    server = work.asset("Servidor", asset_type="HW")
    work.asset("Portal", values={"D": "A"}, depends_on=[server])
    work.threat(server, **SAFE)
    first = work.accept().json()
    copied = work.post(work.base, title="ERP 2027", copy_from=first["id"]).json()
    assert (copied["assets"], copied["threats"], copied["acceptance"]) == (2, 1, None)
    assert copied["threat_rows"][0]["residual"]["risk"] == "M"
    due_url = f"/api/v1/orgs/{work.org}/routines/due"
    assert [d["title"] for d in work.get(due_url).json()] == ["ERP 2026"]  # still in force

    work.url = f"{work.base}/{copied['id']}"
    assert work.accept().status_code == 201
    assert [d["title"] for d in work.get(due_url).json()] == ["ERP 2027"]
    listed = {a["title"]: a["superseded"] for a in work.get(work.base).json()}
    assert listed == {"ERP 2026": True, "ERP 2027": False}


def test_a_copy_of_a_draft_also_replaces_the_accepted_one(work: Workspace) -> None:
    work.threat(work.asset("Portal", values={"D": "A"}), **SAFE)
    source = work.accept().json()["id"]
    for title in ("Borrador", "ERP 2027"):
        source = work.post(work.base, title=title, copy_from=source).json()["id"]
    work.url = f"{work.base}/{source}"
    assert work.accept().status_code == 201
    due = work.get(f"/api/v1/orgs/{work.org}/routines/due").json()
    assert [d["title"] for d in due] == ["ERP 2027"]
    register = work.get(f"/api/v1/orgs/{work.org}/risks").json()
    assert [a["title"] for a in register["analyses"]] == ["ERP 2027"]


def test_nobody_overwrites_or_accepts_what_they_did_not_see(work: Workspace) -> None:
    changed = (409, "compliance.risk_analysis_changed")
    asset = work.asset("Portal", values={"D": "A"})
    seen = work.threat(asset, **SAFE).json()
    assert _code(work.threat(asset, revision=None)) == changed  # someone else added it first
    assert work.threat(asset, **{**SAFE, "residual_likelihood": "A"}).status_code == 201
    assert _code(work.threat(asset, revision=1)) == changed
    assert _code(work.accept(version=seen["version"])) == changed
    body = {"name": "Portal web", "asset_type": "S", "asset_id": asset, "values": {"D": "A"}}
    assert work.post(work.url + "/assets", **body, revision=1).status_code == 201
    assert _code(work.post(work.url + "/assets", **body, revision=1)) == changed
    assert work.accept().status_code == 201


def test_a_threat_keeps_a_control_the_catalog_retired(work: Workspace, superuser: Engine) -> None:
    asset = work.asset("Portal", values={"D": "A"})
    work.threat(asset)
    with superuser.begin() as c:
        update = (
            "UPDATE risk_threat_revisions SET control_keys = '[\"ctl.gone\"]' WHERE asset_id = :a"
        )
        c.execute(text(update), {"a": asset})
    assert work.threat(asset, control_keys=["ctl.gone"], **SAFE).status_code == 201
    added = work.threat(asset, control_keys=["ctl.gone", "ctl.nope"], **SAFE)
    assert _code(added) == (422, "compliance.risk_invalid")


def test_the_digest_announces_the_review(work: Workspace, superuser: Engine) -> None:
    from atesta_api.modules.compliance.due import due_items
    from sqlalchemy.orm import Session

    work.threat(work.asset("Portal", values={"D": "A"}), **SAFE)
    review = TODAY + timedelta(days=7)
    assert work.accept(review_on=review.isoformat()).status_code == 201
    with Session(superuser) as session:
        (item,) = due_items(session, uuid.UUID(work.org), frozenset({review}))
    assert (item.kind, item.title_es, item.due_on) == ("risk_review", "ERP 2026", review)


def test_csv_in_both_languages_neutralises_formulas(work: Workspace, superuser: Engine) -> None:
    asset = work.asset("=cmd()", values={"D": "A", "C": "MB"})
    work.threat(asset, **SAFE)
    text = work.get(work.url + "/export.csv").content.decode("utf-8-sig")
    header, row = csv.reader(io.StringIO(text))
    cells = dict(zip(header, row, strict=True))
    assert cells["Activo"] == "'=cmd()"
    assert cells["Valor acumulado"] == "C: Muy bajo; D: Alto"
    assert cells["Amenaza"] == "A.24"
    assert cells["Título de la amenaza"] == "Denegación de servicio"
    assert (cells["Riesgo potencial"], cells["Riesgo residual"]) == ("Crítico", "Apreciable")
    assert cells["Tratamiento"] == "Mitigar"
    english = work.get(work.url + "/export.csv?lang=en").content.decode("utf-8-sig")
    assert "Critical" in english
    assert "Mitigate" in english
    assert events(superuser, work.org, "risk_analysis.exported") == 2


def test_roles_and_tenants(work: Workspace, client: TestClient, superuser: Engine) -> None:
    auditor = auth(work.auditor)
    assert client.get(work.url, headers=auditor).status_code == 200
    body = {"name": "x", "asset_type": "S"}
    assert client.post(work.url + "/assets", json=body, headers=auditor).status_code == 403
    other, subs = org_with(client, superuser)
    foreign = work.url.replace(work.org, other)
    owner = auth(subs["owner"])
    missing = (404, "compliance.risk_analysis_not_found")
    assert _code(client.get(foreign, headers=owner)) == missing
    assert _code(client.post(foreign + "/assets", json=body, headers=owner)) == missing
    copy = {"title": "x", "copy_from": work.url.rsplit("/", 1)[1]}
    url = f"/api/v1/orgs/{other}/risk-analyses"
    assert _code(client.post(url, json=copy, headers=owner)) == missing
