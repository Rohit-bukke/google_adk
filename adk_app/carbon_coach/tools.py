"""Native ADK tools wrapping core domain calculators, persistence, and analytics.

Every mathematical result is calculated in pure Python.
log_activity calculates and stores in a single path so stored values
always originate directly from verified calculators.
"""

import json
from typing import Dict, Any, Optional

from core.calculators import (
    calculate_travel_emissions,
    calculate_electricity_emissions,
    calculate_appliance_emissions,
    calculate_food_emissions,
    calculate_waste_emissions,
)
from core.factors import list_supported_options
from core.storage import log_activity, get_activities
from core.analytics import get_summary, get_leaderboard
from core.tips import suggest_reductions
from core.rag.retriever import retrieve_knowledge


def calculate_travel(mode: str, distance_km: float) -> Dict[str, Any]:
    """Calculate passenger carbon footprint in kg CO2e for travel based on mode and distance.

    Args:
        mode: Transit mode (e.g. 'bus', 'metro', 'auto', 'motorbike', 'car', 'walking', 'flight').
        distance_km: Positive distance travelled in kilometres.
    """
    return calculate_travel_emissions(mode=mode, distance_km=distance_km)


def calculate_electricity(kwh: float) -> Dict[str, Any]:
    """Calculate emissions in kg CO2e for direct electricity meter consumption in kWh.

    Args:
        kwh: Positive quantity of electrical energy consumed in kilowatt-hours (kWh).
    """
    return calculate_electricity_emissions(kwh=kwh)


def calculate_appliance(appliance: str, hours: float, custom_wattage_kw: Optional[float] = None) -> Dict[str, Any]:
    """Calculate emissions in kg CO2e for running a household/campus appliance.

    Args:
        appliance: Name of appliance (e.g., 'ac', 'fan', 'geyser', 'fridge', 'laptop', 'lights').
        hours: Operating time in hours (positive float).
        custom_wattage_kw: Optional override for appliance wattage in kW.
    """
    return calculate_appliance_emissions(appliance=appliance, hours=hours, custom_wattage_kw=custom_wattage_kw)


def calculate_food(food_type: str, servings: float = 1.0) -> Dict[str, Any]:
    """Calculate dietary greenhouse gas footprint in kg CO2e for meal servings.

    Args:
        food_type: Meal type ('vegan', 'veg', 'dairy_heavy', 'egg', 'fish', 'chicken', 'mutton', 'beef').
        servings: Number of meal portions/servings (default 1.0).
    """
    return calculate_food_emissions(food_type=food_type, servings=servings)


def calculate_waste(waste_type: str, weight_kg: float) -> Dict[str, Any]:
    """Calculate greenhouse impact/avoidance in kg CO2e for solid waste disposal.

    Args:
        waste_type: Disposal category ('landfill_mixed', 'food_waste', 'compost', 'recycled_plastic', 'recycled_paper').
        weight_kg: Weight of waste in kilograms.
    """
    return calculate_waste_emissions(waste_type=waste_type, weight_kg=weight_kg)


def log_activity_tool(
    category: str,
    item_or_mode: str,
    quantity: float,
    user_id: str = "default_user",
    group_id: Optional[str] = None,
    secondary_quantity: Optional[float] = None
) -> Dict[str, Any]:
    """Calculates emission and logs verified activity in persistent SQLite storage.

    Args:
        category: 'travel', 'appliance', 'electricity', 'food', or 'waste'.
        item_or_mode: Specific mode or item ('bus', 'ac', 'chicken', 'landfill_mixed', etc.).
        quantity: Distance in km (travel), hours (appliance), kWh (electricity), servings (food), or kg (waste).
        user_id: Unique user identifier (default 'default_user').
        group_id: Optional hostel or department group name (e.g., 'Hostel_Kaveri').
        secondary_quantity: Optional custom wattage in kW for appliance if applicable.
    """
    cat = str(category).lower().strip()
    
    # 1. Calculate strictly via core calculators
    if cat == "travel":
        calc_result = calculate_travel_emissions(mode=item_or_mode, distance_km=quantity)
    elif cat in ("appliance", "electricity"):
        if cat == "appliance" or item_or_mode not in ("kwh", "grid"):
            calc_result = calculate_appliance_emissions(appliance=item_or_mode, hours=quantity, custom_wattage_kw=secondary_quantity)
            cat = "electricity"
        else:
            calc_result = calculate_electricity_emissions(kwh=quantity)
            cat = "electricity"
    elif cat == "food":
        calc_result = calculate_food_emissions(food_type=item_or_mode, servings=quantity)
    elif cat == "waste":
        calc_result = calculate_waste_emissions(waste_type=item_or_mode, weight_kg=quantity)
    else:
        return {"status": "error", "message": f"Unsupported category '{category}'. Must be travel, appliance, food, or waste."}

    if calc_result.get("status") == "error":
        return calc_result

    # 2. Persist to SQLite
    kg_co2e = calc_result["kg_co2e"]
    logged = log_activity(
        user_id=user_id,
        category=cat,
        details=calc_result,
        kg_co2e=kg_co2e,
        group_id=group_id,
    )

    return {
        "status": "success",
        "activity_id": logged["activity_id"],
        "user_id": user_id,
        "category": cat,
        "kg_co2e": kg_co2e,
        "factor": calc_result.get("factor"),
        "unit": calc_result.get("unit"),
        "source": calc_result.get("source"),
        "calculation_formula": calc_result.get("calculation_formula"),
        "message": f"Successfully calculated and logged {kg_co2e} kg CO2e for {cat} ({item_or_mode}).",
    }


def get_summary_tool(user_id: str = "default_user", period: str = "week") -> Dict[str, Any]:
    """Retrieve categorical carbon footprint summary, top emitter, and benchmark comparison.

    Args:
        user_id: User identifier.
        period: Period duration ('today', 'week', 'month', 'all').
    """
    return get_summary(user_id=user_id, period=period)


def suggest_reductions_tool(user_id: str = "default_user", period: str = "week") -> Dict[str, Any]:
    """Get personalized reduction tips with deterministic savings calculated by code.

    Args:
        user_id: User identifier.
        period: Period to analyze for top emission activities ('today', 'week', 'month').
    """
    return suggest_reductions(user_id=user_id, period=period)


def list_supported_options_tool() -> Dict[str, Any]:
    """Returns directory of all supported transit modes, appliances, food items, and waste types."""
    return {"status": "success", "options": list_supported_options()}


def get_leaderboard_tool(group_by: str = "group_id", period: str = "week") -> Dict[str, Any]:
    """Retrieves campus leaderboard ranked by lowest per-capita carbon emissions.

    Args:
        group_by: Grouping key ('hostel', 'department', or 'group_id').
        period: Time window ('today', 'week', 'month', 'all').
    """
    return get_leaderboard(group_by=group_by, period=period)


def search_knowledge_tool(query: str, k: int = 3) -> Dict[str, Any]:
    """Searches official sustainability guidance and methodology notes.

    Args:
        query: Conceptual or policy question (e.g., 'cooling 24 degrees rule', 'carbon offsetting').
        k: Maximum chunks to retrieve (default 3).
    """
    return retrieve_knowledge(query=query, k=k)
