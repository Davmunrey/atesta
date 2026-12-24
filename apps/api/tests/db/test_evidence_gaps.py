"""Implemented measures with no evidence recorded (home-roles spec), on Postgres."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import auth
from .test_members import org_with
from .test_overview import overview_catalog as overview_catalog
from .test_requirement_register import assessment, base
from .test_requirement_register import pack as pack

CONTROL = "ctl.synthetic_evidence_gap"
STATEMENT = {
    "submission_id": "00000000-0000-4000-8000-000000000620",
    "title": "Acta",
    "statement": "Copia de la revisión.",
    "reference_url": None,
}


@pytest.fixture
def mapped(superuser: Engine, pack: str) -> Iterator[str]:
    """`pack` with one control behind two of its three measures."""
    with superuser.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO controls (key, title_es, title_en, description_es, description_en)"
                " VALUES (:c, 'x', 'x', 'x', 'x') ON CONFLICT DO NOTHING"
            ),
            {"c": CONTROL},
        )
        for code in ("m.cat", "m.dim"):
            conn.execute(
                text(
                    "INSERT INTO mappings"
                    " (framework_key, requirement_code, control_key, rationale, source)"
                    " VALUES (:k, :r, :c, 'x', 'synthetic')"
                ),
                {"k": pack, "r": code, "c": CONTROL},
            )
    yield pack
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM mappings WHERE framework_key = :k"), {"k": pack})


def _seen(client: TestClient, org: str, sub: str, key: str) -> tuple[int, dict[str, bool]]:
    """The home's count and the register's marks, which must tell the same story."""
    ready = client.get(f"/api/v1/orgs/{org}/readiness", headers=auth(sub)).json()
    items: list[dict[str, Any]] = client.get(
        base(org, key) + "/register", headers=auth(sub)
    ).json()["items"]
    count = next(r for r in ready if r["key"] == key)["unevidenced"]
    return count, {i["code"]: i["has_evidence"] for i in items}


def test_an_implemented_measure_without_evidence_counts_until_it_has_some(
    client: TestClient, superuser: Engine, mapped: str
) -> None:
    org, subs = org_with(client, superuser)
    other, other_subs = org_with(client, superuser)
    for o, s in ((org, subs), (other, other_subs)):
        for code, body in (
            ("m.cat", assessment()),
            ("m.dim", assessment(implementation="partially_implemented")),
            ("m.none", assessment()),
        ):
            done = client.post(
                base(o, mapped) + f"/register/{code}", json=body, headers=auth(s["owner"])
            )
            assert done.status_code == 201, done.text
    none = {"m.cat": False, "m.dim": False, "m.none": False}
    assert _seen(client, org, subs["owner"], mapped) == (2, none)  # partial is not counted

    created = client.post(
        f"/api/v1/orgs/{org}/controls/{CONTROL}/evidence",
        json=STATEMENT,
        headers=auth(subs["owner"]),
    )
    assert created.status_code == 201, created.text
    # One piece of evidence serves every measure mapped to its control (ADR-011).
    with_control = {"m.cat": True, "m.dim": True, "m.none": False}
    assert _seen(client, org, subs["owner"], mapped) == (1, with_control)

    cited = assessment(evidence_statement_ids=[created.json()["id"]])
    client.post(base(org, mapped) + "/register/m.none", json=cited, headers=auth(subs["owner"]))
    assert _seen(client, org, subs["owner"], mapped) == (0, dict.fromkeys(none, True))
    assert _seen(client, other, other_subs["owner"], mapped) == (2, none)  # never another's
