"""Related references next to the register (framework-crosswalk spec), on real Postgres with RLS."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from atesta_api.modules.billing import api as billing
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_billing import _plan
from .test_members import org_with
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import assessment, base
from .test_requirement_register import pack as pack


@pytest.fixture
def related(
    superuser: Engine, overview_catalog: dict[str, str], pack: str
) -> Iterator[tuple[str, str]]:
    """`pack` relates its measure m.cat to R.1 and R.2 of a second framework."""
    other = overview_catalog["unassessed"]
    crosswalk = {
        "framework": other,
        "guide": "Synthetic guide",
        "edition": "2099-01",
        "source": "https://example.test/guide",
        "source_sha256": "b" * 64,
        "limits_es": "Límites.",
        "limits_en": "Limits.",
        "reviewed_by": None,
        "rows": [
            {
                "requirement": "m.cat",
                "level": "partial",
                "main": ["R.1"],
                "supporting": ["R.2"],
                "refs": [{"section": "6", "page": 30}],
            }
        ],
    }
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE frameworks SET attributes = CAST(:a AS jsonb) WHERE key = :k"),
            {"a": json.dumps({"crosswalks": [crosswalk]}), "k": pack},
        )
        for code in ("R.1", "R.2"):
            conn.execute(
                text(
                    "INSERT INTO requirements (framework_key, code, title_es, title_en, source,"
                    " attributes) VALUES (:k, :c, 'Referencia', 'Reference', 'synthetic', '{}')"
                ),
                {"k": other, "c": code},
            )
    yield pack, other
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM requirements WHERE framework_key = :k"), {"k": other})


def _read(client: TestClient, org: str, pack: str, sub: str) -> dict[str, Any]:
    response = client.get(base(org, pack) + "/crosswalks", headers=auth(sub))
    assert response.status_code == 200, response.text
    (crosswalk,) = response.json()
    return crosswalk  # type: ignore[no-any-return]


def test_references_carry_only_this_organizations_record(
    client: TestClient, superuser: Engine, related: tuple[str, str]
) -> None:
    pack, other = related
    org, subs = org_with(client, superuser, ana="member")
    stranger, stranger_subs = org_with(client, superuser)
    recorded = client.post(
        base(org, other) + "/register/R.1", json=assessment(), headers=auth(subs["owner"])
    )
    assert recorded.status_code == 201, recorded.text
    found = _read(client, org, pack, subs["ana"])
    assert found["framework_key"] == other and found["readable"] is True
    (item,) = found["items"]
    assert (item["code"], item["level"]) == ("m.cat", "partial")
    assert item["refs"] == [
        {"guide": "Synthetic guide", "edition": "2099-01", "section": "6", "page": 30}
    ]
    assert [(r["code"], r["main"], r["title_en"], r["state"]) for r in item["related"]] == [
        ("R.1", True, "Reference", "implemented"),
        ("R.2", False, "Reference", None),
    ]
    theirs = _read(client, stranger, pack, stranger_subs["owner"])
    assert [r["state"] for r in theirs["items"][0]["related"]] == [None, None]
    outside = client.get(base(org, pack) + "/crosswalks", headers=auth(stranger_subs["owner"]))
    assert outside.status_code == 404
    # Context only: the measure itself stays without an assessment (ADR-005).
    register = client.get(base(org, pack) + "/register", headers=auth(subs["owner"])).json()
    assert all(i["assessment"] is None for i in register["items"])


def test_a_framework_outside_the_plan_shows_identifiers_only(
    client: TestClient,
    superuser: Engine,
    related: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pack, other = related
    org, subs = org_with(client, superuser)
    client.post(base(org, other) + "/register/R.1", json=assessment(), headers=auth(subs["owner"]))
    _plan(superuser, org, "under_20")
    raw = {"plans": {"under_20": {pack: "all"}, "from_20_to_49": {pack: "all"}, "from_50": "all"}}
    parsed = billing.parse_grants(raw, frozenset({pack, other}))
    monkeypatch.setattr(billing, "_grants", lambda: parsed)
    found = _read(client, org, pack, subs["owner"])
    assert found["readable"] is False
    assert found["items"][0]["related"][0] == {
        "code": "R.1",
        "main": True,
        "title_es": None,
        "title_en": None,
        "state": None,
    }


def test_a_framework_without_crosswalks_answers_an_empty_list(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    org, subs = org_with(client, superuser)
    response = client.get(base(org, pack) + "/crosswalks", headers=auth(subs["owner"]))
    assert (response.status_code, response.json()) == (200, [])
