"""Runner and session dependency management for Carbon Coach FastAPI API.

Includes exponential backoff retry for transient Gemini API errors,
self-healing Number Auditor integration, and per-turn SQLite telemetry logging.
"""

import asyncio
import logging
import os
import sys
import time
from typing import Any, Dict, List, Optional

# Ensure repo root is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from dotenv import load_dotenv
load_dotenv()

from google.adk.agents.run_config import RunConfig
from google.adk.runners import Runner
from google.adk.sessions.in_memory_session_service import InMemorySessionService
from google.genai.types import Content, Part

from adk_app.carbon_coach.agent import get_agent
from adk_app.carbon_coach.callbacks import before_model_callback, repair_ungrounded_reply
from core.storage import DEFAULT_DB_PATH, log_eval_telemetry

logger = logging.getLogger("carbon_coach.api.deps")

APP_NAME = "carbon_coach"
session_service = InMemorySessionService()

TRANSIENT_ERROR_MARKERS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "resource_exhausted",
    "resourceexhausted",
    "service unavailable",
    "deadline exceeded",
    "temporarily unavailable",
    "rate limit",
    "timeout",
    "connection reset",
)


def is_transient_api_error(exc: Exception) -> bool:
    """Returns True if an exception represents a retryable transient Gemini/network error."""
    if isinstance(exc, (TimeoutError, ConnectionError, asyncio.TimeoutError)):
        return True
    msg = str(exc).lower()
    return any(marker in msg for marker in TRANSIENT_ERROR_MARKERS)


async def retry_async(coro_factory, max_retries: int = 2, base_delay_s: float = 0.5):
    """Executes an async callable with exponential backoff on transient failures."""
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        try:
            return await coro_factory()
        except Exception as exc:
            last_exc = exc
            if attempt >= max_retries or not is_transient_api_error(exc):
                raise
            delay = base_delay_s * (2 ** attempt)
            logger.warning(
                "Transient API error on attempt %d/%d (%s). Retrying in %.2fs.",
                attempt + 1,
                max_retries + 1,
                exc,
                delay,
            )
            await asyncio.sleep(delay)
    if last_exc:
        raise last_exc


def get_agent_runner():
    """Initializes and returns the active ADK Agent Runner."""
    agent = get_agent()
    return Runner(
        app_name=APP_NAME,
        agent=agent,
        session_service=session_service,
    )


async def execute_agent_turn(
    user_id: str,
    session_id: str,
    message: str,
    language: str = "en",
    group_id: Optional[str] = None,
    request_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Executes a complete conversational turn through the ADK Runner with telemetry & self-healing audit."""
    turn_start = time.perf_counter()
    active_db_path = db_path or DEFAULT_DB_PATH

    # 1. Guardrail check (off-topic & prompt injection)
    guardrail_msg = before_model_callback(message)
    if guardrail_msg:
        elapsed_ms = round((time.perf_counter() - turn_start) * 1000.0, 3)
        audit_report = {
            "audit_passed": True,
            "extracted_numbers": [],
            "grounded_numbers": [],
            "ungrounded_numbers": [],
            "found_numbers": [],
            "flagged_numbers": [],
            "total_checked": 0,
            "audit_latency_ms": 0.0,
            "first_pass_audit_passed": True,
            "repair_triggered": False,
            "post_repair_grounded": True,
            "notes": "Handled by safety guardrail",
        }
        try:
            log_eval_telemetry(
                request_id=request_id,
                user_id=user_id,
                session_id=session_id,
                active_agent="guardrail",
                tool_calls_count=0,
                tool_names=[],
                tool_latency_ms=0.0,
                end_to_end_latency_ms=elapsed_ms,
                audit_passed=True,
                first_pass_audit_passed=True,
                repair_triggered=False,
                post_repair_grounded=True,
                audit_latency_ms=0.0,
                ungrounded_count=0,
                notes="guardrail_blocked",
                db_path=active_db_path,
            )
        except Exception as log_exc:
            logger.debug("Failed to persist guardrail telemetry: %s", log_exc)

        return {
            "reply": guardrail_msg,
            "tool_calls": [],
            "session_id": session_id,
            "user_id": user_id,
            "audit": audit_report,
        }

    # 2. Get or create session asynchronously
    session = await session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=session_id
    )
    if not session:
        session = await session_service.create_session(
            app_name=APP_NAME,
            user_id=user_id,
            session_id=session_id,
        )

    runner = get_agent_runner()

    # Prepend language context if multilingual
    augmented_message = message
    if language in ("te", "telugu"):
        augmented_message += " [Reply in Telugu. Preserve exact numerical figures and 'kg CO2e' unit]"
    elif language in ("hi", "hindi"):
        augmented_message += " [Reply in Hindi. Preserve exact numerical figures and 'kg CO2e' unit]"

    user_message = Content(role="user", parts=[Part.from_text(text=augmented_message)])
    run_config = RunConfig(response_modalities=["TEXT"])

    # 3. Execute runner turn with exponential backoff for transient API errors
    async def _run_turn():
        text_parts: List[str] = []
        calls: List[Dict[str, Any]] = []
        active_agent_name: Optional[str] = os.environ.get("AGENT_MODE", "multi")
        tool_lat_total_ms = 0.0

        async for event in runner.run_async(
            user_id=session.user_id,
            session_id=session.id,
            new_message=user_message,
            run_config=run_config,
        ):
            author = getattr(event, "author", None)
            if author and author != "user":
                active_agent_name = author

            if hasattr(event, "tool_call") and event.tool_call:
                tc_start = time.perf_counter()
                calls.append({
                    "name": getattr(event.tool_call, "name", "unknown_tool"),
                    "args": getattr(event.tool_call, "args", {}) or {},
                    "result": getattr(event.tool_call, "response", {}) or {},
                    "latency_ms": round((time.perf_counter() - tc_start) * 1000.0, 3),
                })

            if hasattr(event, "get_function_calls"):
                for fc in event.get_function_calls() or []:
                    calls.append({
                        "name": getattr(fc, "name", "unknown_tool"),
                        "args": dict(getattr(fc, "args", {}) or {}),
                        "result": {},
                        "latency_ms": 0.0,
                    })

            if hasattr(event, "get_function_responses"):
                for fr in event.get_function_responses() or []:
                    fr_name = getattr(fr, "name", "")
                    fr_resp = getattr(fr, "response", {}) or {}
                    matched = False
                    for tc in reversed(calls):
                        if tc["name"] == fr_name and not tc["result"]:
                            tc["result"] = fr_resp if isinstance(fr_resp, dict) else {"value": fr_resp}
                            matched = True
                            break
                    if not matched:
                        calls.append({
                            "name": fr_name or "unknown_tool",
                            "args": {},
                            "result": fr_resp if isinstance(fr_resp, dict) else {"value": fr_resp},
                            "latency_ms": 0.0,
                        })

            if hasattr(event, "content") and event.content and event.content.parts:
                for part in event.content.parts:
                    if hasattr(part, "text") and part.text:
                        text_parts.append(part.text)

        return "".join(text_parts), calls, active_agent_name, tool_lat_total_ms

    response_text, tool_calls, active_agent, tool_latency_ms = await retry_async(_run_turn)

    # 4. Audit & deterministically self-heal ungrounded numbers
    audit_results = [tc["result"] for tc in tool_calls if isinstance(tc.get("result"), dict)]
    final_reply, audit_report = repair_ungrounded_reply(response_text.strip(), audit_results)

    end_to_end_ms = round((time.perf_counter() - turn_start) * 1000.0, 3)

    # 5. Persist structured per-turn telemetry
    try:
        log_eval_telemetry(
            request_id=request_id,
            user_id=user_id,
            session_id=session.id,
            active_agent=active_agent,
            tool_calls_count=len(tool_calls),
            tool_names=[tc["name"] for tc in tool_calls],
            tool_latency_ms=tool_latency_ms,
            end_to_end_latency_ms=end_to_end_ms,
            audit_passed=audit_report["audit_passed"],
            first_pass_audit_passed=audit_report.get("first_pass_audit_passed"),
            repair_triggered=audit_report.get("repair_triggered", False),
            post_repair_grounded=audit_report.get("post_repair_grounded"),
            audit_latency_ms=audit_report.get("audit_latency_ms", 0.0),
            ungrounded_count=len(audit_report.get("ungrounded_numbers", [])),
            notes=audit_report.get("notes"),
            db_path=active_db_path,
        )
    except Exception as log_exc:
        logger.debug("Failed to persist turn telemetry: %s", log_exc)

    return {
        "reply": final_reply,
        "tool_calls": tool_calls,
        "session_id": session.id,
        "user_id": user_id,
        "audit": audit_report,
    }
