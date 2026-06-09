"""Consistent error envelope + exception handlers (docs/05 §5.1)."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from archintel.core.cost.meter import CostCapError
from archintel.core.engine import (
    ChunkNotFoundError,
    RepoNotFoundError,
    RepoNotReadyError,
)
from archintel.core.graph.slice import GraphFocusNotFound
from archintel.core.providers.base import (
    NonRetryableProviderError,
    RetryableProviderError,
)


def _envelope(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def install_error_handlers(app: FastAPI) -> None:
    """Register exception handlers that produce the standard error envelope."""

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_envelope("validation_error", "Request validation failed",
                              {"errors": exc.errors()}),
        )

    @app.exception_handler(RepoNotFoundError)
    async def _not_found(_: Request, exc: RepoNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content=_envelope("repo_not_found", "Repository not found",
                              {"repo_id": str(exc)}),
        )

    @app.exception_handler(RepoNotReadyError)
    async def _not_ready(_: Request, exc: RepoNotReadyError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=_envelope("repo_not_ready", "Repository is not READY yet",
                              {"repo_id": str(exc)}),
        )

    @app.exception_handler(ChunkNotFoundError)
    async def _chunk_not_found(_: Request, exc: ChunkNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content=_envelope("chunk_not_found", "Chunk not found",
                              {"chunk_id": str(exc)}),
        )

    @app.exception_handler(GraphFocusNotFound)
    async def _focus_not_found(_: Request, exc: GraphFocusNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_envelope("focus_not_found", "Graph focus symbol not found",
                              {"focus": str(exc)}),
        )

    @app.exception_handler(ValueError)
    async def _bad_request(_: Request, exc: ValueError) -> JSONResponse:
        # engine input errors (no diff source, unsupported provider, group mismatch, …)
        return JSONResponse(
            status_code=400,
            content=_envelope("invalid_request", str(exc)),
        )

    @app.exception_handler(CostCapError)
    async def _cost_cap(_: Request, exc: CostCapError) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content=_envelope("cost_cap_exceeded", str(exc)),
        )

    @app.exception_handler(NonRetryableProviderError)
    async def _provider_fatal(_: Request, exc: NonRetryableProviderError) -> JSONResponse:
        return JSONResponse(
            status_code=502,
            content=_envelope("provider_error", str(exc)),
        )

    @app.exception_handler(RetryableProviderError)
    async def _provider_unavailable(_: Request, exc: RetryableProviderError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content=_envelope("provider_unavailable", str(exc)),
        )

    @app.exception_handler(Exception)
    async def _internal(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=_envelope("internal_error", str(exc)),
        )
