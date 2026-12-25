"""Who prepares an organization's work (consultancy-brand spec, #645)."""

import base64
import struct
import uuid
import zlib
from typing import Any

import pytest
from atesta_api.modules.identity.api import (
    ContextReason,
    enter_org_context,
    organization_profile,
)
from atesta_api.modules.notifications.kinds import Kind
from atesta_api.modules.notifications.mail import compose
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from .conftest import auth
from .test_members import events, org_with


def png(width: int = 8, height: int = 4, padding: int = 0) -> str:
    def chunk(kind: bytes, data: bytes) -> bytes:
        checksum = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + checksum

    picture = b"\x89PNG\r\n\x1a\n" + chunk(
        b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    )
    picture += chunk(b"tEXt", b"\x00" * padding) if padding else b""
    picture += chunk(b"IDAT", zlib.compress(b"\x00" * (width + 1) * height)) + chunk(b"IEND", b"")
    return base64.b64encode(picture).decode()


def put(client: TestClient, org: str, sub: str, **body: Any) -> Any:
    return client.put(f"/api/v1/orgs/{org}/brand", json=body, headers=auth(sub))


def read(client: TestClient, org: str, sub: str) -> Any:
    response = client.get(f"/api/v1/orgs/{org}/brand", headers=auth(sub))
    assert response.status_code == 200
    return response.json()


def test_an_admin_sets_it_everyone_reads_it_and_the_owner_removes_it(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser, adm="admin", ana="member")
    assert read(client, org, subs["ana"]) is None
    assert put(client, org, subs["ana"], name="X").status_code == 403
    logo = png()
    made = put(
        client, org, subs["adm"], name=" Consultora Norte ", contact="910 000 000", logo=logo
    )
    assert made.status_code == 200, made.text
    seen = read(client, org, subs["ana"])
    assert (seen["name"], seen["contact"], seen["logo"]) == (
        "Consultora Norte",
        "910 000 000",
        logo,
    )
    # The same again changes nothing and records nothing.
    put(client, org, subs["adm"], name="Consultora Norte", contact="910 000 000", logo=logo)
    url = f"/api/v1/orgs/{org}/brand"
    assert client.delete(url, headers=auth(subs["ana"])).status_code == 403
    for _ in range(2):  # removing what is not there is no change either
        assert client.delete(url, headers=auth(subs["owner"])).status_code == 204
    assert read(client, org, subs["ana"]) is None
    for action in ("organization.brand_set", "organization.brand_removed"):
        assert events(superuser, org, action) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"name": "  "},
        {"name": "x" * 81},
        {"name": "Uno\r\nBcc: a@example.test"},
        {"name": "X", "contact": "a\nb"},
        {"name": "X", "contact": "x" * 121},
        {"name": "X", "logo": "not base64!"},
        {"name": "X", "logo": "ñ"},
        {"name": "\u00a0"},
        {"name": "X", "logo": base64.b64encode(b"<svg/>").decode()},
        {"name": "X", "logo": png(801, 4)},
        {"name": "X", "logo": png(8, 401)},
        {"name": "X", "logo": png(padding=100_000)},
    ],
)
def test_what_does_not_fit_is_refused(
    client: TestClient, superuser: Engine, body: dict[str, str]
) -> None:
    org, subs = org_with(client, superuser)
    assert put(client, org, subs["owner"], **body).status_code == 422
    assert read(client, org, subs["owner"]) is None


def test_a_pasted_text_keeps_plain_spaces(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    made = put(
        client, org, subs["owner"], name="Consultora\u00a0Norte", contact="910\u00a0000\u202f000"
    )
    assert made.status_code == 200, made.text
    assert (made.json()["name"], made.json()["contact"]) == ("Consultora Norte", "910 000 000")


def test_the_owner_takes_the_logo_in_the_export(client: TestClient, superuser: Engine) -> None:
    org, subs = org_with(client, superuser)
    put(client, org, subs["owner"], name="Consultora Norte", logo=(logo := png()))
    export = client.get(f"/api/v1/orgs/{org}/export", headers=auth(subs["owner"]))
    assert export.status_code == 200, export.text
    assert logo in export.text


def test_another_organization_neither_reads_nor_writes_it(
    client: TestClient, superuser: Engine
) -> None:
    org, subs = org_with(client, superuser)
    _, others = org_with(client, superuser)
    put(client, org, subs["owner"], name="Consultora Norte")
    url, outsider = f"/api/v1/orgs/{org}/brand", auth(others["owner"])
    assert client.get(url, headers=outsider).status_code in (403, 404)
    assert put(client, org, others["owner"], name="Otra").status_code in (403, 404)
    assert client.delete(url, headers=outsider).status_code in (403, 404)
    assert read(client, org, subs["owner"])["name"] == "Consultora Norte"


def test_a_notice_says_who_prepares_the_work(
    client: TestClient, superuser: Engine, app_engine: Engine
) -> None:
    org, subs = org_with(client, superuser)
    put(client, org, subs["owner"], name="Consultora Norte", contact="norte@example.test")
    with Session(app_engine) as session, session.begin():
        enter_org_context(session, uuid.UUID(org), ContextReason.JOB)
        profile = organization_profile(session, uuid.UUID(org))
    assert profile.prepared_with == "Consultora Norte · norte@example.test"

    def body(prepared_with: str) -> str:
        return compose(
            to="a@example.test",
            sender="b@example.test",
            kind=Kind.CONNECTION_ALERT,
            locale="es",
            subject="s",
            lines=["l"],
            unsubscribe=None,
            prepared_with=prepared_with,
        ).body

    assert "prepara su cumplimiento con Consultora Norte · norte@example.test." in body(
        profile.prepared_with
    )
    assert "prepara su cumplimiento" not in body("")


def test_the_application_cannot_rewrite_the_history(app_engine: Engine) -> None:
    with app_engine.connect() as conn:
        for verb in ("UPDATE", "DELETE"):
            assert not conn.scalar(
                text("SELECT has_table_privilege('organization_brands', :verb)"), {"verb": verb}
            )
