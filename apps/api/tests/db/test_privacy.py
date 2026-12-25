"""Privacy registers (privacy-register spec), on real PostgreSQL with RLS."""

import csv
import io
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.api import due_items
from atesta_core.dates import add_months
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session, sessionmaker

from .conftest import auth
from .test_dossier import mapped as mapped
from .test_members import events, org_with
from .test_notify_daily import in_org
from .test_org_closure import _request_closure
from .test_org_closure import operator as operator
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import base
from .test_requirement_register import pack as pack
from .test_routines import _statements
from .test_routines_b import clock_pack as clock_pack
from .test_suppliers import TODAY, contract, day, dues
from .test_suppliers import add as add_supplier
from .test_suppliers import post as post_supplier

CONTROL = "ctl.privacy_management"
ACTIVITY: dict[str, Any] = {
    "name": "Gestión de clientes",
    "role": "controller",
    "purpose": "Atender pedidos y facturar",
    "people": "Clientes",
    "data": "Nombre, correo y dirección",
    "special_data": False,
    "criminal_data": False,
    "legal_basis": "art6_b",
    "retention": "Seis años tras la última factura",
    "security": "Cifrado y acceso con doble factor",
}
PROFILE = {"controller": "Ejemplo SL", "contact": "privacidad@ejemplo.test", "review_months": 6}
ASSESSMENT: dict[str, Any] = {
    "description": "Perfilado de clientes con datos de compra.",
    "necessity": "No hay otra forma con menos datos.",
    "risks": [
        {"risk": "Acceso no autorizado", "likelihood": "medium", "severity": "high",
         "measures": "Doble factor", "remaining": "low"},
        {"risk": "Decisión injusta", "likelihood": "low", "severity": "high",
         "remaining": "high"},
    ],
}  # fmt: skip
BREACH: dict[str, Any] = {
    "role": "controller",
    "nature": ["availability", "confidentiality"],
    "facts": "Copia de un servidor de ficheros.",
}


def call(
    client: TestClient, method: str, org: str, sub: str, path: str, body: object = None
) -> Response:
    url = f"/api/v1/orgs/{org}/{path}"
    return client.request(method, url, json=body, headers=auth(sub))


def ok(response: Response) -> Any:  # noqa: ANN401  # JSON body
    assert response.status_code in (200, 201), response.text
    return response.json()


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


def activity(client: TestClient, org: str, sub: str, **over: object) -> dict[str, Any]:
    out: dict[str, Any] = ok(
        call(client, "POST", org, sub, "privacy/activities", {**ACTIVITY, **over})
    )
    return out


def request(client: TestClient, org: str, sub: str, **over: object) -> dict[str, Any]:
    body = {"reference": "SOL-1", "right": "access", "received_on": day(0), **over}
    out: dict[str, Any] = ok(call(client, "POST", org, sub, "privacy/requests", body))
    return out


def entry(client: TestClient, org: str, sub: str, request_id: str, **body: object) -> Response:
    full = {"happened_on": day(0), **body}
    return call(client, "POST", org, sub, f"privacy/requests/{request_id}/entries", full)


def incident(client: TestClient, org: str, sub: str, **over: object) -> dict[str, Any]:
    aware = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    body = {"title": "Fuga", "aware_at": aware, "significant": False, "personal_data": False}
    out: dict[str, Any] = ok(call(client, "POST", org, sub, "incidents", {**body, **over}))
    return out


def audit_details(superuser: Engine, org: str) -> list[str]:
    with superuser.begin() as conn:
        rows = conn.scalars(
            text("SELECT metadata::text FROM audit_events WHERE organization_id = :o"), {"o": org}
        )
        return list(rows)


# --- record of processing (#608) -----------------------------------------------------------


def test_a_change_is_a_new_version_and_saving_without_one_records_nothing(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    created = activity(client, org, subs["ana"], purpose="  Atender   pedidos ")
    assert created["purpose"] == "Atender pedidos"
    path = f"privacy/activities/{created['id']}"
    body = {**ACTIVITY, "retention": "Cinco años"}
    changed = ok(call(client, "PUT", org, subs["ana"], path, body))
    assert [v["retention"] for v in changed["versions"]] == ["Cinco años", ACTIVITY["retention"]]
    same = ok(call(client, "PUT", org, subs["ana"], path, body))
    assert len(same["versions"]) == 2
    assert events(superuser, org, "processing_activity.created") == 1
    assert events(superuser, org, "processing_activity.updated") == 1
    assert not any("pedidos" in d or "Cinco" in d for d in audit_details(superuser, org))


@pytest.mark.parametrize(
    "over",
    [
        {"legal_basis": None},
        {"legal_basis": "art6_z"},
        {"people": " "},
        {"data": ""},
        {"others": "Socio SL"},
        {"role": "joint"},
        {"role": "processor"},
        {"special_basis": "art9_a"},
        {"safeguard": "art45"},
        {"ended_on": (TODAY + timedelta(days=2)).isoformat()},
    ],
)
def test_an_incoherent_activity_is_refused(
    client: TestClient, superuser: Engine, over: dict[str, object]
) -> None:
    org, subs = org_with(client, superuser)
    refused = call(client, "POST", org, subs["owner"], "privacy/activities", {**ACTIVITY, **over})
    assert refused.status_code == 422


def test_roles_and_other_organizations(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser, ana="member")
    other, other_subs = org_with(client, superuser)
    me, ana, stranger = subs["owner"], subs["ana"], other_subs["owner"]
    auditor = _add(superuser, client, org, "auditor", _future())
    made = activity(client, org, ana)["id"]
    asked = request(client, org, ana)["id"]
    broken = incident(client, org, ana)["id"]
    supplier = add_supplier(client, org, ana)["id"]
    screening = {"criteria": [], "needed": False, "reasoning": "No cumple criterios"}
    member_writes: list[tuple[str, str, object]] = [
        ("POST", "privacy/activities", ACTIVITY),
        ("PUT", f"privacy/activities/{made}", ACTIVITY),
        ("POST", f"privacy/activities/{made}/impact/screenings", screening),
        ("POST", f"privacy/activities/{made}/impact/assessments", ASSESSMENT),
        ("POST", "privacy/requests", {"reference": "x", "right": "access", "received_on": day(0)}),
        ("POST", f"privacy/requests/{asked}/entries",
         {"kind": "note", "happened_on": day(0), "note": "n"}),
        ("PUT", f"incidents/{broken}/breach", BREACH),
        ("PUT", f"suppliers/{supplier}/processing", {"role": "controller"}),
    ]  # fmt: skip
    for method, path, body in member_writes:
        assert call(client, method, org, auditor, path, body).status_code == 403, path
        ok(call(client, method, org, ana, path, body))
        if made in path or asked in path or broken in path or supplier in path:
            assert call(client, method, other, stranger, path, body).status_code == 404, path
    admin_writes: list[tuple[str, str, object]] = [
        ("PUT", "privacy/profile", PROFILE),
        ("POST", "privacy/reviews", {"reviewed_on": day(0)}),
    ]
    for method, path, body in admin_writes:
        assert call(client, method, org, auditor, path, body).status_code == 403, path
        assert call(client, method, org, ana, path, body).status_code == 403, path
        ok(call(client, method, org, me, path, body))
    for path in ("privacy/register", "privacy/rules", "privacy/requests", "privacy/register.csv",
                 f"privacy/activities/{made}", f"privacy/activities/{made}/impact",
                 f"privacy/requests/{asked}", f"incidents/{broken}/breach",
                 f"suppliers/{supplier}/processing"):  # fmt: skip
        assert call(client, "GET", org, auditor, path).status_code == 200, path
        assert call(client, "GET", org, stranger, path).status_code in (403, 404), path
    assert ok(call(client, "GET", other, stranger, "privacy/register"))["activities"] == []
    # An activity of another organization cannot be named in a request.
    theirs = {"reference": "x", "right": "access", "received_on": day(0), "activity_id": made}
    refused = call(client, "POST", other, stranger, "privacy/requests", theirs)
    assert code(refused) == (404, "compliance.activity_not_found")


def test_what_is_missing_and_processors_come_from_the_supplier_register(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    supplier = add_supplier(client, org, me)["id"]
    unknown = {**ACTIVITY, "supplier_ids": [str(uuid.uuid4())]}
    refused = call(client, "POST", org, me, "privacy/activities", unknown)
    assert code(refused) == (422, "compliance.activity_supplier_unknown")
    bare = {
        "special_data": True, "transfers": "Estados Unidos", "retention": "", "security": "",
        "supplier_ids": [supplier],
    }  # fmt: skip
    created = activity(client, org, me, **bare)
    assert created["missing"] == [
        "special_basis", "safeguard", "retention", "security", "processor_contract", "screening",
    ]  # fmt: skip
    # The contract that covers it is one of the supplier's documents.
    documents = post_supplier(client, org, me, f"{supplier}/documents", contract()).json()
    path = f"suppliers/{supplier}/processing"
    body = {
        "role": "processor",
        "document_id": documents["documents"][0]["id"],
        "terms": ["art28_3h", "art28_3a", "art28_3a"],
        "subcontracting": "general",
    }
    saved = ok(call(client, "PUT", org, me, path, body))
    assert saved["terms"] == ["art28_3a", "art28_3h"]
    ok(call(client, "PUT", org, me, path, {**body, "terms": saved["terms"]}))
    assert events(superuser, org, "supplier.processing_saved") == 1  # no change, nothing recorded
    wrong = {**body, "document_id": str(uuid.uuid4())}
    refused = call(client, "PUT", org, me, path, wrong)
    assert code(refused) == (404, "compliance.supplier_document_not_found")
    assert call(client, "PUT", org, me, path, {**body, "role": "joint"}).status_code == 422
    fixed = {**ACTIVITY, **bare, "special_basis": "art9_a", "safeguard": "art45",
             "retention": "Un año", "security": "Cifrado"}  # fmt: skip
    after = ok(call(client, "PUT", org, me, f"privacy/activities/{created['id']}", fixed))
    assert after["missing"] == ["screening"]
    register = ok(call(client, "GET", org, me, "privacy/register"))
    [state] = register["processors"]
    assert (state["role"], state["covered"], len(state["missing_terms"])) == ("processor", True, 6)
    # Withdrawing the contract uncovers it again.
    document = documents["documents"][0]["id"]
    assert post_supplier(client, org, me, f"{supplier}/documents/{document}/withdraw").is_success
    again = ok(call(client, "GET", org, me, f"privacy/activities/{created['id']}"))
    assert "processor_contract" in again["missing"]
    ended = {**fixed, "ended_on": day(0)}
    ok(call(client, "PUT", org, me, f"privacy/activities/{created['id']}", ended))
    gone = ok(call(client, "GET", org, me, f"privacy/activities/{created['id']}"))
    assert gone["missing"] == []
    # The printed record still names who processed the data for an activity that ended.
    assert gone["processor_names"] == ["Nube Ejemplo"]


def test_confirming_the_record_leaves_evidence_and_sets_the_next_date(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    ok(call(client, "PUT", org, me, "privacy/profile", PROFILE))
    ok(call(client, "PUT", org, me, "privacy/profile", PROFILE))
    assert events(superuser, org, "privacy.profile_saved") == 1
    body = {"reviewed_on": day(-1), "notes": "Revisado con {todos}"}
    refused = call(client, "POST", org, me, "privacy/reviews", body)
    assert code(refused) == (409, "compliance.privacy_register_empty")
    activity(client, org, me)
    assert [d["kind"] for d in dues(client, org, me)] == ["privacy_register_review"]
    future = {"reviewed_on": day(2)}
    assert call(client, "POST", org, me, "privacy/reviews", future).status_code == 422
    out = ok(call(client, "POST", org, me, "privacy/reviews", body))
    assert out["next_review_on"] == add_months(TODAY - timedelta(days=1), 6).isoformat()
    assert dues(client, org, me) == []
    [statement] = _statements(superuser, org, CONTROL)
    assert "Actividades vigentes: 1; con datos por completar: 1." in statement
    assert "Notas: Revisado con {todos}" in statement


@pytest.mark.parametrize(
    ("lang", "expected"),
    [("es", ("Actividad", "responsable", "RGPD")), ("en", ("Activity", "controller", "GDPR"))],
)
def test_the_csv_speaks_the_reader_s_language_and_disarms_formulas(
    client: TestClient, superuser: Engine, lang: str, expected: tuple[str, str, str]
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    supplier = add_supplier(client, org, me)["id"]
    activity(client, org, me, name="=1+1", supplier_ids=[supplier])
    response = call(client, "GET", org, me, f"privacy/register.csv?lang={lang}")
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.text.removeprefix("\ufeff"))))
    header, row = rows[5], rows[6]
    assert header[0] == expected[0] and len(header) == len(row)
    assert row[0] == "'=1+1" and expected[1] in row[1].lower()
    assert any(expected[2] in cell for cell in row) and "Nube Ejemplo" in row


# --- impact assessments (#609) -------------------------------------------------------------


def test_an_assessment_goes_from_the_check_to_a_decision_on_its_latest_text(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    me, ana = subs["owner"], subs["ana"]
    made = activity(client, org, ana)["id"]
    path = f"privacy/activities/{made}/impact"

    def state() -> dict[str, Any]:
        found: dict[str, Any] = ok(call(client, "GET", org, me, f"privacy/activities/{made}"))
        return dict(found["impact"], missing=found["missing"])

    assert state()["state"] == "not_screened"
    bad = {"criteria": ["free text"], "needed": True, "reasoning": "x"}
    assert call(client, "POST", org, ana, f"{path}/screenings", bad).status_code == 422
    check = {"criteria": ["aepd_4", "aepd_1", "aepd_1"], "needed": True, "reasoning": "Dos o más"}
    out = ok(call(client, "POST", org, ana, f"{path}/screenings", check))
    assert out["screenings"][0]["criteria"] == ["aepd_1", "aepd_4"]
    assert (state()["state"], state()["missing"]) == ("needed", ["impact_decision"])
    assert "impact_assessment" in {d["kind"] for d in dues(client, org, me)}
    first = ok(call(client, "POST", org, ana, f"{path}/assessments", ASSESSMENT))
    second = {**ASSESSMENT, "necessity": "Revisada"}
    latest = ok(call(client, "POST", org, ana, f"{path}/assessments", second))["assessments"][0]
    assert state()["state"] == "drafted"
    decision = {
        "assessment_id": first["assessments"][0]["id"], "outcome": "consult",
        "reasoning": "Queda un riesgo alto", "decided_on": day(0), "next_review_on": day(20),
    }  # fmt: skip
    stale = call(client, "POST", org, me, f"{path}/decisions", decision)
    assert code(stale) == (409, "compliance.impact_assessment_stale")
    decision["assessment_id"] = latest["id"]
    assert call(client, "POST", org, ana, f"{path}/decisions", decision).status_code == 403
    early = {**decision, "next_review_on": day(0)}
    assert call(client, "POST", org, me, f"{path}/decisions", early).status_code == 422
    ok(call(client, "POST", org, me, f"{path}/decisions", decision))
    now = state()
    assert (now["state"], now["changed_since"], now["missing"]) == ("consult", False, [])
    [statement] = _statements(superuser, org, CONTROL)
    assert "consultar antes a la autoridad de control" in statement
    assert "Riesgos evaluados: 2; con un riesgo alto tras las medidas: 1." in statement
    [review] = [d for d in dues(client, org, me) if d["kind"] == "impact_review"]
    assert (review["id"], review["due_on"], review["overdue"]) == (made, day(20), False)
    ok(call(client, "PUT", org, ana, f"privacy/activities/{made}", {**ACTIVITY, "data": "Más"}))
    assert state()["changed_since"] is True
    # Only an administrator's new decision lifts "consult" or "stop": a new check does not.
    no_need = {"criteria": [], "needed": False, "reasoning": "Ya no"}
    ok(call(client, "POST", org, ana, f"{path}/screenings", no_need))
    assert state()["state"] == "consult"
    ok(call(client, "POST", org, me, f"{path}/decisions", {**decision, "outcome": "proceed"}))
    assert state()["state"] == "not_needed"
    for action in ("impact.screened", "impact.decided"):
        assert events(superuser, org, action) == 2, action
    assert events(superuser, org, "impact.assessed") == 2


def test_a_processor_owes_no_assessment_even_if_one_was_started(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    made = activity(client, org, me)["id"]
    check = {"criteria": ["aepd_1", "aepd_4"], "needed": True, "reasoning": "Dos"}
    ok(call(client, "POST", org, me, f"privacy/activities/{made}/impact/screenings", check))
    ours = {**ACTIVITY, "role": "processor", "others": "Cliente Ejemplo S.L."}
    after = ok(call(client, "PUT", org, me, f"privacy/activities/{made}", ours))
    assert (after["impact"]["state"], after["missing"]) == ("with_controller", [])
    assert "impact_assessment" not in {d["kind"] for d in dues(client, org, me)}


# --- rights requests (#610) ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("received", "due"),
    [(date(2026, 1, 31), date(2026, 2, 28)), (date(2026, 3, 5), date(2026, 4, 5)),
     (date(2026, 8, 31), date(2026, 9, 30))],
)  # fmt: skip
def test_the_deadline_is_one_month_from_receipt(
    client: TestClient, superuser: Engine, received: date, due: date
) -> None:
    org, subs = org_with(client, superuser)
    out = request(client, org, subs["owner"], received_on=received.isoformat())
    assert out["due_on"] == due.isoformat()
    assert out["extendable_until"] == due.isoformat()


def test_a_request_is_extended_once_and_answered_once(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    ana = subs["ana"]
    received = TODAY - timedelta(days=10)
    made = request(client, org, ana, received_on=received.isoformat(), right="erasure")["id"]
    for bad in (
        {"kind": "note"},
        {"kind": "answered", "note": "x"},
        {"kind": "extended", "note": " "},
        {"kind": "answered", "outcome": "refused"},
        {"kind": "note", "note": "x", "outcome": "granted"},
        {"kind": "note", "note": "x", "happened_on": day(2)},
    ):
        assert entry(client, org, ana, made, **bad).status_code == 422, bad
    early = entry(client, org, ana, made, kind="note", note="x", happened_on=day(-11))
    assert code(early) == (422, "compliance.privacy_entry_before_request")
    due = add_months(received, 1).isoformat()
    waiting = ok(entry(client, org, ana, made, kind="identity_asked", happened_on=day(-5)))
    assert (waiting["waiting_identity"], waiting["due_on"]) == (True, due)  # never moves alone
    known = ok(entry(client, org, ana, made, kind="identity_confirmed", happened_on=day(-4)))
    assert known["waiting_identity"] is False
    longer = ok(entry(client, org, ana, made, kind="extended", note="Muchos sistemas"))
    assert longer["due_on"] == add_months(received, 3).isoformat()
    assert longer["extendable_until"] is None
    twice = entry(client, org, ana, made, kind="extended", note="Otra vez")
    assert code(twice) == (409, "compliance.privacy_request_extended")
    done = ok(entry(client, org, ana, made, kind="answered", outcome="granted"))
    assert (done["answered_on"], done["late"], done["outcome"]) == (day(0), False, "granted")
    after = entry(client, org, ana, made, kind="note", note="x")
    assert code(after) == (409, "compliance.privacy_request_answered")
    [statement] = _statements(superuser, org, CONTROL)
    assert "«SOL-1»" in statement and "dentro de plazo" in statement
    assert not any("sistemas" in d or "SOL-1" in d for d in audit_details(superuser, org))


def test_a_late_extension_is_refused_and_a_late_answer_says_so(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    made = request(client, org, me, received_on=day(-60))["id"]
    late = entry(client, org, me, made, kind="extended", note="Tarde")
    assert code(late) == (422, "compliance.privacy_extension_late")
    [due] = dues(client, org, me)
    assert (due["kind"], due["title"], due["overdue"]) == ("privacy_request", "SOL-1", True)
    done = ok(entry(client, org, me, made, kind="answered", outcome="no_data", note="Sin datos"))
    assert done["late"] is True
    [statement] = _statements(superuser, org, CONTROL)
    assert "fuera de plazo" in statement
    assert dues(client, org, me) == []


def test_two_answers_at_once_leave_one(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    made = request(client, org, me)["id"]
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(
            r.status_code
            for r in pool.map(
                lambda _: entry(client, org, me, made, kind="answered", outcome="granted"), range(2)
            )
        )
    assert codes == [201, 409]
    assert len(_statements(superuser, org, CONTROL)) == 1


# --- breaches (#611) -----------------------------------------------------------------------


def test_a_breach_record_starts_and_stops_the_clocks(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    made = incident(client, org, me)["id"]
    path = f"incidents/{made}/breach"

    def clocks() -> list[str]:
        found = ok(call(client, "GET", org, me, f"incidents/{made}"))
        return [c["ref"].split(":")[1] for c in found["clocks"] if c["ref"].startswith(clock_pack)]

    assert (clocks(), ok(call(client, "GET", org, me, path))["versions"]) == ([], [])
    saved = ok(call(client, "PUT", org, me, path, BREACH))
    assert saved["versions"][0]["nature"] == ["confidentiality", "availability"]
    assert clocks() == ["breach"]  # the incident was not flagged when it was opened
    unlikely = {**BREACH, "risk": "unlikely", "risk_reasoning": "Datos cifrados"}
    ok(call(client, "PUT", org, me, path, unlikely))
    ok(call(client, "PUT", org, me, path, unlikely))
    assert clocks() == []
    ok(call(client, "PUT", org, me, path, {**BREACH, "role": "processor"}))
    assert clocks() == []
    ok(call(client, "PUT", org, me, path, {**unlikely, "risk": "high"}))
    assert clocks() == ["breach"]
    met = {"kind": "clock", "clock": f"{clock_pack}:breach"}
    ok(call(client, "POST", org, me, f"incidents/{made}/updates", met))
    last = {**unlikely, "people_told_on": None, "not_told_reason": "art34_3a"}
    ok(call(client, "PUT", org, me, path, last))
    assert clocks() == ["breach"]  # a notice already sent keeps its clock
    assert events(superuser, org, "incident.breach_saved") == 5
    ok(call(client, "POST", org, me, f"incidents/{made}/updates", {"kind": "closed"}))
    refused = call(client, "PUT", org, me, path, BREACH)
    assert code(refused) == (409, "compliance.incident_closed")
    [statement] = _statements(superuser, org, "ctl.incident_response")
    assert "Brecha de datos personales. Papel de la organización: responsable" in statement
    assert "Riesgo para las personas: improbable." in statement


def test_a_breach_known_later_counts_from_when_it_was_known(
    client: TestClient, superuser: Engine, clock_pack: str
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    start = datetime.now(UTC) - timedelta(days=5)
    made = incident(client, org, me, aware_at=start.isoformat())["id"]
    path = f"incidents/{made}/breach"

    def breach_clock() -> dict[str, Any]:
        found = ok(call(client, "GET", org, me, f"incidents/{made}"))
        return next(c for c in found["clocks"] if c["ref"] == f"{clock_pack}:breach")

    ok(call(client, "PUT", org, me, path, BREACH))
    assert breach_clock()["state"] == "overdue"  # no other date: the incident's own
    known = (start + timedelta(days=4)).isoformat()
    saved = ok(call(client, "PUT", org, me, path, {**BREACH, "aware_at": known}))
    assert datetime.fromisoformat(saved["versions"][0]["aware_at"]) == datetime.fromisoformat(known)
    clock = breach_clock()
    assert clock["state"] == "running"
    assert datetime.fromisoformat(clock["due_at"]) == start + timedelta(days=7)
    early = {**BREACH, "aware_at": (start - timedelta(hours=1)).isoformat()}
    assert code(call(client, "PUT", org, me, path, early)) == (
        422,
        "compliance.breach_before_aware",
    )


def test_the_closing_evidence_names_why_people_were_not_told(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    made = incident(client, org, me)["id"]
    body = {**BREACH, "risk": "high", "risk_reasoning": "x", "people_told_on": None,
            "not_told_reason": "art34_3a"}  # fmt: skip
    ok(call(client, "PUT", org, me, f"incidents/{made}/breach", body))
    ok(call(client, "POST", org, me, f"incidents/{made}/updates", {"kind": "closed"}))
    [statement] = _statements(superuser, org, "ctl.incident_response")
    assert "No se avisó a las personas: " in statement
    assert "art. 34.3.a" in statement


@pytest.mark.parametrize(
    "over",
    [
        {"nature": []},
        {"facts": " "},
        {"risk": "high"},
        {"controller_told_on": day(0)},
        {"role": "processor", "people_told_on": day(0)},
        {"people_told_on": day(0), "not_told_reason": "art34_3a"},
        {"not_told_reason": "other"},
        {"people_count": -1},
    ],
)
def test_an_incoherent_breach_is_refused(
    client: TestClient, superuser: Engine, over: dict[str, object]
) -> None:
    org, subs = org_with(client, superuser)
    made = incident(client, org, subs["owner"])["id"]
    body = {**BREACH, **over}
    refused = call(client, "PUT", org, subs["owner"], f"incidents/{made}/breach", body)
    assert refused.status_code == 422


# --- one source for what falls due ---------------------------------------------------------


def test_dues_digest_report_and_dossier_read_the_same_source(
    client: TestClient,
    superuser: Engine,
    db_commit: sessionmaker[Session],
    mapped: tuple[str, str],
) -> None:
    framework, _ = mapped
    org, subs = org_with(client, superuser)
    me = subs["owner"]
    made = activity(client, org, me)["id"]
    activity(client, org, me, name="Antigua", ended_on=day(-1))
    need = {"criteria": [], "needed": True, "reasoning": "Prudencia"}
    ok(call(client, "POST", org, me, f"privacy/activities/{made}/impact/screenings", need))
    broken = incident(client, org, me, personal_data=True)["id"]
    open_one = request(client, org, me, received_on=day(-40), reference="Abierta")
    answered = request(client, org, me, reference="Respondida")["id"]
    ok(entry(client, org, me, answered, kind="answered", outcome="granted"))
    kinds = {i["kind"]: i for i in dues(client, org, me) if i["kind"] != "incident_clock"}
    assert set(kinds) == {
        "privacy_request", "privacy_register_review", "impact_assessment", "incident_breach",
    }  # fmt: skip
    assert kinds["incident_breach"]["id"] == broken
    dossier = ok(
        call(client, "GET", org, me, base(org, framework).split(f"{org}/")[1] + "/dossier")
    )
    summary = dossier["summary"]["routines"]
    assert (
        summary["privacy_requests_overdue"],
        summary["privacy_register_due"],
        summary["impact_assessments_undecided"],
        summary["breaches_undocumented"],
    ) == (1, 1, 1, 1)
    names = [a["name"] for a in dossier["routines"]["processing_activities"]]
    assert names == [ACTIVITY["name"]]
    assert [r["reference"] for r in dossier["routines"]["privacy_requests"]] == ["Respondida"]
    ok(call(client, "PUT", org, me, f"incidents/{broken}/breach", BREACH))
    ok(call(client, "POST", org, me, "privacy/reviews", {"reviewed_on": day(0)}))
    left = {i["kind"] for i in dues(client, org, me)}
    assert not left & {"incident_breach", "privacy_register_review"}
    report = ok(call(client, "GET", org, me, "report"))
    done = report["done"]
    assert (
        done["privacy_requests_received"],
        done["privacy_requests_answered"],
        done["processing_registers_confirmed"],
    ) == (2, 1, 1)
    when = date.fromisoformat(open_one["due_on"])
    review = add_months(TODAY, 12)
    with in_org(db_commit, org) as session:
        digest = due_items(session, uuid.UUID(org), frozenset({when, review}))
    assert {(i.kind, i.title_es, i.path) for i in digest} == {
        ("privacy_request", "Abierta", f"/app/privacy-request?org={org}&id={open_one['id']}"),
        ("privacy_register_review", "", f"/app/privacy?org={org}"),
    }


def test_the_app_role_cannot_rewrite_history(superuser: Engine) -> None:
    tables = (
        "privacy_profiles", "processing_activities", "processing_activity_versions",
        "privacy_reviews", "impact_screenings", "impact_assessments", "impact_decisions",
        "privacy_requests", "privacy_request_updates", "incident_breaches", "supplier_processing",
    )  # fmt: skip
    with superuser.connect() as conn:
        for table in tables:
            allowed = conn.scalar(
                text("SELECT has_table_privilege('atesta_app', :t, 'UPDATE, DELETE')"), {"t": table}
            )
            assert allowed is False, table


def test_the_registers_leave_with_the_organization(
    client: TestClient, superuser: Engine, operator: Connection
) -> None:
    from atesta_api.modules.identity.erasure import erase_organization

    org, subs = org_with(client, superuser)
    me = subs["owner"]
    supplier = add_supplier(client, org, me)["id"]
    made = activity(client, org, me, supplier_ids=[supplier])["id"]
    need = {"criteria": ["aepd_1"], "needed": True, "reasoning": "Prudencia"}
    ok(call(client, "POST", org, me, f"privacy/activities/{made}/impact/screenings", need))
    ok(call(client, "POST", org, me, f"privacy/activities/{made}/impact/assessments", ASSESSMENT))
    request(client, org, me)
    broken = incident(client, org, me, personal_data=True)["id"]
    ok(call(client, "PUT", org, me, f"incidents/{broken}/breach", BREACH))

    tables = ok(call(client, "GET", org, me, "export"))["tables"]
    assert tables["processing_activity_versions"][0]["supplier_ids"] == [supplier]
    assert tables["impact_screenings"][0]["criteria"] == ["aepd_1"]

    _request_closure(superuser, org, days_ago=31)
    erased = erase_organization(operator, uuid.UUID(org), note="contract ended", execute=True)
    assert erased["processing_activity_versions"] == erased["impact_assessments"] == 1
