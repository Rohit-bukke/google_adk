"""Carbon Coach Google ADK Agent Package."""

import sys
import os

# Ensure repository root is on sys.path so 'adk_app' and 'core' resolve cleanly
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from adk_app.carbon_coach.agent import root_agent, get_agent

__all__ = ["root_agent", "get_agent"]
