"""The guided start (guided-start spec, #631), on real PostgreSQL."""

from typing import Any

import pytest
from atesta_api.modules.compliance import start
from atesta_api.modules.compliance.start_content import StartContent
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import org_with
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import pack as pack
from .test_routines_b import _incident


def _option(key: str) -> dict[str, str]:
    return {"id": key, "label_es": key, "label_en": key}


def _content(framework: str, option: str = "yes") -> StartContent:
    text_ = {"title_es": "t", "title_en": "t", "help_es": "h", "help_en": "h"}
    options = [_option("yes"), _option("no")]
    return StartContent.model_validate(
        {
            "reviewed_by": None,
            "reviewed_on": None,
            "questions": [
                {"id": "one", **text_, "several": False, "options": options},
                {"id": "many", **text_, "several": True, "options": options},
            ],
            "rules": [
                {
                    "question": question,
                    "option": option,
                    "framework": framework,
                    "reason_es": "r",
                    "reason_en": "r",
                    "source": "https://example.test/law",
                    "locator_es": "art. 1",
                    "locator_en": "Article 1",
                }
                for question in ("one", "many")
            ],
        }
    )


@pytest.fixture(autouse=True)
def content(monkeypatch: pytest.MonkeyPatch, pack: str) -> None:
    monkeypatch.setattr(start, "start_content", lambda: _content(pack))


def answer(client: TestClient, org: str, sub: str, question: str, *options: str) -> Any:
    body = {"question": question, "options": list(options)}
    return client.post(f"/api/v1/orgs/{org}/start/answers", json=body, headers=auth(sub))


def test_answers_are_kept_and_propose_with_their_reasons(
    client: TestClient, superuser: Engine, pack: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, subs = org_with(client, superuser, ana="member")
    owner = subs["owner"]
    url = f"/api/v1/orgs/{org}/start"
    fresh = client.get(url, headers=auth(subs["ana"])).json()
    assert (fresh["pending"], fresh["reviewed"], fresh["proposals"]) == (True, False, [])
    assert [q["answer"] for q in fresh["questions"]] == [[], []]

    assert answer(client, org, subs["ana"], "one", "yes").status_code == 403
    assert answer(client, org, owner, "one", "yes").status_code == 201
    after = answer(client, org, owner, "many", "yes", "no").json()
    [proposal] = after["proposals"]
    assert (proposal["framework_key"], proposal["measures"]) == (pack, 3)
    assert [r["question"] for r in proposal["reasons"]] == ["one", "many"]
    assert after["pending"] is True  # answering alone is not a choice

    answer(client, org, owner, "one", "unknown")
    last = answer(client, org, owner, "many").json()  # taken back
    assert (last["proposals"], last["to_find_out"]) == ([], ["one"])

    # A rule or an option that changes later reaches the answers already given.
    answer(client, org, owner, "many", "no")
    monkeypatch.setattr(start, "start_content", lambda: _content(pack, "no"))
    assert len(client.get(url, headers=auth(owner)).json()["proposals"]) == 1

    with superuser.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT target_id, metadata::text FROM audit_events WHERE organization_id = :o"
                " AND action = 'start.answered' ORDER BY occurred_at"
            ),
            {"o": org},
        ).all()
    assert [r[0] for r in rows] == ["one", "many", "one", "many", "many"]
    assert all("yes" not in (r[1] or "") for r in rows)  # which question, never what they said


@pytest.mark.parametrize(
    ("question", "options", "status"),
    [
        ("nope", ["yes"], 404),
        ("one", ["nope"], 422),
        ("one", ["yes", "no"], 422),
        ("many", ["yes", "unknown"], 422),
        ("many", ["yes"] * 21, 422),
    ],
)
def test_an_answer_that_is_not_offered_is_refused(
    client: TestClient, superuser: Engine, question: str, options: list[str], status: int
) -> None:
    org, subs = org_with(client, superuser)
    assert answer(client, org, subs["owner"], question, *options).status_code == status


# A second framework, to leave out.
LEFT = (
    "INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes,"
    " status, catalog_version) VALUES ('fw_left', 'L', '1', 'EU', 's', 't', 'released',"
    " 'r1') ON CONFLICT DO NOTHING; INSERT INTO requirements (framework_key, code,"
    " title_es, source) VALUES ('fw_left', 'L-1', 't', 's') ON CONFLICT DO NOTHING"
)


def test_choosing_follows_exactly_those_and_dates_one(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    with superuser.begin() as conn:
        conn.exec_driver_sql(LEFT)
    org, subs = org_with(client, superuser, ana="member")
    owner, url = auth(subs["owner"]), f"/api/v1/orgs/{org}/start/frameworks"
    body = {"followed": [pack], "audit_on": "2027-06-01", "audit_framework": pack}
    assert client.post(url, json=body, headers=auth(subs["ana"])).status_code == 403
    chosen = client.post(url, json=body, headers=owner)
    assert (chosen.status_code, chosen.json()["pending"]) == (201, False)
    assert chosen.json()["following"] == [pack]
    readiness = client.get(f"/api/v1/orgs/{org}/readiness", headers=owner).json()
    assert {e["key"]: e["audit_on"] for e in readiness if e["followed"]} == {pack: "2027-06-01"}
    assert len(readiness) > 1

    def events() -> int:
        with superuser.connect() as conn:
            query = "SELECT count(*) FROM audit_events WHERE organization_id = :o AND action = :a"
            return int(conn.scalar(text(query), {"o": org, "a": "framework.goal_set"}) or 0)

    before = events()
    client.post(url, json={"followed": [pack]}, headers=owner)  # the same: the date stays
    assert events() == before
    for wrong, status in (
        ({"followed": []}, 422),
        ({"followed": ["nope"]}, 404),
        ({"followed": [pack], "audit_on": "2027-06-01"}, 422),
        ({"followed": [pack], "audit_on": "2027-06-01", "audit_framework": "nope"}, 422),
    ):
        assert client.post(url, json=wrong, headers=owner).status_code == status
    assert events() == before


def _jobs(superuser: Engine, org: str) -> int:
    query = (
        "SELECT count(*) FROM procrastinate_jobs WHERE task_name = 'atesta:notify_clock'"
        " AND args->>'organization_id' = :o"
    )
    with superuser.connect() as conn:
        return int(conn.scalar(text(query), {"o": org}) or 0)


def test_a_pack_that_arrives_after_the_choice_waits_to_be_chosen(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    """#840: whoever chose keeps its choice; whoever never chose keeps the default."""
    chosen, chosen_subs = org_with(client, superuser)
    unticked, unticked_subs = org_with(client, superuser)
    dated, dated_subs = org_with(client, superuser)
    untouched, untouched_subs = org_with(client, superuser)
    orgs = {
        chosen: auth(chosen_subs["owner"]),
        unticked: auth(unticked_subs["owner"]),
        dated: auth(dated_subs["owner"]),
        untouched: auth(untouched_subs["owner"]),
    }

    def goal(org: str, key: str, **body: Any) -> None:
        url = f"/api/v1/orgs/{org}/frameworks/{key}/goal"
        assert client.post(url, json=body, headers=orgs[org]).status_code == 201

    def followed(org: str) -> set[str]:
        found = client.get(f"/api/v1/orgs/{org}/readiness", headers=orgs[org]).json()
        return {e["key"] for e in found if e["followed"]}

    with superuser.begin() as conn:
        conn.exec_driver_sql(LEFT)
    # A date is not a choice.
    goal(chosen, pack, followed=True, audit_on="2027-06-01")
    body = {"followed": sorted(followed(chosen))}
    url = f"/api/v1/orgs/{chosen}/start/frameworks"
    assert client.post(url, json=body, headers=orgs[chosen]).status_code == 201
    goal(chosen, pack, followed=True, audit_on="2027-07-01")
    goal(dated, pack, followed=True, audit_on="2027-06-01")
    goal(unticked, pack, followed=False)
    before = {org: followed(org) for org in orgs}

    with superuser.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes,"
            " status, catalog_version) VALUES ('fw_later', 'N', '1', 'EU', 's', 't', 'released',"
            " 'r1'); INSERT INTO requirements (framework_key, code, title_es, source)"
            " VALUES ('fw_later', 'N-1', 't', 's')"
        )
    try:
        assert followed(chosen) == before[chosen]
        assert followed(unticked) == before[unticked]  # the others it had stay followed
        assert followed(dated) == before[dated] | {"fw_later"}
        assert followed(untouched) == before[untouched] | {"fw_later"}
        start = client.get(f"/api/v1/orgs/{chosen}/start", headers=orgs[chosen]).json()
        assert set(start["following"]) == before[chosen]

        # Choosing about another framework says nothing about the one that arrived.
        goal(unticked, "fw_left", followed=False)
        assert followed(unticked) == before[unticked] - {"fw_left"}
        goal(chosen, "fw_later", followed=False, audit_on="2027-08-01")  # still not a choice
        assert followed(chosen) == before[chosen]
        goal(chosen, "fw_later", followed=True)
        assert followed(chosen) == before[chosen] | {"fw_later"}

        # Choosing it with others in one step tells what fell due in the open incidents.
        _incident(client, unticked, unticked_subs["owner"], 30, significant=True)
        jobs = _jobs(superuser, unticked)
        url = f"/api/v1/orgs/{unticked}/start/frameworks"
        only = {"followed": ["fw_later"]}
        assert client.post(url, json=only, headers=orgs[unticked]).status_code == 201
        assert followed(unticked) == {"fw_later"}
        assert _jobs(superuser, unticked) == jobs + 1
    finally:
        with superuser.begin() as conn:
            conn.exec_driver_sql(
                "DELETE FROM requirements WHERE framework_key = 'fw_later';"
                " DELETE FROM frameworks WHERE key = 'fw_later'"
            )


def test_an_organization_with_records_is_not_new(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    policy = {"title": "Seguridad", "location_url": "https://example.test/p", "review_months": 12}
    assert client.get(f"/api/v1/orgs/{org}/start", headers=owner).json()["pending"] is True
    made = client.post(f"/api/v1/orgs/{org}/policies", json=policy, headers=owner)
    assert made.status_code == 201
    assert client.get(f"/api/v1/orgs/{org}/start", headers=owner).json()["pending"] is False


def test_another_organization_reads_nothing(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    other, others = org_with(client, superuser)
    answer(client, org, subs["owner"], "one", "yes")
    mine = client.get(f"/api/v1/orgs/{other}/start", headers=auth(others["owner"])).json()
    assert [q["answer"] for q in mine["questions"]] == [[], []]
    url = f"/api/v1/orgs/{org}/start"
    assert client.get(url, headers=auth(others["owner"])).status_code in (403, 404)
