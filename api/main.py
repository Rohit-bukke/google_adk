"""Carbon Coach FastAPI application factory & composition root.

Organizes the microservice into:
- Typed runtime config (`core.config.Settings`)
- Abstract Protocol ports (`core.ports`)
- Concrete SQLite repository adapter (`core.repositories.SQLiteActivityRepository`)
- Dependency Injection container & providers (`api.dependencies`)
- Middleware, JSON logging, and rate limiting (`api.middleware`)
- Domain-scoped routers (`api.routers.{system,chat,analytics,admin}`)
"""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Ensure root directory is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from dotenv import load_dotenv
load_dotenv()

from api.dependencies import (
    _default_container,
    get_activity_repository,
    get_app_settings,
    get_chat_rate_limiter,
    get_ingest_rate_limiter,
)
from api.middleware import (
    SlidingWindowRateLimiter,
    configure_logging,
    request_context_middleware,
)
from api.routers import admin_router, analytics_router, chat_router, system_router
from core.config import Settings, get_settings
from core.storage import DEFAULT_DB_PATH

# Backwards-compatible module-level exports for existing tests/benchmarks
chat_rate_limiter = _default_container.chat_rate_limiter
ingest_rate_limiter = _default_container.ingest_rate_limiter

logger = configure_logging(get_settings().log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initializes SQLite schema, WAL mode, and composite indexes on startup."""
    repo = get_activity_repository()
    repo.init_schema()
    logger.info("Carbon Coach backend started successfully. SQLite DB initialized.")
    yield


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    """Factory creating a configured FastAPI microservice instance."""
    cfg = settings or get_app_settings()
    configure_logging(cfg.log_level)

    application = FastAPI(
        title=cfg.app_name,
        description=(
            "Production-ready Conversational Carbon Footprint AI Agent served with "
            "Google ADK, Gemini, FastMCP, ChromaDB, and SQLite."
        ),
        version=cfg.app_version,
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_allow_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.middleware("http")(request_context_middleware)

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=422,
            content={
                "error": "validation_error",
                "detail": jsonable_encoder(exc.errors()),
                "request_id": request_id,
            },
            headers={"X-Request-ID": request_id} if request_id else None,
        )

    application.include_router(system_router)
    application.include_router(chat_router)
    application.include_router(analytics_router)
    application.include_router(admin_router)
    return application


app = create_app()

__all__ = [
    "app",
    "create_app",
    "SlidingWindowRateLimiter",
    "DEFAULT_DB_PATH",
    "chat_rate_limiter",
    "ingest_rate_limiter",
    "get_chat_rate_limiter",
    "get_ingest_rate_limiter",
]


if __name__ == "__main__":
    import uvicorn

    cfg = get_settings()
    uvicorn.run("api.main:app", host=cfg.host, port=cfg.port, reload=True)
