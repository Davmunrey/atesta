"""Supplier register (supplier-register spec), on real PostgreSQL with RLS."""

import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from atesta_api.modules.compliance.api import due_items
from atesta_core.dates import add_months
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_dossier import mapped as mapped
from .test_members import events, org_with
from .test_notify_daily import in_org
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base
from .test_requirement_register import pack as pack

TODAY = datetime.now(ZoneInfo("Europe/Madrid")).date()
PROFILE: dict[str, Any] = {
    "name": "Nube Ejemplo",
    "service": "Correo y archivos",
    "criticality": "critical",
    "cloud": True,
    "personal_data": True,
    "review_months": 12,
}


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def add(client: TestClient, org: str, sub: str, **over: object) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/orgs/{org}/suppliers", json={**PROFILE, **over}, headers=auth(sub)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def post(client: TestClient, org: str, sub: str, path: str, body: object = None) -> Response:
    return client.post(f"/api/v1/orgs/{org}/suppliers/{path}", json=body, headers=auth(sub))


def contract(**over: object) -> dict[str, object]:
    return {"kind": "contract", "title": "Contrato marco", "starts_on": day(-30), **over}


def review(**over: object) -> dict[str, object]:
    body = {"reviewed_on": day(0), "outcome": "acceptable", "impact": "Sin correo un día."}
    return {**body, **over}


def dues(client: TestClient, org: str, sub: str) -> list[dict[str, Any]]:
    return list(client.get(f"/api/v1/orgs/{org}/routines/due", headers=auth(sub)).json())


def test_a_change_is_a_new_version_and_saving_without_one_records_nothing(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    created = add(client, org, subs["ana"])
    url = f"/api/v1/orgs/{org}/suppliers/{created['id']}"
    body = {**PROFILE, "criticality": "important", "subcontractors": " Centro   de datos "}
    changed = client.put(url, json=body, headers=auth(subs["ana"]))
    assert changed.status_code == 200, changed.text
    assert changed.json()["subcontractors"] == "Centro de datos"
    assert [v["criticality"] for v in changed.json()["versions"]] == ["important", "critical"]
    same = client.put(url, json=body, headers=auth(subs["ana"])).json()
    assert len(same["versions"]) == 2
    assert events(superuser, org, "supplier.created") == 1
    assert events(superuser, org, "supplier.updated") == 1


def test_only_admins_review_auditors_read_and_other_organizations_see_nothing(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    other, other_subs = org_with(client, superuser)
    supplier = add(client, org, subs["owner"])["id"]
    auditor = _add(superuser, client, org, "auditor", _future())
    base_url = f"/api/v1/orgs/{org}/suppliers"
    assert client.post(base_url, json=PROFILE, headers=auth(auditor)).status_code == 403
    assert post(client, org, auditor, f"{supplier}/documents", contract()).status_code == 403
    assert post(client, org, subs["ana"], f"{supplier}/reviews", review()).status_code == 403
    assert client.get(f"{base_url}/{supplier}", headers=auth(auditor)).status_code == 200
    # The other organization's own context never reaches this supplier.
    own = other_subs["owner"]
    assert client.get(f"/api/v1/orgs/{other}/suppliers", headers=auth(own)).json() == []
    path = f"/api/v1/orgs/{other}/suppliers/{supplier}"
    assert client.get(path, headers=auth(own)).status_code == 404
    assert client.put(path, json=PROFILE, headers=auth(own)).status_code == 404
    assert post(client, other, own, f"{supplier}/reviews", review()).status_code == 404


@pytest.mark.parametrize(
    "over",
    [
        {"name": "  "},
        {"criticality": "extreme"},
        {"review_months": 0},
        {"review_months": 37},
        {"ended_on": (TODAY + timedelta(days=2)).isoformat()},
    ],
)
def test_a_supplier_with_bad_input_is_refused(
    client: TestClient, superuser: Engine, over: dict[str, object]
) -> None:
    org, subs = org_with(client, superuser)
    response = client.post(
        f"/api/v1/orgs/{org}/suppliers", json={**PROFILE, **over}, headers=auth(subs["owner"])
    )
    assert response.status_code == 422


def test_documents_and_reviews_with_bad_input_are_refused(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    supplier = add(client, org, subs["owner"])["id"]
    for document in (
        contract(expires_on=day(-31)),
        contract(issuer="CCN"),
        contract(terms=["free_text"]),
        contract(location_url="http://example.test/c"),
        contract(location_url="https://files.example.test/c?sig=abc&X-Amz-Signature=ff"),
        contract(kind="certificate", terms=["exit"]),
    ):
        response = post(client, org, subs["owner"], f"{supplier}/documents", document)
        assert response.status_code == 422, document
    for body in (
        review(reviewed_on=day(2)),
        review(impact=" "),
        review(outcome="with_measures"),
        review(outcome="not_acceptable", measures="  "),
    ):
        assert post(client, org, subs["owner"], f"{supplier}/reviews", body).status_code == 422, (
            body
        )


def test_a_renewal_withdraws_the_document_it_replaces(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    supplier = add(client, org, me)["id"]
    first = post(
        client, org, me, f"{supplier}/documents", contract(expires_on=day(-1), terms=["exit"])
    ).json()
    old = first["documents"][0]["id"]
    assert (first["contracts"], first["expired"]) == (0, 1)
    certificate = contract(kind="certificate", title="ENS", issuer="ENAC", replaces=old)
    wrong_kind = post(client, org, me, f"{supplier}/documents", certificate)
    assert wrong_kind.status_code == 404
    renewed = post(
        client,
        org,
        me,
        f"{supplier}/documents",
        contract(
            starts_on=day(0), expires_on=day(365), replaces=old, terms=["exit", "audit_right"]
        ),
    ).json()
    assert (renewed["contracts"], renewed["expired"]) == (1, 0)
    assert renewed["next_expiry_on"] == day(365)
    by_id = {d["id"]: d for d in renewed["documents"]}
    assert by_id.pop(old)["withdrawn_at"] is not None
    [new] = by_id.values()
    assert new["terms"] == ["audit_right", "exit"]  # in the register's order
    again = post(client, org, me, f"{supplier}/documents/{old}/withdraw")
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "compliance.supplier_document_withdrawn"
    gone = post(client, org, me, f"{supplier}/documents/{new['id']}/withdraw")
    assert gone.status_code == 200 and gone.json()["contracts"] == 0
    assert all(d["withdrawn_at"] for d in gone.json()["documents"])
    assert events(superuser, org, "supplier.document_added") == 2
    assert events(superuser, org, "supplier.document_withdrawn") == 2


def test_a_contract_that_has_not_started_is_not_in_force(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    supplier = add(client, org, subs["owner"])["id"]
    body = contract(starts_on=day(10))
    out = post(client, org, subs["owner"], f"{supplier}/documents", body).json()
    assert (out["contracts"], out["expired"]) == (0, 0)


def test_a_review_leaves_evidence_and_an_older_one_does_not_replace_it(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    supplier = add(client, org, me)["id"]
    post(client, org, me, f"{supplier}/documents", contract())
    body = review(outcome="with_measures", measures="Copia {semanal} fuera del proveedor.")
    out = post(client, org, me, f"{supplier}/reviews", body)
    assert out.status_code == 201, out.text
    late = post(client, org, me, f"{supplier}/reviews", review(reviewed_on=day(-400))).json()
    assert late["last_review"]["outcome"] == "with_measures"
    assert late["next_review_on"] == add_months(TODAY, 12).isoformat()
    assert [r["reviewed_on"] for r in late["reviews"]] == [day(0), day(-400)]
    with superuser.begin() as conn:
        statements = list(
            conn.scalars(
                text("SELECT statement FROM evidence_statements WHERE organization_id = :o"),
                {"o": org},
            )
        )
    [mine] = [s for s in statements if "acceptable with measures" in s]
    assert "Supplier “Nube Ejemplo” (Correo y archivos). Criticality: critical." in mine
    assert "Impact if it fails: Sin correo un día." in mine
    assert "Measures agreed: Copia {semanal} fuera del proveedor." in mine
    assert (
        "Contracts in force: 1; certificates in force: 0; documents past their end date: 0." in mine
    )
    assert events(superuser, org, "supplier.reviewed") == 2
    with superuser.begin() as conn:
        details = conn.scalars(
            text(
                "SELECT metadata::text FROM audit_events WHERE organization_id = :o"
                " AND action LIKE 'supplier.%'"
            ),
            {"o": org},
        ).all()
    assert not any("Nube" in d or "correo" in d for d in details)


def test_the_evidence_names_who_recorded_it_as_the_dossier_does(
    client: TestClient, superuser: Engine
) -> None:
    """#851: by name and role, in the language of what the organization sends out."""
    org, subs = org_with(client, superuser, ana="admin")
    supplier = add(client, org, subs["owner"])["id"]
    named = {"display_name": "Ana {Ruiz}"}
    assert client.patch("/api/v1/me", json=named, headers=auth(subs["ana"])).status_code == 200
    spanish = {"locale": "es"}
    for sub in (subs["owner"], subs["ana"]):
        assert post(client, org, sub, f"{supplier}/reviews", review()).status_code == 201
    url = f"/api/v1/orgs/{org}/locale"
    assert client.put(url, json=spanish, headers=auth(subs["owner"])).status_code == 200
    for sub in (subs["owner"], subs["ana"]):
        assert post(client, org, sub, f"{supplier}/reviews", review()).status_code == 201
    with superuser.begin() as conn:
        found = conn.scalars(
            text("SELECT statement FROM evidence_statements WHERE organization_id = :o"),
            {"o": org},
        ).all()
    assert "@" not in "".join(found)
    assert len(found) == 4
    for words in (
        "; recorded by someone who gave no name (owner).",
        "; recorded by Ana {Ruiz} (admin).",
        "; registrado por alguien que no puso su nombre (propietario).",
        "; registrado por Ana {Ruiz} (administrador).",
    ):
        assert sum(words in statement for statement in found) == 1, words


def test_what_falls_due(
    client: TestClient, superuser: Engine, db_commit: sessionmaker[Session]
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    add(client, org, me, name="Nunca revisado")
    late = add(client, org, me, name="Tarde", review_months=1)["id"]
    post(client, org, me, f"{late}/reviews", review(reviewed_on=day(-60)))
    calm = add(client, org, me, name="Al día")["id"]
    post(client, org, me, f"{calm}/reviews", review())
    for title, end in (("Pronto", 7), ("Lejos", 90)):
        body = contract(title=title, expires_on=day(end))
        post(client, org, me, f"{calm}/documents", body)
    ended = add(client, org, me, name="Terminado", ended_on=day(-1))["id"]
    items = dues(client, org, me)
    found = {(i["kind"], i["title"], i["due_on"], i["overdue"]) for i in items}
    overdue = add_months(TODAY - timedelta(days=60), 1).isoformat()
    assert found == {
        ("supplier_unreviewed", "Nunca revisado", None, False),
        ("supplier_review", "Tarde", overdue, True),
        ("supplier_document", "Pronto (Al día)", day(7), False),
    }
    [document] = [i for i in items if i["kind"] == "supplier_document"]
    assert document["id"] == calm and document["item_id"]
    with in_org(db_commit, org) as session:
        digest = due_items(session, uuid.UUID(org), frozenset({TODAY + timedelta(days=7)}))
    assert [(i.kind, i.title_es) for i in digest] == [("supplier_document", "Pronto (Al día)")]
    assert digest[0].path == f"/app/supplier?org={org}&id={calm}"
    refused = post(client, org, me, f"{ended}/documents", contract())
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "compliance.supplier_ended"
    assert post(client, org, me, f"{ended}/reviews", review()).status_code == 409


def test_the_report_and_the_dossier_show_suppliers(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, _ = mapped
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    supplier = add(client, org, me)["id"]
    add(client, org, me, name="Terminado", ended_on=day(-1))
    add(client, org, me, name="Otro")
    post(client, org, me, f"{supplier}/reviews", review())
    post(client, org, me, f"{supplier}/documents", contract(expires_on=day(3)))
    report = client.get(f"/api/v1/orgs/{org}/report", headers=auth(me)).json()
    assert report["done"]["suppliers_reviewed"] == 1
    assert {i["kind"] for i in report["due"]} == {"supplier_unreviewed", "supplier_document"}
    dossier = client.get(base(org, framework) + "/dossier", headers=auth(me)).json()
    assert [s["name"] for s in dossier["routines"]["suppliers"]] == ["Nube Ejemplo", "Otro"]
    pending = dossier["summary"]["routines"]
    assert (pending["suppliers_due"], pending["suppliers_unreviewed"]) == (0, 1)
    assert pending["supplier_documents_due"] == 1


def test_the_app_role_cannot_rewrite_history(superuser: Engine) -> None:
    with superuser.connect() as conn:
        for table in ("suppliers", "supplier_versions", "supplier_reviews"):
            allowed = conn.scalar(
                text("SELECT has_table_privilege('atesta_app', :t, 'UPDATE, DELETE')"), {"t": table}
            )
            assert allowed is False, table
