"""FastMCP Server for Carbon Coach.

Exposes factor lookups and RAG knowledge search tools over Model Context Protocol (MCP).
Can be run via stdio or streamable HTTP.
"""

import sys
import os
from typing import Dict, Any

# Ensure project root is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastmcp import FastMCP
from core.factors import (
    TRAVEL_FACTORS,
    ELECTRICITY_FACTORS,
    APPLIANCE_WATTAGE_KW,
    FOOD_FACTORS,
    WASTE_FACTORS,
    list_supported_options,
)
from core.calculators import TRAVEL_SYNONYMS, APPLIANCE_SYNONYMS, FOOD_SYNONYMS, WASTE_SYNONYMS
from core.rag.retriever import retrieve_knowledge

# Initialize FastMCP Server
mcp = FastMCP("CarbonCoachMCPServer")


@mcp.tool()
def lookup_emission_factor(category: str, item: str) -> Dict[str, Any]:
    """Look up an official carbon emission factor, its unit, and source citation.

    Args:
        category: 'travel', 'electricity', 'appliance', 'food', or 'waste'.
        item: The specific activity or entity name (e.g., 'bus', 'ac', 'chicken', 'landfill').
    """
    cat = str(category).lower().strip()
    key = str(item).lower().strip()

    if cat == "travel":
        norm = TRAVEL_SYNONYMS.get(key, key)
        if norm in TRAVEL_FACTORS:
            f = TRAVEL_FACTORS[norm]
            return {"status": "success", "category": "travel", "item": norm, "factor": f.value, "unit": f.unit, "source": f.source, "notes": f.notes}
        return {"status": "error", "message": f"Unknown travel mode '{item}'.", "supported": list(TRAVEL_FACTORS.keys())}

    elif cat in ("electricity", "appliance"):
        norm = APPLIANCE_SYNONYMS.get(key, key)
        if norm in APPLIANCE_WATTAGE_KW:
            spec = APPLIANCE_WATTAGE_KW[norm]
            grid = ELECTRICITY_FACTORS["grid_india"]
            return {"status": "success", "category": "appliance", "item": norm, "wattage_kw": spec["kw"], "grid_factor": grid.value, "grid_unit": grid.unit, "source": f"{spec['source']} & {grid.source}"}
        if key == "grid":
            g = ELECTRICITY_FACTORS["grid_india"]
            return {"status": "success", "category": "electricity", "item": "grid_india", "factor": g.value, "unit": g.unit, "source": g.source}
        return {"status": "error", "message": f"Unknown appliance '{item}'.", "supported": list(APPLIANCE_WATTAGE_KW.keys())}

    elif cat == "food":
        norm = FOOD_SYNONYMS.get(key, key)
        if norm in FOOD_FACTORS:
            f = FOOD_FACTORS[norm]
            return {"status": "success", "category": "food", "item": norm, "factor": f.value, "unit": f.unit, "source": f.source, "notes": f.notes}
        return {"status": "error", "message": f"Unknown food type '{item}'.", "supported": list(FOOD_FACTORS.keys())}

    elif cat == "waste":
        norm = WASTE_SYNONYMS.get(key, key)
        if norm in WASTE_FACTORS:
            f = WASTE_FACTORS[norm]
            return {"status": "success", "category": "waste", "item": norm, "factor": f.value, "unit": f.unit, "source": f.source, "notes": f.notes}
        return {"status": "error", "message": f"Unknown waste type '{item}'.", "supported": list(WASTE_FACTORS.keys())}

    return {"status": "error", "message": f"Unknown category '{category}'. Supported: travel, appliance, food, waste."}


@mcp.tool()
def search_knowledge_base(query: str, k: int = 3) -> Dict[str, Any]:
    """Search sustainability documents, emission methodology, and campus policies.

    Args:
        query: Natural language query (e.g. 'what is carbon offsetting?', 'hostel cooling guidelines').
        k: Maximum number of knowledge excerpts to retrieve (default 3).
    """
    return retrieve_knowledge(query=query, k=k)


@mcp.tool()
def get_supported_options() -> Dict[str, Any]:
    """Retrieve full directory of supported transit modes, appliances, foods, and waste types."""
    return {"status": "success", "options": list_supported_options()}


if __name__ == "__main__":
    # Run FastMCP server via stdio transport
    mcp.run()
