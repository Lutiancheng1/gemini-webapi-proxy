"""FastAPI application factory.

Entry point: ``uvicorn gemini_webapi_proxy.app:app``.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from gemini_webapi_proxy import __version__
from gemini_webapi_proxy.client.pool import lifespan
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.logging import configure_logging
from gemini_webapi_proxy.routes import (
    admin,
    chat,
    health,
    images,
    models,
    music,
    research,
    sessions,
    ui,
    videos,
)

# Initialise logging before anything else gets a chance to log.
configure_logging()
logger = logging.getLogger(__name__)
_settings = get_settings()

# Module-level ``app`` for uvicorn's ``--factory`` and default ``app:app`` lookups.
app = FastAPI(
    title="Gemini WebAPI Proxy",
    description=(
        "OpenAI-compatible API gateway for Google Gemini Web (Gemini 4 / processSession), "
        f"powered by gemini-webapi. v{__version__}"
    ),
    version=__version__,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
logger.info("gemini-webapi-proxy v%s initialised", __version__)

# Mount routers. Order does not matter.
for r in (
    health.router,
    models.router,
    chat.router,
    images.router,
    videos.router,
    music.router,
    research.router,
    sessions.router,
    admin.router,
    ui.router,
):
    app.include_router(r)


def create_app() -> FastAPI:
    """Factory alternative to the module-level ``app`` (for tests)."""
    return app
