"""Public interface of the ai module (ai-drafts spec): one draft, and what a process needs to start.

A draft cites the passages it was given or is rejected (rule 6), and never says whether something
passes (ADR-005). The module that asks chooses the passages and records nothing by itself.
"""

from fastapi import FastAPI

from atesta_api.modules.ai.provider import Provider, set_provider
from atesta_api.modules.ai.service import (
    MAX_PASSAGE,
    AiDraft,
    AiDraftPart,
    AiDraftSource,
    Ask,
    draft,
    require_ai,
)


def install_ai(app: FastAPI) -> None:
    from atesta_api.modules.ai.routes import router

    app.include_router(router)


__all__ = [
    "MAX_PASSAGE",
    "AiDraft",
    "AiDraftPart",
    "AiDraftSource",
    "Ask",
    "Provider",
    "draft",
    "install_ai",
    "require_ai",
    "set_provider",
]
