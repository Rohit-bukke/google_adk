"""Specialized sub-agents for Carbon Coach in multi-agent mode.

- tracker_agent: Parses activities, asks clarifying questions on missing info, calculates & logs.
- coach_agent: Analytics summaries, benchmarks, deterministic tips, and campus leaderboards.
- research_agent: Qualitative grounding, conceptual sustainability explanations, RAG citations.
"""

import os
import sys

repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from typing import List, Optional
from google.adk.agents import Agent

from adk_app.carbon_coach.prompts import TRACKER_PROMPT, COACH_PROMPT, RESEARCH_PROMPT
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

FLASH_MODEL = os.environ.get("GEMINI_FLASH_MODEL", "gemini-2.5-flash")
PRO_MODEL = os.environ.get("GEMINI_PRO_MODEL", "gemini-2.5-pro")


def create_tracker_agent(model: Optional[str] = None) -> Agent:
    """Creates the Activity Tracker Agent responsible for activity parsing and logging."""
    return Agent(
        name="tracker_agent",
        model=model or FLASH_MODEL,
        description="Extracts, clarifies, calculates, and logs daily carbon activities (travel, appliances, electricity, food, waste).",
        instruction=TRACKER_PROMPT,
        tools=[
            calculate_travel,
            calculate_electricity,
            calculate_appliance,
            calculate_food,
            calculate_waste,
            log_activity_tool,
            list_supported_options_tool,
        ],
    )


def create_coach_agent(model: Optional[str] = None) -> Agent:
    """Creates the Sustainability Coach Agent for summaries, tips, and leaderboards."""
    return Agent(
        name="coach_agent",
        model=model or PRO_MODEL,
        description="Generates carbon footprint summaries, national benchmark comparisons, actionable tips with calculated savings, and campus leaderboards.",
        instruction=COACH_PROMPT,
        tools=[
            get_summary_tool,
            suggest_reductions_tool,
            get_leaderboard_tool,
            search_knowledge_tool,
        ],
    )


def create_research_agent(model: Optional[str] = None) -> Agent:
    """Creates the qualitative Research Agent for conceptual questions and RAG grounding."""
    # Check if google_search built-in is available in ADK
    research_tools = [search_knowledge_tool]
    try:
        from google.adk.tools import google_search
        research_tools.append(google_search)
    except (ImportError, AttributeError):
        pass

    return Agent(
        name="research_agent",
        model=model or FLASH_MODEL,
        description="Answers qualitative and conceptual sustainability questions (carbon offsetting, methane mitigation, campus policies) with source citations.",
        instruction=RESEARCH_PROMPT,
        tools=research_tools,
    )
