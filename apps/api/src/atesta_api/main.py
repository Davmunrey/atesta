"""FastAPI entry point."""

import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

import httpx
from fastapi import FastAPI

from atesta_api.modules.ai.api import Provider, install_ai, set_provider
from atesta_api.modules.compliance.api import (
    CopyKeys,
    configure_copies,
    include_drafts,
    install_compliance,
)
from atesta_api.modules.connections.api import install_connections, wire_connections
from atesta_api.modules.evidence.api import install_evidence, wire_evidence
from atesta_api.modules.identity.api import (
    agent_access,
    install_identity,
    request_sender,
    wire_identity,
)
from atesta_api.modules.notifications.api import (
    chat_config_from_env,
    configure_chat,
    install_notifications,
)
from atesta_api.modules.scanning.api import router as scanning_router
from atesta_api.modules.scanning.api import token_router as scan_results_router
from atesta_api.platform import db
from atesta_api.platform.errors import install_error_handlers
from atesta_api.platform.guard import assert_safe_runtime_role
from atesta_api.platform.headers import install_response_headers
from atesta_api.platform.limits import install_request_limit
from atesta_api.platform.logs import install_log_redaction


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Configure the database and Cognito; refuse to start on unsafe config or DB role."""
    include_drafts()  # raises on ATESTA_CATALOG_INCLUDE_DRAFTS outside a dev ATESTA_ENV
    configure_copies(CopyKeys.from_env())  # raises on a malformed key; without one, no copies
    wire_evidence(app)  # raises on an unknown store, or a local one outside a dev ATESTA_ENV
    sslmode = os.environ.get("ATESTA_DB_SSLMODE", "verify-full")
    engine = db.make_engine(os.environ["ATESTA_DATABASE_URL"], sslmode=sslmode)
    assert_safe_runtime_role(engine, require_tls=sslmode != "disable")
    db.configure(engine)
    with httpx.Client() as client:
        wire_identity(app, client)
        wire_connections(app, client)
        configure_chat(chat_config_from_env(client))  # without ATESTA_CHAT_KEY chat is off
        set_provider(Provider.from_env(client))  # without its settings AI drafts are off
        async with AsyncExitStack() as stack:
            if run_mcp := getattr(app.state, "mcp_session_manager", None):
                await stack.enter_async_context(run_mcp())
            yield
    engine.dispose()


async def health() -> dict[str, str]:
    """On the event loop: busy worker threads must not make the load balancer replace the task."""
    return {"status": "ok"}


def create_app() -> FastAPI:
    """A fresh app; the contract export uses its own so test-only routes never leak into it."""
    install_log_redaction()  # uvicorn logs unhandled errors with exc_info (rule 2)
    created = FastAPI(title="Grulla API", version="0.0.0", lifespan=lifespan)
    install_error_handlers(created)
    install_request_limit(created, request_sender)
    install_response_headers(created)
    install_identity(created)
    install_compliance(created)
    install_evidence(created)
    install_connections(created)
    install_notifications(created)
    install_ai(created)
    created.include_router(scanning_router)
    created.include_router(scan_results_router)
    created.add_api_route("/health", health, methods=["GET"])
    if os.environ.get("ATESTA_MCP_REMOTE") == "1":
        mount_remote_mcp(created)
    return created


def mount_remote_mcp(app: FastAPI) -> None:
    """The hosted MCP server at /mcp (ADR-016), off unless ATESTA_MCP_REMOTE=1. Its tools call
    this same app in-process with the caller's key, so every rule of the API applies."""
    from atesta_mcp.remote import remote_app

    hosts = [h.strip() for h in os.environ.get("ATESTA_MCP_ALLOWED_HOSTS", "").split(",")]
    origin = os.environ.get("ATESTA_WEB_ORIGIN", "").rstrip("/")
    gated, run = remote_app(
        app, [h for h in hosts if h], [origin] if origin else [], agent_access(app)
    )
    app.mount("/mcp", gated)
    app.state.mcp_session_manager = run


app = create_app()
