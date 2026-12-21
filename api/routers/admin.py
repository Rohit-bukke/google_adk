"""Protected RAG administration routes using DI."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from api.dependencies import (
    get_ingest_rate_limiter,
    get_knowledge_ingestor,
    require_admin_token,
)
from api.middleware import get_client_ip
from api.schemas import IngestRequest, IngestResponse
from core.ports import KnowledgeIngestor, RateLimiter

logger = logging.getLogger("carbon_coach.api.admin")
router = APIRouter(tags=["RAG Admin"])


@router.post("/knowledge/ingest", response_model=IngestResponse)
def trigger_knowledge_ingestion(
    payload: IngestRequest,
    request: Request,
    _admin_token: str = Depends(require_admin_token),
    rate_limiter: RateLimiter = Depends(get_ingest_rate_limiter),
    ingest_fn: KnowledgeIngestor = Depends(get_knowledge_ingestor),
) -> IngestResponse:
    """Re-indexes knowledge documents from knowledge/ into persistent ChromaDB (Protected)."""
    rate_key = f"ingest:{get_client_ip(request)}"
    if not rate_limiter.allow(rate_key):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for /knowledge/ingest. Please retry shortly.",
        )

    try:
        result = ingest_fn(knowledge_dir=payload.knowledge_dir or "knowledge")
        return IngestResponse(
            status=result.get("status", "success"),
            files_indexed=result.get("files_indexed", 0),
            chunks_indexed=result.get("chunks_indexed", 0),
            collection_name=result.get("collection_name", "carbon_knowledge"),
            persist_dir=result.get("persist_dir", "./chroma_data"),
        )
    except Exception as exc:
        logger.exception("Error during /knowledge/ingest")
        raise HTTPException(status_code=500, detail=str(exc))
