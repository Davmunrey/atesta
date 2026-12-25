"""A request takes one database connection at most, and none while it waits for the client
(volume-performance spec). On real PostgreSQL, with a pool of one connection."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from atesta_api.modules.evidence.store import LocalEvidenceStore
from atesta_api.modules.identity import closure
from atesta_api.platform import db
from atesta_api.platform.tables import TENANT
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.engine import URL
from sqlalchemy.pool import QueuePool

from .conftest import APP_PASSWORD, auth, new_sub
from .test_control_workspace import workspace as workspace
from .test_evidence_files import store as store
from .test_members import org_with
from .test_portfolio import new_org

WAIT = 2  # seconds, so that a failure is quick
BOUNDARY = "atesta-test"


@pytest.fixture
def pool(client: TestClient, database: URL) -> Iterator[QueuePool]:
    """The API of `client` on a pool of one connection."""
    engine = db.make_engine(
        database.set(username="atesta_app", password=APP_PASSWORD),
        sslmode="disable",
        pool_size=1,
        max_overflow=0,
    )
    assert isinstance(engine.pool, QueuePool)
    engine.pool._timeout = WAIT
    before = db._factory
    db.configure(engine)
    yield engine.pool
    db._factory = before
    engine.dispose()


def test_the_portfolio_takes_one_connection(client: TestClient, pool: QueuePool) -> None:
    sub = new_sub()
    for name in ("Una", "Dos"):
        new_org(client, sub, name)
    response = client.get("/api/v1/portfolio", headers=auth(sub))
    assert response.status_code == 200, response.text
    assert [row["summary"] is not None for row in response.json()["rows"]] == [True, True]


def test_the_open_invitations_take_one_connection(
    client: TestClient, superuser: Engine, pool: QueuePool
) -> None:
    org, subs = org_with(client, superuser)
    guest = new_sub()
    assert client.get("/api/v1/me", headers=auth(guest)).status_code == 200
    body = {"email": f"{guest}@example.com", "role": "member"}
    sent = client.post(f"/api/v1/orgs/{org}/invitations", json=body, headers=auth(subs["owner"]))
    assert sent.status_code == 201, sent.text
    offers = client.get("/api/v1/me/invitations", headers=auth(guest))
    assert offers.status_code == 200, offers.text
    assert len(offers.json()) == 1


def upload(pool: QueuePool, held: list[int], *fields: tuple[str, str]) -> Iterator[bytes]:
    """A multipart body, part by part, noting the connections in use while the next is awaited."""
    for head, value in fields:
        yield f"--{BOUNDARY}\r\nContent-Disposition: form-data; {head}\r\n\r\n{value}\r\n".encode()
        held.append(pool.checkedout())
    yield f"--{BOUNDARY}--\r\n".encode()


FILE = ('name="file"; filename="a.csv"', "Name,Service\r\nAcme,Hosting\r\n")
UPLOADS = [
    ("suppliers/import/preview", [FILE, ('name="options"', "{}")]),
    ("document-readings", [FILE]),
    ("client-questionnaires/read", [FILE, ('name="options"', "{}")]),
    (
        "controls/{control}/evidence/files",
        [
            FILE,
            ('name="title"', "Copia"),
            ('name="submission_id"', "3f0c8c1e-7a53-4d1c-9a52-0c5a3f0f7a11"),
        ],
    ),
]


@pytest.mark.parametrize(("path", "fields"), UPLOADS, ids=[p for p, _ in UPLOADS])
def test_no_connection_waits_for_a_file(
    client: TestClient,
    superuser: Engine,
    pool: QueuePool,
    workspace: str,
    store: object,
    path: str,
    fields: list[tuple[str, str]],
) -> None:
    org, subs = org_with(client, superuser)
    held: list[int] = []
    length = sum(len(part) for part in upload(pool, [], *fields))
    response = client.post(
        f"/api/v1/orgs/{org}/{path.format(control=workspace)}",
        content=upload(pool, held, *fields),
        headers={
            **auth(subs["owner"]),
            "content-type": f"multipart/form-data; boundary={BOUNDARY}",
            "content-length": str(length),
        },
    )
    assert held and set(held) == {0}, response.text
    assert response.status_code < 500, response.text


REMOVED = "DELETE FROM memberships m USING users u"
DEMOTED = "UPDATE memberships m SET role = 'member' FROM users u"


@pytest.mark.parametrize(("change", "status"), [(REMOVED, 404), (DEMOTED, 403)])
@pytest.mark.parametrize(("path", "fields"), UPLOADS, ids=[p for p, _ in UPLOADS])
def test_whoever_loses_access_while_the_file_arrives_is_refused(
    client: TestClient,
    superuser: Engine,
    pool: QueuePool,
    workspace: str,
    store: LocalEvidenceStore,
    path: str,
    fields: list[tuple[str, str]],
    change: str,
    status: int,
) -> None:
    """The check runs again once the file is here, so nothing of it is kept."""
    org, subs = org_with(client, superuser, eva="admin")

    def body() -> Iterator[bytes]:
        whole = upload(pool, [], *fields)
        yield next(whole)
        where = " WHERE u.id = m.user_id AND m.organization_id = :o AND u.cognito_sub = :s"
        with superuser.begin() as conn:
            conn.execute(text(change + where), {"o": org, "s": subs["eva"]})
        yield from whole

    response = client.post(
        f"/api/v1/orgs/{org}/{path.format(control=workspace)}",
        content=body(),
        headers={
            **auth(subs["eva"]),
            "content-type": f"multipart/form-data; boundary={BOUNDARY}",
            "content-length": str(sum(len(part) for part in upload(pool, [], *fields))),
        },
    )
    assert response.status_code == status, response.text
    assert [f for f in store.root.rglob("*") if f.is_file()] == []
    with superuser.connect() as conn:
        kept = conn.scalar(
            text("SELECT count(*) FROM evidence WHERE organization_id = :o"), {"o": org}
        )
    assert kept == 0


def test_the_export_reads_in_batches_that_hold_no_connection_between_them(
    client: TestClient, superuser: Engine, pool: QueuePool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(closure, "BATCH", 2)
    held: list[int] = []
    plain = closure._json

    def noted(value: Any) -> str:
        held.append(pool.checkedout())
        return plain(value)

    monkeypatch.setattr(closure, "_json", noted)
    org, subs = org_with(client, superuser, ana="member", eva="admin", luis="member")
    for n in range(5):
        body = {"title": f"Política {n}", "location_url": "https://example.com/p"}
        made = client.post(f"/api/v1/orgs/{org}/policies", json=body, headers=auth(subs["owner"]))
        assert made.status_code == 201, made.text
    response = client.get(f"/api/v1/orgs/{org}/export", headers=auth(subs["owner"]))
    assert response.status_code == 200, response.text
    tables = json.loads(response.text)["tables"]
    assert set(tables) == set(TENANT)
    assert {row["title"] for row in tables["policies"]} == {f"Política {n}" for n in range(5)}
    assert len(tables["policies"]) == 5 and len(tables["memberships"]) == 4
    assert held and set(held) == {0}


@pytest.mark.parametrize(("change", "status"), [(REMOVED, 404), (DEMOTED, 403)])
def test_whoever_stops_being_an_owner_gets_no_further_row(
    client: TestClient,
    superuser: Engine,
    pool: QueuePool,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
    status: int,
) -> None:
    """Every batch checks again: the change comes after the first rows of the export."""
    org, subs = org_with(client, superuser, eva="admin")
    sent: list[str] = []
    plain = closure._batches

    def then_changed(*args: Any) -> Iterator[list[dict[str, Any]]]:
        for rows in plain(*args):
            yield rows
            sent.append(args[-1].name)
            where = " WHERE u.id = m.user_id AND m.organization_id = :o AND u.cognito_sub = :s"
            with superuser.begin() as conn:
                conn.execute(text(change + where), {"o": org, "s": subs["owner"]})

    monkeypatch.setattr(closure, "BATCH", 1)
    monkeypatch.setattr(closure, "_batches", then_changed)
    with pytest.raises(RuntimeError) as cut:
        client.get(f"/api/v1/orgs/{org}/export", headers=auth(subs["owner"]))
    refused = cut.value.__cause__
    assert isinstance(refused, HTTPException) and refused.status_code == status
    assert len(sent) == 1
