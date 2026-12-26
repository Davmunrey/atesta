"""DB fixtures: fresh database, bootstrap as superuser, migrate as atesta_owner, test as atesta_app.

db_rollback: one outer transaction rolled back; for tests with a single app transaction.
db_commit: real commits, as in production; for context-lifetime and multi-transaction tests.
"""

import importlib.util
import os
import secrets
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType

import pytest
from alembic import command
from alembic.config import Config
from atesta_api.main import app
from atesta_api.modules.billing import api as billing
from atesta_api.modules.identity.bff import SessionCrypto, TokenSet
from atesta_api.modules.identity.cognito import (
    AccessToken,
    ExpiredTokenError,
    InvalidTokenError,
    ProviderUnavailableError,
    UserInfo,
)
from atesta_api.platform import db
from atesta_api.platform.db import make_engine
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker

API_DIR = Path(__file__).resolve().parents[2]
APP_PASSWORD = "atesta-test-only"  # noqa: S105  local test role, never deployed
OPERATOR_PASSWORD = "atesta-operator-test-only"  # noqa: S105  local test role, never deployed
ORG_A = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
ORG_B = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")


def load_rls() -> ModuleType:
    spec = importlib.util.spec_from_file_location("rls_v1", API_DIR / "migrations" / "rls_v1.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def fresh_database(revision: str = "head") -> Iterator[URL]:
    """A new database with roles and every migration up to `revision`; dropped on exit."""
    admin_url = os.environ.get("ATESTA_TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("ATESTA_TEST_DATABASE_URL not set")
    os.environ.setdefault("ATESTA_DB_SSLMODE", "disable")
    admin = make_url(admin_url)
    name = f"atesta_test_{secrets.token_hex(4)}"
    server = make_engine(admin, sslmode="disable", null_pool=True)
    with server.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    url = admin.set(database=name)
    # Roles belong to the server, not the database: parallel workers set them one at a time.
    with (
        server.begin() as lock,
        make_engine(url, sslmode="disable", null_pool=True).begin() as conn,
    ):
        lock.exec_driver_sql("SELECT pg_advisory_xact_lock(hashtext('atesta-test-roles'))")
        conn.exec_driver_sql((API_DIR / "migrations" / "bootstrap.sql").read_text())
        conn.exec_driver_sql(f"ALTER ROLE atesta_app LOGIN PASSWORD '{APP_PASSWORD}'")
        conn.exec_driver_sql(f"ALTER ROLE atesta_operator LOGIN PASSWORD '{OPERATOR_PASSWORD}'")
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False))
    config.attributes["role"] = "atesta_owner"
    command.upgrade(config, revision)
    yield url
    with server.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')


@pytest.fixture(scope="session")
def migrated() -> Iterator[URL]:
    """Every migration, run once per process. Nothing connects to it: `database` copies it."""
    with fresh_database() as url:
        yield url


@pytest.fixture(scope="module")
def database(migrated: URL) -> Iterator[URL]:
    """A database per test file, copied from `migrated`. Files commit catalog rows, so with a
    shared one a file could pass or fail depending on which files its worker ran before (#590)."""
    name = f"{migrated.database}_{secrets.token_hex(4)}"
    server = make_engine(migrated.set(database="postgres"), sslmode="disable", null_pool=True)
    autocommit = {"isolation_level": "AUTOCOMMIT"}
    with server.connect().execution_options(**autocommit) as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}" TEMPLATE "{migrated.database}"')
    yield migrated.set(database=name)
    with server.connect().execution_options(**autocommit) as conn:
        conn.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')


@pytest.fixture(scope="module")
def superuser(database: URL) -> Engine:
    return make_engine(database, sslmode="disable", null_pool=True)


@pytest.fixture(scope="module")
def app_engine(database: URL) -> Engine:
    url = database.set(username="atesta_app", password=APP_PASSWORD)
    return make_engine(url, sslmode="disable", pool_size=1, max_overflow=0)


@pytest.fixture(scope="module")
def operator_engine(database: URL) -> Engine:
    url = database.set(username="atesta_operator", password=OPERATOR_PASSWORD)
    return make_engine(url, sslmode="disable", pool_size=1, max_overflow=0)


@pytest.fixture(scope="module")
def probe(superuser: Engine) -> dict[uuid.UUID, uuid.UUID]:
    """Two orgs and probe tables (parent, child with a composite FK), seeded for A and B."""
    rls = load_rls()
    with superuser.begin() as conn:
        conn.exec_driver_sql("SET ROLE atesta_owner")
        conn.exec_driver_sql(
            "CREATE TABLE probe (id uuid PRIMARY KEY, organization_id uuid NOT NULL"
            " REFERENCES organizations(id), v text, UNIQUE (organization_id, id))"
        )
        conn.exec_driver_sql(
            "CREATE TABLE probe_child (organization_id uuid NOT NULL"
            " REFERENCES organizations(id), probe_id uuid NOT NULL,"
            " PRIMARY KEY (organization_id, probe_id), FOREIGN KEY (organization_id, probe_id)"
            " REFERENCES probe (organization_id, id))"
        )
        for table in ("probe", "probe_child"):
            for statement in (*rls.tenant_rls(table), rls.grant(table, "SELECT", "INSERT")):
                conn.exec_driver_sql(statement)
        conn.exec_driver_sql(rls.grant("probe", "UPDATE", "DELETE"))
        conn.exec_driver_sql("RESET ROLE")
        ids = {ORG_A: uuid.uuid4(), ORG_B: uuid.uuid4()}
        for org, label in ((ORG_A, "a"), (ORG_B, "b")):
            conn.execute(
                text("INSERT INTO organizations (id, name) VALUES (:o, :n)"), {"o": org, "n": label}
            )
            conn.execute(
                text("INSERT INTO probe VALUES (:i, :o, :v)"),
                {"i": ids[org], "o": org, "v": label},
            )
    return ids


@pytest.fixture
def db_rollback(app_engine: Engine, probe: object) -> Iterator[Session]:
    with app_engine.connect() as conn:
        outer = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            outer.rollback()


@pytest.fixture
def db_commit(app_engine: Engine, probe: object) -> Iterator[sessionmaker[Session]]:
    """Tests using it clean up their committed rows as superuser."""
    yield sessionmaker(bind=app_engine)


# HTTP fixtures: fake Cognito, real database with RLS.


WEB_ORIGIN = "https://app.example.com"
SESSION_KEY = bytes(range(32))


class FakeVerifier:
    """tok-<sub> is valid; expired-<sub> is a well-formed but expired token."""

    def verify(self, token: str) -> AccessToken:
        if token.startswith("expired-"):
            raise ExpiredTokenError
        if not token.startswith("tok-"):
            raise InvalidTokenError
        return AccessToken(sub=token.removeprefix("tok-"), scopes=frozenset({"openid"}))


class FakeOAuth:
    """Cognito hosted endpoints, recorded. Refresh tokens are rt-<sub>."""

    def __init__(self) -> None:
        self.exchanged: list[tuple[str, str]] = []
        self.refreshed: list[str] = []
        self.revoked: list[str] = []
        self.revoke_fails = False
        self.nonce = ""

    def authorize_url(self, *, state: str, nonce: str, challenge: str) -> str:
        self.nonce = nonce
        return f"https://auth.example.com/oauth2/authorize?state={state}&code_challenge={challenge}"

    def exchange_code(self, code: str, verifier: str) -> TokenSet:
        self.exchanged.append((code, verifier))
        sub = code.removeprefix("code-")
        return TokenSet(access_token=f"tok-{sub}", refresh_token=f"rt-{sub}", id_token=f"id-{sub}")

    def id_token_nonce(self, id_token: str) -> str:
        return "wrong" if id_token.endswith("badnonce") else self.nonce

    def refresh(self, refresh_token: str) -> TokenSet:
        self.refreshed.append(refresh_token)
        if not refresh_token.startswith("rt-") or refresh_token in self.revoked:
            raise InvalidTokenError
        return TokenSet(
            access_token=f"tok-{refresh_token.removeprefix('rt-')}",
            refresh_token=None,
            id_token=None,
        )

    def revoke(self, refresh_token: str) -> None:
        if self.revoke_fails:
            raise ProviderUnavailableError
        self.revoked.append(refresh_token)

    def logout_url(self) -> str:
        return "https://auth.example.com/logout?client_id=client-1&logout_uri=https%3A%2F%2Fapp.example.com%2F"


class FakeProvider:
    def __init__(self) -> None:
        self.emails: dict[str, str] = {}
        self.unverified: set[str] = set()
        self.calls = 0

    def userinfo(self, access_token: str) -> UserInfo:
        self.calls += 1
        sub = access_token.removeprefix("tok-")
        email = self.emails.get(sub, f"{sub}@example.com")
        return UserInfo(sub=sub, email=email, email_verified=sub not in self.unverified)


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def oauth() -> FakeOAuth:
    return FakeOAuth()


@pytest.fixture
def client(
    database: URL, probe: object, provider: FakeProvider, oauth: "FakeOAuth"
) -> Iterator[TestClient]:
    engine = db.make_engine(
        database.set(username="atesta_app", password=APP_PASSWORD), sslmode="disable", pool_size=4
    )
    db.configure(engine)
    app.state.token_verifier = FakeVerifier()
    app.state.identity_provider = provider
    app.state.web_base_url = "https://app.example.com"
    app.state.web_origin = WEB_ORIGIN
    app.state.session_crypto = SessionCrypto(SESSION_KEY)
    app.state.oauth = oauth
    app.state.company_sign_in = {}  # test_company_session.py turns the providers on
    yield TestClient(app, base_url="https://testserver")  # no lifespan; Secure cookies need https
    db._factory = None
    engine.dispose()


def auth(sub: str) -> dict[str, str]:
    return {"Authorization": f"Bearer tok-{sub}"}


def new_sub() -> str:
    return f"sub-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def small_plan_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every plan has everything (ADR-009 amendment 4). To test the checks that stay, the smallest
    one gets no framework, no feature and one connection."""
    small = billing.Plan.UNDER_20
    monkeypatch.setitem(billing.PLAN_FEATURES, small, frozenset())
    monkeypatch.setitem(billing.PLAN_CONNECTOR_LIMIT, small, 1)
    grants: billing.Grants = {plan: "all" for plan in billing.Plan} | {small: {}}
    monkeypatch.setattr(billing, "_grants", lambda: (grants, {}))
