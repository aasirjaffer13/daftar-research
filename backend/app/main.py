"""FastAPI application entry point.

Run locally from the ``backend/`` directory:

    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import DaftarError
from app.core.logging import get_logger, setup_logging
from app.db.session import init_db

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.log_level)
    settings.ensure_dirs()
    init_db()
    from app.api.routes.system import warm_cuda_probe

    warm_cuda_probe()
    logger.info("DAFTAR backend %s ready (env=%s, embedding=%s)", __version__, settings.env, settings.embedding_model)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="DAFTAR — Research Intelligence API",
        description=(
            "Evidence-first research platform: paper ingestion, hybrid retrieval, structured extraction, "
            "comparative analysis, an evidence-backed knowledge graph, gap discovery, citation intelligence "
            "and a grounded assistant."
        ),
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list or ["http://localhost:3000"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def add_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        response.headers["x-response-time-ms"] = f"{(time.perf_counter() - started) * 1000:.1f}"
        return response

    @app.exception_handler(DaftarError)
    async def daftar_error_handler(request: Request, exc: DaftarError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"type": type(exc).__name__, "message": exc.message, "detail": exc.detail}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = " → ".join(str(p) for p in first.get("loc", []) if p != "body")
        message = f"{loc}: {first.get('msg', 'Invalid request')}" if loc else "Invalid request payload."
        return JSONResponse(
            status_code=422,
            content={"error": {"type": "RequestValidationError", "message": message, "detail": None}},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "type": "InternalServerError",
                    "message": "An unexpected server error occurred. Check the backend logs for details.",
                    "detail": None,
                }
            },
        )

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, Any]:
        return {"name": "DAFTAR API", "version": __version__, "docs": "/docs", "api": settings.api_prefix}

    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
