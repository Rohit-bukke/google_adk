"""Root Agent definition for Carbon Coach.

Supports both single-agent mode (one comprehensive LLM agent)
and multi-agent mode (root coordinator delegating to tracker, coach, and research sub-agents).
Controlled via AGENT_MODE=single|multi.
"""

import os
import sys

repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from typing import Optional, List, Any
from google.adk.agents import Agent

from adk_app.carbon_coach.prompts import SYSTEM_PROMPT
from adk_app.carbon_coach.tools import (
    calculate_travel,
    calculate_electricity,
    calculate_appliance,
    calculate_food,
    calculate_waste,
    log_activity_tool,
    get_summary_tool,
    suggest_reductions_tool,
    list_supported_options_tool,
    get_leaderboard_tool,
    search_knowledge_tool,
)
from adk_app.carbon_coach.sub_agents import (
    create_tracker_agent,
    create_coach_agent,
    create_research_agent,
)

FLASH_MODEL = os.environ.get("GEMINI_FLASH_MODEL", "gemini-2.5-flash")
PRO_MODEL = os.environ.get("GEMINI_PRO_MODEL", "gemini-2.5-pro")
DEFAULT_MODE = os.environ.get("AGENT_MODE", "multi").lower()


def get_all_tools() -> List[Any]:
    """Returns the complete list of native tools for single agent mode."""
    return [
        calculate_travel,
        calculate_electricity,
        calculate_appliance,
        calculate_food,
        calculate_waste,
        log_activity_tool,
        get_summary_tool,
        suggest_reductions_tool,
        list_supported_options_tool,
        get_leaderboard_tool,
        search_knowledge_tool,
    ]


def create_single_agent(model: Optional[str] = None) -> Agent:
    """Builds a single comprehensive LlmAgent with all tools."""
    return Agent(
        name="carbon_coach_single",
        model=model or FLASH_MODEL,
        description="Unified conversational carbon coach agent for measuring, tracking, and reducing emissions.",
        instruction=SYSTEM_PROMPT,
        tools=get_all_tools(),
    )


def create_multi_agent(model: Optional[str] = None) -> Agent:
    """Builds a hierarchical multi-agent coordinator with specialized sub-agents."""
    tracker = create_tracker_agent()
    coach = create_coach_agent()
    research = create_research_agent()

    coordinator_instruction = f"""{SYSTEM_PROMPT}

You are the Root Coordinator Agent for Carbon Coach.
You have three specialized sub-agents:
1. `tracker_agent`: Delegates when the user mentions activities they performed today or recently (travel, AC/appliances, meals, waste), or asks to log them.
2. `coach_agent`: Delegates when the user asks for summaries ("How did I do this week?"), trends, comparisons against benchmarks, reduction tips, or the campus leaderboard.
3. `research_agent`: Delegates for qualitative questions like "What is carbon offsetting?", "How does composting prevent methane?", or campus guidelines.

Coordinate gracefully, synthesize responses clearly, and ensure all emissions and savings figures originate exclusively from tool calls.
"""

    return Agent(
        name="carbon_coach_root",
        model=model or FLASH_MODEL,
        description="Coordinator agent for Carbon Coach multi-agent system.",
        instruction=coordinator_instruction,
        sub_agents=[tracker, coach, research],
        tools=[list_supported_options_tool],
    )


def get_agent(mode: Optional[str] = None) -> Agent:
    """Factory retrieving the configured agent according to AGENT_MODE."""
    active_mode = (mode or DEFAULT_MODE).strip().lower()
    if active_mode == "single":
        return create_single_agent()
    return create_multi_agent()


# Default export for ADK CLI, adk web, and Runner wiring
root_agent = get_agent()
