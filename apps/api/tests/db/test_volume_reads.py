"""The queries of a read do not grow with the data (volume-performance spec, issue 598), on real
PostgreSQL. Counts, not timings: a timing depends on the machine."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text

from .conftest import auth, new_sub
from .test_members import org_with
from .test_overview import overview_catalog as overview_catalog
from .test_portfolio import PORTFOLIO, busy, new_org
from .test_requirement_register import pack as pack

NOW = "2026-11-20T10:00:00+01:00"


@contextmanager
def statements() -> Iterator[list[str]]:
    """Every statement the application sends while the block runs."""
    seen: list[str] = []

    def note(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        seen.append(statement)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", note)


def queries(client: TestClient, url: str, sub: str) -> list[str]:
    with statements() as seen:
        response = client.get(url, headers=auth(sub))
    assert response.status_code == 200, response.text
    return seen


def add_review(client: TestClient, org: str, sub: str, title: str) -> dict[str, Any]:
    body = {
        "title": title,
        "system": "Microsoft 365",
        "accounts": [{"account": f"{n}@example.com"} for n in ("ana", "luis", "eva")],
    }
    created = client.post(f"/api/v1/orgs/{org}/access-reviews", json=body, headers=auth(sub))
    assert created.status_code == 201, created.text
    review: dict[str, Any] = created.json()
    return review


def add_incident(client: TestClient, org: str, sub: str, title: str) -> str:
    body = {"title": title, "aware_at": NOW, "significant": True, "personal_data": True}
    created = client.post(f"/api/v1/orgs/{org}/incidents", json=body, headers=auth(sub))
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


def grow(client: TestClient, org: str, sub: str) -> None:
    for n in range(3):
        add_review(client, org, sub, f"Revisión {n}")
        add_incident(client, org, sub, f"Incidente {n}")


@pytest.fixture
def more_frameworks(superuser: Engine, pack: str) -> Iterator[list[str]]:
    """Keys for `add_frameworks`; whatever it adds is removed afterwards."""
    keys = [f"{pack}_x{n}" for n in range(2)]
    yield keys
    with superuser.begin() as conn:
        conn.execute(text("DELETE FROM requirements WHERE framework_key = ANY(:k)"), {"k": keys})
        conn.execute(text("DELETE FROM frameworks WHERE key = ANY(:k)"), {"k": keys})


def add_frameworks(superuser: Engine, like: str, keys: list[str]) -> None:
    with superuser.begin() as conn:
        for key in keys:
            conn.execute(
                text(
                    "INSERT INTO frameworks SELECT (jsonb_populate_record(f,"
                    " jsonb_build_object('key', CAST(:key AS text)))).* FROM frameworks f"
                    " WHERE f.key = :like"
                ),
                {"key": key, "like": like},
            )
            conn.execute(
                text(
                    "INSERT INTO requirements (framework_key, code, title_es, source, attributes)"
                    " VALUES (:key, 'x.1', 'Medida sintética', 'synthetic', '{}')"
                ),
                {"key": key},
            )


@pytest.mark.parametrize(
    "path", ["readiness", "routines/due", "incidents", "access-reviews", "report", "dossier"]
)
def test_the_queries_do_not_grow_with_the_data(
    client: TestClient,
    superuser: Engine,
    pack: str,
    more_frameworks: list[str],
    path: str,
) -> None:
    org, subs = org_with(client, superuser)
    owner = subs["owner"]
    busy(client, org, owner, pack)
    add_review(client, org, owner, "Primera")
    add_incident(client, org, owner, "Primero")
    url = f"/api/v1/orgs/{org}/" + (f"frameworks/{pack}/dossier" if path == "dossier" else path)
    few = queries(client, url, owner)
    grow(client, org, owner)
    add_frameworks(superuser, pack, more_frameworks)
    many = queries(client, url, owner)
    assert len(many) == len(few), "\n".join(sorted(many))


def test_the_portfolio_reads_the_catalog_once(
    client: TestClient, superuser: Engine, pack: str
) -> None:
    def catalog_reads(sub: str) -> int:
        seen = queries(client, PORTFOLIO, sub)
        return len([s for s in seen if "FROM frameworks" in s or "FROM requirements" in s])

    ana, luis = new_sub(), new_sub()
    new_org(client, ana, "Una")
    for name in ("Una", "Dos", "Tres"):
        new_org(client, luis, name)
    assert catalog_reads(luis) == catalog_reads(ana) > 0


def test_the_review_list_agrees_with_each_review(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    owner = auth(subs["owner"])
    url = f"/api/v1/orgs/{org}/access-reviews"
    first = add_review(client, org, subs["owner"], "Con decisiones")
    add_review(client, org, subs["owner"], "Sin decisiones")
    ana, eva, _ = (e["id"] for e in first["entries"])
    # Ana's account is decided twice: only the latest decision counts.
    for entry, decision in ((ana, "keep"), (ana, "revoke"), (eva, "keep")):
        body = {"entry_id": entry, "decision": decision, "note": "Decidido"}
        done = client.post(f"{url}/{first['id']}/decisions", json=body, headers=owner)
        assert done.status_code == 201, done.text
    listed = client.get(url, headers=owner).json()
    assert [r["title"] for r in listed] == ["Sin decisiones", "Con decisiones"]
    for summary in listed:
        alone = client.get(f"{url}/{summary['id']}", headers=owner).json()
        del alone["entries"]
        assert summary == alone
    counts = listed[1]
    assert (counts["total"], counts["keep"], counts["revoke"], counts["pending"]) == (3, 1, 1, 1)
