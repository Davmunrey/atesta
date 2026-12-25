"""Reports of a console page that broke (launch-readiness spec, #772)."""

import json

import pytest
from atesta_api.modules.identity import page_faults
from atesta_api.modules.identity.page_faults import PER_MINUTE, Budget
from fastapi.testclient import TestClient

from .conftest import auth, new_sub

URL = "/api/v1/page-faults"
FAULT = {"kind": "TypeError", "route": "/app/risk-analysis"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(page_faults, "budget", Budget())


def test_one_line_says_what_broke_and_where_and_not_who(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    sub = new_sub()
    person = client.get("/api/v1/me", headers=auth(sub)).json()
    capsys.readouterr()
    assert client.post(URL, json=FAULT, headers=auth(sub)).status_code == 204
    out = capsys.readouterr().out
    assert json.loads(out) == {"event": "page.fault", "app": "web", **FAULT}
    assert person["id"] not in out and person["email"] not in out


@pytest.mark.parametrize(
    "body",
    [
        {**FAULT, "message": "what a person typed"},
        {**FAULT, "kind": "Error: what a person typed"},
        {**FAULT, "kind": "TypeError\n"},
        {**FAULT, "route": "/app/risk?id=1"},
        {**FAULT, "route": "/app/3f1c"},
        {**FAULT, "route": "/app/risk\n"},
        {**FAULT, "route": "/suppliers"},
        {"kind": "TypeError"},
    ],
)
def test_nothing_else_reaches_the_log(
    client: TestClient, capsys: pytest.CaptureFixture[str], body: dict[str, str]
) -> None:
    assert client.post(URL, json=body, headers=auth(new_sub())).status_code == 422
    assert capsys.readouterr().out == ""


def test_the_rest_of_a_flood_is_answered_and_dropped(
    client: TestClient, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [0.0]
    monkeypatch.setattr(page_faults, "budget", Budget(lambda: now[0]))
    headers = auth(new_sub())
    for _ in range(PER_MINUTE + 5):
        assert client.post(URL, json=FAULT, headers=headers).status_code == 204
    assert len(capsys.readouterr().out.splitlines()) == PER_MINUTE
    now[0] = 60.0
    assert client.post(URL, json=FAULT, headers=headers).status_code == 204
    assert len(capsys.readouterr().out.splitlines()) == 1
