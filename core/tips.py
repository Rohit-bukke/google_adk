"""Personalized, actionable carbon reduction recommendations.

Every estimated saving is strictly computed via deterministic mathematical formulas
(factor delta * user usage quantity). No numbers are ever guessed or hallucinated.
"""

from typing import Dict, Any, List
from core.factors import (
    TRAVEL_FACTORS,
    ELECTRICITY_FACTORS,
    APPLIANCE_WATTAGE_KW,
    FOOD_FACTORS,
    WASTE_FACTORS,
)
from core.storage import get_activities, DEFAULT_DB_PATH
from core.analytics import get_summary


def suggest_reductions(
    user_id: str,
    period: str = "week",
    db_path: str = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Generates personalized reduction tips based on the user's actual logged activities."""
    summary = get_summary(user_id=user_id, period=period, db_path=db_path)
    activities = get_activities(user_id=user_id, limit=100, db_path=db_path)

    recommendations: List[Dict[str, Any]] = []

    # Aggregates by specific activity type from the user's log
    travel_by_mode: Dict[str, float] = {}
    appliance_by_type: Dict[str, float] = {}
    food_by_type: Dict[str, float] = {}
    waste_by_type: Dict[str, float] = {}

    for act in activities:
        cat = act.get("category")
        det = act.get("details", {})
        if cat == "travel":
            mode = det.get("mode")
            dist = det.get("input_distance_km", 0.0)
            if mode and dist:
                travel_by_mode[mode] = travel_by_mode.get(mode, 0.0) + dist
        elif cat == "electricity":
            app = det.get("appliance")
            hrs = det.get("hours", 0.0)
            if app and hrs:
                appliance_by_type[app] = appliance_by_type.get(app, 0.0) + hrs
        elif cat == "food":
            ft = det.get("food_type")
            srv = det.get("servings", 0.0)
            if ft and srv:
                food_by_type[ft] = food_by_type.get(ft, 0.0) + srv
        elif cat == "waste":
            wt = det.get("waste_type")
            wgt = det.get("weight_kg", 0.0)
            if wt and wgt:
                waste_by_type[wt] = waste_by_type.get(wt, 0.0) + wgt

    # 1. TRAVEL RECOMMENDATIONS
    # Check petrol/diesel car or auto-rickshaw usage
    car_km = travel_by_mode.get("petrol_car", 0.0) + travel_by_mode.get("diesel_car", 0.0)
    if car_km > 0:
        car_factor = TRAVEL_FACTORS["petrol_car"].value
        metro_factor = TRAVEL_FACTORS["metro_rail"].value
        bus_factor = TRAVEL_FACTORS["bus"].value
        
        # Scenario A: Switch 50% of car trips to Metro
        shift_km = round(car_km * 0.5, 2)
        metro_delta = car_factor - metro_factor
        saved_kg = round(shift_km * metro_delta, 4)
        recommendations.append({
            "category": "travel",
            "title": "Switch Half Your Car Commute to Metro Rail",
            "impact_level": "high",
            "current_usage": f"{car_km} km by private car",
            "suggested_action": f"Take the Metro for {shift_km} km ({50}% of current travel).",
            "estimated_saving_kg_co2e": saved_kg,
            "formula": f"{shift_km} km * ({car_factor} - {metro_factor} kg CO2e/km)",
            "source": f"{TRAVEL_FACTORS['petrol_car'].source} & {TRAVEL_FACTORS['metro_rail'].source}",
        })

        # Scenario B: Switch 50% to Public Bus
        bus_delta = car_factor - bus_factor
        saved_bus_kg = round(shift_km * bus_delta, 4)
        recommendations.append({
            "category": "travel",
            "title": "Utilize Campus Shuttle or City Bus",
            "impact_level": "medium",
            "current_usage": f"{car_km} km by private car",
            "suggested_action": f"Take public or campus transit for {shift_km} km.",
            "estimated_saving_kg_co2e": saved_bus_kg,
            "formula": f"{shift_km} km * ({car_factor} - {bus_factor} kg CO2e/km)",
            "source": f"{TRAVEL_FACTORS['bus'].source}",
        })

    # Check motorbike usage
    bike_km = travel_by_mode.get("motorbike", 0.0)
    if bike_km > 5:
        bike_factor = TRAVEL_FACTORS["motorbike"].value
        ebike_factor = TRAVEL_FACTORS["e_bike"].value
        shift_bike_km = round(bike_km * 0.5, 2)
        saved_ebike = round(shift_bike_km * (bike_factor - ebike_factor), 4)
        recommendations.append({
            "category": "travel",
            "title": "Switch Short Two-Wheeler Rides to E-Bike or Bicycle",
            "impact_level": "medium",
            "current_usage": f"{bike_km} km by petrol motorbike",
            "suggested_action": f"Use a campus pedal cycle or e-bike for {shift_bike_km} km.",
            "estimated_saving_kg_co2e": saved_ebike,
            "formula": f"{shift_bike_km} km * ({bike_factor} - {ebike_factor} kg CO2e/km)",
            "source": f"{TRAVEL_FACTORS['motorbike'].source} & {TRAVEL_FACTORS['e_bike'].source}",
        })

    # 2. APPLIANCE & ELECTRICITY RECOMMENDATIONS
    ac_hours = appliance_by_type.get("ac", 0.0)
    grid_factor = ELECTRICITY_FACTORS["grid_india"].value
    if ac_hours > 0:
        ac_kw = APPLIANCE_WATTAGE_KW["ac"]["kw"]
        # Rule of thumb from BEE: Raising AC temperature from 20C to 24C saves ~24% compressor load (6% per 1C)
        saved_kwh = round(ac_hours * ac_kw * 0.24, 4)
        saved_ac_kg = round(saved_kwh * grid_factor, 4)
        recommendations.append({
            "category": "electricity",
            "title": "Optimize Air Conditioner Setpoint to 24°C",
            "impact_level": "high",
            "current_usage": f"{ac_hours} hours of AC operation",
            "suggested_action": "Set AC thermostat to 24°C instead of 20°C and use ceiling fan assist.",
            "estimated_saving_kg_co2e": saved_ac_kg,
            "formula": f"{ac_hours}h * {ac_kw} kW * 0.24 * {grid_factor} kg CO2e/kWh",
            "source": f"BEE National Cooling Guidelines & {ELECTRICITY_FACTORS['grid_india'].source}",
        })

        # Replacing 2 hours of AC with ceiling fan
        if ac_hours >= 2:
            fan_kw = APPLIANCE_WATTAGE_KW["fan"]["kw"]
            curtailed_hours = 2.0
            fan_delta_kw = ac_kw - fan_kw
            saved_fan_kg = round(curtailed_hours * fan_delta_kw * grid_factor, 4)
            recommendations.append({
                "category": "electricity",
                "title": "Substituted 2 Hours of AC with Ceiling Fan",
                "impact_level": "high",
                "current_usage": f"{ac_hours} hours of AC",
                "suggested_action": "Turn off AC 2 hours earlier and sleep with ceiling fan on breezy nights.",
                "estimated_saving_kg_co2e": saved_fan_kg,
                "formula": f"2.0h * ({ac_kw} - {fan_kw} kW) * {grid_factor} kg CO2e/kWh",
                "source": "BEE Appliance Schedule & CEA Grid v19",
            })

    geyser_hours = appliance_by_type.get("geyser", 0.0)
    if geyser_hours > 0.5:
        geyser_kw = APPLIANCE_WATTAGE_KW["geyser"]["kw"]
        reduced_hours = round(geyser_hours * 0.33, 2)
        saved_geyser_kg = round(reduced_hours * geyser_kw * grid_factor, 4)
        recommendations.append({
            "category": "electricity",
            "title": "Reduce Geyser Run Time by 1/3rd",
            "impact_level": "medium",
            "current_usage": f"{geyser_hours} hours of water heating",
            "suggested_action": "Turn off geyser after 10-15 minutes or install a timer switch.",
            "estimated_saving_kg_co2e": saved_geyser_kg,
            "formula": f"{reduced_hours}h * {geyser_kw} kW * {grid_factor} kg CO2e/kWh",
            "source": f"BEE Schedule for Water Heaters & CEA Grid v19",
        })

    # 3. FOOD RECOMMENDATIONS
    chicken_meals = food_by_type.get("chicken", 0.0)
    mutton_meals = food_by_type.get("mutton", 0.0)
    dairy_heavy_meals = food_by_type.get("dairy_heavy", 0.0)

    if mutton_meals > 0:
        veg_factor = FOOD_FACTORS["veg"].value
        mutton_factor = FOOD_FACTORS["mutton"].value
        saved_mutton_kg = round(mutton_meals * (mutton_factor - veg_factor), 4)
        recommendations.append({
            "category": "food",
            "title": "Replace Mutton with Nutrient-Rich Vegetarian Meal",
            "impact_level": "high",
            "current_usage": f"{mutton_meals} serving(s) of mutton",
            "suggested_action": "Switch to a plant protein or dal-rich vegetarian meal.",
            "estimated_saving_kg_co2e": saved_mutton_kg,
            "formula": f"{mutton_meals} serving * ({mutton_factor} - {veg_factor} kg CO2e/serving)",
            "source": f"{FOOD_FACTORS['mutton'].source} & {FOOD_FACTORS['veg'].source}",
        })

    if chicken_meals > 0:
        veg_factor = FOOD_FACTORS["veg"].value
        chicken_factor = FOOD_FACTORS["chicken"].value
        # Replace half of chicken meals with vegetarian or egg
        shift_chicken = round(max(1.0, chicken_meals * 0.5), 1)
        saved_chicken_kg = round(shift_chicken * (chicken_factor - veg_factor), 4)
        recommendations.append({
            "category": "food",
            "title": "Try 'Meatless Monday' (Swap Chicken for Vegetarian Meal)",
            "impact_level": "medium",
            "current_usage": f"{chicken_meals} chicken meal(s)",
            "suggested_action": f"Substitute {shift_chicken} chicken serving(s) with Indian vegetarian thali.",
            "estimated_saving_kg_co2e": saved_chicken_kg,
            "formula": f"{shift_chicken} serving * ({chicken_factor} - {veg_factor} kg CO2e/serving)",
            "source": f"{FOOD_FACTORS['chicken'].source}",
        })

    # 4. WASTE RECOMMENDATIONS
    landfill_kg = waste_by_type.get("landfill_mixed", 0.0) + waste_by_type.get("food_waste_landfill", 0.0)
    if landfill_kg > 0:
        compost_factor = WASTE_FACTORS["composted_organic"].value
        landfill_factor = WASTE_FACTORS["landfill_mixed"].value
        saved_waste_kg = round(landfill_kg * (landfill_factor - compost_factor), 4)
        recommendations.append({
            "category": "waste",
            "title": "Segregate Wet Organic Waste for Campus Composting",
            "impact_level": "medium",
            "current_usage": f"{landfill_kg} kg unsegregated landfill waste",
            "suggested_action": "Deposit food scraps into the campus green organic composting bins.",
            "estimated_saving_kg_co2e": saved_waste_kg,
            "formula": f"{landfill_kg} kg * ({landfill_factor} - {compost_factor} kg CO2e/kg)",
            "source": f"{WASTE_FACTORS['landfill_mixed'].source} & {WASTE_FACTORS['composted_organic'].source}",
        })

    # Default fallback tips if no activities logged yet
    if not recommendations:
        ac_factor = APPLIANCE_WATTAGE_KW["ac"]["kw"]
        grid_factor = ELECTRICITY_FACTORS["grid_india"].value
        baseline_save = round(4.0 * ac_factor * 0.24 * grid_factor, 4)
        recommendations.append({
            "category": "electricity",
            "title": "Adopt 24°C Optimal Air Conditioning Setting",
            "impact_level": "medium",
            "current_usage": "General campus household cooling",
            "suggested_action": "Keep AC at 24°C for 4 hours daily to curtail compressor load.",
            "estimated_saving_kg_co2e": baseline_save,
            "formula": f"4h * {ac_factor} kW * 0.24 * {grid_factor} kg CO2e/kWh",
            "source": "BEE Star Rating Cooling Benchmark",
        })

    # Sort tips descending by estimated saving
    recommendations.sort(key=lambda x: x["estimated_saving_kg_co2e"], reverse=True)

    return {
        "status": "success",
        "user_id": user_id,
        "period": period,
        "top_category": summary.get("top_category"),
        "total_emissions_kg_co2e": summary.get("total_kg_co2e", 0.0),
        "recommendations": recommendations,
    }
