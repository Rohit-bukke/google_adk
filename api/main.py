"""FastAPI backend service exposing Carbon Coach Google ADK Agent.

Serves conversational chat, summaries, activities, leaderboards, and RAG ingestion.
Includes full CORS support for future frontends, OpenAPI documentation at /docs,
and structured tool traces in all responses.
"""

import os
import sys
import time
import logging
from typing import Optional
from fastapi import FastAPI, HTTPException, Header, Depends, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

# Ensure root directory is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from dotenv import load_dotenv
load_dotenv()

from api.schemas import (
    ChatRequest,
    ChatResponse,
    SummaryResponse,
    ActivitiesListResponse,
    LeaderboardResponse,
    IngestRequest,
    IngestResponse,
    HealthResponse,
)
from api.deps import execute_agent_turn
from core.storage import get_activities, init_db, DEFAULT_DB_PATH
from core.analytics import get_summary, get_leaderboard
from core.rag.ingest import ingest_knowledge_base

# Logging configuration
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("carbon_coach.api")

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initializes local SQLite database and verifies RAG knowledge readiness."""
    init_db()
    logger.info("Carbon Coach backend started successfully. SQLite DB initialized.")
    yield

# Initialize FastAPI application
app = FastAPI(
    title="Carbon Coach API",
    description="Conversational Carbon Footprint AI Agent served with Google ADK, Gemini, FastMCP, and SQLite.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Enable CORS for any future frontend client
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "devfest-admin-secret-2026")


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    """Logs request timing and endpoint path."""
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = f"{process_time:.4f}s"
    logger.info(f"{request.method} {request.url.path} completed in {process_time:.4f}s with status {response.status_code}")
    return response


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check():
    """Returns system status, active agent mode, and storage details."""
    api_key_set = bool(os.environ.get("GOOGLE_API_KEY"))
    agent_mode = os.environ.get("AGENT_MODE", "multi")
    return HealthResponse(
        status="ok",
        version="1.0.0",
        agent_mode=agent_mode,
        storage="SQLite (activities, users) + ChromaDB (RAG)",
        gemini_key_configured=api_key_set,
    )


@app.post("/chat", response_model=ChatResponse, tags=["Conversational Agent"])
async def chat_endpoint(request: ChatRequest):
    """Processes natural language user statements or questions through the ADK Agent.

    Returns the assistant's reply and full tool execution traces.
    """
    try:
        result = await execute_agent_turn(
            user_id=request.user_id,
            session_id=request.session_id,
            message=request.message,
            language=request.language or "en",
            group_id=request.group_id,
        )
        return ChatResponse(
            reply=result["reply"],
            tool_calls=result["tool_calls"],
            session_id=result["session_id"],
            user_id=result["user_id"],
            audit=result["audit"],
        )
    except Exception as e:
        logger.exception("Error during /chat turn execution")
        raise HTTPException(status_code=500, detail=f"Agent turn failed: {str(e)}")


@app.post("/chat/stream", tags=["Conversational Agent"])
async def chat_stream_endpoint(request: ChatRequest):
    """Streaming SSE endpoint for real-time response output."""
    async def event_generator():
        result = await execute_agent_turn(
            user_id=request.user_id,
            session_id=request.session_id,
            message=request.message,
            language=request.language or "en",
            group_id=request.group_id,
        )
        # Yield reply in chunks simulating stream
        reply_words = result["reply"].split(" ")
        for i, word in enumerate(reply_words):
            yield f"data: {word + ' '}\n\n"
            time.sleep(0.02)
        yield f"event: end\ndata: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/summary/{user_id}", response_model=SummaryResponse, tags=["Analytics & Memory"])
def get_user_summary(
    user_id: str,
    period: str = Query(default="week", pattern="^(today|week|month|all)$")
):
    """Retrieves categorical emissions total, top emitter, period change, and benchmark comparison."""
    try:
        summary = get_summary(user_id=user_id, period=period)
        return summary
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/activities/{user_id}", response_model=ActivitiesListResponse, tags=["Analytics & Memory"])
def get_user_activities(
    user_id: str,
    category: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200)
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/leaderboard", response_model=LeaderboardResponse, tags=["Campus Leaderboard"])
def get_campus_leaderboard(
    group_by: str = Query(default="hostel", description="Group category ('hostel', 'department')"),
    period: str = Query(default="week", pattern="^(today|week|month|all)$")
):
    """Returns per-capita campus leaderboard ranked by lowest emissions per member."""
    try:
        board = get_leaderboard(group_by=group_by, period=period)
        return board
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/knowledge/ingest", response_model=IngestResponse, tags=["RAG Admin"])
def trigger_knowledge_ingestion(
    request: IngestRequest,
    x_admin_token: Optional[str] = Header(None)
):
    """Re-indexes knowledge documents from knowledge/ into persistent ChromaDB (Protected)."""
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Unauthorized. Invalid or missing X-Admin-Token header.")

    try:
        result = ingest_knowledge_base(knowledge_dir=request.knowledge_dir or "knowledge")
        return IngestResponse(
            status=result.get("status", "success"),
            files_indexed=result.get("files_indexed", 0),
            chunks_indexed=result.get("chunks_indexed", 0),
            collection_name=result.get("collection_name", "carbon_knowledge"),
            persist_dir=result.get("persist_dir", "./chroma_data"),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    uvicorn.run("api.main:app", host=host, port=port, reload=True)
