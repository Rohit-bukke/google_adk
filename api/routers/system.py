"""System liveness (/health) and readiness (/ready) probe routes."""

from __future__ import annotations

import os
from typing import Dict

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from api.dependencies import get_activity_repository, get_app_settings
from api.schemas import HealthResponse, ReadyCheckDetail, ReadyResponse
from core.config import Settings
from core.ports import ActivityRepository

router = APIRouter(tags=["System"])


def check_chromadb_health(persist_dir: str, collection_name: str) -> ReadyCheckDetail:
    """Checks whether the ChromaDB directory and collection can be opened."""
    try:
        if not os.path.exists(persist_dir):
            return ReadyCheckDetail(ok=False, detail=f"ChromaDB directory not found: {persist_dir}")
        import chromadb

        client = chromadb.PersistentClient(path=persist_dir)
        collection = client.get_or_create_collection(name=collection_name)
        count = collection.count()
        return ReadyCheckDetail(ok=True, detail=f"collection={collection_name}, chunks={count}")
    except Exception as exc:
        return ReadyCheckDetail(ok=False, detail=str(exc))


@router.get("/health", response_model=HealthResponse)
def health_check(settings: Settings = Depends(get_app_settings)) -> HealthResponse:
    """Liveness probe returning system status, active agent mode, and storage details."""
    api_key_set = bool(os.environ.get("GOOGLE_API_KEY", settings.google_api_key))
    agent_mode = os.environ.get("AGENT_MODE", settings.agent_mode)
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        agent_mode=agent_mode,
        storage="SQLite (WAL, activities, users, eval_telemetry) + ChromaDB (RAG)",
        gemini_key_configured=api_key_set,
    )


@router.get("/ready", response_model=ReadyResponse)
def readiness_check(
    repo: ActivityRepository = Depends(get_activity_repository),
    settings: Settings = Depends(get_app_settings),
):
    """Readiness probe verifying SQLite database and ChromaDB vector index availability."""
    checks: Dict[str, ReadyCheckDetail] = {}
    try:
        db_info = repo.check_health()
        checks["sqlite"] = ReadyCheckDetail(
            ok=True,
            detail=f"journal_mode={db_info['journal_mode']}, foreign_keys={db_info['foreign_keys']}",
        )
    except Exception as exc:
        checks["sqlite"] = ReadyCheckDetail(ok=False, detail=str(exc))

    checks["chromadb"] = check_chromadb_health(
        persist_dir=settings.chroma_db_path,
        collection_name=settings.chroma_collection_name,
    )

    all_ok = all(item.ok for item in checks.values())
    status_code = 200 if all_ok else 503
    return JSONResponse(
        status_code=status_code,
        content=ReadyResponse(
            status="ready" if all_ok else "degraded",
            checks=checks,
        ).model_dump(),
    )
