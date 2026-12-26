"""Evidence uploaded by hand with a guide (manual-evidence-guides spec, #766): real PostgreSQL."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.due import record_dues
from atesta_api.modules.evidence import by_hand
from atesta_api.modules.evidence.api import LocalEvidenceStore
from atesta_api.modules.identity.api import ContextReason, enter_org_context
from atesta_api.platform.clock import local_today
from atesta_core.by_hand import Document, Service
from atesta_core.dates import add_months
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from .conftest import auth
from .test_control_workspace import workspace as workspace
from .test_evidence_files import code, rows, upload
from .test_evidence_files import store as store
from .test_members import events, org_with, uid
from .test_rbac import _add, _future


@pytest.fixture
def guide(workspace: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """One service with two documents of the synthetic control. Returns the control."""

    def document(key: str) -> Document:
        return Document(
            id=key,
            title=f"Synthetic {key}",
            control=workspace,
            every_months=3,
            documentation="https://vendor.example/help",
            steps=("Open Settings.",),
            needs=None,
        )

    service = Service(
        "vendor", "Vendor", "cloud", date(2026, 12, 26), (document("people"), document("log"))
    )
    monkeypatch.setattr(by_hand, "_read", lambda folder: {"vendor": service})
    return workspace


def listed(client: TestClient, org: str, sub: str) -> dict[str, Any]:
    found = client.get(f"/api/v1/orgs/{org}/evidence-by-hand", headers=auth(sub))
    assert found.status_code == 200, found.text
    return dict(found.json())


def last_of(client: TestClient, org: str, sub: str) -> dict[str, Any]:
    return {d["id"]: d["last"] for d in listed(client, org, sub)["services"][0]["documents"]}


def due(client: TestClient, org: str, sub: str) -> list[tuple[str, str, bool]]:
    items = client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(sub)).json()
    return [(d["title"], d["due_on"], d["overdue"]) for d in items if d["kind"] == RENEWAL]


def age(superuser: Engine, org: str, days: int) -> None:
    """Move every renewal of the organization to the past, as if uploaded days ago."""
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE evidence_renewals SET renew_on = renew_on - :d,"
                " recorded_at = recorded_at - make_interval(days => :d)"
                " WHERE organization_id = :o"
            ),
            {"d": days, "o": org},
        )


RENEWAL = "evidence_renewal"


def test_what_a_guide_brings_is_evidence_of_its_control_with_a_date_to_renew_it(
    client: TestClient, superuser: Engine, guide: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    before = listed(client, org, subs["ana"])
    assert before["file_uploads"]["enabled"] is True
    first = before["services"][0]["documents"][0]
    assert (first["control_key"], first["control_title"]) == (guide, "Synthetic control")
    assert first["last"] is None

    sent = upload(client, org, guide, subs["ana"], guide="vendor.people")
    assert sent.status_code == 201, sent.text
    renew_on = add_months(local_today(), 3).isoformat()
    assert last_of(client, org, subs["ana"]) == {
        "people": {
            "evidence_id": sent.json()["id"],
            "uploaded_on": local_today().isoformat(),
            "renew_on": renew_on,
            "overdue": False,
        },
        "log": None,
    }
    page = client.get(f"/api/v1/orgs/{org}/controls/{guide}/evidence", headers=auth(subs["ana"]))
    assert [item["id"] for item in page.json()["items"]] == [sent.json()["id"]]
    with superuser.connect() as conn:
        decided = conn.execute(
            text("SELECT count(*) FROM control_reviews WHERE organization_id = :o"), {"o": org}
        ).scalar_one()
    assert decided == 0  # an upload never decides a control (ADR-005)


def test_sending_the_same_upload_again_renews_once(
    client: TestClient, superuser: Engine, guide: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    same = {"guide": "vendor.people", "submission_id": str(uuid.uuid4())}
    assert upload(client, org, guide, subs["owner"], **same).status_code == 201
    assert upload(client, org, guide, subs["owner"], **same).status_code == 200
    with superuser.connect() as conn:
        count = conn.execute(
            text("SELECT count(*) FROM evidence_renewals WHERE organization_id = :o"), {"o": org}
        ).scalar_one()
    assert count == 1


@pytest.mark.parametrize("name", ["", "vendor", "vendor.other", "other.people", "vendor.people.x"])
def test_an_unknown_guide_stores_nothing(
    client: TestClient, superuser: Engine, guide: str, store: LocalEvidenceStore, name: str
) -> None:
    org, subs = org_with(client, superuser)
    refused = upload(client, org, guide, subs["owner"], guide=name)
    assert (refused.status_code, code(refused)) == (422, "request.invalid")
    assert rows(superuser, org) == 0


def test_a_guide_of_another_control_is_refused(
    client: TestClient,
    superuser: Engine,
    guide: str,
    store: LocalEvidenceStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, subs = org_with(client, superuser)
    other = Document(
        "people", "People", "ctl.other", 3, "https://vendor.example", ("Open it.",), None
    )
    service = Service("vendor", "Vendor", "cloud", date(2026, 12, 26), (other,))
    monkeypatch.setattr(by_hand, "_read", lambda folder: {"vendor": service})
    assert upload(client, org, guide, subs["owner"], guide="vendor.people").status_code == 422
    assert rows(superuser, org) == 0


def test_it_falls_due_for_whoever_uploaded_it_until_it_is_uploaded_again(
    client: TestClient,
    superuser: Engine,
    app_engine: Engine,
    guide: str,
    store: LocalEvidenceStore,
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    upload(client, org, guide, subs["ana"], guide="vendor.people")
    assert due(client, org, subs["ana"]) == []
    age(superuser, org, 200)
    late = (add_months(local_today(), 3) - timedelta(days=200)).isoformat()
    assert due(client, org, subs["ana"]) == [("Vendor: Synthetic people", late, True)]
    with Session(app_engine) as session, session.begin():
        enter_org_context(session, uuid.UUID(org), ContextReason.JOB)
        [told] = [d for d in record_dues(session, uuid.UUID(org)) if d.kind == RENEWAL]
    assert str(told.owner_user_id) == uid(client, subs["ana"])
    assert told.path == f"/app/connections?org={org}#by-hand"

    upload(client, org, guide, subs["owner"], guide="vendor.people")
    assert due(client, org, subs["ana"]) == []


def _block(superuser: Engine, org: str, evidence_id: str) -> None:
    with superuser.begin() as conn:
        conn.execute(
            text(
                "UPDATE evidence_file_scans SET status = 'threats_found'"
                " WHERE organization_id = :o AND evidence_id = :e"
            ),
            {"o": org, "e": evidence_id},
        )


def test_a_file_with_malware_leaves_the_date_of_the_last_good_one(
    client: TestClient, superuser: Engine, guide: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    good = upload(client, org, guide, owner, guide="vendor.people").json()
    _block(superuser, org, upload(client, org, guide, owner, guide="vendor.people").json()["id"])
    assert last_of(client, org, owner)["people"]["evidence_id"] == good["id"]
    assert due(client, org, owner) == []
    # Stopped, and then only a blocked file: the good one from before no longer speaks for it.
    url = f"/api/v1/orgs/{org}/evidence-by-hand/vendor/people"
    assert client.delete(url, headers=auth(owner)).status_code == 204
    _block(superuser, org, upload(client, org, guide, owner, guide="vendor.people").json()["id"])
    assert [d[1] for d in due(client, org, owner)] == [local_today().isoformat()]


def test_a_file_with_malware_is_due_at_once(
    client: TestClient, superuser: Engine, guide: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    sent = upload(client, org, guide, subs["owner"], guide="vendor.people").json()
    _block(superuser, org, sent["id"])
    today = local_today().isoformat()
    assert due(client, org, subs["owner"]) == [("Vendor: Synthetic people", today, False)]


def test_an_organization_stops_uploading_it_and_the_evidence_stays(
    client: TestClient, superuser: Engine, guide: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    upload(client, org, guide, subs["ana"], guide="vendor.people")
    age(superuser, org, 200)
    url = f"/api/v1/orgs/{org}/evidence-by-hand/vendor/people"
    assert client.delete(url, headers=auth(subs["ana"])).status_code == 204
    assert last_of(client, org, subs["ana"])["people"] is None
    assert due(client, org, subs["ana"]) == []
    assert rows(superuser, org) == 1
    assert events(superuser, org, "evidence.renewal_stopped") == 1
    again = client.delete(url, headers=auth(subs["ana"]))
    assert (again.status_code, code(again)) == (404, "evidence.renewal_not_found")


def test_an_auditor_reads_but_neither_uploads_nor_stops(
    client: TestClient, superuser: Engine, guide: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    upload(client, org, guide, subs["owner"], guide="vendor.people")
    assert last_of(client, org, auditor)["people"] is not None
    url = f"/api/v1/orgs/{org}/evidence-by-hand/vendor/people"
    assert client.delete(url, headers=auth(auditor)).status_code == 403
    assert upload(client, org, guide, auditor, guide="vendor.people").status_code == 403


def test_another_organization_sees_nothing_of_it(
    client: TestClient, superuser: Engine, guide: str, store: LocalEvidenceStore
) -> None:
    org, subs = org_with(client, superuser)
    other, others = org_with(client, superuser)
    upload(client, org, guide, subs["owner"], guide="vendor.people")
    assert last_of(client, other, others["owner"])["people"] is None
    url = f"/api/v1/orgs/{org}/evidence-by-hand"
    assert client.get(url, headers=auth(others["owner"])).status_code == 404


def test_a_guide_no_longer_shipped_asks_for_nothing(
    client: TestClient,
    superuser: Engine,
    guide: str,
    store: LocalEvidenceStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, subs = org_with(client, superuser)
    upload(client, org, guide, subs["owner"], guide="vendor.people")
    age(superuser, org, 200)
    monkeypatch.setattr(by_hand, "_read", lambda folder: {})
    assert listed(client, org, subs["owner"])["services"] == []
    assert due(client, org, subs["owner"]) == []


def test_renewals_are_append_only_for_the_app_role(
    client: TestClient,
    superuser: Engine,
    app_engine: Engine,
    guide: str,
    store: LocalEvidenceStore,
) -> None:
    org, subs = org_with(client, superuser)
    upload(client, org, guide, subs["owner"], guide="vendor.people")
    for sql in ("UPDATE evidence_renewals SET renew_on = now()", "DELETE FROM evidence_renewals"):
        with (
            pytest.raises(DBAPIError, match="permission denied"),
            Session(app_engine) as session,
            session.begin(),
        ):
            enter_org_context(session, uuid.UUID(org), ContextReason.JOB)
            session.execute(text(sql))
