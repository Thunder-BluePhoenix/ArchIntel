"""FastAPI application factory (docs/02 §2.1, docs/05).

Mounts the Phase 0 routers under /api/v1, installs the error envelope handlers, and
configures structured logging. The app delegates all work to ArchIntelEngine (core).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from archintel import __version__
from archintel.api import (
    routes_agent,
    routes_chat,
    routes_chunks,
    routes_cost,
    routes_diff,
    routes_gaps,
    routes_graph,
    routes_graphquery,
    routes_groups,
    routes_health,
    routes_history,
    routes_index,
    routes_integrations,
    routes_providers,
    routes_repohealth,
    routes_repos,
    routes_status,
    routes_webhooks,
)
from archintel.api.errors import install_error_handlers
from archintel.config import get_settings
from archintel.deps import get_engine, get_job_queue

API_PREFIX = "/api/v1"


def _configure_logging(level: str) -> None:
    """Configure structlog → stdlib logging with structured key/value output."""
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), format="%(message)s")
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.KeyValueRenderer(key_order=["event", "level"]),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, level.upper(), logging.INFO)
        ),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize the engine (and thus stores) on startup; shut the queue down on exit."""
    settings = get_settings()
    _configure_logging(settings.log_level)
    log = structlog.get_logger("archintel.startup")
    engine = get_engine()  # constructs stores + providers eagerly so /healthz is honest
    log.info("startup", version=__version__, llm=engine.llm.name, embedder=engine.embedder.name)
    try:
        yield
    finally:
        get_job_queue().shutdown()
        log.info("shutdown")


def create_app() -> FastAPI:
    """Build and return the FastAPI app."""
    app = FastAPI(title="ArchIntel", version=__version__, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # tightened per deployment mode in Phase 7 (docs/14 §14.7)
        allow_methods=["*"],
        allow_headers=["*"],
    )

    install_error_handlers(app)

    for module in (
        routes_health, routes_index, routes_status, routes_chat, routes_chunks,
        routes_gaps, routes_repohealth, routes_graph, routes_cost, routes_repos,
        routes_providers, routes_diff, routes_webhooks, routes_groups, routes_graphquery,
        routes_history, routes_integrations, routes_agent,
    ):
        app.include_router(module.router, prefix=API_PREFIX)

    return app


app = create_app()
