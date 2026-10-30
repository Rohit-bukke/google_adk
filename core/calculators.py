"""Pure calculation functions converting activities to kg CO2e using official factors.

Zero LLM hallucination: all mathematical products are computed in pure Python.
Never raises exceptions to the LLM: always returns a structured dict with 'status'.
"""

from typing import Dict, Any, Optional
from core.factors import (
    TRAVEL_FACTORS,
    ELECTRICITY_FACTORS,
    APPLIANCE_WATTAGE_KW,
    FOOD_FACTORS,
    WASTE_FACTORS,
    list_supported_options,
)

# ---------------------------------------------------------------------------
# SYNONYM MAPPINGS FOR NATURAL USER INPUT
# ---------------------------------------------------------------------------
TRAVEL_SYNONYMS = {
    "walk": "walk",
    "walking": "walk",
    "foot": "walk",
    "on foot": "walk",
    "cycle": "cycle",
    "cycling": "cycle",
    "bicycle": "cycle",
    "bike_pedal": "cycle",
    "e_bike": "e_bike",
    "ebike": "e_bike",
    "electric bike": "e_bike",
    "electric cycle": "e_bike",
    "bus": "bus",
    "public bus": "bus",
    "city bus": "bus",
    "dtc": "bus",
    "bmtc": "bus",
    "tsrtc": "bus",
    "metro": "metro_rail",
    "metro_rail": "metro_rail",
    "train": "metro_rail",
    "rail": "metro_rail",
    "local train": "metro_rail",
    "subway": "metro_rail",
    "auto": "auto_rickshaw",
    "auto_rickshaw": "auto_rickshaw",
    "autorickshaw": "auto_rickshaw",
    "rickshaw": "auto_rickshaw",
    "tuk tuk": "auto_rickshaw",
    "tuktuk": "auto_rickshaw",
    "cng auto": "auto_rickshaw",
    "motorbike": "motorbike",
    "motorcycle": "motorbike",
    "bike": "motorbike",
    "scooter": "motorbike",
    "two wheeler": "motorbike",
    "2w": "motorbike",
    "petrol_car": "petrol_car",
    "petrol car": "petrol_car",
    "car": "petrol_car",  # default car is petrol
    "cab": "petrol_car",
    "uber": "petrol_car",
    "ola": "petrol_car",
    "taxi": "petrol_car",
    "diesel_car": "diesel_car",
    "diesel car": "diesel_car",
    "ev_car": "ev_car",
    "ev car": "ev_car",
    "electric car": "ev_car",
    "ev": "ev_car",
    "flight": "flight_domestic",
    "flight_domestic": "flight_domestic",
    "plane": "flight_domestic",
    "airplane": "flight_domestic",
    "aeroplane": "flight_domestic",
    "air travel": "flight_domestic",
}

APPLIANCE_SYNONYMS = {
    "ac": "ac",
    "air conditioner": "ac",
    "air conditioning": "ac",
    "aircon": "ac",
    "split ac": "ac",
    "fan": "fan",
    "ceiling fan": "fan",
    "table fan": "fan",
    "geyser": "geyser",
    "water heater": "geyser",
    "electric geyser": "geyser",
    "fridge": "fridge",
    "refrigerator": "fridge",
    "laptop": "laptop",
    "computer": "laptop",
    "notebook": "laptop",
    "pc": "laptop",
    "lights": "lights",
    "light": "lights",
    "led": "lights",
    "led bulb": "lights",
    "tube light": "lights",
}

FOOD_SYNONYMS = {
    "vegan": "vegan",
    "plant-based": "vegan",
    "plant based": "vegan",
    "veg": "veg",
    "vegetarian": "veg",
    "veg thali": "veg",
    "dairy_heavy": "dairy_heavy",
    "dairy heavy": "dairy_heavy",
    "paneer": "dairy_heavy",
    "rich dairy": "dairy_heavy",
    "cheese heavy": "dairy_heavy",
    "egg": "egg",
    "eggs": "egg",
    "egg meal": "egg",
    "egg curry": "egg",
    "fish": "fish",
    "seafood": "fish",
    "fish curry": "fish",
    "chicken": "chicken",
    "poultry": "chicken",
    "chicken biryani": "chicken",
    "chicken curry": "chicken",
    "mutton": "mutton",
    "goat": "mutton",
    "lamb": "mutton",
    "mutton biryani": "mutton",
    "beef": "beef",
    "cow meat": "beef",
}

WASTE_SYNONYMS = {
    "landfill": "landfill_mixed",
    "landfill_mixed": "landfill_mixed",
    "mixed": "landfill_mixed",
    "mixed waste": "landfill_mixed",
    "trash": "landfill_mixed",
    "garbage": "landfill_mixed",
    "food_waste": "food_waste_landfill",
    "food waste": "food_waste_landfill",
    "wet waste": "food_waste_landfill",
    "food scraps": "food_waste_landfill",
    "food_waste_landfill": "food_waste_landfill",
    "compost": "composted_organic",
    "composted": "composted_organic",
    "composted_organic": "composted_organic",
    "organic": "composted_organic",
    "recycled_plastic": "recycled_plastic",
    "plastic": "recycled_plastic",
    "plastic recycling": "recycled_plastic",
    "recycled plastic": "recycled_plastic",
    "recycled_paper": "recycled_paper",
    "paper": "recycled_paper",
    "cardboard": "recycled_paper",
    "recycled paper": "recycled_paper",
}


# ---------------------------------------------------------------------------
# PURE CALCULATOR FUNCTIONS
# ---------------------------------------------------------------------------

def calculate_travel_emissions(mode: str, distance_km: float) -> Dict[str, Any]:
    """Calculate travel emissions in kg CO2e for a given transit mode and distance in km."""
    if not isinstance(distance_km, (int, float)) or distance_km <= 0:
        return {
            "status": "error",
            "message": f"Invalid distance '{distance_km}'. Distance must be a positive number greater than 0.",
            "supported_modes": list(TRAVEL_FACTORS.keys()),
        }

    if distance_km > 20000:
        return {
            "status": "error",
            "message": f"Distance {distance_km} km exceeds realistic single-trip travel limit (20,000 km).",
            "supported_modes": list(TRAVEL_FACTORS.keys()),
        }

    normalized_mode = TRAVEL_SYNONYMS.get(str(mode).strip().lower())
    if not normalized_mode or normalized_mode not in TRAVEL_FACTORS:
        return {
            "status": "error",
            "message": f"Unsupported travel mode '{mode}'.",
            "supported_modes": list(TRAVEL_FACTORS.keys()),
        }

    factor_obj = TRAVEL_FACTORS[normalized_mode]
    kg_co2e = round(distance_km * factor_obj.value, 4)

    return {
        "status": "success",
        "category": "travel",
        "mode": normalized_mode,
        "input_distance_km": float(distance_km),
        "kg_co2e": kg_co2e,
        "factor": factor_obj.value,
        "unit": factor_obj.unit,
        "source": factor_obj.source,
        "notes": factor_obj.notes,
        "calculation_formula": f"{distance_km} km * {factor_obj.value} {factor_obj.unit} = {kg_co2e} kg CO2e",
    }


def calculate_electricity_emissions(kwh: float) -> Dict[str, Any]:
    """Calculate emissions in kg CO2e for direct electricity consumption in kWh."""
    if not isinstance(kwh, (int, float)) or kwh <= 0:
        return {
            "status": "error",
            "message": f"Invalid electricity quantity '{kwh}'. kWh must be a positive number greater than 0.",
        }

    if kwh > 50000:
        return {
            "status": "error",
            "message": f"kWh quantity {kwh} exceeds normal single-reading threshold (50,000 kWh).",
        }

    factor_obj = ELECTRICITY_FACTORS["grid_india"]
    kg_co2e = round(kwh * factor_obj.value, 4)

    return {
        "status": "success",
        "category": "electricity",
        "kwh": float(kwh),
        "kg_co2e": kg_co2e,
        "factor": factor_obj.value,
        "unit": factor_obj.unit,
        "source": factor_obj.source,
        "calculation_formula": f"{kwh} kWh * {factor_obj.value} {factor_obj.unit} = {kg_co2e} kg CO2e",
    }


def calculate_appliance_emissions(
    appliance: str,
    hours: float,
    custom_wattage_kw: Optional[float] = None
) -> Dict[str, Any]:
    """Calculate electricity emissions in kg CO2e from running a household/campus appliance."""
    if not isinstance(hours, (int, float)) or hours <= 0:
        return {
            "status": "error",
            "message": f"Invalid hours '{hours}'. Hours must be a positive number greater than 0.",
            "supported_appliances": list(APPLIANCE_WATTAGE_KW.keys()),
        }

    if hours > 744:  # Max hours in a 31-day month
        return {
            "status": "error",
            "message": f"Hours {hours} exceeds maximum hours in a month (744 hours).",
            "supported_appliances": list(APPLIANCE_WATTAGE_KW.keys()),
        }

    normalized_appliance = APPLIANCE_SYNONYMS.get(str(appliance).strip().lower())
    if not normalized_appliance or normalized_appliance not in APPLIANCE_WATTAGE_KW:
        return {
            "status": "error",
            "message": f"Unsupported appliance '{appliance}'.",
            "supported_appliances": list(APPLIANCE_WATTAGE_KW.keys()),
        }

    app_spec = APPLIANCE_WATTAGE_KW[normalized_appliance]
    wattage_kw = custom_wattage_kw if custom_wattage_kw and custom_wattage_kw > 0 else app_spec["kw"]
    
    kwh = round(hours * wattage_kw, 4)
    grid_factor = ELECTRICITY_FACTORS["grid_india"]
    kg_co2e = round(kwh * grid_factor.value, 4)

    return {
        "status": "success",
        "category": "electricity",
        "appliance": normalized_appliance,
        "hours": float(hours),
        "wattage_kw": wattage_kw,
        "kwh": kwh,
        "kg_co2e": kg_co2e,
        "factor": grid_factor.value,
        "unit": grid_factor.unit,
        "source": f"{app_spec['source']} & {grid_factor.source}",
        "calculation_formula": f"{hours}h * {wattage_kw} kW = {kwh} kWh; {kwh} kWh * {grid_factor.value} kg CO2e/kWh = {kg_co2e} kg CO2e",
    }


def calculate_food_emissions(food_type: str, servings: float = 1.0) -> Dict[str, Any]:
    """Calculate food emissions in kg CO2e based on meal type and number of servings."""
    if not isinstance(servings, (int, float)) or servings <= 0:
        return {
            "status": "error",
            "message": f"Invalid servings '{servings}'. Servings must be a positive number greater than 0.",
            "supported_food_types": list(FOOD_FACTORS.keys()),
        }

    if servings > 500:
        return {
            "status": "error",
            "message": f"Servings quantity {servings} exceeds normal threshold (500 servings).",
            "supported_food_types": list(FOOD_FACTORS.keys()),
        }

    normalized_food = FOOD_SYNONYMS.get(str(food_type).strip().lower())
    if not normalized_food or normalized_food not in FOOD_FACTORS:
        return {
            "status": "error",
            "message": f"Unsupported food type '{food_type}'.",
            "supported_food_types": list(FOOD_FACTORS.keys()),
        }

    factor_obj = FOOD_FACTORS[normalized_food]
    kg_co2e = round(servings * factor_obj.value, 4)

    return {
        "status": "success",
        "category": "food",
        "food_type": normalized_food,
        "servings": float(servings),
        "kg_co2e": kg_co2e,
        "factor": factor_obj.value,
        "unit": factor_obj.unit,
        "source": factor_obj.source,
        "notes": factor_obj.notes,
        "calculation_formula": f"{servings} serving(s) * {factor_obj.value} {factor_obj.unit} = {kg_co2e} kg CO2e",
    }


def calculate_waste_emissions(waste_type: str, weight_kg: float) -> Dict[str, Any]:
    """Calculate waste footprint/savings in kg CO2e based on waste disposal type and weight in kg."""
    if not isinstance(weight_kg, (int, float)) or weight_kg <= 0:
        return {
            "status": "error",
            "message": f"Invalid weight_kg '{weight_kg}'. Weight must be a positive number greater than 0.",
            "supported_waste_types": list(WASTE_FACTORS.keys()),
        }

    if weight_kg > 10000:
        return {
            "status": "error",
            "message": f"Weight {weight_kg} kg exceeds reasonable single entry threshold (10,000 kg).",
            "supported_waste_types": list(WASTE_FACTORS.keys()),
        }

    normalized_waste = WASTE_SYNONYMS.get(str(waste_type).strip().lower())
    if not normalized_waste or normalized_waste not in WASTE_FACTORS:
        return {
            "status": "error",
            "message": f"Unsupported waste type '{waste_type}'.",
            "supported_waste_types": list(WASTE_FACTORS.keys()),
        }

    factor_obj = WASTE_FACTORS[normalized_waste]
    kg_co2e = round(weight_kg * factor_obj.value, 4)

    return {
        "status": "success",
        "category": "waste",
        "waste_type": normalized_waste,
        "weight_kg": float(weight_kg),
        "kg_co2e": kg_co2e,
        "factor": factor_obj.value,
        "unit": factor_obj.unit,
        "source": factor_obj.source,
        "notes": factor_obj.notes,
        "calculation_formula": f"{weight_kg} kg * {factor_obj.value} {factor_obj.unit} = {kg_co2e} kg CO2e",
    }
