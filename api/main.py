"""FastAPI backend service exposing Carbon Coach Google ADK Agent.

Production-hardened microservice with:
- Structured JSON logging and X-Request-ID / X-Process-Time-Ms headers
- Liveness (/health) and readiness (/ready) probes for Cloud Run
- Strict Pydantic v2 schemas and structured validation errors
- In-memory sliding-window rate limiting on /chat and /knowledge/ingest
- Constant-time X-Admin-Token validation from environment variables
"""

import asyncio
import json
import logging
import os
import secrets
import sys
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Deque, Dict, Optional

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

# Ensure root directory is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from dotenv import load_dotenv
load_dotenv()

from api.deps import execute_agent_turn
from api.schemas import (
    ActivitiesListResponse,
    ChatRequest,
    ChatResponse,
    HealthResponse,
    IngestRequest,
    IngestResponse,
    LeaderboardResponse,
    ReadyCheckDetail,
    ReadyResponse,
    SummaryResponse,
)
from core.analytics import get_leaderboard, get_summary
from core.rag.ingest import ingest_knowledge_base
from core.rag.retriever import DEFAULT_CHROMA_DIR, DEFAULT_COLLECTION_NAME
from core.storage import DEFAULT_DB_PATH, check_db_health, get_activities, init_db


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON for Cloud Logging / observability pipelines."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for attr in ("request_id", "method", "path", "status_code", "process_time_ms"):
            val = getattr(record, attr, None)
            if val is not None:
                payload[attr] = val
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def _configure_logging() -> logging.Logger:
    root_logger = logging.getLogger("carbon_coach")
    root_logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())
    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        root_logger.addHandler(handler)
    root_logger.propagate = False
    return logging.getLogger("carbon_coach.api")


logger = _configure_logging()


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by user_id or client IP."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


chat_rate_limiter = SlidingWindowRateLimiter(
    max_requests=int(os.environ.get("CHAT_RATE_LIMIT_MAX", "30")),
    window_seconds=int(os.environ.get("CHAT_RATE_LIMIT_WINDOW_S", "60")),
)
ingest_rate_limiter = SlidingWindowRateLimiter(
    max_requests=int(os.environ.get("INGEST_RATE_LIMIT_MAX", "5")),
    window_seconds=int(os.environ.get("INGEST_RATE_LIMIT_WINDOW_S", "60")),
)


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _verify_admin_token(provided_token: Optional[str]) -> None:
    """Validates X-Admin-Token via constant-time comparison against ADMIN_TOKEN env var."""
    expected_token = os.environ.get("ADMIN_TOKEN", "")
    if not expected_token:
        raise HTTPException(
            status_code=503,
            detail="Admin endpoint disabled: ADMIN_TOKEN environment variable is not configured.",
        )
    if not provided_token or not secrets.compare_digest(provided_token, expected_token):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized. Invalid or missing X-Admin-Token header.",
        )


def _check_chromadb_health(
    persist_dir: str = DEFAULT_CHROMA_DIR,
    collection_name: str = DEFAULT_COLLECTION_NAME,
) -> ReadyCheckDetail:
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initializes local SQLite database with WAL mode and composite indexes."""
    init_db()
    logger.info("Carbon Coach backend started successfully. SQLite DB initialized.")
    yield


# Initialize FastAPI application
app = FastAPI(
    title="Carbon Coach API",
    description="Production-ready Conversational Carbon Footprint AI Agent served with Google ADK, Gemini, FastMCP, and SQLite.",
    version="1.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Enable CORS for any future frontend client
cors_origins = [o.strip() for o in os.environ.get("CORS_ALLOW_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    """Attaches X-Request-ID correlation ID, measures X-Process-Time-Ms, and emits JSON logs."""
    inbound_id = request.headers.get("X-Request-ID", "").strip()
    request_id = inbound_id[:128] if inbound_id else str(uuid.uuid4())
    request.state.request_id = request_id

    start_time = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.3f}"
    # Backwards-compatible header
    response.headers["X-Process-Time"] = f"{elapsed_ms / 1000.0:.4f}s"

    logger.info(
        f"{request.method} {request.url.path} -> {response.status_code}",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "process_time_ms": elapsed_ms,
        },
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Returns structured validation error payloads including request_id."""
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


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check():
    """Liveness probe returning system status, active agent mode, and storage details."""
    api_key_set = bool(os.environ.get("GOOGLE_API_KEY"))
    agent_mode = os.environ.get("AGENT_MODE", "multi")
    return HealthResponse(
        status="ok",
        version="1.1.0",
        agent_mode=agent_mode,
        storage="SQLite (WAL, activities, users, eval_telemetry) + ChromaDB (RAG)",
        gemini_key_configured=api_key_set,
    )


@app.get("/ready", response_model=ReadyResponse, tags=["System"])
def readiness_check():
    """Readiness probe verifying SQLite database and ChromaDB vector index availability."""
    checks: Dict[str, ReadyCheckDetail] = {}
    try:
        db_info = check_db_health(DEFAULT_DB_PATH)
        checks["sqlite"] = ReadyCheckDetail(
            ok=True,
            detail=f"journal_mode={db_info['journal_mode']}, foreign_keys={db_info['foreign_keys']}",
        )
    except Exception as exc:
        checks["sqlite"] = ReadyCheckDetail(ok=False, detail=str(exc))

    checks["chromadb"] = _check_chromadb_health()

    all_ok = all(c.ok for c in checks.values())
    status_code = 200 if all_ok else 503
    return JSONResponse(
        status_code=status_code,
        content=ReadyResponse(
            status="ready" if all_ok else "degraded",
            checks=checks,
        ).model_dump(),
    )


@app.post("/chat", response_model=ChatResponse, tags=["Conversational Agent"])
async def chat_endpoint(payload: ChatRequest, request: Request):
    """Processes natural language user statements or questions through the ADK Agent.

    Returns the assistant's reply, full tool execution traces, and Number Auditor report.
    """
    rate_key = f"chat:{payload.user_id}:{_get_client_ip(request)}"
    if not chat_rate_limiter.allow(rate_key):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for /chat. Please retry shortly.",
        )

    request_id = getattr(request.state, "request_id", None)
    try:
        result = await execute_agent_turn(
            user_id=payload.user_id,
            session_id=payload.session_id,
            message=payload.message,
            language=payload.language or "en",
            group_id=payload.group_id,
            request_id=request_id,
        )
        return ChatResponse(
            reply=result["reply"],
            tool_calls=result["tool_calls"],
            session_id=result["session_id"],
            user_id=result["user_id"],
            audit=result["audit"],
        )
    except Exception as exc:
        logger.exception(
            "Error during /chat turn execution",
            extra={"request_id": request_id, "path": "/chat"},
        )
        raise HTTPException(status_code=500, detail=f"Agent turn failed: {exc}")


@app.post("/chat/stream", tags=["Conversational Agent"])
async def chat_stream_endpoint(payload: ChatRequest, request: Request):
    """Streaming SSE endpoint for real-time response output."""
    rate_key = f"chat:{payload.user_id}:{_get_client_ip(request)}"
    if not chat_rate_limiter.allow(rate_key):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for /chat/stream. Please retry shortly.",
        )

    request_id = getattr(request.state, "request_id", None)

    async def event_generator():
        result = await execute_agent_turn(
            user_id=payload.user_id,
            session_id=payload.session_id,
            message=payload.message,
            language=payload.language or "en",
            group_id=payload.group_id,
            request_id=request_id,
        )
        reply_words = result["reply"].split(" ")
        for word in reply_words:
            yield f"data: {word + ' '}\n\n"
            await asyncio.sleep(0.02)
        yield "event: end\ndata: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/summary/{user_id}", response_model=SummaryResponse, tags=["Analytics & Memory"])
def get_user_summary(
    user_id: str,
    period: str = Query(default="week", pattern="^(today|week|month|all)$"),
):
    """Retrieves categorical emissions total, top emitter, period change, and benchmark comparison."""
    try:
        return get_summary(user_id=user_id, period=period)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/activities/{user_id}", response_model=ActivitiesListResponse, tags=["Analytics & Memory"])
def get_user_activities(
    user_id: str,
    category: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
):
    """Retrieves raw logged activities for a user, surviving server restarts."""
    try:
        acts = get_activities(user_id=user_id, category=category, limit=limit)
        return ActivitiesListResponse(
            status="success",
            user_id=user_id,
            total_count=len(acts),
            activities=acts,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/leaderboard", response_model=LeaderboardResponse, tags=["Campus Leaderboard"])
def get_campus_leaderboard(
    group_by: str = Query(default="hostel", description="Group category ('hostel', 'department')"),
    period: str = Query(default="week", pattern="^(today|week|month|all)$"),
):
    """Returns per-capita campus leaderboard ranked by lowest emissions per member."""
    try:
        return get_leaderboard(group_by=group_by, period=period)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/knowledge/ingest", response_model=IngestResponse, tags=["RAG Admin"])
def trigger_knowledge_ingestion(
    payload: IngestRequest,
    request: Request,
    x_admin_token: Optional[str] = Header(None),
):
    """Re-indexes knowledge documents from knowledge/ into persistent ChromaDB (Protected)."""
    _verify_admin_token(x_admin_token)

    rate_key = f"ingest:{_get_client_ip(request)}"
    if not ingest_rate_limiter.allow(rate_key):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for /knowledge/ingest. Please retry shortly.",
        )

    try:
        result = ingest_knowledge_base(knowledge_dir=payload.knowledge_dir or "knowledge")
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


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    uvicorn.run("api.main:app", host=host, port=port, reload=True)
