"""Assets of a risk analysis from a spreadsheet (spreadsheet-import spec), on real PostgreSQL."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from .conftest import auth
from .test_members import events
from .test_risk_analysis import Workspace
from .test_spreadsheet_import import codes, preview, send, states, xlsx

HEAD: list[object] = ["Activo", "Tipo", "Responsable", "Disponibilidad", "C", "Depende de"]


@pytest.fixture
def work(client: TestClient, superuser: Engine) -> Workspace:
    return Workspace(client, superuser)


def see(work: Workspace, data: bytes, **options: Any) -> dict[str, Any]:
    return preview(work.client, work.url + "/assets/import", work.subs["ana"], data, **options)


def bring(work: Workspace, data: bytes, rows: list[int], **options: Any) -> Any:
    options = {**options, "fingerprint": see(work, data)["fingerprint"], "rows": rows}
    return send(work.client, work.url + "/assets/import/apply", work.subs["ana"], data, **options)


def recorded(work: Workspace) -> dict[str, dict[str, Any]]:
    return {a["name"]: a for a in work.get(work.url).json()["asset_rows"]}


def test_assets_come_with_their_values_and_dependencies_whatever_the_order(
    work: Workspace, superuser: Engine
) -> None:
    server = work.asset("Servidor", asset_type="HW", values={"D": "M"}, owner="Ana")
    data = xlsx(
        HEAD,
        ["Sede electrónica", "Servicios", "Marta", "Muy alta", "B", "servidor; Base de datos"],
        ["Base de datos", "Información", None, "Media", None, "Servidor"],
        ["SERVIDOR", "HW", None, "Alto", None, None],
    )
    seen = see(work, data)
    assert states(seen) == {2: "new", 3: "new", 4: "change"}
    assert seen["rows"][2]["changes"] == [
        {"field": "value_D", "before": "Medium", "after": "High"}  # an empty owner erases nothing
    ]
    done = bring(work, data, [2, 3])
    assert done.json() == {"added": 2, "changed": 0}, done.text
    now = recorded(work)
    assert now["Sede electrónica"]["asset_type"] == "S"
    assert now["Sede electrónica"]["values"] == {"D": "MA", "C": "B"}
    base = now["Base de datos"]["asset_id"]
    assert sorted(now["Sede electrónica"]["depends_on"]) == sorted([server, base])
    assert now["Base de datos"]["depends_on"] == [server]
    assert now["Servidor"]["values"] == {"D": "M"}  # its change was not ticked
    assert now["Servidor"]["accumulated"]["D"] == "MA"
    assert events(superuser, work.org, "risk_analysis.asset_recorded") == 3
    assert events(superuser, work.org, "risk_assets.imported") == 1
    assert states(see(work, data)) == {2: "same", 3: "same", 4: "change"}


def test_a_ticked_row_needs_the_new_rows_it_depends_on(work: Workspace) -> None:
    data = xlsx(HEAD, ["Web", "S", None, None, None, "Base"], ["Base", "D"])
    refused = bring(work, data, [2])
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "import.rows_needed")
    assert recorded(work) == {}
    assert bring(work, data, [3]).json() == {"added": 1, "changed": 0}
    assert bring(work, data, [2]).json() == {"added": 1, "changed": 0}


def test_unknown_names_cycles_and_what_hangs_from_them_are_refused(work: Workspace) -> None:
    work.asset("Red", asset_type="COM")
    data = xlsx(
        HEAD,
        ["Uno", "S", None, None, None, "Nadie"],
        ["Dos", "S", None, None, None, "Uno"],  # names a row that cannot come in
        ["Tres", "S", None, None, None, "Cuatro"],
        ["Cuatro", "S", None, None, None, "Tres"],
        ["Cinco", "S", None, None, None, "Red"],
        ["Seis", "S", None, None, None, "Seis"],
        ["Siete", "Nave", None, "Enorme"],
    )
    seen = see(work, data)
    unknown, cycle = ("depends_on", "dependency_unknown"), ("depends_on", "dependency_cycle")
    assert [codes(seen, n) for n in (2, 3, 4, 5, 7)] == [[unknown], [unknown], *([[cycle]] * 3)]
    assert states(seen)[6] == "new"
    assert codes(seen, 8) == [("asset_type", "unknown_value"), ("value_D", "unknown_value")]
    assert "“Nadie”" in seen["rows"][0]["problems"][0]["message"]


def test_a_change_cannot_close_a_circle_through_recorded_assets(work: Workspace) -> None:
    low = work.asset("Bajo")
    work.asset("Alto", depends_on=[low])
    assert codes(see(work, xlsx(HEAD, ["Bajo", "S", None, None, None, "Alto"])), 2) == [
        ("depends_on", "dependency_cycle")
    ]


def test_the_asset_limit_holds(work: Workspace, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atesta_api.modules.compliance.risk.MAX_ASSETS", 2)
    work.asset("Uno")
    seen = see(work, xlsx(HEAD, ["Uno", "HW"], ["Dos", "S"], ["Tres", "S"]))
    assert states(seen) == {2: "change", 3: "new", 4: "error"}
    assert codes(seen, 4) == [(None, "asset_limit")]


def test_a_refused_row_takes_no_place_under_the_limit(
    work: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atesta_api.modules.compliance.risk.MAX_ASSETS", 2)
    work.asset("Uno")
    nobody = [None, None, None]
    seen = see(work, xlsx(HEAD, ["Dos", "S", *nobody, "Nadie"], ["Tres", "S"], ["Cuatro", "S"]))
    assert codes(seen, 2) == [("depends_on", "dependency_unknown")]
    assert states(seen)[3] == "new"
    assert codes(seen, 4) == [(None, "asset_limit")]


def test_a_circle_through_an_asset_with_a_repeated_name_is_seen(work: Workspace) -> None:
    work.asset("Copia")
    office = work.asset("Oficina")
    work.asset("Copia", depends_on=[office])
    rows = work.get(work.url).json()["asset_rows"]
    second = next(a["asset_id"] for a in rows if a["name"] == "Copia" and a["depends_on"])
    work.asset("Web", depends_on=[second])
    seen = see(work, xlsx(HEAD, ["Oficina", "S", None, None, None, "Web"]))
    assert codes(seen, 2) == [("depends_on", "dependency_cycle")]


def test_a_text_with_two_readings_is_refused_and_a_kept_one_stays(work: Workspace) -> None:
    one, two, both = (work.asset(name) for name in ("A", "B", "A; B"))
    work.asset("Equis", depends_on=[one, two])
    work.asset("Zeta", depends_on=[both])
    seen = see(
        work,
        xlsx(
            HEAD, ["Nueva", "S", None, None, None, "A; B"], ["Zeta", "S", "Eva", None, None, "A; B"]
        ),
    )
    assert codes(seen, 2) == [("depends_on", "dependency_unclear")]
    assert states(seen)[3] == "change"


def test_a_name_with_a_semicolon_is_found_whole(work: Workspace) -> None:
    room = work.asset("Sala; planta 2", asset_type="L")
    data = xlsx(
        HEAD,
        ["Web", "S", None, None, None, "sala;  planta 2"],
        ["Red; norte", "COM"],
        ["Correo", "S", None, None, None, "Red; norte"],
    )
    assert states(see(work, data)) == {2: "new", 3: "new", 4: "new"}
    assert bring(work, data, [2, 3, 4]).status_code == 200
    now = recorded(work)
    assert now["Web"]["depends_on"] == [room]
    assert now["Correo"]["depends_on"] == [now["Red; norte"]["asset_id"]]
    assert set(states(see(work, data)).values()) == {"same"}
    for name in ("A", "B", "A; B"):
        work.asset(name)
    seen = see(work, xlsx(HEAD, ["Equis", "S", None, None, None, "A; B"]))
    assert codes(seen, 2) == [("depends_on", "dependency_unclear")]


def test_names_that_differ_in_a_symbol_are_different_assets(work: Workspace) -> None:
    work.asset("App C++")
    seen = see(work, xlsx(HEAD, ["App C#", "SW"], ["ÁPP  c++", "SW"]))
    assert states(seen) == {2: "new", 3: "change"}


def test_a_long_list_comes_back_unchanged_and_its_changes_are_shown_whole(work: Workspace) -> None:
    names = [f"Servidor {i:03} {'x' * 150}" for i in range(70)]
    work.asset("Sede", depends_on=[work.asset(name) for name in names])
    url = f"{work.url}/assets/import/template.xlsx"
    file = work.client.get(url, headers=auth(work.subs["ana"]))
    assert set(states(see(work, file.content)).values()) == {"same"}
    seen = see(work, xlsx(HEAD, ["Sede", "S", None, None, None, "; ".join(names[:-1])]))
    (change,) = seen["rows"][0]["changes"]
    assert names[-1] in change["before"]
    assert names[-1] not in change["after"]


def test_a_dash_means_that_it_depends_on_nothing(work: Workspace) -> None:
    data = xlsx(HEAD, ["Uno", "S", None, None, None, "-"], ["Dos", "S", None, None, None, "—"])
    assert states(see(work, data)) == {2: "new", 3: "new"}
    assert bring(work, data, [2, 3]).json() == {"added": 2, "changed": 0}


def test_a_file_full_of_links_is_answered_quickly(work: Workspace) -> None:
    def file(count: int, links: int) -> bytes:
        every = [f"n{i}" for i in range(count)]
        after = [";".join((every[i + 1 :] + every)[:links]) for i in range(count)]
        rows = [[every[i], "S", None, None, None, after[i]] for i in range(count)]
        return xlsx(HEAD, *rows)

    assert codes(see(work, file(300, 201)), 2) == [("depends_on", "asset_limit")]
    start = time.monotonic()
    assert codes(see(work, file(1999, 200)), 2) == [("depends_on", "dependency_cycle")]
    assert time.monotonic() - start < 20  # a walk per row took minutes


def test_two_assets_of_one_name_are_never_merged_and_links_to_them_stay(work: Workspace) -> None:
    first = work.asset("Copia")
    work.asset("Copia")
    user = work.asset("Oficina", depends_on=[first])
    seen = see(work, xlsx(HEAD, ["Copia", "S"], ["Oficina", "S", "Eva", None, None, "Copia"]))
    assert codes(seen, 2) == [("name", "asset_ambiguous")]
    assert states(seen)[3] == "change"
    assert codes(see(work, xlsx(HEAD, ["Otra", "S", None, None, None, "Copia"])), 2) == [
        ("depends_on", "asset_ambiguous")
    ]
    data = xlsx(HEAD, ["Oficina", "S", "Eva"])
    assert bring(work, data, [2]).json() == {"added": 0, "changed": 1}
    assert (
        recorded(work)["Oficina"] | {"asset_id": user, "owner": "Eva"} == recorded(work)["Oficina"]
    )
    assert recorded(work)["Oficina"]["depends_on"] == [first]


@pytest.mark.parametrize("lang", ["es", "en"])
def test_the_template_comes_back_unchanged(work: Workspace, lang: str) -> None:
    odd = work.asset("Sala; planta 2", asset_type="L", values={"A": "MB"})
    work.asset("=SUMA(1)", asset_type="SW", depends_on=[odd], owner="Eva")
    url = f"{work.url}/assets/import/template.xlsx?lang={lang}"
    file = work.client.get(url, headers=auth(work.subs["ana"]))
    seen = see(work, file.content, lang=lang)
    assert states(seen) == {2: "same", 3: "same"}


def test_an_accepted_analysis_and_a_strangers_one_take_nothing(
    work: Workspace, client: TestClient, superuser: Engine
) -> None:
    data = xlsx(HEAD, ["Web", "S"])
    other = Workspace(client, superuser)
    url = f"/api/v1/orgs/{other.org}/risk-analyses/{work.url.rsplit('/', 1)[1]}/assets/import"
    assert send(client, url + "/preview", other.subs["ana"], data).status_code == 404
    asset = work.asset("Web")
    work.threat(
        asset,
        residual_likelihood="B",
        residual_degradation={"D": "10"},
        treatment="accept",
    )
    valued = {"asset_id": asset, "revision": 1, "name": "Web", "asset_type": "S"}
    assert work.post(work.url + "/assets", **valued, values={"D": "M"}).status_code == 201
    assert work.accept().status_code == 201
    refused = send(client, work.url + "/assets/import/preview", work.subs["ana"], data)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "compliance.risk_analysis_approved"
