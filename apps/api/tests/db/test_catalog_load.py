"""The catalog load of a hosted database (control-model-schema spec, issue 799)."""

import json
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from atesta_api.modules.compliance.api import (
    active_control_checks,
    control_is_visible,
    load_catalog,
)
from atesta_api.modules.compliance.catalog import Catalog
from atesta_api.ops import catalog as command
from sqlalchemy import Connection, Engine, column, func, select, text
from sqlalchemy import table as sql_table
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_catalog_content import catalog_files, read

COUNTED = ("frameworks", "requirements", "controls", "mappings")


@pytest.fixture
def owner(superuser: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[Connection]:
    monkeypatch.setenv("ATESTA_ENV", "prod")
    with superuser.connect() as conn:
        transaction = conn.begin()
        conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")
        try:
            yield conn
        finally:
            transaction.rollback()


@pytest.fixture
def files(tmp_path: Path) -> Path:
    catalog_files(tmp_path)
    return tmp_path


def edit(path: Path, change: Any) -> None:
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True))


def codes(files: Path, *wanted: str) -> None:
    """The pack holds these requirements, and its coverage names them."""
    pack = files / "frameworks" / "sample"
    first = yaml.safe_load((pack / "requirements.yaml").read_text())["requirements"][0]
    edit(
        pack / "requirements.yaml",
        lambda d: d.update(requirements=[{**first, "id": code} for code in wanted]),
    )
    edit(pack / "coverage.yaml", lambda d: d["entries"][0].update(requirements=list(wanted)))


def release(conn: Connection) -> None:
    conn.execute(text("UPDATE frameworks SET status = 'released' WHERE key = 'sample'"))


def active(conn: Connection, table: str) -> int:
    query = select(func.count()).select_from(sql_table(table, column("retired_at")))
    return int(conn.scalar(query.where(column("retired_at").is_(None))) or 0)


def test_an_empty_database_gets_every_pack_as_a_draft_and_a_second_load_changes_nothing(
    owner: Connection, files: Path
) -> None:
    assert load_catalog(owner, read(files)) == {"sample": "added"}
    assert owner.scalar(text("SELECT status FROM frameworks WHERE key = 'sample'")) == "draft"
    before = [active(owner, table) for table in COUNTED]
    assert all(before)
    assert load_catalog(owner, read(files)) == {"sample": "unchanged"}
    assert [active(owner, table) for table in COUNTED] == before


def test_a_new_version_of_a_draft_updates_adds_and_retires_and_deletes_nothing(
    owner: Connection, files: Path
) -> None:
    load_catalog(owner, read(files))
    pack = files / "frameworks" / "sample"

    edit(pack / "pack.yaml", lambda d: d.update(version="2"))
    codes(files, "R0", "R2")
    edit(pack / "mappings.yaml", lambda d: d["mappings"][0].update(requirement_id="R2"))
    assert load_catalog(owner, read(files)) == {"sample": "changed"}
    rows = owner.execute(text("SELECT code, retired_at IS NULL FROM requirements ORDER BY code"))
    assert [tuple(r) for r in rows] == [("R0", True), ("R1", False), ("R2", True)]
    assert owner.scalar(text("SELECT version FROM frameworks")) == "2"
    # What comes back is in use again.
    codes(files, "R1", "R2")
    load_catalog(owner, read(files))
    rows = owner.execute(text("SELECT code FROM requirements WHERE retired_at IS NULL ORDER BY 1"))
    assert rows.scalars().all() == ["R1", "R2"]


def test_a_pack_that_is_no_longer_in_the_catalog_is_retired(owner: Connection, files: Path) -> None:
    load_catalog(owner, read(files))
    other = files / "frameworks" / "other"
    (files / "frameworks" / "sample").rename(other)
    edit(other / "pack.yaml", lambda d: d.update(id="other"))
    assert load_catalog(owner, read(files)) == {"other": "added", "sample": "retired"}


@pytest.mark.parametrize("what", ["version", "requirement", "control", "gone"])
def test_a_released_framework_is_never_changed_in_place(
    owner: Connection, files: Path, what: str
) -> None:
    load_catalog(owner, read(files))
    release(owner)
    pack = files / "frameworks" / "sample"
    if what == "version":
        edit(pack / "pack.yaml", lambda d: d.update(version="2"))
    elif what == "requirement":
        edit(pack / "requirements.yaml", lambda d: d["requirements"][0].update(title_en="New"))
    elif what == "control":
        edit(files / "controls" / "review.yaml", lambda d: d.update(description_en="New"))
    else:
        pack.rename(files / "frameworks" / "other")
        edit(files / "frameworks" / "other" / "pack.yaml", lambda d: d.update(id="other"))
    with pytest.raises(ValueError, match="released"), owner.begin_nested():
        load_catalog(owner, read(files))
    assert owner.execute(text("SELECT key, version, status FROM frameworks")).all() == [
        ("sample", "1", "released")
    ]


def test_a_released_framework_stays_released_when_its_file_says_the_same(
    owner: Connection, files: Path
) -> None:
    """The file still says draft: the load neither releases a pack nor takes a release back."""
    load_catalog(owner, read(files))
    release(owner)
    assert load_catalog(owner, read(files)) == {"sample": "unchanged"}
    assert owner.scalar(text("SELECT status FROM frameworks")) == "released"


def test_a_new_scanner_version_is_not_a_change_of_the_framework(
    owner: Connection, files: Path
) -> None:
    """Every fingerprint carries the scanner's version: a released framework must outlive it."""
    first = read(files)
    load_catalog(owner, first)
    release(owner)
    second = Catalog(first.packs, first.controls, "2")
    assert load_catalog(owner, second) == {"sample": "unchanged"}
    stamp = owner.scalar(text("SELECT catalog_version FROM frameworks"))
    assert stamp == second.fingerprint(second.packs[0]) != first.fingerprint(first.packs[0])


@pytest.mark.parametrize("files_stay", [True, False])
def test_a_released_framework_that_the_owner_retired_no_longer_stops_a_load(
    owner: Connection, files: Path, files_stay: bool
) -> None:
    load_catalog(owner, read(files))
    release(owner)
    owner.execute(text("UPDATE frameworks SET retired_at = now()"))
    pack = files / "frameworks" / "sample"
    if files_stay:
        edit(pack / "requirements.yaml", lambda d: d["requirements"][0].update(title_en="New"))
        shutil.copytree(pack, files / "frameworks" / "next")
    else:
        pack.rename(files / "frameworks" / "next")
    edit(files / "frameworks" / "next" / "pack.yaml", lambda d: d.update(id="next"))
    assert load_catalog(owner, read(files)) == {"next": "added"}
    old = owner.execute(
        text("SELECT retired_at IS NULL, title_en FROM requirements WHERE framework_key = 'sample'")
    ).all()
    assert len(old) == 1 and old[0][0] is True and old[0][1] != "New"  # what it said stays readable


def test_a_field_that_is_new_in_the_code_is_not_a_change_of_the_framework(
    owner: Connection, files: Path
) -> None:
    """The stored rows were written by a version without these fields."""
    load_catalog(owner, read(files))
    owner.execute(text("UPDATE requirements SET attributes = attributes - 'guidance_es'"))
    release(owner)
    assert load_catalog(owner, read(files)) == {"sample": "unchanged"}


def test_nobody_releases_a_framework_while_it_is_being_loaded(
    owner: Connection, superuser: Engine, files: Path
) -> None:
    with superuser.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO frameworks (key, name, version, jurisdiction, source,"
            " license_notes, status)"
            " VALUES ('sample', 'S', '1', 'ES', 'https://example.test', 'none', 'draft')"
        )
    try:
        load_catalog(owner, read(files))
        with superuser.connect() as other, pytest.raises(DBAPIError, match="lock timeout"):
            other.exec_driver_sql("SET lock_timeout = '200ms'")
            release(other)
    finally:
        owner.get_transaction().rollback()  # type: ignore[union-attr]
        with superuser.begin() as conn:
            conn.exec_driver_sql("DELETE FROM frameworks")


def test_a_control_raises_alerts_while_a_framework_in_force_uses_it(
    owner: Connection, files: Path
) -> None:
    """A scan compares the controls of `active_control_checks`, and tells of the worse ones."""
    load_catalog(owner, read(files))
    owner.execute(text("UPDATE controls SET manual = false"))
    owner.execute(text("INSERT INTO checks VALUES ('prowler', 'known_check', '1')"))
    owner.execute(
        text("INSERT INTO control_checks VALUES ('ctl.review', 'prowler', 'known_check')")
    )
    session = Session(owner)
    assert active_control_checks(session) == {"ctl.review": [("prowler", "known_check")]}
    assert control_is_visible(session, "ctl.review")  # a draft is enough: customers see it
    owner.execute(text("UPDATE frameworks SET retired_at = now()"))
    session.expire_all()
    assert active_control_checks(session) == {}
    assert not control_is_visible(session, "ctl.review")


def test_an_empty_catalog_is_refused(owner: Connection, files: Path) -> None:
    load_catalog(owner, read(files))
    with pytest.raises(ValueError, match="no packs"):
        load_catalog(owner, Catalog([], {}, "5"))
    assert active(owner, "frameworks") == 1


def test_only_the_migration_role_loads(superuser: Engine, app_engine: Engine, files: Path) -> None:
    with app_engine.connect() as conn, pytest.raises((RuntimeError, DBAPIError)):
        load_catalog(conn, read(files))
    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="permission denied"):
        conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")


def test_an_invalid_pack_stops_the_command_before_the_database(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never() -> Engine:
        raise AssertionError("the database was reached")

    root = Path(__file__).resolve().parents[4]
    edit(files / "frameworks" / "sample" / "pack.yaml", lambda d: d.update(status="released"))
    monkeypatch.setenv("ATESTA_CATALOG_DIR", str(files))
    monkeypatch.setenv("ATESTA_SCANNER_EXPECTED", str(root / "scanner" / "expected"))
    monkeypatch.setattr(command, "owner_engine", never)
    with pytest.raises(SystemExit) as stopped:
        command.main(["--load"])
    assert stopped.value.code == 2
    assert "not valid, nothing was changed" in capsys.readouterr().err


def test_a_draft_never_loses_a_requirement_that_a_customer_has_assessed(
    owner: Connection, files: Path
) -> None:
    codes(files, "R1", "R2", "R3")
    load_catalog(owner, read(files))
    ids = {"org": uuid.uuid4(), "user": uuid.uuid4()}
    owner.exec_driver_sql("RESET ROLE")
    for statement in (
        "INSERT INTO users (id, cognito_sub, email, email_verified)"
        " VALUES (:user, 'load', 'load@example.test', true)",
        "INSERT INTO organizations (id, name) VALUES (:org, 'Load')",
        "INSERT INTO requirement_assessments (id, organization_id, framework_key,"
        " requirement_code, applicability, implementation, regularly_reviewed, recorded_by)"
        " VALUES (gen_random_uuid(), :org, 'sample', 'R2', 'applies', 'implemented', false, :user)",
    ):
        owner.execute(text(statement), ids)
    owner.exec_driver_sql("SET LOCAL ROLE atesta_owner")
    codes(files, "R1", "R2")
    assert load_catalog(owner, read(files)) == {"sample": "changed"}  # nobody had assessed R3
    codes(files, "R1")
    with pytest.raises(ValueError, match="customers have assessed sample R2"):
        load_catalog(owner, read(files))


def test_the_command_tells_first_and_writes_only_when_asked(
    superuser: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The real catalog, in production settings."""
    root = Path(__file__).resolve().parents[4]
    monkeypatch.setenv("ATESTA_ENV", "prod")
    monkeypatch.setenv("ATESTA_CATALOG_DIR", str(root / "catalog"))
    monkeypatch.setenv("ATESTA_SCANNER_EXPECTED", str(root / "scanner" / "expected"))
    monkeypatch.setattr(command, "owner_engine", lambda: superuser)

    def run(*args: str) -> dict[str, str]:
        command.main(args)
        lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        return {line["framework"]: line["change"] for line in lines}

    try:
        told = run()
        assert told["ens_rd311_2022"] == "added" and set(told.values()) == {"added"}
        with superuser.connect() as conn:
            assert active(conn, "frameworks") == 0
        assert run("--load") == told
        assert set(run("--load").values()) == {"unchanged"}
        with superuser.connect() as conn:
            states = conn.execute(text("SELECT DISTINCT status FROM frameworks")).scalars().all()
        assert states == ["draft"]
    finally:
        with superuser.begin() as conn:
            for table in ("mappings", "requirements", "control_checks", "checks", "controls"):
                conn.exec_driver_sql(f"DELETE FROM {table}")  # noqa: S608 - fixed names
            conn.exec_driver_sql("DELETE FROM frameworks")
