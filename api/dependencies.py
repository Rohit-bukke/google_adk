"""FastAPI Dependency Injection (DI) providers and application ServiceContainer.

Every router declares its dependencies via `Depends(...)` against abstract Protocol
ports (`core.ports`). Tests can swap implementations cleanly with
`app.dependency_overrides[...]`, without monkeypatching module globals.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from typing import Any, Dict, Optional

from fastapi import Header, HTTPException

from api.deps import execute_agent_turn
from api.middleware import SlidingWindowRateLimiter
from core.config import Settings, get_settings
from core.ports import (
    ActivityRepository,
    AgentExecutor,
    KnowledgeIngestor,
    RateLimiter,
)
from core.rag.ingest import ingest_knowledge_base
from core.repositories import SQLiteActivityRepository


@dataclass
class ServiceContainer:
    """Composition root holding default concrete adapters for the microservice."""

    settings: Settings
    activity_repo: ActivityRepository
    chat_rate_limiter: RateLimiter
    ingest_rate_limiter: RateLimiter


def build_default_container(settings: Optional[Settings] = None) -> ServiceContainer:
    """Builds the production ServiceContainer from typed Settings."""
    cfg = settings or get_settings()
    return ServiceContainer(
        settings=cfg,
        activity_repo=SQLiteActivityRepository(db_path=cfg.sqlite_db_path),
        chat_rate_limiter=SlidingWindowRateLimiter(
            max_requests=cfg.chat_rate_limit_max,
            window_seconds=cfg.chat_rate_limit_window_s,
        ),
        ingest_rate_limiter=SlidingWindowRateLimiter(
            max_requests=cfg.ingest_rate_limit_max,
            window_seconds=cfg.ingest_rate_limit_window_s,
        ),
    )


_default_container = build_default_container()


def get_app_settings() -> Settings:
    """DI provider returning cached runtime Settings."""
    return _default_container.settings


def get_activity_repository() -> ActivityRepository:
    """DI provider returning the active ActivityRepository adapter."""
    return _default_container.activity_repo


def get_chat_rate_limiter() -> RateLimiter:
    """DI provider returning the RateLimiter for /chat endpoints."""
    return _default_container.chat_rate_limiter


def get_ingest_rate_limiter() -> RateLimiter:
    """DI provider returning the RateLimiter for /knowledge/ingest."""
    return _default_container.ingest_rate_limiter


def get_agent_executor() -> AgentExecutor:
    """DI provider returning the conversational AgentExecutor callable."""
    return execute_agent_turn


def _default_ingestor(knowledge_dir: str) -> Dict[str, Any]:
    return ingest_knowledge_base(knowledge_dir=knowledge_dir)


def get_knowledge_ingestor() -> KnowledgeIngestor:
    """DI provider returning the KnowledgeIngestor callable."""
    return _default_ingestor


def require_admin_token(
    x_admin_token: Optional[str] = Header(None),
) -> str:
    """Constant-time X-Admin-Token authentication dependency.

    Reads the live ADMIN_TOKEN environment variable so unsetting or rotating
    the token takes effect immediately (fails closed with 503 if unset).
    """
    expected_token = os.environ.get("ADMIN_TOKEN", "")
    if not expected_token:
        raise HTTPException(
            status_code=503,
            detail="Admin endpoint disabled: ADMIN_TOKEN environment variable is not configured.",
        )
    if not x_admin_token or not secrets.compare_digest(x_admin_token, expected_token):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized. Invalid or missing X-Admin-Token header.",
        )
    return x_admin_token
