"""Conversational agent routes (/chat and /chat/stream) using DI."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from api.dependencies import get_agent_executor, get_chat_rate_limiter
from api.middleware import get_client_ip
from api.schemas import ChatRequest, ChatResponse
from core.ports import AgentExecutor, RateLimiter

logger = logging.getLogger("carbon_coach.api.chat")
router = APIRouter(tags=["Conversational Agent"])


@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(
    payload: ChatRequest,
    request: Request,
    rate_limiter: RateLimiter = Depends(get_chat_rate_limiter),
    execute_turn: AgentExecutor = Depends(get_agent_executor),
) -> ChatResponse:
    """Processes natural language user statements or questions through the ADK Agent."""
    rate_key = f"chat:{payload.user_id}:{get_client_ip(request)}"
    if not rate_limiter.allow(rate_key):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for /chat. Please retry shortly.",
        )

    request_id = getattr(request.state, "request_id", None)
    try:
        result = await execute_turn(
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


@router.post("/chat/stream")
async def chat_stream_endpoint(
    payload: ChatRequest,
    request: Request,
    rate_limiter: RateLimiter = Depends(get_chat_rate_limiter),
    execute_turn: AgentExecutor = Depends(get_agent_executor),
) -> StreamingResponse:
    """Streaming SSE endpoint for real-time response output."""
    rate_key = f"chat:{payload.user_id}:{get_client_ip(request)}"
    if not rate_limiter.allow(rate_key):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for /chat/stream. Please retry shortly.",
        )

    request_id = getattr(request.state, "request_id", None)

    async def event_generator():
        result = await execute_turn(
            user_id=payload.user_id,
            session_id=payload.session_id,
            message=payload.message,
            language=payload.language or "en",
            group_id=payload.group_id,
            request_id=request_id,
        )
        for word in result["reply"].split(" "):
            yield f"data: {word + ' '}\n\n"
            await asyncio.sleep(0.02)
        yield "event: end\ndata: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
