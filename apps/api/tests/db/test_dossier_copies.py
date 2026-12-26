"""Verifiable copies of a dossier (verifiable-dossier spec, #726), on real PostgreSQL with RLS."""

import hashlib
import json
from collections.abc import Iterator
from typing import Any

import pytest
from atesta_api.modules.compliance.copy_keys import CopyKeys, SigningKey, configure_copies
from atesta_api.platform.clock import local_today
from copy_support import SECRET, unb64, verify
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from .conftest import auth
from .test_dossier import _statement
from .test_dossier import mapped as mapped
from .test_members import events, org_with
from .test_overview import overview_catalog as overview_catalog
from .test_rbac import _add, _future
from .test_requirement_register import assessment, base
from .test_requirement_register import pack as pack


@pytest.fixture
def signing() -> Iterator[None]:
    configure_copies(CopyKeys(SigningKey(SECRET)))
    yield
    configure_copies(CopyKeys())


def _issue(
    client: TestClient, org: str, framework: str, sub: str, contents: str = "complete"
) -> Any:
    url = base(org, framework) + "/dossier/copies"
    return client.post(url, json={"contents": contents}, headers=auth(sub))


def _opened(copy: dict[str, Any]) -> dict[str, Any]:
    payload = unb64(copy["file"]["payload"])
    assert hashlib.sha256(payload).hexdigest() == copy["sha256"]
    opened: dict[str, Any] = json.loads(payload)
    return opened


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    return {k for v in value for k in _keys(v)} if isinstance(value, list) else set()


@pytest.mark.usefixtures("signing")
def test_a_copy_verifies_with_the_published_key_and_is_listed(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    client.post(
        base(org, framework) + "/register/m.cat", json=assessment(), headers=auth(subs["owner"])
    )
    _statement(client, org, control, subs["owner"], "Security policy")
    issued = _issue(client, org, framework, subs["owner"])
    assert issued.status_code == 201, issued.text
    copy = issued.json()
    (key,) = client.get("/api/v1/dossier-copy-keys").json()["keys"]  # no session
    assert "d" not in key
    header = json.loads(unb64(copy["file"]["protected"]))
    assert header["kid"] == key["kid"]
    verify(key, copy["file"]["protected"], copy["file"]["payload"], copy["file"]["signature"])

    opened = _opened(copy)
    assert (opened["format"], opened["contents"], opened["prepared_by"]) == (1, "complete", None)
    me = client.get("/api/v1/me", headers=auth(subs["owner"])).json()
    assert opened["organization"] == next(
        m["organization_name"] for m in me["memberships"] if m["organization_id"] == org
    )
    measure = next(r for r in opened["dossier"]["requirements"] if r["code"] == "m.cat")
    assert [e["title"] for e in measure["controls"][0]["evidence"]] == ["Security policy"]

    assert events(superuser, org, "framework.copy_issued") == 1
    assert events(superuser, org, "framework.dossier_viewed") == 0
    auditor = _add(superuser, client, org, "auditor", _future())
    listed = client.get(base(org, framework) + "/dossier/copies", headers=auth(auditor)).json()
    assert listed["available"] is True
    assert [(c["sha256"], c["contents"]) for c in listed["copies"]] == [
        (copy["sha256"], "complete")
    ]


@pytest.mark.usefixtures("signing")
def test_only_an_administrator_issues_and_nobody_outside_sees(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, _ = mapped
    org, subs = org_with(client, superuser)
    _, strangers = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    contributor = _add(superuser, client, org, "member", None)
    admin = _add(superuser, client, org, "admin", None)
    assert _issue(client, org, framework, contributor).status_code == 403
    assert _issue(client, org, framework, auditor).status_code == 403
    assert _issue(client, org, framework, strangers["owner"]).status_code == 404
    outside = client.get(base(org, framework) + "/dossier/copies", headers=auth(strangers["owner"]))
    assert outside.status_code == 404
    assert _issue(client, org, framework, admin).status_code == 201
    assert _issue(client, org, framework, subs["owner"], "everything").status_code == 422


def _pieces(copy: Any) -> list[Any]:
    controls = [c for r in copy["dossier"]["requirements"] for c in r["controls"]]
    return [e for c in controls for e in c["evidence"]]


@pytest.mark.usefixtures("signing")
def test_a_copy_leaves_out_what_the_page_does_not_show(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, control = mapped
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    today = local_today().isoformat()
    _statement(client, org, control, subs["owner"], "Security policy")
    policy = client.post(
        f"/api/v1/orgs/{org}/policies",
        json={"title": "Seguridad", "location_url": "https://hidden.test/p", "review_months": 12},
        headers=owner,
    )
    assert policy.status_code == 201, policy.text
    action = client.post(
        base(org, framework) + "/corrective-actions",
        json={"title": "Activar MFA", "detail": "HIDDEN detail", "due_on": today},
        headers=owner,
    )
    assert action.status_code == 201, action.text
    plan = client.post(
        base(org, framework) + f"/corrective-actions/{action.json()['id']}/plan",
        json={"due_on": today, "note": "HIDDEN note"},
        headers=owner,
    )
    assert plan.status_code in (200, 201), plan.text
    page = client.get(base(org, framework) + "/dossier", headers=owner).text
    assert "HIDDEN detail" in page and "hidden.test" in page  # the page's own answer has them
    copy = _opened(_issue(client, org, framework, subs["owner"]).json())
    text = json.dumps(copy)
    assert "Activar MFA" in text and "Seguridad" in text
    assert "HIDDEN" not in text and "hidden.test" not in text
    people = {
        k for k in _keys(copy) if k.endswith(("_by", "user_id", "email")) and k != "prepared_by"
    }
    # Names and roles, never ids (issue 812); `reviewed_by` is also the pack's own checklist's.
    assert people <= {"reviewed_by", "assessed_by", "recorded_by"}
    assert subs["owner"] not in text
    (piece,) = _pieces(copy)
    assert piece["recorded_by"] == {"name": None, "role": "owner"}  # no name given: never the email

    extract = _opened(_issue(client, org, framework, subs["owner"], "applicability").json())
    assert set(extract["dossier"]["summary"]) == {"counts"}
    assert not {"routines", "requirements"} & set(extract["dossier"])
    assert len(extract["dossier"]["applicability"]) == 3


def test_without_a_key_nothing_is_issued_and_the_page_can_say_so(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    framework, _ = mapped
    org, subs = org_with(client, superuser)
    refused = _issue(client, org, framework, subs["owner"])
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        503,
        "dossier.copies_unavailable",
    )
    listed = client.get(base(org, framework) + "/dossier/copies", headers=auth(subs["owner"]))
    assert listed.json() == {"available": False, "copies": []}
    assert client.get("/api/v1/dossier-copy-keys").json() == {"keys": []}
    assert events(superuser, org, "framework.copy_issued") == 0


@pytest.mark.usefixtures("signing")
def test_a_copy_carries_every_sample_and_its_conclusions_without_the_notes(
    client: TestClient, superuser: Engine, mapped: tuple[str, str]
) -> None:
    """The auditor's conclusions leave with the dossier (#825); what the two wrote does not."""
    framework, _ = mapped
    org, subs = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", _future())
    questions = f"/api/v1/orgs/{org}/audit-questions"

    def post(path: str, body: dict[str, Any]) -> Any:
        response = client.post(questions + path, json=body, headers=auth(auditor))
        assert response.status_code == 201, response.text
        return response.json()

    sample = post(
        "/samples",
        {
            "framework_key": framework,
            "title": "First sample",
            "reason": "PRIVATE-REASON",
            "body": "PRIVATE-REQUEST",
            "size": 1,
        },
    )
    question = f"/{sample['question_ids'][0]}"

    def sampled() -> Any:
        copy = _issue(client, org, framework, subs["owner"])
        assert copy.status_code == 201, copy.text
        opened = _opened(copy.json())
        assert "PRIVATE" not in json.dumps(opened)
        [found] = opened["dossier"]["samples"]
        assert (found["seed"], found["population"]) == (sample["seed"], sample["population"])
        return found["measures"][0]["state"]

    assert sampled() == "open"
    conclusion = {"conclusion": "insufficient", "note": "PRIVATE-NOTE"}
    post(question + "/accept", {"messages_read": 1, **conclusion})
    assert sampled() == "insufficient"
    post(question + "/messages", {"body": "PRIVATE-AGAIN"})
    assert sampled() == "open"
    extract = _opened(_issue(client, org, framework, subs["owner"], "applicability").json())
    assert "samples" not in extract["dossier"]
