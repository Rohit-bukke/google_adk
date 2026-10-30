"""Runner and session dependency management for Carbon Coach FastAPI API."""

import os
import sys
import logging
from typing import Dict, Any, List, Tuple

# Ensure repo root is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from dotenv import load_dotenv
load_dotenv()

from google.adk.runners import Runner
from google.adk.agents.run_config import RunConfig
from google.adk.sessions.in_memory_session_service import InMemorySessionService
from google.genai.types import Part, Content

from adk_app.carbon_coach.agent import get_agent
from adk_app.carbon_coach.callbacks import before_model_callback, audit_reply_numbers

logger = logging.getLogger("carbon_coach.api.deps")

APP_NAME = "carbon_coach"
session_service = InMemorySessionService()


def get_agent_runner():
    """Initializes and returns the active ADK Agent Runner."""
    agent = get_agent()
    runner = Runner(
        app_name=APP_NAME,
        agent=agent,
        session_service=session_service,
    )
    return runner


async def execute_agent_turn(
    user_id: str,
    session_id: str,
    message: str,
    language: str = "en",
    group_id: str = None
) -> Dict[str, Any]:
    """Executes a complete conversational turn through the ADK Runner with tool auditing."""
    # 1. Guardrail check
    guardrail_msg = before_model_callback(message)
    if guardrail_msg:
        return {
            "reply": guardrail_msg,
            "tool_calls": [],
            "session_id": session_id,
            "user_id": user_id,
            "audit": {"audit_passed": True, "notes": "Handled by safety guardrail"},
        }

    # 2. Get or create session asynchronously
    session = await session_service.get_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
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

    # 3. Execute runner turn asynchronously
    response_text = ""
    tool_calls: List[Dict[str, Any]] = []

    async for event in runner.run_async(
        user_id=session.user_id,
        session_id=session.id,
        new_message=user_message,
        run_config=run_config,
    ):
        # Extract tool calls and responses
        if hasattr(event, "tool_call") and event.tool_call:
            tool_calls.append({
                "name": getattr(event.tool_call, "name", "unknown_tool"),
                "args": getattr(event.tool_call, "args", {}),
                "result": getattr(event.tool_call, "response", {}),
            })
        
        # Collect model reply text
        if hasattr(event, "content") and event.content and event.content.parts:
            for part in event.content.parts:
                if hasattr(part, "text") and part.text:
                    response_text += part.text

    # 4. Audit generated numbers against tool results
    audit_results = [tc["result"] for tc in tool_calls if isinstance(tc.get("result"), dict)]
    audit_report = audit_reply_numbers(response_text, audit_results)

    return {
        "reply": response_text.strip(),
        "tool_calls": tool_calls,
        "session_id": session.id,
        "user_id": user_id,
        "audit": audit_report,
    }
